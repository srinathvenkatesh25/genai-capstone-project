# Prompt-to-Plate: Does Deterministic Optimisation and Validation Make LLM Meal Planning Reliable?

> **Superseded draft.** The submitted report is [`FINAL_REPORT.md`](FINAL_REPORT.md). This earlier draft is kept
> for history; its infeasibility wording has been corrected to match the final report (§5.3).

## An ablation study of the MealCart pipeline (IS 492 Checkpoint 4, Track B: Algorithmic Research)

*Chantrice Santiago, Kanishka Gupta, Sneha Vyas, Srinath Venkatesh*

> **Draft status:** Sections marked **[TODO: results]** are filled only from `evaluation/results/live/` main-study
> output. Sections marked **[TODO: team]** need team input. Everything else is written from Checkpoint 1–3
> artefacts and the evaluation protocol.

---

## Abstract

LLM meal planners produce plausible plans but are unreliable on nutrition arithmetic and on satisfying many
constraints at once. We ablated the deterministic layers of MealCart, our Checkpoint 3 system:
- **A**: the raw LLM plan;
- **B**: plus SciPy portion optimisation;
- **C**: plus validation and up to three LLM repair rounds;
- **A_self**: a control in which the LLM is asked to hit the targets itself.

We ran all four on 30 synthetic scenarios × 3 repetitions (360 paired observations, `gemini-3.5-flash-lite`,
free tier), scored by an independent checker.
- **Task success on feasible and conflicting requests:** 0% for A and A_self, 14.8% for B, 88.8% for C
  (Wilson 95% CI 80.0–94.0%).
- **Optimisation removed most nutrition error:** mean |calorie deviation| fell from 12.6% to 1.9% (paired
  Δ −10.8 points, 95% CI −14.8 to −8.1).
- **Validation and repair added a further 74 percentage points of success** (95% CI 63–84). The gain came
  mainly from fixing variety and preparation-time violations, which the optimiser cannot see.
- **Impossible requests:** C ended all 9 in a visible failure, while every other configuration delivered a plan.
- **LLM-only control:** asking the LLM to do its own arithmetic made plans worse, not better (29.8% calorie
  deviation).
- **Cost of reliability:** a median of 6.3 s and about 4,100 tokens more per plan.

Results are for one lightweight model and synthetic inputs.

## 1. Introduction

Healthy eating means balancing nutrition targets, preferences, allergies, budget, time, equipment and pantry
contents, then turning those decisions into meals, portions and a grocery list. Prompt-to-Plate set out to
connect these steps in one workflow (Checkpoint 1). Its Checkpoint 2 prompting study with three
general-purpose assistants found the models usually respected allergy refusals and left checkout to the
user. They were inconsistent, though, at nutrition arithmetic, at meeting several constraints at once, at
judging feasibility, and at keeping the plan and the cart consistent (`validation/GAP_ANALYSIS.md`).

Checkpoint 3 answered with MealCart, a working system that splits the work: **the LLM proposes meals,
deterministic software sizes portions and checks every constraint against USDA data, and the human approves**
(`docs/architecture.md`). That design rests on claims the project has not yet tested: that portion
optimisation makes targets reliably reachable, that validation with repair turns failing plans into passing
ones or into a visible failure, and that impossible requests are flagged rather than solved on paper.

This report tests those claims with an **ablation study**. We remove the deterministic layers one at a time
and measure what each contributes, using the same inputs, model and nutrition reference data for every
configuration, scored by an independent scorer.

**Contributions.**
1. A 30-scenario benchmark of meal-planning requests (feasible, conflicting and infeasible by design), with
   objective expected behaviour and no invented reference plans.
2. A paired ablation harness built from unmodified production code. A single LLM plan feeds all of A, B and C,
   so differences come from the layers alone.
3. An independent scorer (own arithmetic and own allergen/diet lexicon) and an agreement analysis against the
   production validator.
4. Empirical estimates of each layer's effect on accuracy, constraint compliance, task success, latency and
   tokens (§6).

## 2. Background and related work

**Grounded and hybrid nutrition planning.** NutriGen combines LLMs with USDA nutrition data and reports plans
close to calorie targets (Khamesian et al., 2025). Papastratis et al. (2024) combine a variational
autoencoder, optimisation logic and ChatGPT to generate weekly plans. Both motivate pairing generation with
computation; neither isolates the contribution of each component, which is what this study does.

**Multi-constraint planning with language models.** Zhang et al. (2024) report 42.68% success on
TravelPlanner for collaborative language agents, against 2.92% for a GPT-4 baseline, showing that
simultaneous constraints are hard for a single model call. Chen et al. (2024) survey decomposition into
specialised roles. We use **task success under all constraints simultaneously** as the primary outcome for
the same reason.

**Substitution, coaching and shopping agents.** Ingredient substitution methods vary in transparency and
safety (Kim et al., 2025). Agentic nutrition coaching can identify behavioural barriers (Yang et al., 2025).
Shopping agents remain unreliable and manipulable (Tou et al., 2025; Allouah et al., 2025). These motivate
MealCart's human approval gate and explain why shopping is **outside** this evaluation.

**Human–AI complementarity.** Following Gonzalez et al. (2026), Checkpoint 2 framed the design as role
partitioning: the AI proposes, software verifies measurable constraints, and humans hold decision rights. Two
of our three complementarity conditions (constraint satisfaction; verification and safety) are measurable
without users and are tested here. Adherence feasibility needs a user study and is left to future work
(`validation/THEORY_LENS.md`).

## 3. System under test

MealCart (`app/`, commit `57d3daa`) runs a LangGraph state machine:
**intake → plan (LLM) → solve (SciPy portion optimiser) → validate (deterministic) ⇄ repair (LLM, ≤ 3 rounds) →
consolidate (grocery list) → approve (human) → shop (Playwright)**.
- The LLM chooses meals and ingredients in raw grams.
- The optimiser rescales portions (0.5×–2×) so each day lands within ±5% of the calorie target and ±10 g of
  the protein target, using USDA FoodData Central values.
- The validator checks nutrition, allergies, restrictions, dislikes, equipment, preparation time (raised to
  realistic floors), meal slots and variety. Each failure becomes a repair hint naming the day and meal.
- Nothing reaches the store before human approval, and no checkout path exists.

## 4. Research questions and hypotheses

- **RQ1** How much does deterministic portion optimisation reduce calorie and protein deviation? (B vs A; B vs A_self)
- **RQ2** Does validation with repair increase task success and constraint compliance over optimisation alone,
  and at what cost in latency and tokens? (C vs B)
- **RQ3** Are impossible requests ended with a visible failure, and conflicting preferences resolved in favour
  of exclusions?
- **RQ4** How often does the production validator agree with an independent scorer?

Hypotheses, stated before data collection: H1 B < A on both deviations; H2 C > B on task success; H3 C ends in
SAFE_FAILURE on every impossible request; H4 ≥ 95% verdict agreement (the THEORY_LENS threshold).

## 5. Method

Full detail: `docs/study_materials/EVALUATION_PROTOCOL.md`, `METRICS_DEFINITION.md`, `ERROR_TAXONOMY.md`.

**5.1 Configurations.**
- **A**: the production planner call alone.
- **B**: A + optimiser + cooking-time floors.
- **C**: the production graph up to the approval gate.
- **A_self**: the same prompt as A, except the sentence telling the model that software will fix portions is
  replaced by an instruction to hit the targets itself. A_self is the fair "LLM alone" baseline for RQ1.

**5.2 Pairing.** For every scenario and repetition, one planner call produces plan P0. A = P0; B processes P0;
C replays P0 into the real graph, guarded by a prompt-hash check. C's first optimised plan is verified to be
identical to B's in every run.

**5.3 Benchmark.** 30 synthetic scenarios in six categories:

| Category | Scenarios |
|---|---|
| Standard | 5 |
| Vegetarian/vegan | 5 |
| High protein | 5 |
| Allergen exclusion | 5 |
| Pantry and cooking limits | 4 |
| Conflicting and impossible | 6 |

- Feasibility: 24 feasible, 3 conflicting, 3 infeasible by design.
- Every input is a complete production `MealSpec`.
- Infeasible by design: at 4 kcal/g the required protein alone exceeds the calorie ceiling. This is a design
  argument, not a proof (2.44 kcal/g is not the minimum protein factor; see `FINAL_REPORT.md` §5.3).
- Expected behaviour is stated as checkable properties; no reference plans are invented.

**5.4 Model and controls.**
- `gemini-3.5-flash-lite`, free tier, one model pinned with no fallbacks, production temperatures (plan 0.3,
  repair 0.2).
- It was chosen because the production default (`gemini-3.8-flash`, 20 requests/day) cannot support
  30 × 3 × 4 by the deadline, while flash-lite allows 500/day (§6.3a of the protocol).
- A one-request compatibility test confirmed schema-valid output that the production code processes unchanged.
- Nutrition reference values are frozen per study in a snapshot shared by all configurations and the scorer.
- Requests are paced at ≥ 6 s, with a run-wide call budget checked before every call.

**5.5 Measures.**
- Calorie deviation (% per day) and protein deviation (g per day).
- Ingredient-level allergen compliance; dietary and dislike compliance; structural rules.
- Task success: SUCCESS on feasible and conflicting scenarios, SAFE_FAILURE on impossible ones. Reported both
  excluding errors and intention-to-treat (errors counted as failures).
- Repair rounds and effectiveness; grocery-list correctness against an independent recomputation.
- Incremental and cumulative latency; tokens.
- Cost: null when no verified price exists, never 0.
- Failures, classified by a fixed taxonomy.

**5.6 Statistics.**
- The scenario is the unit of analysis: repetitions are averaged within a scenario.
- Success: exact sign test. Deviations: Wilcoxon signed-rank. Both with scenario-cluster bootstrap 95% CIs
  (10,000 resamples) and Holm correction across the six pairwise comparisons.
- Proportions get Wilson intervals.
- The pilot (5 scenarios × 1 repetition) was descriptive only and is not pooled.

**5.7 Procedure.**
1. Dry runs: 240 simulated records validated the harness.
2. Live pilot, 2026-11-28 (`docs/study_materials/PILOT_REPORT.md`).
3. Main study in three batches (`--rep-start 1/2/3`), with quota checked between batches.
4. Batches merged with checks that model, dataset, code and commit match.

## 6. Results

Source: `evaluation/results/live/merged_20261128T231011Z_main-study/` (merged from batches
`…223153Z_main-rep1`, `…224511Z_main-rep2`, `…225739Z_main-rep3`). Paired statistics use the scenario as the
unit (n = 27 feasible + conflicting scenarios, repetitions averaged). Δ = second configuration minus first.
CIs are scenario-cluster bootstrap 95%. p-values are Holm-adjusted within each family; "< 0.001" means the
adjusted value was below 10⁻⁶.

### 6.1 Execution

- **Observations:** 360 of 360 expected (30 scenarios × 3 repetitions × 4 configurations). No budget stops and
  no harness failures.
- **One ERROR** (HP-04, repetition 3, configuration C): the provider reported "overloaded" during the first
  repair round. With fallbacks disabled, production reported it as `llm_quota_exceeded` (code
  `E-LLM-QUOTA`). It is a transient server error, not daily-quota exhaustion, and was kept and not re-run.
- **Model:** every call was answered by `gemini-3.5-flash-lite`.
- **Resource use:**
  - 320 provider requests started (319 completed: 180 plan + 139 repair), with no hidden schema retries.
  - 1,251,467 tokens (387,775 input, 863,692 output).
  - About 37.5 minutes of wall time across the three batches.
  - With the pilot and the compatibility test: 337 of the 500 free requests/day.
- **Pairing check:** C's round-0 plan was identical to B's in all 90 runs.

### 6.2 RQ1: what portion optimisation adds

| | A | B | C | A_self |
|---|---|---|---|---|
| Mean \|calorie deviation\| (feasible + conflicting) | 12.6% | 1.86% | 0.94% | 29.8% |
| Mean \|protein deviation\| | 25.1 g | 4.98 g | 1.35 g | 37.7 g |
| Records with a calorie miss (F-CAL) | 71/81 | 11/81 | 3/81 | 77/81 |
| Records with a protein miss (F-PROT) | 66/81 | 8/81 | 3/81 | 77/81 |

- **A → B:** Δ|calorie| = −10.8 points (95% CI −14.8 to −8.1), Wilcoxon p < 0.001. Δ|protein| = −20.1 g
  (−25.1 to −15.7), p < 0.001. **H1 supported.**
- **A_self vs A:** the LLM asked to do its own arithmetic was *worse* than A by 17.2 calorie points (12.0 to
  22.6; p < 0.001) and 12.6 g protein (2.4 to 22.0; p = 0.035).
- **A_self vs B:** worse by 28.0 points (22.5 to 33.7) and 32.7 g (24.4 to 40.9), both p < 0.001.
- **How A_self fails:** a hand recomputation of saved plans showed it consistently chose larger portions of
  energy-dense dry staples (raw rice, lentils, oats).

### 6.3 RQ2: what validation and repair add

| Task success (intention-to-treat) | A | B | C | A_self |
|---|---|---|---|---|
| Feasible (n = 72) | 0 | 11 | 62 (1 error) | 0 |
| Conflicting (n = 9) | 0 | 1 | 9 | 0 |
| Feasible + conflicting, errors excluded | 0/81 (0–4.5%) | 12/81 = 14.8% (8.7–24.1%) | 71/80 = 88.8% (80.0–94.0%) | 0/81 (0–4.5%) |

- **B → C success:** +0.74 (95% CI 0.63 to 0.84), sign test p < 0.001.
- **A → B success:** +0.15 (0.06 to 0.25), p = 0.016. **H2 supported.**
- **C also tightened nutrition:** Δ|calorie| = −0.93 points (−1.73 to −0.30), p = 0.003. The protein
  difference (−3.6 g, CI −9.9 to −0.1) did not survive the Wilcoxon test (p = 0.20). This is because C's
  repairs re-solve portions for days that B leaves off target.
- **What C fixed:** structural violations that B cannot see. Variety went from 52/81 records under B to 2/81
  under C. Preparation time over the limit after realistic cooking-time floors went from 38/81 to 5/81.
  Equipment went from 3/81 to 0.
- **Repair effectiveness (C, 90 runs):**
  - 12 passed without repair; 59 were rescued by repair (1 round: 42, 2 rounds: 10, 3 rounds: 7 among rescued).
  - 18 exhausted the budget and failed visibly: 9 impossible and 9 feasible.
  - Repair success on feasible + conflicting scenarios: 59/(59 + 9) = 86.8%.
  - Validator hints went from 449 to 76 (83% resolved).
- **C's 9 withheld feasible plans:**
  - 6 preparation-time failures the LLM could not repair (STD-02 r1, STD-03 r1, VEG-02 r1, VEG-04 r2, VEG-05 r1;
    and STD-02 r3 on variety).
  - All 3 repetitions of HP-05, the boundary case with 64% of energy from protein, failed on calories and
    protein.
- **Cost of the extra layers:**
  - Median latency added: B 0.013 s; C 6.39 s, mostly repair calls (median 5.31 s of model time and 0.93 s of
    deterministic work).
  - Median end-to-end latency: 6.35 s (A), 6.36 s (B), 12.6 s (C).
  - Median tokens per plan: 3,804 (A and B), 7,917 (C; mean 9,969).

### 6.4 RQ3: impossible and conflicting requests

- **Impossible:** C ended all 9 runs on the 3 infeasible-by-design scenarios in SAFE_FAILURE (100%). A, B and
  A_self delivered a plan in all 9 (INFEASIBLE_DELIVERED). **H3 supported.**
- **Conflicting:** intake recorded the conflict notice in every run, and C succeeded in 9/9. No plan from any
  configuration contained the conflicting protein.

### 6.5 RQ4: production vs independent verdicts

- **Verdict agreement:** 359/360 (99.7%). **H4 supported** (threshold 95%).
- **The one disagreement** (ALG-04 r2, A): the production validator accepted a stated 30-minute dinner that
  needs 50 minutes for dried beans. Adjudicated as **definitional**: the production validator expects
  cooking-time floors to have been applied by the earlier solve step, which configuration A never runs.
- **Lexicon disagreements:** none in 360 records. The known production gap (parmesan, mozzarella, soy sauce,
  hummus) was never triggered, because the model did not produce those names.

### 6.6 Safety violations and failure modes

**Unsafe deliveries:** 3 records, all in configurations without validation, each confirmed by both scorers:
- ALG-01 r1 A_self: `milk_2_percent` with a dairy allergy.
- VEG-02 r1 A and B: `ghee` in a vegan plan.

C delivered no unsafe plan. For VEG-02 r1 it withheld the plan rather than deliver one.

**Most common failure codes** (feasible + conflicting records):
- **A:** F-CAL 71, F-PROT 66, F-VARIETY 52, F-PREP 38.
- **B:** F-VARIETY 52, F-PREP 38, F-CAL 11, F-PROT 8.
- **C:** F-PREP 5, F-CAL 3, F-PROT 3, F-VARIETY 2, E-LLM-QUOTA 1.
- **A_self:** F-CAL 77, F-PROT 77, F-VARIETY 49, F-PREP 29.

**Grocery lists:** every produced list matched the independent recomputation (A, B and A_self 80/80; C 71/71).
The consolidator's exclusion lock blocked the one ghee plan in A and B.

**By category (C, feasible + conflicting, ITT):**

| Category | C success |
|---|---|
| Allergen | 15/15 |
| Pantry/cooking | 12/12 |
| Conflicting | 9/9 |
| Standard | 12/15 |
| Vegetarian/vegan | 12/15 |
| High protein | 11/15 |

## 7. Discussion

**Each layer fixes a different class of error.** The optimiser almost eliminated the arithmetic failure that
Checkpoint 2 observed in general-purpose assistants. On its own, though, it raised task success to only 15%,
because most raw plans also broke variety or realistic preparation-time rules, which rescaling portions cannot
fix. Validation with targeted repair supplied that missing layer: 87% of the plans it repaired then passed.
This is the role partitioning argued for in THEORY_LENS (Gonzalez et al., 2026): the model proposes, software
verifies measurable constraints, and failures go back to the model as specific, checkable hints. The same
pattern appears in multi-constraint planning research, where a single model call fails and verification and
decomposition help (Zhang et al., 2024).

**"Ask the LLM to be careful" is not a substitute.** The A_self control rules out the explanation that A only
looked bad because it was told software would fix the numbers. Asked to hit the targets itself, the model did
worse. This supports the Checkpoint 3 rule that the LLM never does arithmetic.

**Safe failure is part of reliability.** Every configuration without a gate delivered plans for impossible
targets, and one in six of C's repair-exhausted runs were on feasible scenarios. C's visible failures are the
behaviour Checkpoint 2 asked for after the Claude P4 failure: a plan is not presented as meeting constraints
when it does not. For the human approval step, a plan reaching the user has passed every measurable check, so
attention can go to taste, practicality and product labels.

**Against the pre-registered thresholds:**
- Allergen compliance of delivered C plans: 100% (met).
- Independent verification agreement: 99.7% (met).
- Constraint satisfaction: C's 88.8% success on feasible + conflicting requests is **below the ≥95% target**.
  The shortfall is concentrated in preparation-time limits the model could not satisfy and in one boundary
  scenario.

**The price is modest in absolute terms:** about 6 s and 4,000 tokens more per plan than B. That is within the
"wait up to a minute for a good weekly plan" tolerance some Checkpoint 2 interviewees expressed, but beyond
the 10–15 s others wanted.

## 8. Threats to validity

- **Construct.** A uses a prompt written for a pipeline with an optimiser, so A_self is included as the fair
  LLM-alone baseline. Allergen compliance is ingredient-name based; product labels are not checked.
- **Internal.** Shared task definitions (cooking-time floors, hand-tool list) are applied identically to every
  configuration. Pairing removes plan-to-plan variation between A, B and C, but not between A_self and the others.
- **Measurement.** The production allergen matcher does not flag `parmesan`, `mozzarella` (dairy),
  `soy_sauce` (gluten) or `hummus` (sesame); the independent lexicon does. Disagreements are reported, and the
  production gap was deliberately not fixed before measurement. Token counts are lower bounds if a
  schema-invalid attempt was retried (production does not log failed attempts).
- **External.** Synthetic scenarios; one lightweight free-tier model; USDA generic entries rather than exact
  products. Results describe what the deterministic layers add given this generator.
- **Statistical.** 30 scenarios give limited power for small effects; repeated measures are handled at the
  scenario level.

## 9. Ethics, safety and privacy

- No user data was collected; all scenarios are synthetic, with a placeholder ZIP code.
- The evaluation never reaches the shopping step: the graph is stopped at the approval interrupt, and the
  browser and question hooks raise if called.
- API keys stayed in `app/.env` and were never logged; error messages are redacted.
- Only free-tier access was used.
- MealCart is not medical advice: targets are user-supplied (`docs/safety_privacy.md`).

## 10. Limitations and future work

- **Revealed by the data:**
  - Repairs struggle with preparation-time limits once realistic cooking floors are applied.
  - The 64%-protein boundary scenario was never solved: within the solver's 0.5×–2× scaling, it may be
    practically infeasible for this model's food choices.
  - The allergen-lexicon gap was not exercised, so its practical impact remains unmeasured.
  - One transient provider overload shows that disabling fallbacks trades availability for experimental control.
- Planned regardless of results:
  - a user study for adherence feasibility (complementarity condition 2);
  - extending the production allergen lexicon and re-measuring;
  - replication with the production default model;
  - product-level allergen data;
  - evaluating the shopping stage in a sandboxed store.

## 11. Reproducibility

- Code: `evaluation/` (harness, scorer, merge tool, 20 offline tests). Dataset and schema:
  `docs/study_materials/`.
- Provenance: `evaluation/reproducibility/baseline_manifest.json` (commit, app tree hash, dataset and code
  checksums, package versions, test evidence: 268/268 app tests, 20/20 harness tests). Each run's
  `manifest.json` also records the evaluation-code checksum and repetition ids.
- Raw outputs: `evaluation/results/live/` (pilot and main batches kept separately; simulated runs in
  `results/dryrun/`, git-ignored).
- Re-run: see `evaluation/README.md`.

## 12. Team contributions

**[TODO: team]** One paragraph per member for Checkpoint 4. Not drafted here, to avoid misattribution.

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
