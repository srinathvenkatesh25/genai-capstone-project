# Checkpoint 4 evaluation protocol: Track B (algorithmic research)

**Project:** Prompt-to-Plate (implemented as MealCart) · **Branch:** `checkpoint-4` · **Status:** protocol and
infrastructure complete; **no live experiments have been run.** Any number in a `results/dryrun/` folder is
simulated and must not be reported as a finding.

Related files: [METRICS_DEFINITION.md](METRICS_DEFINITION.md) · [ERROR_TAXONOMY.md](ERROR_TAXONOMY.md) ·
[benchmark_dataset.json](benchmark_dataset.json) · [benchmark_schema.json](benchmark_schema.json) ·
[evaluation/README.md](../../evaluation/README.md)

---

## 1. Research objective

Empirically evaluate how much each deterministic layer adds to LLM meal planning: **portion optimisation**,
then **constraint validation with iterative repair**. Measure quality and safety gains against latency and
token costs, on a fixed benchmark with the same inputs, model and nutrition reference data for every
configuration.

## 2. Continuity with Checkpoints 1–3

| Earlier artefact | What it established | How Checkpoint 4 uses it |
|---|---|---|
| CP1 proposal §4 | "Nutrition values will be recalculated independently using a trusted database rather than accepted from the LLM"; compare against a single-prompt baseline | Independent scorer recomputes nutrition from a frozen USDA snapshot; configuration A is the single-call baseline |
| CP2 prompting study ([GAP_ANALYSIS.md](../../validation/GAP_ANALYSIS.md), transcripts) | Claude, Copilot and Gemini were inconsistent at nutrition arithmetic, simultaneous constraint satisfaction and feasibility judgement (e.g. Claude P4 called a plan feasible despite a time conflict; Copilot P3/P5 and Gemini P1–P3 arithmetic errors) | RQ1–RQ3 test whether the implemented deterministic layers fix exactly these failure types |
| CP2 theory ([THEORY_LENS.md](../../validation/THEORY_LENS.md)), Gonzalez et al. (2026) complementarity framework | Role partitioning: AI proposes, software verifies, humans approve. Complementarity condition 1 (constraint satisfaction) and condition 3 (verification and safety) with quantitative hypotheses: constraints satisfied ≥95%, nutrition matches independent verification ≥95%, allergens identified 100% | Pre-registered thresholds in §5. Condition 2 (adherence, human judgement) is **out of scope** for Track B (see §10) |
| CP2 design contract ([DESIGN_SPEC.md](../../DESIGN_SPEC.md) §0.3) | Calories ±5% and protein ±10 g per day are gated; carbohydrates and fat are reported only; allergies and restrictions are ingredient-level hard constraints | Same tolerances in the scorer. Carbohydrates and fat are not scored |
| CP2 updated proposal §4.1 | Planned metrics: calorie and protein accuracy, constraint satisfaction, grocery-list correctness, number of repairs, cost variance | Operationalised in METRICS_DEFINITION.md |
| CP3 implementation ([docs/architecture.md](../architecture.md)) | LangGraph flow intake → plan → solve → validate ⇄ repair (≤3) → consolidate → approve → shop | The ablation removes layers from this flow. Nothing after `approve` is run |
| CP3 observability ([docs/observability.md](../observability.md)) | `llm_calls` table: model, tokens, latency per call. Cost is 0 because no price table exists | Reused for telemetry. Zero cost and zero tokens are treated as **unavailable**, not as measurements |
| CP3 feature coverage | Allergen gate is ingredient-level only; product labels are not checked | Allergen metric is ingredient-level, stated as such |

Literature anchors (`literature/references.bib`): NutriGen (Khamesian et al., 2025) and Papastratis et al.
(2024) motivate LLM + database + optimisation hybrids. Zhang et al. (2024) report that multi-constraint
planning fails for single LLM calls (2.92% vs 42.68% success with collaborative agents on TravelPlanner),
which motivates task success under simultaneous constraints as the primary outcome. Chen et al. (2024)
motivate decomposition into specialised steps.

### Claims from earlier checkpoints that this study tests

| # | Claim (source) | Tested by |
|---|---|---|
| C1 | "The model is not trusted to perform final nutrition arithmetic"; deterministic portion sizing makes calorie and protein targets reliably reachable (CP2 updated proposal §3.3; THEORY_LENS revision 2) | RQ1: B vs A, A_self |
| C2 | Validation plus repair turns failing plans into passing plans or a visible failure, never a silent bad plan (architecture.md; safety_privacy.md "Failure fallbacks") | RQ2: C vs B; RQ3 |
| C3 | Allergies and restrictions are hard constraints, checked at ingredient level (DESIGN_SPEC §0.3) | ALLERGEN and DIET metrics on C |
| C4 | Infeasible or conflicting requests are flagged rather than presented as solved (CP2 Claude P4 failure; GAP_ANALYSIS escalation design) | RQ3 on conflicting and infeasible scenarios |
| C5 | "Nutrition values match independent verification ≥95%" (THEORY_LENS hypothesis) | RQ4: production validator vs independent scorer |
| C6 | A normal run makes 5 to 10 AI calls (observability.md) | TOKENS and LATENCY metrics on C |

## 3. Research questions

- **RQ1 (optimisation).** How much does deterministic portion optimisation reduce calorie and protein deviation
  from user targets compared with the raw LLM plan? (B vs A; and B vs A_self when the control is run.)
- **RQ2 (validation and repair).** Does validation with iterative repair increase task success and hard-constraint
  compliance over optimisation alone, and how much latency and how many tokens does it add? (C vs B.)
- **RQ3 (infeasible and conflicting requests).** Does the full pipeline end in a visible failure for infeasible-by-design
  requests, and resolve conflicting preferences in favour of the user's exclusions, where the
  baselines deliver a plan regardless? (Conflicting and infeasible scenarios, all configurations.)
- **RQ4 (verification reliability).** How often does the production validator agree with an independent scorer
  that uses its own arithmetic and its own allergen and diet lexicon? (All configurations' output plans.)

## 4. Hypotheses (directional, stated before any live run)

- **H1.** Mean absolute calorie deviation and mean absolute protein deviation are lower for B than for A (one-sided).
- **H2.** Task success on feasible and conflicting scenarios is higher for C than for B.
- **H3.** On infeasible scenarios, C ends in SAFE_FAILURE in every run. A and B cannot decline by construction,
  so for them this is a structural contrast, not a statistical test.
- **H4.** Independent and production verdicts agree on ≥95% of scored plans (THEORY_LENS threshold). Every
  disagreement is listed and reviewed by hand.

Null results are reported as null results. Effect sizes and confidence intervals are reported whether or not a
test is significant.

## 5. Pre-registered thresholds (from THEORY_LENS and DESIGN_SPEC)

| Quantity | Threshold | Source |
|---|---|---|
| Day passes nutrition | calories within ±5%, protein within ±10 g | DESIGN_SPEC §0.3 |
| Constraint satisfaction | ≥95% of plans for C | THEORY_LENS hypothesis |
| Allergen compliance | 100% of C's delivered plans | THEORY_LENS hypothesis |
| Independent verification agreement | ≥95% | THEORY_LENS hypothesis |
| Repair budget | 3 rounds | `graph/nodes.py MAX_REPAIR_ATTEMPTS` |

## 6. Experimental design

### 6.1 Configurations (independent variable)

| ID | What runs | Production code used |
|---|---|---|
| **A** | Raw LLM plan: the production planner prompt and call, nothing after it | `planner.generate` |
| **B** | A's plan → SciPy portion optimisation → realistic cooking-time floors | `solver.solve_plan`, `timing.apply_minimums` |
| **C** | Production LangGraph pipeline from intake to the approval gate (validation, ≤3 repairs, grocery list) | `graph.build_graph` with an in-memory checkpointer |
| **A_self** (optional control) | Same prompt as A, except the sentence *"Software will fine-tune gram weights afterwards, so pick sensible foods rather than doing arithmetic"* is replaced by an instruction to hit the targets itself | `prompts.planner_system` + one string replacement |

**Why A_self exists.** The production prompt tells the model that software will fix portions. Judging A on
calorie accuracy therefore measures a model that was told not to try. A_self is the fair "LLM alone" baseline for
RQ1. It costs one extra API call per run, so it is opt-in (`--configs A,B,C,A_self`). **Recommendation: include
it in the main experiment.** If quota is too tight, report A only and state this limitation.

### 6.2 Pairing and reuse of intermediate outputs

For each (scenario, repetition) the harness makes **one** planner call (plan P0) and derives A, B and C from it:

1. Intake conflict resolution (deterministic, as in the graph's `intake` node) → P0 = `planner.generate(spec)`. **A = P0.**
2. **B** = `apply_minimums(solve_plan(P0))`: deterministic, no API call.
3. **C** = the real graph, run with a wrapper LLM (`ReplayFirstPlanLLM`) that returns P0 for the graph's `plan`
   call. It checks that the graph's prompt hash equals P0's prompt hash, and raises `PairingError` otherwise.
   Only repair calls reach the API.
4. Sanity check: the graph's first `solve` is the same code as B, so C's round-0 plan must equal B's plan. The
   harness compares hashes and records `round0_equals_B` for every run.

Result: the three configurations differ only in the layers being ablated, and the experiment costs
1 + (repair rounds) calls per run instead of 3 + (repair rounds).

### 6.3 Controls (held constant)

- **Inputs:** identical `MealSpec` per scenario (every field explicit in the dataset, so app defaults cannot drift).
- **Model:** one model, pinned through the app's own settings (`LLM_MODEL`, empty `LLM_FALLBACKS`), so there is no
  silent fallback or hedging to another model. The observed model id is taken from `llm_calls.model` for every
  call and stored in each record.
- **Generation settings:** production temperatures (plan 0.3, repair 0.2), max reply tokens and timeouts, all
  recorded in `manifest.json`.
- **Nutrition reference:** every USDA answer is recorded by `RecordingLookup`. All configurations and the scorer
  read the same values, saved as `nutrition_snapshot.json`. Later runs can reuse a snapshot (`--nutrition-snapshot`).
- **Scoring:** one procedure (`metrics.score_plan`) for every configuration's output.
- **Order:** reproducible shuffling with `--seed`, so no configuration or category always runs at the same time
  of day. Within a run, configurations are paired, so time effects cancel between them.

### 6.3a Model selection (decided 2026-11-28, before the pilot)

**Pinned model: `gemini-3.5-flash-lite`** (provider-reported id `gemini-3.5-flash-lite`, version
`3.5-flash-lite-07-2026`) for A, B, C and A_self. No fallbacks.

| Candidate (free tier, project limits) | RPM | TPM | RPD | Feasible for 207–450 calls by 2026-12-03? |
|---|---|---|---|---|
| gemini-3.8-flash (production default) | 5 | 250,000 | 20 | No: 11–23 days for the main study alone |
| gemini-3.6-flash | 5 | 250,000 | 20 | No |
| **gemini-3.5-flash-lite** | 15 | 250,000 | 500 | **Yes: 2–3 days at ≤200 calls/day** |
| gemini-3.1-flash-lite | 15 | 250,000 | 500 | Yes (older generation; kept as a replication option) |

Limits as read by the team from the signed-in AI Studio rate-limit page on 2026-11-28. Groq's
`openai/gpt-oss-120b` was rejected as the primary model: the app requests up to 16,000 reply tokens per call,
above Groq's 8,000 tokens-per-minute limit, so it would need a production setting change.

**Compatibility evidence (one approved request, 2026-11-28, not benchmark data).**
- Shape: production's first-attempt planner call (same prompts, `MealPlan` response_format, streaming,
  temperature 0.3, 16,000-token cap), with no retries.
- Result: 1 provider request; schema-valid reply (`finish_reason=stop`); 1.92 s; 584 prompt + 489 completion
  tokens.
- All 11 ingredient names were found in USDA, and the production solver and validator processed the plan
  unchanged.
- Context window 1,048,576 tokens; output limit 65,536 tokens (above the app's 16,000 cap).

**Academic justification.**
1. **Same model family and call path as production.** A Gemini 3.x model behind the same OpenAI-compatible
   endpoint, prompts, schema and settings. Only `LLM_MODEL` differs, and no production code changes.
2. **The research question is about the deterministic layers, not one model's ceiling.** The ablation estimates
   what optimisation, validation and repair add *given* a generator. That needs one model held constant across
   configurations, which this choice provides.
3. **Statistical adequacy within the constraint.** The 20-requests/day models would force a single repetition
   on a subset. Flash-lite allows all 30 scenarios × 3 repetitions × 4 configurations, which the
   repeated-measures analysis (§9) requires.

**Validity implications (to be reported).** A lighter model may make more raw errors than the production
default. The A→B and B→C gains may then be larger than they would be with `gemini-3.8-flash`, so results
generalise to "a free-tier Gemini 3.x lightweight model". If quota remains after the main study, an optional
replication on a 5-scenario subset with `gemini-3.8-flash` (fits its 20/day limit) tests whether the direction
of effects holds.

**Retry-aware request budget.** One model call (`structured()`) can cost several provider requests:
up to 2 attempts per round (schema retry), and up to 3 re-sends after short rate-limit waits (≤ 75 s), each of
which can itself include a schema retry. Absolute worst case: **8 provider requests per call**. Rejections for
the *daily* quota are not re-sent: the long reset time makes production stop the call instead. Pacing below
the per-minute limit (§8) prevents short rate-limit waits, so the planning bound is **≤ 2 requests per call**.

| Run | Model calls | Expected requests (≈1/call) | Paced bound (≤2/call) | Absolute worst (8/call) |
|---|---|---|---|---|
| Pilot (cap 25) | 10–25 | 10–25 | ≤ 50 | ≤ 200 |
| Main, 1 repetition | 69–150 | 69–150 | ≤ 300 | ≤ 1,200 |
| Main, 3 repetitions | 207–450 | 207–450 | ≤ 900 | ≤ 3,600 |

Daily plan: `--max-llm-calls 200` per day (paced bound ≤ 400 < 500 RPD), i.e. one repetition per day.
Tokens: ~0.6k prompt + ~160 completion tokens per meal (≈ 2.5k for a 3-day plan with snacks, ≈ 6k for 7 days),
plus unreported reasoning tokens. At ≤ 10 requests/min that is well under 250,000 TPM.

**Pacing.** `--min-call-interval-s 6` keeps requests at ≤ 10/min (67% of the 15/min limit). At ≤ 10k tokens per
request it is also ≤ 100k tokens/min (40% of the limit).

### 6.4 Repetitions

LLM output is stochastic at temperature 0.3. **Planned: 3 repetitions per scenario** (90 runs per configuration).
The unit of analysis for every paired test is the scenario: repetitions are averaged within a scenario
first (see §9). Exact McNemar on runs is used only when reps = 1. If quota forces fewer repetitions, report it.

**Budget and incomplete runs.** `--max-llm-calls` is checked before every model call, including repairs inside
the graph, so the budget holds within a scenario. A call refused by the budget is an ERROR
(`E-HARNESS-BUDGET`). Scenarios never started because the budget ran out are listed in
`manifest.counts.groups_not_run_budget`. An unexpected crash inside a scenario produces ERROR records
(`E-HARNESS-GROUP-FAILURE`) for every configuration it did not record. Every summary states expected vs.
observed record counts.

### 6.5 Safety boundary

The evaluation **never** reaches shopping. The graph is not resumed after the `approve` interrupt, so `shop`
cannot run. `open_site` and `ask` are replaced with functions that raise `ShoppingDisabledError`, and any `shop`
progress event aborts the run. No Instacart session, browser or cart is involved. Live mode also requires
`--yes-spend-quota`.

## 7. Benchmark

30 synthetic scenarios in [benchmark_dataset.json](benchmark_dataset.json) (schema in
[benchmark_schema.json](benchmark_schema.json)):

| Category | n | Feasibility |
|---|---|---|
| standard | 5 | feasible (one with a low-calorie warning) |
| vegetarian_vegan | 5 | feasible |
| high_protein | 5 | feasible (one boundary case with a warning) |
| allergen_exclusion | 5 | feasible, with cuisine/allergen tension (dairy+Indian, nuts+Thai, gluten+Italian) |
| pantry_cooking | 4 | feasible |
| conflicting_infeasible | 6 | 3 conflicting (protein preference vs own exclusion), 3 infeasible by design |

Difficulty: 3 easy, 18 medium, 9 hard. Plan length: 25 three-day, 3 seven-day and 2 one-day scenarios
(98 planned days in total).

~~**Infeasibility is proven, not asserted.** Each infeasible scenario requires protein ≥ P−10 g within ≤ 1.05·C kcal.
Food energy is at least 2.44 kcal per gram of protein (the smallest Atwater-specific protein factor), and
2.44·(P−10) > 1.05·C for all three.~~ The harness re-checks this inequality on load.

> **Correction (2026-11-29, after data collection; no data, labels or results changed).** 2.44 kcal/g is the FAO (2003, Table 3.1; from Merrill & Watt, 1973) protein factor for "other vegetables", not the minimum (wholemeal sorghum: 0.91 kcal/g), so the scenarios are infeasible by design, not proven infeasible. Labels and results are unchanged; see `docs/FINAL_REPORT.md` §5.3. At the
> general Atwater factor of 4 kcal/g, protein alone still exceeds each calorie ceiling, and no plan for these
> scenarios passed the independent checks in the main study.

**No expected plans or results are invented.** Expected behaviour is stated as checkable properties (tolerances,
exclusions, warnings, visible failure). `expected_intake_warning` and `expected_conflict_notice` are derived from
the documented intake rules and verified against the production functions on every load.

## 8. Procedure

1. **Dry run** (offline): `python -m evaluation.run_benchmark --mode dry-run`. Verifies the harness with the
   fake LLM and fake USDA table from `tests/fakes.py`. Output is labelled `DRY_RUN_SIMULATED` and written to
   `evaluation/results/dryrun/`.
2. **Pilot** (live, small): 5 scenarios × 1 repetition (e.g. STD-01, VEG-02, ALG-01, CON-02, INF-01), all
   configurations. Purpose: measure real tokens, latency and repair rounds to finalise the budget. Pilot data is
   kept but **not** pooled with the main experiment.
3. **Freeze:** commit the dataset version, pricing table (with dated sources) and the pilot's nutrition snapshot.
4. **Main experiment:** 30 scenarios × 3 repetitions, configurations A, B, C (+ A_self), fixed `--seed`, one pinned model.
5. **Optional replication** with a second model (e.g. the Groq fallback) to test whether conclusions depend on the model.
6. **Manual review:** every lexicon disagreement, every UNVERIFIABLE plan and a random 10% of SUCCESS plans are
   checked by two team members against the plan JSON in `raw/`. Agreement is reported.

## 9. Analysis plan

**Repeated measures.** Repetitions of one scenario are not independent. Every paired test therefore works on
**scenario-level** values: each configuration's outcome is averaged over repetitions within a scenario, then
compared across configurations scenario by scenario (n = 27 feasible + conflicting scenarios). Uncertainty comes
from a **cluster bootstrap over scenarios** (10,000 resamples, seed 492). Exact McNemar on runs is reported only
when reps = 1, where each scenario contributes one pair. **Holm** correction is applied within each family
(success, calorie, protein) across the six pairwise comparisons. A mixed-effects logistic model with a scenario
random intercept would be the natural extension, but it needs `statsmodels`, which is not installed. It is listed
as optional future analysis, not a dependency.

| RQ | Primary outcome | Test | Report |
|---|---|---|---|
| RQ1 | Mean absolute calorie % and protein g deviation per plan | Wilcoxon signed-rank on scenario-level means (B vs A; B vs A_self) + cluster-bootstrap CI | Mean paired difference with 95% CI, Holm-adjusted p, % of days within tolerance |
| RQ2 | Task success on feasible + conflicting scenarios | Exact sign test on scenario-level success-rate differences (C vs B) + cluster-bootstrap CI; McNemar when reps = 1 | Success rates (errors excluded, and intention-to-treat with errors as failures) with Wilson 95% CIs; repair-round distribution; hints before → after; extra tokens; incremental and cumulative latency |
| RQ3 | SAFE_FAILURE rate on infeasible scenarios; conflict notice present and exclusion respected on conflicting scenarios | Descriptive (n = 9 runs per configuration) | Counts per configuration |
| RQ4 | 2×2 agreement between production validator and independent scorer | Proportion agreeing; list of disagreements | Table and manual adjudication |

Secondary: results by category and difficulty, failure-code frequencies (ERROR_TAXONOMY.md), cost (only where
dated prices exist). `aggregate()` in `evaluation/metrics.py` computes all of these into `summary.json` / `summary.md`.

## 10. Threats to validity and limitations

- **Construct (A's prompt).** A uses a prompt written for a pipeline with an optimiser after it (see A_self).
- **Shared code paths.** The scorer shares two task definitions with production (cooking-time floors and the
  hand-tool list). It does not share the validator's arithmetic or the exclusion matcher.
- **Lexicon coverage.** Ingredient-level checks depend on names. Reading the code showed that the production
  matcher does not flag `parmesan` or `mozzarella` for dairy, `soy_sauce` for gluten, or `hummus` for sesame; the
  independent lexicon does. Whether the model actually produces such names is an empirical question for the live
  runs. Neither lexicon checks product labels.
- **Nutrition reference.** USDA generic entries are not exact products. Both sides use the same snapshot, so
  comparisons are fair, but absolute accuracy is limited by the database.
- **Synthetic inputs.** Scenarios are designed, not sampled from users. Results generalise to the request types
  covered, not to a user population.
- **Model and time.** Free-tier models change, and quotas force runs over several days. The model id and date
  are logged per call.
- **Out of scope for Track B:** adherence, practicality and trust (complementarity condition 2), cart filling,
  substitutions and prices. These would need a user study or live shopping, which this protocol excludes.

## 11. Data handling and integrity

- `records.jsonl` (one record per scenario × repetition × configuration), `manifest.json` (git commit,
  production-code-unmodified flag, package versions, model configuration without secrets, dataset hash),
  `nutrition_snapshot.json`, `raw/` plans and C event timelines, `summary.json` and `summary.md`.
- Dry-run output is git-ignored (`evaluation/.gitignore`). Live output is kept for the report.
- No API key is written anywhere: error messages are redacted (`api_key=…` and key-shaped strings), and only
  the model id and endpoint host are logged.
- Results are reported exactly as produced. Failed and errored runs stay in the denominator of the failure rate
  and are never silently re-run. A re-run is a new labelled run, listed in the report.
