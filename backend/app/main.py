from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.index import HybridFrameIndex
from app.models import (
    CustomFrameRequest,
    QARequest,
    QAResponse,
    RawFrameInput,
    ScenarioAnalysisResult,
    ScenarioMeta,
    SearchQueryParams,
    Telemetry,
)
from app.pipeline import analyze_frames
from app.qa import answer_followup
from app.scenarios import SCENARIOS, ZONE_COORDS

app = FastAPI(
    title="FlytBase Drone Security Analyst Agent",
    version="1.0.0",
    description="Surprise-gated 3-tier Drone Security Analyst with temporal entity memory, deterministic rules, and hybrid frame indexing.",
)

_default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]
_extra_origins = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
_allow_origins = list(dict.fromkeys(_default_origins + _extra_origins))
_allow_origin_regex = (
    os.getenv(
        "ALLOWED_ORIGIN_REGEX",
        r"^https://drone-security-analyst-agent(-[a-zA-Z0-9-]+)?\.vercel\.app$",
    ).strip()
    or None
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_origin_regex=_allow_origin_regex,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

frame_index = HybridFrameIndex()
# In-memory cache of raw frames (supports live custom frame injection) & threshold-keyed analysis results
_scenario_frames: dict[str, list[RawFrameInput]] = {sid: list(data["frames"]) for sid, data in SCENARIOS.items()}
_analysis_cache: dict[tuple[str, float], ScenarioAnalysisResult] = {}


def _clear_scenario_cache(sid: str) -> None:
    stale = [key for key in _analysis_cache if key[0] == sid]
    for key in stale:
        _analysis_cache.pop(key, None)


def _meta(sid: str) -> ScenarioMeta:
    d = SCENARIOS[sid]
    return ScenarioMeta(
        id=sid,
        name=d["name"],
        subtitle=d["subtitle"],
        badge=d["badge"],
        expected_highlights=d["expected_highlights"],
        frame_count=len(_scenario_frames[sid]),
    )


async def _ensure_analyzed(sid: str, surprise_threshold: float = 0.45, force: bool = False) -> ScenarioAnalysisResult:
    if sid not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario_id: {sid}")
    thr_key = round(float(surprise_threshold), 2)
    cache_key = (sid, thr_key)
    if not force and cache_key in _analysis_cache:
        return _analysis_cache[cache_key]
    frames, alerts, episodes, memory, metrics, summary = await analyze_frames(
        sid, _scenario_frames[sid], surprise_threshold=thr_key
    )
    frame_index.replace_scenario(sid, frames, alerts, episodes)
    res = ScenarioAnalysisResult(
        scenario=_meta(sid),
        summary=summary,
        frames=frames,
        alerts=alerts,
        episodes=episodes,
        entity_memory=memory,
        metrics=metrics,
    )
    _analysis_cache[cache_key] = res
    return res


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "flytbase-drone-security-agent",
        "llm_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "scenarios": len(SCENARIOS),
    }


@app.get("/api/zones")
def list_zones() -> list[dict[str, Any]]:
    return [{"id": k, "lat": v[0], "lon": v[1], "label": v[2]} for k, v in ZONE_COORDS.items()]


@app.get("/api/scenarios", response_model=list[ScenarioMeta])
def list_scenarios() -> list[ScenarioMeta]:
    return [_meta(sid) for sid in SCENARIOS]


@app.post("/api/scenarios/{scenario_id}/analyze", response_model=ScenarioAnalysisResult)
async def analyze_scenario(
    scenario_id: str,
    surprise_threshold: float = Query(default=0.45, ge=0.0, le=1.0),
) -> ScenarioAnalysisResult:
    return await _ensure_analyzed(scenario_id, surprise_threshold=surprise_threshold, force=True)


@app.get("/api/scenarios/{scenario_id}", response_model=ScenarioAnalysisResult)
async def get_scenario(
    scenario_id: str,
    surprise_threshold: float = Query(default=0.45, ge=0.0, le=1.0),
) -> ScenarioAnalysisResult:
    return await _ensure_analyzed(scenario_id, surprise_threshold=surprise_threshold)


@app.post("/api/scenarios/{scenario_id}/reset", response_model=ScenarioAnalysisResult)
async def reset_scenario(scenario_id: str) -> ScenarioAnalysisResult:
    if scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario_id: {scenario_id}")
    _scenario_frames[scenario_id] = list(SCENARIOS[scenario_id]["frames"])
    _clear_scenario_cache(scenario_id)
    return await _ensure_analyzed(scenario_id, force=True)


@app.post("/api/scenarios/{scenario_id}/inject", response_model=ScenarioAnalysisResult)
async def inject_frame(scenario_id: str, payload: CustomFrameRequest) -> ScenarioAnalysisResult:
    if scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario_id: {scenario_id}")
    lat, lon, _ = ZONE_COORDS.get(payload.zone, ZONE_COORDS["courtyard"])
    next_n = len(_scenario_frames[scenario_id]) + 1
    new_frame = RawFrameInput(
        frame_number=next_n,
        description=payload.description,
        telemetry=Telemetry(
            timestamp=payload.timestamp,
            zone=payload.zone,
            lat=lat,
            lon=lon,
            altitude_m=payload.altitude_m,
            battery_pct=payload.battery_pct,
            link_quality_pct=payload.link_quality_pct,
            speed_mps=payload.speed_mps,
        ),
    )
    _scenario_frames[scenario_id].append(new_frame)
    _clear_scenario_cache(scenario_id)
    return await _ensure_analyzed(scenario_id, force=True)


@app.get("/api/search")
async def search_frames(
    scenario_id: str = Query(...),
    q: str = Query(default=""),
    zone: str = Query(default=""),
    object_type: str = Query(default=""),
    time_from: str = Query(default=""),
    time_to: str = Query(default=""),
    severity: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    await _ensure_analyzed(scenario_id)
    params = SearchQueryParams(
        scenario_id=scenario_id,
        q=q or None,
        zone=zone or None,
        object_type=object_type or None,
        time_from=time_from or None,
        time_to=time_to or None,
        severity=severity or None,
        limit=limit,
    )
    return frame_index.search(params)


@app.post("/api/qa", response_model=QAResponse)
async def qa_endpoint(req: QARequest) -> QAResponse:
    res = await _ensure_analyzed(req.scenario_id)
    return await answer_followup(frame_index, req.scenario_id, req.question, res.alerts, res.entity_memory)
