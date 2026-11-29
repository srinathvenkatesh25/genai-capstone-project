"""Ablation configurations, built only from production modules (no app code is changed).

    A       raw LLM plan: the production planner call (planner.generate), nothing after it
    B       A + deterministic portion optimisation (solver.solve_plan) and cooking-time floors
    C       the production LangGraph pipeline up to the approval gate:
            intake -> plan -> solve -> validate <-> repair (<=3) -> consolidate -> approve (pause)
    A_self  optional control: the same planner prompt, except the sentence telling the model that
            software will fix the grams is replaced by an instruction to hit the targets itself

Pairing: A, B and C share ONE planner call per (scenario, repetition). B post-processes that plan,
and C replays it into the graph through `ReplayFirstPlanLLM`, so C's only extra model calls are
repairs. Because the graph's first `solve` is the same deterministic code as B, C's round-0 state
equals B's output; `run_config_c` checks this and records the result.

Safety: C is never resumed past the `approve` interrupt, so the `shop` node cannot run. As a second
lock, `open_site` and `ask` raise `ShoppingDisabledError` if anything calls them.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import evaluation  # noqa: F401  (puts app/backend on sys.path)

from langgraph.checkpoint.memory import InMemorySaver

from app.graph.graph import build_graph, checkpoint_serde
from app.intake.intake import feasibility_warnings, resolve_conflicts
from app.models import GroceryList, MealPlan, MealSpec, ValidationResult
from app.nutrition import solver, timing, validator
from app.nutrition.usda import FoodMacros, MacroLookup, UnknownIngredientError
from app.planner import planner, prompts
from app.shopping import consolidator

CONFIGS = ("A", "B", "C", "A_self")
DEFAULT_CONFIGS = ("A", "B", "C")
CONFIG_DESCRIPTIONS = {
    "A": "Raw LLM meal plan (production planner prompt and call; no post-processing)",
    "B": "A + deterministic portion optimisation (SciPy) + realistic cooking-time floors",
    "C": "Full pipeline: intake, plan, optimisation, validation, up to 3 repair rounds, grocery list; "
         "stops at the human approval gate",
    "A_self": "Control: planner prompt asks the LLM to hit the calorie/protein targets itself; no post-processing",
}

# The one sentence A_self changes. If the production prompt is edited, `self_portion_system` fails
# loudly rather than silently running a different control.
SOFTWARE_SENTENCE = ("Software will fine-tune gram weights afterwards, so pick sensible foods rather than\n"
                     "doing arithmetic.")
SELF_SENTENCE = ("No software will adjust your gram weights afterwards: choose them so that each day's totals "
                 "land within 5% of the calorie target and within 10 g of the protein target.")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def prompt_hash(system: str, user: str) -> str:
    return hashlib.sha256(f"{system}\x00{user}".encode()).hexdigest()[:16]


def plan_hash(plan: MealPlan | None) -> str | None:
    return None if plan is None else hashlib.sha256(plan.model_dump_json().encode()).hexdigest()[:16]


class ShoppingDisabledError(RuntimeError):
    """Raised if anything in the evaluation tries to open Instacart or ask the user a question."""


def forbid_open_site(user_id: str, ask: Any):  # signature of graph.runner.OpenSite
    raise ShoppingDisabledError("evaluation never opens Instacart (open_site was called)")


async def forbid_ask(*_: Any, **__: Any) -> Any:
    raise ShoppingDisabledError("evaluation never answers human-in-the-loop questions (ask was called)")


class PairingError(RuntimeError):
    """The graph asked for a plan that differs from the recorded shared plan."""


# --------------------------------------------------------------------------- nutrition reference

class RecordingLookup:
    """Wraps a MacroLookup and records every answer, so all configurations and the scorer use the
    same nutrition reference data (saved per run as nutrition_snapshot.json).

    `None` in the table means "no USDA entry"; it is replayed as UnknownIngredientError.
    """

    def __init__(self, inner: MacroLookup, snapshot: dict[str, dict | None] | None = None):
        self.inner = inner
        self.table: dict[str, dict | None] = dict(snapshot or {})
        self.fetched = 0
        # Lookups that failed for a reason other than "no entry" (network, HTTP). They are NOT stored in
        # the table, so they are neither replayed nor mistaken for a missing USDA entry.
        self.errors: dict[str, str] = {}

    async def __call__(self, name: str) -> FoodMacros:
        if name in self.table:
            value = self.table[name]
            if value is None:
                raise UnknownIngredientError(name)
            return FoodMacros.model_validate(value)
        self.fetched += 1
        try:
            macros = await self.inner(name)
        except UnknownIngredientError:
            self.table[name] = None
            raise
        self.table[name] = macros.model_dump()
        return macros

    async def ensure(self, plan: MealPlan | None) -> None:
        """Look up every ingredient of a plan so the scorer never sees a name without a decision."""
        if plan is None:
            return
        for day in plan.days:
            for meal in day.meals:
                for ing in meal.ingredients:
                    try:
                        await self(ing.name)
                    except UnknownIngredientError:
                        pass
                    except Exception as e:  # noqa: BLE001 - scored as unresolvable, logged separately
                        self.errors[ing.name] = type(e).__name__


# --------------------------------------------------------------------------- LLM wrappers

class CapturingLLM:
    """Passes calls through and keeps (purpose, prompt hash, reply) for later replay."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.captured: list[tuple[str, str, Any]] = []

    async def structured(self, schema, system, user, *, purpose, run_id=None, temperature=0.3):
        reply = await self.inner.structured(schema, system, user, purpose=purpose, run_id=run_id,
                                            temperature=temperature)
        self.captured.append((purpose, prompt_hash(system, user), reply))
        return reply


class ReplayFirstPlanLLM:
    """Gives the graph the already-generated shared plan for its `plan` calls and forwards every
    other call (repairs) to the real LLM. A prompt mismatch raises PairingError, so C can never
    silently plan from a different prompt than A and B."""

    def __init__(self, inner: Any, plan_replies: list[tuple[str, MealPlan]]):
        self.inner = inner
        self.queue = list(plan_replies)

    async def structured(self, schema, system, user, *, purpose, run_id=None, temperature=0.3):
        if purpose == "plan":
            if not self.queue:
                raise PairingError("the graph asked for more plan calls than were recorded")
            expected, reply = self.queue.pop(0)
            if expected != prompt_hash(system, user):
                raise PairingError("the graph's plan prompt differs from the recorded shared prompt")
            return reply
        return await self.inner.structured(schema, system, user, purpose=purpose, run_id=run_id,
                                           temperature=temperature)


# --------------------------------------------------------------------------- shared plan (A)

@dataclass
class SharedPlan:
    spec: MealSpec                    # after intake conflict resolution (what the planner saw)
    conflicts: list[str]
    warnings: list[str]
    plan: MealPlan | None
    error: BaseException | None
    started_at: str
    finished_at: str
    wall_s: float
    replies: list[tuple[str, MealPlan]] = field(default_factory=list)


async def generate_shared_plan(spec: MealSpec, llm: Any, run_id: str) -> SharedPlan:
    """Configuration A, and the shared input of B and C.

    Intake's deterministic conflict resolution is applied first, exactly as the graph's `intake`
    node does, so the planner prompt is byte-identical to the one C's graph builds.
    """
    resolved, conflicts = resolve_conflicts(spec)
    warnings = conflicts + feasibility_warnings(resolved)
    cap = CapturingLLM(llm)
    started, t0 = now_iso(), time.perf_counter()
    plan, error = None, None
    try:
        plan = await planner.generate(resolved, cap, run_id)
    except Exception as e:  # noqa: BLE001 - recorded and classified by the runner
        error = e
    replies = [(h, r) for purpose, h, r in cap.captured if purpose == "plan"]
    return SharedPlan(resolved, conflicts, warnings, plan, error, started, now_iso(),
                      round(time.perf_counter() - t0, 3), replies)


# --------------------------------------------------------------------------- B

@dataclass
class StageResult:
    plan: MealPlan | None
    started_at: str
    finished_at: str
    wall_s: float
    error: BaseException | None = None
    info: dict[str, Any] = field(default_factory=dict)


async def run_config_b(shared: SharedPlan, lookup: MacroLookup) -> StageResult:
    started, t0 = now_iso(), time.perf_counter()
    try:
        solved, missed = await solver.solve_plan(shared.plan, shared.spec, lookup)
        floored, adjusted = timing.apply_minimums(solved, shared.spec)
    except Exception as e:  # noqa: BLE001
        return StageResult(None, started, now_iso(), round(time.perf_counter() - t0, 3), e)
    return StageResult(floored, started, now_iso(), round(time.perf_counter() - t0, 3),
                       info={"solver_missed_days": missed, "prep_times_raised": adjusted})


# --------------------------------------------------------------------------- C

@dataclass
class PipelineResult(StageResult):
    reached_approval_gate: bool = False
    state_error: str | None = None
    repair_rounds: int = 0
    validation: ValidationResult | None = None
    grocery_list: GroceryList | None = None
    warnings: list[str] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    nodes_visited: list[str] = field(default_factory=list)
    round0_plan_hash: str | None = None


async def _round0_plan(graph, config) -> MealPlan | None:
    """The plan as it stood the first time the graph was about to validate (after the first solve)."""
    snapshots = [s async for s in graph.aget_state_history(config)]
    for snap in reversed(snapshots):  # history is newest-first
        if "validate" in (snap.next or ()):
            return snap.values.get("meal_plan")
    return None


async def run_config_c(original_spec: MealSpec, shared: SharedPlan, llm: Any, lookup: MacroLookup,
                       run_id: str) -> PipelineResult:
    graph = build_graph(InMemorySaver(serde=checkpoint_serde()))
    events: list[dict] = []
    started, t0 = now_iso(), time.perf_counter()

    async def emit(event: dict) -> None:
        slim = {k: v for k, v in event.items() if k not in ("meal_plan", "per_meal", "grocery_list")}
        events.append({"at": now_iso(), "t_s": round(time.perf_counter() - t0, 3), **slim})

    config = {
        "configurable": {
            "thread_id": run_id,
            "llm": ReplayFirstPlanLLM(llm, shared.replies),
            "lookup": lookup,
            "emit": emit,
            "ask": forbid_ask,
            "open_site": forbid_open_site,
        },
        "recursion_limit": 50,
    }
    try:
        result = await graph.ainvoke({"run_id": run_id, "spec": original_spec}, config)
        state = (await graph.aget_state(config)).values
        round0 = await _round0_plan(graph, config)
    except Exception as e:  # noqa: BLE001
        return PipelineResult(None, started, now_iso(), round(time.perf_counter() - t0, 3), e, events=events)

    nodes = [e["node"] for e in events if e.get("type") == "run.progress" and "node" in e]
    if "shop" in nodes:  # cannot happen (never resumed); fail loudly if it ever does
        raise ShoppingDisabledError("the shop node ran during evaluation")
    validation = state.get("validation")
    return PipelineResult(
        plan=state.get("meal_plan"), started_at=started, finished_at=now_iso(),
        wall_s=round(time.perf_counter() - t0, 3),
        reached_approval_gate=bool(result.get("__interrupt__")),
        state_error=state.get("error"), repair_rounds=int(state.get("repair_attempts", 0) or 0),
        validation=validation, grocery_list=state.get("grocery_list"),
        warnings=list(state.get("warnings") or []), events=events, nodes_visited=nodes,
        round0_plan_hash=plan_hash(round0),
    )


# --------------------------------------------------------------------------- A_self

def self_portion_system(spec: MealSpec) -> str:
    system = prompts.planner_system(spec)
    if SOFTWARE_SENTENCE not in system:
        raise RuntimeError("production planner prompt changed: A_self control can no longer be derived")
    return system.replace(SOFTWARE_SENTENCE, SELF_SENTENCE)


async def run_config_a_self(spec: MealSpec, llm: Any, run_id: str) -> StageResult:
    """One call, same schema, temperature and user prompt as the production planner."""
    resolved, _ = resolve_conflicts(spec)
    names = planner.WEEKDAYS[: resolved.days]
    started, t0 = now_iso(), time.perf_counter()
    try:
        reply = await llm.structured(MealPlan, self_portion_system(resolved), prompts.planner_user(names, []),
                                     purpose="plan", run_id=run_id, temperature=0.3)
        plan = MealPlan(days=planner._align(reply, names))
    except Exception as e:  # noqa: BLE001
        return StageResult(None, started, now_iso(), round(time.perf_counter() - t0, 3), e)
    return StageResult(plan, started, now_iso(), round(time.perf_counter() - t0, 3))


# --------------------------------------------------------------------------- shared post-checks

async def production_verdict(plan: MealPlan | None, spec: MealSpec, lookup: MacroLookup) -> dict | None:
    """The production validator's opinion of any plan, recorded next to the independent score."""
    if plan is None:
        return None
    try:
        result = await validator.check(plan, spec, lookup)
    except Exception as e:  # noqa: BLE001 - e.g. USDA unreachable: verdict unavailable, not "failed"
        return {"passed": None, "n_hints": None, "hints": [], "unavailable": type(e).__name__}
    return {"passed": result.passed, "n_hints": len(result.deltas), "hints": result.deltas[:50]}


def build_grocery(plan: MealPlan | None, spec: MealSpec) -> tuple[GroceryList | None, str | None]:
    """Production consolidator applied the same way to every configuration's plan."""
    if plan is None:
        return None, None
    try:
        return consolidator.build(plan, spec), None
    except ValueError as e:  # an excluded ingredient reached the list: the consolidator's second lock
        return None, str(e)


LLMFactory = Callable[[MealSpec, str], Any]
LookupFactory = Callable[[], Awaitable[MacroLookup]]
__all__ = [n for n in dir() if not n.startswith("_")]
