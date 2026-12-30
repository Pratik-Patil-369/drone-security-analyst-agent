from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from app.index import HybridFrameIndex
from app.models import AlertRecord, QAResponse, SearchQueryParams
from app.pipeline import is_after_hours, zone_label

SUGGESTED_FOLLOWUPS = [
    "What objects were detected in this patrol?",
    "Did any vehicle appear more than once?",
    "What happened after midnight?",
    "Summarize the most critical security alerts",
    "Is the drone battery and link healthy?",
]


def _make_citations(frames: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    return [
        {
            "frame_number": f["frame_number"],
            "timestamp": f["timestamp"],
            "zone": f["zone"],
            "zone_label": zone_label(f["zone"]),
            "severity": f["severity"],
            "log_line": f["log_line"],
            "relevance_score": f.get("relevance_score", 1.0),
        }
        for f in frames[:limit]
    ]


def _deterministic_qa(
    question: str,
    all_frames: list[dict[str, Any]],
    matched_frames: list[dict[str, Any]],
    alerts: list[AlertRecord],
    entity_memory: dict[str, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    ql = question.lower()

    # 1. Drone battery / telemetry health
    if any(k in ql for k in ("battery", "link quality", "telemetry", "drone health", "recharge", "low power")):
        low_frames = [
            f for f in all_frames
            if f["telemetry"]["battery_pct"] < 25 or f["telemetry"]["link_quality_pct"] < 80
        ]
        min_bat = min((f["telemetry"]["battery_pct"] for f in all_frames), default=100.0)
        min_link = min((f["telemetry"]["link_quality_pct"] for f in all_frames), default=100.0)
        if low_frames:
            f0 = low_frames[0]
            return (
                f"Battery/link warning detected: lowest reading was {min_bat:.0f}% battery and {min_link:.0f}% link "
                f"at {f0['timestamp'][:5]} ({zone_label(f0['zone'])}). Recommend Return-to-Dock (RTD) recharge.",
                _make_citations(low_frames, 3),
            )
        return (
            f"Drone telemetry stayed healthy across all {len(all_frames)} frames "
            f"(lowest battery {min_bat:.0f}%, lowest link {min_link:.0f}%).",
            _make_citations(all_frames[-1:], 2),
        )

    # 2. Patrol frame count / overview
    if any(k in ql for k in ("how many frame", "total frame", "overview", "summarize patrol", "what happened overall")):
        if not all_frames:
            return "No frames have been indexed in this patrol yet.", []
        span = f"{all_frames[0]['timestamp'][:5]}–{all_frames[-1]['timestamp'][:5]}"
        checked = sum(1 for f in all_frames if f["llm_invoked"])
        skipped = len(all_frames) - checked
        noun = "alert" if len(alerts) == 1 else "alerts"
        return (
            f"This patrol contains {len(all_frames)} indexed frames ({span}): "
            f"{checked} analyzed by AI, {skipped} skipped as quiet, and {len(alerts)} deduplicated security {noun}.",
            _make_citations([f for f in all_frames if f["severity"] != "none"] or all_frames[:2], 5),
        )

    # 3. What objects were detected?
    if any(k in ql for k in ("what object", "list object", "all object", "what was in the", "what did the drone see")):
        counts: dict[str, int] = {}
        for f in all_frames:
            for o in f.get("objects", []):
                counts[o] = counts.get(o, 0) + 1
        if not counts:
            return "No notable objects were detected during this patrol—every frame was clear.", _make_citations(all_frames, 3)
        ordered = ", ".join(f"{k} ({v} frame{'s' if v > 1 else ''})" for k, v in sorted(counts.items(), key=lambda x: -x[1])[:8])
        non_empty = [f for f in all_frames if f.get("objects")]
        return f"Detected objects across {len(all_frames)} indexed frames: {ordered}.", _make_citations(non_empty, 5)

    # 4. Repeat vehicles / how many times
    if any(k in ql for k in ("twice", "more than once", "repeat", "how many times", "return")):
        repeats = [m for m in entity_memory.values() if m["entity_type"] == "vehicle" and m["visit_count"] >= 2]
        if not repeats:
            return "No vehicle made repeat visits in this patrol scenario.", _make_citations(all_frames, 2)
        parts = [
            f"{m['label']} visited {m['visit_count']} times (first seen {m['first_seen'][:5]}, last seen {m['last_seen'][:5]}) across {', '.join(zone_label(z) for z in m['zones_visited'])}"
            for m in repeats
        ]
        cites = [f for f in all_frames if any(e["entity_key"] in {m["entity_key"] for m in repeats} for e in f.get("entities", []))]
        return "Repeat vehicle detections: " + "; ".join(parts) + ".", _make_citations(cites, 5)

    # 5. After midnight / night events
    if any(k in ql for k in ("midnight", "after hours", "after-hours", "night")):
        night_frames = [f for f in all_frames if is_after_hours(f["timestamp"]) and f.get("entities")]
        if not night_frames:
            return "No people or vehicles were detected during after-hours (22:00–05:00) in this patrol.", []
        lines = "; ".join(f"{f['log_line']}" for f in night_frames[:4])
        noun = "frame" if len(night_frames) == 1 else "frames"
        return f"Found {len(night_frames)} active after-hours {noun}: {lines}", _make_citations(night_frames, 5)

    # 6. Critical alerts / summary
    if any(k in ql for k in ("alert", "critical", "threat", "risk", "danger", "incident")):
        if not alerts:
            return "Zero security alerts were raised during this patrol—baseline looks healthy.", _make_citations(all_frames, 2)
        noun = "alert" if len(alerts) == 1 else "alerts"
        lines = "; ".join(f"[{a.severity.upper()}] {a.title} ({a.timestamp[:5]}) — {a.recommendation}" for a in alerts[:4])
        alert_nums = {a.frame_number for a in alerts}
        cites = [f for f in all_frames if f["frame_number"] in alert_nums]
        return f"{len(alerts)} deduplicated {noun} raised: {lines}", _make_citations(cites, 5)

    # 7. Fallback to semantic/lexical matched frames
    if matched_frames:
        snippets = "; ".join(f"Frame #{f['frame_number']} ({f['timestamp'][:5]}): {f['log_line']}" for f in matched_frames[:4])
        noun = "frame" if len(matched_frames) == 1 else "frames"
        return f"Found {len(matched_frames)} matching indexed {noun}: {snippets}", _make_citations(matched_frames, 5)

    return (
        f"I searched all {len(all_frames)} indexed frames for '{question}' and found no direct matches. "
        "Try asking about trucks, dogs, midnight activity, repeat vehicles, battery health, or alerts.",
        [],
    )


async def _gemini_qa_if_configured(
    question: str,
    context_frames: list[dict[str, Any]],
    alerts: list[AlertRecord],
    entity_memory: dict[str, dict[str, Any]],
) -> Optional[str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    ctx_lines = "\n".join(
        f"- Frame {f['frame_number']} [{f['timestamp']}] zone={zone_label(f['zone'])} sev={f['severity']}: {f['description']}"
        for f in context_frames[:10]
    )
    alert_lines = "\n".join(f"- [{a.severity.upper()}] {a.title} at {a.timestamp}: {a.message}" for a in alerts[:8])
    mem_lines = "\n".join(
        f"- {m['label']}: {m['visit_count']} visits, dwell={m['dwell_seconds']}s, times={m['timestamps']}"
        for m in entity_memory.values()
    )
    prompt = (
        "You are a Drone Security Analyst Agent. Answer the operator's question concisely (2-4 sentences) "
        "using ONLY the indexed patrol context below. Cite specific frame numbers and timestamps.\n\n"
        f"Indexed Frames:\n{ctx_lines}\n\n"
        f"Alerts:\n{alert_lines or 'None'}\n\n"
        f"Entity Memory:\n{mem_lines or 'None'}\n\n"
        f"Question: {question}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            return text if text else None
    except Exception:
        return None


async def answer_followup(
    index: HybridFrameIndex,
    scenario_id: str,
    question: str,
    alerts: list[AlertRecord],
    entity_memory: dict[str, dict[str, Any]],
) -> QAResponse:
    all_frames = index.search(SearchQueryParams(scenario_id=scenario_id, limit=200))
    matched_frames = index.search(SearchQueryParams(scenario_id=scenario_id, q=question, limit=8))

    gem_ans = await _gemini_qa_if_configured(question, matched_frames or all_frames, alerts, entity_memory)
    if gem_ans:
        cites = _make_citations(matched_frames or all_frames, 5)
        return QAResponse(
            question=question,
            answer=gem_ans,
            mode="gemini",
            citations=cites,
            suggested_followups=SUGGESTED_FOLLOWUPS,
        )

    ans, cites = _deterministic_qa(question, all_frames, matched_frames, alerts, entity_memory)
    return QAResponse(
        question=question,
        answer=ans,
        mode="deterministic_fallback",
        citations=cites,
        suggested_followups=SUGGESTED_FOLLOWUPS,
    )
