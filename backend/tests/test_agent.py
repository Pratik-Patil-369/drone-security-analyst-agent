from __future__ import annotations

import asyncio

from app.index import HybridFrameIndex
from app.models import RawFrameInput, SearchQueryParams, Telemetry
from app.pipeline import analyze_frames
from app.qa import answer_followup
from app.scenarios import SCENARIOS


def _run(coro):
    return asyncio.run(coro)


def test_repeat_vehicle_detected_twice():
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("repeat_vehicle", SCENARIOS["repeat_vehicle"]["frames"])
    )
    assert "blue_ford_f150" in memory
    assert memory["blue_ford_f150"]["visit_count"] == 2
    rep = [a for a in alerts if a.rule_id == "REPEAT_VEHICLE"]
    assert len(rep) == 1
    assert "12:00" in rep[0].timestamp
    assert "2nd visit today" in rep[0].message
    assert any("blue ford f150" in f.log_line.lower() and "12:00" in f.log_line for f in frames)
    assert "Blue Ford F150" in summary


def test_midnight_loitering_alert_and_deduplication():
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("midnight_loitering", SCENARIOS["midnight_loitering"]["frames"])
    )
    loiter_alerts = [a for a in alerts if a.rule_id == "AFTER_HOURS_LOITERING"]
    assert len(loiter_alerts) == 1, f"Expected 1 deduplicated loitering alert, got {len(loiter_alerts)}"
    assert loiter_alerts[0].severity == "critical"
    assert loiter_alerts[0].escalated_from == "high"
    assert "main gate" in loiter_alerts[0].message.lower()
    # Start frame severity & episode severity stay synced with escalated alert
    start_frame = next(f for f in frames if f.frame_number == loiter_alerts[0].frame_number)
    assert start_frame.severity == "critical"
    ep = next(e for e in episodes if e.episode_id == loiter_alerts[0].episode_id)
    assert ep.highest_severity == "critical"
    assert metrics.baseline_comparison["stateless_alerts_without_dedup"] > len(alerts)


def test_negation_and_departure_no_phantom_people():
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("midnight_loitering", SCENARIOS["midnight_loitering"]["frames"])
    )
    # Frame 6 says "no people visible" — must NOT extract a phantom Driver entity
    f6 = next(f for f in frames if f.frame_number == 6)
    assert f6.entities == [], f"Expected empty entities on frame 6, got {f6.entities}"
    assert "all clear" in f6.log_line.lower()
    assert "person_driver" not in memory

    # full_24h Frame 5 says "Main gate now clear after person walks away" — must NOT log active person
    f24, *_ = _run(analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"]))
    f5 = next(f for f in f24 if f.frame_number == 5)
    assert f5.entities == [], f"Expected empty entities on cleared frame 5, got {f5.entities}"


def test_perimeter_breach_critical_alert():
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("perimeter_breach", SCENARIOS["perimeter_breach"]["frames"])
    )
    breach = [a for a in alerts if a.rule_id == "PERIMETER_BREACH"]
    assert len(breach) >= 1
    assert breach[0].severity == "critical"
    assert "lock" in breach[0].recommendation.lower() or "security" in breach[0].recommendation.lower()


def test_normal_patrol_zero_false_alarms_and_cost_savings():
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("normal_patrol", SCENARIOS["normal_patrol"]["frames"])
    )
    assert len(alerts) == 0
    assert metrics.edge_skipped_frames >= 5
    assert metrics.token_savings_pct >= 50.0


def test_threshold_sweep_and_cost_math_reconcile():
    f_low = _run(analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"], surprise_threshold=0.25))[4]
    f_mid = _run(analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"], surprise_threshold=0.45))[4]
    f_hi = _run(analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"], surprise_threshold=0.75))[4]
    assert f_low.llm_frames_processed > f_mid.llm_frames_processed > f_hi.llm_frames_processed
    # Cost/day must reconcile directly with token_savings_pct
    for m in (f_low, f_mid, f_hi):
        expected_day = round(m.naive_cost_per_drone_day_usd * (m.estimated_cascade_tokens / m.estimated_naive_tokens), 2)
        assert m.cascade_cost_per_drone_day_usd == expected_day


def test_ordinal_third_visit_and_out_of_order_inject():
    raw = list(SCENARIOS["full_24h"]["frames"])
    raw.append(
        RawFrameInput(
            frame_number=21,
            description="Blue Ford F150 returning to main gate with headlights off.",
            telemetry=Telemetry(timestamp="00:15:00", zone="main_gate", lat=18.59, lon=73.73, battery_pct=72),
        )
    )
    frames, alerts, episodes, memory, metrics, summary = _run(analyze_frames("full_24h", raw))
    assert memory["blue_ford_f150"]["visit_count"] == 3
    rep_3 = [a for a in alerts if a.rule_id == "REPEAT_VEHICLE" and a.frame_number == 21]
    assert len(rep_3) == 1
    assert "3rd visit today" in rep_3[0].message
    assert any(a.rule_id == "SUSPICIOUS_VEHICLE" and a.frame_number == 21 for a in alerts)


def test_hybrid_index_query_by_object_time_and_safety():
    idx = HybridFrameIndex(":memory:")
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"])
    )
    idx.replace_scenario("full_24h", frames, alerts, episodes)

    # Object search: "truck" & hyphenated "F-150"
    truck_hits = idx.search(SearchQueryParams(scenario_id="full_24h", q="truck"))
    assert len(truck_hits) == 3
    f150_hits = idx.search(SearchQueryParams(scenario_id="full_24h", q="F-150"))
    assert len(f150_hits) == 3

    # Temporal keyword search: "midnight"
    mid_kw = idx.search(SearchQueryParams(scenario_id="full_24h", q="midnight"))
    assert len(mid_kw) >= 4
    assert all(h["zone"] in ("main_gate", "north_perimeter", "warehouse") for h in mid_kw)

    # Safe FTS5 escaping on boolean/injection string
    inj_hits = idx.search(SearchQueryParams(scenario_id="full_24h", q='"truck" OR 1=1'))
    assert all("f150" in h["description"].lower() or "truck" in h["objects"] for h in inj_hits)

    # HH:MM short time-range filter (inclusive through :59)
    midnight_hits = idx.search(
        SearchQueryParams(scenario_id="full_24h", time_from="00:01", time_to="00:03")
    )
    assert len(midnight_hits) == 4

    # Zone filter
    gate_hits = idx.search(SearchQueryParams(scenario_id="full_24h", zone="main_gate"))
    assert all(h["zone"] == "main_gate" for h in gate_hits)


def test_followup_qa_grounded_with_citations():
    idx = HybridFrameIndex(":memory:")
    frames, alerts, episodes, memory, metrics, summary = _run(
        analyze_frames("full_24h", SCENARIOS["full_24h"]["frames"])
    )
    idx.replace_scenario("full_24h", frames, alerts, episodes)

    resp = _run(answer_followup(idx, "full_24h", "Did any vehicle appear more than once?", alerts, memory))
    assert "Ford F150" in resp.answer
    assert len(resp.citations) >= 2

    obj_resp = _run(answer_followup(idx, "full_24h", "What objects were in the video?", alerts, memory))
    assert "truck" in obj_resp.answer.lower() or "person" in obj_resp.answer.lower()

    truck_resp = _run(answer_followup(idx, "full_24h", "Show all truck events", alerts, memory))
    assert [c["frame_number"] for c in truck_resp.citations] == [11, 12, 16]

    bat_resp = _run(answer_followup(idx, "full_24h", "Is the drone battery okay?", alerts, memory))
    assert "17%" in bat_resp.answer
    assert bat_resp.citations[0]["frame_number"] == 20

    cnt_resp = _run(answer_followup(idx, "full_24h", "How many frames are in this patrol?", alerts, memory))
    assert "20 indexed frames" in cnt_resp.answer


def test_health_and_cors_vercel_origins():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["scenarios"] == len(SCENARIOS)
    assert "llm_configured" in body

    for origin in (
        "https://drone-security-analyst-agent-three.vercel.app",
        "https://drone-security-analyst-agent-git-main-pratik.vercel.app",
        "http://localhost:5173",
    ):
        resp = client.get("/health", headers={"Origin": origin})
        assert resp.headers.get("access-control-allow-origin") == origin

    for bad_origin in (
        "https://evil-vercel.app",
        "https://unrelated-attacker.vercel.app",
    ):
        bad = client.get("/health", headers={"Origin": bad_origin})
        assert "access-control-allow-origin" not in bad.headers

    # Threshold cache isolation: analyzing at 0.90 must not overwrite default GET (0.45)
    high = client.post("/api/scenarios/full_24h/analyze?surprise_threshold=0.90")
    assert high.status_code == 200
    default_get = client.get("/api/scenarios/full_24h")
    assert default_get.status_code == 200
    assert default_get.json()["metrics"]["token_savings_pct"] < high.json()["metrics"]["token_savings_pct"]
