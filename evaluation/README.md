# evaluation/: Checkpoint 4 Track B ablation harness

Measures what each deterministic layer of the meal planner adds:

| Config | Pipeline |
|---|---|
| **A** | raw LLM plan (production planner call only) |
| **B** | A + SciPy portion optimisation + realistic cooking-time floors |
| **C** | full production graph: intake → plan → solve → validate ⇄ repair (≤3) → grocery list → **stops at the approval gate** |
| **A_self** | optional control: same prompt, but the LLM is told to hit the targets itself |

Protocol, metrics and error codes: [`docs/study_materials/`](../docs/study_materials/EVALUATION_PROTOCOL.md).

**Nothing here changes app code, opens Instacart, or touches a cart.** C is never resumed past the approval
interrupt, and `open_site` / `ask` raise if anything calls them.

## Files

| File | Role |
|---|---|
| `baselines.py` | Builds A, B, C and A_self from production modules. Shared-plan pairing (`ReplayFirstPlanLLM`), recorded nutrition reference (`RecordingLookup`), shopping guards |
| `metrics.py` | Independent scorer (own arithmetic, own allergen/diet lexicon), grocery check, telemetry and cost, outcome classification, statistics, aggregation |
| `run_benchmark.py` | CLI: dataset validation, scenario/model/repetition selection, dry-run vs live, structured logging, summaries |
| `pricing.json` | Per-model USD/1M-token prices with sources. **Empty on purpose**: unknown prices give `null` cost, never `$0` |
| `tests/test_evaluation.py` | 20 offline tests of the harness: end-to-end dry run, in-scenario budget, group-failure accounting, pacing, repetition offset and merging |
| `merge_runs.py` | Merges batch runs (`--rep-start`) into one analysis after checking model, dataset, code and commit match and no observation is duplicated |
| `make_manifest.py` | Writes `reproducibility/baseline_manifest.json` (commit, app tree hash, checksums, environment) |
| `results/dryrun/` | Simulated output (git-ignored) |
| `results/live/` | Real experiment output (create it by running live mode) |

## Commands (from the repository root)

```bash
PY=app/.venv/bin/python

$PY -m evaluation.run_benchmark --validate-only            # dataset checks against app rules
$PY -m evaluation.run_benchmark --list                     # scenario table
$PY -m evaluation.run_benchmark --mode dry-run             # offline: fake LLM + fake USDA, all 30 scenarios
$PY -m evaluation.run_benchmark --mode dry-run --configs A,B,C,A_self --reps 2 --seed 492
app/.venv/bin/pytest -q evaluation/tests                   # harness tests (~2 s)

# LIVE (spends API quota). Requires LLM_API_KEY and USDA_API_KEY in app/.env, plus the explicit flag.
$PY -m evaluation.run_benchmark --mode live --yes-spend-quota \
    --scenarios STD-01,VEG-02,ALG-01,CON-02,INF-01 --configs A,B,C,A_self \
    --model gemini-3.8-flash --reps 1 --max-llm-calls 25 --label pilot
```

`--max-llm-calls N` is a run-wide budget checked before **every** model call (shared plan, each repair, A_self),
so a scenario stops mid-way rather than overshooting. It defaults to 60 in live mode and is off for dry runs.
Live mode also needs `--phase pilot|main|replication`.

Useful options: `--categories high_protein,allergen_exclusion`, `--limit N`, `--seed N` (reproducible run
order), `--allow-fallbacks` (off by default, so one model is used throughout), `--nutrition-snapshot
<previous run>/nutrition_snapshot.json` (reuse frozen USDA data), `--pricing <file>`, `--out-root <dir>`.

## Output (one folder per run)

```
results/<dryrun|live>/<UTC timestamp>_<label>/
  manifest.json            git commit, production_code_unmodified, versions, model config (no secrets), dataset sha256, run order
  records.jsonl            one JSON record per scenario × repetition × configuration
  summary.json / .md       aggregated metrics and paired tests (dry runs carry a SIMULATED banner)
  nutrition_snapshot.json  every nutrition value used by any configuration and by the scorer
  raw/<scenario>_r<n>/     each configuration's plan, production validator hints, C's event timeline
  eval.db                  the app's own SQLite telemetry for this run (llm_calls, runs), git-ignored
```

Each record includes: `data_kind` (`LIVE` or `DRY_RUN_SIMULATED`), scenario metadata, `started_at` and
`finished_at` (UTC), requested and observed model ids, outcome and task success, failure codes, a redacted
error, intake warnings and conflict notices, timings, LLM calls/tokens/latency by purpose, cost with status,
production validator verdict, independent scores, grocery check, and (for C) repair rounds, hints before and
after, nodes visited, and the `round0_equals_B` pairing check.

## Design notes

- **One planner call per run.** A = that plan. B post-processes it. C replays it into the real graph, and a
  prompt hash check makes any mismatch an error rather than an unpaired comparison. C's round-0 plan is checked
  to equal B's.
- **Same nutrition data for everyone.** `RecordingLookup` stores each USDA answer once. The pipeline,
  the production validator and the independent scorer all read it.
- **Settings, not code.** Live mode pins the model with the app's own environment variables (`LLM_MODEL`, empty
  `LLM_FALLBACKS`) and gives the run its own `DATABASE_PATH`. Dry-run sets every `*_API_KEY` variable to empty
  in its own process, so it cannot reach a paid service even when `app/.env` has keys.
- **No new dependencies.** Pydantic validates the dataset, SciPy runs the statistics, and LangGraph's
  in-memory checkpointer replaces the SQLite one for C.
