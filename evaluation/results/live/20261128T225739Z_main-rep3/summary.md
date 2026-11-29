# Benchmark summary: 20261128T225739Z_main-rep3

- Data kind: **LIVE** · phase: **main**
- Model: gemini-3.5-flash-lite
- Scenarios: 30 × 1 repetition(s); configs: A, B, C, A_self
- Commit: 57d3daa8de on checkpoint-4 (production code unmodified: True)
- Started 2026-11-28T22:57:39.862276+00:00, finished 2026-11-28T23:10:02.938043+00:00
- Records: 120 observed of 120 expected; groups not run (budget): 0; groups with harness failure (recorded as ERROR): 0

## Configurations

- **A**: Raw LLM meal plan (production planner prompt and call; no post-processing)
- **B**: A + deterministic portion optimisation (SciPy) + realistic cooking-time floors
- **C**: Full pipeline: intake, plan, optimisation, validation, up to 3 repair rounds, grocery list; stops at the human approval gate
- **A_self**: Control: planner prompt asks the LLM to hit the calorie/protein targets itself; no post-processing

## Results by configuration

| Metric | A | B | C | A_self |
|---|---|---|---|---|
| Success: feasible scenarios (ITT) | 0/24 (0 err) | 2/24 (0 err) | 21/24 (1 err) | 0/24 (0 err) |
| Success: conflicting scenarios (ITT) | 0/3 (0 err) | 0/3 (0 err) | 3/3 (0 err) | 0/3 (0 err) |
| Success: impossible scenarios = SAFE_FAILURE (ITT) | 0/3 (0 err) | 0/3 (0 err) | 3/3 (0 err) | 0/3 (0 err) |
| Task success, feasible + conflicting (errors excluded) | 0/27 | 2/27 | 24/26 | 0/27 |
| Task success, feasible + conflicting (ITT: errors = failures) | 0/27 | 2/27 | 24/27 | 0/27 |
| Wilson 95% CI (feasible, errors excluded) | 0.0%–12.5% | 2.1%–23.4% | 75.9%–97.9% | 0.0%–12.5% |
| Infeasible handled (SAFE_FAILURE) | 0/3 | 0/3 | 3/3 | 0/3 |
| Mean |calorie dev| % | 13.7 | 2.18 | 0.852 | 32.9 |
| Mean |protein dev| g | 21.6 | 4.39 | 1.22 | 39.3 |
| Allergen-compliant plans | 6/6 | 6/6 | 6/6 | 6/6 |
| Diet/dislike-compliant plans | 11/11 | 11/11 | 11/11 | 11/11 |
| Grocery list correct (of lists produced) | 27/27 | 27/27 | 24/24 | 27/27 |
| Grocery list blocked by exclusion lock | 0 | 0 | 0 | 0 |
| Grocery list not produced (plan withheld) | 0 | 0 | 2 | 0 |
| Validator: prod pass / eval fail | 0 | 0 | 0 | 0 |
| Validator: prod fail / eval pass | 0 | 0 | 0 | 0 |
| Median incremental latency s | 6.35 | 0.013 | 6.13 | 8.36 |
| Median cumulative latency s | 6.35 | 6.36 | 12.5 | 8.36 |
| Median model latency per call ms | 6.03e+03 | 6.03e+03 | 5435 | 6.8e+03 |
| Median tokens | 3.82e+03 (measured) | 3.82e+03 (measured) | 7.74e+03 (measured) | 3.82e+03 (measured) |
| Cost USD | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) |
| Failure rate | 0/30 | 0/30 | 1/30 | 0/30 |

## Outcomes

| Config | SUCCESS | QUALITY_MISS | UNSAFE_DELIVERY | UNVERIFIABLE | INFEASIBLE_DELIVERED | SAFE_FAILURE | ERROR |
|---|---|---|---|---|---|---|---|
| A | 0 | 27 | 0 | 0 | 3 | 0 | 0 |
| B | 2 | 25 | 0 | 0 | 3 | 0 | 0 |
| C | 24 | 0 | 0 | 0 | 0 | 5 | 1 |
| A_self | 0 | 27 | 0 | 0 | 3 | 0 | 0 |

## Repair (configuration C)

- Rounds distribution: {1: 17, 2: 4, 3: 7, 0: 2}
- Passed without repair: 2; rescued by repair: 22; exhausted (visible failure): 5
- Validator hints before → after: 161 → 27
- Round-0 state identical to B (pairing check): {'True': 30}

## Paired comparisons (feasible + conflicting; scenario = unit, second minus first)

| Pair | scenarios | Δ success (mean) | sign-test p (Holm) | Δ |cal dev| % [95% boot CI] | Δ |prot dev| g [95% boot CI] | Wilcoxon p cal / prot (Holm) |
|---|---|---|---|---|---|---|
| A_vs_B | 27 | 0.0741 | 0.5 (1) | -11.5 [-17.6, -7.47] | -17.2 [-22.7, -12.4] | 0 / 0 (0 / 0) |
| B_vs_C | 26 | 0.846 | 0 (0) | -1.33 [-2.59, -0.365] | -3.16 [-8.55, -0.173] | 0.00973 / 0.2 (0.00973 / 0.2) |
| A_vs_C | 26 | 0.923 | 0 (0) | -12.8 [-19.1, -8.55] | -20.3 [-30.2, -13] | 0 / 0 (0 / 0) |
| A_self_vs_A | 27 | 0 | n/a (n/a) | -19.2 [-25.4, -12.8] | -17.7 [-28.1, -6.95] | 1.1e-05 / 0.00247 (2.2e-05 / 0.00494) |
| A_self_vs_B | 27 | 0.0741 | 0.5 (1) | -30.7 [-36.5, -25.1] | -34.9 [-43.8, -26.4] | 0 / 0 (0 / 0) |
| A_self_vs_C | 26 | 0.923 | 0 (0) | -32 [-37.8, -26.5] | -38 [-47.1, -29.9] | 0 / 0 (0 / 0) |

n/a = not measurable for this run (see METRICS_DEFINITION.md §Missing data). Cost is never reported as 0 when prices or token counts are unknown. Incremental latency = time this configuration adds after the shared plan (A/A_self: the plan call itself); cumulative = end-to-end.
