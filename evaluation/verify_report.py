"""Check that the numbers quoted in docs/FINAL_REPORT.md match the saved results.

    app/.venv/bin/python -m evaluation.verify_report

Each claim is recomputed from the merged records, batch manifests, eval databases and summary.json, formatted the
way the report states it, and searched for in the report text. Citations are cross-checked against the reference
list. Exit code 1 if any check fails.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation import REPO_ROOT
from evaluation.make_figures import latest_merged
from evaluation.metrics import wilson


def main() -> int:
    run = latest_merged()
    report = (REPO_ROOT / "docs" / "FINAL_REPORT.md").read_text()
    flat = re.sub(r"\s+", " ", report).replace("\u2212", "-")  # typographic minus = hyphen-minus
    recs = [json.loads(x) for x in (run / "records.jsonl").read_text().splitlines() if x.strip()]
    summ = json.loads((run / "summary.json").read_text())
    man = json.loads((run / "manifest.json").read_text())
    fc = lambda c: [r for r in recs if r["config"] == c and r["feasibility"] != "infeasible"]  # noqa: E731
    checks: list[tuple[str, str]] = []

    def pct(k, n): return f"{k / n * 100:.1f}%"
    def ci(lo, hi): return f"[{lo * 100:.1f}, {hi * 100:.1f}]%"

    # success
    for c in ("A", "B", "C", "A_self"):
        rs = fc(c)
        k, n = sum(1 for r in rs if r["task_success"]), len(rs)
        checks.append((f"{c} ITT k/n", f"{k}/{n}"))
        if k:
            checks.append((f"{c} ITT rate", f"{k}/{n} = {pct(k, n)}"))
            lo, hi = wilson(k, n)
            checks.append((f"{c} ITT Wilson", ci(lo, hi)))
    rsC = fc("C")
    k, n_ok = sum(1 for r in rsC if r["task_success"]), sum(1 for r in rsC if r["task_success"] is not None)
    checks += [("C non-error", f"{k}/{n_ok} = {pct(k, n_ok)}"), ("C non-error Wilson", ci(*wilson(k, n_ok)))]
    # impossible
    infC = [r for r in recs if r["config"] == "C" and r["feasibility"] == "infeasible"]
    checks.append(("C impossible withheld", f"{sum(r['outcome'] == 'SAFE_FAILURE' for r in infC)} of {len(infC)}"))
    # deviations (means)
    for c in ("A", "B", "C", "A_self"):
        cal = statistics.fmean(r["scores"]["nutrition"]["mean_abs_cal_dev_pct"] for r in fc(c))
        prot = statistics.fmean(r["scores"]["nutrition"]["mean_abs_prot_dev_g"] for r in fc(c))
        checks += [(f"{c} mean cal", f"{cal:.2f}"), (f"{c} mean prot", f"{prot:.2f}")]
    # paired
    P = summ["paired"]
    checks += [
        ("A→B cal", f"{P['A_vs_B']['mean_abs_cal_dev_pct']['mean_diff']:.2f} points [{P['A_vs_B']['mean_abs_cal_dev_pct']['bootstrap95'][0]:.2f}, {P['A_vs_B']['mean_abs_cal_dev_pct']['bootstrap95'][1]:.2f}]"),
        ("A→B prot", f"{P['A_vs_B']['mean_abs_prot_dev_g']['mean_diff']:.2f} g [{P['A_vs_B']['mean_abs_prot_dev_g']['bootstrap95'][0]:.2f}, {P['A_vs_B']['mean_abs_prot_dev_g']['bootstrap95'][1]:.2f}]"),
        ("B→C success", f"+{P['B_vs_C']['success_scenario_level']['mean_diff'] * 100:.2f} percentage points [{P['B_vs_C']['success_scenario_level']['bootstrap95'][0] * 100:.2f}, {P['B_vs_C']['success_scenario_level']['bootstrap95'][1] * 100:.2f}]"),
        ("B→C cal", f"{P['B_vs_C']['mean_abs_cal_dev_pct']['mean_diff']:.2f} points [{P['B_vs_C']['mean_abs_cal_dev_pct']['bootstrap95'][0]:.2f}, {P['B_vs_C']['mean_abs_cal_dev_pct']['bootstrap95'][1]:.2f}]"),
        ("B→C cal p", f"p = {P['B_vs_C']['holm_adjusted_p']['calorie']:.3f}"),
        ("B→C prot", f"{P['B_vs_C']['mean_abs_prot_dev_g']['mean_diff']:.2f} g [{P['B_vs_C']['mean_abs_prot_dev_g']['bootstrap95'][0]:.2f}, {P['B_vs_C']['mean_abs_prot_dev_g']['bootstrap95'][1]:.2f}]"),
        ("B→C prot p", f"p = {P['B_vs_C']['holm_adjusted_p']['protein']:.2f}"),
        ("A→B success", f"+{P['A_vs_B']['success_scenario_level']['mean_diff'] * 100:.2f} points [{P['A_vs_B']['success_scenario_level']['bootstrap95'][0] * 100:.2f}, {P['A_vs_B']['success_scenario_level']['bootstrap95'][1] * 100:.2f}]"),
        ("A→B success p", f"p = {P['A_vs_B']['holm_adjusted_p']['success']:.3f}"),
        ("A_self vs A cal", f"+{-P['A_self_vs_A']['mean_abs_cal_dev_pct']['mean_diff']:.2f} calorie points [{-P['A_self_vs_A']['mean_abs_cal_dev_pct']['bootstrap95'][1]:.2f}, {-P['A_self_vs_A']['mean_abs_cal_dev_pct']['bootstrap95'][0]:.2f}]"),
        ("A_self vs A prot", f"+{-P['A_self_vs_A']['mean_abs_prot_dev_g']['mean_diff']:.2f} g protein [{-P['A_self_vs_A']['mean_abs_prot_dev_g']['bootstrap95'][1]:.2f}, {-P['A_self_vs_A']['mean_abs_prot_dev_g']['bootstrap95'][0]:.2f}]"),
        ("A_self vs A prot p", f"p = {P['A_self_vs_A']['holm_adjusted_p']['protein']:.3f}"),
        ("A_self vs B", f"{-P['A_self_vs_B']['mean_abs_cal_dev_pct']['mean_diff']:.2f} points [{-P['A_self_vs_B']['mean_abs_cal_dev_pct']['bootstrap95'][1]:.2f}, {-P['A_self_vs_B']['mean_abs_cal_dev_pct']['bootstrap95'][0]:.2f}]"),
    ]
    # repair
    cr = [r for r in recs if r["config"] == "C" and r["feasibility"] != "infeasible"]
    rescued = Counter(r["repair"]["rounds"] for r in cr if r["repair"] and r["repair"]["reached_gate"] and r["repair"]["rounds"] > 0)
    nopass = sum(1 for r in cr if r["repair"] and r["repair"]["reached_gate"] and r["repair"]["rounds"] == 0)
    exhausted = sum(1 for r in cr if r["repair"] and r["repair"]["state_error"] == "plan_failed_validation")
    allC = [r["repair"] for r in recs if r["config"] == "C" and r["repair"]]
    hb, ha = sum(x["hints_before"] or 0 for x in allC), sum(x["hints_after"] or 0 for x in allC)
    checks += [("passed without repair", f"{nopass} passed with no repair"),
               ("rescued by round", f"{sum(rescued.values())} were rescued: {rescued[1]} after one round, {rescued[2]} after two, {rescued[3]} after three"),
               ("exhausted feasible", f"{exhausted} exhausted three rounds"),
               ("repair success", f"{sum(rescued.values())}/{sum(rescued.values()) + exhausted} ({sum(rescued.values()) / (sum(rescued.values()) + exhausted) * 100:.1f}%)"),
               ("hints", f"from {hb} to {ha} ({(1 - ha / hb) * 100:.1f}% resolved)"),
               ("pairing", f"{sum(1 for x in allC if x['round0_equals_B'])}/{len(allC)}")]
    # failure codes before/after
    cb, cc = Counter(c for r in fc("B") for c in r["failure_codes"]), Counter(c for r in fc("C") for c in r["failure_codes"])
    checks += [("variety before/after", f"| {cb['F-VARIETY']} | {cc.get('F-VARIETY', 0)} |"),
               ("prep before/after", f"| {cb['F-PREP']} | {cc.get('F-PREP', 0)} |")]
    # agreement, unsafe, grocery
    agree = [r for r in recs if r["scores"] and r["production_validator"] and r["production_validator"]["passed"] is not None]
    checks.append(("agreement", f"{sum(r['production_validator']['passed'] == r['scores']['plan_valid_independent'] for r in agree)}/{len(agree)} records (99.7%)"))
    checks.append(("unsafe count", "three, all in configurations without validation"))
    assert sum(r["outcome"] == "UNSAFE_DELIVERY" for r in recs) == 3 and not any(
        r["outcome"] == "UNSAFE_DELIVERY" for r in recs if r["config"] == "C")
    # latency / tokens
    def med(c, f): return statistics.median(r["timings"][f] for r in recs if r["config"] == c and r["timings"][f] is not None)
    checks += [(f"latency {c}", f"{c} {med(c, 'cumulative_s'):.2f} s") for c in ("A", "B", "C", "A_self")]
    tokC = statistics.median(r["llm"]["input_tokens"] + r["llm"]["output_tokens"] for r in recs if r["config"] == "C")
    tokA = statistics.median(r["llm"]["input_tokens"] + r["llm"]["output_tokens"] for r in recs if r["config"] == "A")
    checks += [("tokens C", f"{tokC:,.0f}"), ("tokens A", f"{round(tokA):,}")]
    # resources
    started = sum(json.loads((Path(p) / "manifest.json").read_text())["llm_calls_started"] for p in man["merged_from"])
    rows = []
    for p in man["merged_from"]:
        rows += sqlite3.connect(Path(p) / "eval.db").execute("select purpose,input_tokens,output_tokens from llm_calls").fetchall()
    wall = sum((datetime.fromisoformat(json.loads((Path(p) / "manifest.json").read_text())["finished_at"])
                - datetime.fromisoformat(json.loads((Path(p) / "manifest.json").read_text())["started_at"])).total_seconds()
               for p in man["merged_from"])
    checks += [("requests started", f"{started} provider requests were started"),
               ("completed", f"{len(rows)} completed ({sum(r[0] == 'plan' for r in rows)} plan + {sum(r[0] == 'repair' for r in rows)} repair)"),
               ("tokens total", f"{sum(r[1] + r[2] for r in rows):,} ({sum(r[1] for r in rows):,} input, {sum(r[2] for r in rows):,} output)"),
               ("wall time", f"{int(wall // 60)} minutes {round(wall % 60)} seconds"),
               ("observations", f"{len(recs)} of {man['counts']['expected_records']} expected")]

    fails = 0
    for name, s in checks:
        ok = re.sub(r"\s+", " ", s) in flat
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:24} {s}")
    # citations ↔ references
    refs = set(re.findall(r"^([A-Z][a-zA-Z]+), [A-Z]\.", report.split("## References")[1], re.M))
    body = re.sub(r"\s+", " ", report.split("## References")[0])
    cited = set(re.findall(r"([A-Z][a-zA-Z]+) et al\., \d{4}|([A-Z][a-zA-Z]+) et al\. \(\d{4}\)", body))
    cited = {a or b for a, b in cited}
    for name in sorted(refs | cited):
        ok = name in refs and name in cited
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  citation {name:15} {'cited and listed' if ok else ('listed, never cited' if name in refs else 'cited, not listed')}")
    print(f"\n{len(checks)} numeric claims + {len(refs | cited)} citations checked; {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
