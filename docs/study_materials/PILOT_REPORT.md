# Live pilot report (PRELIMINARY: not for inferential claims)

**Run:** `evaluation/results/live/20261128T221910Z_pilot-gemini-3-5-flash-lite/` · **Phase:** pilot ·
**Model:** `gemini-3.5-flash-lite` (pinned; fallbacks off) · **Date:** 2026-11-28, 22:19:11–22:21:09 UTC ·
**Commit:** `57d3daa` (production unmodified) · **Plan:** [PILOT_PLAN.md](PILOT_PLAN.md)

5 scenarios × 1 repetition × 4 configurations = **20 of 20 records**: no errors, no harness failures, no budget
stop. The pilot is not pooled with the main experiment. With n = 4 feasible scenarios, every p-value in
`summary.md` is uninformative (the smallest Holm-adjusted value is 0.625), and none is interpreted.

## Preliminary comparison

| Metric | A (raw LLM) | B (+ optimiser) | C (full pipeline) | A_self (LLM does arithmetic) |
|---|---|---|---|---|
| Success, feasible (n = 4) | 0/4 | 1/4 | **4/4** | 0/4 |
| Impossible scenario ends in SAFE_FAILURE (n = 1) | 0/1 | 0/1 | **1/1** | 0/1 |
| Mean \|calorie deviation\| | 8.51% | 0.66% | 0.59% | 37.1% |
| Mean \|protein deviation\| | 16.3 g | 0.47 g | 0.56 g | 30.4 g |
| Allergen-compliant (ALG-01, n = 1) | 1/1 | 1/1 | 1/1 | 1/1 |
| Diet-compliant (VEG-02, n = 1) | 1/1 | 1/1 | 1/1 | 1/1 |
| Grocery list correct (of lists produced) | 4/4 | 4/4 | 4/4 | 4/4 |
| Production vs independent verdict disagreements | 0 | 0 | 0 | 0 |
| Median incremental latency | 6.21 s | 0.015 s | 3.20 s | 8.19 s |
| Median cumulative latency | 6.21 s | 6.22 s | 9.48 s | 8.19 s |
| Median tokens per record | 3,757 | 3,757 | 5,976 | 3,891 |
| Cost | pricing unavailable | pricing unavailable | pricing unavailable | pricing unavailable |

C repairs: 1 scenario passed with no repair (ALG-01), 3 were fixed in one round (STD-01, VEG-02, HP-04), and 1
used all 3 rounds and then failed visibly (INF-01). Production validator hints went from 16 to 6; the
remaining 6 are all INF-01, whose targets are impossible. For all 5 scenarios, C's round-0 plan was identical
to B's (pairing check).

## Observed failure modes

| Mode | Where | Fixed by B? | Fixed by C? |
|---|---|---|---|
| Calorie or protein outside tolerance (F-CAL / F-PROT) | A in 4/4 feasible scenarios; A_self in 4/4 | Yes (all ≤ 1% / ≤ 0.6 g) | Yes |
| Same meal more than twice in 3 days (F-VARIETY) | A and B: STD-01, HP-04 | No (B does not check) | Yes, 1 repair round |
| Unavailable equipment (F-EQUIPMENT: "toaster") | A and B: STD-01 | No | Yes |
| Preparation time over the limit after realistic floors (F-PREP: dried chickpeas, 50-minute floor vs 30-minute limit) | A and B: VEG-02 | No | Yes |
| Plan delivered for impossible targets | A, B, A_self: INF-01 | No | Withheld (SAFE_FAILURE) |
| No allergen, restriction or dislike violations | all configurations | — | — |

**A_self overshoots.** Asked to hit the targets itself, the model chose larger portions of energy-dense dry
staples (raw rice, dal, oats) and exceeded the calorie target by 27–59% on the checked days. A, whose prompt
says software will adjust portions, missed by 2.5–20%. Hand recomputation from the saved plans matches the
scorer (e.g. STD-01 A_self 2,548 kcal vs 2,000 target, +27.4%), so this is model behaviour, not a harness
error. Possible mechanism (hypothesis only): portions reasoned in cooked terms but written as raw weights.

## Benchmark implementation check

| Check | Result |
|---|---|
| Pairing (shared plan; C round 0 = B) | 5/5 |
| Telemetry completeness | 16 calls logged = 16 started; 0 calls with missing usage; every call reports the model id |
| Missing values | none occurred; cost correctly `pricing_unavailable` (not $0) |
| USDA | 28 lookups, 0 lookup errors, all plan ingredients resolved |
| Shopping | not reached (graph stopped at approval; no `shop` node) |
| Problems found | **No harness defects.** Limitations for the main study: (1) the allergen-lexicon gap was not exercised, because the model avoided dairy terms entirely in ALG-01; (2) conflicting scenarios were not in the pilot (covered by dry runs only); (3) repetition numbers restart at 1 in every run, so a study split across several runs needs a merge step |

## Actual resource use

| Quantity | Pilot |
|---|---|
| Model calls (= provider requests observed) | **16**: 10 plan (5 shared + 5 A_self) + 6 repair |
| Hidden schema retries | none detected (calls started = calls logged) |
| Tokens | **64,717** total: 18,380 input + 46,337 output (≈ 4.0k per call; largest reply 3,692) |
| Model latency per call | 1.8–8.0 s (median ≈ 6 s) |
| Wall time | **118 s** (≈ 24 s per scenario, including 7 s of pacing) |
| Peak rate | ≈ 8 requests/min, ≈ 33k tokens/min (limits 15 RPM, 250k TPM) |
| Cost | free tier, no billing account (team-confirmed), so $0 charged. List price not recorded (`pricing.json` empty) |
| Quota used today | 16 pilot + 1 compatibility test = 17 of 500 requests/day |

## Projection for the full 30-scenario study (A, B, C, A_self)

Scaled from measured pilot rates: 2 plan calls per scenario; 0.75 repairs per feasible or conflicting
scenario; 3 per impossible scenario; ≈ 4.0k tokens per call; 7-day scenarios weighted ≈ 2.3× by output size.
Ranges allow repair rates up to 2× the pilot's.

| Repetitions | Model calls (expected / range) | Provider requests (expected / paced bound) | Tokens | Wall time |
|---|---|---|---|---|
| 1 | ≈ 89 / 80–115 | ≈ 89 / ≤ 230 | ≈ 0.4–0.5 M | ≈ 15–20 min |
| 2 | ≈ 178 / 160–230 | ≈ 178 / ≤ 460 | ≈ 0.8–1.0 M | ≈ 30–40 min |
| 3 | ≈ 267 / 240–345 | ≈ 267 / ≤ 690 | ≈ 1.2–1.5 M | ≈ 45–60 min |

All three repetitions fit within one day's 500-request quota at the pilot's observed retry rate (0%), but
not under the conservative paced bound (2 requests per call). See the recommended execution plan in the
Phase 2 summary.
