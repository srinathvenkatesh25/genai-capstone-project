"""Kroger Public API over HTTPS. No browser, no LLM.

Docs: https://developer.kroger.com (Authorization Endpoints 1.0.17, Products, Locations, Cart 1.2.3).

Two kinds of token:
- an app token (client_credentials, scope product.compact) for product and store search. Cached in memory
  until 60 s before it expires; a 401 fetches a new one once.
- a customer token (authorization_code with PKCE, scope cart.basic:write) for adding to that customer's
  cart. See kroger_auth.py for how it is obtained, stored and refreshed.

Retry rules. Reads (GET) are safe to repeat, so a dropped connection or a 5xx is retried a little.
Adding to the cart is NOT idempotent: PUT /v1/cart/add adds the quantity again each time it is applied.
So it is retried only when Kroger cannot have applied it: the connection was never opened, or the token
was rejected (401) before anything happened. Any other failure after the request may have reached Kroger
(timeout, 5xx, dropped response) is reported as "unknown", never retried.

Nothing here logs or returns a token, the client secret, or an Authorization header. Errors carry the HTTP
status and Kroger's own error code and reason only.
"""

from __future__ import annotations

import asyncio
import base64
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings

APP_SCOPE = "product.compact"
CART_SCOPE = "cart.basic:write"
TOKEN_EARLY_S = 60          # treat a token as expired this long before Kroger does
GET_ATTEMPTS = 3
MAX_PRODUCT_LIMIT = 50      # filter.limit maximum for product search


class KrogerError(Exception):
    """A Kroger API call failed. The message is safe to show: no tokens or secrets."""


class KrogerNotConfigured(KrogerError):
    pass


class KrogerAuthRequired(KrogerError):
    """The customer has to sign in to Kroger (again) before MealCart can add to their cart."""


class KrogerRateLimited(KrogerError):
    """Kroger's daily limit for this endpoint is used up (limits are per endpoint, shared by all clients)."""


def _reason(resp: httpx.Response) -> str:
    """Kroger's own error code/reason from a failed response, trimmed. Never echoes request headers."""
    try:
        body = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    if isinstance(body, dict):
        err = body.get("errors", body)
        if isinstance(err, list):
            err = err[0] if err else {}
        if isinstance(err, dict):
            code = err.get("code") or err.get("error") or ""
            why = err.get("reason") or err.get("error_description") or ""
            text = " ".join(str(x) for x in (code, why) if x)
            if text:
                return f"HTTP {resp.status_code} {text[:200]}"
    return f"HTTP {resp.status_code}"


@dataclass
class TokenSet:
    access_token: str
    expires_at: float                      # epoch seconds
    refresh_token: str | None = None
    scope: str = ""

    def fresh(self, now: float | None = None) -> bool:
        return (now or time.time()) < self.expires_at - TOKEN_EARLY_S

    def __repr__(self) -> str:             # never print a token, even by accident
        return f"TokenSet(expires_at={self.expires_at:.0f}, scope={self.scope!r}, refresh={'yes' if self.refresh_token else 'no'})"


@dataclass
class CartResult:
    """What happened to one add-to-cart request.

    outcome: submitted (Kroger answered 204), rejected (Kroger refused it, so nothing was added),
    not_sent (never reached Kroger, or refused before processing), unknown (may or may not have been added).
    """
    outcome: str
    detail: str = ""
    attempts: int = 1


@dataclass
class KrogerClient:
    settings: Settings
    transport: httpx.AsyncBaseTransport | None = None   # tests pass httpx.MockTransport
    _app_token: TokenSet | None = field(default=None, init=False, repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)
    _http: httpx.AsyncClient | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.settings.kroger_configured:
            raise KrogerNotConfigured("Kroger isn't set up: add KROGER_CLIENT_ID, KROGER_CLIENT_SECRET and "
                                      "KROGER_REDIRECT_URI to app/.env and restart the server.")

    # --- plumbing -----------------------------------------------------------------------------------------

    @property
    def base(self) -> str:
        return self.settings.kroger_api_base.rstrip("/")

    def http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.settings.kroger_timeout_s, transport=self.transport,
                                           follow_redirects=False)
        return self._http

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    def _basic(self) -> str:
        raw = f"{self.settings.kroger_client_id}:{self.settings.kroger_client_secret}".encode()
        return "Basic " + base64.b64encode(raw).decode()

    async def _token_request(self, form: dict[str, str]) -> TokenSet:
        try:
            resp = await self.http().post(f"{self.base}/connect/oauth2/token", data=form,
                                          headers={"Authorization": self._basic(),
                                                   "Content-Type": "application/x-www-form-urlencoded"})
        except httpx.TransportError as e:
            raise KrogerError(f"Couldn't reach Kroger's sign-in service ({type(e).__name__}).") from None
        if resp.status_code != 200:
            if form.get("grant_type") in ("refresh_token", "authorization_code") and resp.status_code in (400, 401):
                raise KrogerAuthRequired(f"Kroger didn't accept the sign-in ({_reason(resp)}). Connect Kroger again.")
            raise KrogerError(f"Kroger token request failed: {_reason(resp)}")
        body = resp.json()
        return TokenSet(access_token=body["access_token"],
                        expires_at=time.time() + float(body.get("expires_in", 1800)),
                        refresh_token=body.get("refresh_token"), scope=body.get("scope", form.get("scope", "")))

    async def app_token(self, force: bool = False) -> str:
        async with self._lock:
            if force or self._app_token is None or not self._app_token.fresh():
                self._app_token = await self._token_request({"grant_type": "client_credentials", "scope": APP_SCOPE})
            return self._app_token.access_token

    async def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET with the app token. Repeats on a dropped connection or a 5xx; a 401 gets a new token once."""
        renewed = False
        last = ""
        for attempt in range(GET_ATTEMPTS):
            token = await self.app_token()
            try:
                resp = await self.http().get(f"{self.base}{path}", params=params,
                                             headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
            except httpx.TransportError as e:
                last = type(e).__name__
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 401 and not renewed:
                renewed = True
                await self.app_token(force=True)
                continue
            if resp.status_code == 429:
                raise KrogerRateLimited(f"Kroger's daily limit for {path.split('?')[0]} is used up. Try again tomorrow.")
            if resp.status_code >= 500:
                last = _reason(resp)
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            raise KrogerError(f"Kroger {path.split('/')[1] if '/' in path else path} request failed: {_reason(resp)}")
        raise KrogerError(f"Kroger didn't answer {path.split('?')[0]} after {GET_ATTEMPTS} tries ({last}).")

    # --- read-only APIs -----------------------------------------------------------------------------------

    async def locations_near(self, zip_code: str, radius_mi: int, limit: int = 10) -> list[dict[str, Any]]:
        """Stores near a ZIP, nearest first (as Kroger returns them)."""
        body = await self.get("/locations", {"filter.zipCode.near": zip_code, "filter.radiusInMiles": radius_mi,
                                             "filter.limit": limit})
        return body.get("data", [])

    async def location(self, location_id: str) -> dict[str, Any]:
        return (await self.get(f"/locations/{location_id}")).get("data", {})

    async def products(self, term: str, location_id: str, limit: int = 8) -> list[dict[str, Any]]:
        """Product search at one store. Price, stock and aisle are only returned with a location id."""
        body = await self.get("/products", {"filter.term": term[:100], "filter.locationId": location_id,
                                            "filter.limit": max(1, min(limit, MAX_PRODUCT_LIMIT))})
        return body.get("data", [])

    # --- customer sign-in (see kroger_auth.py) ------------------------------------------------------------

    def authorize_url(self, state: str, code_challenge: str, scope: str = CART_SCOPE) -> str:
        """Where to send the customer's browser. Carries no secret: client id, redirect URI, state, challenge."""
        q = {"scope": scope, "response_type": "code", "client_id": self.settings.kroger_client_id,
             "redirect_uri": self.settings.kroger_redirect_uri, "state": state,
             "code_challenge": code_challenge, "code_challenge_method": "S256"}
        return f"{self.base}/connect/oauth2/authorize?{urlencode(q)}"

    async def exchange_code(self, code: str, code_verifier: str) -> TokenSet:
        return await self._token_request({"grant_type": "authorization_code", "code": code,
                                          "redirect_uri": self.settings.kroger_redirect_uri,
                                          "code_verifier": code_verifier})

    async def refresh(self, refresh_token: str) -> TokenSet:
        return await self._token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})

    # --- the one write ------------------------------------------------------------------------------------

    async def cart_add(self, access_token: str, items: list[dict[str, Any]]) -> CartResult:
        """PUT /v1/cart/add once. Never repeated here unless the request certainly didn't reach Kroger.

        Returns not_sent for a 401 so the caller can refresh the customer token and call again: a 401 means
        Kroger rejected the token before doing anything.
        """
        attempts = 0
        while True:
            attempts += 1
            try:
                resp = await self.http().put(f"{self.base}/cart/add", json={"items": items},
                                             headers={"Authorization": f"Bearer {access_token}",
                                                      "Accept": "application/json"})
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
                # The connection was never made, so nothing was sent. Safe to try once more.
                if attempts < 2:
                    await asyncio.sleep(1.0)
                    continue
                return CartResult("not_sent", f"couldn't connect to Kroger ({type(e).__name__})", attempts)
            except httpx.TransportError as e:
                # Sent, but no reliable answer: Kroger may have added the items. Never resend.
                return CartResult("unknown", f"no answer from Kroger ({type(e).__name__})", attempts)
            if resp.status_code in (200, 201, 204):
                return CartResult("submitted", f"HTTP {resp.status_code}", attempts)
            if resp.status_code == 401:
                return CartResult("not_sent", "auth: " + _reason(resp), attempts)
            if resp.status_code == 429:
                return CartResult("not_sent", "Kroger's daily cart limit is used up", attempts)
            if resp.status_code >= 500:
                return CartResult("unknown", _reason(resp), attempts)
            return CartResult("rejected", _reason(resp), attempts)
