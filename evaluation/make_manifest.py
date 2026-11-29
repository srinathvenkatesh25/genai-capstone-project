"""Write evaluation/reproducibility/baseline_manifest.json: everything needed to reproduce a run.

    app/.venv/bin/python -m evaluation.make_manifest [--experiment-note "pilot, 5 scenarios"]

Records: production commit and app/ tree hash, whether app/ has uncommitted changes, SHA-256 of the dataset
and of every evaluation source/doc file, Python packages, Node/npm/Chrome versions, and links to test
evidence. Never reads app/.env.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation import REPO_ROOT, STUDY_DIR

OUT_DIR = Path(__file__).resolve().parent / "reproducibility"


def sh(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT).stdout.strip()
    except FileNotFoundError:
        return ""


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(paths: list[Path]) -> dict:
    files = {str(p.relative_to(REPO_ROOT)): sha(p) for p in sorted(paths)}
    combined = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in files.items()).encode()).hexdigest()
    return {"combined_sha256": combined, "files": files}


def main(argv=None) -> Path:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment-note", default="")
    args = ap.parse_args(argv)
    eval_dir = REPO_ROOT / "evaluation"
    code = [p for p in eval_dir.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".md")
            and "results" not in p.parts and "reproducibility" not in p.parts and "__pycache__" not in p.parts]
    docs = [p for p in STUDY_DIR.glob("*") if p.is_file()]
    chrome = Path("/Applications/Google Chrome.app/Contents/Info.plist")
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "experiment_note": args.experiment_note,
        "production": {
            "branch": sh("git", "branch", "--show-current"),
            "commit": sh("git", "rev-parse", "HEAD"),
            "app_tree_hash": sh("git", "rev-parse", "HEAD:app"),
            "app_uncommitted_changes": bool(sh("git", "status", "--porcelain", "--", "app/", "tests/", "pytest.ini")),
            "upstream_reference": "origin/checkpoint-3 @ 57d3daa (MealCart snapshot dbc8215 of mealcart.ai v1)",
        },
        "dataset": {"path": "docs/study_materials/benchmark_dataset.json",
                    "sha256": sha(STUDY_DIR / "benchmark_dataset.json"),
                    "version": json.loads((STUDY_DIR / "benchmark_dataset.json").read_text())["version"]},
        "evaluation_code": tree_digest(code),
        # The checksum the main-study batches actually ran with (recorded in each batch manifest). It differs from
        # evaluation_code above only if analysis-only scripts (make_figures.py, verify_report.py) were added later.
        "main_study_runs": [
            {"run": p.parent.name, "evaluation_code_sha256": json.loads(p.read_text()).get("evaluation_code_sha256"),
             "repetition_ids": json.loads(p.read_text()).get("repetition_ids")}
            for p in sorted((REPO_ROOT / "evaluation/results/live").glob("*_main-rep*/manifest.json"))],
        "study_documents": tree_digest(docs),
        "environment": {
            "python": platform.python_version(), "platform": platform.platform(),
            "pip_freeze": sh(str(REPO_ROOT / "app/.venv/bin/python"), "-m", "pip", "freeze").splitlines(),
            "node": sh("node", "--version"), "npm": sh("npm", "--version"),
            "chrome": sh("/usr/libexec/PlistBuddy", "-c", "Print CFBundleShortVersionString", str(chrome))
            if chrome.exists() else None,
            "playwright_browsers": sorted(p.name for p in (Path.home() / "Library/Caches/ms-playwright").glob("*"))
            if (Path.home() / "Library/Caches/ms-playwright").exists() else [],
        },
        "experiment_configuration": {
            "track": "B (algorithmic research)",
            "configurations": ["A", "B", "C", "A_self"],
            "scenarios": "all 30 in benchmark_dataset.json; pilot subset in PILOT_PLAN.md",
            "pilot_scenarios": ["STD-01", "VEG-02", "HP-04", "ALG-01", "INF-01"],
            "repetitions": {"pilot": 1, "main_planned": 3},
            "model_fallbacks": "disabled (LLM_FALLBACKS empty)",
            "production_implementation": "unmodified, including the known allergen-lexicon gap",
            "temperatures": {"plan": 0.3, "repair": 0.2}, "max_repair_rounds": 3,
            "tolerances": {"calories_pct": 5, "protein_g": 10},
            "shopping": "never executed (graph stops at approval interrupt; open_site/ask raise)",
        },
        "test_evidence": {
            "phase2_environment_baseline": "evaluation/reproducibility/test_evidence/phase2_baseline/",
            "app_offline_suite": "evaluation/reproducibility/test_evidence/app_offline_junit.xml",
            "evaluation_harness_suite": "evaluation/reproducibility/test_evidence/evaluation_harness_junit.xml",
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "baseline_manifest.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {out}")
    return out


if __name__ == "__main__":
    main()
