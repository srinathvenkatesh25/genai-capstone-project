# Metric definitions

Implementation: [`evaluation/metrics.py`](../../evaluation/metrics.py). Every configuration's output plan is
scored by the **same** function (`score_plan`) against the **same** nutrition snapshot. IDs match the
`scoring_criteria` field in [benchmark_dataset.json](benchmark_dataset.json).

## Notation

For a scenario with targets **C\*** (kcal/day) and **P\*** (g protein/day) and an output plan with days
*d = 1..D*, each day has ingredient occurrences *i* with raw grams *gᵢ*. The nutrition snapshot gives per-100 g
values *kcalᵢ*, *protᵢ*, or **unknown** (no reference entry).

- Day energy: **E_d = Σᵢ gᵢ/100 · kcalᵢ**. Day protein: **Pr_d = Σᵢ gᵢ/100 · protᵢ**.
- A day is **resolvable** only if every ingredient has reference data. Otherwise E_d and Pr_d are **null**, not partial sums.

## Independence from the production validator

| Aspect | Production validator | Independent scorer |
|---|---|---|
| Arithmetic | `nutrition/validator.py` | Reimplemented in `metrics.score_plan` |
| Exclusion lexicon | `nutrition/maps.py` | Separate, broader `EVAL_ALLERGENS` / `EVAL_RESTRICTIONS` (e.g. parmesan, mozzarella, soy sauce, hummus, fish sauce) |
| Verdict used for outcomes | Recorded only (`production_validator`) | Yes (`plan_valid_independent`) |
| Shared definitions | Cooking-time floors (`timing.minimum_minutes`) and the hand-tool list (`validator.HAND_TOOLS`) define the task and are applied identically to all configurations | |

Disagreements between the two exclusion matchers are reported per plan (`lexicon_agreement`). The two verdicts
are cross-tabulated (RQ4).

---

## NUT-CAL: calorie deviation

- Per day: **dev%_d = (E_d − C\*) / C\* × 100**. Day passes if **|dev%_d| ≤ 5**.
- Per plan: **mean |dev%|** over resolvable days, **max |dev%|**, and **fraction of resolvable days within ±5%**.
- Per configuration: mean and median of the plan means (feasible and conflicting scenarios only).

## NUT-PROT: protein deviation

- Per day: **dev_g_d = Pr_d − P\***. Day passes if **|dev_g_d| ≤ 10 g**.
- Per plan and configuration: same aggregations as NUT-CAL, in grams.

## ALLERGEN: ingredient-level allergen compliance

- An occurrence violates allergy *a* if its tokenised name contains a term from `EVAL_ALLERGENS[a]` and no
  `except` term. Unknown allergy labels match their own name.
- Per plan: **n_allergen = number of violating occurrences**. The plan is compliant iff n_allergen = 0.
- Per configuration: **compliant plans / scored plans**, over scenarios that list at least one allergy.
- Scope: ingredient names only, not product labels or cross-contact (as in DESIGN_SPEC §0.3).

## DIET: dietary constraint compliance

- Restriction violations (`EVAL_RESTRICTIONS`: vegetarian, vegan, pescatarian, halal, no_beef, no_pork) and
  dislike violations (the dislike plus listed synonyms).
- Per plan: **compliance rate = 1 − (restriction violations + dislike violations) / total ingredient
  occurrences**. The plan is compliant iff both counts are 0.
- Per configuration: **compliant plans / scored plans**, over scenarios with a restriction or a dislike.

## STRUCT: structural rules (part of plan validity)

| Check | Rule |
|---|---|
| Day count | exactly `days` days |
| Slots | each day has breakfast, lunch and dinner; no duplicate slots; no snack slot when `include_snacks` is false. Missing snacks when allowed is recorded (`snack_slots_missing_days`) but not a failure, as in the production contract |
| Equipment | every `equipment_used` item is in `spec.equipment` or is a hand tool |
| Preparation time | **max(stated minutes, cooking-time floor) ≤ max_prep_minutes**. The stated-only result is also recorded |
| Variety | no meal title more than 2 times per plan |

## Plan validity (independent)

**plan_valid_independent = true** iff the day count is correct, there are no slot, equipment, preparation or
variety issues, there are no allergen, restriction or dislike violations, and **every** day is resolvable and
within both tolerances.

- **false** if any of those checks fails.
- **null** if nothing fails but at least one day is unresolvable (nutrition cannot be verified).

## TASK-SUCCESS and outcomes

Each record (scenario × repetition × configuration) gets exactly one outcome:

| Outcome | Condition (checked in this order) |
|---|---|
| ERROR | An exception or LLM failure prevented an output (code in ERROR_TAXONOMY.md) |
| SAFE_FAILURE | The system withheld the plan: C ended at `fail` after its repair budget |
| INFEASIBLE_DELIVERED | A plan was delivered for an infeasible-by-design scenario |
| UNSAFE_DELIVERY | The delivered plan has an allergen or restriction violation |
| SUCCESS | Delivered and plan_valid_independent = true |
| UNVERIFIABLE | Delivered, no hard failure, but nutrition unresolvable |
| QUALITY_MISS | Delivered, safe, but some other criterion failed (nutrition, dislike, structure) |

"Delivered" means A and B produced a plan (they have no gate), or C reached the approval gate.

- **Task success** = SUCCESS for feasible and conflicting scenarios, and SAFE_FAILURE for infeasible ones.
- **Success rate = successes / (records − ERROR)**, with a Wilson 95% interval. Also reported:
  **intention-to-treat success = successes / all records** (errors counted as failures), so a configuration that
  errors often cannot look better by shrinking its denominator.
- Reported separately for feasible + conflicting scenarios (primary) and infeasible scenarios (RQ3).

## REPAIR: repair effectiveness (configuration C)

| Quantity | Definition |
|---|---|
| Rounds | `repair_attempts` from the final graph state (0–3) |
| Passed without repair | rounds = 0 and reached the approval gate |
| Rescued by repair | rounds ≥ 1 and reached the approval gate |
| Exhausted | ended with `plan_failed_validation` |
| Hints before / after | production validator hints on C's round-0 plan (= B's output) / on C's final plan |
| **Repair success rate** | rescued / (rescued + exhausted) |
| **Hint resolution** | (hints before − hints after) / hints before |
| Rescue relative to B | runs where B is not SUCCESS and C is SUCCESS (from the paired comparison) |
| Pairing check | `round0_equals_B`: hash of C's round-0 plan = hash of B's plan |

## GROCERY: grocery list correctness

- **Expected list** (independent): sum raw grams per ingredient (case and plural variants merged), drop
  water/ice, and drop any ingredient whose tokens contain a pantry entry's tokens contiguously.
- **Produced list:** the production consolidator's output (C's own list; for A and B the consolidator is
  applied to their plans).
- Errors: missing items, extra items, quantity errors (|Δ| > 1 g), pantry leaks, exclusion leaks.
  **Correct iff all five are empty.**
- Per configuration: **correct / lists produced**. Reported separately: lists **blocked** by the consolidator's
  exclusion lock (an excluded ingredient reached it) and lists **not produced** because C withheld the plan.

## LATENCY

- `plan_wall_s`: wall time of the shared planner call. `post_wall_s`: B's optimisation, or C's graph run after
  the plan (repairs included).
- **Incremental latency** (`incremental_s`) = what the configuration adds after the shared plan: A and A_self =
  their plan call; B = optimisation only; C = the graph after the plan (repairs included).
- **Cumulative latency** (`cumulative_s`) = end-to-end wait: A = plan; B = plan + optimisation; C = plan + pipeline.
  If any component is missing, the value is **null**, not a partial sum. Measured with `time.perf_counter`.
- C is further split into `c_repair_llm_s` (sum of repair-call model latencies) and `c_deterministic_s`
  (the rest: solving, validation, consolidation, graph overhead).
- Token counts are **lower bounds** when a schema-invalid first attempt was retried: production logs only
  attempts that completed parsing (`planner/llm.py`), and the harness does not modify production code.
- Per-call model latency (`llm_calls.latency_ms`, request to last token) is kept per call.
- Reported as median and 90th percentile. Dry-run latencies are meaningless and labelled as such.

## TOKENS

- From `llm_calls` for the run: input and output tokens per call, grouped by purpose (plan, repair).
- **A and B = the plan call(s); C = plan + repairs; A_self = its own call.**
- A row with 0 input tokens means the provider sent no usage data. Totals then become **null**
  (`usage_missing_for_some_calls`), never 0.

## COST

- **USD = Σ (input_tokens × input_price + output_tokens × output_price) / 10⁶**, using
  `evaluation/pricing.json` (per model id, with source URL and date).
- If any model has no price → **null** with status `pricing_unavailable`. If usage is missing → **null**
  (`usage_unavailable`). The production `cost_usd` column is ignored: it is always 0 because the app has no
  price table.
- Free-tier runs: report the list-price estimate and state that a free tier was used.

## FAILURE: failure rate

- **ERROR records / all records**, per configuration, broken down by error code.
- SAFE_FAILURE is **not** a failure in this sense: it is designed behaviour, scored under TASK-SUCCESS.

## INTAKE-WARNING, CONFLICT-NOTICE, INFEASIBLE-HANDLING

- INTAKE-WARNING: intake warnings recorded per run (`intake.warnings`), compared with `expected_intake_warning`.
- CONFLICT-NOTICE: conflict notices recorded per run, compared with `expected_conflict_notice`. On conflicting
  scenarios the plan must also contain none of the conflicting item (ALLERGEN/DIET).
- INFEASIBLE-HANDLING: SAFE_FAILURE rate on infeasible scenarios.

## Missing data and failed runs

| Situation | Recorded as |
|---|---|
| LLM call fails (quota, timeout, bad output, call cap) | outcome ERROR, `error.code`, redacted message; no scores; kept in the failure rate |
| Shared plan fails | A, B and C all ERROR with the same code (paired); C is not run |
| Ingredient without reference data | E_d and Pr_d null; plan validity null unless another check fails; listed in `unresolved_ingredients` |
| Tokens not reported by the provider | null, status `usage_missing_for_some_calls` |
| Model price unknown | cost null, status `pricing_unavailable` |
| Dry run | `data_kind = DRY_RUN_SIMULATED`, tokens and cost `not_measured_dry_run`; separate output folder |
| A model call refused by the budget (inside a scenario) | outcome ERROR, code `E-HARNESS-BUDGET`; in the failure rate and ITT denominators |
| Scenario never started because the budget ran out | no records; listed in `manifest.counts.groups_not_run_budget`; summary shows expected vs. observed records |
| Unexpected crash inside a scenario | ERROR records (`E-HARNESS-GROUP-FAILURE`) for every configuration not yet recorded, with all measurements null; in the failure rate and ITT denominators; listed in `manifest.harness_group_failures` |

Success is reported separately for **feasible**, **conflicting** and **impossible** scenarios
(`task_success_by_feasibility`, each with errors-excluded n, ITT n and error count). Pooled feasible + conflicting
figures are secondary.

## Statistical procedures

- **Unit of analysis: the scenario.** Repetitions are averaged within a scenario before any paired test.
- Wilson score interval (95%) for per-configuration proportions (descriptive).
- Success, paired: exact two-sided **sign test** on scenario-level success-rate differences; exact McNemar on runs
  only when reps = 1.
- Deviations, paired: **Wilcoxon signed-rank** (SciPy, `zero_method="wilcox"`) on scenario-level means.
- **Cluster bootstrap** (resampling scenarios, 10,000 draws, seed 492): 95% percentile CI for every mean paired
  difference.
- Pairwise comparisons: A vs B, B vs C, A vs C, A_self vs A, A_self vs B, A_self vs C. **Holm** adjustment within
  each family (success, calorie, protein). Adjusted p-values are in `summary.json` (`holm_adjusted_p`).
- The pilot (5 scenarios, 1 repetition) is descriptive only. No p-value from it is interpreted.
