"""Kroger adapter, customer OAuth and cart submission, against an in-memory fake of the Kroger API.

No network: every request goes to FakeKroger through httpx.MockTransport. Credentials are fake values set
here, never read from app/.env. Product records copy the shape of live Products API responses.
"""

import json
import os
from contextlib import asynccontextmanager
import stat
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.graph.runner import Deps
from app.main import create_app
from app.models import GroceryItem, GroceryList, MealSpec
from app.shopping import shopper
from app.shopping.kroger import (KrogerSite, KrogerStoreNotFound, best_price, normalize_size, open_kroger, pack_grams,
                                 to_candidate)
from app.shopping.kroger_api import KrogerAuthRequired, KrogerClient, KrogerRateLimited, TokenSet
from app.shopping.kroger_auth import PendingLogins, TokenStore, challenge_for, customer_token, new_verifier
from fakes import ScriptedLLM, fake_lookup, rough_day, week

CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-client-secret-not-real"
REDIRECT = "http://localhost:8000/kroger/callback"
STORE = "02100946"
RULER = "09000290"


@pytest.fixture(autouse=True)
def kroger_env(tmp_path, monkeypatch):
    """Fake Kroger settings for every test here (environment variables win over any .env file)."""
    for k, v in {"KROGER_CLIENT_ID": CLIENT_ID, "KROGER_CLIENT_SECRET": CLIENT_SECRET, "KROGER_REDIRECT_URI": REDIRECT,
                 "KROGER_LOCATION_ID": "", "KROGER_MODALITY": "PICKUP", "KROGER_API_BASE": "https://kroger.test/v1",
                 "PROFILE_ROOT": str(tmp_path / "profiles"), "SINGLE_USER_ID": "user_default"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def product(upc, name, size, regular=None, promo=None, stock="HIGH", curbside=True, delivery=True):
    item = {"itemId": upc, "size": size, "fulfillment": {"curbside": curbside, "delivery": delivery, "inStore": True}}
    if regular is not None:
        item["price"] = {"regular": regular, **({"promo": promo} if promo else {})}
        item["inventory"] = {"stockLevel": stock}
    return {"productId": upc, "upc": upc, "description": name, "brand": "Kroger", "items": [item]}


CATALOG = {
    (STORE, "milk"): [product("0001111041700", "Kroger 2% Reduced Fat Milk Gallon", "1 gal", 2.39),
                      product("0001111041600", "Kroger 2% Reduced Fat Milk Half Gallon", "1/2 gal", 1.69, 1.59)],
    (STORE, "basmati rice"): [product("0001111089875", "Kroger Enriched Long Grain White Rice", "32 oz", 1.89),
                              product("0001740010951", "Mahatma Jasmine Rice", "5 lbr", 7.39)],
    (STORE, "tofu"): [product("0001111012603", "Simple Truth Organic Super Firm Tofu", "16 oz", 3.99,
                              stock="TEMPORARILY_OUT_OF_STOCK"),
                      product("0001111091342", "Simple Truth Organic Extra Firm Tofu", "14 onz", 1.99, stock="LOW")],
    (RULER, "milk"): [],
}
LOCATIONS = [
    {"locationId": RULER, "chain": "RULER", "name": "Ruler - Ruler",
     "address": {"addressLine1": "2002 W Springfield Ave", "city": "Champaign", "zipCode": "61821"}},
    {"locationId": STORE, "chain": "KROGER", "name": "Kroger - Mt Zion",
     "address": {"addressLine1": "1818 Airport Plz", "city": "Decatur", "zipCode": "62521"}},
]


class FakeKroger:
    """Routes like api.kroger.com/v1. Records every request; cart answers can be scripted."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.app_tokens = 0
        self.cart_answers: list = []          # status codes or exceptions, used in order; default 204
        self.cart_bodies: list[dict] = []
        self.product_status: list[int] = []   # scripted statuses for product searches before the real answer
        self.refresh_ok = True
        self.issued_refresh = "refresh-1"
        self.catalog = dict(CATALOG)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.removeprefix("/v1")
        if path == "/connect/oauth2/token":
            return self._token(request)
        auth = request.headers.get("authorization", "")
        if path == "/cart/add":
            assert auth.startswith("Bearer cust-"), "cart needs the customer's token, never the app token"
            self.cart_bodies.append(json.loads(request.content))
            answer = self.cart_answers.pop(0) if self.cart_answers else 204
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(answer, json={} if answer != 204 else None) if answer != 204 \
                else httpx.Response(204)
        assert auth.startswith("Bearer app-"), "search uses the app token"
        if self.product_status:
            code = self.product_status.pop(0)
            if code == 401:
                return httpx.Response(401, json={"error": "invalid_token"})
            return httpx.Response(code, json={"errors": {"code": "X", "reason": "scripted"}})
        q = request.url.params
        if path == "/locations":
            return httpx.Response(200, json={"data": LOCATIONS})
        if path.startswith("/locations/"):
            loc = next((x for x in LOCATIONS if x["locationId"] == path.rsplit("/", 1)[1]), None)
            return httpx.Response(200, json={"data": loc}) if loc else httpx.Response(404, json={"errors": {}})
        if path == "/products":
            return httpx.Response(200, json={"data": self.catalog.get((q["filter.locationId"], q["filter.term"]), [])})
        return httpx.Response(404)

    def _token(self, request: httpx.Request) -> httpx.Response:
        expected = "Basic " + __import__("base64").b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        assert request.headers["authorization"] == expected
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if form["grant_type"] == "client_credentials":
            self.app_tokens += 1
            return httpx.Response(200, json={"access_token": f"app-{self.app_tokens}", "expires_in": 1800,
                                             "token_type": "bearer"})
        if form["grant_type"] == "authorization_code":
            if form.get("code") != "good-code" or len(form.get("code_verifier", "")) < 43 \
                    or form.get("redirect_uri") != REDIRECT:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "cust-1", "refresh_token": self.issued_refresh,
                                             "expires_in": 1800, "token_type": "bearer"})
        if form["grant_type"] == "refresh_token":
            if not self.refresh_ok or form.get("refresh_token") != self.issued_refresh:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.issued_refresh = "refresh-2"
            return httpx.Response(200, json={"access_token": "cust-2", "refresh_token": "refresh-2",
                                             "expires_in": 1800, "token_type": "bearer"})
        return httpx.Response(400)

    def count(self, method: str, path: str) -> int:
        return sum(1 for r in self.requests if r.method == method and r.url.path == f"/v1{path}")


@pytest.fixture
def fake():
    return FakeKroger()


@pytest.fixture
def client(fake):
    return KrogerClient(get_settings(), transport=httpx.MockTransport(fake.handler))


def spec(**kw):
    return MealSpec(zip_code="61820", days=1, include_snacks=False, budget_weekly_usd=40,
                    macros={"calories": 2000, "protein_g": 150}, **kw)


def connect(access="cust-1", refresh="refresh-1", expires_in=1800):
    TokenStore("user_default").save(TokenSet(access, time.time() + expires_in, refresh, "cart.basic:write"))


def asker(answers: dict):
    asked: list[tuple[str, str]] = []

    async def ask(kind, prompt, shot):
        asked.append((kind, prompt))
        return answers[kind]
    return ask, asked


async def no_emit(_e):
    pass


# --- parsing: sizes, prices, stock ------------------------------------------------------------------------

def test_kroger_unit_codes_become_words_packs_can_read():
    assert normalize_size("14 onz") == "14 oz"
    assert normalize_size("5 lbr") == "5 lb"
    assert pack_grams("14 onz", "tofu") == pytest.approx(396.9, abs=0.1)
    assert pack_grams("5 lbr", "basmati_rice") == pytest.approx(2268.0, abs=0.1)
    assert pack_grams("1/2 gal", "milk") == pytest.approx(0.5 * 3785.41 * 1.03, abs=0.5)
    assert pack_grams("32 oz", "basmati_rice") == pytest.approx(907.2, abs=0.1)
    assert pack_grams("2 ct", "tofu") is None          # unknown grams per piece: shopper adds 1 and says so
    assert pack_grams("", "tofu") is None


def test_promo_price_wins_only_when_lower():
    assert best_price({"regular": 1.69, "promo": 1.59}) == 1.59
    assert best_price({"regular": 1.69, "promo": 0}) == 1.69
    assert best_price({"regular": 1.69, "promo": 2.50}) == 1.69
    assert best_price(None) is None and best_price({}) is None


def test_candidate_stock_rules():
    taken: set[str] = set()
    ok, info = to_candidate(0, product("0001111091342", "Tofu", "14 onz", 1.99, stock="LOW"), "tofu", "PICKUP", taken)
    assert ok.in_stock and info.upc == "0001111091342" and ok.price == 1.99 and ok.pack_grams > 390
    out, _ = to_candidate(1, product("0001111012603", "Tofu", "16 oz", 3.99, stock="TEMPORARILY_OUT_OF_STOCK"),
                          "tofu", "PICKUP", taken)
    assert not out.in_stock and out.name == "Tofu (16 oz)"     # duplicate names are made unique
    no_price, _ = to_candidate(2, product("0001111041700", "Milk", "1 gal"), "milk", "PICKUP", taken)
    assert not no_price.in_stock                                # no price = not sold online at this store
    no_pickup, _ = to_candidate(3, product("0001111041701", "Milk B", "1 gal", 2.0, curbside=False), "milk",
                                "PICKUP", taken)
    assert not no_pickup.in_stock
    assert to_candidate(4, product("ABC", "Bad UPC", "1 gal", 2.0), "milk", "PICKUP", taken) is None


# --- app token and read-only calls ------------------------------------------------------------------------

async def test_app_token_is_cached_and_renewed_once_on_401(fake, client):
    await client.products("milk", STORE)
    await client.products("milk", STORE)
    assert fake.app_tokens == 1
    fake.product_status = [401]
    await client.products("milk", STORE)
    assert fake.app_tokens == 2
    client._app_token.expires_at = time.time() + 30            # inside the 60 s safety margin
    await client.products("milk", STORE)
    assert fake.app_tokens == 3
    await client.aclose()


async def test_reads_retry_5xx_but_not_rate_limits(fake, client, monkeypatch):
    monkeypatch.setattr("app.shopping.kroger_api.asyncio.sleep", _instant)
    fake.product_status = [503]
    assert len(await client.products("milk", STORE)) == 2
    fake.product_status = [429]
    before = fake.count("GET", "/products")
    with pytest.raises(KrogerRateLimited):
        await client.products("milk", STORE)
    assert fake.count("GET", "/products") == before + 1        # no retry on 429
    await client.aclose()


async def _instant(_s):
    return None


async def test_errors_never_contain_credentials(fake, client):
    fake.product_status = [400]
    with pytest.raises(Exception) as e:
        await client.products("milk", STORE)
    text = str(e.value) + repr(e.value)
    assert CLIENT_SECRET not in text and CLIENT_ID not in text and "app-1" not in text
    assert "app-" not in repr(client._app_token)
    await client.aclose()


# --- store selection --------------------------------------------------------------------------------------

async def test_nearest_store_that_sells_online_is_chosen(client):
    site = KrogerSite(client, spec(), "run_x")
    assert await site.list_stores() == [(STORE, "Kroger - Mt Zion (1818 Airport Plz, Decatur)")]  # Ruler skipped
    await client.aclose()


async def test_configured_location_overrides_zip(client, monkeypatch):
    monkeypatch.setenv("KROGER_LOCATION_ID", STORE)
    get_settings.cache_clear()
    stores = await KrogerSite(client, spec(), "run_x").list_stores()
    assert stores[0][0] == STORE
    monkeypatch.setenv("KROGER_LOCATION_ID", "99999999")
    get_settings.cache_clear()
    with pytest.raises(KrogerStoreNotFound):
        await KrogerSite(client, spec(), "run_x").list_stores()
    await client.aclose()


async def test_no_online_store_in_radius_is_a_clear_error(client, monkeypatch):
    LOCATIONS_BACKUP = list(LOCATIONS)
    LOCATIONS[:] = [LOCATIONS[0]]                                 # only the Ruler store nearby
    try:
        with pytest.raises(KrogerStoreNotFound, match="61820"):
            await KrogerSite(client, spec(), "run_x").list_stores()
    finally:
        LOCATIONS[:] = LOCATIONS_BACKUP
        await client.aclose()


# --- PKCE, state, token storage ---------------------------------------------------------------------------

def test_pkce_verifier_and_challenge():
    v = new_verifier()
    assert 43 <= len(v) <= 128 and all(c.isalnum() or c in "-._~" for c in v)
    # RFC 7636 appendix B test vector
    assert challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_state_is_single_use_and_expires():
    logins = PendingLogins(ttl_s=60)
    state, challenge = logins.start("user_default")
    assert logins.take(state) is not None
    assert logins.take(state) is None                             # used once
    assert logins.take("") is None and logins.take("forged") is None
    old, _ = logins.start("user_default")
    logins._items[old].created -= 61
    assert logins.take(old) is None                               # expired


def test_authorize_url_has_pkce_and_no_secret(client):
    url = client.authorize_url("st4te", "ch4llenge")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://kroger.test/v1/connect/oauth2/authorize?")
    assert q == {"scope": "cart.basic:write", "response_type": "code", "client_id": CLIENT_ID,
                 "redirect_uri": REDIRECT, "state": "st4te", "code_challenge": "ch4llenge",
                 "code_challenge_method": "S256"}
    assert CLIENT_SECRET not in url


def test_token_file_is_private():
    connect()
    store = TokenStore("user_default")
    assert stat.S_IMODE(os.stat(store.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(store.dir).st_mode) == 0o700
    assert store.connected()
    store.clear()
    assert not store.connected()


async def test_expired_access_token_is_refreshed_and_rotation_saved(fake, client):
    connect(access="cust-1", refresh="refresh-1", expires_in=10)  # inside the safety margin
    assert await customer_token(client, "user_default") == "cust-2"
    saved = TokenStore("user_default").load()
    assert saved.access_token == "cust-2" and saved.refresh_token == "refresh-2"
    assert await customer_token(client, "user_default") == "cust-2"  # fresh now: no second refresh
    assert fake.count("POST", "/connect/oauth2/token") == 1
    await client.aclose()


async def test_refused_refresh_forgets_tokens(fake, client):
    connect(expires_in=10)
    fake.refresh_ok = False
    with pytest.raises(KrogerAuthRequired):
        await customer_token(client, "user_default")
    assert TokenStore("user_default").load() is None
    with pytest.raises(KrogerAuthRequired):
        await customer_token(client, "user_default")              # never connected
    await client.aclose()


# --- the callback endpoint --------------------------------------------------------------------------------

@pytest.fixture
def api(fake):
    app = create_app()
    with TestClient(app) as tc:
        app.state.kroger_client = KrogerClient(get_settings(), transport=httpx.MockTransport(fake.handler))
        yield tc, app


def test_login_redirects_to_kroger_with_state_and_challenge(api):
    tc, app = api
    resp = tc.get("/kroger/login", follow_redirects=False)
    assert resp.status_code == 302 and resp.headers["cache-control"] == "no-store"
    q = {k: v[0] for k, v in parse_qs(urlparse(resp.headers["location"]).query).items()}
    assert q["code_challenge_method"] == "S256" and q["redirect_uri"] == REDIRECT and len(q["state"]) >= 32
    pending = app.state.kroger_logins._items[q["state"]]
    assert challenge_for(pending.verifier) == q["code_challenge"]


def test_callback_stores_tokens_and_never_shows_them(api, fake):
    tc, app = api
    q = parse_qs(urlparse(tc.get("/kroger/login", follow_redirects=False).headers["location"]).query)
    resp = tc.get("/kroger/callback", params={"code": "good-code", "state": q["state"][0]})
    assert resp.status_code == 200 and "Kroger connected" in resp.text
    assert "cust-1" not in resp.text and "refresh-1" not in resp.text and CLIENT_SECRET not in resp.text
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert TokenStore("user_default").load().access_token == "cust-1"
    exchange = [r for r in fake.requests if b"authorization_code" in r.content][0]
    assert b"code_verifier=" in exchange.content
    status = tc.get("/api/kroger/status").json()
    assert status == {"configured": True, "connected": True, "location_id": None, "modality": "PICKUP"}
    # the same state can't be used twice
    again = tc.get("/kroger/callback", params={"code": "good-code", "state": q["state"][0]})
    assert again.status_code == 400
    assert tc.post("/api/kroger/disconnect").json() == {"connected": False}
    assert tc.get("/api/kroger/status").json()["connected"] is False


def test_callback_rejects_unknown_state_without_calling_kroger(api, fake):
    tc, _ = api
    resp = tc.get("/kroger/callback", params={"code": "good-code", "state": "forged"})
    assert resp.status_code == 400 and fake.count("POST", "/connect/oauth2/token") == 0
    assert TokenStore("user_default").load() is None


def test_callback_handles_denied_and_bad_code(api):
    tc, _ = api
    q = parse_qs(urlparse(tc.get("/kroger/login", follow_redirects=False).headers["location"]).query)
    denied = tc.get("/kroger/callback", params={"error": "access_denied", "state": q["state"][0]})
    assert denied.status_code == 400 and "cancelled" in denied.text
    q = parse_qs(urlparse(tc.get("/kroger/login", follow_redirects=False).headers["location"]).query)
    bad = tc.get("/kroger/callback", params={"code": "stale", "state": q["state"][0]})
    assert bad.status_code == 400 and TokenStore("user_default").load() is None


def test_status_when_not_configured(api, monkeypatch):
    tc, _ = api
    monkeypatch.setenv("KROGER_CLIENT_SECRET", "")
    get_settings.cache_clear()
    assert tc.get("/api/kroger/status").json()["configured"] is False
    assert tc.get("/kroger/login", follow_redirects=False).status_code == 503


# --- submitting to the cart -------------------------------------------------------------------------------

async def staged_site(client, run_id="run_k1"):
    await db.init_db()
    site = KrogerSite(client, spec(), run_id)
    await site.list_stores()
    rice = await site.search(STORE, "basmati rice", "basmati_rice")
    tofu = await site.search(STORE, "tofu", "tofu")
    await site.add(STORE, "basmati rice", rice[0].name, 2)
    await site.add(STORE, "tofu", tofu[1].name, 3)
    await site.add(STORE, "tofu", tofu[1].name, 3)               # repeated call: not added twice
    return site


async def test_nothing_is_sent_without_a_yes(fake, client):
    connect()
    site = await staged_site(client)
    ask, asked = asker({"kroger_cart_approval": "no"})
    notes = await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 0
    assert asked[0][0] == "kroger_cart_approval" and "× 2" in asked[0][1] and "$3.78" in asked[0][1]
    assert any("Nothing was added" in n for n in notes)
    assert await site.cart_lines(STORE) == []
    assert {r["status"] for r in (await db.kroger_submissions("run_k1")).values()} == {"declined"}
    await client.aclose()


async def test_approved_list_is_sent_once_as_one_batch(fake, client):
    connect()
    site = await staged_site(client)
    ask, _ = asker({"kroger_cart_approval": "yes"})
    notes = await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 1
    assert fake.cart_bodies[0] == {"items": [{"upc": "0001111089875", "quantity": 2, "modality": "PICKUP"},
                                             {"upc": "0001111091342", "quantity": 3, "modality": "PICKUP"}]}
    lines = await site.cart_lines(STORE)
    assert [(e.name, e.quantity, e.line_price) for e in lines] == [
        ("Kroger Enriched Long Grain White Rice", 2.0, 3.78), ("Simple Truth Organic Extra Firm Tofu", 3.0, 5.97)]
    assert any("can't show the cart" in n for n in notes)
    with pytest.raises(RuntimeError):
        await site.submit(ask, no_emit, "run_k1")                 # one submit per shop step
    with pytest.raises(LookupError):
        await site.add(STORE, "tofu", lines[1].name, 1)            # nothing can be staged after sending

    # The same run again (e.g. the shop step repeated): nothing is sent twice.
    again = await staged_site(client)
    notes = await again.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 1
    assert any("not sent again" in n for n in notes)
    assert len(await again.cart_lines(STORE)) == 2                 # still reported as accepted earlier

    # A different run is warned that earlier items may still be in the cart.
    other = await staged_site(client, run_id="run_k2")
    ask2, asked2 = asker({"kroger_cart_approval": "no"})
    notes = await other.submit(ask2, no_emit, "run_k2")
    assert any("Earlier MealCart runs sent 2" in n for n in notes)
    await client.aclose()


@pytest.mark.parametrize("answer,outcome", [
    (500, "unknown"), (httpx.ReadTimeout("slow"), "unknown"), (httpx.RemoteProtocolError("dropped"), "unknown"),
    (400, "rejected"), (429, "not_sent"),
])
async def test_uncertain_or_refused_adds_are_never_retried(fake, client, answer, outcome):
    connect()
    site = await staged_site(client)
    fake.cart_answers = [answer]
    ask, _ = asker({"kroger_cart_approval": "yes"})
    await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 1
    assert {r["status"] for r in (await db.kroger_submissions("run_k1")).values()} == {outcome}
    assert await site.cart_lines(STORE) == []                      # only accepted items count as sent
    if outcome == "unknown":                                       # and an unknown outcome blocks a resend
        again = await staged_site(client)
        await again.submit(ask, no_emit, "run_k1")
        assert fake.count("PUT", "/cart/add") == 1
    await client.aclose()


async def test_connection_never_made_is_retried_once(fake, client, monkeypatch):
    monkeypatch.setattr("app.shopping.kroger_api.asyncio.sleep", _instant)
    connect()
    site = await staged_site(client)
    fake.cart_answers = [httpx.ConnectError("refused"), 204]
    ask, _ = asker({"kroger_cart_approval": "yes"})
    await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 2 and len(await site.cart_lines(STORE)) == 2
    await client.aclose()


async def test_401_refreshes_the_customer_token_and_sends_once_more(fake, client):
    connect()
    site = await staged_site(client)
    fake.cart_answers = [401, 204]
    ask, _ = asker({"kroger_cart_approval": "yes"})
    await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 2
    assert [r.headers["authorization"] for r in fake.requests if r.url.path == "/v1/cart/add"] == \
        ["Bearer cust-1", "Bearer cust-2"]
    assert len(await site.cart_lines(STORE)) == 2
    await client.aclose()


async def test_disconnected_customer_means_nothing_sent(fake, client):
    site = await staged_site(client)                               # never connected
    ask, _ = asker({"kroger_cart_approval": "yes"})
    notes = await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 0 and any("Nothing was sent" in n for n in notes)
    assert {r["status"] for r in (await db.kroger_submissions("run_k1")).values()} == {"not_sent"}
    await client.aclose()


async def test_token_service_down_before_send_is_not_sent(fake, client, monkeypatch):
    connect(expires_in=10)                                         # needs a refresh first
    site = await staged_site(client)
    real = fake.handler

    def down(request):
        if request.url.path.endswith("/token") and b"refresh_token" in request.content:
            raise httpx.ConnectError("token service down")
        return real(request)
    client.transport = httpx.MockTransport(down)
    client._http = None
    ask, _ = asker({"kroger_cart_approval": "yes"})
    notes = await site.submit(ask, no_emit, "run_k1")
    assert fake.count("PUT", "/cart/add") == 0 and any("Nothing was sent" in n for n in notes)
    assert {r["status"] for r in (await db.kroger_submissions("run_k1")).values()} == {"not_sent"}
    assert TokenStore("user_default").load() is not None           # a network error doesn't forget the sign-in
    await client.aclose()


async def test_open_kroger_asks_to_connect_and_stops_on_cancel(client):
    ask, asked = asker({"kroger_connect": "cancel"})
    with pytest.raises(KrogerAuthRequired):
        async with open_kroger(spec(), ask, "run_k1", client=client):
            pass
    assert asked[0][0] == "kroger_connect"
    connect()
    ask, asked = asker({})
    async with open_kroger(spec(), ask, "run_k1", client=KrogerClient(get_settings(), transport=client.transport)) as s:
        assert s.modality == "PICKUP" and s.run_id == "run_k1"
    assert asked == []


# --- the whole shop step with the real shopper ------------------------------------------------------------

async def test_fill_cart_with_kroger_end_to_end(fake, client):
    await db.init_db()
    connect()
    groceries = GroceryList(items=[GroceryItem(name="basmati_rice", total_grams=1400, purchase_qty="≈ 3 lb"),
                                   GroceryItem(name="tofu", total_grams=700, purchase_qty="≈ 1.5 lb"),
                                   GroceryItem(name="saffron", total_grams=2, purchase_qty="1 small pack")])
    llm = ScriptedLLM({"pick": [shopper.Picks(picks=[shopper.Pick(item="basmati_rice", index=0),
                                                     shopper.Pick(item="tofu", index=0),  # the in-stock tofu
                                                     ])]})
    ask, asked = asker({"kroger_cart_approval": "yes"})
    messages = []

    async def emit(e):
        messages.append(e.get("message", ""))
    site = KrogerSite(client, spec(), "run_e2e")
    report, complete = await shopper.fill_cart(spec(), week(rough_day()), groceries, site=site, llm=llm,
                                               lookup=fake_lookup, ask=ask, emit=emit, run_id="run_e2e")
    assert [p for p, _ in llm.calls] == ["pick"]                   # one store: no store-choice LLM call
    assert fake.count("PUT", "/cart/add") == 1
    # The out-of-stock Super Firm tofu is never shown, so index 0 is the in-stock Extra Firm (14 oz, 2 packs).
    assert fake.cart_bodies[0]["items"] == [{"upc": "0001111089875", "quantity": 2, "modality": "PICKUP"},
                                            {"upc": "0001111091342", "quantity": 2, "modality": "PICKUP"}]
    assert report.retailer == "kroger" and report.cart_verified is False and not complete
    assert [ln.product_name for ln in report.lines] == ["Kroger Enriched Long Grain White Rice",
                                                        "Simple Truth Organic Extra Firm Tofu"]
    assert report.subtotal_usd == 3.78 + 3.98
    assert {c.item: c.covered for c in report.coverage} == {"basmati_rice": True, "tofu": True, "saffron": False}
    assert any(m.startswith("Selected at Kroger - Mt Zion") for m in messages)
    assert not any(m.startswith("Added") for m in messages)
    assert [k for k, _ in asked] == ["kroger_cart_approval"]
    await client.aclose()


# --- the API: choosing a retailer -------------------------------------------------------------------------

def test_create_run_validates_retailer(monkeypatch):
    from test_api_run import SPEC, World
    world = World(login_code=False)
    app = create_app(world.deps())
    with TestClient(app) as tc:
        body = dict(SPEC)
        assert tc.post("/api/runs", json={**body, "retailer": "walmart"}).status_code == 422
        assert tc.post("/api/runs", json={**body, "retailer": "kroger"}).status_code == 400  # no adapter in deps
    deps = world.deps()
    deps.open_retailers = {"kroger": lambda *a: None}
    monkeypatch.setenv("KROGER_CLIENT_ID", "")
    get_settings.cache_clear()
    with TestClient(create_app(deps)) as tc:
        resp = tc.post("/api/runs", json={**SPEC, "retailer": "kroger"})
        assert resp.status_code == 400 and "isn't set up" in resp.json()["detail"]


async def test_shop_node_never_falls_back_to_instacart():
    from app.graph import nodes
    from app.models import GroceryList as GL
    await db.init_db()
    run_id = await db.create_run("user_default", spec().model_dump(), "kroger")
    opened = []

    def instacart(*a):
        opened.append("instacart")
        raise AssertionError("must not open Instacart for a Kroger run")
    config = {"configurable": {"llm": None, "lookup": fake_lookup, "ask": None, "open_site": instacart,
                               "open_retailers": {}}}
    state = {"run_id": run_id, "spec": spec(), "retailer": "kroger", "grocery_list": GL(items=[]),
             "meal_plan": week(rough_day())}
    with pytest.raises(nodes.UnknownRetailerError):
        await nodes.shop(state, config)
    assert opened == []
    assert (await db.get_run(run_id))["retailer"] == "kroger"


def test_kroger_run_through_the_api_and_websocket(fake):
    """Plan → approve list → approve the Kroger batch → one PUT; Instacart never opened."""
    from test_api_run import ITEMS, SPEC, World, receive_until
    for n, item in enumerate(ITEMS):
        fake.catalog[(STORE, item.replace("_", " "))] = [product(f"{1111000 + n:013d}", f"Kroger {item}", "2 lb", 4.0)]
    connect()
    world = World(login_code=False)
    deps = world.deps()

    @asynccontextmanager
    async def open_k(spec_, ask, run_id):
        kc = KrogerClient(get_settings(), transport=httpx.MockTransport(fake.handler))
        async with open_kroger(spec_, ask, run_id, client=kc) as site:
            site.batch_size = 10          # one pick call for all 7 items, matching World's scripted LLM
            yield site
    deps.open_retailers = {"kroger": open_k}
    with TestClient(create_app(deps)) as tc:
        resp = tc.post("/api/runs", json={**SPEC, "retailer": "kroger"})
        assert resp.status_code == 200 and resp.json()["retailer"] == "kroger"
        run_id = resp.json()["run_id"]
        with tc.websocket_connect(f"/api/runs/{run_id}/events") as ws:
            receive_until(ws, "plan.ready")
            approval, _ = receive_until(ws, "hitl.required")
            assert approval["kind"] == "plan_approval" and "Kroger cart" in approval["prompt"]
            ws.send_json({"type": "hitl.response", "kind": "plan_approval", "value": "approved"})
            batch, _ = receive_until(ws, "hitl.required")
            assert batch["kind"] == "kroger_cart_approval" and "7 items" in batch["prompt"]
            assert fake.count("PUT", "/cart/add") == 0          # nothing sent before the customer's yes
            ws.send_json({"type": "hitl.response", "kind": "kroger_cart_approval", "value": "yes",
                          "event_id": batch["event_id"]})
            done, _ = receive_until(ws, "cart.ready")
        report = done["report"]
        assert report["retailer"] == "kroger" and report["cart_verified"] is False
        assert len(report["lines"]) == 7 and all(c["covered"] for c in report["coverage"])
        run = tc.get(f"/api/runs/{run_id}").json()
        assert run["retailer"] == "kroger" and run["status"] == "cart_ready"
    assert fake.count("PUT", "/cart/add") == 1 and len(fake.cart_bodies[0]["items"]) == 7
    assert world.launches == 0                                    # Instacart was never opened
    # no token in the database or checkpoints
    for path in (get_settings().database_path, get_settings().checkpoint_path):
        raw = open(path, "rb").read()
        assert b"cust-1" not in raw and b"refresh-1" not in raw and CLIENT_SECRET.encode() not in raw


def test_access_log_never_shows_the_oauth_code():
    import logging
    from app.api.kroger import RedactCallbackQuery
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1:5", "GET", "/kroger/callback?code=SECRETCODE&state=S", "1.1", 200), None)
    assert RedactCallbackQuery().filter(record)
    assert "SECRETCODE" not in record.getMessage() and "/kroger/callback?<redacted>" in record.getMessage()
    other = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                              ("127.0.0.1:5", "GET", "/api/kroger/status", "1.1", 200), None)
    RedactCallbackQuery().filter(other)
    assert "/api/kroger/status" in other.getMessage()
    assert any(isinstance(f, RedactCallbackQuery) for f in logging.getLogger("uvicorn.access").filters)
