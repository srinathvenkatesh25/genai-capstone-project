"""The customer's Kroger sign-in: OAuth 2.0 authorization code with PKCE (RFC 7636, S256 only).

Flow (all on this machine):
1. GET /kroger/login: make a random `state` and a PKCE verifier, keep them in memory for 10 minutes, and
   redirect the browser to Kroger's sign-in page with the state and the verifier's SHA-256 challenge.
2. The customer signs in on kroger.com and approves cart access (scope cart.basic:write).
3. Kroger redirects to KROGER_REDIRECT_URI (/kroger/callback) with ?code=…&state=…. The state must match one
   we issued, unexpired, and is used once. The code is exchanged together with the verifier.
4. The access and refresh tokens are stored server side only, in profiles/<user_id>/kroger_token.json (mode
   0600, directory 0700, gitignored). They are never sent to the web page, logged, or put in the database.

Access tokens last 30 minutes; refreshing returns a new refresh token too (Kroger rotates them), so the file
is rewritten atomically after every refresh.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.config import Settings, get_settings
from app.shopping.kroger_api import KrogerAuthRequired, KrogerClient, TokenSet

LOGIN_TTL_S = 600
MAX_PENDING = 10
TOKEN_FILE = "kroger_token.json"


def new_verifier() -> str:
    """43–128 URL-safe characters (RFC 7636 §4.1). 64 random bytes → 86 characters."""
    return secrets.token_urlsafe(64)


def challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass
class PendingLogin:
    verifier: str
    user_id: str
    created: float


@dataclass
class PendingLogins:
    """States issued by /kroger/login and not used yet. In memory: a server restart cancels a sign-in."""
    ttl_s: float = LOGIN_TTL_S
    _items: dict[str, PendingLogin] = field(default_factory=dict)

    def start(self, user_id: str) -> tuple[str, str]:
        """Returns (state, code_challenge)."""
        self._prune()
        while len(self._items) >= MAX_PENDING:
            self._items.pop(next(iter(self._items)))
        state, verifier = secrets.token_urlsafe(32), new_verifier()
        self._items[state] = PendingLogin(verifier, user_id, time.time())
        return state, challenge_for(verifier)

    def take(self, state: str) -> PendingLogin | None:
        """The login this state belongs to, once. Unknown, reused or expired states return None."""
        self._prune()
        return self._items.pop(state, None) if state else None

    def _prune(self) -> None:
        now = time.time()
        for s in [s for s, p in self._items.items() if now - p.created > self.ttl_s]:
            del self._items[s]


class TokenStore:
    """One user's Kroger tokens on disk, readable only by this OS user."""

    def __init__(self, user_id: str, settings: Settings | None = None):
        root = Path((settings or get_settings()).profile_root)
        self.dir = root / user_id
        self.path = self.dir / TOKEN_FILE

    def load(self) -> TokenSet | None:
        try:
            data = json.loads(self.path.read_text())
            return TokenSet(access_token=data["access_token"], expires_at=float(data["expires_at"]),
                            refresh_token=data.get("refresh_token"), scope=data.get("scope", ""))
        except (FileNotFoundError, KeyError, ValueError, TypeError):
            return None

    def save(self, tokens: TokenSet) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token,
                       "expires_at": tokens.expires_at, "scope": tokens.scope, "saved_at": time.time()}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def connected(self) -> bool:
        t = self.load()
        return t is not None and (t.fresh() or bool(t.refresh_token))


_refresh_locks: dict[str, asyncio.Lock] = {}


async def customer_token(client: KrogerClient, user_id: str, force_refresh: bool = False) -> str:
    """A valid customer access token, refreshing (and saving the rotated refresh token) when needed.

    Raises KrogerAuthRequired if the customer never connected or Kroger refuses the refresh token; in the
    second case the stored tokens are deleted, since they can't be used again.
    """
    store = TokenStore(user_id, client.settings)
    lock = _refresh_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        tokens = store.load()
        if tokens is None:
            raise KrogerAuthRequired("Kroger isn't connected. Click Connect Kroger and sign in.")
        if tokens.fresh() and not force_refresh:
            return tokens.access_token
        if not tokens.refresh_token:
            store.clear()
            raise KrogerAuthRequired("Your Kroger sign-in expired. Click Connect Kroger and sign in again.")
        try:
            new = await client.refresh(tokens.refresh_token)
        except KrogerAuthRequired:
            store.clear()
            raise
        if not new.refresh_token:          # keep the old one if Kroger didn't rotate it
            new.refresh_token = tokens.refresh_token
        store.save(new)
        return new.access_token
