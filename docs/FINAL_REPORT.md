# Prompt-to-Plate: Does Deterministic Optimisation and Validation Make LLM Meal Planning Reliable?

### An ablation study of the MealCart pipeline. IS 492 Checkpoint 4, Track B (Algorithmic Research)

*Chantrice Santiago, Kanishka Gupta, Sneha Vyas, Srinath Venkatesh*. University of Illinois Urbana-Champaign, 2026.

> **Pending:** team contributions (§13) and second-reviewer confirmation (`docs/study_materials/MANUAL_REVIEW.md`).
> All numbers come from saved results in `evaluation/results/live/` (§12).

## Abstract

LLM meal planners produce plausible plans, but our Checkpoint 2 study found them unreliable at nutrition
arithmetic and at satisfying many constraints at once. We ablated the deterministic layers of MealCart, our
Checkpoint 3 system:
- **A**: the raw LLM plan;
- **B**: plus SciPy portion optimisation;
- **C**: plus validation and up to three LLM repair rounds;
- **A_self**: a control in which the LLM is told to hit the targets itself.

We ran 30 synthetic scenarios × 3 repetitions × 4 configurations (360 observations) on `gemini-3.5-flash-lite`.
Outputs were scored by an independent checker against a frozen USDA snapshot.
- **Task success on feasible and conflicting requests (intention-to-treat):**
  - A and A_self: 0/81.
  - B: 12/81 (14.8%).
  - C: 71/81 (87.7%; Wilson 95% CI 78.7–93.2%).
- **Optimisation removed most nutrition error:** paired change in mean absolute calorie deviation −10.8 points
  (95% CI −14.8 to −8.1).
- **Validation and repair added 74.1 percentage points of success** (95% CI 63.0 to 84.0), mainly by fixing
  meal-variety and preparation-time violations that the optimiser cannot see.
- **Impossible requests:** C withheld a plan in 9 of 9 runs; every other configuration delivered one.
- **LLM-only control:** telling the LLM to do its own arithmetic made calorie deviation worse by 17.2 points.
- **Cost:** C roughly doubles median latency (6.35 s → 12.64 s) and tokens (3,804 → 7,917).
- **Below target:** C did not reach the project's pre-registered 95% constraint-satisfaction target.

## 1. Introduction

Healthy eating requires balancing calorie and protein targets, allergies, diet, dislikes, time, equipment and
pantry contents. Those decisions then have to become meals, portions and a grocery list. Prompt-to-Plate set
out to connect these steps in one workflow (Checkpoint 1).

Our Checkpoint 2 prompting study (Claude, Copilot and Gemini, six scenarios) found the models inconsistent at
nutrition arithmetic, simultaneous constraints and feasibility judgements (`validation/GAP_ANALYSIS.md`). One
Claude response called a plan feasible although two meals exceeded a 20-minute limit (Claude P4).

Checkpoint 3 answered with MealCart, which partitions the work: **the LLM proposes meals; deterministic software
sizes portions and checks every measurable constraint against USDA data; the human approves before any
shopping** (`docs/architecture.md`). That design rests on three untested claims:
1. Portion optimisation makes nutrition targets reliably reachable.
2. Validation with repair turns failing plans into passing ones, or into a visible failure.
3. Impossible requests are flagged rather than "solved" on paper.

This report tests them with an ablation: we remove the deterministic layers one at a time, hold everything else
constant, and measure what each contributes.

**Contributions:** (1) a 30-scenario benchmark of feasible, conflicting and provably infeasible requests with
objective expected behaviour; (2) a paired ablation harness built from unmodified production code; (3) an
independent scorer with an agreement analysis against the production validator; (4) effect estimates with
confidence intervals.

## 2. Background and related work

**Hybrid nutrition planning.**
- NutriGen combines LLMs with USDA nutrition data and reports plans close to calorie targets (Khamesian et al.,
  2025).
- Papastratis et al. (2024) combine a variational autoencoder, optimisation logic and ChatGPT to produce weekly
  plans.

Both motivate pairing generation with computation. Neither isolates what each component contributes, which is
the gap this study addresses.

**Multi-constraint planning.**
- Zhang et al. (2024) report 42.68% success on TravelPlanner for collaborative language agents, against 2.92%
  for a GPT-4 baseline. Simultaneous constraints are hard for a single model call.
- Chen et al. (2024) survey decomposing LLM systems into specialised roles.

We therefore use task success under all constraints at once as the primary outcome.

**Substitution, coaching and shopping.**
- Ingredient-substitution methods vary in transparency and safety (Kim et al., 2025).
- An agentic coaching workflow can identify behavioural barriers (Yang et al., 2025).
- Shopping agents remain unreliable and open to manipulation (Tou et al., 2025; Allouah et al., 2025).

These findings justify MealCart's human approval gate. They are also why shopping is outside this evaluation.

**Human–AI complementarity.** Checkpoint 2 framed MealCart through Gonzalez et al.'s (2026) complementarity
framework: the AI proposes, software verifies measurable constraints, and humans hold decision rights. Of our
three complementarity conditions (`validation/THEORY_LENS.md`), two need no users and are tested here:
constraint satisfaction, and verification and safety. The third, adherence feasibility, needs a user study.

## 3. System under test

MealCart (`app/`, commit `57d3daa`) is a LangGraph state machine (Figure 7):

**intake → plan (LLM) → solve (portion optimiser) → validate ⇄ repair (LLM, ≤ 3 rounds) → consolidate → approve
(human) → shop (browser)**

- **Intake** resolves contradictions in favour of the user's exclusions (e.g. chicken requested by a vegetarian)
  and warns about implausible targets.
- **Plan:** the planner prompt asks the model for meals and raw-gram ingredients, lists every excluded term, and
  states that software will fine-tune portions.
- **Solve:** a bounded least-squares solver rescales each ingredient by 0.5×–2× so each day lands on the calorie
  and protein targets. Realistic cooking-time floors are then applied (e.g. 50 minutes for dried chickpeas
  without a pressure cooker).
- **Validate:** the validator checks:
  - calories within ±5% and protein within ±10 g per day;
  - allergies, restrictions and dislikes;
  - equipment and preparation time;
  - meal slots and variety (no meal more than twice).

  Each failure becomes a repair hint naming the day and meal.
- **After three failed repair rounds** the run ends with the failing checks listed.
- **Shopping:** nothing reaches the store before human approval, and no checkout path exists.

![Figure 7. System pipeline and evaluation workflow](figures/fig7_architecture_workflow.svg)

## 4. Research questions and hypotheses

- **RQ1.** How much does deterministic portion optimisation reduce calorie and protein deviation? (B vs A; B vs A_self)
- **RQ2.** Does validation with repair raise task success and constraint compliance over optimisation alone, and
  at what latency and token cost? (C vs B)
- **RQ3.** Are impossible requests ended with a visible failure, and conflicting preferences resolved in favour of
  exclusions?
- **RQ4.** How often does the production validator agree with an independent scorer?

**Hypotheses** (written before data collection, `docs/study_materials/EVALUATION_PROTOCOL.md` §4):
- **H1:** B < A on both deviations.
- **H2:** C > B on task success.
- **H3:** C ends every impossible request in SAFE_FAILURE.
- **H4:** ≥ 95% verdict agreement.

**Pre-registered thresholds** from Checkpoint 2:
- C satisfies ≥ 95% of constraints;
- allergen compliance is 100%;
- independent verification agrees ≥ 95%.

## 5. Method

### 5.1 Configurations

| | What runs | Production code used |
|---|---|---|
| A | the production planner call only | `planner.generate` |
| B | A's plan → optimiser → cooking-time floors | `solver.solve_plan`, `timing.apply_minimums` |
| C | the production graph from intake to the approval gate | `graph.build_graph`, in-memory checkpointer |
| A_self | A's prompt, but the sentence "Software will fine-tune gram weights afterwards…" is replaced by an instruction to land within 5% / 10 g | one string replacement on `prompts.planner_system` |

A_self is the fair "LLM alone" baseline. A's prompt tells the model *not* to do arithmetic, so A alone would
understate what an LLM can do when asked.

### 5.2 Pairing and safety

For each scenario and repetition, **one** planner call produces plan P0, and all of A, B and C derive from it:
- **A** = P0.
- **B** = optimised P0.
- **C** replays P0 into the real graph through a wrapper that checks the prompt hash.

Because the graph's first `solve` is the same code as B, C's round-0 plan must equal B's. This held in **90/90**
runs. A_self is a separate call with the same model, temperature (0.3), user prompt and schema.

The graph is never resumed past the approval interrupt, and the browser and question hooks raise if called, so
**shopping cannot run**.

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

- **By feasibility:** 24 feasible, 3 conflicting (a protein preference contradicting the user's own exclusion),
  3 infeasible.
- **By difficulty:** 3 easy, 18 medium, 9 hard.
- **By length:** 25 three-day, 3 seven-day and 2 one-day plans.
- **Infeasibility is proven, not asserted.** Taking 2.44 kcal per gram of protein as the smallest
  Atwater-specific protein factor (**citation to be added by the team**), 2.44 × (protein − 10 g) exceeds
  1.05 × the calorie target for each infeasible scenario.
- **Expected behaviour** is written as checkable properties; no reference plans exist.
- **Expected intake warnings and conflict notices** were checked against the production intake functions on
  every dataset load.

### 5.4 Model selection and controls

The production default `gemini-3.8-flash` allows 20 free requests per day, which cannot support 360
observations by the deadline. We pinned **`gemini-3.5-flash-lite`** (500 requests/day, 15 per minute,
250,000 tokens per minute on the team's free-tier project) for every configuration, with **fallbacks disabled**.

**Compatibility test.** One request using production's exact first call returned a schema-valid plan that the
production optimiser and validator processed unchanged.

**Controls.**
- Production temperatures: plan 0.3, repair 0.2.
- A frozen USDA nutrition snapshot carried across the three batches, shared by every configuration and the scorer.
- Calls paced at least 6 s apart.
- A run-wide call budget checked before every model call.
- One fixed run order (seed 492).

### 5.5 Measures

Full definitions are in `docs/study_materials/METRICS_DEFINITION.md`.
- **Nutrition:** calorie deviation (% per day) and protein deviation (g per day), recomputed independently.
- **Compliance:** ingredient-level allergen compliance; restriction and dislike compliance; structural rules
  (days, slots, equipment, preparation time after floors, variety).
- **Task success:** SUCCESS on feasible and conflicting scenarios; SAFE_FAILURE on infeasible ones.
- **Pipeline measures:** repair rounds, and grocery-list correctness against an independent recomputation.
- **Cost measures:** incremental and cumulative latency; tokens from production's per-call log.
- **Failures:** classified by a fixed taxonomy (`ERROR_TAXONOMY.md`).
- **Missing values** are null, never zero.

**Success denominators.** The **primary** success rate is **intention-to-treat (ITT)**: all 81 feasible and
conflicting runs per configuration, with an ERROR counted as a failure. The **secondary** rate excludes ERROR
records.

### 5.6 Statistics

- **Unit of analysis: the scenario.** Repetitions are averaged within each of the 27 feasible and conflicting
  scenarios before any paired test.
- **Success:** exact sign test on scenario-level differences.
- **Deviations:** Wilcoxon signed-rank.
- **Uncertainty:** every paired difference has a scenario-cluster bootstrap 95% CI (10,000 resamples, seed 492).
  Proportions use Wilson intervals.
- **Multiple comparisons:** Holm correction within each family (success, calorie, protein) across six pairwise
  comparisons.

### 5.7 Procedure

Dry runs (240 simulated records) validated the harness. A 5-scenario live pilot was analysed but **not pooled**
(`docs/study_materials/PILOT_REPORT.md`). The main study ran on 2026-11-28 in three one-repetition batches with
quota checks between them, merged only after confirming identical model, dataset, commit and evaluation code.

## 6. Results

Δ is the second configuration minus the first. CIs are scenario-cluster bootstrap 95% unless stated. p-values
are Holm-adjusted; "p < 0.001" covers adjusted values below 10⁻⁶.

### 6.1 Execution

- **Observations:** 360 of 360 expected, with no budget stops and no harness failures.
- **Requests:** 320 provider requests were started, and 319 completed (180 plan + 139 repair). No hidden schema
  retries were detected.
- **Tokens:** 1,251,467 (387,775 input, 863,692 output).
- **Wall time:** 37 minutes 28 seconds across three batches.
- **Model:** every completed call was answered by `gemini-3.5-flash-lite`.
- **One ERROR**, described in §8.2.

### 6.2 RQ1: portion optimisation

![Figure 2. Nutrition accuracy](figures/fig2_nutrition_deviation.svg)

| Mean over 81 plans (feasible + conflicting) | A | B | C | A_self |
|---|---|---|---|---|
| \|calorie deviation\|, % [95% CI] | 12.63 [9.40, 16.80] | 1.86 [0.87, 3.38] | 0.94 [0.53, 1.66] | 29.84 [24.09, 36.10] |
| \|protein deviation\|, g [95% CI] | 25.10 [17.08, 36.28] | 4.98 [0.64, 12.90] | 1.35 [0.49, 3.00] | 37.66 [30.03, 45.66] |
| plans with a calorie miss (F-CAL) | 71 | 11 | 3 | 77 |
| plans with a protein miss (F-PROT) | 66 | 8 | 3 | 77 |

- **A → B:**
  - Δ|calorie| = −10.76 points [−14.80, −8.06], Wilcoxon p < 0.001.
  - Δ|protein| = −20.12 g [−25.08, −15.73], p < 0.001.
  - **H1 is supported.**
- **A_self vs A:** the LLM told to do its own arithmetic was *worse* than A:
  - +17.21 calorie points [11.95, 22.58], p < 0.001;
  - +12.56 g protein [2.42, 21.98], p = 0.035.
- **A_self vs B:** worse by 27.97 points [22.50, 33.65] and 32.68 g [24.44, 40.86].
- **How A_self fails:** a hand recomputation of saved plans showed it choosing larger portions of energy-dense
  dry staples (raw rice, lentils, oats). On one checked day (STD-01, pilot) it reached 2,548 kcal against a
  2,000-kcal target.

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
- **B → C:**
  - Success: +74.07 percentage points [62.96, 83.95], sign test p < 0.001.
  - Calorie: −0.93 points [−1.73, −0.30], Wilcoxon p = 0.003. C re-solves portions on repaired days that B
    leaves off target.
  - Protein: −3.62 g [−9.94, −0.13], Wilcoxon p = 0.20. The bootstrap interval only just excludes zero while
    the rank test does not reject, so we do not claim a protein effect for B → C.
- **A → B success:** +14.81 points [6.17, 24.69], p = 0.016. **H2 is supported.**

![Figure 5. Violations before and after repair](figures/fig5_error_categories.svg)

**Which errors repair fixed** (Figure 5, out of 81 runs; "before" is B, identical to C's round 0):

| Violation | Before (B) | After (C) |
|---|---|---|
| Meal repeated more than twice | 52 | 2 |
| Preparation time over the limit after realistic floors | 38 | 5 |
| Calorie miss | 11 | 3 |
| Protein miss | 8 | 3 |
| Unavailable equipment | 3 | 0 |
| Dietary restriction violated | 1 | 0 |

These structural violations, not nutrition, are why B's success stays low.

**Repair effectiveness** (all 81 feasible and conflicting runs of C):
- 12 passed with no repair.
- 59 were rescued: 41 after one round, 10 after two, 8 after three.
- 9 exhausted three rounds and were withheld.
- 1 errored.
- Repair success among runs that needed repair and did not error: 59/68 (86.8%).
- Across all 90 C runs, production validator hints fell from 449 to 76 (83.1% resolved).

**The 9 withheld feasible plans:**
- 5 preparation-time failures: STD-02 r1, STD-03 r1, VEG-02 r1, VEG-04 r2, VEG-05 r1.
- 1 variety failure: STD-02 r3.
- All three repetitions of HP-05, the boundary scenario with 64% of energy from protein, which failed on
  calories and protein.

**C's success by category (ITT):**

| Category | C success |
|---|---|
| Allergen exclusion | 15/15 |
| Pantry and cooking | 12/12 |
| Conflicting | 9/9 |
| Standard | 12/15 |
| Vegetarian/vegan | 12/15 |
| High protein | 11/15 |

![Figure 4. Latency and tokens](figures/fig4_latency_tokens.svg)

**Cost of reliability:**
- **Latency added** (incremental): B 0.013 s; C 6.39 s, which is mostly repair model time (median 5.31 s) plus
  0.93 s of deterministic work.
- **Median end-to-end latency:** A 6.35 s, B 6.36 s, C 12.64 s, A_self 8.56 s.
- **Median tokens per plan:** 3,804 for A and B; 7,917 for C (mean 9,969); 3,903 for A_self.

### 6.4 RQ3: impossible and conflicting requests

![Figure 6. Impossible-request handling](figures/fig6_impossible_requests.svg)

- **Impossible requests:** C withheld the plan in **9 of 9** runs on the three infeasible scenarios. A, B and
  A_self delivered a plan in all 9 (INFEASIBLE_DELIVERED). **H3 is supported.**
- **Conflicting requests:** intake dropped the conflicting protein with a notice in every run. C succeeded in
  9/9, and no configuration's plan contained the conflicting item.

### 6.5 RQ4: verification agreement

- **Production and independent verdicts agreed in 359/360 records (99.7%). H4 is supported.**
- **The single disagreement** (ALG-04 r2, A) is a dried-chickpea dinner stated as 30 minutes. The independent
  scorer applies the 50-minute floor; the production validator expects the floor to have been applied by the
  `solve` step, which A skips.
- **Lexicon disagreements:** none.

### 6.6 Safety

- **Unsafe deliveries:** three, all in configurations without validation, each confirmed by both checkers:
  - A_self, ALG-01 r1: `milk_2_percent` with a dairy allergy.
  - A and B, VEG-02 r1: `ghee` in a vegan plan.
- **C delivered no unsafe plan.** Allergen compliance in C's plans was 18/18, and diet compliance 33/33.
- **Grocery lists:** every list the consolidator produced matched the independent recomputation (A, B and A_self
  80/80; C 71/71). Its exclusion lock refused to build a list for each unsafe plan.

## 7. Discussion

**Each layer fixes a different class of error.**
- **The optimiser** almost eliminated the arithmetic failures Checkpoint 2 observed. Mean calorie deviation fell
  from 12.6% to 1.9%, and calorie misses from 71 to 11 runs.
- **But nutrition was not the main problem.** Most raw plans also repeated meals or exceeded realistic cooking
  times, and portion scaling cannot see either. B therefore succeeded only 14.8% of the time.
- **Validation with targeted repair** supplied the missing layer: 86.8% of the runs it repaired passed. This is
  the role partitioning argued for in Checkpoint 2 (Gonzalez et al., 2026): the model proposes, software
  verifies, and failures return to the model as specific, checkable hints rather than a general request to
  "try again". It also mirrors Zhang et al. (2024): verification and decomposition succeed where a single
  model call fails on simultaneous constraints.

**Asking the LLM to be careful is not a substitute.** A_self rules out the objection that A looked bad only
because it was told software would fix the numbers: told to hit the targets itself, the model did worse. This
gives direct evidence for the Checkpoint 3 rule that "the LLM never does arithmetic".

**Safe failure is part of reliability.**
- Every configuration without a gate produced plans for mathematically impossible targets. This is the "claims
  feasibility despite conflicts" pattern from Checkpoint 2.
- C's visible failures are the behaviour that analysis called for. Its 9 withheld feasible plans are the price:
  half of C's 18 exhausted runs were on feasible scenarios.
- For the human approval step, this division of labour means a plan that reaches the user has passed every
  measurable check. The person's attention can go to taste, practicality and product labels, which only they can
  judge.

**The cost is modest in absolute terms.** C adds a median of 6.3 s and about 4,100 tokens per plan. That fits
Interview 8's willingness to "wait up to a minute for a good weekly plan" but exceeds Interview 4's 10–15 second
window (`validation/GAP_ANALYSIS.md`).

## 8. The missed reliability target, the API failure and other threats to validity

### 8.1 The 95% target was not met

- **The result:** C's primary success rate is **87.7% (ITT, 71/81)**, or **88.8%** excluding the error (71/80).
  Even the upper bounds of the Wilson intervals (93.2% and 94.0%) fall below the 95% constraint-satisfaction
  target from `validation/THEORY_LENS.md`.
- **Where the shortfall comes from:**
  - preparation-time limits the model could not satisfy after realistic floors were applied (5 runs);
  - one variety failure;
  - the boundary scenario HP-05, which the optimiser's 0.5×–2× bounds and this model's food choices never
    reached;
  - one provider error.
- **The other two targets were met:** allergen compliance of C's plans was 100% (18/18), and verdict agreement
  was 99.7%.
- **Interpretation:** the architecture makes failures *visible*, but it does not yet make every feasible request
  *succeed*.

### 8.2 The API failure

- **What happened:** one observation (HP-04, repetition 3, configuration C) ended in ERROR. Gemini returned
  "overloaded", a server-side error, during the first repair round.
- **Why there was no recovery:** fallbacks were disabled for experimental control, so production had no other
  model to try.
- **How it is labelled:** production reports this condition as `llm_quota_exceeded`, and the harness records it
  as `E-LLM-QUOTA`. Daily quota was **not** exhausted: about 337 of 500 requests had been used.
- **How it is handled:** the observation was not re-run. It counts as a failure in the primary ITT rate and is
  excluded only from the secondary rate.
- **The trade-off:** disabling fallbacks bought a single, known model at the cost of one lost observation.

### 8.3 Allergen-matching limitation

- **The scope:** allergen and diet compliance are checked against ingredient *names*, not product labels or
  cross-contact.
- **A known production gap:** inspecting the code showed that the production matcher does not flag `parmesan`
  or `mozzarella` for a dairy allergy, `soy_sauce` for gluten, or `hummus` for sesame. The independent lexicon
  does.
- **Why it was left unfixed:** we deliberately kept the production code unchanged before measuring.
- **Effect on these results:** the gap did not show up, because the model never produced those names (0 lexicon
  disagreements in 360 records). Its practical risk is therefore **unmeasured, not disproven**.

### 8.4 Model selection

- **The choice:** `gemini-3.5-flash-lite` was chosen for its free-tier quota, not as the production default.
- **The risk:** a lighter model may make more raw errors, which could enlarge the measured gains of B and C.
- **How to read the results:** they describe what the deterministic layers add *given this generator*.
- **Not done:** a replication on `gemini-3.8-flash` was planned but deliberately not run (§10).

### 8.5 Synthetic scenarios and other threats

- **External validity:** the scenarios are designed, not sampled from users. They cover the request types the
  team identified in Checkpoints 1–2; real requests may be messier.
- **Construct validity:** A's prompt was written for a pipeline with an optimiser. A_self addresses this.
- **Internal validity:** the scorer shares two task definitions with production (cooking-time floors, hand-tool
  list), applied identically to every configuration; its arithmetic and lexicon are separate. Pairing does not
  cover A_self, which makes its own call.
- **Measurement:** token counts are lower bounds if a schema-invalid attempt was retried, because production
  logs only completed attempts. We observed no such retries.
- **Statistical:** 27 paired scenarios give limited power for small effects, such as B → C on protein.
- **Procedure:** one change was made during data collection. The per-batch call cap was raised from 115 to 130
  after batch 1, as a resource guard only (`docs/study_materials/MAIN_STUDY_LOG.md`).

## 9. Ethics, safety and privacy

- No human participants or personal data were involved; all scenarios are synthetic, with a placeholder ZIP code.
- The evaluation never executed shopping, and no Instacart session or cart was touched.
- Free-tier API keys stayed in a git-ignored `app/.env`, never printed or logged; errors were redacted.
- MealCart does not give medical advice: targets are supplied by the user (`docs/safety_privacy.md`).

## 10. Limitations and future work

- **Repair needs time-aware hints:** preparation-time failures dominate C's remaining errors. Hints could suggest
  quicker substitutes, such as canned rather than dried chickpeas, explicitly.
- **Boundary handling:** very high protein-to-energy requests may need warnings to escalate to the user, rather
  than three repair rounds that cannot succeed.
- **Allergen lexicon:** extend the production lexicon and re-measure against product-level allergen data.
- **Replication with the production default model** (`gemini-3.8-flash`, 20 requests/day) on a scenario subset.
  This was **not run**: the team chose to finish within the deadline without further model requests.
- **A user study** for adherence feasibility, the third complementarity condition.
- **Shopping evaluation** in a sandboxed store.

## 11. Conclusion

Neither generation alone nor optimisation alone produced reliable meal plans. Raw LLM plans and LLM-computed
plans never satisfied every constraint, and portion optimisation solved the arithmetic but not the rest. Adding
deterministic validation with targeted repair raised task success from 14.8% to 87.7%, turned every impossible
request into a visible failure, and delivered no unsafe plan. It roughly doubled latency and tokens.

The pipeline still falls short of the team's 95% target. The remaining failures are concentrated and
diagnosable, which gives Prompt-to-Plate a concrete agenda: time-aware repair, boundary escalation, and a
stronger allergen lexicon.

## 12. Reproducibility

**Sources for this report:**
- `evaluation/results/live/merged_20261128T231011Z_main-study/` (`records.jsonl`, `summary.json`), merged from
  `…20261128T223153Z_main-rep1`, `…20261128T224511Z_main-rep2` and `…20261128T225739Z_main-rep3`.
- Figures and final statistics regenerate from those records:
  `app/.venv/bin/python -m evaluation.make_figures` writes `docs/figures/*.svg`, `figure_data.json` and
  `final_statistics.json`.

**Provenance:**
- `evaluation/reproducibility/baseline_manifest.json`: commit, app tree hash, dataset and code checksums,
  package versions.
- Test evidence: 268/268 app tests and 20/20 harness tests passed.

**Re-running:** commands are in the root `README.md` and `evaluation/README.md`.

## 13. Team contributions

**PENDING. To be completed by the team.** Not drafted, to avoid misattribution.

## Appendix: reviewer confirmation

**PENDING.** Four records await second-reviewer confirmation in `docs/study_materials/MANUAL_REVIEW.md`: three
unsafe deliveries and the single verdict disagreement.

## References

Allouah, A., Besbes, O., Figueroa, J. D., Kanoria, Y., & Kumar, A. (2025). *What is your AI agent buying?
Evaluation, implications, and emerging questions for agentic e-commerce* [Preprint]. arXiv:2508.02630.

Chen, S., Liu, Y., Han, W., Zhang, W., & Liu, T. (2024). *A survey on LLM-based multi-agent systems: Recent
advances and new frontiers in application* [Preprint]. arXiv:2412.17481.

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
