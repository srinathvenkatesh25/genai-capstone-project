# Benchmark summary: 20261128T223153Z_main-rep1

- Data kind: **LIVE** · phase: **main**
- Model: gemini-3.5-flash-lite
- Scenarios: 30 × 1 repetition(s); configs: A, B, C, A_self
- Commit: 57d3daa8de on checkpoint-4 (production code unmodified: True)
- Started 2026-11-28T22:31:54.877300+00:00, finished 2026-11-28T22:44:49.318036+00:00
- Records: 120 observed of 120 expected; groups not run (budget): 0; groups with harness failure (recorded as ERROR): 0

## Configurations

- **A**: Raw LLM meal plan (production planner prompt and call; no post-processing)
- **B**: A + deterministic portion optimisation (SciPy) + realistic cooking-time floors
- **C**: Full pipeline: intake, plan, optimisation, validation, up to 3 repair rounds, grocery list; stops at the human approval gate
- **A_self**: Control: planner prompt asks the LLM to hit the calorie/protein targets itself; no post-processing

## Results by configuration

| Metric | A | B | C | A_self |
|---|---|---|---|---|
| Success: feasible scenarios (ITT) | 0/24 (0 err) | 4/24 (0 err) | 19/24 (0 err) | 0/24 (0 err) |
| Success: conflicting scenarios (ITT) | 0/3 (0 err) | 1/3 (0 err) | 3/3 (0 err) | 0/3 (0 err) |
| Success: impossible scenarios = SAFE_FAILURE (ITT) | 0/3 (0 err) | 0/3 (0 err) | 3/3 (0 err) | 0/3 (0 err) |
| Task success, feasible + conflicting (errors excluded) | 0/27 | 5/27 | 22/27 | 0/27 |
| Task success, feasible + conflicting (ITT: errors = failures) | 0/27 | 5/27 | 22/27 | 0/27 |
| Wilson 95% CI (feasible, errors excluded) | 0.0%–12.5% | 8.2%–36.7% | 63.3%–91.8% | 0.0%–12.5% |
| Infeasible handled (SAFE_FAILURE) | 0/3 | 0/3 | 3/3 | 0/3 |
| Mean |calorie dev| % | 11.5 | 1.62 | 0.92 | 29.9 |
| Mean |protein dev| g | 26.3 | 5.3 | 1.37 | 40.2 |
| Allergen-compliant plans | 6/6 | 6/6 | 6/6 | 5/6 |
| Diet/dislike-compliant plans | 10/11 | 10/11 | 11/11 | 11/11 |
| Grocery list correct (of lists produced) | 26/26 | 26/26 | 22/22 | 26/26 |
| Grocery list blocked by exclusion lock | 1 | 1 | 0 | 1 |
| Grocery list not produced (plan withheld) | 0 | 0 | 5 | 0 |
| Validator: prod pass / eval fail | 0 | 0 | 0 | 0 |
| Validator: prod fail / eval pass | 0 | 0 | 0 | 0 |
| Median incremental latency s | 6.59 | 0.014 | 7.17 | 8.19 |
| Median cumulative latency s | 6.59 | 6.6 | 13.1 | 8.19 |
| Median model latency per call ms | 6.26e+03 | 6.26e+03 | 4.79e+03 | 6.58e+03 |
| Median tokens | 3.79e+03 (measured) | 3.79e+03 (measured) | 7.86e+03 (measured) | 3.9e+03 (measured) |
| Cost USD | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) |
| Failure rate | 0/30 | 0/30 | 0/30 | 0/30 |

## Outcomes

| Config | SUCCESS | QUALITY_MISS | UNSAFE_DELIVERY | UNVERIFIABLE | INFEASIBLE_DELIVERED | SAFE_FAILURE | ERROR |
|---|---|---|---|---|---|---|---|
| A | 0 | 26 | 1 | 0 | 3 | 0 | 0 |
| B | 5 | 21 | 1 | 0 | 3 | 0 | 0 |
| C | 22 | 0 | 0 | 0 | 0 | 8 | 0 |
| A_self | 0 | 26 | 1 | 0 | 3 | 0 | 0 |

## Repair (configuration C)

- Rounds distribution: {1: 12, 3: 10, 0: 5, 2: 3}
- Passed without repair: 5; rescued by repair: 17; exhausted (visible failure): 8
- Validator hints before → after: 146 → 27
- Round-0 state identical to B (pairing check): {'True': 30}

## Paired comparisons (feasible + conflicting; scenario = unit, second minus first)

| Pair | scenarios | Δ success (mean) | sign-test p (Holm) | Δ |cal dev| % [95% boot CI] | Δ |prot dev| g [95% boot CI] | Wilcoxon p cal / prot (Holm) |
|---|---|---|---|---|---|---|
| A_vs_B | 27 | 0.185 | 0.0625 (0.125) | -9.87 [-13.7, -6.73] | -21 [-26.9, -15.5] | 0 / 0 (0 / 0) |
| B_vs_C | 27 | 0.63 | 1.5e-05 (4.5e-05) | -0.698 [-1.54, -0.0733] | -3.93 [-11.3, 0.0078] | 0.149 / 0.592 (0.149 / 0.592) |
| A_vs_C | 27 | 0.815 | 0 (0) | -10.6 [-14.4, -7.38] | -24.9 [-36.3, -16.3] | 6e-06 / 0 (1.8e-05 / 0) |
| A_self_vs_A | 27 | 0 | n/a (n/a) | -18.4 [-24.8, -12.2] | -13.9 [-25.9, -1.04] | 8e-06 / 0.0319 (1.8e-05 / 0.0638) |
| A_self_vs_B | 27 | 0.185 | 0.0625 (0.125) | -28.3 [-35.1, -21.7] | -34.9 [-45.3, -24.4] | 0 / 2e-06 (0 / 6e-06) |
| A_self_vs_C | 27 | 0.815 | 0 (0) | -29 [-35.9, -22.3] | -38.8 [-48, -30] | 0 / 0 (0 / 0) |

n/a = not measurable for this run (see METRICS_DEFINITION.md §Missing data). Cost is never reported as 0 when prices or token counts are unknown. Incremental latency = time this configuration adds after the shared plan (A/A_self: the plan call itself); cumulative = end-to-end.
