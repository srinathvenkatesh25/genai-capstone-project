# Benchmark summary: merged_20261128T231011Z_main-study

- Data kind: **LIVE** · phase: **main**
- Model: gemini-3.5-flash-lite
- Scenarios: 30 × 3 repetition(s); configs: A, B, C, A_self
- Commit: 57d3daa8de on checkpoint-4 (production code unmodified: True)
- Started 2026-11-28T22:31:54.877300+00:00, finished 2026-11-28T23:10:02.938043+00:00
- Records: 360 observed of 360 expected; groups not run (budget): 0; groups with harness failure (recorded as ERROR): 0

## Configurations

- **A**: Raw LLM meal plan (production planner prompt and call; no post-processing)
- **B**: A + deterministic portion optimisation (SciPy) + realistic cooking-time floors
- **C**: Full pipeline: intake, plan, optimisation, validation, up to 3 repair rounds, grocery list; stops at the human approval gate
- **A_self**: Control: planner prompt asks the LLM to hit the calorie/protein targets itself; no post-processing

## Results by configuration

| Metric | A | B | C | A_self |
|---|---|---|---|---|
| Success: feasible scenarios (ITT) | 0/72 (0 err) | 11/72 (0 err) | 62/72 (1 err) | 0/72 (0 err) |
| Success: conflicting scenarios (ITT) | 0/9 (0 err) | 1/9 (0 err) | 9/9 (0 err) | 0/9 (0 err) |
| Success: impossible scenarios = SAFE_FAILURE (ITT) | 0/9 (0 err) | 0/9 (0 err) | 9/9 (0 err) | 0/9 (0 err) |
| Task success, feasible + conflicting (errors excluded) | 0/81 | 12/81 | 71/80 | 0/81 |
| Task success, feasible + conflicting (ITT: errors = failures) | 0/81 | 12/81 | 71/81 | 0/81 |
| Wilson 95% CI (feasible, errors excluded) | 0.0%–4.5% | 8.7%–24.1% | 80.0%–94.0% | 0.0%–4.5% |
| Infeasible handled (SAFE_FAILURE) | 0/9 | 0/9 | 9/9 | 0/9 |
| Mean |calorie dev| % | 12.6 | 1.86 | 0.936 | 29.8 |
| Mean |protein dev| g | 25.1 | 4.98 | 1.35 | 37.7 |
| Allergen-compliant plans | 18/18 | 18/18 | 18/18 | 17/18 |
| Diet/dislike-compliant plans | 32/33 | 32/33 | 33/33 | 33/33 |
| Grocery list correct (of lists produced) | 80/80 | 80/80 | 71/71 | 80/80 |
| Grocery list blocked by exclusion lock | 1 | 1 | 0 | 1 |
| Grocery list not produced (plan withheld) | 0 | 0 | 9 | 0 |
| Validator: prod pass / eval fail | 1 | 0 | 0 | 0 |
| Validator: prod fail / eval pass | 0 | 0 | 0 | 0 |
| Median incremental latency s | 6.35 | 0.013 | 6.39 | 8.56 |
| Median cumulative latency s | 6.35 | 6.36 | 12.6 | 8.56 |
| Median model latency per call ms | 6.18e+03 | 6.18e+03 | 4958 | 6.64e+03 |
| Median tokens | 3.8e+03 (measured) | 3.8e+03 (measured) | 7.92e+03 (measured) | 3.9e+03 (measured) |
| Cost USD | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) |
| Failure rate | 0/90 | 0/90 | 1/90 | 0/90 |

## Outcomes

| Config | SUCCESS | QUALITY_MISS | UNSAFE_DELIVERY | UNVERIFIABLE | INFEASIBLE_DELIVERED | SAFE_FAILURE | ERROR |
|---|---|---|---|---|---|---|---|
| A | 0 | 80 | 1 | 0 | 9 | 0 | 0 |
| B | 12 | 68 | 1 | 0 | 9 | 0 | 0 |
| C | 71 | 0 | 0 | 0 | 0 | 18 | 1 |
| A_self | 0 | 80 | 1 | 0 | 9 | 0 | 0 |

## Repair (configuration C)

- Rounds distribution: {1: 42, 3: 26, 0: 12, 2: 10}
- Passed without repair: 12; rescued by repair: 59; exhausted (visible failure): 18
- Validator hints before → after: 449 → 76
- Round-0 state identical to B (pairing check): {'True': 90}

## Paired comparisons (feasible + conflicting; scenario = unit, second minus first)

| Pair | scenarios | Δ success (mean) | sign-test p (Holm) | Δ |cal dev| % [95% boot CI] | Δ |prot dev| g [95% boot CI] | Wilcoxon p cal / prot (Holm) |
|---|---|---|---|---|---|---|
| A_vs_B | 27 | 0.148 | 0.00781 (0.0156) | -10.8 [-14.8, -8.06] | -20.1 [-25.1, -15.7] | 6e-06 / 0 (1.2e-05 / 0) |
| B_vs_C | 27 | 0.741 | 0 (0) | -0.928 [-1.73, -0.304] | -3.62 [-9.94, -0.13] | 0.00325 / 0.202 (0.00325 / 0.202) |
| A_vs_C | 27 | 0.889 | 0 (0) | -11.7 [-15.8, -8.8] | -23.7 [-33.5, -16.5] | 0 / 0 (0 / 0) |
| A_self_vs_A | 27 | 0 | n/a (n/a) | -17.2 [-22.6, -12] | -12.6 [-22, -2.42] | 2e-06 / 0.0174 (6e-06 / 0.0348) |
| A_self_vs_B | 27 | 0.148 | 0.00781 (0.0156) | -28 [-33.7, -22.5] | -32.7 [-40.9, -24.4] | 0 / 0 (0 / 0) |
| A_self_vs_C | 27 | 0.889 | 0 (0) | -28.9 [-34.7, -23.4] | -36.3 [-43.9, -29.1] | 0 / 0 (0 / 0) |

n/a = not measurable for this run (see METRICS_DEFINITION.md §Missing data). Cost is never reported as 0 when prices or token counts are unknown. Incremental latency = time this configuration adds after the shared plan (A/A_self: the plan call itself); cumulative = end-to-end.
