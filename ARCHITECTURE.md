# Architecture: 3-Tier Surprise-Gated Drone Security Analyst

## 1. Research-Informed Design Choices
This prototype synthesizes five recent streaming-video and agentic-memory papers into a practical, deployable system:

| Design Choice | Research Inspiration | Why It Matters |
| :--- | :--- | :--- |
| **Tier-1 Surprise Gate** | *SURGE (2025/26)* — surprise-guided token/frame pruning | Skips predictable steady-state patrol frames; invokes LLM only on novel/anomalous keyframes (**82.9% savings on quiet patrols; 42.6% on mixed 24h incident patrols**). |
| **Event Episode Grouping** | *EFS — Event-Anchored Frame Selection (ICLR 2026)* | Groups consecutive similar frames into coherent semantic episodes instead of spamming duplicate per-frame alerts. |
| **Hybrid Structured + Semantic Index** | *VideoRAG (ACL 2025) & Video-RAG (2025)* | Stores visually-aligned telemetry + object metadata alongside searchable embeddings for grounded Q&A with exact frame citations. |
| **Temporal Entity Memory** | *VideoAgent / VideoAgent2 (NeurIPS 2026)* | Tracks entities across the full patrol timeline (repeat vehicle visits, zone dwell time, transitions). |
| **Hot Window + Archived Index** | *StreamingVLM (MIT, 2025) & ReKV (ICLR 2025)* | Decouples continuous stream ingestion from on-demand Q&A so 24/7 feeds don't explode context/memory. |

## 2. End-to-End Pipeline

```text
[Drone Telemetry + Frame Stream (5 Scenarios + Live Custom Injector)]
                          │
                          ▼
   ┌────────────────────────────────────────────────────────┐
   │ Tier 1 — Edge Gate & Entity Extraction (Deterministic) │
   │  • Compute novelty / "surprise" score [0..1]           │
   │  • Extract normalized entities (type, color, make)     │
   │  • Update Temporal Entity Memory (counts, dwell time)  │
   │  • Group consecutive frames into Event Episodes        │
   └──────────────┬──────────────────────────┬──────────────┘
                  │ (always)                 │ (only if surprise >= threshold)
                  ▼                          ▼
   ┌──────────────────────────┐  ┌──────────────────────────┐
   │ Deterministic Rule Engine│  │ Tier 2 — Contextual LLM  │
   │  • After-hours presence  │  │  • Gemini 2.5 Flash      │
   │  • Loitering dwell ≥ 30s │  │    (optional API key)    │
   │  • Restricted perimeter  │  │  • Deterministic local   │
   │  • Repeat vehicle ≥ 2x   │  │    fallback (always on)  │
   │  • Drone battery/link    │  │  • Operator next-steps   │
   └──────────────┬───────────┘  └───────────┬──────────────┘
                  └──────────────┬───────────┘
                                 ▼
   ┌────────────────────────────────────────────────────────┐
   │ Tier 3 — Hybrid Frame Index (SQLite + FTS5 + TF-IDF)   │
   │  • Exact filters: time range, zone, object, severity   │
   │  • Semantic cosine similarity search                   │
   │  • Episode-level 1-sentence executive summary          │
   │  • Grounded Follow-Up Q&A Agent w/ frame citations     │
   └────────────────────────────────────────────────────────┘
                          │
                          ▼
      [FastAPI REST API  →  React + Vite + TS Tactical Dashboard]
```

## 3. Why Decouple the Rule Engine from the LLM?
General-purpose VLMs/LLMs can **hallucinate threats** (confusing shadows/animals for intruders) or **miss hard time/zone constraints**. By enforcing geofence, after-hours (`22:00–05:00`), dwell-time (`≥ 30s`), and repeat-entry (`≥ 2` distinct visits) checks deterministically, **security alerts remain reproducible and auditable**, while the LLM enriches narration, summarizes the full patrol, and answers ad-hoc operator questions.

## 4. Production Scaling Path (1 Drone → 1,000 Drones)
- **Ingestion:** MQTT/Kafka partitioned by `site_id` + `drone_id` (1 frame/sec telemetry = ~1,000 msg/s, trivial for a single broker).
- **Edge Tier 1:** Run lightweight YOLO/ByteTrack + optical-flow/DINO surprise filter on dock-side Jetson Orin Nano so **>85% of empty frames never leave the site**.
- **Cloud Tier 2:** Batch keyframe grids (e.g., 3×3 temporal montages) to VLM workers via async queue; cache repeated background embeddings.
- **Storage Tier 3:** Partitioned **TimescaleDB** (telemetry + event logs) + **pgvector/Qdrant** (CLIP image + text caption embeddings) with hot/warm/cold retention (7d / 90d / S3 archive).
- **Estimated cost math (24h @ 1 FPS = 86,400 frames/drone/day, \$0.15/1M input tokens):**
  - Unified formula used identically in `pipeline.py`, UI KPIs, and PDF report: **340 tokens/checked frame**, **18 tokens/skipped edge metadata summary**.
  - Naive VLM on every frame: **\$4.41/drone/day** → **~\$132,300/month for 1,000 drones**.
  - Surprise-gated cascade (keeping 5–10% keyframes in steady-state fleet operations): **\$0.43–\$0.65/drone/day** → **~85–90% cost savings** + lower alert latency (measured quiet patrol in prototype: **\$0.76/day, 82.9% savings**; mixed incident patrol: **\$2.53/day at threshold 0.45, 42.6% savings**).
