"""Connect a Kroger account: the OAuth redirect, the registered callback, status and disconnect.

GET  /kroger/login       → 302 to Kroger's sign-in page (PKCE + one-time state). Open it in a new tab.
GET  /kroger/callback    → the redirect URI registered with Kroger (KROGER_REDIRECT_URI). Checks the state,
                           exchanges the code with the PKCE verifier, stores the tokens server side, and shows
                           a small "connected, close this tab" page. Tokens never reach the browser.
GET  /api/kroger/status  → {configured, connected, location_id, modality}. No token data.
POST /api/kroger/disconnect → forget the stored tokens.

The callback page has no-store caching and no-referrer, so the one-time code in its URL isn't kept or leaked.
"""

import html
import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import get_settings
from app.shopping.kroger_api import KrogerAuthRequired, KrogerClient, KrogerError
from app.shopping.kroger_auth import PendingLogins, TokenStore

log = logging.getLogger(__name__)
router = APIRouter()


class RedactCallbackQuery(logging.Filter):
    """Keep Kroger's one-time sign-in code and state out of uvicorn's access log, which prints each request's
    full path. (Start uvicorn with --no-access-log to drop access lines altogether.)"""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) \
                and args[2].startswith("/kroger/callback?"):
            record.args = (*args[:2], "/kroger/callback?<redacted>", *args[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(RedactCallbackQuery())

NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def _pending(request: Request) -> PendingLogins:
    if not hasattr(request.app.state, "kroger_logins"):
        request.app.state.kroger_logins = PendingLogins()
    return request.app.state.kroger_logins


def _client(request: Request) -> KrogerClient:
    """Tests put a client with a mock transport on app.state; the real server builds one per request."""
    return getattr(request.app.state, "kroger_client", None) or KrogerClient(get_settings())


def _page(title: str, message: str, status: int = 200) -> HTMLResponse:
    app_url = html.escape(get_settings().web_origins.split(",")[0].strip())
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer">
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1.5rem;color:#1d1d1f}}
h1{{font-size:1.4rem}}a{{color:#2a6f4f}}</style></head>
<body><h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>
<p><a href="{app_url}" rel="noreferrer">Back to MealCart</a></p></body></html>"""
    return HTMLResponse(body, status_code=status, headers=NO_STORE)


@router.get("/kroger/login")
async def kroger_login(request: Request):
    settings = get_settings()
    if not settings.kroger_configured:
        return _page("Kroger isn't set up", "Add KROGER_CLIENT_ID, KROGER_CLIENT_SECRET and KROGER_REDIRECT_URI to "
                     "app/.env, restart the MealCart server, and try again.", 503)
    state, challenge = _pending(request).start(settings.single_user_id)
    return RedirectResponse(_client(request).authorize_url(state, challenge), status_code=302, headers=NO_STORE)


@router.get("/kroger/callback")
async def kroger_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    login = _pending(request).take(state)   # used once, whatever happens next
    if error:
        return _page("Kroger sign-in cancelled", f"Kroger said: {error[:80]}. Nothing was connected. You can close "
                     "this tab and try Connect Kroger again.", 400)
    if login is None:
        return _page("This sign-in link isn't valid", "It expired, was already used, or wasn't started from this "
                     "MealCart server. Close this tab and click Connect Kroger again.", 400)
    if not code:
        return _page("Kroger didn't send a code", "Close this tab and click Connect Kroger again.", 400)
    client = _client(request)
    try:
        tokens = await client.exchange_code(code, login.verifier)
    except KrogerAuthRequired:
        return _page("Kroger didn't accept the sign-in", "The code expired or didn't match. Close this tab and "
                     "click Connect Kroger again.", 400)
    except KrogerError as e:
        log.warning("Kroger code exchange failed: %s", e)   # message carries no secrets (see kroger_api)
        return _page("Couldn't reach Kroger", "Kroger's sign-in service didn't answer. Try Connect Kroger again "
                     "in a minute.", 502)
    finally:
        if not hasattr(request.app.state, "kroger_client"):
            await client.aclose()
    TokenStore(login.user_id).save(tokens)
    return _page("Kroger connected", "MealCart can now add approved items to your Kroger cart. It will always ask "
                 "you first, and it can never check out. You can close this tab.")


@router.get("/api/kroger/status")
async def kroger_status() -> dict:
    settings = get_settings()
    return {
        "configured": settings.kroger_configured,
        "connected": settings.kroger_configured and TokenStore(settings.single_user_id).connected(),
        "location_id": settings.kroger_location_id or None,
        "modality": settings.kroger_modality.upper(),
    }


@router.post("/api/kroger/disconnect")
async def kroger_disconnect() -> dict:
    TokenStore(get_settings().single_user_id).clear()
    return {"connected": False}
