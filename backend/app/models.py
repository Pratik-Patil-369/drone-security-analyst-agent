from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

Severity = Literal["low", "medium", "high", "critical"]


class Telemetry(BaseModel):
    timestamp: str  # HH:MM:SS or ISO-like HH:MM
    drone_id: str = "DRONE-ALPHA-01"
    zone: str  # main_gate, garage, warehouse, north_perimeter, loading_dock, courtyard
    lat: float
    lon: float
    altitude_m: float = 28.0
    heading_deg: float = 0.0
    speed_mps: float = 0.0
    battery_pct: float = 92.0
    camera_pitch_deg: float = -35.0
    link_quality_pct: float = 98.0


class RawFrameInput(BaseModel):
    frame_number: int = Field(..., ge=1)
    description: str = Field(..., min_length=3)
    telemetry: Telemetry
    objects_hint: list[str] = Field(default_factory=list)


class ExtractedEntity(BaseModel):
    entity_key: str  # e.g., "blue_ford_f150", "person_unknown"
    entity_type: str  # vehicle, person, package, animal, anomaly, drone
    label: str  # "Blue Ford F150"
    action: str = "observed"  # entering, exiting, parked, loitering, climbing, crossing, moving, idle
    visit_count: int = 1
    dwell_seconds: int = 0


class AlertRecord(BaseModel):
    id: str
    scenario_id: str
    frame_number: int
    timestamp: str
    zone: str
    severity: Severity
    rule_id: str
    title: str
    message: str
    recommendation: str
    entity_keys: list[str] = Field(default_factory=list)
    episode_id: Optional[str] = None
    deduplicated: bool = False
    escalated_from: Optional[Severity] = None
    end_timestamp: Optional[str] = None
    end_frame_number: Optional[int] = None


class IndexedFrame(BaseModel):
    id: str
    scenario_id: str
    frame_number: int
    timestamp: str
    zone: str
    description: str
    enriched_caption: str
    objects: list[str] = Field(default_factory=list)
    entities: list[ExtractedEntity] = Field(default_factory=list)
    telemetry: Telemetry
    surprise_score: float = 0.0
    llm_invoked: bool = False
    episode_id: Optional[str] = None
    severity: Literal["none", "low", "medium", "high", "critical"] = "none"
    log_line: str


class EventEpisode(BaseModel):
    episode_id: str
    scenario_id: str
    zone: str
    primary_label: str
    start_time: str
    end_time: str
    start_frame: int
    end_frame: int
    frame_count: int
    dwell_seconds: int
    highest_severity: Literal["none", "low", "medium", "high", "critical"] = "none"
    summary: str


class CascadeMetrics(BaseModel):
    total_frames: int
    llm_frames_processed: int
    edge_skipped_frames: int
    estimated_naive_tokens: int
    estimated_cascade_tokens: int
    token_savings_pct: float
    naive_cost_per_drone_day_usd: float
    cascade_cost_per_drone_day_usd: float
    mode: Literal["gemini", "deterministic_fallback"] = "deterministic_fallback"
    baseline_comparison: dict[str, Any] = Field(default_factory=dict)


class ScenarioMeta(BaseModel):
    id: str
    name: str
    subtitle: str
    badge: str
    expected_highlights: list[str]
    frame_count: int


class ScenarioAnalysisResult(BaseModel):
    scenario: ScenarioMeta
    summary: str
    frames: list[IndexedFrame]
    alerts: list[AlertRecord]
    episodes: list[EventEpisode]
    entity_memory: dict[str, dict[str, Any]]
    metrics: CascadeMetrics


class CustomFrameRequest(BaseModel):
    scenario_id: str = "full_24h"
    description: str = Field(..., min_length=3)
    zone: str = "main_gate"
    timestamp: str = "00:15:00"
    altitude_m: float = 24.0
    battery_pct: float = 78.0
    link_quality_pct: float = 95.0
    speed_mps: float = 2.0


class SearchQueryParams(BaseModel):
    scenario_id: Optional[str] = None
    q: Optional[str] = None
    zone: Optional[str] = None
    object_type: Optional[str] = None
    time_from: Optional[str] = None
    time_to: Optional[str] = None
    severity: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=200)


class QARequest(BaseModel):
    scenario_id: str
    question: str = Field(..., min_length=2)


class QAResponse(BaseModel):
    question: str
    answer: str
    mode: Literal["gemini", "deterministic_fallback"]
    citations: list[dict[str, Any]]
    suggested_followups: list[str]
