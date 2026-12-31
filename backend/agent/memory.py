import json
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from backend.agent.provenance import annotate_edge_conflicts

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "agent_memory.db"
_LOCK = threading.Lock()
_INITIALIZED = False

_LIVE_EDGES_DDL = """
CREATE TABLE IF NOT EXISTS live_edges (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    relation TEXT NOT NULL,
    target_id TEXT NOT NULL,
    target_name TEXT NOT NULL,
    target_type TEXT NOT NULL,
    pmid TEXT NOT NULL,
    polarity TEXT NOT NULL DEFAULT 'positive',
    confidence REAL NOT NULL DEFAULT 0.8,
    evidence_sentence TEXT NOT NULL DEFAULT '',
    extraction_source TEXT NOT NULL DEFAULT 'live_pubmed_llm',
    model_name TEXT NOT NULL DEFAULT '',
    trust_tier TEXT NOT NULL DEFAULT 'on_the_fly',
    updated_at TEXT NOT NULL,
    UNIQUE(source_id, relation, target_id, pmid, polarity)
)
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_query_key(query: str) -> str:
    return re.sub(r"\s+", " ", (query or "").strip().lower())


def _make_chat_title(text: str | None, fallback: str = "New chat") -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return fallback
    if len(cleaned) <= 52:
        return cleaned
    return cleaned[:49].rstrip(" ,.;:-") + "..."


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _recompute_live_entity_counts(conn: sqlite3.Connection, entity_ids: set[str], now: str) -> None:
    for entity_id in entity_ids:
        counts = conn.execute(
            """
            SELECT COUNT(*) AS mention_count, COUNT(DISTINCT pmid) AS paper_count
            FROM live_edges
            WHERE source_id = ? OR target_id = ?
            """,
            (entity_id, entity_id),
        ).fetchone()
        conn.execute(
            """
            UPDATE live_entities
            SET mention_count = ?, paper_count = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                int(counts["mention_count"] or 0),
                int(counts["paper_count"] or 0),
                now,
                entity_id,
            ),
        )


def _format_live_paper_row(row: sqlite3.Row) -> dict:
    return {
        "pmid": row["pmid"],
        "pmcid": row["pmcid"] or "",
        "doi": row["doi"] or "",
        "title": row["title"] or "",
        "abstract": row["abstract"] or "",
        "authors": json.loads(row["authors_json"] or "[]"),
        "publication_date": row["publication_date"] or "",
        "journal": row["journal"] or "",
        "publication_types": json.loads(row["publication_types_json"] or "[]"),
        "source_url": row["source_url"] or f"https://pubmed.ncbi.nlm.nih.gov/{row['pmid']}/",
        "sources": ["pubmed_live"],
        "rrf_score": None,
        "vector_rank": None,
        "bm25_rank": None,
        "graph_rank": None,
        "graph_hits": 0,
        "live_fetched": True,
    }


def _backfill_live_data_from_messages(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT meta_json FROM messages WHERE role = 'assistant'"
    ).fetchall()
    now = _utc_now()
    touched_entities: set[str] = set()

    for row in rows:
        try:
            meta = json.loads(row["meta_json"] or "{}")
        except Exception:
            continue
        result = meta.get("result")
        if not isinstance(result, dict):
            continue

        for paper in result.get("papers") or []:
            if not isinstance(paper, dict):
                continue
            is_live = bool(paper.get("live_fetched")) or "pubmed_live" in (
                paper.get("sources") or []
            )
            pmid = str(paper.get("pmid") or "").strip()
            if not is_live or not pmid:
                continue
            conn.execute(
                """
                INSERT OR IGNORE INTO live_papers (
                    pmid, pmcid, doi, title, abstract, authors_json,
                    publication_date, journal, publication_types_json,
                    source_url, fetched_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pmid,
                    paper.get("pmcid") or "",
                    paper.get("doi") or "",
                    paper.get("title") or "",
                    paper.get("abstract") or "",
                    json.dumps(paper.get("authors") or []),
                    paper.get("publication_date") or "",
                    paper.get("journal") or "",
                    json.dumps(paper.get("publication_types") or []),
                    paper.get("source_url") or f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    now,
                ),
            )

        node_lookup: dict[str, dict] = {}
        for collection in (
            result.get("linked_entities") or [],
            (result.get("subgraph") or {}).get("nodes") or [],
        ):
            for node in collection:
                if not isinstance(node, dict):
                    continue
                nid = str(node.get("id") or "").strip()
                if nid.startswith("live:") and nid not in node_lookup:
                    node_lookup[nid] = node

        for edge in result.get("evidence_edges") or []:
            if not isinstance(edge, dict):
                continue
            src = str(edge.get("source_id") or edge.get("source") or "").strip()
            tgt = str(edge.get("target_id") or edge.get("target") or "").strip()
            rel = str(edge.get("relation") or "").strip()
            pmid = str(edge.get("pmid") or "").strip()
            is_live_edge = (
                bool(edge.get("live_extracted"))
                or src.startswith("live:")
                or tgt.startswith("live:")
            )
            if not is_live_edge or not src or not tgt or not rel or not pmid:
                continue

            src_name = str(
                edge.get("source_name") or (node_lookup.get(src) or {}).get("name") or src
            ).strip()
            src_type = str(
                edge.get("source_type") or (node_lookup.get(src) or {}).get("type") or "DISEASE"
            ).strip().upper()
            tgt_name = str(
                edge.get("target_name") or (node_lookup.get(tgt) or {}).get("name") or tgt
            ).strip()
            tgt_type = str(
                edge.get("target_type") or (node_lookup.get(tgt) or {}).get("type") or "DISEASE"
            ).strip().upper()
            polarity = str(edge.get("polarity") or "positive").strip().lower()
            edge_id = f"{src}:{rel.upper()}:{tgt}:{pmid}:{polarity}"

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO live_edges (
                    id, source_id, source_name, source_type, relation,
                    target_id, target_name, target_type, pmid,
                    polarity, confidence, evidence_sentence,
                    extraction_source, model_name, trust_tier, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    edge_id,
                    src,
                    src_name,
                    src_type,
                    rel.upper(),
                    tgt,
                    tgt_name,
                    tgt_type,
                    pmid,
                    polarity,
                    float(edge.get("confidence") if edge.get("confidence") is not None else 0.8),
                    str(edge.get("evidence_sentence") or ""),
                    str(edge.get("extraction_source") or "live_pubmed_llm"),
                    str(edge.get("model_name") or ""),
                    str(edge.get("trust_tier") or "on_the_fly"),
                    now,
                ),
            )
            if cur.rowcount > 0:
                touched_entities.add(src)
                touched_entities.add(tgt)
            for nid, name, etype in ((src, src_name, src_type), (tgt, tgt_name, tgt_type)):
                if nid.startswith("live:"):
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO live_entities (
                            id, name, type, all_types_json, aliases_json,
                            mention_count, paper_count, updated_at
                        )
                        VALUES (?, ?, ?, ?, '[]', 0, 0, ?)
                        """,
                        (nid, name, etype, json.dumps([etype]), now),
                    )
                    touched_entities.add(nid)

        for nid, node in node_lookup.items():
            etype = str(node.get("type") or "DISEASE").strip().upper()
            conn.execute(
                """
                INSERT OR IGNORE INTO live_entities (
                    id, name, type, all_types_json, aliases_json,
                    mention_count, paper_count, updated_at
                )
                VALUES (?, ?, ?, ?, '[]', 0, 0, ?)
                """,
                (nid, str(node.get("name") or nid).strip(), etype, json.dumps([etype]), now),
            )
            touched_entities.add(nid)

    if touched_entities:
        _recompute_live_entity_counts(conn, touched_entities, now)


def init_memory_db() -> None:
    global _INITIALIZED
    with _LOCK:
        if _INITIALIZED:
            return
        with closing(_connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    chat_id TEXT NOT NULL DEFAULT 'default',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "chat_id" not in cols:
                conn.execute(
                    "ALTER TABLE messages ADD COLUMN chat_id TEXT NOT NULL DEFAULT 'default'"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_profile_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    fact TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'chat',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS health_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    report_type TEXT NOT NULL,
                    report_date TEXT,
                    summary TEXT NOT NULL,
                    findings_json TEXT NOT NULL DEFAULT '[]',
                    medications_json TEXT NOT NULL DEFAULT '[]',
                    abnormal_flags_json TEXT NOT NULL DEFAULT '[]',
                    urgent_signs_json TEXT NOT NULL DEFAULT '[]',
                    questions_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checkup_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    checkup_type TEXT NOT NULL,
                    note TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_papers (
                    pmid TEXT PRIMARY KEY,
                    pmcid TEXT NOT NULL DEFAULT '',
                    doi TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    abstract TEXT NOT NULL DEFAULT '',
                    authors_json TEXT NOT NULL DEFAULT '[]',
                    publication_date TEXT NOT NULL DEFAULT '',
                    journal TEXT NOT NULL DEFAULT '',
                    publication_types_json TEXT NOT NULL DEFAULT '[]',
                    source_url TEXT NOT NULL DEFAULT '',
                    fetched_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_entities (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    type TEXT NOT NULL,
                    all_types_json TEXT NOT NULL DEFAULT '[]',
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    mention_count INTEGER NOT NULL DEFAULT 0,
                    paper_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(_LIVE_EDGES_DDL)
            live_edge_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(live_edges)").fetchall()
            }
            ddl_row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'live_edges'"
            ).fetchone()
            compact_ddl = re.sub(r"\s+", "", (ddl_row["sql"] if ddl_row else "").lower())
            needs_rebuild = (
                "extraction_source" not in live_edge_cols
                or "model_name" not in live_edge_cols
                or "trust_tier" not in live_edge_cols
                or "unique(source_id,relation,target_id,pmid,polarity)" not in compact_ddl
            )
            if needs_rebuild:
                conn.execute("ALTER TABLE live_edges RENAME TO live_edges_old")
                conn.execute(_LIVE_EDGES_DDL)
                ext_src_expr = (
                    "extraction_source"
                    if "extraction_source" in live_edge_cols
                    else "'live_pubmed_llm'"
                )
                model_expr = (
                    "model_name" if "model_name" in live_edge_cols else "''"
                )
                tier_expr = (
                    "trust_tier"
                    if "trust_tier" in live_edge_cols
                    else "'on_the_fly'"
                )
                conn.execute(
                    f"""
                    INSERT OR IGNORE INTO live_edges (
                        id, source_id, source_name, source_type, relation,
                        target_id, target_name, target_type, pmid,
                        polarity, confidence, evidence_sentence,
                        extraction_source, model_name, trust_tier, updated_at
                    )
                    SELECT
                        source_id || ':' || UPPER(relation) || ':' || target_id || ':' || pmid || ':' || LOWER(COALESCE(polarity, 'positive')),
                        source_id, source_name, source_type, UPPER(relation),
                        target_id, target_name, target_type, pmid,
                        LOWER(COALESCE(polarity, 'positive')),
                        COALESCE(confidence, 0.8),
                        COALESCE(evidence_sentence, ''),
                        {ext_src_expr},
                        {model_expr},
                        {tier_expr},
                        updated_at
                    FROM live_edges_old
                    """
                )
                conn.execute("DROP TABLE live_edges_old")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_query_cache (
                    query_key TEXT PRIMARY KEY,
                    pmids_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_live_edges_source ON live_edges(source_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_live_edges_target ON live_edges(target_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_live_edges_pmid ON live_edges(pmid)"
            )

            orphans = conn.execute(
                """
                SELECT m.session_id, m.chat_id,
                       MIN(m.created_at) AS first_at,
                       MAX(m.created_at) AS last_at
                FROM messages m
                LEFT JOIN chats c ON c.id = m.chat_id
                WHERE c.id IS NULL
                GROUP BY m.session_id, m.chat_id
                """
            ).fetchall()
            for row in orphans:
                sid = row["session_id"]
                cid = row["chat_id"]
                first_user = conn.execute(
                    """
                    SELECT content FROM messages
                    WHERE session_id = ? AND chat_id = ? AND role = 'user'
                    ORDER BY id ASC LIMIT 1
                    """,
                    (sid, cid),
                ).fetchone()
                title = _make_chat_title(
                    first_user["content"] if first_user else None,
                    fallback="Previous chat",
                )
                new_cid = cid
                if cid == "default":
                    new_cid = f"legacy-{uuid.uuid4().hex[:8]}"
                    conn.execute(
                        "UPDATE messages SET chat_id = ? WHERE session_id = ? AND chat_id = 'default'",
                        (new_cid, sid),
                    )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO chats (id, session_id, title, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (new_cid, sid, title, row["first_at"], row["last_at"]),
                )

            _backfill_live_data_from_messages(conn)
        _INITIALIZED = True


def upsert_live_papers(papers: list[dict]) -> None:
    init_memory_db()
    if not papers:
        return
    now = _utc_now()
    with _LOCK, closing(_connect()) as conn, conn:
        for paper in papers:
            pmid = str(paper.get("pmid") or "").strip()
            if not pmid:
                continue
            conn.execute(
                """
                INSERT INTO live_papers (
                    pmid, pmcid, doi, title, abstract, authors_json,
                    publication_date, journal, publication_types_json,
                    source_url, fetched_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pmid) DO UPDATE SET
                    pmcid = excluded.pmcid,
                    doi = excluded.doi,
                    title = excluded.title,
                    abstract = excluded.abstract,
                    authors_json = excluded.authors_json,
                    publication_date = excluded.publication_date,
                    journal = excluded.journal,
                    publication_types_json = excluded.publication_types_json,
                    source_url = excluded.source_url,
                    fetched_at = excluded.fetched_at
                """,
                (
                    pmid,
                    paper.get("pmcid") or "",
                    paper.get("doi") or "",
                    paper.get("title") or "",
                    paper.get("abstract") or "",
                    json.dumps(paper.get("authors") or []),
                    paper.get("publication_date") or "",
                    paper.get("journal") or "",
                    json.dumps(paper.get("publication_types") or []),
                    paper.get("source_url") or f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    now,
                ),
            )


def get_live_paper(pmid: str) -> dict | None:
    init_memory_db()
    key = str(pmid or "").strip()
    if not key:
        return None
    with _LOCK, closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM live_papers WHERE pmid = ?",
            (key,),
        ).fetchone()
    return _format_live_paper_row(row) if row else None


def save_live_query_cache(query: str, pmids: list[str]) -> None:
    init_memory_db()
    key = _normalize_query_key(query)
    clean_pmids = [str(p).strip() for p in pmids if str(p).strip()]
    if not key or not clean_pmids:
        return
    now = _utc_now()
    with _LOCK, closing(_connect()) as conn, conn:
        conn.execute(
            """
            INSERT INTO live_query_cache (query_key, pmids_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(query_key) DO UPDATE SET
                pmids_json = excluded.pmids_json,
                updated_at = excluded.updated_at
            """,
            (key, json.dumps(clean_pmids), now),
        )


def get_live_query_cache(query: str, max_age_days: int = 7) -> list[dict] | None:
    init_memory_db()
    key = _normalize_query_key(query)
    if not key:
        return None
    with _LOCK, closing(_connect()) as conn:
        cache_row = conn.execute(
            "SELECT pmids_json, updated_at FROM live_query_cache WHERE query_key = ?",
            (key,),
        ).fetchone()
        if cache_row is None:
            return None
        try:
            updated_at = datetime.fromisoformat(
                str(cache_row["updated_at"]).replace("Z", "+00:00")
            )
            if datetime.now(timezone.utc) - updated_at > timedelta(days=max_age_days):
                return None
        except Exception:
            return None

        pmids = [str(p).strip() for p in json.loads(cache_row["pmids_json"] or "[]") if str(p).strip()]
        if not pmids:
            return None
        placeholders = ",".join("?" for _ in pmids)
        paper_rows = conn.execute(
            f"SELECT * FROM live_papers WHERE pmid IN ({placeholders})",
            pmids,
        ).fetchall()

    by_pmid = {row["pmid"]: _format_live_paper_row(row) for row in paper_rows}
    if len(by_pmid) != len(set(pmids)):
        return None
    return [by_pmid[p] for p in pmids if p in by_pmid]


def upsert_live_subgraph(nodes: list[dict], edges: list[dict]) -> None:
    init_memory_db()
    if not nodes and not edges:
        return
    now = _utc_now()
    node_map: dict[str, dict] = {}
    for node in nodes or []:
        nid = str(node.get("id") or "").strip()
        if nid:
            node_map[nid] = node

    touched_entities: set[str] = set()
    with _LOCK, closing(_connect()) as conn, conn:
        for edge in edges or []:
            src = str(edge.get("source_id") or edge.get("source") or "").strip()
            tgt = str(edge.get("target_id") or edge.get("target") or "").strip()
            rel = str(edge.get("relation") or "").strip().upper()
            pmid = str(edge.get("pmid") or "").strip()
            if not src or not tgt or not rel or not pmid or src == tgt:
                continue

            src_name = str(
                edge.get("source_name") or (node_map.get(src) or {}).get("name") or src
            ).strip()
            src_type = str(
                edge.get("source_type") or (node_map.get(src) or {}).get("type") or "DISEASE"
            ).strip().upper()
            tgt_name = str(
                edge.get("target_name") or (node_map.get(tgt) or {}).get("name") or tgt
            ).strip()
            tgt_type = str(
                edge.get("target_type") or (node_map.get(tgt) or {}).get("type") or "DISEASE"
            ).strip().upper()
            polarity = str(edge.get("polarity") or "positive").strip().lower()
            if polarity not in {"positive", "negative", "uncertain"}:
                polarity = "uncertain"
            edge_id = f"{src}:{rel}:{tgt}:{pmid}:{polarity}"

            conn.execute(
                """
                INSERT INTO live_edges (
                    id, source_id, source_name, source_type, relation,
                    target_id, target_name, target_type, pmid,
                    polarity, confidence, evidence_sentence,
                    extraction_source, model_name, trust_tier, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id, relation, target_id, pmid, polarity) DO UPDATE SET
                    source_name = excluded.source_name,
                    source_type = excluded.source_type,
                    target_name = excluded.target_name,
                    target_type = excluded.target_type,
                    evidence_sentence = CASE
                        WHEN excluded.confidence >= live_edges.confidence THEN excluded.evidence_sentence
                        ELSE live_edges.evidence_sentence
                    END,
                    model_name = CASE
                        WHEN excluded.model_name <> '' THEN excluded.model_name
                        ELSE live_edges.model_name
                    END,
                    confidence = MAX(live_edges.confidence, excluded.confidence),
                    extraction_source = excluded.extraction_source,
                    trust_tier = excluded.trust_tier,
                    updated_at = excluded.updated_at
                """,
                (
                    edge_id,
                    src,
                    src_name,
                    src_type,
                    rel,
                    tgt,
                    tgt_name,
                    tgt_type,
                    pmid,
                    polarity,
                    float(edge.get("confidence") if edge.get("confidence") is not None else 0.8),
                    str(edge.get("evidence_sentence") or ""),
                    str(edge.get("extraction_source") or "live_pubmed_llm"),
                    str(edge.get("model_name") or ""),
                    str(edge.get("trust_tier") or "on_the_fly"),
                    now,
                ),
            )
            touched_entities.add(src)
            touched_entities.add(tgt)
            node_map.setdefault(src, {"id": src, "name": src_name, "type": src_type})
            node_map.setdefault(tgt, {"id": tgt, "name": tgt_name, "type": tgt_type})

        for nid, node in node_map.items():
            name = str(node.get("name") or nid).strip()
            etype = str(node.get("type") or "DISEASE").strip().upper()
            existing = conn.execute(
                "SELECT all_types_json FROM live_entities WHERE id = ?",
                (nid,),
            ).fetchone()
            all_types = [etype]
            if existing:
                prev_types = json.loads(existing["all_types_json"] or "[]")
                all_types = list(dict.fromkeys([*prev_types, etype]))
            conn.execute(
                """
                INSERT INTO live_entities (
                    id, name, type, all_types_json, aliases_json,
                    mention_count, paper_count, updated_at
                )
                VALUES (?, ?, ?, ?, '[]', 0, 0, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    type = excluded.type,
                    all_types_json = excluded.all_types_json,
                    updated_at = excluded.updated_at
                """,
                (nid, name, etype, json.dumps(all_types), now),
            )
            touched_entities.add(nid)

        _recompute_live_entity_counts(conn, touched_entities, now)


def get_live_entity(entity_id: str, limit: int = 40) -> dict | None:
    init_memory_db()
    key = str(entity_id or "").strip()
    if not key:
        return None
    with _LOCK, closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM live_entities WHERE id = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        edge_rows = conn.execute(
            """
            SELECT id, source_id, source_name, source_type, relation,
                   target_id, target_name, target_type, pmid,
                   polarity, confidence, evidence_sentence,
                   extraction_source, model_name, trust_tier
            FROM live_edges
            WHERE source_id = ? OR target_id = ?
            ORDER BY COALESCE(confidence, 0.0) DESC
            LIMIT ?
            """,
            (key, key, int(limit)),
        ).fetchall()
    edges = annotate_edge_conflicts(
        [dict(e) for e in edge_rows],
        default_source="live_pubmed_llm",
    )
    return {
        "entity": {
            "id": row["id"],
            "name": row["name"],
            "type": row["type"],
            "all_types": json.loads(row["all_types_json"] or "[]") or [row["type"]],
            "aliases": json.loads(row["aliases_json"] or "[]"),
            "mention_count": int(row["mention_count"] or 0),
            "paper_count": int(row["paper_count"] or 0),
            "trust_tier": "on_the_fly",
        },
        "edges": edges,
        "live_fetched": True,
    }


def get_live_paper_relations(pmid: str) -> list[dict]:
    init_memory_db()
    key = str(pmid or "").strip()
    if not key:
        return []
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT id, source_id, source_name, source_type, relation,
                   target_id, target_name, target_type, pmid,
                   polarity, confidence, evidence_sentence,
                   extraction_source, model_name, trust_tier
            FROM live_edges
            WHERE pmid = ?
            ORDER BY COALESCE(confidence, 0.0) DESC
            """,
            (key,),
        ).fetchall()
    return annotate_edge_conflicts(
        [dict(r) for r in rows],
        default_source="live_pubmed_llm",
    )



def create_chat(session_id: str = "default", title: str = "New chat") -> dict:
    init_memory_db()
    sid = session_id or "default"
    cid = uuid.uuid4().hex[:12]
    now = _utc_now()
    clean_title = _make_chat_title(title, fallback="New chat")
    with _LOCK, closing(_connect()) as conn, conn:
        conn.execute(
            """
            INSERT INTO chats (id, session_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cid, sid, clean_title, now, now),
        )
    return {
        "id": cid,
        "session_id": sid,
        "title": clean_title,
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
        "preview": "",
    }


def ensure_chat_exists(
    chat_id: str | None = None,
    session_id: str = "default",
    title_source: str | None = None,
) -> dict:
    init_memory_db()
    sid = session_id or "default"
    cid = (chat_id or "").strip() or uuid.uuid4().hex[:12]
    now = _utc_now()
    suggested_title = _make_chat_title(title_source, fallback="New chat")
    with _LOCK, closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT * FROM chats WHERE id = ? AND session_id = ?",
            (cid, sid),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO chats (id, session_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, sid, suggested_title, now, now),
            )
            return {
                "id": cid,
                "session_id": sid,
                "title": suggested_title,
                "created_at": now,
                "updated_at": now,
            }
        title = row["title"]
        if title == "New chat" and suggested_title != "New chat":
            title = suggested_title
            conn.execute(
                "UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND session_id = ?",
                (title, now, cid, sid),
            )
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "title": title,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


def list_chats(session_id: str = "default", limit: int = 60) -> list[dict]:
    init_memory_db()
    sid = session_id or "default"
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.session_id, c.title, c.created_at, c.updated_at,
                   COUNT(m.id) AS message_count,
                   (
                       SELECT m2.content FROM messages m2
                       WHERE m2.chat_id = c.id AND m2.session_id = c.session_id
                       ORDER BY m2.id DESC LIMIT 1
                   ) AS preview
            FROM chats c
            LEFT JOIN messages m ON m.chat_id = c.id AND m.session_id = c.session_id
            WHERE c.session_id = ?
            GROUP BY c.id
            ORDER BY c.updated_at DESC, c.created_at DESC
            LIMIT ?
            """,
            (sid, int(limit)),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "session_id": row["session_id"],
            "title": row["title"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "message_count": int(row["message_count"] or 0),
            "preview": re.sub(r"\s+", " ", (row["preview"] or ""))[:90],
        }
        for row in rows
    ]


def get_chat_record(chat_id: str, session_id: str = "default") -> dict | None:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM chats WHERE id = ? AND session_id = ?",
            (chat_id, session_id or "default"),
        ).fetchone()
    return dict(row) if row else None


def rename_chat(chat_id: str, title: str, session_id: str = "default") -> dict | None:
    init_memory_db()
    sid = session_id or "default"
    clean_title = _make_chat_title(title, fallback="Untitled chat")
    now = _utc_now()
    with _LOCK, closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND session_id = ?",
            (clean_title, now, chat_id, sid),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM chats WHERE id = ? AND session_id = ?",
            (chat_id, sid),
        ).fetchone()
    return dict(row) if row else None


def delete_chat(chat_id: str, session_id: str = "default") -> bool:
    init_memory_db()
    sid = session_id or "default"
    with _LOCK, closing(_connect()) as conn, conn:
        conn.execute(
            "DELETE FROM messages WHERE chat_id = ? AND session_id = ?",
            (chat_id, sid),
        )
        cur = conn.execute(
            "DELETE FROM chats WHERE id = ? AND session_id = ?",
            (chat_id, sid),
        )
        return cur.rowcount > 0


def save_message(
    session_id: str,
    role: str,
    content: str,
    meta: dict | None = None,
    chat_id: str | None = None,
) -> None:
    init_memory_db()
    clean = (content or "").strip()
    if not clean:
        return
    sid = session_id or "default"
    now = _utc_now()
    cid = (chat_id or "").strip() or "default"
    with _LOCK, closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT title FROM chats WHERE id = ? AND session_id = ?",
            (cid, sid),
        ).fetchone()
        if row is None:
            initial_title = _make_chat_title(clean if role == "user" else None)
            conn.execute(
                """
                INSERT INTO chats (id, session_id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, sid, initial_title, now, now),
            )
        else:
            if row["title"] == "New chat" and role == "user":
                conn.execute(
                    "UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND session_id = ?",
                    (_make_chat_title(clean), now, cid, sid),
                )
            else:
                conn.execute(
                    "UPDATE chats SET updated_at = ? WHERE id = ? AND session_id = ?",
                    (now, cid, sid),
                )

        conn.execute(
            """
            INSERT INTO messages (session_id, chat_id, role, content, meta_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                cid,
                role,
                clean[:4000],
                json.dumps(meta or {}),
                now,
            ),
        )


def get_chat_messages(
    chat_id: str,
    session_id: str = "default",
    limit: int = 80,
) -> list[dict]:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT id, chat_id, role, content, meta_json, created_at
            FROM messages
            WHERE session_id = ? AND chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id or "default", chat_id, int(limit)),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "chat_id": row["chat_id"],
            "role": row["role"],
            "content": row["content"],
            "meta": json.loads(row["meta_json"] or "{}"),
            "created_at": row["created_at"],
        }
        for row in reversed(rows)
    ]


def get_recent_messages(
    session_id: str = "default",
    limit: int = 8,
    chat_id: str | None = None,
) -> list[dict]:
    if chat_id:
        return get_chat_messages(chat_id, session_id=session_id, limit=limit)
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT id, chat_id, role, content, meta_json, created_at
            FROM messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id or "default", int(limit)),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "chat_id": row["chat_id"],
            "role": row["role"],
            "content": row["content"],
            "meta": json.loads(row["meta_json"] or "{}"),
            "created_at": row["created_at"],
        }
        for row in reversed(rows)
    ]


def save_profile_facts(
    session_id: str,
    facts: list[dict],
    source: str = "chat",
) -> list[dict]:
    init_memory_db()
    if not facts:
        return []
    sid = session_id or "default"
    now = _utc_now()
    saved = []
    allowed_cats = {
        "condition",
        "medication",
        "allergy",
        "symptom",
        "lab_flag",
        "vital",
        "lifestyle",
        "goal",
        "history",
    }
    with _LOCK, closing(_connect()) as conn, conn:
        existing_rows = conn.execute(
            "SELECT id, category, fact FROM user_profile_facts WHERE session_id = ?",
            (sid,),
        ).fetchall()
        existing_keys = {
            (row["category"].lower(), row["fact"].strip().lower()): row["id"]
            for row in existing_rows
        }
        for item in facts:
            cat = str(item.get("category") or "history").strip().lower()
            if cat not in allowed_cats:
                cat = "history"
            fact_text = str(item.get("fact") or "").strip()
            if len(fact_text) < 3:
                continue
            fact_text = fact_text[:280]
            key = (cat, fact_text.lower())
            if key in existing_keys:
                conn.execute(
                    "UPDATE user_profile_facts SET updated_at = ?, source = ? WHERE id = ?",
                    (now, source, existing_keys[key]),
                )
            else:
                cur = conn.execute(
                    """
                    INSERT INTO user_profile_facts (session_id, category, fact, source, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (sid, cat, fact_text, source, now, now),
                )
                existing_keys[key] = cur.lastrowid
                saved.append(
                    {
                        "id": cur.lastrowid,
                        "category": cat,
                        "fact": fact_text,
                        "source": source,
                        "updated_at": now,
                    }
                )
    return saved


def list_profile_facts(session_id: str = "default") -> list[dict]:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT id, category, fact, source, created_at, updated_at
            FROM user_profile_facts
            WHERE session_id = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT 80
            """,
            (session_id or "default",),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_profile_fact(fact_id: int, session_id: str = "default") -> bool:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn, conn:
        cur = conn.execute(
            "DELETE FROM user_profile_facts WHERE id = ? AND session_id = ?",
            (int(fact_id), session_id or "default"),
        )
        return cur.rowcount > 0


def save_health_report(session_id: str, record: dict) -> dict:
    init_memory_db()
    sid = session_id or "default"
    now = _utc_now()
    with _LOCK, closing(_connect()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO health_reports (
                session_id, filename, mime_type, report_type, report_date,
                summary, findings_json, medications_json, abnormal_flags_json,
                urgent_signs_json, questions_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                record["filename"],
                record["mime_type"],
                record["report_type"],
                record.get("report_date"),
                record["summary"],
                json.dumps(record.get("findings", [])),
                json.dumps(record.get("medications", [])),
                json.dumps(record.get("abnormal_flags", [])),
                json.dumps(record.get("urgent_signs", [])),
                json.dumps(record.get("questions_for_doctor", [])),
                now,
            ),
        )
        report_id = cur.lastrowid
    return {**record, "id": report_id, "created_at": now}


def list_health_reports(session_id: str = "default", limit: int = 20) -> list[dict]:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT * FROM health_reports
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id or "default", int(limit)),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "report_type": row["report_type"],
            "report_date": row["report_date"],
            "summary": row["summary"],
            "findings": json.loads(row["findings_json"] or "[]"),
            "medications": json.loads(row["medications_json"] or "[]"),
            "abnormal_flags": json.loads(row["abnormal_flags_json"] or "[]"),
            "urgent_signs": json.loads(row["urgent_signs_json"] or "[]"),
            "questions_for_doctor": json.loads(row["questions_json"] or "[]"),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def delete_health_report(report_id: int, session_id: str = "default") -> bool:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn, conn:
        cur = conn.execute(
            "DELETE FROM health_reports WHERE id = ? AND session_id = ?",
            (int(report_id), session_id or "default"),
        )
        return cur.rowcount > 0


def log_checkup(
    session_id: str,
    checkup_type: str = "routine_review",
    note: str = "Completed check-in review",
) -> dict:
    init_memory_db()
    sid = session_id or "default"
    now = _utc_now()
    with _LOCK, closing(_connect()) as conn, conn:
        cur = conn.execute(
            """
            INSERT INTO checkup_log (session_id, checkup_type, note, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (sid, checkup_type[:60], note[:400], now),
        )
        cid = cur.lastrowid
    return {
        "id": cid,
        "checkup_type": checkup_type[:60],
        "note": note[:400],
        "created_at": now,
    }


def list_checkup_logs(session_id: str = "default", limit: int = 10) -> list[dict]:
    init_memory_db()
    with _LOCK, closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT id, checkup_type, note, created_at
            FROM checkup_log
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id or "default", int(limit)),
        ).fetchall()
    return [dict(row) for row in rows]


def compact_result_for_storage(result: dict) -> dict:
    snapshot = dict(result or {})
    papers = []
    for paper in snapshot.get("papers") or []:
        copy = dict(paper)
        if copy.get("abstract") and len(copy["abstract"]) > 500:
            copy["abstract"] = copy["abstract"][:500] + "..."
        papers.append(copy)
    snapshot["papers"] = papers
    return snapshot


def clear_messages(session_id: str = "default", chat_id: str | None = None) -> int:
    init_memory_db()
    sid = session_id or "default"
    with _LOCK, closing(_connect()) as conn, conn:
        if chat_id:
            cur = conn.execute(
                "DELETE FROM messages WHERE session_id = ? AND chat_id = ?",
                (sid, chat_id),
            )
            conn.execute(
                "DELETE FROM chats WHERE session_id = ? AND id = ?",
                (sid, chat_id),
            )
        else:
            cur = conn.execute(
                "DELETE FROM messages WHERE session_id = ?",
                (sid,),
            )
            conn.execute(
                "DELETE FROM chats WHERE session_id = ?",
                (sid,),
            )
        return cur.rowcount


def clear_session_memory(session_id: str = "default") -> None:
    init_memory_db()
    sid = session_id or "default"
    with _LOCK, closing(_connect()) as conn, conn:
        for table in (
            "messages",
            "chats",
            "user_profile_facts",
            "health_reports",
            "checkup_log",
        ):
            conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (sid,))


def get_memory_snapshot(
    session_id: str = "default",
    chat_id: str | None = None,
) -> dict:
    return {
        "session_id": session_id or "default",
        "chats": list_chats(session_id),
        "facts": list_profile_facts(session_id),
        "reports": list_health_reports(session_id),
        "messages": get_recent_messages(session_id, limit=40, chat_id=chat_id),
        "checkups": list_checkup_logs(session_id, limit=10),
    }


def build_memory_context(
    session_id: str = "default",
    chat_id: str | None = None,
) -> str:
    facts = list_profile_facts(session_id)[:25]
    reports = list_health_reports(session_id, limit=3)
    messages = get_recent_messages(session_id, limit=6, chat_id=chat_id) if chat_id else []

    sections = []
    if facts:
        fact_lines = [f"- [{f['category']}] {f['fact']}" for f in facts]
        sections.append("SAVED USER HEALTH MEMORY:\n" + "\n".join(fact_lines))

    if reports:
        rep_lines = []
        for rep in reports:
            header = f"- {rep['filename']} ({rep['report_type']}, date={rep.get('report_date') or 'unknown'}): {rep['summary']}"
            details = []
            if rep.get("abnormal_flags"):
                details.append("Abnormal flags: " + "; ".join(rep["abnormal_flags"][:6]))
            if rep.get("medications"):
                meds = [
                    " ".join(
                        p
                        for p in [m.get("name"), m.get("dose"), m.get("frequency")]
                        if p
                    )
                    for m in rep["medications"][:8]
                ]
                details.append("Medications: " + "; ".join(meds))
            if rep.get("findings"):
                f_items = [
                    f"{f.get('name')}={f.get('value')} {f.get('unit') or ''} ({f.get('status')})"
                    for f in rep["findings"][:10]
                    if f.get("status") != "normal" or len(rep["findings"]) <= 6
                ]
                if f_items:
                    details.append("Findings: " + "; ".join(f_items))
            if details:
                header += "\n  " + " | ".join(details)
            rep_lines.append(header)
        sections.append("UPLOADED HEALTH REPORTS:\n" + "\n".join(rep_lines))

    if messages:
        msg_lines = [
            f"- {m['role'].upper()}: {m['content'][:320]}" for m in messages[-6:]
        ]
        sections.append("RECENT CONVERSATION:\n" + "\n".join(msg_lines))

    return "\n\n".join(sections)