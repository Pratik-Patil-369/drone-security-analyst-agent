from __future__ import annotations

import json
import math
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from app.models import AlertRecord, EventEpisode, IndexedFrame, SearchQueryParams

DB_PATH = Path(os.getenv("DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "drone_index.db")))

STOP_WORDS = {
    "a", "an", "the", "and", "or", "not", "of", "to", "in", "on", "at", "by", "for",
    "is", "are", "was", "were", "be", "been", "with", "from", "that", "this", "it",
    "show", "all", "list", "find", "me", "what", "which", "who", "when", "where",
    "how", "many", "did", "does", "do", "any", "there", "were", "has", "have",
    "events", "event", "frames", "frame", "video", "patrol", "happened", "detected",
    "spotted", "okay", "ok", "near", "about", "tell",
}

FTS_OPERATORS = {"and", "or", "not", "near"}


def _normalize_query(text: str) -> str:
    # Normalize common vehicle/model variants like "F-150" -> "f150"
    norm = text.lower()
    norm = re.sub(r"\bf[\s-]+150\b", "f150", norm)
    norm = re.sub(r"\bafter[\s-]+hours\b", "afterhours", norm)
    return norm


def _tokenize(text: str, drop_stopwords: bool = True) -> list[str]:
    norm = _normalize_query(text)
    toks = [t for t in re.findall(r"[a-z0-9]+", norm) if len(t) > 1]
    if drop_stopwords:
        filtered = [t for t in toks if t not in STOP_WORDS]
        if filtered:
            return filtered
    return toks


def _normalize_time_bound(ts: Optional[str], is_end: bool = False) -> Optional[str]:
    if not ts:
        return None
    s = ts.strip()
    if re.fullmatch(r"\d{2}:\d{2}", s):
        return f"{s}:59" if is_end else f"{s}:00"
    return s


def _cosine(a: Counter[str], b: Counter[str], idf: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    num = sum(a[t] * b[t] * (idf.get(t, 1.0) ** 2) for t in common)
    da = math.sqrt(sum((v * idf.get(t, 1.0)) ** 2 for t, v in a.items()))
    db = math.sqrt(sum((v * idf.get(t, 1.0)) ** 2 for t, v in b.items()))
    if da == 0 or db == 0:
        return 0.0
    return num / (da * db)


class HybridFrameIndex:
    """
    Tier-3 Hybrid Index combining:
      1. SQLite structured metadata (scenario, timestamp, zone, objects, severity)
      2. SQLite FTS5 lexical index (with safe operator escaping + scenario scoping)
      3. In-process TF-IDF cosine semantic similarity (VideoRAG-style grounding)
    Swap path for production: TimescaleDB + pgvector/Qdrant.
    """

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS frames (
                id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                frame_number INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                zone TEXT NOT NULL,
                objects_json TEXT NOT NULL,
                entities_json TEXT NOT NULL,
                telemetry_json TEXT NOT NULL,
                description TEXT NOT NULL,
                enriched_caption TEXT NOT NULL,
                surprise_score REAL NOT NULL,
                llm_invoked INTEGER NOT NULL,
                episode_id TEXT,
                severity TEXT NOT NULL,
                log_line TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_frames_scenario ON frames(scenario_id, frame_number);
            CREATE INDEX IF NOT EXISTS idx_frames_zone ON frames(scenario_id, zone);
            CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(scenario_id, timestamp);

            CREATE TABLE IF NOT EXISTS alerts (
                id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                frame_number INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                zone TEXT NOT NULL,
                severity TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                entity_keys_json TEXT NOT NULL,
                episode_id TEXT,
                deduplicated INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS episodes (
                episode_id TEXT PRIMARY KEY,
                scenario_id TEXT NOT NULL,
                zone TEXT NOT NULL,
                primary_label TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                start_frame INTEGER NOT NULL,
                end_frame INTEGER NOT NULL,
                frame_count INTEGER NOT NULL,
                dwell_seconds INTEGER NOT NULL,
                highest_severity TEXT NOT NULL,
                summary TEXT NOT NULL
            );
            """
        )
        try:
            cur.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(
                    frame_id UNINDEXED,
                    scenario_id UNINDEXED,
                    search_text
                );
                """
            )
            self._has_fts = True
        except sqlite3.OperationalError:
            self._has_fts = False
        self.conn.commit()

    def replace_scenario(
        self,
        scenario_id: str,
        frames: list[IndexedFrame],
        alerts: list[AlertRecord],
        episodes: list[EventEpisode],
    ) -> None:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM frames WHERE scenario_id = ?", (scenario_id,))
        cur.execute("DELETE FROM alerts WHERE scenario_id = ?", (scenario_id,))
        cur.execute("DELETE FROM episodes WHERE scenario_id = ?", (scenario_id,))
        if self._has_fts:
            cur.execute("DELETE FROM frames_fts WHERE scenario_id = ?", (scenario_id,))

        for fr in frames:
            cur.execute(
                """
                INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fr.id,
                    fr.scenario_id,
                    fr.frame_number,
                    fr.timestamp,
                    fr.zone,
                    json.dumps(fr.objects),
                    json.dumps([e.model_dump() for e in fr.entities]),
                    json.dumps(fr.telemetry.model_dump()),
                    fr.description,
                    fr.enriched_caption,
                    fr.surprise_score,
                    int(fr.llm_invoked),
                    fr.episode_id,
                    fr.severity,
                    fr.log_line,
                ),
            )
            if self._has_fts:
                hour = int(fr.timestamp[:2]) if fr.timestamp[:2].isdigit() else 12
                time_tags = "midnight night afterhours" if ((hour >= 22 or hour < 5) and bool(fr.entities)) else "daytime"
                search_blob = " ".join(
                    [
                        fr.description,
                        fr.enriched_caption,
                        fr.zone.replace("_", " "),
                        " ".join(fr.objects),
                        fr.timestamp,
                        fr.log_line,
                        time_tags,
                        "vehicle" if any(e.entity_type == "vehicle" for e in fr.entities) else "",
                        "animal" if any(e.entity_type == "animal" for e in fr.entities) else "",
                        "person" if any(e.entity_type == "person" for e in fr.entities) else "",
                        "f150" if "f150" in fr.description.lower() or "f-150" in fr.description.lower() else "",
                    ]
                )
                cur.execute(
                    "INSERT INTO frames_fts(frame_id, scenario_id, search_text) VALUES (?, ?, ?)",
                    (fr.id, fr.scenario_id, search_blob),
                )

        for a in alerts:
            cur.execute(
                """
                INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    a.id,
                    a.scenario_id,
                    a.frame_number,
                    a.timestamp,
                    a.zone,
                    a.severity,
                    a.rule_id,
                    a.title,
                    a.message,
                    a.recommendation,
                    json.dumps(a.entity_keys),
                    a.episode_id,
                    int(a.deduplicated),
                ),
            )

        for ep in episodes:
            cur.execute(
                """
                INSERT INTO episodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ep.episode_id,
                    ep.scenario_id,
                    ep.zone,
                    ep.primary_label,
                    ep.start_time,
                    ep.end_time,
                    ep.start_frame,
                    ep.end_frame,
                    ep.frame_count,
                    ep.dwell_seconds,
                    ep.highest_severity,
                    ep.summary,
                ),
            )

        self.conn.commit()

    def search(self, params: SearchQueryParams) -> list[dict[str, Any]]:
        clauses: list[str] = []
        args: list[Any] = []

        if params.scenario_id:
            clauses.append("scenario_id = ?")
            args.append(params.scenario_id)
        if params.zone:
            clauses.append("zone = ?")
            args.append(params.zone)
        if params.severity and params.severity != "all":
            clauses.append("severity = ?")
            args.append(params.severity)
        t_from = _normalize_time_bound(params.time_from, is_end=False)
        t_to = _normalize_time_bound(params.time_to, is_end=True)
        if t_from:
            clauses.append("timestamp >= ?")
            args.append(t_from)
        if t_to:
            clauses.append("timestamp <= ?")
            args.append(t_to)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT * FROM frames {where_sql} ORDER BY frame_number ASC",
            args,
        ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            objs = json.loads(r["objects_json"])
            ents = json.loads(r["entities_json"])
            if params.object_type and params.object_type != "all":
                ot = _normalize_query(params.object_type.strip())
                ent_match = any(ot in e["entity_type"].lower() or ot in e["label"].lower() for e in ents)
                obj_match = any(ot in _normalize_query(o) for o in objs)
                if not (ent_match or obj_match):
                    continue
            hour = int(r["timestamp"][:2]) if r["timestamp"][:2].isdigit() else 12
            is_night_active = (hour >= 22 or hour < 5) and bool(ents)
            time_tags = "midnight night afterhours" if is_night_active else ""
            blob = " ".join(
                [
                    r["description"],
                    r["enriched_caption"],
                    r["zone"].replace("_", " "),
                    " ".join(objs),
                    " ".join(e["entity_type"] for e in ents),
                    r["log_line"],
                    r["timestamp"],
                    time_tags,
                ]
            )
            results.append(
                {
                    "id": r["id"],
                    "scenario_id": r["scenario_id"],
                    "frame_number": r["frame_number"],
                    "timestamp": r["timestamp"],
                    "zone": r["zone"],
                    "objects": objs,
                    "entities": ents,
                    "telemetry": json.loads(r["telemetry_json"]),
                    "description": r["description"],
                    "enriched_caption": r["enriched_caption"],
                    "surprise_score": r["surprise_score"],
                    "llm_invoked": bool(r["llm_invoked"]),
                    "episode_id": r["episode_id"],
                    "severity": r["severity"],
                    "log_line": r["log_line"],
                    "_blob": blob,
                    "relevance_score": 1.0,
                }
            )

        q = (params.q or "").strip()
        if q:
            q_norm = _normalize_query(q)
            q_tok_list = _tokenize(q, drop_stopwords=True)
            q_tokens = Counter(q_tok_list)
            doc_tokens = [Counter(_tokenize(item["_blob"], drop_stopwords=True)) for item in results]
            n_docs = max(1, len(doc_tokens))
            df: Counter[str] = Counter()
            for dt in doc_tokens:
                for t in dt:
                    df[t] += 1
            idf = {t: math.log((n_docs + 1) / (c + 1)) + 1.0 for t, c in df.items()}

            # Safe FTS5 query: quote each meaningful token and scope by scenario_id
            fts_ids: set[str] = set()
            if self._has_fts:
                fts_terms = [t for t in q_tok_list if t not in FTS_OPERATORS and t.isalnum()]
                if fts_terms:
                    safe_q = " AND ".join(f'"{t}"' for t in fts_terms)
                    try:
                        if params.scenario_id:
                            fts_rows = self.conn.execute(
                                "SELECT frame_id FROM frames_fts WHERE scenario_id = ? AND search_text MATCH ?",
                                (params.scenario_id, safe_q),
                            ).fetchall()
                        else:
                            fts_rows = self.conn.execute(
                                "SELECT frame_id FROM frames_fts WHERE search_text MATCH ?",
                                (safe_q,),
                            ).fetchall()
                        fts_ids = {fr["frame_id"] for fr in fts_rows}
                    except sqlite3.OperationalError:
                        pass

            ranked: list[dict[str, Any]] = []
            for item, dt in zip(results, doc_tokens):
                blob_norm = _normalize_query(item["_blob"])
                score = _cosine(q_tokens, dt, idf)
                if item["id"] in fts_ids:
                    score += 0.35
                # Exact timestamp or normalized phrase boost (e.g. "00:01", "blue ford f150")
                if re.fullmatch(r"\d{2}:\d{2}(?::\d{2})?", q.strip()) and item["timestamp"].startswith(q.strip()):
                    score += 0.85
                elif len(q_norm) >= 3 and q_norm in blob_norm:
                    score += 0.40
                if score > 0.12:
                    item["relevance_score"] = round(min(1.0, score), 3)
                    ranked.append(item)

            ranked.sort(key=lambda x: (-x["relevance_score"], x["frame_number"]))
            results = ranked

        for item in results:
            item.pop("_blob", None)

        return results[: params.limit]
