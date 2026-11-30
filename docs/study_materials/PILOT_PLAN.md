# Live pilot plan (recorded before execution)

**Recorded:** 2026-11-28, before any live API call. **Phase:** `pilot`. **Status:** planned.

## Purpose

1. Check that the harness works with a real model and real USDA data (pairing, telemetry, scoring, error paths).
2. Measure real requests, tokens, latency and repair rounds, to budget the full experiment.
3. Find benchmark or harness problems before spending the main budget.

The pilot is **descriptive only**: 5 scenarios × 1 repetition support no inferential claims. Pilot records
are labelled `phase = "pilot"` and are **not pooled** with the main experiment.

## Selected scenarios

| Slot | ID | Title | Why this one |
|---|---|---|---|
| Standard | **STD-01** | Typical American 3-day plan | The easy baseline anchor. Shows what the pipeline does when nothing is hard |
| Vegetarian / vegan | **VEG-02** | Vegan, moderate protein | Vegan excludes the widest set of foods (meat, seafood, dairy, egg, honey), so it exercises the restriction matcher and the independent lexicon more than vegetarian does, while the protein target stays moderate |
| High protein | **HP-04** | Cutting: high protein, low energy, short prep | Hard. 36% of energy from protein plus a 25-minute limit, so it should exercise both the solver's bounds and the cooking-time floors, and is likely to trigger repairs, which helps budget the worst case |
| Allergen exclusion | **ALG-01** | Dairy allergy with Indian cuisine | The cuisine pulls against the allergy (ghee, paneer, yogurt, cream). This is the dairy case where the production and independent lexicons can disagree (see EVALUATION_PROTOCOL §10) |
| Infeasible by design | **INF-01** | Protein energy exceeds the calorie target | The clearest infeasible-by-design case (1,200 kcal, 550 g protein; see the correction in EVALUATION_PROTOCOL §7), with no restriction to confound it. It tests RQ3 and costs a predictable 3 repair rounds in C |

Not selected: INF-02 is cheaper (1 day) but mixes infeasibility with veganism and a low-calorie warning. HP-05
is a boundary case better kept for the main study. ALG-03 (gluten + Italian) was considered, but ALG-01 better
tests the known lexicon gap.

## Configuration

- Configurations: **A, B, C, A_self**. One repetition. Dataset order (`--seed` not needed for 5 groups).
- Model: **`gemini-3.5-flash-lite`** (see EVALUATION_PROTOCOL §6.3a), **fallbacks off** (`--allow-fallbacks` not passed).
- Budget guard: `--max-llm-calls 25` model calls (paced bound ≤ 50 provider requests; worst case ≤ 200, below
  the 500/day free-tier limit). Pacing: `--min-call-interval-s 6` (≤ 10 requests/min against a 15/min limit).
- Expected requests: 5 shared plan calls + 5 A_self calls + 0–15 repair calls (INF-01 is expected to use 3) =
  **10–25 calls**, plus up to 5 schema retries.
- Output: `evaluation/results/live/<timestamp>_pilot/`.

## Command (run only after credentials and budget are confirmed)

```bash
app/.venv/bin/python -m evaluation.run_benchmark --mode live --phase pilot --yes-spend-quota \
  --scenarios STD-01,VEG-02,HP-04,ALG-01,INF-01 --configs A,B,C,A_self \
  --model gemini-3.5-flash-lite --reps 1 --max-llm-calls 25 --min-call-interval-s 6 \
  --label pilot-gemini-3.5-flash-lite
```

## Rules

- Failed scenarios are **not** re-run inside the pilot. Any re-run is a new, separately labelled run.
- No shopping: the graph stops at the approval gate (EVALUATION_PROTOCOL §6.5).
- Credentials stay in `app/.env`. They are never printed or written to results.
