# Prompt-to-Plate: An Agentic AI Platform for Instant Meal Planning and Grocery Automation


Prompt-to-Plate helps users turn dietary goals, preferences, pantry contents, budget, schedule, and other real-world constraints into practical weekly meal plans, validated grocery carts, and adaptive coaching.

Rather than functioning as a one-time meal generator, Prompt-to-Plate explores an adaptive workflow:

**Profile → Plan → Optimize → Shop → Eat & Track → Learn → Adapt**

---

## Team Members & Roles

| Name | Research Topics and Responsibilities | Contact |
|---|---|---|
| Srinath Venkatesh | <ul><li><strong>Checkpoint 1:</strong> Researched AI-agent purchasing and shopping evaluation, set up the GitHub repository, led product ideation, and sourced literature.</li><li><strong>Checkpoint 2:</strong> Built the interactive proof-of-concept and wrote the detailed design specification. Contributed to the prompting protocol, supported the prompting study and receipt collection, and supported the speed-dating interviews.</li></ul> | TBD |
| Chantrice Santiago | <ul><li><strong>Checkpoint 1:</strong> Researched LLM-based multi-agent systems and collaborative multi-constraint planning, created the proposal, populated repository content, and contributed to product ideation.</li><li><strong>Checkpoint 2:</strong> Contributed to the prompting protocol, ran the prompting study and saved receipts, wrote the shared theoretical discussion, and supported the speed-dating interviews.</li></ul> | TBD |
| Kanishka Gupta | <ul><li><strong>Checkpoint 1:</strong> Researched personalized nutrition coaching and ingredient substitution, evaluated technical feasibility, and co-led the technical assessment.</li><li><strong>Checkpoint 2:</strong> Read Gonzalez et al. (2026) and drafted the theory claim, then led evidence-to-theory feature prioritization after the team compared interview results. Documented hypothesis shifts, created a prioritized feature matrix with empirical and theory-linked justification for every feature, and supported the speed-dating interviews.</li></ul> | TBD |
| Sneha Vyas | <ul><li><strong>Checkpoint 1:</strong> Researched generative meal planning and nutrition recommendation, contributed to product ideation, and created the presentation slides.</li><li><strong>Checkpoint 2:</strong> Led the speed-dating interviews, built the gap-analysis matrix, and supported the speed-dating interviews.</li></ul> | TBD |

---

# Checkpoint 1 — Project Kickoff, Literature Review & Proposal

## Problem Statement & Motivation

Healthy eating requires users to repeatedly balance nutrition goals, preferences, allergies, budget, cooking ability, preparation time, ingredient availability, and physical activity. They must then turn those decisions into recipes, grocery purchases, portion sizes, and daily tracking.

Existing tools typically focus on only one part of this process, forcing users to coordinate calorie trackers, recipe platforms, and grocery services. This creates decision fatigue and makes healthy changes difficult to sustain, especially for users with limited time or established eating habits.

Prompt-to-Plate addresses this gap by adapting to each user's current lifestyle and supporting realistic, incremental changes. The system uses GenAI where natural-language understanding, personalization, planning, and conversational revision are valuable, while relying on grounded data and deterministic validation for constraints that require greater reliability.

---

## Target Users & Core Tasks

### Primary User Personas

- Busy adults and students who want practical meal plans but have limited time for planning, cooking, and grocery shopping.
- People who struggle to sustain diets that are drastically different from their existing lifestyles and need gradual, realistic changes that fit their routines, preferences, and constraints.

### Core Tasks

1. **Plan** — Create and conversationally revise a weekly meal plan based on nutrition goals, preferences, allergies, schedule, cooking ability, budget, and available ingredients.
2. **Optimize** — Evaluate the plan for nutrition, cost, preparation time, ingredient reuse, package sizes, and estimated food waste.
3. **Shop & Adapt** — Review and approve a grocery cart, then record adherence and feedback so future plans can adapt to the user's actual behavior.

---

## Competitive Landscape

| Existing System/Tool | What it does | Shortcoming(s) |
|---|---|---|
| Calorie and nutrition trackers | Record meals, calories, and nutrition information | Usually require manual entry and do not create pantry-aware meal plans or grocery carts. |
| Recipe and meal-planning platforms | Recommend recipes and organize meals | Often provide limited support for simultaneous constraints such as allergies, budget, package sizes, preparation time, and ingredient reuse. |
| Grocery delivery and shopping services | Retrieve products and support online grocery purchasing | Do not usually connect product selection to validated nutrition planning, adherence tracking, or adaptive coaching. |

Prompt-to-Plate explores whether these currently separated activities can be connected into a single adaptive workflow rather than requiring the user to coordinate multiple tools manually.

---

## System Concept

Prompt-to-Plate uses an orchestrated multi-agent architecture to support the full cycle:

**Profile → Plan → Optimize → Shop → Eat & Track → Learn → Adapt**

### Profile Agent
Structures user goals, dietary preferences, allergies, schedules, cooking ability, budget, and pantry contents.

### Meal-Planning Agent
Generates candidate meals based on the user's structured constraints and grounded recipe and nutrition information.

### Optimization & Validation Layer
Evaluates measurable constraints such as nutrition, cost, preparation time, ingredient reuse, package sizes, and estimated food waste using grounded data and deterministic checks where appropriate.

### Shopping Agent
Identifies missing ingredients, retrieves eligible products, and prepares a proposed grocery cart.

### Human-in-the-Loop
The user reviews and modifies recommendations and explicitly approves the grocery cart before any purchasing action.

### Coaching / Adaptation Agent
Uses adherence and feedback — such as meals eaten, skipped, substituted, or disliked — to inform subsequent planning cycles.

---

## GenAI + Deterministic Design

Prompt-to-Plate does **not** assume that an LLM should perform every task.

### GenAI Responsibilities

- Natural-language understanding
- Constraint interpretation
- Personalized generation
- Meal-plan reasoning
- Conversational revision
- Contextual adaptation

### Grounded / Deterministic Responsibilities

- Nutrition validation
- Dietary and allergy constraint checks
- Budget and cost validation
- Pantry and ingredient calculations
- Ingredient reuse
- Package-size reasoning
- Other measurable optimization constraints

### Human Responsibilities

- Clarifying ambiguous information
- Reviewing recommendations
- Modifying proposed plans and carts
- Approving grocery actions
- Providing adherence and preference feedback

The intended design therefore combines **AI reasoning, grounded computation, and human control** rather than relying on unrestricted LLM generation.

---

# Checkpoint 2 — Prompt-Based Validation & Concept Design

Checkpoint 2 moves Prompt-to-Plate from an initial concept toward **evidence-based validation, design refinement, and an interactive proof-of-concept**. The team completed a theory-tagged prompting protocol with typical, edge, and failure scenarios; tested Claude, Copilot, and Gemini; and saved both raw outputs and structured evaluations.

The study found that the models generally preserved allergy safeguards, disclosed budget conflicts, and left checkout to the user, but they were inconsistent at nutrition arithmetic, simultaneous constraint satisfaction, ingredient-to-cart coverage, feasibility judgments, and handling missing product data. These findings support the prototype's division of work: GenAI proposes and explains, deterministic software validates measurable constraints, and people approve plans, substitutions, and shopping actions.

The validation process follows:

**Receipt → Theory → Design**

### Receipt
Prompting receipts and scored evaluations are stored in `validation/transcripts/`; speed-dating interviews add user evidence about practicality, trust, and control.

### Theory
Observed failures are interpreted through human–AI complementarity, especially role partitioning, verification, attention, and meta-coordination.

### Design
Evidence is translated into prioritized requirements, deterministic validation, visible uncertainty, targeted revision, and explicit human approval before shopping or checkout.

---

## Checkpoint 2 Validation Focus

Current evidence and continued prototype evaluation focus on these capabilities:

### 1. Constraint Understanding
Models usually recognized explicit safety constraints, but performance weakened as nutrition, budget, variety, preparation time, and inventory requirements accumulated.

### 2. Multi-Constraint Meal Planning
Generated plans sometimes contradicted their own feasibility claims or missed nutrition and repetition limits, showing the need for independent checks.

### 3. Grounding & Validation
Nutrition totals, budget arithmetic, product availability, and ingredient coverage require grounded data and deterministic validation rather than model self-report.

### 4. Pantry & Grocery Reasoning
Tests exposed missing ingredients, unverifiable serving quantities, and cart totals that did not consistently match itemized products.

### 5. Human–AI Coordination
Models generally respected the no-checkout boundary; substitutions, ambiguous allergen data, budget changes, and final carts still require explicit human review.

### 6. Behavioral Adaptation
Interview findings are being used to prioritize practical revision controls and lifestyle fit; long-term adherence learning remains outside the current prototype.

### 7. Failure & Edge-Case Handling
Safety refusals were often strong, but uncertainty handling varied: some outputs refused unsupported products while others invented missing product details or produced internally inconsistent calculations.

---

## Checkpoint 2 Deliverables

| Deliverable | Purpose |
|---|---|
| `validation/PROMPTING_PROTOCOL.md` | Theory-tagged test scenarios, prompts, and evaluation criteria |
| `validation/transcripts/` | Sanitized outputs and prompting receipts from tested AI tools |
| `validation/GAP_ANALYSIS.md` | Empirical failures, theoretical interpretations, and resulting design implications |
| `validation/THEORY_LENS.md` | Shared human–AI complementarity discussion |
| `validation/OPPORTUNITY_FRAMING.md` | Evidence-based and prioritized design requirements |
| `DESIGN_SPEC.md` | Updated user journeys, system flows, and interaction specifications |
| `prototype/` | Interactive clickthrough or sandbox prototype |
| `validation/reflections/` | Individual validation reflections and required storyboard material |

# Checkpoint 3 — Working Implementation & Live Demo

Checkpoint 3 replaces the clickthrough prototype with a **running, end-to-end application** (MealCart, the
implementation of Prompt-to-Plate). It makes real model calls, keeps state across human decisions, checks
every plan against USDA data in code, and fills real Instacart carts. It never checks out.

**Flow:** request → AI plans the week → software sizes portions and validates every day → failing days are
repaired → grocery list → **user approves** → Instacart carts filled across stores → **user reviews and
checks out**. Generative AI proposes meals and picks products; code does all arithmetic and every pass/fail check.

**Run it:** [app/INSTALL.md](app/INSTALL.md). **Test it:** `pip install -r app/requirements.txt && playwright install chromium && pytest -q --ignore=tests/test_session.py`.

## Checkpoint 3 Deliverables

| Deliverable | Purpose |
|---|---|
| [`app/`](app/README.md) | Full source: FastAPI + LangGraph backend, Next.js page, Playwright shopper |
| [`app/INSTALL.md`](app/INSTALL.md) | Step-by-step local setup and a 5-minute walkthrough |
| [`app/.env.example`](app/.env.example) | Environment template, no keys |
| [`app/prompts/`](app/prompts/README.md) | System and user prompts, model settings, reply schemas |
| [`docs/architecture.md`](docs/architecture.md) | Architecture diagram ([png](docs/architecture.png), [interactive](docs/architecture.html)) and data flow |
| [`docs/use-cases.md`](docs/use-cases.md) | Primary flow and edge-case walkthroughs, each mapped to its test |
| [`docs/observability.md`](docs/observability.md) | Logging of latency, tokens, cost and errors; debugging recipes |
| [`docs/safety_privacy.md`](docs/safety_privacy.md) | Risks, guardrails, privacy, fallbacks and how each is tested |
| [`docs/feature-coverage.md`](docs/feature-coverage.md) | Each Checkpoint 2 feature against the app: implemented, partial or not built |
| [`tests/`](tests/) | 268 unit and critical-path tests plus real-Chrome tests, using fake AI and a fake store |

---

# Checkpoint 4 — Comprehensive Evaluation & Final Report (Track B: Algorithmic Research)

**Question:** does deterministic portion optimisation, validation and iterative repair make LLM meal planning
reliable? We ablated the Checkpoint 3 pipeline (production code unchanged) on a 30-scenario benchmark:

| Config | Pipeline |
|---|---|
| **A** | Raw LLM plan |
| **B** | A + SciPy portion optimiser |
| **C** | B + validation and up to 3 LLM repair rounds (stops at the human approval gate; shopping never runs) |
| **A_self** | Control: the LLM is told to hit the calorie and protein targets itself |

**Main study (2026-11-28):**
- 30 scenarios × 3 repetitions × 4 configurations = **360 observations**, all scored by an independent checker
  against a frozen USDA snapshot.
- Model: `gemini-3.5-flash-lite` (free tier, no fallbacks).
- Resources: 320 requests and 1,251,467 tokens over 37 minutes.

| | A | B | C | A_self |
|---|---|---|---|---|
| Task success, feasible + conflicting (**primary, intention-to-treat**) | 0/81 | 12/81 (14.8%) | **71/81 (87.7%)**, 95% CI 78.7–93.2% | 0/81 |
| Task success, errors excluded (secondary) | 0/81 | 12/81 | 71/80 (88.8%) | 0/81 |
| Impossible requests withheld (visible failure) | 0/9 | 0/9 | **9/9** | 0/9 |
| Mean \|calorie deviation\| | 12.63% | 1.86% | 0.94% | 29.84% |
| Unsafe plans delivered | 1 | 1 | **0** | 1 |
| Median latency / tokens per plan | 6.35 s / 3,804 | 6.36 s / 3,804 | 12.64 s / 7,917 | 8.56 s / 3,903 |

**What each layer does:**
- **The optimiser** fixed the arithmetic: Δ|calorie deviation| −10.8 points (95% CI −14.8 to −8.1).
- **Validation and repair** fixed what the optimiser cannot see, such as meal variety and realistic preparation
  times: +74.1 points of success (95% CI 63.0 to 84.0).
- **The LLM doing its own arithmetic** made accuracy worse.

**What fell short:**
- C missed the team's pre-registered **95%** reliability target.
- One run hit a transient provider overload; it was kept as an error and not re-run.

The full analysis is in the report.

| Deliverable | Path |
|---|---|
| **Final report** | [`docs/FINAL_REPORT.md`](docs/FINAL_REPORT.md) |
| Figures (SVG) and their data | [`docs/figures/`](docs/figures/) (`figure_data.json`, `final_statistics.json`) |
| Protocol, metrics, error taxonomy, dataset and schema | [`docs/study_materials/`](docs/study_materials/EVALUATION_PROTOCOL.md) |
| Pilot report, main-study log, manual review (pending reviewer) | `docs/study_materials/PILOT_REPORT.md`, `MAIN_STUDY_LOG.md`, `MANUAL_REVIEW.md` |
| Evaluation harness (20 offline tests) | [`evaluation/`](evaluation/README.md) |
| Raw and merged results | `evaluation/results/live/` (pilot, `main-rep1..3`, `merged_…_main-study`) |
| Reproducibility manifest and test evidence | `evaluation/reproducibility/` |
| Presentation outline | [`docs/PRESENTATION_OUTLINE.md`](docs/PRESENTATION_OUTLINE.md) |
| Deployment audit | [`docs/DEPLOYMENT_AUDIT.md`](docs/DEPLOYMENT_AUDIT.md) |

**Reproduce** (from the repository root, after `app/INSTALL.md` setup):

```bash
app/.venv/bin/pytest -q --ignore=tests/test_session.py        # app: 268 offline tests
app/.venv/bin/pytest -q evaluation/tests                      # harness: 20 offline tests
app/.venv/bin/python -m evaluation.run_benchmark --mode dry-run   # simulated, no API calls
app/.venv/bin/python -m evaluation.make_figures                # figures + statistics from saved results
app/.venv/bin/python -m evaluation.verify_report               # checks every number in the report
# Live (spends free-tier quota; needs LLM_API_KEY and USDA_API_KEY in app/.env):
app/.venv/bin/python -m evaluation.run_benchmark --mode live --phase main --yes-spend-quota \
  --configs A,B,C,A_self --model gemini-3.5-flash-lite --reps 1 --rep-start 1 --seed 492 \
  --max-llm-calls 130 --min-call-interval-s 6 --label main-rep1
app/.venv/bin/python -m evaluation.merge_runs --label main-study <rep1-dir> <rep2-dir> <rep3-dir>
```

**Pending (team):** team contributions in the report, and second-reviewer confirmation in `MANUAL_REVIEW.md`.

---

# Checkpoint 4 — Deployed Version (Live)

**Live app: [mealcart-tau.vercel.app](https://mealcart-tau.vercel.app)**

The deployed version of Prompt-to-Plate runs for anyone who signs in:
1. Sign in with Google.
2. Connect a Kroger account on Kroger's own sign-in page.
3. Pick the Kroger store the account uses, and set targets and a cuisine.
4. MealCart checks the cuisine's staples at that store, plans the week, sizes portions against USDA data,
   and picks the exact Kroger products with prices.
5. After approval, it adds them to the user's Kroger cart.

**It never checks out.** The user reviews the cart and pays on Kroger.

The free server sleeps when idle, so the first visit can take about a minute ("Waking up the server…").

| Layer | Service | What it does |
|---|---|---|
| Page | Vercel (Next.js) | Sign-in, form, meal calendar, grocery list, cart review, live progress |
| Agent | Render (FastAPI + LangGraph, one free web service) | Planning graph, nutrition checks, Kroger search and cart add, live events over WebSocket |
| Data and sign-in | Supabase (Postgres + Auth) | Runs, paused-run checkpoints, encrypted Kroger tokens, users; row-level security on every table |
| Retailer | Kroger public API | OAuth2 sign-in, store and product search, add-to-cart (add-only, no checkout endpoint) |
| Models and data | Gemini, then Groq; USDA FoodData Central | Meal and product choices; all nutrition arithmetic stays in code |

**How it differs from `app/`** (the version the Checkpoint 4 evaluation measured, unchanged here):
- **Kroger's public API instead of Instacart browser automation.** Instacart's terms don't authorise
  automated systems on a user's account.
- **Store-aware planning.** The cuisine's staples are checked at the user's store before planning. When
  core staples are missing, the user chooses substitutes, buying them elsewhere, or a cuisine mix.
- **Products picked before approval,** so the approved list is exactly what reaches the cart.
- **Multiple users,** each with their own runs, cart records and encrypted Kroger tokens, and checkpoints
  in Postgres.

**What a live run on a real account fixed:**
- products sold by weight are counted per piece
- availability means available for pickup
- prices now come from the account's pickup store, which the user confirms

**Known limits:**
- Kroger-family stores only.
- Kroger's cart API can add items but can't read or remove them, so the user checks the cart on kroger.com.
- Free-tier AI quotas are shared by all users, with no per-user caps yet.
- Kroger's per-app daily API limits.

| Deliverable | Where |
|---|---|
| Source of the deployed version (snapshot, no secrets) | [`deployed/`](deployed/README.md), from [srinathvenkatesh25/mealcart-kroger](https://github.com/srinathvenkatesh25/mealcart-kroger) at commit `3607a87` |
| Hosting guide (Vercel, Render, Supabase, Kroger) | [`deployed/DEPLOY.md`](deployed/DEPLOY.md) |
| Local setup | [`deployed/RUNNING.md`](deployed/RUNNING.md) |
| Tests (offline: fake AI, mocked Kroger and Supabase) | `cd deployed && pip install -r requirements.txt && pytest -q` (272 pass) |

---

## Milestones Roadmap

| Checkpoint | Deliverable | Status |
|---|---|---|
| Checkpoint 1 | Project kickoff, literature review, and proposal | ✅ Completed |
| Checkpoint 2 | Prompt-based validation, theoretical analysis, concept refinement, design specification, and prototype | ✅ Completed |
| Checkpoint 3 | Functional prototype with refined agentic workflow and validation mechanisms | ✅ Completed |
| Checkpoint 4 | Final system evaluation, documentation, presentation, and demonstration | 🚧 Evaluation and report complete; team sections, reviewer confirmation and presentation pending |

---

## Repository Structure

```text
├── README.md
│
├── literature/
│   ├── BIBLIOGRAPHY.md
│   ├── references.bib
│   └── literature-review-resources/
│
├── proposal/
│   └── PROPOSAL.md
│
├── reflections/
│   └── individual Checkpoint 1 reflections
│
├── storyboard/
│   └── user journey and concept storyboard materials
│
├── validation/
│   ├── PROMPTING_PROTOCOL.md
│   │
│   ├── transcripts/
│   │   ├── tool1_outputs.md
│   │   └── tool2_outputs.md
│   │
│   ├── reflections/
│   │   └── individual Checkpoint 2 validation reflections
│   │
│   ├── GAP_ANALYSIS.md
│   ├── THEORY_LENS.md
│   └── OPPORTUNITY_FRAMING.md
│
├── DESIGN_SPEC.md
│
├── prototype/
│   └── Checkpoint 2 prototype materials
│
├── app/
│   ├── INSTALL.md, .env.example, requirements.txt
│   ├── prompts/
│   ├── backend/ and frontend/
│   └── scripts/
│
├── docs/
│   ├── architecture.md / .png / .html
│   ├── use-cases.md
│   ├── observability.md
│   ├── safety_privacy.md
│   ├── feature-coverage.md
│   ├── FINAL_REPORT.md              (Checkpoint 4 report)
│   ├── PRESENTATION_OUTLINE.md, DEPLOYMENT_AUDIT.md
│   ├── figures/                     (7 SVG figures + figure data)
│   └── study_materials/             (protocol, metrics, taxonomy, dataset, pilot, log, manual review)
│
├── deployed/                        (Checkpoint 4 live version: Vercel + Render + Supabase + Kroger API)
│   ├── backend/, frontend/, tests/, prompts/
│   └── DEPLOY.md, RUNNING.md, render.yaml
│
├── evaluation/                      (Checkpoint 4 harness, scorer, merge, figures, verification, tests)
│   ├── results/live/                (pilot, main-study batches, merged analysis)
│   └── reproducibility/             (manifest + test evidence)
│
└── tests/
    └── unit and critical-path integration tests
