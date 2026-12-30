from __future__ import annotations

import os
import re
from typing import Any, Optional

import httpx

from app.models import (
    AlertRecord,
    CascadeMetrics,
    EventEpisode,
    ExtractedEntity,
    IndexedFrame,
    RawFrameInput,
    Severity,
)
from app.scenarios import ZONE_COORDS

SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}

COLORS = r"(blue|red|white|black|silver|grey|gray|green|yellow|brown|dark)"
VEHICLE_MODELS = r"(ford f-?150|f150|pickup truck|delivery van|truck|van|suv|sedan|car|motorcycle|bike)"
PERSON_TERMS = r"(intruder|silhouettes?|unknown person|person|driver|people)"
ANIMAL_TERMS = r"(stray dog|small dog|dog|cat|bird|animal)"
THREAT_VERBS = {
    "climbing": ("climbing", "scaling", "jumping over"),
    "tampering": ("tampering", "pry", "crowbar", "breaking", "forcing"),
    "loitering": ("loitering", "standing still", "paces back and forth", "peeking", "checking camera", "flashlight"),
    "exiting": ("exiting", "exits", "leaving", "leaves", "walks away", "walking away"),
    "entering": ("entering", "arrives", "approaching", "returning"),
    "parked": ("parked", "idling"),
}


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def parse_timestamp_seconds(ts: str) -> int:
    parts = [int(p) for p in re.findall(r"\d+", ts)[:3]]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 3600 + parts[1] * 60
    return 0


def is_after_hours(ts: str) -> bool:
    secs = parse_timestamp_seconds(ts)
    hour = (secs // 3600) % 24
    return hour >= 22 or hour < 5


def zone_label(zone: str) -> str:
    return ZONE_COORDS.get(zone, (0.0, 0.0, zone.replace("_", " ").title()))[2]


def detect_action(desc_low: str) -> str:
    for action, keywords in THREAT_VERBS.items():
        if any(k in desc_low for k in keywords):
            return action
    if any(w in desc_low for w in ("running", "crossing", "walking", "driving")):
        return "moving"
    return "observed"


def _strip_negations(desc_low: str) -> str:
    """Remove negated entity mentions so 'no people visible' or 'now clear after person walks away' do not emit phantom detections."""
    cleaned = re.sub(
        r"\b(?:no|zero|without any)\s+(?:unknown\s+)?(?:people|persons?|intruders?|vehicles?|trucks?|cars?|vans?|motion|activity|movement|anomalies|threats?|dogs?|animals?)(?:\s+visible|\s+present|\s+detected)?\b",
        " ",
        desc_low,
    )
    cleaned = re.sub(r"\bnow clear\s+after\b.*$", "now clear", cleaned)
    return cleaned


def extract_entities(description: str, hints: list[str] | None = None) -> tuple[list[ExtractedEntity], list[str]]:
    raw_low = description.lower()
    low = _strip_negations(raw_low)
    entities: list[ExtractedEntity] = []
    objects: list[str] = []
    action = detect_action(low)

    # 1. Vehicles with optional color (e.g., "blue ford f150")
    if "ford f150" in low or "ford f-150" in low or "f150" in low:
        color_match = re.search(rf"\b{COLORS}\s+(?:ford\s+)?f-?150\b", low)
        color = color_match.group(1).title() if color_match else ""
        label = f"{color} Ford F150".strip()
        key = label.lower().replace(" ", "_")
        # "driver exits Blue Ford F150" describes the driver, not the truck leaving
        veh_action = "parked" if "driver exits" in low else action
        entities.append(ExtractedEntity(entity_key=key, entity_type="vehicle", label=label, action=veh_action))
        objects.extend(["truck", label.lower()])
    else:
        for m in re.finditer(rf"(?:\b{COLORS}\s+)?\b{VEHICLE_MODELS}\b", low):
            color = (m.group(1) or "").strip()
            model = m.group(2).strip()
            label = f"{color.title()} {model.title()}".strip()
            key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
            if all(e.entity_key != key for e in entities):
                entities.append(ExtractedEntity(entity_key=key, entity_type="vehicle", label=label, action=action))
            objects.append(model)

    # 2. People
    if any(k in low for k in ("intruder", "silhouette")):
        entities.append(ExtractedEntity(entity_key="person_intruder", entity_type="person", label="Intruder", action=action))
        objects.append("intruder")
    else:
        pm = re.search(rf"\b{PERSON_TERMS}\b", low)
        if pm:
            matched = pm.group(1)
            if "driver" in matched:
                label, key = "Driver", "person_driver"
            elif "people" in matched:
                label, key = "People", "person_group"
            else:
                label, key = "Unknown Person", "person_unknown"
            entities.append(ExtractedEntity(entity_key=key, entity_type="person", label=label, action=action))
            objects.append("person")

    # 3. Animals
    am = re.search(rf"\b{ANIMAL_TERMS}\b", low)
    if am:
        label = am.group(1).title()
        entities.append(
            ExtractedEntity(
                entity_key=f"animal_{label.lower().replace(' ', '_')}",
                entity_type="animal",
                label=label,
                action=action,
            )
        )
        objects.append("dog" if "dog" in label.lower() else label.lower())

    # 4. Packages / tools / objects of interest
    for obj in ("backpack", "dark bag", "crowbar", "boxes", "parcel", "forklift"):
        if obj in low:
            objects.append(obj)

    for h in hints or []:
        if h.lower() not in objects:
            objects.append(h.lower())

    # Deduplicate preserving order
    dedup_objs = list(dict.fromkeys(objects))
    return entities, dedup_objs


def compute_surprise_score(
    frame: RawFrameInput,
    prev_frame: Optional[RawFrameInput],
    entities: list[ExtractedEntity],
    objects: list[str] | None = None,
) -> float:
    """
    SURGE-inspired Tier-1 novelty/surprise score in [0.0, 1.0].
    Calibrated across steady-state, benign activity, routine entries, and security threats
    so the threshold slider produces meaningful cost-vs-recall trade-offs.
    """
    low = frame.description.lower()
    objs = objects or []
    is_empty = (
        any(w in low for w in ("empty", "no motion", "no activity", "zero vehicles", "clear visibility", "nominal", "now clear"))
        and not entities
    )
    if is_empty:
        score = 0.08
        if prev_frame is not None and prev_frame.telemetry.zone != frame.telemetry.zone:
            score += 0.10
        if objs:  # static parked background equipment like a forklift
            score += 0.12
    else:
        ent_types = {e.entity_type for e in entities}
        has_threat_cue = any(
            w in low for w in ("intruder", "climbing", "tampering", "crowbar", "loitering", "idling", "without headlights", "headlights off", "silhouette", "flashlight")
        )
        is_routine_pass = any(w in low for w in ("driving past", "walking across", "crossing", "walks away", "leaves "))
        is_repeat = any(e.entity_type == "vehicle" and e.visit_count >= 2 for e in entities)

        if has_threat_cue:
            score = 0.90
        elif is_after_hours(frame.telemetry.timestamp) and entities:
            score = 0.84
        elif is_repeat:
            score = 0.78
        elif ent_types == {"animal"} or (is_routine_pass and not any(e.entity_type == "person" for e in entities)):
            score = 0.44
        elif any(e.entity_type == "vehicle" for e in entities):
            score = 0.62
        else:
            score = 0.56

        if prev_frame is not None:
            a = set(re.findall(r"[a-z0-9]+", prev_frame.description.lower()))
            b = set(re.findall(r"[a-z0-9]+", low))
            jaccard_dist = 1.0 - (len(a & b) / max(1, len(a | b)))
            score += 0.10 * jaccard_dist
            if prev_frame.telemetry.zone != frame.telemetry.zone:
                score += 0.06
        else:
            score += 0.05

    if frame.telemetry.battery_pct < 20 or frame.telemetry.link_quality_pct < 75:
        score = max(score, 0.74)

    return round(min(1.0, max(0.0, score)), 2)


def _deterministic_narrate(
    frame: RawFrameInput,
    entities: list[ExtractedEntity],
    alerts: list[AlertRecord],
) -> str:
    z = zone_label(frame.telemetry.zone)
    if alerts:
        top = max(alerts, key=lambda a: SEVERITY_RANK[a.severity])
        return f"[{top.severity.upper()}] {top.message} — {top.recommendation}"
    if not entities:
        if frame.telemetry.battery_pct < 20 or frame.telemetry.link_quality_pct < 75:
            return (
                f"Telemetry warning at {z} ({frame.telemetry.timestamp}): "
                f"battery {frame.telemetry.battery_pct:.0f}%, link {frame.telemetry.link_quality_pct:.0f}%."
            )
        return f"Routine check at {z} ({frame.telemetry.timestamp}) at {frame.telemetry.altitude_m:.0f}m AGL: area clear, no threats detected."
    names = ", ".join(f"{e.label} ({e.action})" for e in entities)
    return f"At {z} ({frame.telemetry.timestamp}), observed {names}. Telemetry nominal (alt {frame.telemetry.altitude_m:.0f}m, battery {frame.telemetry.battery_pct:.0f}%)."


async def _gemini_narrate_if_configured(
    frame: RawFrameInput,
    entities: list[ExtractedEntity],
    alerts: list[AlertRecord],
) -> Optional[str]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    prompt = (
        "You are a concise drone security analyst. Write 1 crisp operational sentence "
        "(max 32 words) summarizing the scene, context, and recommended action if any.\n"
        f"Time: {frame.telemetry.timestamp} | Zone: {zone_label(frame.telemetry.zone)} | "
        f"Altitude: {frame.telemetry.altitude_m}m | Battery: {frame.telemetry.battery_pct}%\n"
        f"Frame: {frame.description}\n"
        f"Entities: {[e.label for e in entities]} | Alerts: {[a.title for a in alerts]}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            return text if text else None
    except Exception:
        return None


def _max_sev(a: str, b: str) -> str:
    return a if SEVERITY_RANK.get(a, 0) >= SEVERITY_RANK.get(b, 0) else b


async def analyze_frames(
    scenario_id: str,
    raw_frames: list[RawFrameInput],
    surprise_threshold: float = 0.45,
) -> tuple[list[IndexedFrame], list[AlertRecord], list[EventEpisode], dict[str, dict[str, Any]], CascadeMetrics, str]:
    indexed: list[IndexedFrame] = []
    alerts: list[AlertRecord] = []
    episodes: list[EventEpisode] = []
    entity_memory: dict[str, dict[str, Any]] = {}

    prev_frame: Optional[RawFrameInput] = None
    active_episode: Optional[EventEpisode] = None
    active_alert_by_rule_zone: dict[str, AlertRecord] = {}
    llm_count = 0
    used_gemini = False
    has_gemini_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
    stateless_raw_count = 0

    for frame in sorted(raw_frames, key=lambda x: x.frame_number):
        entities, objects = extract_entities(frame.description, frame.objects_hint)
        ts = frame.telemetry.timestamp
        ts_sec = parse_timestamp_seconds(ts)
        zone = frame.telemetry.zone
        zname = zone_label(zone)
        after_hrs = is_after_hours(ts)
        low = frame.description.lower()
        is_health_issue = frame.telemetry.battery_pct < 20 or frame.telemetry.link_quality_pct < 75

        # Update temporal entity memory (detect repeat visits & dwell time)
        for ent in entities:
            mem = entity_memory.get(ent.entity_key)
            if mem is None:
                mem = {
                    "entity_key": ent.entity_key,
                    "label": ent.label,
                    "entity_type": ent.entity_type,
                    "visit_count": 1,
                    "first_seen": ts,
                    "last_seen": ts,
                    "last_sec": ts_sec,
                    "last_zone": zone,
                    "dwell_seconds": 0,
                    "zones_visited": [zone],
                    "timestamps": [ts],
                }
                entity_memory[ent.entity_key] = mem
            else:
                gap = ts_sec - mem["last_sec"]
                # Handle next-day / out-of-order injected timestamps cleanly
                wrapped_gap = gap + 86400 if gap < -600 else gap
                is_distinct_visit = (
                    wrapped_gap > 600
                    or (ent.action == "entering" and wrapped_gap > 120)
                    or "returning" in low
                    or "second visit" in low
                )
                if is_distinct_visit and ent.action != "exiting" and "driver exits" not in low:
                    mem["visit_count"] += 1
                    mem["dwell_seconds"] = 0
                elif 0 < gap <= 300 and mem["last_zone"] == zone and ent.action != "exiting":
                    mem["dwell_seconds"] += gap
                mem["last_seen"] = ts
                mem["last_sec"] = ts_sec
                mem["last_zone"] = zone
                if zone not in mem["zones_visited"]:
                    mem["zones_visited"].append(zone)
                mem["timestamps"].append(ts)

            ent.visit_count = mem["visit_count"]
            ent.dwell_seconds = mem["dwell_seconds"]

        # EFS-inspired Episode Grouping
        primary_label = (
            entities[0].label
            if entities
            else ("Telemetry Warning" if is_health_issue else "Routine Clear")
        )
        ep_gap = ts_sec - parse_timestamp_seconds(active_episode.end_time) if active_episode else 9999
        if (
            active_episode is not None
            and active_episode.zone == zone
            and active_episode.primary_label == primary_label
            and 0 <= ep_gap <= 300
        ):
            active_episode.end_time = ts
            active_episode.end_frame = frame.frame_number
            active_episode.frame_count += 1
            active_episode.dwell_seconds = max(0, ts_sec - parse_timestamp_seconds(active_episode.start_time))
            ep_id = active_episode.episode_id
        else:
            ep_id = f"ep_{scenario_id}_{len(episodes) + 1:03d}"
            active_episode = EventEpisode(
                episode_id=ep_id,
                scenario_id=scenario_id,
                zone=zone,
                primary_label=primary_label,
                start_time=ts,
                end_time=ts,
                start_frame=frame.frame_number,
                end_frame=frame.frame_number,
                frame_count=1,
                dwell_seconds=0,
                highest_severity="none",
                summary=f"{primary_label} at {zname} ({ts[:5]})",
            )
            episodes.append(active_episode)

        # Deterministic Rule Engine (decoupled from LLM to prevent hallucinated alarms)
        frame_alerts: list[AlertRecord] = []

        def emit_alert(rule_id: str, severity: Severity, title: str, msg: str, rec: str, ekeys: list[str]) -> None:
            dedup_key = f"{rule_id}:{zone}:{ep_id}"
            existing = active_alert_by_rule_zone.get(dedup_key)
            if existing is not None:
                if SEVERITY_RANK[severity] > SEVERITY_RANK[existing.severity]:
                    existing.escalated_from = existing.severity
                    existing.severity = severity
                    existing.title = title
                existing.message = msg
                existing.recommendation = rec
                existing.end_timestamp = ts
                existing.end_frame_number = frame.frame_number
                existing.deduplicated = True
                # Keep frame_alerts aware of the active alert for accurate escalation display
                frame_alerts.append(existing)
                return
            rec_obj = AlertRecord(
                id=f"alt_{scenario_id}_{len(alerts) + 1:03d}",
                scenario_id=scenario_id,
                frame_number=frame.frame_number,
                timestamp=ts,
                zone=zone,
                severity=severity,
                rule_id=rule_id,
                title=title,
                message=msg,
                recommendation=rec,
                entity_keys=ekeys,
                episode_id=ep_id,
                end_timestamp=ts,
                end_frame_number=frame.frame_number,
            )
            alerts.append(rec_obj)
            frame_alerts.append(rec_obj)
            active_alert_by_rule_zone[dedup_key] = rec_obj

        person_ents = [e for e in entities if e.entity_type == "person" and e.action != "exiting"]
        # Fair baseline comparison: count naive per-frame rule firings without episode deduplication
        if any(w in low for w in ("climbing", "scaling", "crowbar", "tampering")):
            stateless_raw_count += 1
        if person_ents and after_hrs and not any(w in low for w in ("climbing", "scaling", "crowbar", "tampering")):
            stateless_raw_count += 1
        if any(e.entity_type == "vehicle" for e in entities) and after_hrs and ("idling" in low or "without headlights" in low or "headlights off" in low):
            stateless_raw_count += 1
        if any(e.entity_type == "vehicle" and e.visit_count >= 2 and e.action != "exiting" and "driver exits" not in low for e in entities):
            stateless_raw_count += 1
        if is_health_issue:
            stateless_raw_count += 1

        # Rule 1: Perimeter climbing / tampering / intrusion
        breach_fired = False
        if any(w in low for w in ("climbing", "scaling", "crowbar", "tampering")):
            breach_fired = True
            emit_alert(
                "PERIMETER_BREACH",
                "critical",
                f"Perimeter breach / tampering at {zname}",
                f"Intruder detected attempting breach at {zname}, {ts[:5]}.",
                "Lock all warehouse doors, turn on drone spotlight/siren, and dispatch on-site security immediately.",
                [e.entity_key for e in entities],
            )

        # Rule 2: After-hours person / loitering
        if person_ents and after_hrs and not breach_fired:
            max_dwell = max(e.dwell_seconds for e in person_ents)
            if any(w in low for w in ("loitering", "standing still", "paces", "peeking", "flashlight")) or max_dwell >= 30:
                sev: Severity = "critical" if max_dwell >= 30 or "flashlight" in low else "high"
                dwell_note = f" ({max_dwell}s dwell)" if max_dwell > 0 else ""
                emit_alert(
                    "AFTER_HOURS_LOITERING",
                    sev,
                    f"Person loitering at {zname}",
                    f"Person loitering at {zname.lower()}, {ts[:5]}{dwell_note}.",
                    "Keep drone hovering at 18m with spotlight locked on target; alert night guard to verify identity via intercom.",
                    [e.entity_key for e in person_ents],
                )
            elif "silhouette" in low or "intruder" in low:
                emit_alert(
                    "AFTER_HOURS_PERSON",
                    "high",
                    f"Unauthorized after-hours presence at {zname}",
                    f"Unidentified person spotted at {zname.lower()}, {ts[:5]} (after-hours).",
                    "Switch to IR tracking and alert patrol supervisor.",
                    [e.entity_key for e in person_ents],
                )

        # Rule 3: After-hours idling suspicious vehicle
        if any(e.entity_type == "vehicle" for e in entities) and after_hrs and (
            "idling" in low or "without headlights" in low or "headlights off" in low
        ):
            emit_alert(
                "SUSPICIOUS_VEHICLE",
                "high",
                f"Unlit idling vehicle at {zname}",
                f"Suspicious vehicle observed at {zname.lower()}, {ts[:5]} (after-hours, headlights off/idling).",
                "Capture zoomed plate frame and cross-check with authorized dispatch manifest.",
                [e.entity_key for e in entities if e.entity_type == "vehicle"],
            )

        # Rule 4: Repeat vehicle entry across patrol timeline
        for ent in entities:
            if (
                ent.entity_type == "vehicle"
                and ent.visit_count >= 2
                and ent.action in ("entering", "parked", "observed")
                and "driver exits" not in low
            ):
                prev_ts = entity_memory[ent.entity_key]["timestamps"][0][:5]
                emit_alert(
                    "REPEAT_VEHICLE",
                    "medium",
                    f"Repeat vehicle entry: {ent.label} ({ent.visit_count}x)",
                    f"{ent.label} spotted at {zname.lower()}, {ts[:5]} — {_ordinal(ent.visit_count)} visit today (first seen {prev_ts}).",
                    "Verify delivery/visitor log matches scheduled re-entry; no escalation needed if authorized.",
                    [ent.entity_key],
                )

        # Rule 5: Drone telemetry health
        if is_health_issue:
            emit_alert(
                "DRONE_HEALTH",
                "medium",
                "Low battery / degraded link telemetry",
                f"Drone battery at {frame.telemetry.battery_pct:.0f}% (link {frame.telemetry.link_quality_pct:.0f}%) at {ts[:5]}.",
                "Trigger Return-to-Dock (RTD) recharge cycle and hand over sector to standby dock if available.",
                [],
            )

        # Tier-1 Surprise Gate
        surprise = compute_surprise_score(frame, prev_frame, entities, objects)
        llm_invoked = surprise >= surprise_threshold or bool(frame_alerts)
        if llm_invoked:
            llm_count += 1
            gem = await _gemini_narrate_if_configured(frame, entities, frame_alerts) if has_gemini_key else None
            if gem:
                used_gemini = True
                caption = gem
            else:
                caption = _deterministic_narrate(frame, entities, frame_alerts)
        else:
            caption = (
                f"Skipped by edge filter (activity {surprise:.2f} < {surprise_threshold:.2f}): "
                f"{zname} unchanged, no alerts triggered."
            )

        # Determine highest frame severity
        frame_sev = "none"
        for a in frame_alerts:
            frame_sev = _max_sev(frame_sev, a.severity)
        active_episode.highest_severity = _max_sev(active_episode.highest_severity, frame_sev)
        if active_episode.frame_count == 1:
            active_episode.summary = f"{primary_label} at {zname} ({active_episode.start_time[:5]}, single frame)"
        else:
            dwell_part = f", {active_episode.dwell_seconds}s dwell" if active_episode.dwell_seconds > 0 else ""
            active_episode.summary = (
                f"{primary_label} at {zname} ({active_episode.start_time[:5]}–{active_episode.end_time[:5]}, "
                f"{active_episode.frame_count} frames{dwell_part})"
            )

        # Concise canonical log line matching FlytBase example style
        if entities:
            log_line = f"{entities[0].label} spotted at {zname.lower()}, {ts[:5]}."
        elif is_health_issue:
            log_line = f"Low battery ({frame.telemetry.battery_pct:.0f}%) / link ({frame.telemetry.link_quality_pct:.0f}%) at {zname.lower()}, {ts[:5]}."
        else:
            log_line = f"All clear at {zname.lower()}, {ts[:5]}."

        indexed.append(
            IndexedFrame(
                id=f"frm_{scenario_id}_{frame.frame_number:03d}",
                scenario_id=scenario_id,
                frame_number=frame.frame_number,
                timestamp=ts,
                zone=zone,
                description=frame.description,
                enriched_caption=caption,
                objects=objects,
                entities=entities,
                telemetry=frame.telemetry,
                surprise_score=surprise,
                llm_invoked=llm_invoked,
                episode_id=ep_id,
                severity=frame_sev,  # type: ignore[arg-type]
                log_line=log_line,
            )
        )
        prev_frame = frame

    # Sync escalated alert severity onto its starting frame so Alerts, HUD, Timeline & Episodes never contradict each other
    alert_by_start_frame: dict[int, AlertRecord] = {a.frame_number: a for a in alerts}
    for fr in indexed:
        a = alert_by_start_frame.get(fr.frame_number)
        if a and SEVERITY_RANK[a.severity] > SEVERITY_RANK[fr.severity]:
            fr.severity = a.severity
            if a.escalated_from:
                fr.enriched_caption = (
                    f"[{a.severity.upper()} · escalated from {a.escalated_from.upper()}] "
                    f"{a.message} — {a.recommendation}"
                )

    # Compute cascade cost & token savings vs naive per-frame VLM baseline
    # Formula shared identically across API, UI, ARCHITECTURE.md, and PDF report:
    #   Naive: 340 tokens/frame | Cascade: 340 tokens/checked frame + 18 tokens/skipped frame @ $0.15/1M input tokens
    total = len(indexed)
    naive_tokens = total * 340
    cascade_tokens = llm_count * 340 + (total - llm_count) * 18
    savings = round((1.0 - cascade_tokens / max(1, naive_tokens)) * 100.0, 1)

    naive_day = round(86400 * 340 / 1_000_000 * 0.15, 2)  # $4.41/drone/day
    cascade_ratio = cascade_tokens / max(1, naive_tokens)
    cascade_day = round(naive_day * cascade_ratio, 2)

    metrics = CascadeMetrics(
        total_frames=total,
        llm_frames_processed=llm_count,
        edge_skipped_frames=total - llm_count,
        estimated_naive_tokens=naive_tokens,
        estimated_cascade_tokens=cascade_tokens,
        token_savings_pct=savings,
        naive_cost_per_drone_day_usd=naive_day,
        cascade_cost_per_drone_day_usd=cascade_day,
        mode="gemini" if used_gemini else "deterministic_fallback",
        baseline_comparison={
            "stateless_alerts_without_dedup": max(len(alerts), stateless_raw_count),
            "episode_dedup_alerts": len(alerts),
        },
    )

    summary = build_one_sentence_summary(indexed, alerts, entity_memory)
    return indexed, alerts, episodes, entity_memory, metrics, summary


def build_one_sentence_summary(
    frames: list[IndexedFrame],
    alerts: list[AlertRecord],
    entity_memory: dict[str, dict[str, Any]],
) -> str:
    if not frames:
        return "No patrol frames ingested yet."
    start_t = frames[0].timestamp[:5]
    end_t = frames[-1].timestamp[:5]
    crit = sum(1 for a in alerts if a.severity == "critical")
    high = sum(1 for a in alerts if a.severity == "high")
    med = sum(1 for a in alerts if a.severity == "medium")
    repeats = [m["label"] for m in entity_memory.values() if m["entity_type"] == "vehicle" and m["visit_count"] >= 2]

    if not alerts:
        return f"Routine patrol ({start_t}–{end_t}) across {len(frames)} indexed frames completed cleanly with zero security alerts."

    parts: list[str] = []
    if crit:
        parts.append(f"{crit} critical")
    if high:
        parts.append(f"{high} high")
    if med:
        parts.append(f"{med} medium")
    if len(parts) == 2:
        sev_str = f"{parts[0]} and {parts[1]}"
    elif len(parts) > 2:
        sev_str = ", ".join(parts[:-1]) + f", and {parts[-1]}"
    else:
        sev_str = parts[0]
    noun = "alert" if len(alerts) == 1 else "alerts"
    rep_str = f", including repeat entry by {', '.join(repeats)}" if repeats else ""
    return f"Between {start_t} and {end_t}, the drone indexed {len(frames)} frames and raised {sev_str} {noun}{rep_str}."
