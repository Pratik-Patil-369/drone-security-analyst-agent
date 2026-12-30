# Feature Spec: Drone Security Analyst Agent (FlytBase)

## 1. Problem & Value to the Property Owner
Autonomous Drone-in-a-Box (DiAB) deployments turn a single docked drone into a 24/7 perimeter patrol asset. Raw video streams, however, create severe **operator fatigue**: security guards cannot scrub hours of uneventful footage, and naive per-frame object detectors trigger noisy false alarms from shadows, wildlife, or legitimate deliveries.

**Value delivered:**
- **Eliminate blind spots & alarm fatigue:** Correlates live drone telemetry (GPS zone, altitude, heading, battery, camera pitch) with visual frame descriptions to emit **high-precision, deduplicated alerts** with actionable operator recommendations.
- **Cross-frame situational awareness:** Maintains temporal entity memory so the system catches patterns across an entire patrol (*"Blue Ford F150 entered twice — 08:12 & 12:00"* or *"Person loitering at Main Gate for 90s"*).
- **Instant forensic recall:** Indexes every patrol frame by timestamp, zone, detected objects, severity, and semantic text—enabling sub-second lookup and natural-language follow-up Q&A (*"Show all truck events after midnight"*).
- **Edge-cost discipline:** Routes only high-"surprise" (changed/anomalous) keyframes to the expensive LLM/VLM tier, cutting token usage by **31.6–82.9%** depending on patrol density (82.9% on routine quiet patrols, 42.6% on mixed 24h incident patrols, and up to 61.6% at aggressive threshold 0.90 without missing any rule-based alert).

## 2. Key Product Requirements
1. **Simulated Telemetry + Video Ingestion & Dynamic Injection**
   - Ingest paired telemetry (`timestamp`, `drone_id`, `lat/lon`, `altitude_m`, `zone`, `heading_deg`, `battery_pct`, `speed_mps`) and visual frame descriptions across **5 realistic patrol scenarios**, plus a **live custom frame/telemetry injector** for dynamic reviewer testing.
2. **Contextual Analysis, Temporal Memory & Decoupled Alerting**
   - Identify vehicles, people, packages, anomalies, and behaviors with normalized entity keys (e.g., `blue_ford_f150`).
   - Track entity history across frames (appearance count, zone dwell time, repeat visits) to merge consecutive observations into **clean event episodes**.
   - Fire security/safety alerts using a **deterministic rule engine** (after-hours presence, loitering dwell time, restricted perimeter entry, repeat vehicle entry, low-battery/telemetry anomaly)—decoupled from the probabilistic LLM to prevent hallucinated alarms.
3. **Hybrid Frame-by-Frame Index, 1-Sentence Summary & Follow-Up Q&A**
   - Persist indexed frames in SQLite with **FTS5 full-text + structured filters** (time range, zone, object, severity) and **in-process TF-IDF cosine semantic similarity**.
   - Generate a **1-sentence executive AI summary** per patrol scenario.
   - Provide an **Analyst Q&A chat** answering follow-up questions (*"What objects were detected in this patrol?"*, *"Did any vehicle appear more than once?"*, *"What happened after midnight?"*, *"Is the drone battery healthy?"*) with **clickable frame citations**.

## 3. Non-Goals & Deliberate Simplifications
- Video frames are represented as structured text + metadata (with synthesized SVG/visual frame previews in the dashboard) rather than raw 4K RTSP decoding, keeping the live demo fast, GPU-free, and reproducible.
- Authentication is omitted so reviewers can test the deployed link immediately with zero login friction.
- In production, SQLite + TF-IDF swaps cleanly to **TimescaleDB + pgvector/Qdrant** with edge ONNX/YOLO filtering on the dock GPU (Jetson).

## 4. Target Output Examples
- **Log:** `"Blue Ford F150 spotted at garage, 12:00."`
- **Alert:** `"Person loitering at main gate, 00:01 (90s dwell, after-hours)."`
- **Indexed query:** `"show all truck events"` → returns matching frames with exact timestamps, zone, telemetry, and event context.
