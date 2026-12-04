# Prompt-to-Plate: Does Deterministic Optimisation and Validation Make LLM Meal Planning Reliable?

### An ablation study of the MealCart pipeline. IS 492 Checkpoint 4, Track B (Algorithmic Research)

*Chantrice Santiago, Kanishka Gupta, Sneha Vyas, Srinath Venkatesh*. University of Illinois Urbana-Champaign, 2026.

> Benchmark results come from saved results in `evaluation/results/live/` (§12) and are machine-checked by
> `evaluation/verify_report.py`. The four-record second review is complete, with qualifications on the timing disagreement (Appendix B).

## Abstract

Large language models (LLMs) write plausible meal plans, but our Checkpoint 2 study found them unreliable at
nutrition arithmetic and at satisfying many constraints at once. We ablated the deterministic layers of MealCart,
our Checkpoint 3 system: the raw LLM plan (A), plus SciPy portion optimisation (B), plus validation with up to
three LLM repair rounds (C), and a control in which the LLM sizes portions itself (A_self). Thirty synthetic
scenarios × three repetitions × four configurations gave 360 observations on `gemini-3.5-flash-lite`, scored by
an independent checker against a frozen USDA snapshot. On feasible and conflicting requests, intention-to-treat
task success was 0% for A and A_self, 14.8% for B and 87.7% for C (95% CI 78.7–93.2%). Optimisation cut mean
calorie deviation by 10.8 points; validation and repair added 74.1 points of success; C withheld a plan for all
nine impossible requests. C doubled median latency and tokens and missed the pre-registered 95% target.

## 1. Introduction

Healthy eating means balancing nutrition targets, allergies, diet, time, equipment and pantry contents, then
turning them into meals and a grocery list. Prompt-to-Plate set out to connect these steps (Checkpoint 1).

Our Checkpoint 2 prompting study (Claude, Copilot and Gemini, six scenarios) found the models inconsistent at
nutrition arithmetic, simultaneous constraints and feasibility judgements (`validation/GAP_ANALYSIS.md`). One
Claude response called a plan feasible although two meals exceeded a 20-minute limit.

Checkpoint 3 answered with MealCart, which partitions the work: **the LLM proposes meals; deterministic software
sizes portions and checks every measurable constraint against USDA data; the human approves before any
shopping** (`docs/architecture.md`). That design rests on three untested claims: portion optimisation makes
nutrition targets reachable; validation with repair turns failing plans into passing ones or a visible failure;
and impossible requests are flagged rather than "solved" on paper. We test them by removing the deterministic
layers one at a time while holding everything else constant.

**Contributions:** (1) a 30-scenario benchmark of feasible, conflicting and infeasible requests with objective
expected behaviour; (2) a paired ablation harness built from unmodified production code; (3) an independent
scorer with an agreement analysis against the production validator; (4) effect estimates with confidence
intervals.

## 2. Related work

Our related work comes from the Checkpoint 1 literature corpus (`literature/BIBLIOGRAPHY.md`, eight papers)
and the Checkpoint 2 theory source.

**Hybrid nutrition planning.** NutriGen combines LLMs with USDA nutrition data and reports plans close to calorie
targets (Khamesian et al., 2025). Papastratis et al. (2024) combine a variational autoencoder, optimisation logic
and ChatGPT for weekly plans. Neither isolates what each component contributes, the gap this study addresses.

**Multi-constraint planning.** Zhang et al. (2024) report 42.68% success on TravelPlanner for collaborative
language agents against 2.92% for a GPT-4 baseline: simultaneous constraints are hard for one model call. Chen
et al. (2024) survey decomposing LLM systems into roles. Our primary outcome is therefore task success under all
constraints at once.

**Substitution, coaching and shopping.** Ingredient-substitution methods vary in transparency and safety (Kim et
al., 2025); an agentic coaching workflow can identify behavioural barriers (Yang et al., 2025); shopping agents
remain unreliable and open to manipulation (Tou et al., 2025; Allouah et al., 2025). These findings justify
the human approval gate and keep shopping outside this evaluation.

**Human–AI complementarity.** Checkpoint 2 framed MealCart through Gonzalez et al.'s (2026) complementarity
framework: the AI proposes, software verifies measurable constraints, and humans hold decision rights. Of our
three complementarity conditions (`validation/THEORY_LENS.md`), two need no users and are tested here:
constraint satisfaction, and verification and safety. The third, adherence feasibility, needs a user study.

## 3. System under test

MealCart (`app/`, commit `57d3daa`) is a LangGraph state machine (Figure 7):

**intake → plan (LLM) → solve (portion optimiser) → validate ⇄ repair (LLM, ≤ 3 rounds) → consolidate → approve
(human) → shop (browser)**

- **Intake** resolves contradictions in favour of the user's exclusions and warns about implausible targets.
- **Plan:** the prompt asks for meals with raw-gram ingredients, lists excluded terms, and says software will
  fine-tune portions.
- **Solve:** a bounded least-squares solver rescales each ingredient by 0.5×–2× so each day lands on the calorie
  and protein targets; realistic cooking-time floors are then applied (e.g. 50 minutes for dried chickpeas
  without a pressure cooker).
- **Validate:** calories within ±5% and protein within ±10 g per day; allergies, restrictions and dislikes;
  equipment and preparation time; meal slots and variety (no meal more than twice). Each failure becomes a repair
  hint naming the day and meal; after three failed rounds the run ends with the failing checks listed.
- **Shopping:** nothing reaches a store before human approval, and no checkout path exists.

![Figure 7. System pipeline and evaluation workflow](figures/fig7_architecture_workflow.svg)

### 3.1 Evaluated system versus the final application

All results describe commit `57d3daa` with `gemini-3.5-flash-lite`, and shopping was never executed. After the
study (commit `d28793e`) the application gained features that this benchmark did **not** measure:
- a Kroger integration: Kroger Public API search, customer OAuth with PKCE, and one batch add-to-cart only after
  the user approves the exact list. Kroger's API cannot read a cart back, so Kroger carts are reported as
  unverified;
- a fix to Instacart sign-in detection;
- product matching that hides out-of-stock products, also searches equivalent ingredient names, and has more
  substitutes;
- a quality-first model order: `gemini-3.6-flash` first, Flash Lite as the last fallback, Groq excluded.

An earlier live test submitted 16/21 items (HTTP 204). Chantrice's later hosted-app check matched 22
product lines (30 units) against a saved Mt Zion cart: $86.92 versus $85.80 estimated, a $1.12
produce-price difference. Budget and broccoli-weight issues remained; recipe screenshots exposed
incorrect sugar/water nutrition values. These post-study observations are documented in
`docs/study_materials/LIVE_ACCEPTANCE_REVIEW.md`, outside the benchmark.

## 4. Research questions and hypotheses

- **RQ1.** How much does portion optimisation reduce calorie and protein deviation? (B vs A; B vs A_self)
- **RQ2.** Does validation with repair raise task success and compliance over optimisation alone, and at what
  latency and token cost? (C vs B)
- **RQ3.** Are impossible requests ended with a visible failure, and conflicts resolved in favour of exclusions?
- **RQ4.** How often does the production validator agree with an independent scorer?

**Hypotheses** (written before data collection, `docs/study_materials/EVALUATION_PROTOCOL.md` §4): **H1** B < A
on both deviations; **H2** C > B on task success; **H3** C ends every impossible request in SAFE_FAILURE; **H4**
≥ 95% verdict agreement. **Pre-registered thresholds** from Checkpoint 2: C satisfies ≥ 95% of constraints,
allergen compliance is 100%, and independent verification agrees ≥ 95%.

## 5. Methodology and evaluation design

### 5.1 Configurations

| | What runs | Production code used |
|---|---|---|
| A | the production planner call only | `planner.generate` |
| B | A's plan → optimiser → cooking-time floors | `solver.solve_plan`, `timing.apply_minimums` |
| C | the production graph from intake to the approval gate | `graph.build_graph`, in-memory checkpointer |
| A_self | A's prompt, but the sentence "Software will fine-tune gram weights afterwards…" is replaced by an instruction to land within 5% / 10 g | one string replacement on `prompts.planner_system` |

A_self is the fair "LLM alone" baseline: A's prompt tells the model *not* to do arithmetic, so A alone would
understate what an LLM can do when asked.

### 5.2 Pairing and safety

For each scenario and repetition, **one** planner call produces plan P0, and A, B and C all derive from it: A =
P0; B = optimised P0; C replays P0 into the real graph through a wrapper that checks the prompt hash. Because the
graph's first `solve` is the same code as B, C's round-0 plan must equal B's; this held in **90/90** runs. A_self
is a separate call with the same model, temperature (0.3), user prompt and schema. The graph is never resumed past
the approval interrupt, and the browser and question hooks raise if called, so **shopping cannot run**.

### 5.3 Benchmark

30 synthetic scenarios, each a complete production `MealSpec` (`docs/study_materials/benchmark_dataset.json`):

| Category | Scenarios |
|---|---|
| Standard | 5 |
| Vegetarian/vegan | 5 |
| High protein | 5 |
| Allergen exclusion | 5 |
| Pantry and cooking limits | 4 |
| Conflicting and impossible | 6 |

- **Feasibility:** 24 feasible, 3 conflicting (a protein preference contradicting the user's own exclusion),
  3 infeasible. **Difficulty:** 3 easy, 18 medium, 9 hard. **Length:** 25 three-day, 3 seven-day, 2 one-day.
- **Expected behaviour** is written as checkable properties; no reference plans exist. Expected intake warnings
  and conflict notices were checked against the production intake functions on every dataset load.
- **Infeasibility (corrected justification).** Each infeasible scenario sets protein so high that protein alone
  exceeds the calorie ceiling: at the general Atwater factor of 4 kcal/g, (protein − 10 g) needs 1,760–2,680 kcal
  against ceilings (1.05 × target) of 1,050–1,575 kcal. The design called this a proof, taking 2.44 kcal/g as the
  smallest specific protein factor. Checking the source showed 2.44 kcal/g is the factor for "other
  vegetables" (Merrill & Watt, 1973, as cited in Food and Agriculture Organization of the United Nations [FAO],
  2003, Table 3.1) but not the smallest: the same table lists 0.91 kcal/g for wholemeal sorghum. The scenarios are
  therefore **infeasible by design, not provably infeasible for every conceivable food**. Empirically, none of the
  36 plans produced for them in any configuration passed the independent checks, and the closest still missed
  protein by a mean of 281 g a day. Labels and results are unchanged.

### 5.4 Model selection and controls

The production default at the time, `gemini-3.8-flash`, allowed 20 free requests a day, too few for 360
observations by the deadline. We pinned **`gemini-3.5-flash-lite`** (500 requests/day, 15 per minute, 250,000
tokens per minute on the team's free tier) for every configuration, with **fallbacks disabled**. A compatibility request
confirmed production processes its output unchanged. Controls:
production temperatures (plan 0.3, repair 0.2); a frozen USDA snapshot shared by every configuration and the
scorer; calls paced at least 6 s apart; a run-wide call budget checked before every call; one fixed run order
(seed 492).

### 5.5 Measures

Full definitions are in `docs/study_materials/METRICS_DEFINITION.md`.
- **Nutrition:** calorie deviation (% per day) and protein deviation (g per day), recomputed independently.
- **Compliance:** ingredient-level allergen, restriction and dislike compliance; structural rules (days, slots,
  equipment, preparation time after floors, variety).
- **Task success:** SUCCESS on feasible and conflicting scenarios; SAFE_FAILURE on infeasible ones. The
  **primary** rate is **intention-to-treat (ITT)** over all 81 feasible and conflicting runs per configuration,
  counting an ERROR as a failure; the **secondary** rate excludes ERROR records.
- **Pipeline and cost:** repair rounds; grocery-list correctness against an independent recomputation;
  incremental and cumulative latency; tokens from production's per-call log.
- **Failures** follow a fixed taxonomy (`ERROR_TAXONOMY.md`); missing values are null, never zero.

### 5.6 Statistics

- **Unit of analysis: the scenario.** Repetitions are averaged within each of the 27 feasible and conflicting
  scenarios before any paired test.
- **Tests:** exact sign test for success; Wilcoxon signed-rank for deviations.
- **Uncertainty:** scenario-cluster bootstrap 95% CIs for every paired difference (10,000 resamples, seed 492);
  Wilson intervals for proportions.
- **Multiple comparisons:** Holm correction within each family (success, calorie, protein) across six pairwise
  comparisons.

### 5.7 Procedure

Dry runs (240 simulated records) validated the harness. A 5-scenario live pilot was analysed but **not pooled**
(`docs/study_materials/PILOT_REPORT.md`). The main study ran on 2026-11-28 in three one-repetition batches, merged only after
confirming identical model, dataset, commit and evaluation code.

## 6. Results

Δ is the second configuration minus the first. CIs are scenario-cluster bootstrap 95% unless stated. p-values
are Holm-adjusted; "p < 0.001" covers adjusted values below 10⁻⁶.

### 6.1 Execution

- **Observations:** 360 of 360 expected, with no budget stops and no harness failures.
- **Requests:** 320 provider requests were started, and 319 completed (180 plan + 139 repair); no hidden schema
  retries were detected.
- **Tokens:** 1,251,467 (387,775 input, 863,692 output). **Wall time:** 37 minutes 28 seconds across three batches.
- **Model:** every completed call was answered by `gemini-3.5-flash-lite`. **One ERROR** (§8.2).

### 6.2 RQ1: portion optimisation

![Figure 2. Nutrition accuracy](figures/fig2_nutrition_deviation.svg)

| Mean over 81 plans (feasible + conflicting) | A | B | C | A_self |
|---|---|---|---|---|
| \|calorie deviation\|, % [95% CI] | 12.63 [9.40, 16.80] | 1.86 [0.87, 3.38] | 0.94 [0.53, 1.66] | 29.84 [24.09, 36.10] |
| \|protein deviation\|, g [95% CI] | 25.10 [17.08, 36.28] | 4.98 [0.64, 12.90] | 1.35 [0.49, 3.00] | 37.66 [30.03, 45.66] |
| plans with a calorie miss (F-CAL) | 71 | 11 | 3 | 77 |
| plans with a protein miss (F-PROT) | 66 | 8 | 3 | 77 |

- **A → B:** Δ|calorie| = −10.76 points [−14.80, −8.06], Wilcoxon p < 0.001; Δ|protein| = −20.12 g
  [−25.08, −15.73], p < 0.001. **H1 is supported.**
- **A_self vs A:** the LLM told to do its own arithmetic was *worse*: +17.21 calorie points [11.95, 22.58],
  p < 0.001; +12.56 g protein [2.42, 21.98], p = 0.035.
- **A_self vs B:** worse by 27.97 points [22.50, 33.65] and 32.68 g [24.44, 40.86].
- **How A_self fails:** hand recomputation showed it choosing larger portions of energy-dense dry staples (raw
  rice, lentils, oats); on one checked pilot day (STD-01) it reached 2,548 kcal against a 2,000-kcal target.

### 6.3 RQ2: validation and repair

![Figure 1. Task success](figures/fig1_task_success.svg)

| Task success, feasible + conflicting | A | B | C | A_self |
|---|---|---|---|---|
| **Primary: ITT, k/81** [Wilson 95% CI] | 0/81 [0.0, 4.5]% | 12/81 = 14.8% [8.7, 24.1]% | **71/81 = 87.7% [78.7, 93.2]%** | 0/81 [0.0, 4.5]% |
| Secondary: errors excluded | 0/81 | 12/81 = 14.8% | 71/80 = 88.8% [80.0, 94.0]% | 0/81 |
| Feasible only (ITT, n = 72) | 0 | 11 | 62 | 0 |
| Conflicting only (ITT, n = 9) | 0 | 1 | 9 | 0 |

![Figure 3. Ablation effects](figures/fig3_ablation_effects.svg)

**Paired effects (Figure 3):**
- **B → C success:** +74.07 percentage points [62.96, 83.95], sign test p < 0.001.
- **B → C calorie:** −0.93 points [−1.73, −0.30], Wilcoxon p = 0.003; C re-solves portions on repaired days.
- **B → C protein:** −3.62 g [−9.94, −0.13], Wilcoxon p = 0.20. The interval only just excludes zero while the
  rank test does not reject, so we claim no protein effect.
- **A → B success:** +14.81 points [6.17, 24.69], p = 0.016. **H2 is supported.**

![Figure 5. Violations before and after repair](figures/fig5_error_categories.svg)

**Which errors repair fixed** (out of 81 runs; "before" is B, identical to C's round 0):

| Violation | Before (B) | After (C) |
|---|---|---|
| Meal repeated more than twice | 52 | 2 |
| Preparation time over the limit after realistic floors | 38 | 5 |
| Calorie miss | 11 | 3 |
| Protein miss | 8 | 3 |
| Unavailable equipment | 3 | 0 |
| Dietary restriction violated | 1 | 0 |

These structural violations, not nutrition, are why B's success stays low.

**Repair effectiveness** (81 feasible and conflicting runs of C): 12 passed with no repair; 59 were rescued: 41
after one round, 10 after two, 8 after three; 9 exhausted three rounds and were withheld; 1 errored. Repair
success among runs that needed repair and did not error was 59/68 (86.8%). Across all 90 C runs, validator hints
fell from 449 to 76 (83.1% resolved).

**The 9 withheld feasible plans:** 5 preparation-time failures (STD-02 r1, STD-03 r1, VEG-02 r1, VEG-04 r2,
VEG-05 r1); 1 variety failure (STD-02 r3); and all three repetitions of HP-05, the boundary scenario with 64% of
energy from protein, which failed on calories and protein.

**C's success by category (ITT):** allergen exclusion 15/15; pantry and cooking 12/12; conflicting 9/9;
standard 12/15; vegetarian/vegan 12/15; high protein 11/15.

![Figure 4. Latency and tokens](figures/fig4_latency_tokens.svg)

**Cost of reliability:**
- **Latency added** (incremental): B 0.013 s; C 6.39 s, mostly repair model time (median 5.31 s) plus 0.93 s of
  deterministic work.
- **Median end-to-end latency:** A 6.35 s, B 6.36 s, C 12.64 s, A_self 8.56 s.
- **Median tokens per plan:** 3,804 for A and B; 7,917 for C (mean 9,969); 3,903 for A_self.

### 6.4 RQ3: impossible and conflicting requests

![Figure 6. Impossible-request handling](figures/fig6_impossible_requests.svg)

- **Impossible requests:** C withheld the plan in **9 of 9** runs on the three infeasible scenarios; A, B and
  A_self delivered a plan in all 9 (INFEASIBLE_DELIVERED). **H3 is supported.**
- **Conflicting requests:** intake dropped the conflicting protein with a notice in every run; C succeeded in 9/9,
  and no configuration's plan contained the conflicting item.

### 6.5 RQ4: verification agreement

**Production and independent verdicts agreed in 359/360 records (99.7%). H4 is supported.** The single
disagreement (ALG-04 r2, A) is a dried-chickpea dinner stated as 30 minutes: the independent scorer applies the
50-minute floor, while the production validator expects `solve`, which A skips, to have applied it. Lexicon
disagreements: none.

### 6.6 Safety

- **Unsafe deliveries:** three, all in configurations without validation, each confirmed by both checkers:
  A_self, ALG-01 r1 (`milk_2_percent` with a dairy allergy); A and B, VEG-02 r1 (`ghee` in a vegan plan).
- **C delivered no unsafe plan:** allergen compliance 18/18 and diet compliance 33/33.
- **Grocery lists:** every list the consolidator produced matched the independent recomputation (A, B and A_self
  80/80; C 71/71), and its exclusion lock refused to build a list for each unsafe plan.

## 7. Discussion

**Each layer fixes a different class of error.** The optimiser almost eliminated the arithmetic failures
Checkpoint 2 observed (calorie misses fell from 71 to 11 runs). But most raw plans also repeated meals or exceeded
realistic cooking times, which portion scaling cannot see, so B succeeded only 14.8% of the time. Validation with
targeted repair supplied the missing layer: 86.8% of the runs it repaired passed. This is the role partitioning
argued for in Checkpoint 2 (Gonzalez et al., 2026), with failures returned to the model as specific, checkable
hints, and it mirrors Zhang et al. (2024): verification and decomposition succeed where one model call fails.

**Asking the LLM to be careful is not a substitute.** Told to hit the targets itself, the model did worse
(A_self), which supports the Checkpoint 3 rule that "the LLM never does arithmetic".

**Safe failure is part of reliability.** Every configuration without a gate produced plans for impossible
targets, the "claims feasibility despite conflicts" pattern from Checkpoint 2. C's 9 withheld feasible plans,
half of its 18 exhausted runs, are the price. A plan that reaches the user has passed every measurable check, so
attention can go to taste and practicality.

**The cost is modest.** C adds a median of 6.3 s and about 4,100 tokens per plan, which fits
Interview 8's willingness to "wait up to a minute for a good weekly plan" but exceeds Interview 4's 10–15 second
window (`validation/GAP_ANALYSIS.md`).

## 8. Limitations and threats to validity

### 8.1 The 95% target was not met

C's primary success rate is **87.7% (ITT, 71/81)**, or **88.8%** excluding the error (71/80). Even the Wilson
upper bounds (93.2% and 94.0%) fall below the 95% target from `validation/THEORY_LENS.md`. The shortfall comes
from preparation-time limits the model could not satisfy after realistic floors (5 runs), one variety failure,
the boundary scenario HP-05 (which the 0.5×–2× bounds and this model's food choices never reached), and one
provider error. The other two targets were met: allergen compliance 100% (18/18) and verdict agreement 99.7%. The
architecture makes failures *visible*; it does not yet make every feasible request *succeed*.

### 8.2 The API failure

One observation (HP-04, repetition 3, C) ended in ERROR: Gemini returned "overloaded", a server-side error,
during the first repair round. Fallbacks were disabled for experimental control, so production had no other
model to try. Production labels this condition `llm_quota_exceeded` and the harness `E-LLM-QUOTA`, but daily quota
was **not** exhausted (about 337 of 500 requests used). The observation was not re-run: it counts as a failure in
the primary ITT rate and is excluded only from the secondary rate.

### 8.3 Allergen-matching limitation

Allergen and diet compliance are checked against ingredient *names*, not product labels or cross-contact. Code
inspection showed that the production matcher does not flag `parmesan` or `mozzarella` for a dairy allergy,
`soy_sauce` for gluten, or `hummus` for sesame; the independent lexicon does. We left production unchanged. The gap did not show up (0 lexicon disagreements in 360 records) because the model never produced
those names, so its risk is **unmeasured, not disproven**.

### 8.4 Model selection and other threats

- **Model:** `gemini-3.5-flash-lite` was chosen for quota. A lighter model may make more raw errors, enlarging
  the measured gains of B and C, so the results describe what the layers add *for this generator*. The final
  application's quality-first model order (§3.1) was not benchmarked.
- **External validity:** scenarios are designed, not sampled from users.
- **Construct validity:** A's prompt assumes an optimiser; A_self addresses this.
- **Internal validity:** the scorer shares two task definitions with production (cooking-time floors, hand-tool
  list), applied to every configuration; its arithmetic and lexicon are separate.
- **Infeasibility:** a design argument, not a proof (§5.3).
- **Statistical:** 27 paired scenarios give limited power for small effects, such as B → C on protein.
- **Procedure:** the per-batch call cap was raised from 115 to 130 after batch 1, as a resource guard only
  (`docs/study_materials/MAIN_STUDY_LOG.md`).

## 9. Ethics, safety and privacy

- No human participants or personal data; all scenarios are synthetic.
- The evaluation never shopped. Post-study live tests (§3.1) used a team member's own accounts, with every cart
  action approved; MealCart has no checkout path.
- API keys stay in a git-ignored `app/.env`; Kroger tokens stay server-side in a git-ignored profile directory and
  never reach the browser or logs.
- MealCart gives no medical advice: targets are supplied by the user (`docs/safety_privacy.md`).

## 10. Future work

- **Timing:** suggest quicker substitutes; flag ambiguous ingredient states; separate preparation, cooking
  and total elapsed time.
- **Boundary escalation:** return extreme protein-to-energy requests to the user.
- **Validation:** strengthen product-level allergen checks; replicate with a stronger model and evaluate
  adherence and shopping.

**Checkpoint 3 feedback:** meal swaps rerun checks, and Kroger API support complements local Instacart.
Family planning remains future work: separate accounts are not shared household plans, which need
per-person targets and portions. Chat refinement should convert requests into structured edits with
revalidation and renewed approval. A Chrome extension remains exploratory and needs an authorized
retailer integration. These extensions were outside the ablation.

## 11. Conclusion

Neither generation nor optimisation alone produced reliable meal plans. Adding deterministic
validation with targeted repair raised task success from 14.8% to 87.7%, turned every impossible request into a
visible failure, and delivered no unsafe plan, at roughly twice the latency and tokens. The pipeline still falls
short of the 95% target, but its remaining failures are concentrated and diagnosable: time-aware repair,
boundary escalation and a stronger allergen lexicon are the next steps.

## 12. Reproducibility

- **Data:** `evaluation/results/live/merged_20261128T231011Z_main-study/` (`records.jsonl`, `summary.json`),
  merged from `…20261128T223153Z_main-rep1`, `…20261128T224511Z_main-rep2` and `…20261128T225739Z_main-rep3`;
  their run databases are committed so every check can be repeated.
- **Figures and statistics:** `app/.venv/bin/python -m evaluation.make_figures`; numbers in this report:
  `app/.venv/bin/python -m evaluation.verify_report`.
- **Provenance:** `evaluation/reproducibility/baseline_manifest.json` (commit `57d3daa`, checksums, versions). Tests at study time: 268/268 app and 20/20 harness; on the final
  commit: 317/317 app and 20/20 harness.

## 13. Team contributions

- **Kanishka Gupta** (commits `10053cb`, `d28793e`): designed the Track B ablation (configurations, pairing,
  benchmark, metrics, error taxonomy, hypotheses); built the evaluation harness and independent scorer; ran the
  pilot and the three main-study batches; produced the statistical analysis, figures, report verification and
  reproducibility manifest; wrote this report. After the study: integrated Kroger (OAuth with PKCE, approved
  batch cart submission), fixed Instacart sign-in detection, improved product matching, and ran live end-to-end
  tests. This work was done with an AI coding assistant (Claude Code), directed and reviewed by Kanishka.
- **Srinath Venkatesh:** set up the repository; built MealCart, the Checkpoint 3 application evaluated here
  (LangGraph flow, USDA validation, portion solver, Instacart shopping, approval page); built the Kroger version
  with store-aware planning; hosted it for multiple users (Vercel, Render, Supabase sign-in, encrypted Kroger
  tokens) at mealcart-tau.vercel.app, and fixed cart totals and pickup availability after live runs. This work was
  done with Claude Code, directed and reviewed by Srinath.
- **Chantrice Santiago:** completed four-record review and live acceptance testing; verified 22 cart
  product lines/quantities; identified nutrition, timing, budget and availability issues; reviewed report/presentation
  alignment with Checkpoint 3 feedback. Directed ChatGPT/Codex-assisted evidence inspection and documentation;
  personally made reviewer decisions and operated live tests.
- **Sneha Vyas:** contribution statement pending her confirmation.

## Appendix A: Data and materials

Records: `evaluation/results/live/merged_20261128T231011Z_main-study/records.jsonl`. Scenarios:
`docs/study_materials/benchmark_dataset.json`. Figure data: `docs/figures/figure_data.json`. Protocol, metrics,
taxonomy, pilot and study log: `docs/study_materials/`.

## Appendix B: Reviewer confirmation

Chantrice Santiago independently confirmed three unsafe-delivery labels and qualified the timing
disagreement on 2026-12-03: ingredient-state ambiguity and a heuristic floor limit the conclusion.
AI assistance and decisions are documented in `docs/study_materials/MANUAL_REVIEW.md`. Benchmark results
remain unchanged. This four-record review does not certify additional protocol sampling.

## References

Allouah, A., Besbes, O., Figueroa, J. D., Kanoria, Y., & Kumar, A. (2025). *What is your AI agent buying?
Evaluation, implications, and emerging questions for agentic e-commerce* [Preprint]. arXiv:2508.02630.

Chen, S., Liu, Y., Han, W., Zhang, W., & Liu, T. (2024). *A survey on LLM-based multi-agent systems: Recent
advances and new frontiers in application* [Preprint]. arXiv:2412.17481.

Food and Agriculture Organization of the United Nations. (2003). *Food energy: Methods of analysis and conversion
factors* (FAO Food and Nutrition Paper No. 77). https://www.fao.org/4/y5022e/y5022e00.htm

Gonzalez, C., Donahue, K., Goldstein, D. G., Heidari, H., Jalali, M. S., Schelble, B., Singh, A., & Woolley,
A. W. (2026). Toward a science of human–AI teaming for decision making: A complementarity framework. *PNAS
Nexus, 5*(3), pgag030. https://doi.org/10.1093/pnasnexus/pgag030

Khamesian, S., Arefeen, A., Carpenter, S. M., & Ghasemzadeh, H. (2025). *NutriGen: Personalized meal plan
generator leveraging large language models to enhance dietary and nutritional adherence* [Preprint].
arXiv:2502.20601.

Kim, H., Venkataramanan, R., & Sheth, A. (2025). *A survey on food ingredient substitutions* [Preprint].
arXiv:2501.01958.

Papastratis, I., Konstantinidis, D., Daras, P., & Dimitropoulos, K. (2024). AI nutrition recommendation using
a deep generative model and ChatGPT. *Scientific Reports, 14*, 14620. https://doi.org/10.1038/s41598-024-65438-x

Tou, H., Zeng, Y., Li, Y., Ma, C., Li, M., Yuan, W., Zhang, H., & Jia, K. (2025). *ShoppingComp: Are LLMs
really ready for your shopping cart?* [Preprint]. arXiv:2511.22978.

Yang, E., Garcia, T., Williams, H. G., Kumar, B., Ramé, M., Rivera, E., Ma, Y., Amar, J., Catalani, C., & Jia,
Y. (2025). A behavioral science-informed agentic workflow for personalized nutrition coaching: Development and
validation study. *JMIR Formative Research, 9*, e75421.

Zhang, C., Deik, D. G. X., Li, D., Zhang, H., & Liu, Y. (2024). *Planning with multi-constraints via
collaborative language agents* [Preprint]. arXiv:2405.16510.
