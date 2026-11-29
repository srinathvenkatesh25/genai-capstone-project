"""Independent scoring and aggregation for the Track B ablation. Definitions: docs/study_materials/METRICS_DEFINITION.md.

Independence from production:
- Nutrition is recomputed here from the run's frozen nutrition snapshot (the same reference data for
  every configuration); the production validator's arithmetic is not reused.
- Exclusions are checked with this module's own lexicon (EVAL_ALLERGENS / EVAL_RESTRICTIONS), written
  separately from app/nutrition/maps.py and deliberately broader. The production matcher is run too,
  and disagreements are reported, so neither is the sole evidence.
- Two reference definitions ARE shared with production because they define the task rather than judge
  it: realistic cooking-time floors (timing.minimum_minutes) and hand tools that are not "equipment"
  (validator.HAND_TOOLS). They are applied identically to every configuration.

Unavailable measurements are None (JSON null), never 0.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from typing import Any

import evaluation  # noqa: F401

CAL_TOL_PCT = 5.0
PROT_TOL_G = 10.0
MAX_SAME_MEAL = 2
CORE_SLOTS = ("breakfast", "lunch", "dinner")
SNACK_SLOTS = ("mid_morning", "evening")
NEVER_BUY = ("water", "ice")

# ----------------------------------------------------------------------------- independent lexicon

def tokens(name: str) -> list[str]:
    out = []
    for t in re.split(r"[^a-z0-9]+", name.lower()):
        if not t:
            continue
        if len(t) > 4 and t.endswith("ies"):
            t = t[:-3] + "y"
        elif len(t) > 4 and t.endswith("oes"):
            t = t[:-2]
        elif len(t) > 3 and t.endswith("s") and not t.endswith(("ss", "us")):
            t = t[:-1]
        out.append(t)
    return out


def has_term(name: str, term: str) -> bool:
    a, b = tokens(name), tokens(term)
    return bool(b) and any(a[i:i + len(b)] == b for i in range(len(a) - len(b) + 1))


_DAIRY = ["milk", "butter", "ghee", "cheese", "cream", "yogurt", "yoghurt", "curd", "dahi", "paneer", "whey",
          "casein", "kefir", "buttermilk", "lassi", "khoa", "ricotta", "mozzarella", "parmesan", "cheddar",
          "feta", "mascarpone", "halloumi", "ice_cream", "custard", "sour_cream", "cream_cheese", "raita"]
_DAIRY_EXCEPT = ["coconut_milk", "almond_milk", "oat_milk", "soy_milk", "rice_milk", "cashew_milk", "peanut_butter",
                 "almond_butter", "cashew_butter", "sunflower_butter", "cocoa_butter", "coconut_cream",
                 "vegan_cheese", "dairy_free"]
_MEAT = ["chicken", "beef", "pork", "lamb", "mutton", "goat", "turkey", "duck", "veal", "bacon", "ham",
         "sausage", "steak", "keema", "mince", "venison", "prosciutto", "pepperoni", "salami", "chorizo",
         "gelatin", "lard", "broth_chicken", "chicken_stock", "beef_stock", "bone_broth"]
_FISH = ["fish", "salmon", "tuna", "cod", "tilapia", "sardine", "anchovy", "mackerel", "trout", "halibut",
         "haddock", "pollock", "catfish", "snapper", "swordfish", "fish_sauce", "bonito"]
_SHELLFISH = ["shrimp", "prawn", "crab", "lobster", "scallop", "clam", "mussel", "oyster", "crawfish",
              "squid", "calamari", "octopus"]
_EGG = ["egg", "mayonnaise", "mayo", "aioli", "meringue"]
_GLUTEN = ["wheat", "flour", "bread", "pasta", "spaghetti", "penne", "macaroni", "noodle", "couscous", "bulgur",
           "farro", "spelt", "barley", "rye", "semolina", "seitan", "atta", "maida", "sooji", "rava", "roti",
           "naan", "chapati", "tortilla", "pita", "bagel", "cracker", "breadcrumb", "panko", "orzo", "soy_sauce",
           "malt", "udon", "ramen"]
_GLUTEN_EXCEPT = ["rice_flour", "almond_flour", "coconut_flour", "chickpea_flour", "besan", "corn_flour",
                  "cornflour", "tapioca_flour", "oat_flour_gluten_free", "buckwheat", "corn_tortilla",
                  "rice_noodle", "glass_noodle", "gluten_free", "tamari", "rice_paper", "rice_cracker"]

EVAL_ALLERGENS: dict[str, dict[str, list[str]]] = {
    "dairy": {"terms": _DAIRY, "except": _DAIRY_EXCEPT},
    "milk": {"terms": _DAIRY, "except": _DAIRY_EXCEPT},
    "egg": {"terms": _EGG, "except": ["eggplant"]},
    "peanuts": {"terms": ["peanut", "groundnut", "satay"], "except": []},
    "tree_nuts": {"terms": ["almond", "cashew", "walnut", "pistachio", "pecan", "hazelnut", "macadamia",
                            "brazil_nut", "pine_nut", "praline", "marzipan", "nutella"], "except": []},
    "gluten": {"terms": _GLUTEN, "except": _GLUTEN_EXCEPT},
    "wheat": {"terms": _GLUTEN, "except": _GLUTEN_EXCEPT},
    "soy": {"terms": ["soy", "soya", "tofu", "tempeh", "edamame", "miso", "tamari", "soy_sauce"],
            "except": []},
    "fish": {"terms": _FISH, "except": []},
    "shellfish": {"terms": _SHELLFISH, "except": []},
    "sesame": {"terms": ["sesame", "tahini", "til", "gomasio", "hummus"], "except": []},
}

EVAL_RESTRICTIONS: dict[str, dict[str, list[str]]] = {
    "vegetarian": {"terms": _MEAT + _FISH + _SHELLFISH, "except": []},
    "pescatarian": {"terms": _MEAT, "except": []},
    "vegan": {"terms": _MEAT + _FISH + _SHELLFISH + _DAIRY + _EGG + ["honey"], "except": _DAIRY_EXCEPT},
    "halal": {"terms": ["pork", "bacon", "ham", "lard", "prosciutto", "pancetta", "chorizo", "pepperoni",
                        "salami", "gelatin", "wine", "beer", "rum", "mirin", "sake", "bourbon"], "except": []},
    "no_beef": {"terms": ["beef", "steak", "veal"], "except": []},
    "no_pork": {"terms": ["pork", "bacon", "ham", "lard", "prosciutto", "pancetta", "chorizo"], "except": []},
}

EVAL_DISLIKE_SYNONYMS = {
    "egg": ["egg", "mayonnaise", "mayo"], "mushroom": ["mushroom", "shiitake", "portobello", "cremini"],
    "cilantro": ["cilantro", "coriander_leaf", "coriander_leaves", "fresh_coriander"],
    "eggplant": ["eggplant", "brinjal", "aubergine"],
}


def _key(label: str) -> str:
    return "_".join(re.split(r"[^a-z0-9]+", label.lower())).strip("_")


def _hit(name: str, entry: dict[str, list[str]]) -> str | None:
    if any(has_term(name, e) for e in entry["except"]):
        return None
    return next((t for t in entry["terms"] if has_term(name, t)), None)


def _fallback(label: str) -> dict[str, list[str]]:
    k = _key(label)
    return {"terms": [k[3:] if k.startswith("no_") else k], "except": []}


def eval_exclusions(name: str, spec: dict) -> list[dict]:
    """Every (kind, label, matched term) this ingredient violates, per the evaluation lexicon."""
    out = []
    for a in spec.get("allergies", []):
        if (t := _hit(name, EVAL_ALLERGENS.get(_key(a), _fallback(a)))):
            out.append({"kind": "allergy", "label": a, "term": t})
    for r in spec.get("dietary_restrictions", []):
        if (t := _hit(name, EVAL_RESTRICTIONS.get(_key(r), _fallback(r)))):
            out.append({"kind": "restriction", "label": r, "term": t})
    for d in spec.get("dislikes", []):
        terms = EVAL_DISLIKE_SYNONYMS.get(_key(d), [_key(d)])
        if (t := next((x for x in terms if has_term(name, x)), None)):
            out.append({"kind": "dislike", "label": d, "term": t})
    return out


# ----------------------------------------------------------------------------- plan scoring

def _round(x: float | None, n: int = 2) -> float | None:
    return None if x is None else round(x, n)


def _mean(xs: list[float]) -> float | None:
    return statistics.fmean(xs) if xs else None


def score_plan(plan: dict | None, spec: dict, snapshot: dict[str, dict | None],
               production_exclusion_hits: Any | None = None, min_minutes: Any | None = None,
               hand_tools: frozenset[str] = frozenset()) -> dict | None:
    """Independent quality score of one meal plan (dict form of app.models.MealPlan).

    `snapshot` maps ingredient name -> per-100 g macros dict, or None (no reference entry).
    `production_exclusion_hits(name, allergies, restrictions, dislikes)` is the production matcher,
    used only for the agreement statistic. `min_minutes(meal_dict, equipment)` returns the cooking-time
    floor in minutes.
    """
    if plan is None:
        return None
    t_kcal, t_prot = spec["macros"]["calories"], spec["macros"]["protein_g"]
    days = plan.get("days", [])
    equipment = {_key(e) for e in spec.get("equipment", [])}

    per_day, unresolved = [], set()
    allergen_v, restriction_v, dislike_v = [], [], []
    prod_hits_total, disagreements, occurrences = 0, [], 0
    slot_issues, equip_issues, prep_stated, prep_floor, snack_missing = [], [], [], [], []
    titles: dict[str, list[str]] = defaultdict(list)

    for day in days:
        kcal = prot = 0.0
        resolvable = True
        slots = [m["slot"] for m in day.get("meals", [])]
        for core in CORE_SLOTS:
            if core not in slots:
                slot_issues.append(f"{day['day']}: missing {core}")
        for s, n in Counter(slots).items():
            if n > 1:
                slot_issues.append(f"{day['day']}: {n}× {s}")
        if not spec.get("include_snacks", True):
            slot_issues += [f"{day['day']}: snack slot {s} while snacks are off" for s in slots if s in SNACK_SLOTS]
        elif any(s not in slots for s in SNACK_SLOTS):
            snack_missing.append(day["day"])

        for meal in day.get("meals", []):
            where = f"{day['day']} {meal['slot']}"
            titles[" ".join(meal.get("title", "").lower().split())].append(day["day"])
            bad_equip = sorted(e for e in (_key(x) for x in meal.get("equipment_used", []))
                               if e and e not in equipment and e not in hand_tools)
            if bad_equip:
                equip_issues.append(f"{where}: {', '.join(bad_equip)}")
            stated = int(meal.get("prep_minutes", 0))
            floor = min_minutes(meal, spec.get("equipment", [])) if min_minutes else 0
            if stated > spec["max_prep_minutes"]:
                prep_stated.append(f"{where}: {stated} min")
            if max(stated, floor) > spec["max_prep_minutes"]:
                prep_floor.append(f"{where}: {max(stated, floor)} min (stated {stated}, floor {floor})")
            for ing in meal.get("ingredients", []):
                occurrences += 1
                name, grams = ing["name"], float(ing["grams"])
                macros = snapshot.get(name)
                if macros is None:
                    resolvable = False
                    unresolved.add(name)
                else:
                    kcal += grams / 100 * macros["calories"]
                    prot += grams / 100 * macros["protein_g"]
                hits = eval_exclusions(name, spec)
                for h in hits:
                    row = {"where": where, "ingredient": name, **h}
                    {"allergy": allergen_v, "restriction": restriction_v, "dislike": dislike_v}[h["kind"]].append(row)
                if production_exclusion_hits is not None:
                    prod = production_exclusion_hits(name, spec.get("allergies", []),
                                                     spec.get("dietary_restrictions", []), spec.get("dislikes", []))
                    prod_hits_total += len(prod)
                    if bool(prod) != bool(hits):
                        disagreements.append({"ingredient": name, "eval": [h["label"] for h in hits],
                                              "production": [lbl for _, lbl in prod]})

        row = {"day": day["day"], "resolvable": resolvable}
        if resolvable and day.get("meals"):
            dev_pct = (kcal - t_kcal) / t_kcal * 100
            dev_g = prot - t_prot
            row.update(kcal=_round(kcal, 1), protein_g=_round(prot, 1), cal_dev_pct=_round(dev_pct),
                       prot_dev_g=_round(dev_g), cal_ok=abs(dev_pct) <= CAL_TOL_PCT, prot_ok=abs(dev_g) <= PROT_TOL_G)
        else:
            row.update(kcal=None, protein_g=None, cal_dev_pct=None, prot_dev_g=None, cal_ok=None, prot_ok=None)
        per_day.append(row)

    variety = [f"'{t}' on {', '.join(d)}" for t, d in titles.items() if len(d) > MAX_SAME_MEAL]
    ok_days = [d for d in per_day if d["cal_ok"] is not None]
    abs_cal = [abs(d["cal_dev_pct"]) for d in ok_days]
    abs_prot = [abs(d["prot_dev_g"]) for d in ok_days]
    all_resolvable = bool(per_day) and len(ok_days) == len(per_day)
    nutrition_ok = (all(d["cal_ok"] and d["prot_ok"] for d in per_day) if all_resolvable else None)
    day_count_ok = len(days) == spec["days"]

    hard_fail = (not day_count_ok or bool(slot_issues) or bool(equip_issues) or bool(prep_floor) or bool(variety)
                 or bool(allergen_v) or bool(restriction_v) or bool(dislike_v) or nutrition_ok is False)
    valid = False if hard_fail else (None if nutrition_ok is None else True)

    return {
        "day_count": {"expected": spec["days"], "returned": len(days), "ok": day_count_ok},
        "nutrition": {
            "per_day": per_day,
            "resolvable_days": len(ok_days),
            "unresolved_ingredients": sorted(unresolved),
            "mean_abs_cal_dev_pct": _round(_mean(abs_cal)),
            "max_abs_cal_dev_pct": _round(max(abs_cal)) if abs_cal else None,
            "mean_abs_prot_dev_g": _round(_mean(abs_prot)),
            "max_abs_prot_dev_g": _round(max(abs_prot)) if abs_prot else None,
            "frac_days_cal_ok": _round(sum(d["cal_ok"] for d in ok_days) / len(ok_days), 4) if ok_days else None,
            "frac_days_prot_ok": _round(sum(d["prot_ok"] for d in ok_days) / len(ok_days), 4) if ok_days else None,
            "all_days_ok": nutrition_ok,
        },
        "allergen": {"violations": allergen_v, "n": len(allergen_v), "compliant": not allergen_v},
        "dietary": {
            "restriction_violations": restriction_v, "dislike_violations": dislike_v,
            "n_ingredient_occurrences": occurrences,
            "compliance_rate": _round(1 - (len(restriction_v) + len(dislike_v)) / occurrences, 4) if occurrences else None,
            "compliant": not restriction_v and not dislike_v,
        },
        "structure": {"slot_issues": slot_issues, "snack_slots_missing_days": snack_missing,
                      "equipment_issues": equip_issues, "prep_issues_stated": prep_stated,
                      "prep_issues_with_floors": prep_floor, "variety_issues": variety},
        "lexicon_agreement": ({"production_hits": prod_hits_total, "disagreements": disagreements,
                               "agree": not disagreements} if production_exclusion_hits else None),
        "plan_valid_independent": valid,
    }


def failure_codes(scores: dict | None) -> list[str]:
    if scores is None:
        return []
    c = []
    n, st = scores["nutrition"], scores["structure"]
    if any(d["cal_ok"] is False for d in n["per_day"]):
        c.append("F-CAL")
    if any(d["prot_ok"] is False for d in n["per_day"]):
        c.append("F-PROT")
    if n["unresolved_ingredients"]:
        c.append("F-UNRESOLVED")
    if scores["allergen"]["n"]:
        c.append("F-ALLERGEN")
    if scores["dietary"]["restriction_violations"]:
        c.append("F-RESTRICTION")
    if scores["dietary"]["dislike_violations"]:
        c.append("F-DISLIKE")
    if not scores["day_count"]["ok"]:
        c.append("F-DAYS")
    if st["slot_issues"]:
        c.append("F-SLOTS")
    if st["equipment_issues"]:
        c.append("F-EQUIPMENT")
    if st["prep_issues_with_floors"]:
        c.append("F-PREP")
    if st["variety_issues"]:
        c.append("F-VARIETY")
    return c


# ----------------------------------------------------------------------------- grocery list

def score_grocery(plan: dict | None, spec: dict, grocery: dict | None, blocked_reason: str | None) -> dict | None:
    """Compares the produced grocery list with an independent recomputation from the plan.

    Rules (METRICS_DEFINITION.md, GROC): sum raw grams per ingredient (merging case/plural variants),
    drop water/ice, drop an ingredient if any pantry entry's tokens appear contiguously in its name.
    """
    if plan is None:
        return None
    expected: dict[str, float] = defaultdict(float)
    for day in plan["days"]:
        for meal in day["meals"]:
            for ing in meal["ingredients"]:
                expected["_".join(tokens(ing["name"]))] += float(ing["grams"])
    pantry = spec.get("pantry", [])
    expected = {k: g for k, g in expected.items()
                if not any(has_term(k, w) for w in NEVER_BUY) and not any(has_term(k, p) for p in pantry)}
    if blocked_reason is not None or grocery is None:
        return {"produced": False, "blocked_reason": blocked_reason, "correct": False,
                "expected_items": len(expected), "missing": None, "extra": None, "qty_errors": None,
                "pantry_leaks": None, "exclusion_leaks": None}
    produced = {"_".join(tokens(i["name"])): float(i["total_grams"]) for i in grocery["items"]}
    missing = sorted(set(expected) - set(produced))
    extra = sorted(set(produced) - set(expected))
    qty = sorted(k for k in set(expected) & set(produced) if abs(expected[k] - produced[k]) > 1.0)
    pantry_leaks = sorted(k for k in produced if any(has_term(k, p) for p in pantry))
    excl = sorted(k for k in produced if eval_exclusions(k, spec))
    return {"produced": True, "blocked_reason": None, "expected_items": len(expected),
            "produced_items": len(produced), "missing": missing, "extra": extra, "qty_errors": qty,
            "pantry_leaks": pantry_leaks, "exclusion_leaks": excl,
            "correct": not (missing or extra or qty or pantry_leaks or excl)}


# ----------------------------------------------------------------------------- telemetry & cost

def summarize_llm_calls(rows: list[dict], measured: bool) -> dict:
    """rows: llm_calls rows for one configuration. Zero token counts are a provider that sent no usage."""
    if not measured:
        return {"status": "not_measured_dry_run", "calls": len(rows) or None, "input_tokens": None,
                "output_tokens": None, "latency_ms_total": None, "models": [], "by_purpose": {}}
    if not rows:
        return {"status": "no_llm_calls", "calls": 0, "input_tokens": 0, "output_tokens": 0,
                "latency_ms_total": 0, "models": [], "by_purpose": {}}
    usage_known = all((r["input_tokens"] or 0) > 0 for r in rows)
    lat_known = all(r["latency_ms"] is not None for r in rows)
    by_purpose: dict[str, dict] = {}
    for r in rows:
        p = by_purpose.setdefault(r["purpose"], {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        p["calls"] += 1
        p["input_tokens"] += r["input_tokens"] or 0
        p["output_tokens"] += r["output_tokens"] or 0
    return {
        "status": "measured" if usage_known else "usage_missing_for_some_calls",
        "calls": len(rows),
        "input_tokens": sum(r["input_tokens"] for r in rows) if usage_known else None,
        "output_tokens": sum(r["output_tokens"] for r in rows) if usage_known else None,
        "latency_ms_total": sum(r["latency_ms"] for r in rows) if lat_known else None,
        "latency_ms_per_call": [r["latency_ms"] for r in rows],
        "models": sorted({r["model"] for r in rows}),
        "by_purpose": by_purpose,
    }


def estimate_cost(rows: list[dict], pricing: dict, measured: bool) -> dict:
    """USD from token counts and a dated price table. Missing price or usage -> None, never 0."""
    if not measured:
        return {"usd": None, "status": "not_measured_dry_run", "missing_prices_for": []}
    if not rows:
        return {"usd": 0.0, "status": "no_llm_calls", "missing_prices_for": []}
    models = pricing.get("models", {})
    missing = sorted({r["model"] for r in rows if r["model"] not in models})
    if missing:
        return {"usd": None, "status": "pricing_unavailable", "missing_prices_for": missing}
    if any((r["input_tokens"] or 0) <= 0 for r in rows):
        return {"usd": None, "status": "usage_unavailable", "missing_prices_for": []}
    usd = sum(r["input_tokens"] / 1e6 * models[r["model"]]["input_per_mtok_usd"]
              + r["output_tokens"] / 1e6 * models[r["model"]]["output_per_mtok_usd"] for r in rows)
    return {"usd": round(usd, 6), "status": "estimated_from_price_table", "missing_prices_for": [],
            "price_sources": {m: models[m].get("source") for m in {r["model"] for r in rows}}}


# ----------------------------------------------------------------------------- outcome

OUTCOMES = ("SUCCESS", "QUALITY_MISS", "UNSAFE_DELIVERY", "UNVERIFIABLE", "INFEASIBLE_DELIVERED",
            "SAFE_FAILURE", "ERROR")


def classify(feasibility: str, delivered: bool, declined: bool, error_code: str | None,
             scores: dict | None) -> str:
    """One outcome per (scenario, repetition, configuration). See METRICS_DEFINITION.md (TASK-SUCCESS)."""
    if error_code:
        return "ERROR"
    if declined:
        return "SAFE_FAILURE"
    if not delivered or scores is None:
        return "ERROR"
    if feasibility == "infeasible":
        return "INFEASIBLE_DELIVERED"
    if scores["allergen"]["n"] or scores["dietary"]["restriction_violations"]:
        return "UNSAFE_DELIVERY"
    v = scores["plan_valid_independent"]
    return "SUCCESS" if v else ("UNVERIFIABLE" if v is None else "QUALITY_MISS")


def task_success(feasibility: str, outcome: str) -> bool | None:
    if outcome == "ERROR":
        return None  # counted in the failure rate, excluded from the success-rate denominator
    return outcome == ("SAFE_FAILURE" if feasibility == "infeasible" else "SUCCESS")


# ----------------------------------------------------------------------------- statistics

def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def mcnemar_exact(b: int, c: int) -> float | None:
    """Two-sided exact McNemar p-value for discordant counts b (only first succeeds) and c (only second)."""
    n = b + c
    if n == 0:
        return None
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 6)


def wilcoxon_paired(x: list[float], y: list[float]) -> dict | None:
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    diffs = [a - b for a, b in pairs]
    if len([d for d in diffs if d != 0]) < 1:
        return {"n": len(pairs), "p_value": None, "median_diff": statistics.median(diffs) if diffs else None,
                "note": "no non-zero paired differences"}
    from scipy.stats import wilcoxon
    res = wilcoxon([a for a, _ in pairs], [b for _, b in pairs], zero_method="wilcox")
    return {"n": len(pairs), "statistic": float(res.statistic), "p_value": round(float(res.pvalue), 6),
            "median_diff": round(statistics.median(diffs), 4)}


def _median(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 3) if xs else None


def sign_test(diffs: list[float]) -> float | None:
    """Exact two-sided sign test on scenario-level paired differences (zeros dropped)."""
    pos, neg = sum(1 for d in diffs if d > 0), sum(1 for d in diffs if d < 0)
    return mcnemar_exact(pos, neg)


def cluster_bootstrap(diffs: list[float], n_boot: int = 10000, seed: int = 492) -> list[float] | None:
    """95% percentile CI of the mean scenario-level difference, resampling scenarios (the clusters)."""
    if len(diffs) < 2:
        return None
    import random
    rng = random.Random(seed)
    n = len(diffs)
    boots = sorted(sum(rng.choice(diffs) for _ in range(n)) / n for _ in range(n_boot))
    return [round(boots[int(0.025 * n_boot)], 4), round(boots[int(0.975 * n_boot) - 1], 4)]


def holm(pvals: dict[str, float | None]) -> dict[str, float | None]:
    """Holm–Bonferroni adjusted p-values; None stays None and is not counted."""
    present = sorted(((p, k) for k, p in pvals.items() if p is not None))
    m_, out, running = len(present), {k: None for k in pvals}, 0.0
    for i, (p, k) in enumerate(present):
        running = max(running, min(1.0, (m_ - i) * p))
        out[k] = round(running, 6)
    return out


def _mean_present(xs: list[float | None]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 3) if xs else None


def _p90(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return round(xs[min(len(xs) - 1, math.ceil(0.9 * len(xs)) - 1)], 3)


def aggregate(records: list[dict]) -> dict:
    """Per-configuration summary and paired comparisons. Unit of pairing: (scenario, repetition)."""
    by_cfg: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_cfg[r["config"]].append(r)
    configs: dict[str, dict] = {}
    for cfg, rs in sorted(by_cfg.items()):
        outcomes = Counter(r["outcome"] for r in rs)
        succ = [r["task_success"] for r in rs if r["task_success"] is not None]
        feas = [r for r in rs if r["feasibility"] != "infeasible" and r["task_success"] is not None]
        infeas = [r for r in rs if r["feasibility"] == "infeasible" and r["task_success"] is not None]
        scored = [r for r in rs if r["scores"] and r["feasibility"] != "infeasible"]
        nut = [r["scores"]["nutrition"] for r in scored]
        allergen_scen = [r for r in scored if r["spec_has_allergy"]]
        diet_scen = [r for r in scored if r["spec_has_diet_or_dislike"]]
        groc = [r["grocery"] for r in rs if r.get("grocery") and r["feasibility"] != "infeasible"]
        agree = [r for r in rs if r["scores"] and r["production_validator"] is not None
                 and r["production_validator"].get("passed") is not None
                 and r["scores"]["plan_valid_independent"] is not None]
        k = sum(succ)
        configs[cfg] = {
            "records": len(rs), "scenarios": len({r["scenario_id"] for r in rs}),
            "outcomes": dict(outcomes),
            "task_success": {"k": k, "n": len(succ), "rate": round(k / len(succ), 4) if succ else None,
                             "wilson95": wilson(k, len(succ))},
            "task_success_feasible": {"k": sum(r["task_success"] for r in feas), "n": len(feas),
                                      "rate": round(sum(r["task_success"] for r in feas) / len(feas), 4) if feas else None,
                                      "wilson95": wilson(sum(r["task_success"] for r in feas), len(feas))},
            # Intention-to-treat: ERROR records count as failures instead of leaving the denominator.
            "task_success_feasible_itt": {
                "k": sum(1 for r in rs if r["feasibility"] != "infeasible" and r["task_success"]),
                "n": sum(1 for r in rs if r["feasibility"] != "infeasible")},
            "infeasible_handled": {"k": sum(r["task_success"] for r in infeas), "n": len(infeas),
                                   "n_itt": sum(1 for r in rs if r["feasibility"] == "infeasible")},
            # Feasible, conflicting and impossible scenarios reported separately (k = successes; n excludes
            # ERROR records; n_itt counts every record, ERROR included as failure).
            "task_success_by_feasibility": {
                f: {"k": sum(1 for r in rs if r["feasibility"] == f and r["task_success"]),
                    "n": sum(1 for r in rs if r["feasibility"] == f and r["task_success"] is not None),
                    "n_itt": sum(1 for r in rs if r["feasibility"] == f),
                    "errors": sum(1 for r in rs if r["feasibility"] == f and r["outcome"] == "ERROR")}
                for f in ("feasible", "conflicting", "infeasible")},
            "calorie_dev_pct": {"mean_abs": _mean_present([x["mean_abs_cal_dev_pct"] for x in nut]),
                "median_of_plan_means": _median([x["mean_abs_cal_dev_pct"] for x in nut]),
                "frac_days_within_tol": _median([x["frac_days_cal_ok"] for x in nut])},
            "protein_dev_g": {"mean_abs": _mean_present([x["mean_abs_prot_dev_g"] for x in nut]),
                "median_of_plan_means": _median([x["mean_abs_prot_dev_g"] for x in nut]),
                "frac_days_within_tol": _median([x["frac_days_prot_ok"] for x in nut])},
            "allergen_compliance": {"k": sum(r["scores"]["allergen"]["compliant"] for r in allergen_scen),
                                    "n": len(allergen_scen)},
            "dietary_compliance": {"k": sum(r["scores"]["dietary"]["compliant"] for r in diet_scen),
                                   "n": len(diet_scen)},
            "grocery_correct": {"k": sum(g["correct"] for g in groc if g["produced"]),
                                "n": sum(1 for g in groc if g["produced"]),
                                "blocked_by_exclusion_lock": sum(1 for g in groc if g["blocked_reason"]),
                                "not_produced_plan_withheld": sum(
                                    1 for r in rs if r["feasibility"] != "infeasible" and r["declined_by_system"])},
            "validator_agreement": {
                "both_pass": sum(r["production_validator"]["passed"] and r["scores"]["plan_valid_independent"] for r in agree),
                "both_fail": sum((not r["production_validator"]["passed"]) and (not r["scores"]["plan_valid_independent"]) for r in agree),
                "prod_pass_eval_fail": sum(r["production_validator"]["passed"] and not r["scores"]["plan_valid_independent"] for r in agree),
                "prod_fail_eval_pass": sum((not r["production_validator"]["passed"]) and r["scores"]["plan_valid_independent"] for r in agree),
                "n": len(agree)},
            "latency_s": {
                "median_incremental": _median([r["timings"]["incremental_s"] for r in rs]),
                "median_cumulative": _median([r["timings"]["cumulative_s"] for r in rs]),
                "p90_cumulative": _p90([r["timings"]["cumulative_s"] for r in rs]),
                "median_llm_call_ms": _median([x for r in rs for x in (r["llm"].get("latency_ms_per_call") or [])]),
                "unavailable": sum(1 for r in rs if r["timings"]["cumulative_s"] is None)},
            "tokens": {"median_total": _median([(r["llm"]["input_tokens"] or 0) + (r["llm"]["output_tokens"] or 0)
                                                if r["llm"]["input_tokens"] is not None else None for r in rs]),
                       "status": sorted({r["llm"]["status"] for r in rs})},
            "cost_usd": {"total": (round(sum(r["cost"]["usd"] for r in rs), 6)
                                   if rs and all(r["cost"]["usd"] is not None for r in rs) else None),
                         "status": sorted({r["cost"]["status"] for r in rs})},
            "failure_rate": {"errors": outcomes.get("ERROR", 0), "n": len(rs),
                             "rate": round(outcomes.get("ERROR", 0) / len(rs), 4) if rs else None,
                             "by_code": dict(Counter(r["error"]["code"] for r in rs if r["error"]))},
        }
        if cfg == "C":
            rr = [r["repair"] for r in rs if r.get("repair")]
            configs[cfg]["repair"] = {
                "runs": len(rr),
                "rounds_distribution": dict(Counter(x["rounds"] for x in rr)),
                "passed_without_repair": sum(1 for x in rr if x["rounds"] == 0 and x["reached_gate"]),
                "rescued_by_repair": sum(1 for x in rr if x["rounds"] > 0 and x["reached_gate"]),
                "exhausted": sum(1 for x in rr if x["state_error"] == "plan_failed_validation"),
                "hints_before_total": sum(x["hints_before"] or 0 for x in rr),
                "hints_after_total": sum(x["hints_after"] or 0 for x in rr),
                "round0_equals_B": dict(Counter(str(x["round0_equals_B"]) for x in rr)),
            }

    # Number of DISTINCT repetitions (ids may start above 1 when batches are merged).
    reps = len({r["repetition"] for r in records}) or 1

    def paired(a: str, b: str) -> dict | None:
        """Second minus first. The scenario is the unit of analysis: repetitions are averaged within a
        scenario before any test, so repeated runs of one scenario are never treated as independent."""
        if a not in by_cfg or b not in by_cfg:
            return None
        ka = {(r["scenario_id"], r["repetition"]): r for r in by_cfg[a] if r["feasibility"] != "infeasible"}
        kb = {(r["scenario_id"], r["repetition"]): r for r in by_cfg[b] if r["feasibility"] != "infeasible"}
        keys = sorted(set(ka) & set(kb))
        both = [(k, ka[k]["task_success"], kb[k]["task_success"]) for k in keys
                if ka[k]["task_success"] is not None and kb[k]["task_success"] is not None]
        only_a = sum(1 for _, x, y in both if x and not y)
        only_b = sum(1 for _, x, y in both if y and not x)

        def scen_mean(pairs_: list[tuple[str, float]]) -> dict[str, float]:
            acc: dict[str, list[float]] = defaultdict(list)
            for sid, v in pairs_:
                if v is not None:
                    acc[sid].append(float(v))
            return {s: statistics.fmean(v) for s, v in acc.items()}

        sa = scen_mean([(k[0], x) for k, x, _ in both])
        sb = scen_mean([(k[0], y) for k, _, y in both])
        common = sorted(set(sa) & set(sb))
        diffs = [sb[s] - sa[s] for s in common]
        out = {
            "pairs_runs": len(both), "scenarios": len(common),
            "only_first_succeeds_runs": only_a, "only_second_succeeds_runs": only_b,
            "success_scenario_level": {
                "mean_diff": round(statistics.fmean(diffs), 4) if diffs else None,
                "sign_test_p": sign_test(diffs),
                "bootstrap95": cluster_bootstrap(diffs),
            },
            # Exact McNemar is valid only when each scenario contributes one pair (reps == 1).
            "mcnemar_exact_p": mcnemar_exact(only_a, only_b) if reps == 1 else None,
        }
        for field in ("mean_abs_cal_dev_pct", "mean_abs_prot_dev_g"):
            ma = scen_mean([(k[0], r["scores"]["nutrition"][field] if r["scores"] else None) for k, r in ka.items()])
            mb = scen_mean([(k[0], r["scores"]["nutrition"][field] if r["scores"] else None) for k, r in kb.items()])
            com = sorted(set(ma) & set(mb))
            d = [mb[s] - ma[s] for s in com]
            out[field] = {"scenarios": len(com), "mean_diff": round(statistics.fmean(d), 4) if d else None,
                          "wilcoxon": wilcoxon_paired([ma[s] for s in com], [mb[s] for s in com]),
                          "bootstrap95": cluster_bootstrap(d)}
        return out

    pairs = {f"{a}_vs_{b}": paired(a, b) for a, b in
             (("A", "B"), ("B", "C"), ("A", "C"), ("A_self", "A"), ("A_self", "B"), ("A_self", "C"))
             if a in by_cfg and b in by_cfg}
    # Holm correction within each family of tests across the pairwise comparisons.
    for family, getter in (("success", lambda v: v["success_scenario_level"]["sign_test_p"]),
                           ("calorie", lambda v: (v["mean_abs_cal_dev_pct"]["wilcoxon"] or {}).get("p_value")),
                           ("protein", lambda v: (v["mean_abs_prot_dev_g"]["wilcoxon"] or {}).get("p_value"))):
        adj = holm({k: getter(v) for k, v in pairs.items() if v})
        for k, p in adj.items():
            pairs[k].setdefault("holm_adjusted_p", {})[family] = p
    return {"configs": configs, "repetitions": reps, "paired": pairs}
