"""Merge batch runs of one study into a single analysis (source runs are never modified).

    app/.venv/bin/python -m evaluation.merge_runs --label main-merged RUN_DIR RUN_DIR ...

Refuses to merge unless every run has the same data kind, phase, model, dataset checksum, production commit
(unmodified), configurations and evaluation-code checksum, and no (scenario, repetition, configuration) key
appears twice. Writes records.jsonl, manifest.json, summary.json and summary.md to a new folder
<results>/<live|dryrun>/merged_<UTC>_<label>/.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation import RESULTS_DIR

MUST_MATCH = {
    "data_kind": lambda m: m["data_kind"],
    "phase": lambda m: m.get("phase"),
    "model": lambda m: m["model_config"]["label"],
    "dataset_sha256": lambda m: m["dataset"]["sha256"],
    "production_commit": lambda m: m["git"]["commit"],
    "configs": lambda m: tuple(m["configs"]),
    "evaluation_code_sha256": lambda m: m.get("evaluation_code_sha256"),
}


def merge(run_dirs: list[Path], label: str, out_root: Path | None = None) -> Path:
    from evaluation.metrics import aggregate
    from evaluation.run_benchmark import render_markdown

    manifests = [json.loads((d / "manifest.json").read_text()) for d in run_dirs]
    problems = []
    for key, get in MUST_MATCH.items():
        values = {str(get(m)) for m in manifests}
        if len(values) > 1:
            problems.append(f"{key} differs across runs: {sorted(values)}")
    if not all(m["git"]["production_code_unmodified"] for m in manifests):
        problems.append("a run was made with modified production code")
    if any(m.get("evaluation_code_sha256") is None for m in manifests):
        problems.append("a run predates evaluation-code checksums; it cannot be verified as the same method")

    records, seen = [], {}
    for d in run_dirs:
        for line in (d / "records.jsonl").read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            key = (r["scenario_id"], r["repetition"], r["config"])
            if key in seen:
                problems.append(f"duplicate observation {key} in {seen[key]} and {d.name}")
            seen[key] = d.name
            records.append(r)
    if problems:
        raise SystemExit("refusing to merge:\n  " + "\n  ".join(problems))

    first = manifests[0]
    kind = "live" if first["data_kind"] == "LIVE" else "dryrun"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = (out_root or RESULTS_DIR / kind) / f"merged_{stamp}_{label}"
    out.mkdir(parents=True, exist_ok=False)

    reps = sorted({r["repetition"] for r in records})
    scen = sorted({r["scenario_id"] for r in records})
    expected = sum(m["counts"]["expected_records"] for m in manifests)
    manifest = {
        "data_kind": first["data_kind"], "phase": first.get("phase"), "run_label": out.name,
        "merged_from": [str(d) for d in run_dirs],
        "started_at": min(m["started_at"] for m in manifests), "finished_at": max(m["finished_at"] for m in manifests),
        "model_config": first["model_config"], "configs": first["configs"], "git": first["git"],
        "dataset": first["dataset"], "evaluation_code_sha256": first["evaluation_code_sha256"],
        "n_scenarios": len(scen), "repetitions": len(reps), "repetition_ids": reps,
        "llm_calls_total": sum(m.get("llm_calls_total", 0) for m in manifests),
        "counts": {
            "expected_records": expected, "observed_records": len(records),
            "groups_planned": sum(m["counts"]["groups_planned"] for m in manifests),
            "groups_not_run_budget": [g for m in manifests for g in m["counts"]["groups_not_run_budget"]],
            "groups_with_harness_failure": [g for m in manifests for g in m["counts"]["groups_with_harness_failure"]],
        },
        "per_run": [{"run": d.name, "repetition_ids": m.get("repetition_ids"), "llm_calls_total": m.get("llm_calls_total"),
                     "records": m.get("records"), "started_at": m["started_at"], "finished_at": m["finished_at"],
                     "stopped_early": m.get("stopped_early")} for d, m in zip(run_dirs, manifests)],
    }
    summary = aggregate(records)
    summary["counts"] = manifest["counts"]
    (out / "records.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in records))
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (out / "summary.json").write_text(json.dumps({"data_kind": first["data_kind"], **summary}, indent=2, default=str))
    (out / "summary.md").write_text(render_markdown(summary, manifest))
    print(f"merged {len(run_dirs)} runs, {len(records)} records, repetitions {reps} → {out}")
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--label", default="merged")
    ap.add_argument("--out-root", type=Path)
    a = ap.parse_args(argv)
    merge([p.resolve() for p in a.runs], a.label, a.out_root.resolve() if a.out_root else None)


if __name__ == "__main__":
    main()
