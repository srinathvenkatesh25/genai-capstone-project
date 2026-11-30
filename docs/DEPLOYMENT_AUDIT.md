# Public deployment audit (MealCart: Next.js + FastAPI)

> **Update: deployed.** The Kroger version is live at [mealcart-tau.vercel.app](https://mealcart-tau.vercel.app)
> (Vercel page, Render API, Supabase Postgres and Auth). It adds what this audit said was missing: sign-in per
> user, per-user data with row-level security, and the Kroger API in place of local Chrome. Source:
> [`deployed/`](../deployed/README.md). The audit below describes
> `app/` (the evaluated, local Instacart version) and is kept as written.

**Status: NOT DEPLOYED. No public URL has been created or verified.** This document audits what a public
deployment needs and recommends the fastest viable path. Do not describe the app as deployed until a URL has been
opened from a device outside this Mac and a plan has completed end to end through it. A static page of the
Checkpoint 2 clickthrough prototype (`prototype/`), for example on GitHub Pages, is **not** a deployment of the
current application. The Kroger integration added after this audit changes nothing here: it also runs on the
owner's machine, and its OAuth redirect URI is registered for `localhost`.

## What the code requires (checked in the repository, commit `57d3daa`)

| Requirement | Evidence | Consequence for public hosting |
|---|---|---|
| Frontend reaches the backend through `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`); WebSocket URL derived from it | `app/frontend/lib/api.ts` | Configurable without code changes. `NEXT_PUBLIC_*` values are inlined at build time, so rebuild or restart after setting it |
| Backend CORS allow-list from `WEB_ORIGINS` (default localhost:3000); only GET/POST | `app/backend/app/main.py`, `config.py` | Set `WEB_ORIGINS` to the public frontend origin. No code change |
| Run state and pause answers held **in memory** (`RunRegistry`), plus SQLite files | `graph/registry.py`, `db.py` | Exactly **one** backend process, no autoscaling, no `--reload`. SQLite needs a persistent disk or is lost on restart |
| Shopping launches the user's installed **Google Chrome** (`channel="chrome"`) with a persistent, signed-in Instacart profile, using `fcntl` file locks | `shopping/session.py` | Not portable to a typical cloud container: Chrome is not installed, sign-in is interactive (`scripts/login.py`), and Instacart may challenge datacenter IPs |
| **No user authentication**; single-user design | `docs/safety_privacy.md` ("Exposing it to a network would need authentication first") | Anyone with the URL could spend the API quota and, if shopping is reachable, add items to the owner's Instacart cart (checkout remains impossible: no checkout path, and the guard blocks it) |
| API keys in `app/.env` | `config.py` | They must stay server-side. Never put them in a `NEXT_PUBLIC_*` variable |

Tools present on this Mac: `ngrok` (Homebrew). Not installed: `cloudflared`, `vercel`, `flyctl`, `docker`.

## Options

| Option | Code changes | Shopping works | Time | Main risk |
|---|---|---|---|---|
| **1. Live local demo** (current setup; screen-share or a recording) | none | yes | minutes | none new |
| **2. Temporary tunnel from this Mac** (ngrok, protected) | none (env vars only) | yes, on the owner's machine | ~30–60 min | public access to an unauthenticated app; must be access-protected and time-limited |
| 3. Cloud: frontend on Vercel + backend container (Render/Fly/Railway) | Dockerfile + config; for safety, also an auth layer and a planning-only switch | no (no signed-in Chrome) | 0.5–2 days | quota abuse without auth; SQLite persistence; single instance |

## Recommendation

**For the Checkpoint 4 demonstration: Option 1.** It is the only path that shows the full plan → approval →
cart flow without new risk. If the course requires a public URL, use **Option 2 for the presentation window
only**:

1. Start the backend and frontend as in `app/INSTALL.md`.
2. Open an HTTPS tunnel to port 8000 (backend) and one to port 3000 (frontend) with ngrok. Check the endpoint
   limit on your ngrok plan.
3. Restart the backend with `WEB_ORIGINS=<frontend tunnel origin>`.
4. Restart the frontend with `NEXT_PUBLIC_API_URL=<backend tunnel URL>`.
5. **Protect both endpoints** with ngrok access control (e.g. basic auth or an OAuth/IP policy, if your plan
   supports it), and share credentials only with graders.
6. **Verify** from another device (a phone on cellular data): the page loads, a plan completes, and the Activity
   feed streams (the WebSocket works through the tunnel). ngrok's free plan can show a browser warning page that
   may interfere with API calls; confirm this end to end. Only then record the URL as deployed.
7. Close the tunnels after the presentation, and consider removing the saved payment card from the Instacart
   account (already a project rule).

Option 3 is future work. A safe public deployment needs, at minimum: authentication, a server-side planning-only
mode (no browser automation), per-user rate limits, persistent storage, and secrets in the host's secret manager.
These are code and infrastructure changes outside the Checkpoint 4 evaluation scope.
