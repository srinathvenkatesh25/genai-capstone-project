# Install and run MealCart (Prompt-to-Plate working implementation)

MealCart plans a week of meals to your calorie and protein targets, checks every day against USDA
nutrition data, and fills your Instacart or Kroger cart. **It never checks out.** You do that yourself.
It runs on your own Mac for one user.

## What you need

- macOS with **Google Chrome** installed (the app drives your real Chrome)
- **Python 3.11** and **Node 20+**
- An Instacart account **with no saved payment card**, and/or a Kroger account (optional)
- Free API keys:
  - **Gemini** (plans the meals): https://aistudio.google.com/apikey
  - **USDA FoodData Central** (nutrition data): https://api.data.gov/signup/
  - Optional: **Kroger** developer app (see "Kroger" below); **Groq**, **Cerebras** or **DeepSeek** as extra backups

## Setup (once), from the repository root

```bash
cd app
python3.11 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
playwright install chromium      # only the tests use this; the app itself drives your installed Chrome
cp .env.example .env              # first time only; never overwrite an existing .env
(cd frontend && npm ci)
```

Open `app/.env` and fill in `LLM_API_KEY` (your Gemini key) and `USDA_API_KEY`.
Keys stay in `.env`, which git ignores. Never put a key anywhere else.

Recommended model order (quality first; Flash Lite only as the last resort). Leave Groq out: its free tier
(8,000 tokens per minute) rejects full-week plans and repairs with HTTP 413.

```bash
LLM_MODEL=gemini-3.6-flash
LLM_FALLBACKS=gemini-3.5-flash,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash-lite
LLM_SHORT_TASKS_FIRST=gemini-3.6-flash
```

Sign in to Instacart once, in the app's own Chrome profile (stored in `app/profiles/`, git-ignored):

```bash
python scripts/login.py --manual  # sign in yourself in the Chrome window that opens
python scripts/login.py --check   # later: is the saved session still valid?
```

Sign in with **email and the emailed code (or password)**. "Continue with Google" is refused in this
automated browser. Don't close the window; the script closes it once you are signed in.

### Kroger (optional)

1. Register an app at https://developer.kroger.com with the Products, Locations and Cart APIs, the scopes
   `product.compact` and `cart.basic:write`, and the redirect URI `http://localhost:8000/kroger/callback`.
2. Put `KROGER_CLIENT_ID`, `KROGER_CLIENT_SECRET` and `KROGER_REDIRECT_URI` in `app/.env`. Optionally set
   `KROGER_LOCATION_ID` (an 8-character store id); otherwise the nearest store to your ZIP that sells online is used.
3. In the app choose **Where to shop → Kroger → Connect Kroger** and sign in on kroger.com. Tokens are kept on
   the server in `app/profiles/` (git-ignored), never in the page.

Kroger's API can add to a cart but cannot read or empty it, so MealCart asks you to approve the exact list,
sends it once, and marks the cart as "sent, not verified". Check it on kroger.com before checking out.

## Run

Two terminals, both starting in `app/`. Don't add `--reload` to uvicorn: it would kill a run mid-shop.

```bash
# terminal 1: the server (no access log, so sign-in codes never reach a log)
source .venv/bin/activate
uvicorn app.main:app --app-dir backend --no-access-log

# terminal 2: the page
cd frontend && npm run dev
```

Open http://localhost:3000. After changing backend code, restart terminal 1 (when no run is in progress).

## Try it (about 5 minutes)

1. Check the targets (defaults: 2,200 kcal, 140 g protein) and click **Plan my week**.
2. Open **Activity** (right edge) to watch the AI plan, software size portions, and the checks run.
3. On **Meals**, click any meal to see its calories, protein, ingredients and steps. Try **Swap this meal**.
4. **Confirm meals**, untick anything you already have, then **Confirm list and fill my cart**.
5. Review the cart (needed vs in cart, price) and check out yourself. With Kroger you first approve the exact
   list before anything is sent.

## Tests

From the repository root (they use a fake AI, fake store and offline USDA table; no keys needed. The Chrome tests need `playwright install chromium` once):

```bash
pip install -r app/requirements.txt && playwright install chromium   # once
pytest -q --ignore=tests/test_session.py   # about 20 s
pytest -q                                  # adds real headless-Chrome tests, about 75 s
```

Frontend checks: `cd app/frontend && npx next typegen && npx tsc --noEmit && npx eslint .` (Next generates some types, so run `typegen` once first).

## Configuration

Everything is in `app/.env` (see `app/.env.example`). Model order, timeouts and prompts are documented in
[`prompts/`](prompts/README.md). `BROWSER_MODE` is `auto` (hidden, a window opens only to sign in),
`hidden` or `visible`.

## Troubleshooting

| What you see | What to do |
|---|---|
| "Can't reach the MealCart server" | Terminal 1 isn't running. Start it again. |
| A backend fix doesn't apply | The server doesn't reload itself. Restart terminal 1. |
| "quota used up. Switching to ..." | Normal. Free tiers cap each model; the run continues on the next one. |
| "You're not signed in to Instacart" | Run `python scripts/login.py --manual` and sign in by email. |
| "Kroger isn't connected" | Click **Connect Kroger** on the form and finish the kroger.com sign-in. |
| "Instacart asked for a human check" | Set `BROWSER_MODE=visible`, restart the server and solve the CAPTCHA in the window. |
| "Another run is already using the Instacart browser" | Wait for it to finish, or close its Chrome window. |
