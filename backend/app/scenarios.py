from __future__ import annotations

from app.models import RawFrameInput, Telemetry

# Property coordinate anchor (industrial warehouse & gated estate near Pune)
ZONE_COORDS: dict[str, tuple[float, float, str]] = {
    "main_gate": (18.5912, 73.7389, "Main Gate"),
    "garage": (18.5920, 73.7398, "Garage"),
    "courtyard": (18.5916, 73.7393, "Courtyard"),
    "warehouse": (18.5925, 73.7405, "Warehouse"),
    "loading_dock": (18.5928, 73.7396, "Loading Dock"),
    "north_perimeter": (18.5934, 73.7401, "North Perimeter Fence"),
}


def _f(
    n: int,
    ts: str,
    zone: str,
    desc: str,
    alt: float = 26.0,
    bat: float = 92.0,
    speed: float = 4.0,
    heading: float = 90.0,
    link: float = 98.0,
    hints: list[str] | None = None,
) -> RawFrameInput:
    lat, lon, _ = ZONE_COORDS.get(zone, ZONE_COORDS["courtyard"])
    # Subtle deterministic jitter so flight path draws cleanly on the map
    lat_j = round(lat + ((n % 5) - 2) * 0.000045, 6)
    lon_j = round(lon + (((n * 3) % 5) - 2) * 0.000045, 6)
    return RawFrameInput(
        frame_number=n,
        description=desc,
        objects_hint=hints or [],
        telemetry=Telemetry(
            timestamp=ts,
            zone=zone,
            lat=lat_j,
            lon=lon_j,
            altitude_m=alt,
            heading_deg=heading,
            speed_mps=speed,
            battery_pct=bat,
            camera_pitch_deg=-35.0 if alt > 15 else -50.0,
            link_quality_pct=link,
        ),
    )


def _mk_scenarios() -> dict[str, dict]:
    return {
        "full_24h": {
            "name": "Full 24h Mixed Incident",
            "subtitle": "Combines repeat vehicle entry, midnight loitering, perimeter breach & drone health warning",
            "badge": "Recommended Demo",
            "expected_highlights": [
                "Blue Ford F150 detected twice (08:12 & 12:00) via temporal memory",
                "Person loitering at Main Gate (00:01–00:03) consolidated into 1 critical alert",
                "Perimeter fence climbing attempt triggers immediate critical response",
            ],
            "frames": [
                _f(1, "00:00:30", "courtyard", "Empty courtyard illuminated by floodlights, all doors shut, no motion detected.", 28, 96, 5.2, 45, 99),
                _f(2, "00:01:00", "main_gate", "Unknown person standing still near the main gate looking over the keypad.", 24, 95, 1.0, 180, 98),
                _f(3, "00:01:40", "main_gate", "Same unknown person still loitering at main gate near keypad holding a dark bag.", 22, 95, 0.5, 185, 98),
                _f(4, "00:02:20", "main_gate", "Unknown person paces back and forth at main gate while checking camera angle.", 22, 94, 0.5, 190, 97),
                _f(5, "00:03:00", "main_gate", "Main gate now clear after person walks away along the exterior road.", 25, 94, 4.0, 270, 98),
                _f(6, "02:14:00", "north_perimeter", "Empty north perimeter fence under IR illumination, calm wind, no activity.", 30, 91, 6.0, 0, 97),
                _f(7, "02:14:30", "north_perimeter", "Empty north perimeter fence under IR illumination, calm wind, no activity.", 30, 90, 6.0, 0, 97),
                _f(8, "02:15:00", "north_perimeter", "Intruder climbing over the north perimeter fence carrying a backpack.", 18, 89, 0.0, 15, 96),
                _f(9, "02:15:35", "warehouse", "Intruder running across warehouse walkway toward the side entrance.", 19, 88, 3.0, 110, 96),
                _f(10, "06:30:00", "courtyard", "Sunrise patrol over empty courtyard, normal lighting, zero vehicles present.", 32, 86, 6.5, 90, 99),
                _f(11, "08:12:00", "main_gate", "Blue Ford F150 pickup truck entering through main gate after badge scan.", 25, 84, 3.2, 90, 99),
                _f(12, "08:12:45", "garage", "Blue Ford F150 parked cleanly outside garage bay two.", 24, 83, 0.8, 120, 99),
                _f(13, "09:40:00", "loading_dock", "White delivery van arrives at loading dock and driver unloads two boxes.", 26, 78, 1.5, 220, 98),
                _f(14, "09:42:00", "courtyard", "Empty courtyard midday check, clear visibility, no anomalies.", 32, 74, 6.0, 90, 99),
                _f(15, "09:42:30", "courtyard", "Empty courtyard midday check, clear visibility, no anomalies.", 32, 73, 6.0, 90, 99),
                _f(16, "12:00:00", "garage", "Blue Ford F150 spotted at garage approaching the south bay entrance.", 24, 68, 2.5, 130, 98),
                _f(17, "14:20:00", "warehouse", "Empty warehouse exterior, forklift parked neatly, all shutters locked.", 30, 62, 5.0, 60, 97),
                _f(18, "14:20:30", "warehouse", "Empty warehouse exterior, forklift parked neatly, all shutters locked.", 30, 61, 5.0, 60, 97),
                _f(19, "16:45:00", "loading_dock", "Stray dog crossing the courtyard near loading dock and leaving the property.", 27, 54, 4.5, 240, 97),
                _f(20, "18:10:00", "courtyard", "Empty courtyard at dusk, perimeter lights turning on normally.", 28, 17, 4.0, 90, 72),
            ],
        },
        "repeat_vehicle": {
            "name": "Repeat Vehicle Entry (Blue Ford F150)",
            "subtitle": "Tests temporal entity memory across daytime visits without alert spam",
            "badge": "Temporal Memory",
            "expected_highlights": [
                "Tracks Blue Ford F150 as a single persistent entity across frames",
                "Flags 2nd distinct visit at 12:00 with cross-frame count citation",
                "Surprise gate skips redundant empty courtyard frames",
            ],
            "frames": [
                _f(1, "08:00:00", "main_gate", "Empty main gate with clear driveway and morning sunlight.", 28, 98, 5.0, 90, 99),
                _f(2, "08:00:30", "main_gate", "Empty main gate with clear driveway and morning sunlight.", 28, 98, 5.0, 90, 99),
                _f(3, "08:10:00", "main_gate", "Blue Ford F150 entering main gate heading toward courtyard.", 24, 96, 2.5, 95, 99),
                _f(4, "08:10:40", "garage", "Blue Ford F150 parked in front of garage bay one.", 23, 95, 0.5, 110, 99),
                _f(5, "08:15:00", "main_gate", "Blue Ford F150 exiting main gate onto the public road.", 25, 93, 4.0, 270, 99),
                _f(6, "10:00:00", "courtyard", "Empty courtyard, normal midday shadows, no vehicles.", 30, 90, 6.0, 90, 99),
                _f(7, "10:00:30", "courtyard", "Empty courtyard, normal midday shadows, no vehicles.", 30, 89, 6.0, 90, 99),
                _f(8, "11:59:30", "main_gate", "Red sedan driving past the exterior road without stopping.", 27, 86, 6.0, 270, 98),
                _f(9, "12:00:00", "garage", "Blue Ford F150 spotted at garage returning for a second visit.", 24, 85, 2.0, 115, 98),
                _f(10, "12:01:00", "garage", "Driver exits Blue Ford F150 carrying a parcel toward the warehouse.", 22, 84, 0.5, 120, 98),
            ],
        },
        "midnight_loitering": {
            "name": "Midnight Gate Loitering",
            "subtitle": "After-hours dwell-time rule + episode deduplication stress test",
            "badge": "Alert Rule Test",
            "expected_highlights": [
                "Detects after-hours presence (00:01–00:03) at Main Gate",
                "Accumulates dwell duration ≥ 30s to escalate severity to critical",
                "Merges 4 consecutive frames into 1 clean episode without alert spam",
            ],
            "frames": [
                _f(1, "00:00:00", "courtyard", "Empty dark courtyard under security floodlights, zero movement.", 28, 95, 5.0, 90, 98),
                _f(2, "00:01:00", "main_gate", "Person loitering at main gate standing close to the lock panel.", 22, 94, 0.5, 180, 97),
                _f(3, "00:01:45", "main_gate", "Same person loitering at main gate peeking through the metal bars.", 20, 94, 0.0, 182, 97),
                _f(4, "00:02:30", "main_gate", "Person loitering at main gate using a phone flashlight on the latch.", 19, 93, 0.0, 180, 96),
                _f(5, "00:03:15", "main_gate", "Person quickly leaves main gate walking north along the road.", 22, 92, 2.5, 10, 97),
                _f(6, "00:04:00", "main_gate", "Empty main gate area, lighting steady, no people visible.", 26, 91, 4.0, 90, 98),
            ],
        },
        "perimeter_breach": {
            "name": "Perimeter Fence Breach",
            "subtitle": "Restricted-zone intrusion + rapid escalation across warehouse zones",
            "badge": "Critical Threat",
            "expected_highlights": [
                "Immediate critical alert for climbing north perimeter fence",
                "Correlates intruder moving from fence → warehouse loading dock",
                "Provides concrete dispatch & spotlight operator recommendation",
            ],
            "frames": [
                _f(1, "23:40:00", "north_perimeter", "Empty north perimeter fence, IR camera nominal, no motion.", 29, 92, 5.5, 0, 97),
                _f(2, "23:40:30", "north_perimeter", "Empty north perimeter fence, IR camera nominal, no motion.", 29, 91, 5.5, 0, 97),
                _f(3, "23:41:00", "north_perimeter", "Two silhouettes spotted outside the north perimeter fence inspecting wire.", 22, 90, 1.0, 5, 96),
                _f(4, "23:41:35", "north_perimeter", "Intruder climbing north perimeter fence with a crowbar.", 18, 89, 0.0, 5, 96),
                _f(5, "23:42:10", "warehouse", "Intruder tampering with rear warehouse shutter door.", 17, 88, 0.0, 95, 95),
                _f(6, "23:42:50", "loading_dock", "Black SUV idling outside loading dock without headlights.", 20, 87, 0.5, 210, 95),
            ],
        },
        "normal_patrol": {
            "name": "Normal Quiet Patrol",
            "subtitle": "Verifies surprise gate savings and zero false-positive alerts",
            "badge": "Healthy Baseline",
            "expected_highlights": [
                "0 security alerts raised on routine daytime patrol",
                "High Tier-1 surprise-gate savings (majority of frames skipped)",
                "Non-threatening stray animal logged cleanly without alarm noise",
            ],
            "frames": [
                _f(1, "10:00:00", "courtyard", "Empty courtyard under clear sky, routine sweep nominal.", 30, 99, 6.0, 90, 99),
                _f(2, "10:00:30", "courtyard", "Empty courtyard under clear sky, routine sweep nominal.", 30, 98, 6.0, 90, 99),
                _f(3, "10:01:00", "main_gate", "Empty main gate, barrier closed, clear access road.", 30, 97, 6.0, 180, 99),
                _f(4, "10:01:30", "main_gate", "Empty main gate, barrier closed, clear access road.", 30, 97, 6.0, 180, 99),
                _f(5, "10:02:00", "warehouse", "Empty warehouse roof and walkway, shutters closed.", 32, 96, 6.0, 45, 99),
                _f(6, "10:02:30", "warehouse", "Empty warehouse roof and walkway, shutters closed.", 32, 95, 6.0, 45, 99),
                _f(7, "10:03:00", "garage", "Empty garage driveway, clean perimeter, no vehicles.", 30, 94, 6.0, 120, 99),
                _f(8, "10:03:30", "courtyard", "Small dog walking across courtyard near flowerbed.", 29, 93, 5.0, 200, 99),
            ],
        },
    }


SCENARIOS: dict[str, dict] = _mk_scenarios()
