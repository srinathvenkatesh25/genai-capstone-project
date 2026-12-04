# Prompt-to-Plate (MealCart): Reliable LLM Meal Planning with Grocery-Cart Automation

**IS 492 capstone, University of Illinois Urbana-Champaign, 2026. Checkpoint 4: Track B (Algorithmic Research).**

Prompt-to-Plate turns nutrition targets, allergies, diet, cooking time, equipment and pantry contents into a
validated meal plan, a grocery list and a filled cart. In its implementation, **MealCart**, an LLM proposes meals
while deterministic software sizes portions and checks every measurable constraint against USDA data. A person
approves the list before any store is touched, and MealCart **never checks out**.

Checkpoint 4 asks whether those deterministic layers actually make LLM meal planning reliable, and answers with
a 360-observation ablation study. **Final report: [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md).**

**Live app: [mealcart-tau.vercel.app](https://mealcart-tau.vercel.app)** (sign in with Google, connect Kroger; see §15).

## 1. Team members

| Member | Checkpoints 1–2 (summary) | Checkpoint 4 |
|---|---|---|
| Chantrice Santiago | Multi-agent planning research; proposal; prompting study; theory discussion | Four-record second review; live acceptance testing and verification of 22 cart product lines/quantities; nutrition, timing, budget and availability findings; Checkpoint 3 feedback and report/presentation alignment. Directed ChatGPT/Codex-assisted review and documentation (report §13). |
| Kanishka Gupta | Coaching and substitution research; technical feasibility; theory claim; feature prioritisation | Evaluation design, harness, benchmark, statistics, report, reproducibility; Kroger integration, sign-in and matching fixes, live testing (report §13) |
| Sneha Vyas | Meal-planning research; slides; speed-dating interviews; gap analysis | Final presentation (8 slides, speaker notes); Checkpoint 3 feedback in future work; second-reviewer confirmation of the manual review (report §13) |
| Srinath Venkatesh | Shopping-agent research; repository setup; prototype; design specification | Built MealCart (Checkpoint 3 app); Kroger version with store-aware planning; multi-user hosting and live deployment (`deployed/`, report §13) |

Individual reflections: [`reflections/`](reflections/) and [`validation/reflections/`](validation/reflections/).

## 2. Motivation and research question

Our Checkpoint 2 study of Claude, Copilot and Gemini found that LLMs write plausible meal plans but are
unreliable at nutrition arithmetic, simultaneous constraints and feasibility judgements
([`validation/GAP_ANALYSIS.md`](validation/GAP_ANALYSIS.md)).

**Research question:** does deterministic optimisation, validation and repair make LLM meal planning reliable,
and what does each layer contribute?

## 3. Current application capabilities

What the code in [`app/`](app/README.md) does today:
- **Planning:** 1–7 days of meals from a form or a sentence; swap any meal before approval.
- **Nutrition:** portions sized to daily calorie and protein targets; every day checked against USDA FoodData
  Central (calories ±5%, protein ±10 g).
- **Constraints:** allergies, restrictions, dislikes, equipment, realistic preparation time and variety; failing
  days are repaired by the LLM up to three times, then shown.
- **Grocery list and shopping:** consolidated in code, then Instacart or Kroger, always after approval.
- **Transparency:** an activity feed of every step, model switches and token use.

Not implemented: adherence tracking, behavioural learning or adaptive coaching
([`docs/feature-coverage.md`](docs/feature-coverage.md)).

## 4. System architecture and agentic workflow

A LangGraph state machine ([`docs/architecture.md`](docs/architecture.md),
[interactive diagram](docs/architecture.html)):

**intake → plan (LLM) → solve (optimiser) → validate ⇄ repair (LLM, ≤ 3 rounds) → consolidate → approve
(human) → shop**

The LLM proposes meals, repairs failing days and picks products; all arithmetic and every pass/fail check run
in Python. The run pauses for the human at plan approval and at sensitive shopping steps.

## 5. Technology stack

Python 3.11, FastAPI, LangGraph, SciPy, SQLite and httpx (backend); Next.js 16, React and TypeScript (frontend);
Gemini through an OpenAI-compatible client; USDA FoodData Central; Playwright with Chrome (Instacart) and the
Kroger Public API; pytest with a fake LLM, fake stores and an offline USDA table.

## 6. Instacart and Kroger integrations

| | Instacart | Kroger |
|---|---|---|
| Access | Browser automation in the app's own Chrome profile | Kroger Public API (Products, Locations, Cart) |
| Sign-in | Email sign-in once (`scripts/login.py --manual`); "Continue with Google" is refused in an automated browser | Customer OAuth 2.0 with PKCE and one-time state; tokens stored server-side only |
| Store choice | Up to 3 stores, chosen by the LLM | One store: `KROGER_LOCATION_ID` or the nearest store to the ZIP that sells online |
| Adding items | Added item by item, then read back from the cart | You approve the exact list, then **one** batch request |
| Verification | Cart read back and checked against the list | Kroger can't read carts: reported as "sent, not verified" |

Both offer only in-stock products, search equivalent names (dahi → plain yogurt) and use nutrition-checked
substitutes.

## 7. Human-in-the-loop approval and safety

- **Plan approval** before any store is contacted; meals can be swapped and list items unticked.
- **Kroger cart approval:** exact products, quantities and prices are shown before one submission; a ledger
  prevents duplicates, and uncertain requests are never retried.
- **No checkout path:** a guard blocks checkout and payment requests; the Kroger API only adds to the cart.
- **Secrets:** API keys only in git-ignored `app/.env`; sign-in answers never stored; OAuth codes kept out of logs.

Details: [`docs/safety_privacy.md`](docs/safety_privacy.md) and [`docs/observability.md`](docs/observability.md).

## 8. Checkpoint 4 evaluation methodology

An ablation of the Checkpoint 3 pipeline using unmodified production code (commit `57d3daa`):

| Config | Pipeline |
|---|---|
| **A** | Raw LLM plan |
| **B** | A + portion optimiser |
| **C** | B + validation and up to 3 repair rounds (stops at the approval gate) |
| **A_self** | Control: the LLM is told to hit the targets itself |

- **Design:** 30 synthetic scenarios (24 feasible, 3 conflicting, 3 infeasible by design) × 4 configurations ×
  3 repetitions = **360 observations**.
- **Pairing:** A, B and C share one planner call per scenario and repetition.
- **Model:** `gemini-3.5-flash-lite`, free tier, with fallbacks disabled.
- **Scoring:** an independent checker with its own arithmetic and allergen lexicon, using a frozen USDA snapshot.
- **Statistics:** scenario-level sign and Wilcoxon tests, bootstrap CIs, Wilson intervals, Holm correction.
- **Resources:** **320 requests**, **1,251,467 tokens**. **Shopping was never executed** in the benchmark.

Materials: [`docs/study_materials/`](docs/study_materials/EVALUATION_PROTOCOL.md) (protocol, metrics, error
taxonomy, dataset, pilot report, study log).

## 9. Quantitative results and key findings (benchmark)

| | A | B | C | A_self |
|---|---|---|---|---|
| Task success, feasible + conflicting (primary, intention-to-treat) | 0/81 | 12/81 (14.8%) | **71/81 (87.7%)**, 95% CI 78.7–93.2% | 0/81 |
| Task success, errors excluded | 0/81 | 12/81 | 71/80 (88.8%) | 0/81 |
| Impossible requests withheld | 0/9 | 0/9 | **9/9** | 0/9 |
| Mean \|calorie deviation\| | 12.63% | 1.86% | **0.94%** | 29.84% |
| Unsafe plans delivered | 1 | 1 | **0** | 1 |
| Median latency / tokens per plan | 6.35 s / 3,804 | 6.36 s / 3,804 | 12.64 s / 7,917 | 8.56 s / 3,903 |

- **The optimiser fixes the arithmetic:** calorie deviation fell by 10.8 points (95% CI −14.8 to −8.1).
- **Validation and repair fix what the optimiser can't see,** such as meal variety and realistic cooking time:
  +74.1 points of success (95% CI 63.0 to 84.0).
- **LLM self-arithmetic made accuracy worse.**
- **Verification agreement:** 359/360 records.

The [seven figures](docs/figures/) and their data are in `docs/figures/`.

## 10. Error analysis and limitations

- **Target missed:** C missed the pre-registered **95%** target. The remaining failures were:
  - preparation-time limits (5 runs);
  - one variety failure;
  - one boundary scenario with 64% of energy from protein (3 runs);
  - one provider "overloaded" error, kept and not re-run.
- **Allergen matching** works on ingredient names, not product labels. A known production lexicon gap (e.g.
  parmesan for a dairy allergy) never triggered, so its risk is unmeasured.
- **Infeasible scenarios are infeasible by design, not proven.** The original 2.44 kcal/g argument is not a strict
  lower bound (report §5.3).
- **Scope:** synthetic scenarios and one lightweight model.

### Live application testing (after the benchmark, not part of it)

- **Kroger:** a 7-day Indian plan submitted **16 of 21 items** to a real Kroger cart through the API (**HTTP
  204**, one batch, no duplicates).
  - The 5 misses (eggs, dahi, moong dal, toor dal, red chili powder) led to out-of-stock filtering, search
    aliases and substitutes.
  - A read-only re-check now finds eggs and plain yogurt. The dals and chili powder depend on substitutes.
- **Instacart:** a sign-in detection race was fixed and verified on a live session.
- **Models:** quality-first order, `gemini-3.6-flash` first and Flash Lite last; Groq excluded (its 8,000
  tokens-per-minute limit rejects full-week plans).

## 11. Installation and local execution

Full guide: [`app/INSTALL.md`](app/INSTALL.md). In short, from the repository root:

```bash
cd app && python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
cp .env.example .env            # first time only; add LLM_API_KEY and USDA_API_KEY (Kroger keys optional)
(cd frontend && npm ci)
python scripts/login.py --manual                               # Instacart sign-in, by email
uvicorn app.main:app --app-dir backend --no-access-log         # terminal 1
cd frontend && npm run dev                                     # terminal 2, then open http://localhost:3000
```

macOS with Google Chrome, Python 3.11 and Node 20+ are required.

## 12. Testing and reproducibility

From the repository root (no keys needed; fake AI and stores):

```bash
app/.venv/bin/python -m pytest -q                       # 317 app tests (incl. real headless Chrome)
app/.venv/bin/python -m pytest -q evaluation/tests      # 20 evaluation-harness tests
app/.venv/bin/python -m evaluation.verify_report        # 53 report numbers + 9 citations vs saved data
app/.venv/bin/python -m evaluation.make_figures         # regenerate figures and statistics
app/.venv/bin/python -m evaluation.run_benchmark --mode dry-run   # simulated benchmark, no API calls
cd app/frontend && npx tsc --noEmit && npx eslint .     # frontend checks
```

On the final commit: 317/317 app tests, 20/20 harness tests, 0 report-check failures. Raw and merged results,
including the four approved run databases, are in `evaluation/results/live/`; the study manifest is
[`evaluation/reproducibility/baseline_manifest.json`](evaluation/reproducibility/baseline_manifest.json). Live
re-runs spend free-tier quota; see [`evaluation/README.md`](evaluation/README.md).

## 13. Repository structure and documentation

`app/` (MealCart backend, frontend, prompts, scripts) · `deployed/` (the hosted Kroger version) · `tests/` · `evaluation/` (harness, results,
reproducibility) · `docs/` (report, figures, study materials) · `literature/`, `proposal/`, `validation/`,
`prototype/`, `storyboard/`, `reflections/` (Checkpoints 1–2).

| Deliverable | Link |
|---|---|
| Final report (Checkpoint 4) | [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md) |
| Figures and statistics | [`docs/figures/`](docs/figures/) |
| Study materials | [`docs/study_materials/`](docs/study_materials/EVALUATION_PROTOCOL.md) |
| Four-record manual review (complete; timing qualifications recorded) | [`docs/study_materials/MANUAL_REVIEW.md`](docs/study_materials/MANUAL_REVIEW.md) |
| Evaluation harness | [`evaluation/README.md`](evaluation/README.md) |
| Installation guide | [`app/INSTALL.md`](app/INSTALL.md) |
| Safety and privacy | [`docs/safety_privacy.md`](docs/safety_privacy.md) |
| Presentation outline | [`docs/PRESENTATION_OUTLINE.md`](docs/PRESENTATION_OUTLINE.md) |
| Live app | [mealcart-tau.vercel.app](https://mealcart-tau.vercel.app) |
| Deployed version (source, setup) | [`deployed/README.md`](deployed/README.md) |
| Deployment audit | [`docs/DEPLOYMENT_AUDIT.md`](docs/DEPLOYMENT_AUDIT.md) |
| Prompts and model settings | [`app/prompts/README.md`](app/prompts/README.md) |

## 14. Checkpoint milestones

| Checkpoint | What it delivered | Documentation |
|---|---|---|
| 1. Kickoff and proposal | Problem framing, literature corpus, concept | [`proposal/PROPOSAL.md`](proposal/PROPOSAL.md), [`literature/BIBLIOGRAPHY.md`](literature/BIBLIOGRAPHY.md) |
| 2. Prompt-based validation | Prompting study, interviews, theory, design spec, prototype | [`validation/`](validation/PROMPTING_PROTOCOL.md), [`DESIGN_SPEC.md`](DESIGN_SPEC.md), [`prototype/`](prototype/README.md) |
| 3. Working implementation | MealCart with Instacart, USDA checks and approval | [`app/README.md`](app/README.md), [`docs/architecture.md`](docs/architecture.md), [`docs/use-cases.md`](docs/use-cases.md) |
| 4. Evaluation and report | Ablation study and report; Kroger and fixes | [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md) |

**Checkpoint 4 status:**
- **Complete:** evaluation, report, public deployment, team contribution statements and presentation draft.
- **Reviewed:** Sneha's four-record confirmation and Chantrice's additional review, with timing qualifications recorded.
- **Cart acceptance:** 22 product lines and quantities matched the Mt Zion cart; price, budget,
  broccoli-weight and nutrition qualifications remain (`docs/study_materials/LIVE_ACCEPTANCE_REVIEW.md`).
- **Pending:** final presentation checks and course submission.

## 15. Deployment status and future work

**Deployed: [mealcart-tau.vercel.app](https://mealcart-tau.vercel.app).** The hosted version lives in
[`deployed/`](deployed/README.md) (snapshot of
[srinathvenkatesh25/mealcart-kroger](https://github.com/srinathvenkatesh25/mealcart-kroger) at `3607a87`). It is
the `app/` pipeline adapted for many users and Kroger only:

| Layer | Service |
|---|---|
| Page | Vercel (Next.js) |
| Agent | Render free web service (FastAPI + LangGraph, one instance) |
| Data and sign-in | Supabase (Postgres, Auth with Google); row-level security on every table, Kroger tokens encrypted |
| Retailer | Kroger Public API (OAuth per user, add-to-cart only, no checkout) |

Differences from `app/`, which the evaluation measured and which is unchanged: Kroger only (Instacart's terms
don't allow automating a user's account); the cuisine's staples are checked at the user's store before planning;
exact products and prices are picked before approval, so the approved list is what reaches the cart; each user has
their own runs, cart record and Kroger connection. Limits: Kroger-family stores only; Kroger's cart API can't read
or remove items, so the user checks the cart on kroger.com; the free server sleeps when idle (first visit takes
about a minute); AI quotas are shared, with no per-user caps yet. Local setup:
[`deployed/RUNNING.md`](deployed/RUNNING.md); offline tests: `cd deployed && pytest -q`.

**Future work:** time-aware repair hints, escalating boundary requests to the user, a stronger allergen lexicon,
replication with a stronger model, an adherence user study and sandboxed shopping evaluation.
