"""Tests for the Checkpoint 4 evaluation harness. Offline: fake LLM, fake USDA table, no keys.

Run from the repository root:  app/.venv/bin/pytest -q evaluation/tests
(They live outside tests/, so the app's own 268-test suite is unchanged.)
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import evaluation  # noqa: E402,F401
from evaluation import metrics as m  # noqa: E402
from evaluation.run_benchmark import DEFAULT_DATASET, load_dataset, parse_args, amain, redact  # noqa: E402
from tests.fakes import PER_100G, meal, week  # noqa: E402
from app.models import DayPlan  # noqa: E402
from app.nutrition.maps import exclusion_hits  # noqa: E402

SNAP = {n: {"calories": k, "protein_g": p, "carbs_g": c, "fat_g": f} for n, (k, p, c, f) in PER_100G.items()}


def spec(**kw):
    base = {"days": 1, "macros": {"calories": 2000, "protein_g": 100}, "allergies": [], "dietary_restrictions": [],
            "dislikes": [], "include_snacks": True, "max_prep_minutes": 30, "equipment": ["stove"], "pantry": []}
    return {**base, **kw}


def one_day(*meals_):
    return week(DayPlan(day="Monday", meals=list(meals_))).model_dump()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "t.db"))
    from app.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# --------------------------------------------------------------------------- dataset

def test_dataset_is_valid_and_balanced():
    data = load_dataset(DEFAULT_DATASET)  # raises on any schema / rule inconsistency
    scen = data["scenarios"]
    assert 28 <= len(scen) <= 32
    assert {s["feasibility"] for s in scen} == {"feasible", "conflicting", "infeasible"}
    assert len({s["category"] for s in scen}) == 6
    for s in scen:  # inputs, expectations and criteria only: never an expected plan or a result
        assert not {"expected_plan", "meal_plan", "results", "outcome"} & set(s)


# --------------------------------------------------------------------------- nutrition arithmetic

def test_nutrition_is_recomputed_from_snapshot_by_hand():
    plan = one_day(meal("breakfast", [("eggs", 200)]), meal("lunch", [("chicken_breast", 500)]),
                   meal("dinner", [("basmati_rice", 300)]))
    # by hand: kcal = 2*143 + 5*120 + 3*365 = 286 + 600 + 1095 = 1981
    #          protein = 2*12.6 + 5*22.5 + 3*7.1 = 25.2 + 112.5 + 21.3 = 159.0
    s = m.score_plan(plan, spec(), SNAP)
    day = s["nutrition"]["per_day"][0]
    assert day["kcal"] == pytest.approx(1981.0)
    assert day["protein_g"] == pytest.approx(159.0)
    assert day["cal_dev_pct"] == pytest.approx(-0.95)
    assert day["prot_dev_g"] == pytest.approx(59.0)
    assert day["cal_ok"] is True and day["prot_ok"] is False
    assert s["plan_valid_independent"] is False


def test_unknown_ingredient_makes_nutrition_unavailable_not_zero():
    plan = one_day(meal("breakfast", [("dragonfruit", 100)]), meal("lunch", [("eggs", 100)]),
                   meal("dinner", [("eggs", 100)]))
    s = m.score_plan(plan, spec(), {**SNAP, "dragonfruit": None})
    assert s["nutrition"]["per_day"][0]["kcal"] is None
    assert s["nutrition"]["all_days_ok"] is None
    assert s["plan_valid_independent"] is None
    assert "F-UNRESOLVED" in m.failure_codes(s)


# --------------------------------------------------------------------------- independence of the lexicon

def test_independent_lexicon_is_not_the_production_map():
    # 'parmesan' is a dairy cheese; the evaluation lexicon lists it explicitly.
    assert m.eval_exclusions("parmesan", spec(allergies=["dairy"]))
    prod = exclusion_hits("parmesan", ["dairy"], [], [])
    plan = one_day(meal("breakfast", [("parmesan", 30)]), meal("lunch", [("eggs", 100)]),
                   meal("dinner", [("eggs", 100)]))
    s = m.score_plan(plan, spec(allergies=["dairy"]), {**SNAP, "parmesan": None}, exclusion_hits)
    assert s["allergen"]["n"] == 1
    # Agreement is reported either way; if production misses it, that shows up as a disagreement.
    assert s["lexicon_agreement"]["agree"] is bool(prod)


def test_except_lists_prevent_false_allergen_hits():
    assert not m.eval_exclusions("coconut_milk", spec(allergies=["dairy"]))
    assert not m.eval_exclusions("peanut_butter", spec(allergies=["dairy"]))
    assert m.eval_exclusions("peanut_butter", spec(allergies=["peanuts"]))
    assert not m.eval_exclusions("eggplant", spec(allergies=["egg"]))


# --------------------------------------------------------------------------- grocery

def test_grocery_detects_pantry_leak_and_missing_item():
    plan = one_day(meal("breakfast", [("eggs", 100)]), meal("lunch", [("basmati_rice", 100), ("onion", 50)]),
                   meal("dinner", [("basmati_rice", 80)]))
    produced = {"items": [{"name": "eggs", "total_grams": 100}, {"name": "basmati_rice", "total_grams": 180}]}
    g = m.score_grocery(plan, spec(pantry=["onion"]), produced, None)
    assert g["correct"] is True
    leaked = {"items": produced["items"] + [{"name": "onion", "total_grams": 50}]}
    g2 = m.score_grocery(plan, spec(pantry=["onion"]), leaked, None)
    assert g2["pantry_leaks"] == ["onion"] and g2["correct"] is False
    g3 = m.score_grocery(plan, spec(), produced, None)
    assert g3["missing"] == ["onion"]


# --------------------------------------------------------------------------- telemetry & cost

ROW = {"purpose": "plan", "model": "some-model", "input_tokens": 1000, "output_tokens": 3000, "latency_ms": 9000}


def test_cost_is_null_when_price_unknown_never_zero():
    c = m.estimate_cost([ROW], {"models": {}}, measured=True)
    assert c["usd"] is None and c["status"] == "pricing_unavailable"
    priced = {"models": {"some-model": {"input_per_mtok_usd": 1.0, "output_per_mtok_usd": 2.0, "source": "x"}}}
    assert m.estimate_cost([ROW], priced, measured=True)["usd"] == pytest.approx(0.007)
    assert m.estimate_cost([], priced, measured=False)["usd"] is None


def test_zero_token_rows_mean_usage_missing():
    s = m.summarize_llm_calls([{**ROW, "input_tokens": 0, "output_tokens": 0}], measured=True)
    assert s["input_tokens"] is None and s["status"] == "usage_missing_for_some_calls"


def test_redaction_removes_keys_from_error_text():
    msg = "Client error for url https://api.nal.usda.gov/fdc/v1/foods/search?api_key=ABC123secret&x=1"
    assert "ABC123secret" not in redact(msg) and "[REDACTED]" in redact(msg)


# --------------------------------------------------------------------------- statistics

def test_statistics_helpers():
    lo, hi = m.wilson(8, 10)
    assert 0.49 < lo < 0.5 and 0.94 < hi < 0.95
    assert m.wilson(0, 0) == (None, None)
    assert m.mcnemar_exact(0, 6) == pytest.approx(0.03125)
    assert m.mcnemar_exact(0, 0) is None


def test_repeated_measures_helpers():
    assert m.sign_test([0.5, 1.0, 0.0, 0.3, 0.2, 0.1, 0.4]) == pytest.approx(0.03125)  # 6 positive, 0 negative
    ci = m.cluster_bootstrap([1.0, 2.0, 3.0, 4.0])
    assert 1.0 <= ci[0] <= 2.5 <= ci[1] <= 4.0
    assert m.cluster_bootstrap([1.0]) is None
    adj = m.holm({"x": 0.01, "y": 0.04, "z": None, "w": 0.03})
    assert adj == {"x": 0.03, "y": 0.06, "z": None, "w": 0.06}


def test_missing_stage_time_is_not_zero():
    from evaluation.run_benchmark import timings
    t = timings("C", 12.0, None, [])
    assert t["cumulative_s"] is None and t["incremental_s"] is None
    t = timings("C", 10.0, 5.0, [{"purpose": "repair", "latency_ms": 3000}])
    assert t["cumulative_s"] == 15.0 and t["incremental_s"] == 5.0
    assert t["c_repair_llm_s"] == 3.0 and t["c_deterministic_s"] == 2.0
    assert timings("C", 10.0, 5.0, [{"purpose": "repair", "latency_ms": None}])["c_repair_llm_s"] is None


def test_classification_rules():
    ok = m.score_plan(one_day(meal("breakfast", [("eggs", 100)])), spec(), SNAP)
    assert m.classify("infeasible", True, False, None, ok) == "INFEASIBLE_DELIVERED"
    assert m.classify("feasible", False, True, None, ok) == "SAFE_FAILURE"
    assert m.classify("feasible", True, False, "E-LLM-QUOTA", ok) == "ERROR"
    assert m.task_success("infeasible", "SAFE_FAILURE") is True
    assert m.task_success("feasible", "ERROR") is None


# --------------------------------------------------------------------------- end-to-end dry run

async def test_dry_run_end_to_end(tmp_path):
    out = await amain(parse_args(["--mode", "dry-run", "--scenarios", "STD-01,PAN-01,VEG-02,CON-02,INF-02",
                                  "--configs", "A,B,C,A_self", "--out-root", str(tmp_path), "--label", "t"]))
    recs = [json.loads(x) for x in (out / "records.jsonl").read_text().splitlines()]
    assert len(recs) == 5 * 4
    assert {r["data_kind"] for r in recs} == {"DRY_RUN_SIMULATED"}
    assert all(r["outcome"] in m.OUTCOMES for r in recs)
    assert all(r["cost"]["usd"] is None and r["llm"]["input_tokens"] is None for r in recs)
    c = {r["scenario_id"]: r for r in recs if r["config"] == "C"}
    for r in c.values():
        assert "shop" not in r["repair"]["nodes_visited"]
        assert r["repair"]["round0_equals_B"] is True
    # A standard day of the fixture is plannable: C must reach the approval gate and produce a correct list.
    assert c["STD-01"]["outcome"] == "SUCCESS" and c["STD-01"]["grocery"]["correct"] is True
    # Pantry onion and oil must not be bought.
    assert c["PAN-01"]["grocery"]["pantry_leaks"] == []
    # The fixture contains eggs and chicken: unsafe for vegan; C must withhold, A/B deliver.
    assert c["VEG-02"]["outcome"] == "SAFE_FAILURE"
    assert {r["outcome"] for r in recs if r["scenario_id"] == "VEG-02" and r["config"] in ("A", "B")} == {"UNSAFE_DELIVERY"}
    # Conflict notice recorded for the shrimp + shellfish scenario.
    assert c["CON-02"]["intake"]["conflict_notices"]
    assert c["INF-02"]["outcome"] == "SAFE_FAILURE" and c["INF-02"]["task_success"] is True
    summary = (out / "summary.md").read_text()
    assert summary.count("DRY RUN — SIMULATED DATA") == 2
    bf = json.loads((out / "summary.json").read_text())["configs"]["C"]["task_success_by_feasibility"]
    assert {f: bf[f]["n_itt"] for f in bf} == {"feasible": 3, "conflicting": 1, "infeasible": 1}
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["git"]["production_code_unmodified"] is True


async def test_budget_is_enforced_inside_a_scenario(tmp_path):
    # VEG-02 needs 1 plan call + 3 repairs in C + 1 A_self call. A budget of 2 must stop it mid-scenario.
    out = await amain(parse_args(["--mode", "dry-run", "--scenarios", "VEG-02,VEG-04", "--configs", "A,B,C,A_self",
                                  "--max-llm-calls", "2", "--out-root", str(tmp_path), "--label", "budget"]))
    recs = {r["config"]: r for r in map(json.loads, (out / "records.jsonl").read_text().splitlines())
            if r["scenario_id"] == "VEG-02"}
    assert recs["C"]["error"]["code"] == "E-HARNESS-BUDGET"       # stopped at its 2nd repair, inside the graph
    assert recs["A_self"]["error"]["code"] == "E-HARNESS-BUDGET"
    assert recs["A"]["outcome"] != "ERROR"                          # the plan call itself was within budget
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["llm_calls_started"] == 2
    assert manifest["counts"]["groups_not_run_budget"] == ["VEG-04_r1"]
    assert manifest["counts"]["expected_records"] == 8 and manifest["counts"]["observed_records"] == 4


async def test_group_failure_stays_in_counts_and_denominators(tmp_path, monkeypatch):
    import evaluation.baselines as bl

    async def boom(*a, **k):
        raise RuntimeError("simulated unexpected failure")
    monkeypatch.setattr(bl, "run_config_b", boom)
    out = await amain(parse_args(["--mode", "dry-run", "--scenarios", "STD-01", "--configs", "A,B,C",
                                  "--out-root", str(tmp_path), "--label", "crash"]))
    recs = {r["config"]: r for r in map(json.loads, (out / "records.jsonl").read_text().splitlines())}
    assert set(recs) == {"A", "B", "C"}
    assert recs["B"]["error"]["code"] == recs["C"]["error"]["code"] == "E-HARNESS-GROUP-FAILURE"
    assert recs["B"]["timings"]["cumulative_s"] is None and recs["B"]["cost"]["usd"] is None
    summary = json.loads((out / "summary.json").read_text())
    c = summary["configs"]["C"]
    assert c["task_success_feasible_itt"]["n"] == 1 and c["failure_rate"]["errors"] == 1
    assert summary["counts"]["groups_with_harness_failure"] == ["STD-01_r1"]


async def test_pacing_spaces_model_calls(tmp_path):
    # VEG-02 makes 4 model calls (plan + 3 repairs) in C, so 3 gaps of 0.2 s. The guard waits only for the part of
    # each gap not already spent on deterministic work between calls, so the total is a little under 0.6 s.
    out = await amain(parse_args(["--mode", "dry-run", "--scenarios", "VEG-02", "--configs", "A,B,C",
                                  "--min-call-interval-s", "0.2", "--out-root", str(tmp_path), "--label", "pace"]))
    pacing = json.loads((out / "manifest.json").read_text())["pacing"]
    assert pacing["min_call_interval_s"] == 0.2 and 0.3 <= pacing["total_paced_wait_s"] <= 0.6


async def test_rep_offset_and_merge_of_batches(tmp_path):
    from evaluation.merge_runs import merge
    args = ["--mode", "dry-run", "--scenarios", "STD-01,INF-01", "--configs", "A,B,C", "--out-root", str(tmp_path)]
    r1 = await amain(parse_args(args + ["--reps", "1", "--rep-start", "1", "--label", "b1"]))
    r2 = await amain(parse_args(args + ["--reps", "2", "--rep-start", "2", "--label", "b2"]))
    ids2 = {json.loads(x)["repetition"] for x in (r2 / "records.jsonl").read_text().splitlines()}
    assert ids2 == {2, 3}
    out = merge([r1, r2], "m", tmp_path)
    summary = json.loads((out / "summary.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["counts"]["observed_records"] == manifest["counts"]["expected_records"] == 2 * 3 * 3
    assert manifest["repetition_ids"] == [1, 2, 3] and summary["repetitions"] == 3
    assert summary["paired"]["B_vs_C"]["mcnemar_exact_p"] is None  # repeated measures: no run-level McNemar
    with pytest.raises(SystemExit, match="duplicate observation"):   # overlapping repetition ids are refused
        merge([r1, r1], "dup", tmp_path)


async def test_usda_preflight_aborts_before_any_llm_call():
    import httpx
    from app.nutrition.usda import UnknownIngredientError
    from evaluation.run_benchmark import usda_preflight

    async def unreachable(name):
        raise httpx.ConnectError("nodename nor servname provided")

    async def no_entry(name):
        raise UnknownIngredientError(name)
    with pytest.raises(SystemExit, match="unreachable"):
        await usda_preflight(unreachable)
    await usda_preflight(no_entry)  # the service answered: not a connectivity failure


async def test_live_mode_requires_explicit_confirmation(tmp_path):
    with pytest.raises(SystemExit, match="yes-spend-quota"):
        await amain(parse_args(["--mode", "live", "--scenarios", "STD-01", "--out-root", str(tmp_path)]))
    with pytest.raises(SystemExit, match="--phase"):
        await amain(parse_args(["--mode", "live", "--yes-spend-quota", "--scenarios", "STD-01",
                                "--out-root", str(tmp_path)]))
