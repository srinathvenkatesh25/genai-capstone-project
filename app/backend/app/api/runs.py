"""REST: start a run, read a run."""

from typing import Any, get_args

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import ValidationError

from app import db
from app.config import get_settings
from app.intake.intake import parse_request
from app.models import MealSpec, NLRunRequest, Retailer

router = APIRouter(prefix="/api/runs")


@router.post("")
async def create_run(request: Request, body: dict[str, Any] = Body(...)) -> dict:
    """Body is a MealSpec, or {"text": "..."} to describe it in words (one LLM call).

    An optional "retailer" ("instacart", the default, or "kroger") picks where the cart is filled.
    """
    state = request.app.state
    body = dict(body)
    retailer = body.pop("retailer", None) or "instacart"
    if retailer not in get_args(Retailer):
        raise HTTPException(422, detail=f"retailer must be one of {', '.join(get_args(Retailer))}")
    if retailer != "instacart" and retailer not in state.deps.open_retailers:
        raise HTTPException(400, detail=f"This server isn't set up to shop at {retailer}.")
    if retailer == "kroger" and not get_settings().kroger_configured:
        raise HTTPException(400, detail="Kroger isn't set up: add KROGER_CLIENT_ID, KROGER_CLIENT_SECRET and "
                                        "KROGER_REDIRECT_URI to app/.env and restart the server.")
    try:
        if "text" in body:
            spec = await parse_request(NLRunRequest.model_validate(body).text, state.deps.make_llm())
        else:
            spec = MealSpec.model_validate(body)
    except ValidationError as e:
        raise HTTPException(422, detail=e.errors(include_url=False, include_context=False)) from e
    run_id = await db.create_run(spec.user_id, spec.model_dump(), retailer)
    state.runner.start(run_id, spec, retailer)
    return {"run_id": run_id, "status": "running", "retailer": retailer, "ws_url": f"/api/runs/{run_id}/events"}


@router.get("/{run_id}")
async def get_run(request: Request, run_id: str) -> dict:
    run = await db.get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    run["open_hitl_event"] = await db.get_open_hitl_event(run_id)
    run["last_seq"] = request.app.state.registry.get(run_id).bus.seq
    run["llm_usage"] = await db.llm_usage(run_id)
    return run
