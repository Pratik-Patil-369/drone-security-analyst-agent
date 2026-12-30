# FlytBase — Drone Security Analyst Agent

A surprise-gated **3-tier Drone Security Analyst Agent** combining:
1. **Tier-1 Edge Surprise Gate & Entity Extractor** (*SURGE 2025/26* + *EFS ICLR 2026* inspired) — skips redundant steady-state patrol frames and merges consecutive observations into clean **Event Episodes**.
2. **Deterministic Alert Rule Engine** (decoupled from the LLM to avoid hallucinated alarms) + **Temporal Entity Memory** (*VideoAgent2*, NeurIPS 2026) catching repeat vehicles (`Blue Ford F150` 2x) and after-hours loitering dwell times.
3. **Tier-2 Contextual Narrator** (`Gemini 2.5 Flash` when `GEMINI_API_KEY` is set, with a rock-solid **deterministic local fallback**).
4. **Tier-3 Hybrid Frame Index** (SQLite + FTS5 + TF-IDF cosine semantic similarity, *VideoRAG ACL 2025* inspired) powering sub-second search and **grounded Follow-Up Q&A with clickable frame citations**.

## Live Demo
- **Frontend (Vercel):** https://drone-security-analyst-agent-three.vercel.app/
- **Backend API (Render):** https://flytbase-drone-security-api-fh5k.onrender.com (`/health` check)
- *Note:* Render free tier may sleep when idle (~30–50s cold start on first request). If `GEMINI_API_KEY` is not configured, the backend automatically runs in deterministic fallback mode so all alerts, indexing, and cited Q&A remain fully functional.

## Quick Start (Local)

### Backend (FastAPI)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Run tests (10/10 passing):
```bash
cd backend && PYTHONPATH=. .venv/bin/pytest -v
```

### Frontend (React + Vite + TypeScript)
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. API docs live at `http://localhost:8000/docs`.

## Deploy Live (Free Tier)
- **Backend (Render):** Connect repo → `render.yaml` auto-configures `flytbase-drone-security-api`. Optionally set `GEMINI_API_KEY`.
- **Frontend (Vercel):** Set root directory to `frontend`, add env var `VITE_API_URL=https://<your-render-url>.onrender.com`, deploy.

## Key Documents
- [FEATURE_SPEC.md](FEATURE_SPEC.md) — Value proposition & core requirements
- [ARCHITECTURE.md](ARCHITECTURE.md) — Research-informed 3-tier design & 1,000-drone scaling math
- [report/Drone_Security_Analyst_Report.pdf](report/Drone_Security_Analyst_Report.pdf) — Submission PDF report
