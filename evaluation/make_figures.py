"""Figures and final statistics for the Checkpoint 4 report, computed only from saved main-study results.

    app/.venv/bin/python -m evaluation.make_figures [MERGED_RUN_DIR]

Writes docs/figures/fig1..fig7 (.svg), docs/figures/figure_data.json (the table view of every figure) and
docs/figures/final_statistics.json. Standard library only (no plotting dependency). Static report figures:
values are direct-labelled on every mark (contrast relief), and the data table accompanies each figure.
Palette: reference categorical slots 1-4 in fixed order (validated: scripts/validate_palette.js, light mode).
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation import REPO_ROOT, RESULTS_DIR
from evaluation.metrics import wilson

OUT = REPO_ROOT / "docs" / "figures"
CFGS = ["A", "B", "C", "A_self"]
NAMES = {"A": "A · raw LLM", "B": "B · + optimiser", "C": "C · full pipeline", "A_self": "A_self · LLM does arithmetic"}
COLOR = {"A": "#2a78d6", "B": "#eb6834", "C": "#1baf7a", "A_self": "#eda100"}   # fixed order, never cycled
SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#8a8984", "#e6e5e0"
FONT = "font-family='system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif'"


# ----------------------------------------------------------------------------- data

def latest_merged() -> Path:
    runs = sorted((RESULTS_DIR / "live").glob("merged_*_main-study"))
    if not runs:
        raise SystemExit("no merged main-study run found")
    return runs[-1]


def boot_mean_ci(values_by_scenario: dict[str, list[float]], n_boot=10000, seed=492):
    means = [statistics.fmean(v) for v in values_by_scenario.values() if v]
    if len(means) < 2:
        return None
    rng = random.Random(seed)
    b = sorted(statistics.fmean(rng.choice(means) for _ in means) for _ in range(n_boot))
    return [round(b[int(0.025 * n_boot)], 3), round(b[int(0.975 * n_boot) - 1], 3)]


def compute(run: Path) -> dict:
    recs = [json.loads(x) for x in (run / "records.jsonl").read_text().splitlines() if x.strip()]
    summ = json.loads((run / "summary.json").read_text())
    fc = [r for r in recs if r["feasibility"] != "infeasible"]
    out: dict = {"source": str(run.relative_to(REPO_ROOT)), "n_records": len(recs), "configs": {}}
    for c in CFGS:
        rs = [r for r in fc if r["config"] == c]
        k = sum(1 for r in rs if r["task_success"])
        n_itt, n_ok = len(rs), sum(1 for r in rs if r["task_success"] is not None)
        inf = [r for r in recs if r["config"] == c and r["feasibility"] == "infeasible"]
        dev = {}
        for field in ("mean_abs_cal_dev_pct", "mean_abs_prot_dev_g"):
            by_s = defaultdict(list)
            for r in rs:
                v = r["scores"]["nutrition"][field] if r["scores"] else None
                if v is not None:
                    by_s[r["scenario_id"]].append(v)
            vals = [v for vs in by_s.values() for v in vs]
            dev[field] = {"mean": round(statistics.fmean(vals), 3), "n_plans": len(vals),
                          "scenario_bootstrap95": boot_mean_ci(by_s)}
        codes = Counter(code for r in rs for code in r["failure_codes"])
        lat = [r["timings"]["cumulative_s"] for r in recs if r["config"] == c and r["timings"]["cumulative_s"] is not None]
        inc = [r["timings"]["incremental_s"] for r in recs if r["config"] == c and r["timings"]["incremental_s"] is not None]
        tok = [r["llm"]["input_tokens"] + r["llm"]["output_tokens"] for r in recs
               if r["config"] == c and r["llm"]["input_tokens"] is not None]
        out["configs"][c] = {
            "success_itt": {"k": k, "n": n_itt, "rate": round(k / n_itt, 4), "wilson95": wilson(k, n_itt),
                            "denominator": "all feasible + conflicting runs; ERROR counted as failure (primary)"},
            "success_non_error": {"k": k, "n": n_ok, "rate": round(k / n_ok, 4), "wilson95": wilson(k, n_ok),
                                  "denominator": "feasible + conflicting runs excluding ERROR (secondary)"},
            "errors": n_itt - n_ok,
            "impossible_refused": {"k": sum(1 for r in inf if r["outcome"] == "SAFE_FAILURE"), "n": len(inf)},
            "impossible_outcomes": dict(Counter(r["outcome"] for r in inf)),
            "deviation": dev, "failure_codes": dict(codes),
            "latency_s": {"median_cumulative": round(statistics.median(lat), 2),
                          "median_incremental": round(statistics.median(inc), 3)},
            "tokens_per_record": {"median": statistics.median(tok), "mean": round(statistics.fmean(tok))},
            "outcomes": dict(Counter(r["outcome"] for r in recs if r["config"] == c)),
        }
    out["paired"] = summ["paired"]
    cr = [r["repair"] for r in recs if r["config"] == "C" and r["repair"]]
    rescued = [x for x in cr if x["reached_gate"] and x["rounds"] > 0]
    out["repair"] = {
        "runs": len(cr), "passed_without_repair": sum(1 for x in cr if x["reached_gate"] and x["rounds"] == 0),
        "rescued": len(rescued), "rescued_by_rounds": dict(sorted(Counter(x["rounds"] for x in rescued).items())),
        "exhausted": sum(1 for x in cr if x["state_error"] == "plan_failed_validation"),
        "exhausted_feasible_or_conflicting": sum(
            1 for r in recs if r["config"] == "C" and r["repair"] and r["repair"]["state_error"] == "plan_failed_validation"
            and r["feasibility"] != "infeasible"),
        "error_during_repair": sum(1 for x in cr if x["state_error"] in ("llm_quota_exceeded", "llm_bad_output", "llm_too_large")),
        "hints_before": sum(x["hints_before"] or 0 for x in cr), "hints_after": sum(x["hints_after"] or 0 for x in cr),
        "round0_equals_B": dict(Counter(str(x["round0_equals_B"]) for x in cr)),
    }
    out["verdict_agreement"] = {
        "agree": sum(1 for r in recs if r["scores"] and r["production_validator"]
                     and r["production_validator"]["passed"] is not None
                     and r["scores"]["plan_valid_independent"] is not None
                     and r["production_validator"]["passed"] == r["scores"]["plan_valid_independent"]),
        "n": sum(1 for r in recs if r["scores"] and r["production_validator"]
                 and r["production_validator"]["passed"] is not None
                 and r["scores"]["plan_valid_independent"] is not None)}
    out["lexicon_disagreements"] = sum(len(r["scores"]["lexicon_agreement"]["disagreements"]) for r in recs if r["scores"])
    out["observed_models"] = sorted({m for r in recs for m in r["model"]["observed"]})
    return out


# ----------------------------------------------------------------------------- svg helpers

def svg(w, h, body, title):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w} {h}' width='{w}' height='{h}' role='img' "
            f"aria-label='{escape(title)}' {FONT}>\n<title>{escape(title)}</title>\n"
            f"<rect width='{w}' height='{h}' fill='{SURFACE}'/>\n{body}\n</svg>\n")


def text(x, y, s, size=13, color=INK, anchor="start", weight=400):
    # Surface-coloured halo so grid/reference lines never cut through a label.
    return (f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' fill='{color}' text-anchor='{anchor}' "
            f"font-weight='{weight}' paint-order='stroke' stroke='{SURFACE}' stroke-width='3' "
            f"stroke-linejoin='round'>{escape(str(s))}</text>")


def hbar(x0, y, length, h, color):
    """Horizontal bar anchored at the baseline (square) with a 4px-rounded data end."""
    if length <= 0:
        return f"<line x1='{x0}' y1='{y}' x2='{x0}' y2='{y + h}' stroke='{color}' stroke-width='2'/>"
    r = min(4, length, h / 2)
    x1 = x0 + length
    return (f"<path d='M{x0:.1f},{y:.1f} H{x1 - r:.1f} Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f} V{y + h - r:.1f} "
            f"Q{x1:.1f},{y + h:.1f} {x1 - r:.1f},{y + h:.1f} H{x0:.1f} Z' fill='{color}'/>")


def whisker(xa, xb, yc, color=INK):
    return (f"<line x1='{xa:.1f}' y1='{yc:.1f}' x2='{xb:.1f}' y2='{yc:.1f}' stroke='{color}' stroke-width='1.5'/>"
            f"<line x1='{xa:.1f}' y1='{yc - 5:.1f}' x2='{xa:.1f}' y2='{yc + 5:.1f}' stroke='{color}' stroke-width='1.5'/>"
            f"<line x1='{xb:.1f}' y1='{yc - 5:.1f}' x2='{xb:.1f}' y2='{yc + 5:.1f}' stroke='{color}' stroke-width='1.5'/>")


def axis(x0, x1, ytop, ybot, vmax, ticks, fmt):
    parts = []
    for t in ticks:
        x = x0 + (x1 - x0) * t / vmax
        parts.append(f"<line x1='{x:.1f}' y1='{ytop}' x2='{x:.1f}' y2='{ybot}' stroke='{GRID}' stroke-width='1'/>")
        parts.append(text(x, ybot + 16, fmt(t), 11, MUTED, "middle"))
    return "".join(parts)


def bar_panel(x0, y0, width, title, rows, vmax, ticks, fmt, note=None, ref=None):
    """rows: (cfg, value, label, ci_or_None). One horizontal bar per configuration, labelled directly."""
    label_w, plot_x0 = 170, x0 + 170
    plot_x1 = x0 + width - 170   # room for the direct label after the longest bar/whisker
    body = [text(x0, y0, title, 13, INK, weight=600)]
    if note:
        body.append(text(x0, y0 + 17, note, 11, INK2))
    top = y0 + 30
    bh, gap = 22, 14
    ybot = top + len(rows) * (bh + gap)
    body.append(axis(plot_x0, plot_x1, top - 4, ybot, vmax, ticks, fmt))
    if ref is not None:
        xr = plot_x0 + (plot_x1 - plot_x0) * ref[0] / vmax
        body.append(f"<line x1='{xr:.1f}' y1='{top - 6}' x2='{xr:.1f}' y2='{ybot}' stroke='{INK2}' stroke-width='1.5' stroke-dasharray='4 3'/>")
    for i, (c, v, lab, ci) in enumerate(rows):
        y = top + i * (bh + gap)
        body.append(text(x0, y + bh / 2 + 4, NAMES[c], 12, INK))
        L = (plot_x1 - plot_x0) * min(v, vmax) / vmax
        body.append(hbar(plot_x0, y, L, bh, COLOR[c]))
        end = plot_x0 + L
        if ci:
            xa = plot_x0 + (plot_x1 - plot_x0) * ci[0] / vmax
            xb = plot_x0 + (plot_x1 - plot_x0) * min(ci[1], vmax) / vmax
            body.append(whisker(xa, xb, y + bh / 2))
            end = max(end, xb)
        body.append(text(end + 6, y + bh / 2 + 4, lab, 12, INK))
    return "\n".join(body), ybot + 24


# ----------------------------------------------------------------------------- figures

def fig1(d):
    W = 900
    a_rows = [(c, d["configs"][c]["success_itt"]["k"] / d["configs"][c]["success_itt"]["n"] * 100,
               f"{d['configs'][c]['success_itt']['k']}/{d['configs'][c]['success_itt']['n']} "
               f"({d['configs'][c]['success_itt']['k'] / d['configs'][c]['success_itt']['n'] * 100:.1f}%)",
               [x * 100 for x in d["configs"][c]["success_itt"]["wilson95"]]) for c in CFGS]
    p1, h1 = bar_panel(20, 56, W - 40, "a. Task success on feasible + conflicting requests (intention-to-treat)", a_rows,
                       100, [0, 25, 50, 75, 100], lambda t: f"{t}%",
                       note="n = 81 runs per configuration (27 scenarios × 3 repetitions); errors count as failures; whiskers = Wilson 95% CI")
    b_rows = [(c, d["configs"][c]["impossible_refused"]["k"] / d["configs"][c]["impossible_refused"]["n"] * 100,
               f"{d['configs'][c]['impossible_refused']['k']}/{d['configs'][c]['impossible_refused']['n']} refused", None) for c in CFGS]
    p2, h2 = bar_panel(20, h1 + 26, W - 40, "b. Impossible requests ended in a visible failure (SAFE_FAILURE)", b_rows,
                       100, [0, 25, 50, 75, 100], lambda t: f"{t}%",
                       note="n = 9 runs per configuration (3 infeasible-by-design scenarios × 3 repetitions)")
    head = text(20, 28, "Figure 1. Task success by configuration", 16, INK, weight=700)
    return svg(W, h2 + 10, head + p1 + p2, "Figure 1. Task success by configuration")


def fig2(d):
    W = 900
    rows_c, rows_p = [], []
    for c in CFGS:
        dc, dp = d["configs"][c]["deviation"]["mean_abs_cal_dev_pct"], d["configs"][c]["deviation"]["mean_abs_prot_dev_g"]
        rows_c.append((c, dc["mean"], f"{dc['mean']:.2f}%", dc["scenario_bootstrap95"]))
        rows_p.append((c, dp["mean"], f"{dp['mean']:.2f} g", dp["scenario_bootstrap95"]))
    p1, h1 = bar_panel(20, 56, W - 40, "a. Mean absolute calorie deviation from the daily target", rows_c, 40,
                       [0, 10, 20, 30, 40], lambda t: f"{t}%",
                       note="81 plans per configuration; whiskers = scenario-cluster bootstrap 95% CI of the mean; dashed line = ±5% tolerance",
                       ref=(5, "±5% tolerance"))
    p2, h2 = bar_panel(20, h1 + 26, W - 40, "b. Mean absolute protein deviation from the daily target", rows_p, 50,
                       [0, 10, 20, 30, 40, 50], lambda t: f"{t} g",
                       note="Same plans; dashed line = ±10 g tolerance", ref=(10, "±10 g tolerance"))
    head = text(20, 28, "Figure 2. Nutrition accuracy (independent recomputation from USDA data)", 16, INK, weight=700)
    return svg(W, h2 + 10, head + p1 + p2, "Figure 2. Calorie and protein deviation by configuration")


def forest_panel(x0, y0, width, title, rows, lo, hi, ticks, unit):
    label_w = 250
    px0, px1 = x0 + label_w, x0 + width - 190   # right column reserved for the value + CI text
    sx = lambda v: px0 + (px1 - px0) * (v - lo) / (hi - lo)  # noqa: E731
    body = [text(x0, y0, title, 13, INK, weight=600)]
    top, step = y0 + 22, 34
    ybot = top + len(rows) * step
    for t in ticks:
        body.append(f"<line x1='{sx(t):.1f}' y1='{top - 4}' x2='{sx(t):.1f}' y2='{ybot}' stroke='{GRID}'/>")
        body.append(text(sx(t), ybot + 15, f"{t:+g}{unit}" if t else f"0{unit}", 11, MUTED, "middle"))
    body.append(f"<line x1='{sx(0):.1f}' y1='{top - 6}' x2='{sx(0):.1f}' y2='{ybot}' stroke='{INK2}' stroke-width='1.5' stroke-dasharray='4 3'/>")
    for i, (lab, m, ci) in enumerate(rows):
        yc = top + i * step + 12
        body.append(text(x0, yc + 4, lab, 12, INK))
        if ci:
            body.append(whisker(sx(ci[0]), sx(ci[1]), yc))
        body.append(f"<circle cx='{sx(m):.1f}' cy='{yc:.1f}' r='5' fill='{INK}' stroke='{SURFACE}' stroke-width='2'/>")
        z = lambda v: 0.0 if abs(v) < 0.005 else v  # noqa: E731  (no "-0.00")
        ci_txt = f" [{z(ci[0]):+.2f}, {z(ci[1]):+.2f}]" if ci else ""
        body.append(text(x0 + width, yc + 4, f"{z(m):+.2f}{unit}{ci_txt}", 11.5, INK, "end"))
    return "\n".join(body), ybot + 26


def fig3(d):
    P = d["paired"]

    def get(pair, field, flip=False, scale=1.0):
        v = P[pair]
        if field == "success":
            m, ci = v["success_scenario_level"]["mean_diff"], v["success_scenario_level"]["bootstrap95"]
        else:
            m, ci = v[field]["mean_diff"], v[field]["bootstrap95"]
        if flip:
            m, ci = -m, ([-ci[1], -ci[0]] if ci else None)
        return round(m * scale, 2), ([round(ci[0] * scale, 2), round(ci[1] * scale, 2)] if ci else None)

    comps = [("A → B  (add optimiser)", "A_vs_B", False), ("B → C  (add validation + repair)", "B_vs_C", False),
             ("A → C  (both layers)", "A_vs_C", False), ("A → A_self  (LLM told to do arithmetic)", "A_self_vs_A", True)]
    W = 900
    rows_s = [(lab, *get(p, "success", f, 100)) for lab, p, f in comps]
    rows_c = [(lab, *get(p, "mean_abs_cal_dev_pct", f)) for lab, p, f in comps]
    rows_p = [(lab, *get(p, "mean_abs_prot_dev_g", f)) for lab, p, f in comps]
    p1, h1 = forest_panel(20, 70, W - 40, "a. Change in task success (percentage points; higher is better)", rows_s, -20, 100,
                          [-20, 0, 20, 40, 60, 80, 100], " pp")
    p2, h2 = forest_panel(20, h1 + 12, W - 40, "b. Change in mean |calorie deviation| (points; lower is better)", rows_c, -20, 30,
                          [-20, -10, 0, 10, 20, 30], "")
    p3, h3 = forest_panel(20, h2 + 12, W - 40, "c. Change in mean |protein deviation| (g; lower is better)", rows_p, -40, 30,
                          [-40, -20, 0, 20], " g")
    head = (text(20, 28, "Figure 3. Ablation effects with 95% confidence intervals", 16, INK, weight=700)
            + text(20, 47, "Paired by scenario (n = 27 feasible + conflicting scenarios, repetitions averaged); "
                   "whiskers = scenario-cluster bootstrap 95% CI", 11, INK2))
    return svg(W, h3 + 6, head + p1 + p2 + p3, "Figure 3. Ablation effects with confidence intervals")


def fig4(d):
    W = 900
    rl = [(c, d["configs"][c]["latency_s"]["median_cumulative"], f"{d['configs'][c]['latency_s']['median_cumulative']:.2f} s", None) for c in CFGS]
    rt = [(c, d["configs"][c]["tokens_per_record"]["median"], f"{d['configs'][c]['tokens_per_record']['median']:,.0f} tokens", None) for c in CFGS]
    p1, h1 = bar_panel(20, 56, W - 40, "a. Median end-to-end latency per plan (cumulative)", rl, 15, [0, 5, 10, 15],
                       lambda t: f"{t} s", note="90 runs per configuration; includes the shared planner call (B and C reuse A's plan)")
    p2, h2 = bar_panel(20, h1 + 26, W - 40, "b. Median model tokens per plan (input + output)", rt, 10000,
                       [0, 2500, 5000, 7500, 10000], lambda t: f"{t:,}", note="C adds repair calls; B adds no model calls")
    head = text(20, 28, "Figure 4. Cost of reliability: latency and tokens", 16, INK, weight=700)
    return svg(W, h2 + 10, head + p1 + p2, "Figure 4. Latency and token consumption by configuration")


def fig5(d):
    W, codes = 900, ["F-CAL", "F-PROT", "F-VARIETY", "F-PREP", "F-EQUIPMENT", "F-RESTRICTION"]
    names = {"F-CAL": "Calories outside ±5%", "F-PROT": "Protein outside ±10 g", "F-VARIETY": "Meal repeated > 2×",
             "F-PREP": "Prep time over limit", "F-EQUIPMENT": "Unavailable equipment", "F-RESTRICTION": "Diet restriction violated"}
    before, after = d["configs"]["B"]["failure_codes"], d["configs"]["C"]["failure_codes"]
    px0, px1, vmax = 230, W - 80, 81
    top, bh, inner, group = 92, 16, 2, 50
    body = [text(20, 28, "Figure 5. Constraint violations before and after validation + repair", 16, INK, weight=700),
            text(20, 47, "Counts out of 81 feasible + conflicting runs. Before repair = configuration B, which is "
                 "identical to C's round-0 plan in all 90 runs.", 11, INK2)]
    for lab, c, x in (("Before repair (B)", "B", 20), ("After repair (C)", "C", 200)):
        body.append(f"<rect x='{x}' y='60' width='12' height='12' rx='2' fill='{COLOR[c]}'/>")
        body.append(text(x + 18, 70, lab, 12, INK))
    ybot = top + len(codes) * group
    for t in (0, 20, 40, 60, 80):
        x = px0 + (px1 - px0) * t / vmax
        body.append(f"<line x1='{x:.1f}' y1='{top - 4}' x2='{x:.1f}' y2='{ybot}' stroke='{GRID}'/>")
        body.append(text(x, ybot + 16, str(t), 11, MUTED, "middle"))
    for i, code in enumerate(codes):
        y = top + i * group
        body.append(text(20, y + bh + 4, names[code], 12, INK))
        for j, (c, src) in enumerate((("B", before), ("C", after))):
            v = src.get(code, 0)
            yy = y + j * (bh + inner)
            L = (px1 - px0) * v / vmax
            body.append(hbar(px0, yy, L, bh, COLOR[c]))
            body.append(text(px0 + L + 6, yy + bh - 3, str(v), 12, INK))
    return svg(W, ybot + 30, "\n".join(body), "Figure 5. Error categories before and after repair")


def fig6(d):
    W = 900
    body = [text(20, 28, "Figure 6. Handling of infeasible-by-design requests", 16, INK, weight=700),
            text(20, 47, "Each square = one run (3 infeasible scenarios × 3 repetitions). Filled = plan withheld "
                 "(SAFE_FAILURE); hollow = a plan was delivered anyway.", 11, INK2)]
    top, cell, gap = 72, 26, 6
    for i, c in enumerate(CFGS):
        y = top + i * (cell + 16)
        inf = d["configs"][c]["impossible_refused"]
        body.append(text(20, y + cell / 2 + 4, NAMES[c], 12, INK))
        for k in range(inf["n"]):
            x = 250 + k * (cell + gap)
            if k < inf["k"]:
                body.append(f"<rect x='{x}' y='{y}' width='{cell}' height='{cell}' rx='4' fill='{INK}'/>")
            else:
                body.append(f"<rect x='{x + 1}' y='{y + 1}' width='{cell - 2}' height='{cell - 2}' rx='4' fill='{SURFACE}' "
                            f"stroke='{INK2}' stroke-width='2'/>")
        body.append(text(250 + 9 * (cell + gap) + 12, y + cell / 2 + 4,
                         f"{inf['k']}/{inf['n']} withheld · {inf['n'] - inf['k']}/{inf['n']} delivered", 12, INK))
    return svg(W, top + 4 * (cell + 16) + 10, "\n".join(body), "Figure 6. Impossible-request handling")


def fig7(_d):
    W, H = 1000, 470
    b = [text(20, 28, "Figure 7. System pipeline and evaluation workflow", 16, INK, weight=700),
         text(20, 52, "MealCart pipeline (production code, unmodified)", 13, INK, weight=600)]

    def box(x, y, w, h, label, sub="", dashed=False):
        dash = " stroke-dasharray='5 4'" if dashed else ""
        s = f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='6' fill='{SURFACE}' stroke='{INK2}' stroke-width='1.5'{dash}/>"
        s += text(x + w / 2, y + (h / 2 + 4 if not sub else h / 2 - 2), label, 12, INK, "middle", 600)
        if sub:
            s += text(x + w / 2, y + h / 2 + 13, sub, 10.5, INK2, "middle")
        return s

    def arrow(x1, y1, x2, y2):
        return (f"<line x1='{x1}' y1='{y1}' x2='{x2 - 6}' y2='{y2}' stroke='{INK2}' stroke-width='1.5'/>"
                f"<path d='M{x2},{y2} l-7,-4 v8 z' fill='{INK2}'/>")

    nodes = [("intake", "conflicts, warnings"), ("plan", "LLM"), ("solve", "SciPy portions"), ("validate", "USDA + rules"),
             ("consolidate", "grocery list"), ("approve", "human gate")]
    x, y, w, h, g = 20, 70, 118, 50, 22
    xs = []
    for i, (n, s) in enumerate(nodes):
        xx = x + i * (w + g)
        xs.append(xx)
        b.append(box(xx, y, w, h, n, s))
        if i:
            b.append(arrow(xx - g, y + h / 2, xx, y + h / 2))
    xshop = x + 6 * (w + g)
    b.append(arrow(xshop - g, y + h / 2, xshop, y + h / 2))
    b.append(box(xshop, y, 110, h, "shop", "not evaluated", dashed=True))
    rx = xs[3]
    b.append(box(rx, y + 78, w, 36, "repair (LLM)", ""))
    b.append(f"<path d='M{rx + 35},{y + h} V{y + 78}' stroke='{INK2}' stroke-width='1.5' fill='none'/>"
             f"<path d='M{rx + 35},{y + 78} l-4,-7 h8 z' fill='{INK2}'/>")
    b.append(f"<path d='M{rx + 83},{y + 78} V{y + h + 6}' stroke='{INK2}' stroke-width='1.5' fill='none'/>"
             f"<path d='M{rx + 83},{y + h} l-4,7 h8 z' fill='{INK2}'/>")
    b.append(text(rx + w + 6, y + 100, "≤ 3 rounds, then visible failure", 10.5, INK2))

    def bracket(x1, x2, yy, c, label):
        return (f"<path d='M{x1},{yy - 8} V{yy} H{x2} V{yy - 8}' stroke='{COLOR[c]}' stroke-width='3' fill='none'/>"
                + text(x1, yy + 16, label, 11.5, INK, weight=600))
    b.append(bracket(xs[1], xs[1] + w, 214, "A", "A: plan only"))
    b.append(bracket(xs[1], xs[2] + w, 248, "B", "B: plan + optimiser (+ cooking-time floors)"))
    b.append(bracket(xs[0], xs[5] + w, 282, "C", "C: full pipeline up to the approval gate"))

    b.append(text(20, 330, "Evaluation workflow (per scenario × repetition)", 13, INK, weight=600))
    ex, ey, ew, eh, eg = 20, 344, 138, 52, 22
    steps = [("MealSpec", "30 scenarios × 3 reps"), ("shared plan P0", "1 LLM call"), ("A · B · C", "P0 replayed"),
             ("independent scorer", "frozen USDA snapshot"), ("records.jsonl", "+ production verdict"),
             ("merge + stats", "scenario-level tests")]
    for i, (n, s) in enumerate(steps):
        xx = ex + i * (ew + eg)
        b.append(box(xx, ey, ew, eh, n, s))
        if i:
            b.append(arrow(xx - eg, ey + eh / 2, xx, ey + eh / 2))
    b.append(box(ex + (ew + eg), ey + 70, ew, 40, "A_self", "separate LLM call"))
    b.append(f"<path d='M{ex + (ew + eg) + ew},{ey + 90} H{ex + 3 * (ew + eg) + 40} V{ey + eh + 6}' stroke='{INK2}' stroke-width='1.5' fill='none'/>"
             f"<path d='M{ex + 3 * (ew + eg) + 40},{ey + eh} l-4,7 h8 z' fill='{INK2}'/>")
    return svg(W, H, "\n".join(b), "Figure 7. System pipeline and evaluation workflow")


def main(argv=None) -> None:
    run = Path(argv[0]).resolve() if argv else latest_merged()
    d = compute(run)
    OUT.mkdir(parents=True, exist_ok=True)
    figs = {"fig1_task_success.svg": fig1, "fig2_nutrition_deviation.svg": fig2, "fig3_ablation_effects.svg": fig3,
            "fig4_latency_tokens.svg": fig4, "fig5_error_categories.svg": fig5, "fig6_impossible_requests.svg": fig6,
            "fig7_architecture_workflow.svg": fig7}
    for name, fn in figs.items():
        (OUT / name).write_text(fn(d))
    (OUT / "final_statistics.json").write_text(json.dumps(d, indent=2, default=str))
    table = {
        "fig1": {c: {"itt": d["configs"][c]["success_itt"], "impossible": d["configs"][c]["impossible_refused"]} for c in CFGS},
        "fig2": {c: d["configs"][c]["deviation"] for c in CFGS},
        "fig3": {k: d["paired"][k] for k in ("A_vs_B", "B_vs_C", "A_vs_C", "A_self_vs_A")},
        "fig4": {c: {"latency_s": d["configs"][c]["latency_s"], "tokens": d["configs"][c]["tokens_per_record"]} for c in CFGS},
        "fig5": {"before_B": d["configs"]["B"]["failure_codes"], "after_C": d["configs"]["C"]["failure_codes"]},
        "fig6": {c: d["configs"][c]["impossible_outcomes"] for c in CFGS},
        "source": d["source"],
    }
    (OUT / "figure_data.json").write_text(json.dumps(table, indent=2, default=str))
    print(f"wrote {len(figs)} figures + figure_data.json + final_statistics.json to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
