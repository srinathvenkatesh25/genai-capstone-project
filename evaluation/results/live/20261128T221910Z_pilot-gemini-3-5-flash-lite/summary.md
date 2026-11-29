# Benchmark summary: 20261128T221910Z_pilot-gemini-3-5-flash-lite

> **LIVE PILOT — PRELIMINARY.** Real model output, but too few scenarios and one repetition: use it to check the harness and estimate resources. Make no statistical-significance claims from it, and do not pool it with the main experiment.

- Data kind: **LIVE** · phase: **pilot**
- Model: gemini-3.5-flash-lite
- Scenarios: 5 × 1 repetition(s); configs: A, B, C, A_self
- Commit: 57d3daa8de on checkpoint-4 (production code unmodified: True)
- Started 2026-11-28T22:19:11.702080+00:00, finished 2026-11-28T22:21:09.437000+00:00
- Records: 20 observed of 20 expected; groups not run (budget): 0; groups with harness failure (recorded as ERROR): 0

## Configurations

- **A**: Raw LLM meal plan (production planner prompt and call; no post-processing)
- **B**: A + deterministic portion optimisation (SciPy) + realistic cooking-time floors
- **C**: Full pipeline: intake, plan, optimisation, validation, up to 3 repair rounds, grocery list; stops at the human approval gate
- **A_self**: Control: planner prompt asks the LLM to hit the calorie/protein targets itself; no post-processing

## Results by configuration

| Metric | A | B | C | A_self |
|---|---|---|---|---|
| Success: feasible scenarios (ITT) | 0/4 (0 err) | 1/4 (0 err) | 4/4 (0 err) | 0/4 (0 err) |
| Success: conflicting scenarios (ITT) | 0/0 (0 err) | 0/0 (0 err) | 0/0 (0 err) | 0/0 (0 err) |
| Success: impossible scenarios = SAFE_FAILURE (ITT) | 0/1 (0 err) | 0/1 (0 err) | 1/1 (0 err) | 0/1 (0 err) |
| Task success, feasible + conflicting (errors excluded) | 0/4 | 1/4 | 4/4 | 0/4 |
| Task success, feasible + conflicting (ITT: errors = failures) | 0/4 | 1/4 | 4/4 | 0/4 |
| Wilson 95% CI (feasible, errors excluded) | 0.0%–49.0% | 4.6%–69.9% | 51.0%–100.0% | 0.0%–49.0% |
| Infeasible handled (SAFE_FAILURE) | 0/1 | 0/1 | 1/1 | 0/1 |
| Mean |calorie dev| % | 8.51 | 0.66 | 0.59 | 37.1 |
| Mean |protein dev| g | 16.3 | 0.47 | 0.562 | 30.4 |
| Allergen-compliant plans | 1/1 | 1/1 | 1/1 | 1/1 |
| Diet/dislike-compliant plans | 1/1 | 1/1 | 1/1 | 1/1 |
| Grocery list correct (of lists produced) | 4/4 | 4/4 | 4/4 | 4/4 |
| Grocery list blocked by exclusion lock | 0 | 0 | 0 | 0 |
| Grocery list not produced (plan withheld) | 0 | 0 | 0 | 0 |
| Validator: prod pass / eval fail | 0 | 0 | 0 | 0 |
| Validator: prod fail / eval pass | 0 | 0 | 0 | 0 |
| Median incremental latency s | 6.21 | 0.015 | 3.2 | 8.19 |
| Median cumulative latency s | 6.21 | 6.22 | 9.48 | 8.19 |
| Median model latency per call ms | 6207 | 6207 | 5756 | 6508 |
| Median tokens | 3757 (measured) | 3757 (measured) | 5976 (measured) | 3891 (measured) |
| Cost USD | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) | n/a (pricing_unavailable) |
| Failure rate | 0/5 | 0/5 | 0/5 | 0/5 |

## Outcomes

| Config | SUCCESS | QUALITY_MISS | UNSAFE_DELIVERY | UNVERIFIABLE | INFEASIBLE_DELIVERED | SAFE_FAILURE | ERROR |
|---|---|---|---|---|---|---|---|
| A | 0 | 4 | 0 | 0 | 1 | 0 | 0 |
| B | 1 | 3 | 0 | 0 | 1 | 0 | 0 |
| C | 4 | 0 | 0 | 0 | 0 | 1 | 0 |
| A_self | 0 | 4 | 0 | 0 | 1 | 0 | 0 |

## Repair (configuration C)

- Rounds distribution: {1: 3, 0: 1, 3: 1}
- Passed without repair: 1; rescued by repair: 3; exhausted (visible failure): 1
- Validator hints before → after: 16 → 6
- Round-0 state identical to B (pairing check): {'True': 5}

## Paired comparisons (feasible + conflicting; scenario = unit, second minus first)

| Pair | scenarios | Δ success (mean) | sign-test p (Holm) | Δ |cal dev| % [95% boot CI] | Δ |prot dev| g [95% boot CI] | Wilcoxon p cal / prot (Holm) |
|---|---|---|---|---|---|---|
| A_vs_B | 4 | 0.25 | 1 (1) | -7.85 [-15.7, -2.48] | -15.9 [-31.4, -3.73] | 0.125 / 0.125 (0.75 / 0.75) |
| B_vs_C | 4 | 0.75 | 0.25 (0.75) | -0.07 [-0.458, 0.188] | 0.0925 [-0.113, 0.345] | 1 / 0.75 (1 / 0.75) |
| A_vs_C | 4 | 1 | 0.125 (0.625) | -7.92 [-15.5, -2.81] | -15.8 [-31.5, -3.5] | 0.125 / 0.125 (0.75 / 0.75) |
| A_self_vs_A | 4 | 0 | n/a (n/a) | -28.6 [-40.6, -20.6] | -14.1 [-23.7, -1.68] | 0.125 / 0.25 (0.75 / 0.75) |
| A_self_vs_B | 4 | 0.25 | 1 (1) | -36.5 [-46.6, -27.2] | -30 [-47.8, -16.3] | 0.125 / 0.125 (0.75 / 0.75) |
| A_self_vs_C | 4 | 1 | 0.125 (0.625) | -36.6 [-46.5, -27.5] | -29.9 [-48, -16.1] | 0.125 / 0.125 (0.75 / 0.75) |

n/a = not measurable for this run (see METRICS_DEFINITION.md §Missing data). Cost is never reported as 0 when prices or token counts are unknown. Incremental latency = time this configuration adds after the shared plan (A/A_self: the plan call itself); cumulative = end-to-end.

> **LIVE PILOT — PRELIMINARY.** Real model output, but too few scenarios and one repetition: use it to check the harness and estimate resources. Make no statistical-significance claims from it, and do not pool it with the main experiment.

