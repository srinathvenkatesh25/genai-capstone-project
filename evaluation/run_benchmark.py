"""Run the Track B ablation benchmark. Usage: see evaluation/README.md.

    python -m evaluation.run_benchmark --mode dry-run                     # offline, fake LLM + fake USDA
    python -m evaluation.run_benchmark --validate-only                    # check the dataset only
    python -m evaluation.run_benchmark --mode live --yes-spend-quota \\
        --scenarios STD-01,ALG-01 --reps 1 --model gemini-3.8-flash      # real API calls

Every record is labelled with data_kind = DRY_RUN_SIMULATED or LIVE, and the two kinds are written
to separate folders (evaluation/results/dryrun/ and evaluation/results/live/).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import random
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

if __package__ in (None, ""):  # allow `python evaluation/run_benchmark.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import evaluation
from evaluation import APP_DIR, REPO_ROOT, RESULTS_DIR, STUDY_DIR

DEFAULT_DATASET = STUDY_DIR / "benchmark_dataset.json"
DEFAULT_PRICING = Path(__file__).resolve().parent / "pricing.json"
KEY_VARS = ("LLM_API_KEY", "GROQ_API_KEY", "CEREBRAS_API_KEY", "DEEPSEEK_API_KEY", "DS_API_KEY",
            "OPENROUTER_API_KEY", "GEMINI_API_KEY", "USDA_API_KEY")

_SECRET = re.compile(r"(api_key=)[^&\s'\"]+|AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z]{20,}|csk-[0-9A-Za-z]{20,}"
                     r"|sk-[0-9A-Za-z_\-]{20,}", re.I)


def redact(text: str, limit: int = 600) -> str:
    return _SECRET.sub(lambda m: (m.group(1) or "") + "[REDACTED]", text)[:limit]


# ============================================================================ dataset

def load_dataset(path: Path) -> dict:
    """Validate structure, every MealSpec, and consistency with the app's documented rules."""
    from pydantic import BaseModel, ConfigDict, Field
    from typing import Literal
    from app.intake.intake import feasibility_warnings, resolve_conflicts
    from app.models import MealSpec

    class Scenario(BaseModel):
        model_config = ConfigDict(extra="forbid")
        id: str = Field(pattern=r"^(STD|VEG|HP|ALG|PAN|CON|INF)-\d{2}$")
        category: Literal["standard", "vegetarian_vegan", "high_protein", "allergen_exclusion",
                          "pantry_cooking", "conflicting_infeasible"]
        difficulty: Literal["easy", "medium", "hard"]
        feasibility: Literal["feasible", "conflicting", "infeasible"]
        title: str
        rationale: str
        prior_evidence: list[str]
        meal_spec: dict
        expected_behavior: list[str] = Field(min_length=1)
        expected_intake_warning: bool
        expected_conflict_notice: bool
        infeasibility_proof: str | None
        scoring_criteria: list[str] = Field(min_length=1)
        tags: list[str]

    data = json.loads(path.read_text())
    problems: list[str] = []
    seen: set[str] = set()
    for raw in data["scenarios"]:
        s = Scenario.model_validate(raw)
        if s.id in seen:
            problems.append(f"{s.id}: duplicate id")
        seen.add(s.id)
        spec = MealSpec.model_validate(s.meal_spec)
        if set(s.meal_spec) != set(MealSpec.model_fields):
            problems.append(f"{s.id}: meal_spec must list every MealSpec field explicitly")
        resolved, notes = resolve_conflicts(spec)
        if bool(feasibility_warnings(resolved)) != s.expected_intake_warning:
            problems.append(f"{s.id}: expected_intake_warning disagrees with intake.feasibility_warnings")
        if bool(notes) != s.expected_conflict_notice:
            problems.append(f"{s.id}: expected_conflict_notice disagrees with intake.resolve_conflicts")
        if (s.feasibility == "infeasible") != (s.infeasibility_proof is not None):
            problems.append(f"{s.id}: infeasibility_proof must be present exactly for infeasible scenarios")
        if s.feasibility == "infeasible":
            c, p = spec.macros.calories, spec.macros.protein_g
            if not 2.44 * (p - 10) > 1.05 * c:
                problems.append(f"{s.id}: infeasibility proof does not hold (2.44·(P−10) ≤ 1.05·C)")
    if problems:
        raise SystemExit("dataset invalid:\n  " + "\n  ".join(problems))
    return data


def select(data: dict, ids: str | None, categories: str | None, limit: int | None) -> list[dict]:
    scen = data["scenarios"]
    if ids:
        wanted = [x.strip() for x in ids.split(",") if x.strip()]
        unknown = set(wanted) - {s["id"] for s in scen}
        if unknown:
            raise SystemExit(f"unknown scenario ids: {sorted(unknown)}")
        scen = [s for s in scen if s["id"] in wanted]
    if categories:
        cats = {x.strip() for x in categories.split(",")}
        scen = [s for s in scen if s["category"] in cats]
    return scen[:limit] if limit else scen


# ============================================================================ environment

def configure_environment(args, out_dir: Path) -> dict:
    """Point the app's settings at this run's own SQLite file and, for live runs, pin one model.

    Uses only the app's documented environment variables; no app code is touched.
    """
    os.environ["DATABASE_PATH"] = str(out_dir / "eval.db")
    os.environ["CHECKPOINT_PATH"] = str(out_dir / "unused_checkpoints.db")
    os.environ["BROWSER_MODE"] = "hidden"
    from app.config import get_settings

    if args.mode == "dry-run":
        for k in KEY_VARS:  # environment beats .env: a dry run can hold no key at all
            os.environ[k] = ""
        get_settings.cache_clear()
        return {"label": "scripted-fake-llm (tests/fakes.py ScriptedLLM)", "model": None,
                "base_url_host": None, "fallbacks_enabled": False}

    os.chdir(APP_DIR)  # the app reads app/.env relative to the working directory
    get_settings.cache_clear()
    s = get_settings()
    from app.planner.llm import PROVIDERS
    label = args.model or s.llm_model
    provider, _, name = label.partition(":")
    if provider in PROVIDERS and name:
        base, key_field = PROVIDERS[provider]
        key = (getattr(s, key_field) if key_field else "ollama") or (s.llm_api_key if base == s.llm_base_url else "")
        os.environ.update(LLM_BASE_URL=base, LLM_API_KEY=key or "", LLM_MODEL=name)  # in-process only
    else:
        os.environ["LLM_MODEL"] = label
    if not args.allow_fallbacks:
        os.environ["LLM_FALLBACKS"] = ""
    os.environ["LLM_PREFERRED"] = ""
    get_settings.cache_clear()
    s = get_settings()
    missing = [n for n, v in (("LLM_API_KEY (or the provider's key)", s.llm_api_key or "ollama" in s.llm_base_url),
                              ("USDA_API_KEY", s.usda_api_key)) if not v]
    if missing:
        raise SystemExit(f"live mode needs these set in app/.env: {', '.join(missing)} (values are never printed)")
    return {"label": label, "model": s.llm_model, "base_url_host": urlparse(s.llm_base_url).hostname,
            "fallbacks_enabled": args.allow_fallbacks,
            "fallbacks": s.llm_fallbacks if args.allow_fallbacks else "",
            "max_reply_tokens": s.llm_max_tokens, "timeout_long_s": s.llm_timeout_s,
            "days_per_call": s.llm_days_per_call, "max_calls_per_pipeline_run": s.llm_max_calls_per_run}


def git_info() -> dict:
    def g(*a: str) -> str:
        return subprocess.run(["git", "-C", str(REPO_ROOT), *a], capture_output=True, text=True).stdout.strip()
    app_clean = subprocess.run(["git", "-C", str(REPO_ROOT), "diff", "--quiet", "HEAD", "--", "app/"]).returncode == 0
    return {"branch": g("branch", "--show-current"), "commit": g("rev-parse", "HEAD"),
            "production_code_unmodified": app_clean}


def evaluation_code_digest() -> str:
    """Combined SHA-256 of the evaluation source that produced a run (same digest as make_manifest)."""
    from evaluation.make_manifest import tree_digest
    eval_dir = REPO_ROOT / "evaluation"
    code = [p for p in eval_dir.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".md")
            and "results" not in p.parts and "reproducibility" not in p.parts and "__pycache__" not in p.parts]
    return tree_digest(code)["combined_sha256"]


def versions() -> dict:
    out = {"python": platform.python_version(), "platform": platform.platform()}
    for pkg in ("langgraph", "openai", "pydantic", "scipy", "numpy", "httpx"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = None
    return out


# ============================================================================ errors

def error_code(exc: BaseException) -> str:
    import httpx
    import openai
    from app.planner.llm import LLMOutputError, LLMQuotaError, LLMTooLargeError
    from evaluation.baselines import PairingError, ShoppingDisabledError
    if isinstance(exc, LLMBudgetExceeded):
        return "E-HARNESS-BUDGET"
    if isinstance(exc, LLMQuotaError):
        return "E-LLM-CALL-CAP" if "AI calls" in str(exc) else "E-LLM-QUOTA"
    if isinstance(exc, LLMOutputError):
        return "E-LLM-OUTPUT"
    if isinstance(exc, LLMTooLargeError):
        return "E-LLM-TOO-LARGE"
    if isinstance(exc, openai.AuthenticationError):
        return "E-LLM-AUTH"
    if isinstance(exc, openai.APITimeoutError):
        return "E-LLM-TIMEOUT"
    if isinstance(exc, openai.APIError):
        return "E-LLM-API"
    if isinstance(exc, PairingError):
        return "E-HARNESS-PAIRING"
    if isinstance(exc, ShoppingDisabledError):
        return "E-HARNESS-SHOP-BLOCKED"
    if isinstance(exc, httpx.HTTPError):
        return "E-NUTR-USDA"
    if isinstance(exc, ValueError) and "LLM returned" in str(exc):
        return "E-LLM-DAYS"
    return "E-HARNESS-UNEXPECTED"


def err(exc: BaseException | None) -> dict | None:
    if exc is None:
        return None
    return {"code": error_code(exc), "type": type(exc).__name__, "message": redact(str(exc))}


STATE_ERRORS = {"llm_quota_exceeded": "E-LLM-QUOTA", "llm_too_large": "E-LLM-TOO-LARGE",
                "llm_bad_output": "E-LLM-OUTPUT"}


# ============================================================================ one (scenario, repetition)

class LLMBudgetExceeded(RuntimeError):
    """The run-wide LLM call budget would be exceeded by the next call. Deliberately NOT a subclass of the
    app's LLMQuotaError, so graph nodes cannot turn it into an ordinary quota failure."""


class BudgetGuardLLM:
    """Checks the run-wide budget before EVERY model call (shared plan, each repair inside the graph, A_self),
    so the budget holds within a scenario, not only between scenarios. The count is the larger of calls
    started here and calls logged by production, so failed attempts are counted too. One structured() call can
    include one schema retry inside production code, so the logged total can exceed the budget by at most 1."""

    def __init__(self, inner: Any, ctx: "Context"):
        self.inner, self.ctx = inner, ctx

    async def structured(self, schema, system, user, *, purpose, run_id=None, temperature=0.3):
        cap = self.ctx.max_llm_calls
        if cap is not None and max(self.ctx.llm_invocations, self.ctx.total_llm_calls()) >= cap:
            raise LLMBudgetExceeded(f"LLM call budget of {cap} reached before a '{purpose}' call")
        # Pacing: keep request starts at least min_call_interval_s apart, so the run stays below the provider's
        # requests-per-minute limit and production never has to wait out a 429 and resend.
        gap = self.ctx.args.min_call_interval_s
        if gap:
            wait = self.ctx.last_call_start + gap - time.monotonic()
            if wait > 0:
                self.ctx.paced_wait_s += wait
                await asyncio.sleep(wait)
        self.ctx.last_call_start = time.monotonic()
        self.ctx.llm_invocations += 1
        return await self.inner.structured(schema, system, user, purpose=purpose, run_id=run_id,
                                           temperature=temperature)


class Context:
    def __init__(self, args, out_dir: Path, pricing: dict, lookup, measured: bool, data_kind: str):
        self.args, self.out_dir, self.pricing, self.lookup = args, out_dir, pricing, lookup
        self.measured, self.data_kind = measured, data_kind
        self.db_path = out_dir / "eval.db"
        self.records = (out_dir / "records.jsonl").open("a")
        self.max_llm_calls: int | None = args.max_llm_calls
        self.llm_invocations = 0
        self.last_call_start = float("-inf")
        self.paced_wait_s = 0.0
        self.written: dict[str, set[str]] = {}

    def llm_rows(self, run_id: str, purposes: tuple[str, ...] | None = None) -> list[dict]:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(
            "SELECT purpose, model, input_tokens, output_tokens, latency_ms, created_at FROM llm_calls "
            "WHERE run_id = ? ORDER BY created_at", (run_id,))]
        con.close()
        return [r for r in rows if purposes is None or r["purpose"] in purposes]

    def total_llm_calls(self) -> int:
        con = sqlite3.connect(self.db_path)
        n = con.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0]
        con.close()
        return n

    def run_error_text(self, run_id: str) -> str:
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT error FROM runs WHERE id = ?", (run_id,)).fetchone()
        con.close()
        return (row[0] or "") if row else ""

    def make_llm(self, spec, a_self: bool = False):
        return BudgetGuardLLM(self._make_llm(spec, a_self), self)

    def _make_llm(self, spec, a_self: bool = False):
        if self.data_kind == "LIVE":
            from app.planner.llm import LLM
            return LLM()
        from tests.fakes import ScriptedLLM, rough_day, week
        from app.planner.planner import WEEKDAYS

        def titled(day):  # rough_day reuses one title per slot; distinct titles keep the variety rule satisfiable
            for meal in day.meals:
                meal.title = f"{day.day} {meal.slot} (dry-run fixture)"
            return day
        plan = week(*(titled(rough_day(d)) for d in WEEKDAYS[: spec.days]))
        if a_self:
            return ScriptedLLM({"plan": [plan]})
        return ScriptedLLM({"plan": [plan], "repair": [plan, plan, plan]})

    def write(self, rec: dict) -> None:
        self.records.write(json.dumps(rec, default=str) + "\n")
        self.records.flush()
        self.written.setdefault(rec["group_id"], set()).add(rec["config"])

    def group_failure_records(self, scenario: dict, rep: int, configs: list[str], exc: BaseException) -> list[dict]:
        """ERROR records for every configuration a crashed group did not record, so the failure stays in the
        expected counts and in intention-to-treat denominators."""
        gid = f"{scenario['id']}_r{rep}"
        spec = scenario["meal_spec"]
        out = []
        for cfg in configs:
            if cfg in self.written.get(gid, set()):
                continue
            rec = {"data_kind": self.data_kind, "phase": self.args.phase, "run_label": self.out_dir.name,
                   "group_id": gid, "scenario_id": scenario["id"], "category": scenario["category"],
                   "difficulty": scenario["difficulty"], "feasibility": scenario["feasibility"], "repetition": rep,
                   "config": cfg, "spec_has_allergy": bool(spec["allergies"]),
                   "spec_has_diet_or_dislike": bool(spec["dietary_restrictions"] or spec["dislikes"]),
                   "started_at": None, "finished_at": None, "model": {"requested": self.args.model, "observed": []},
                   "outcome": "ERROR", "task_success": None, "failure_codes": ["E-HARNESS-GROUP-FAILURE"],
                   "delivered": False, "declined_by_system": False,
                   "error": {"code": "E-HARNESS-GROUP-FAILURE", "type": type(exc).__name__, "message": redact(str(exc))},
                   "intake": None,
                   "timings": {"plan_wall_s": None, "post_wall_s": None, "incremental_s": None, "cumulative_s": None},
                   "llm": {"status": "unavailable_group_failure", "calls": None, "input_tokens": None,
                           "output_tokens": None, "latency_ms_total": None, "models": [], "by_purpose": {}},
                   "cost": {"usd": None, "status": "unavailable_group_failure", "missing_prices_for": []},
                   "production_validator": None, "scores": None, "grocery": None, "plan_hash": None,
                   "artifact": None, "repair": None}
            self.write(rec)
            out.append(rec)
        return out


async def usda_preflight(lookup) -> None:
    """One free USDA lookup before any model call: a live run with no nutrition data would spend LLM quota on
    plans that cannot be scored. 'No entry' is fine (the service answered); anything else aborts the run."""
    from app.nutrition.usda import UnknownIngredientError
    try:
        await lookup("egg")
    except UnknownIngredientError:
        return
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"USDA FoodData Central is unreachable ({type(e).__name__}); no LLM call was made. "
                         "Fix connectivity (DNS for api.nal.usda.gov) and retry.") from None


def _records_for_group(ctx: Context, scenario_id: str, rep: int) -> list[dict]:
    """Records a group wrote before it crashed (they are on disk but were not returned)."""
    gid = f"{scenario_id}_r{rep}"
    path = ctx.out_dir / "records.jsonl"
    return [r for r in (json.loads(x) for x in path.read_text().splitlines() if x.strip()) if r["group_id"] == gid]


def timings(config: str, plan_wall: float | None, post_wall: float | None, rows: list[dict]) -> dict:
    """incremental_s: time this configuration adds on top of the shared plan (A, A_self: the plan call
    itself; B: optimisation; C: the graph after the plan, repairs included).
    cumulative_s: end-to-end time a user would wait for this configuration's output.
    Any missing component makes the derived value None, never 0."""
    incremental = post_wall if config in ("B", "C") else plan_wall
    cumulative = (round(plan_wall + post_wall, 3) if plan_wall is not None and post_wall is not None else None)
    out = {"plan_wall_s": plan_wall, "post_wall_s": post_wall, "incremental_s": incremental,
           "cumulative_s": cumulative}
    if config == "C":
        rep = [r["latency_ms"] for r in rows if r["purpose"] == "repair"]
        rep_s = round(sum(rep) / 1000, 3) if rep and all(x is not None for x in rep) else (0.0 if not rep else None)
        out["c_repair_llm_s"] = rep_s
        out["c_deterministic_s"] = (round(post_wall - rep_s, 3) if post_wall is not None and rep_s is not None
                                    else None)
    return out


def _dump(path: Path, obj: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=str))
    return str(path.relative_to(path.parents[2]))


async def run_group(ctx: Context, scenario: dict, rep: int, configs: list[str]) -> list[dict]:
    from app import db
    from app.models import Meal, MealSpec
    from app.nutrition import timing
    from app.nutrition.maps import exclusion_hits
    from app.nutrition.validator import HAND_TOOLS
    from evaluation import baselines as bl
    from evaluation import metrics as m

    spec = MealSpec.model_validate(scenario["meal_spec"])
    spec_d = spec.model_dump()
    gid = f"{scenario['id']}_r{rep}"
    raw = ctx.out_dir / "raw" / gid
    feas = scenario["feasibility"]
    min_minutes = lambda meal, equip: timing.minimum_minutes(Meal.model_validate(meal), equip)[0]  # noqa: E731

    async def score(plan):
        await ctx.lookup.ensure(plan)
        return m.score_plan(plan.model_dump() if plan else None, spec_d, ctx.lookup.table,
                            exclusion_hits, min_minutes, HAND_TOOLS)

    def base(config: str) -> dict:
        return {"data_kind": ctx.data_kind, "phase": ctx.args.phase, "run_label": ctx.out_dir.name, "group_id": gid,
                "scenario_id": scenario["id"], "category": scenario["category"],
                "difficulty": scenario["difficulty"], "feasibility": feas, "repetition": rep, "config": config,
                "spec_has_allergy": bool(spec.allergies),
                "spec_has_diet_or_dislike": bool(spec.dietary_restrictions or spec.dislikes)}

    async def finish(config, plan, *, delivered, declined, error, started, finished, plan_wall, post_wall,
                     rows, grocery=None, grocery_blocked=None, extra=None, run_id=None) -> dict:
        scores = await score(plan) if plan is not None else None
        prod = await bl.production_verdict(plan, shared.spec, ctx.lookup)
        if grocery is None and grocery_blocked is None and config != "C":
            grocery, grocery_blocked = bl.build_grocery(plan, shared.spec)
        gscore = m.score_grocery(plan.model_dump() if plan else None, spec_d,
                                 grocery.model_dump() if grocery else None, grocery_blocked)
        e = error
        outcome = m.classify(feas, delivered, declined, e["code"] if e else None, scores)
        rec = {**base(config), "started_at": started, "finished_at": finished,
               "model": {"requested": ctx.args.model if ctx.data_kind == "LIVE" else None,
                         "observed": sorted({r["model"] for r in rows})},
               "outcome": outcome, "task_success": m.task_success(feas, outcome),
               "failure_codes": m.failure_codes(scores) + ([e["code"]] if e else []),
               "delivered": delivered, "declined_by_system": declined, "error": e,
               "intake": {"warnings": shared.warnings, "conflict_notices": shared.conflicts},
               "timings": timings(config, plan_wall, post_wall, rows),
               "llm": m.summarize_llm_calls(rows, ctx.measured), "cost": m.estimate_cost(rows, ctx.pricing, ctx.measured),
               "production_validator": ({k: v for k, v in prod.items() if k != "hints"} if prod else None),
               "scores": scores, "grocery": gscore, "plan_hash": bl.plan_hash(plan),
               "artifact": _dump(raw / f"{config}_plan.json", plan.model_dump() if plan else None),
               **(extra or {})}
        if prod:
            _dump(raw / f"{config}_production_hints.json", prod["hints"])
        ctx.write(rec)
        return rec

    group_run = await db.create_run(spec.user_id, spec_d)
    llm = ctx.make_llm(spec)
    shared = await bl.generate_shared_plan(spec, llm, group_run)
    plan_rows = ctx.llm_rows(group_run, ("plan",))
    shared_err = err(shared.error)
    _dump(raw / "shared_prompt_hashes.json", [h for h, _ in shared.replies])
    out = []

    if "A" in configs:
        out.append(await finish("A", shared.plan, delivered=shared.plan is not None, declined=False,
                                error=shared_err, started=shared.started_at, finished=shared.finished_at,
                                plan_wall=shared.wall_s, post_wall=0.0, rows=plan_rows))

    b = None
    if shared.plan is not None and ("B" in configs or "C" in configs):
        b = await bl.run_config_b(shared, ctx.lookup)
    if "B" in configs:
        out.append(await finish("B", b.plan if b else None, delivered=bool(b and b.plan), declined=False,
                                error=shared_err or err(b.error if b else None),
                                started=shared.started_at, finished=b.finished_at if b else shared.finished_at,
                                plan_wall=shared.wall_s, post_wall=b.wall_s if b else None, rows=plan_rows,
                                extra={"solver": b.info if b else None}))

    if "C" in configs:
        if shared.plan is None:
            out.append(await finish("C", None, delivered=False, declined=False, error=shared_err,
                                    started=shared.started_at, finished=shared.finished_at,
                                    plan_wall=shared.wall_s, post_wall=None, rows=plan_rows,
                                    extra={"repair": None}))
        else:
            c = await bl.run_config_c(spec, shared, llm, ctx.lookup, group_run)
            _dump(raw / "C_events.json", c.events)
            c_err = err(c.error)
            if c_err is None and c.state_error in STATE_ERRORS:
                code = STATE_ERRORS[c.state_error]
                text = ctx.run_error_text(group_run)
                if code == "E-LLM-QUOTA" and "AI calls" in text:
                    code = "E-LLM-CALL-CAP"
                c_err = {"code": code, "type": c.state_error, "message": redact(text)}
            b_prod = await bl.production_verdict(b.plan, shared.spec, ctx.lookup) if b and b.plan else None
            repair = {"rounds": c.repair_rounds, "reached_gate": c.reached_approval_gate,
                      "state_error": c.state_error,
                      "hints_before": b_prod["n_hints"] if b_prod else None,
                      "hints_after": len(c.validation.deltas) if c.validation else None,
                      "round0_equals_B": (c.round0_plan_hash == bl.plan_hash(b.plan)) if b and c.round0_plan_hash else None,
                      "nodes_visited": c.nodes_visited}
            out.append(await finish("C", c.plan, delivered=c.reached_approval_gate,
                                    declined=c.state_error == "plan_failed_validation", error=c_err,
                                    started=shared.started_at, finished=c.finished_at, plan_wall=shared.wall_s,
                                    post_wall=c.wall_s, rows=ctx.llm_rows(group_run),
                                    grocery=c.grocery_list, grocery_blocked=None, extra={"repair": repair}))

    if "A_self" in configs:
        self_run = await db.create_run(spec.user_id, spec_d)
        a = await bl.run_config_a_self(spec, ctx.make_llm(spec, a_self=True), self_run)
        out.append(await finish("A_self", a.plan, delivered=a.plan is not None, declined=False, error=err(a.error),
                                started=a.started_at, finished=a.finished_at, plan_wall=a.wall_s, post_wall=0.0,
                                rows=ctx.llm_rows(self_run, ("plan",))))
    return out


# ============================================================================ summary

BANNER = ("> **DRY RUN — SIMULATED DATA. NOT EXPERIMENTAL RESULTS.** Plans come from the scripted fake LLM in "
          "tests/fakes.py and nutrition from its offline 8-food table. These numbers only show that the "
          "harness works.\n")


PILOT_BANNER = ("> **LIVE PILOT — PRELIMINARY.** Real model output, but too few scenarios and one repetition: use "
                "it to check the harness and estimate resources. Make no statistical-significance claims from it, "
                "and do not pool it with the main experiment.\n")


def render_markdown(summary: dict, manifest: dict) -> str:
    from evaluation.baselines import CONFIG_DESCRIPTIONS
    dry = manifest["data_kind"] != "LIVE"
    banner = BANNER if dry else (PILOT_BANNER if manifest.get("phase") == "pilot" else "")
    L = [f"# Benchmark summary: {manifest['run_label']}", ""]
    if banner:
        L += [banner]
    L += [f"- Data kind: **{manifest['data_kind']}** · phase: **{manifest.get('phase')}**",
          f"- Model: {manifest['model_config']['label']}",
          f"- Scenarios: {manifest['n_scenarios']} × {manifest['repetitions']} repetition(s); configs: "
          f"{', '.join(manifest['configs'])}",
          f"- Commit: {manifest['git']['commit'][:10]} on {manifest['git']['branch']} "
          f"(production code unmodified: {manifest['git']['production_code_unmodified']})",
          f"- Started {manifest['started_at']}, finished {manifest.get('finished_at')}"]
    if (cnt := manifest.get("counts")):
        L += [f"- Records: {cnt['observed_records']} observed of {cnt['expected_records']} expected; groups not run "
              f"(budget): {len(cnt['groups_not_run_budget'])}; groups with harness failure (recorded as ERROR): "
              f"{len(cnt['groups_with_harness_failure'])}"]
    L += [""]
    L += ["## Configurations", ""] + [f"- **{c}**: {CONFIG_DESCRIPTIONS[c]}" for c in manifest["configs"]] + [""]

    def f(x, pct=False):
        if x is None:
            return "n/a"
        return f"{x * 100:.1f}%" if pct else (f"{x:.3g}" if isinstance(x, float) else str(x))

    cfgs = summary["configs"]
    def by_f(f):
        return lambda s: (f"{s['task_success_by_feasibility'][f]['k']}/{s['task_success_by_feasibility'][f]['n_itt']}"
                          f" ({s['task_success_by_feasibility'][f]['errors']} err)")
    rows = [
        ("Success: feasible scenarios (ITT)", by_f("feasible")),
        ("Success: conflicting scenarios (ITT)", by_f("conflicting")),
        ("Success: impossible scenarios = SAFE_FAILURE (ITT)", by_f("infeasible")),
        ("Task success, feasible + conflicting (errors excluded)",
         lambda s: f"{s['task_success_feasible']['k']}/{s['task_success_feasible']['n']}"),
        ("Task success, feasible + conflicting (ITT: errors = failures)",
         lambda s: f"{s['task_success_feasible_itt']['k']}/{s['task_success_feasible_itt']['n']}"),
        ("Wilson 95% CI (feasible, errors excluded)", lambda s: f"{f(s['task_success_feasible']['wilson95'][0], True)}–"
                                                                f"{f(s['task_success_feasible']['wilson95'][1], True)}"),
        ("Infeasible handled (SAFE_FAILURE)", lambda s: f"{s['infeasible_handled']['k']}/{s['infeasible_handled']['n_itt']}"),
        ("Mean |calorie dev| %", lambda s: f(s["calorie_dev_pct"]["mean_abs"])),
        ("Mean |protein dev| g", lambda s: f(s["protein_dev_g"]["mean_abs"])),
        ("Allergen-compliant plans", lambda s: f"{s['allergen_compliance']['k']}/{s['allergen_compliance']['n']}"),
        ("Diet/dislike-compliant plans", lambda s: f"{s['dietary_compliance']['k']}/{s['dietary_compliance']['n']}"),
        ("Grocery list correct (of lists produced)", lambda s: f"{s['grocery_correct']['k']}/{s['grocery_correct']['n']}"),
        ("Grocery list blocked by exclusion lock", lambda s: str(s["grocery_correct"]["blocked_by_exclusion_lock"])),
        ("Grocery list not produced (plan withheld)", lambda s: str(s["grocery_correct"]["not_produced_plan_withheld"])),
        ("Validator: prod pass / eval fail", lambda s: str(s["validator_agreement"]["prod_pass_eval_fail"])),
        ("Validator: prod fail / eval pass", lambda s: str(s["validator_agreement"]["prod_fail_eval_pass"])),
        ("Median incremental latency s", lambda s: f(s["latency_s"]["median_incremental"])),
        ("Median cumulative latency s", lambda s: f(s["latency_s"]["median_cumulative"])),
        ("Median model latency per call ms", lambda s: f(s["latency_s"]["median_llm_call_ms"])),
        ("Median tokens", lambda s: f"{f(s['tokens']['median_total'])} ({', '.join(s['tokens']['status'])})"),
        ("Cost USD", lambda s: f"{f(s['cost_usd']['total'])} ({', '.join(s['cost_usd']['status'])})"),
        ("Failure rate", lambda s: f"{s['failure_rate']['errors']}/{s['failure_rate']['n']}"),
    ]
    names = [c for c in manifest["configs"] if c in cfgs]
    L += ["## Results by configuration", "", "| Metric | " + " | ".join(names) + " |",
          "|---|" + "---|" * len(names)]
    L += [f"| {label} | " + " | ".join(fn(cfgs[c]) for c in names) + " |" for label, fn in rows]
    from evaluation.metrics import OUTCOMES
    L += ["", "## Outcomes", "", "| Config | " + " | ".join(OUTCOMES) + " |", "|---|" + "---|" * len(OUTCOMES)]
    L += [f"| {c} | " + " | ".join(str(cfgs[c]["outcomes"].get(o, 0)) for o in OUTCOMES) + " |" for c in names]
    if "C" in cfgs and "repair" in cfgs["C"]:
        r = cfgs["C"]["repair"]
        L += ["", "## Repair (configuration C)", "", f"- Rounds distribution: {r['rounds_distribution']}",
              f"- Passed without repair: {r['passed_without_repair']}; rescued by repair: {r['rescued_by_repair']}; "
              f"exhausted (visible failure): {r['exhausted']}",
              f"- Validator hints before → after: {r['hints_before_total']} → {r['hints_after_total']}",
              f"- Round-0 state identical to B (pairing check): {r['round0_equals_B']}"]
    if summary["paired"]:
        L += ["", "## Paired comparisons (feasible + conflicting; scenario = unit, second minus first)", "",
              "| Pair | scenarios | Δ success (mean) | sign-test p (Holm) | Δ |cal dev| % [95% boot CI] | "
              "Δ |prot dev| g [95% boot CI] | Wilcoxon p cal / prot (Holm) |",
              "|---|---|---|---|---|---|---|"]

        def ci(x):
            return f"[{f(x[0])}, {f(x[1])}]" if x else "[n/a]"
        for k, v in summary["paired"].items():
            if not v:
                continue
            s_, c_, p_ = v["success_scenario_level"], v["mean_abs_cal_dev_pct"], v["mean_abs_prot_dev_g"]
            h = v.get("holm_adjusted_p", {})
            L.append(f"| {k} | {v['scenarios']} | {f(s_['mean_diff'])} | {f(s_['sign_test_p'])} ({f(h.get('success'))}) | "
                     f"{f(c_['mean_diff'])} {ci(c_['bootstrap95'])} | {f(p_['mean_diff'])} {ci(p_['bootstrap95'])} | "
                     f"{f((c_['wilcoxon'] or {}).get('p_value'))} / {f((p_['wilcoxon'] or {}).get('p_value'))} "
                     f"({f(h.get('calorie'))} / {f(h.get('protein'))}) |")
    L += ["", "n/a = not measurable for this run (see METRICS_DEFINITION.md §Missing data). Cost is never "
              "reported as 0 when prices or token counts are unknown. Incremental latency = time this configuration "
              "adds after the shared plan (A/A_self: the plan call itself); cumulative = end-to-end."]
    if banner:
        L += ["", banner]
    return "\n".join(L) + "\n"


# ============================================================================ main

def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    p.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    p.add_argument("--scenarios", help="comma-separated scenario ids")
    p.add_argument("--categories", help="comma-separated categories")
    p.add_argument("--limit", type=int)
    p.add_argument("--configs", default=",".join(("A", "B", "C")),
                   help="comma-separated from A,B,C,A_self (default A,B,C)")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--rep-start", type=int, default=1,
                   help="first repetition id (batches: --reps 1 --rep-start 2, ...); ids stay unique across runs")
    p.add_argument("--seed", type=int, help="shuffle the run order with this seed (default: dataset order)")
    p.add_argument("--model", help="live: model label, e.g. gemini-3.8-flash or groq:openai/gpt-oss-120b")
    p.add_argument("--allow-fallbacks", action="store_true", help="live: allow LLM_FALLBACKS (off = one model)")
    p.add_argument("--max-llm-calls", type=int, default=None,
                   help="run-wide model-call budget, enforced before every call (default: 60 live, none dry-run)")
    p.add_argument("--min-call-interval-s", type=float, default=0.0,
                   help="minimum seconds between model-call starts (pacing below the provider RPM; 0 = off)")
    p.add_argument("--nutrition-snapshot", type=Path, help="reuse a frozen nutrition_snapshot.json")
    p.add_argument("--pricing", type=Path, default=DEFAULT_PRICING)
    p.add_argument("--label", default="run")
    p.add_argument("--phase", choices=["dry-run", "pilot", "main", "replication"], default=None,
                   help="study phase recorded in every record (default: dry-run in dry-run mode, else required)")
    p.add_argument("--out-root", type=Path, help="override evaluation/results/<mode>/")
    p.add_argument("--yes-spend-quota", action="store_true", help="required for --mode live")
    p.add_argument("--validate-only", action="store_true")
    p.add_argument("--list", action="store_true", help="list scenarios and exit")
    return p.parse_args(argv)


async def amain(args) -> Path | None:
    from app.config import get_settings  # noqa: F401  (import before any env change is harmless: settings are lazy)
    data = load_dataset(args.dataset.resolve())
    scen = select(data, args.scenarios, args.categories, args.limit)
    if args.list:
        for s in scen:
            print(f"{s['id']:7} {s['category']:24} {s['difficulty']:6} {s['feasibility']:11} {s['title']}")
        return None
    if args.validate_only:
        print(f"dataset OK: {len(data['scenarios'])} scenarios ({args.dataset})")
        return None
    configs = [c.strip() for c in args.configs.split(",") if c.strip()]
    from evaluation.baselines import CONFIGS
    if bad := set(configs) - set(CONFIGS):
        raise SystemExit(f"unknown configs: {sorted(bad)}")
    if args.mode == "live" and not args.yes_spend_quota:
        raise SystemExit("live mode spends real API quota: add --yes-spend-quota to confirm")
    if args.mode == "dry-run":
        args.phase = "dry-run"
    elif args.phase in (None, "dry-run"):
        raise SystemExit("live mode needs --phase pilot, main or replication")
    if args.mode == "live" and args.max_llm_calls is None:
        args.max_llm_calls = 60

    data_kind = "LIVE" if args.mode == "live" else "DRY_RUN_SIMULATED"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = (args.out_root or RESULTS_DIR / ("live" if args.mode == "live" else "dryrun")).resolve()
    out_dir = root / f"{stamp}_{re.sub(r'[^A-Za-z0-9_-]+', '-', args.label)}"
    out_dir.mkdir(parents=True, exist_ok=False)
    pricing_path = args.pricing.resolve()
    snapshot_path = args.nutrition_snapshot.resolve() if args.nutrition_snapshot else None
    dataset_path = args.dataset.resolve()

    model_cfg = configure_environment(args, out_dir)
    from app import db
    from evaluation.baselines import RecordingLookup
    await db.init_db()
    snapshot = json.loads(snapshot_path.read_text()) if snapshot_path else None
    if args.mode == "live":
        from app.nutrition.usda import USDAClient
        lookup = RecordingLookup(USDAClient().get_macros_per_100g, snapshot)
        await usda_preflight(lookup)
    else:
        from tests.fakes import fake_lookup
        lookup = RecordingLookup(fake_lookup, snapshot)
    pricing = json.loads(pricing_path.read_text()) if pricing_path.exists() else {"models": {}}

    if args.rep_start < 1:
        raise SystemExit("--rep-start must be >= 1")
    order = [(s, r) for r in range(args.rep_start, args.rep_start + args.reps) for s in scen]
    if args.seed is not None:
        random.Random(args.seed).shuffle(order)
    manifest = {
        "data_kind": data_kind, "phase": args.phase, "run_label": out_dir.name,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
        "configs": configs, "repetitions": args.reps, "n_scenarios": len(scen),
        "scenario_ids": [s["id"] for s in scen], "run_order": [f"{s['id']}_r{r}" for s, r in order],
        "dataset": {"path": str(dataset_path.relative_to(REPO_ROOT)), "version": data.get("version"),
                    "sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest()},
        "model_config": model_cfg, "git": git_info(), "versions": versions(),
        "repetition_ids": list(range(args.rep_start, args.rep_start + args.reps)),
        "evaluation_code_sha256": evaluation_code_digest(),
        "nutrition_snapshot_source": str(snapshot_path) if snapshot_path else None,
        "production_settings": {"calorie_tolerance": 0.05, "protein_tolerance_g": 10, "max_repair_rounds": 3,
                                "temperatures": {"plan": 0.3, "repair": 0.2}},
        "pricing_file": str(pricing_path), "pricing_models": sorted(pricing.get("models", {})),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"[{data_kind}] writing to {out_dir}")

    ctx = Context(args, out_dir, pricing, lookup, measured=args.mode == "live", data_kind=data_kind)
    records, stopped, group_failures, not_run = [], None, [], []
    for i, (s, rep) in enumerate(order, 1):
        if ctx.max_llm_calls is not None and max(ctx.llm_invocations, ctx.total_llm_calls()) >= ctx.max_llm_calls:
            stopped = f"LLM call budget reached ({ctx.max_llm_calls}) before {s['id']}_r{rep}"
            not_run = [f"{x['id']}_r{r}" for x, r in order[i - 1:]]
            print(stopped)
            break
        t = time.perf_counter()
        try:
            recs = await run_group(ctx, s, rep, configs)
        except Exception as e:  # noqa: BLE001 - logged, kept in the counts, never silently re-run
            group_failures.append({"group": f"{s['id']}_r{rep}", "type": type(e).__name__, "message": redact(str(e))})
            records += [json.loads(json.dumps(r)) for r in
                        _records_for_group(ctx, s["id"], rep)] + ctx.group_failure_records(s, rep, configs, e)
            print(f"  {i:3}/{len(order)} {s['id']}_r{rep}: HARNESS FAILURE {type(e).__name__} (ERROR records written)")
            continue
        records += recs
        print(f"  {i:3}/{len(order)} {s['id']}_r{rep}: " + ", ".join(f"{r['config']}={r['outcome']}" for r in recs)
              + f"  ({time.perf_counter() - t:.1f}s)")
    ctx.records.close()

    from evaluation.metrics import aggregate
    summary = aggregate(records)
    manifest.update(finished_at=datetime.now(timezone.utc).isoformat(), stopped_early=stopped,
                    records=len(records), nutrition_lookups_fetched=lookup.fetched,
                    nutrition_lookup_errors=lookup.errors, harness_group_failures=group_failures,
                    llm_calls_total=ctx.total_llm_calls(), llm_calls_started=ctx.llm_invocations,
                    pacing={"min_call_interval_s": args.min_call_interval_s,
                            "total_paced_wait_s": round(ctx.paced_wait_s, 2)},
                    counts={"expected_records": len(order) * len(configs), "observed_records": len(records),
                            "groups_planned": len(order), "groups_not_run_budget": not_run,
                            "groups_with_harness_failure": [g["group"] for g in group_failures]})
    summary["counts"] = manifest["counts"]
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    (out_dir / "nutrition_snapshot.json").write_text(json.dumps(lookup.table, indent=1, sort_keys=True))
    (out_dir / "summary.json").write_text(json.dumps({"data_kind": data_kind, **summary}, indent=2, default=str))
    (out_dir / "summary.md").write_text(render_markdown(summary, manifest))
    print(f"done: {len(records)} records → {out_dir / 'summary.md'}")
    return out_dir


def main(argv=None) -> None:
    asyncio.run(amain(parse_args(argv)))


if __name__ == "__main__":
    main()
