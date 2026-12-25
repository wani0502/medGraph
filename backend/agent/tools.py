from backend.agent.memory import (
    get_live_entity,
    get_live_paper,
    get_live_paper_relations,
    get_live_query_cache,
    save_live_query_cache,
    upsert_live_papers,
    upsert_live_subgraph,
)
import re
from backend.graph.neo4j_client import neo4j_client
from backend.ingestion.pubmed_client import PubMedClient
from backend.retrieval.hybrid_retriever import HybridGraphRetriever


def cache_live_papers(papers: list[dict]) -> None:
    upsert_live_papers(papers)


def get_cached_live_paper(pmid: str) -> dict | None:
    return get_live_paper(pmid)


def get_cached_live_paper_relations(pmid: str) -> list[dict]:
    return get_live_paper_relations(pmid)


def cache_live_subgraph(nodes: list[dict], edges: list[dict]) -> None:
    upsert_live_subgraph(nodes, edges)


def get_cached_live_entity(entity_id: str, limit: int = 40) -> dict | None:
    return get_live_entity(entity_id, limit=limit)


def search_hybrid(
    retriever: HybridGraphRetriever,
    query: str,
    mode: str = "hybrid",
    top_k_papers: int = 6,
    top_k_entities: int = 6,
    edge_limit: int = 20,
    path_limit: int = 6,
) -> dict:
    return retriever.retrieve(
        query=query,
        top_k_papers=top_k_papers,
        top_k_entities=top_k_entities,
        edge_limit=edge_limit,
        path_limit=path_limit,
        mode=mode,
    )


def inspect_entity(entity_id: str, limit: int = 25) -> dict:
    rows = neo4j_client.run_query(
        """
        MATCH (e:Entity {id: $id})
        RETURN e.id AS id,
               e.name AS name,
               e.type AS type,
               e.aliases AS aliases,
               e.mention_count AS mention_count,
               e.paper_count AS paper_count
        """,
        {"id": entity_id},
    )
    if not rows:
        return {"entity": None, "edges": []}
    edges = neo4j_client.run_query(
        """
        MATCH (e:Entity {id: $id})-[r]-(other:Entity)
        WHERE type(r) <> 'MENTIONS'
        RETURN DISTINCT
               r.evidence_id AS evidence_id,
               startNode(r).id AS source_id,
               startNode(r).name AS source_name,
               startNode(r).type AS source_type,
               type(r) AS relation,
               endNode(r).id AS target_id,
               endNode(r).name AS target_name,
               endNode(r).type AS target_type,
               r.pmid AS pmid,
               r.sentence_index AS sentence_index,
               r.evidence_sentence AS evidence_sentence,
               r.polarity AS polarity,
               r.confidence AS confidence,
               r.extraction_method AS extraction_method
        ORDER BY coalesce(r.confidence, 0.0) DESC
        LIMIT $limit
        """,
        {"id": entity_id, "limit": int(limit)},
    )
    return {"entity": rows[0], "edges": edges}


def find_multi_hop_path(
    entity_a_id: str,
    entity_b_id: str,
    limit: int = 6,
) -> list[dict]:
    if not entity_a_id or not entity_b_id or entity_a_id == entity_b_id:
        return []
    rows = neo4j_client.run_query(
        """
        MATCH (a:Entity {id: $id_a})-[r1]-(mid:Entity)-[r2]-(b:Entity {id: $id_b})
        WHERE a.id <> b.id
          AND mid.id <> a.id
          AND mid.id <> b.id
          AND type(r1) <> 'MENTIONS'
          AND type(r2) <> 'MENTIONS'
        RETURN DISTINCT
               a.name AS start_name,
               type(r1) AS rel1,
               r1.pmid AS pmid1,
               r1.polarity AS polarity1,
               mid.name AS bridge_name,
               type(r2) AS rel2,
               r2.pmid AS pmid2,
               r2.polarity AS polarity2,
               b.name AS end_name,
               (r1.pmid <> r2.pmid) AS cross_paper,
               (coalesce(r1.confidence, 0.0) + coalesce(r2.confidence, 0.0)) AS conf_sum
        ORDER BY cross_paper DESC, conf_sum DESC
        LIMIT $limit
        """,
        {"id_a": entity_a_id, "id_b": entity_b_id, "limit": int(limit)},
    )
    seen = set()
    paths = []
    for row in rows:
        key = (
            row["start_name"],
            row["rel1"],
            row["bridge_name"],
            row["rel2"],
            row["end_name"],
        )
        if key in seen:
            continue
        seen.add(key)
        paths.append(
            {
                "start_name": row["start_name"],
                "rel1": row["rel1"],
                "pmid1": row["pmid1"],
                "polarity1": row["polarity1"],
                "bridge_name": row["bridge_name"],
                "rel2": row["rel2"],
                "pmid2": row["pmid2"],
                "polarity2": row["polarity2"],
                "end_name": row["end_name"],
                "cross_paper": bool(row["cross_paper"]),
                "supporting_pairs": 1,
            }
        )
    return paths


# def fetch_live_pubmed(
#     query: str,
#     max_search: int = 8,
#     max_papers: int = 5,
# ) -> dict:
#     clean_query = query.strip()
#     if not clean_query:
#         return {"papers": [], "cached": False, "error": "Empty PubMed query"}

#     cached_papers = get_live_query_cache(clean_query, max_age_days=7)
#     if cached_papers:
#         return {
#             "papers": cached_papers[:max_papers],
#             "cached": True,
#             "error": None,
#         }

#     try:
#         client = PubMedClient(tool="medgraph")
#         pmids = client.search_pmids(clean_query, max_results=max_search)
#         if not pmids:
#             return {"papers": [], "cached": False, "error": None}
#         raw_papers = client.fetch_papers(pmids, batch_size=max_search)
#         live_papers = []
#         for paper in raw_papers[:max_papers]:
#             live_papers.append(
#                 {
#                     **paper,
#                     "sources": ["pubmed_live"],
#                     "rrf_score": None,
#                     "vector_rank": None,
#                     "bm25_rank": None,
#                     "graph_rank": None,
#                     "graph_hits": 0,
#                     "live_fetched": True,
#                 }
#             )
#         if live_papers:
#             upsert_live_papers(live_papers)
#             save_live_query_cache(clean_query, [str(p["pmid"]) for p in live_papers])
#         return {"papers": live_papers, "cached": False, "error": None}
#     except Exception as exc:
#         return {"papers": [], "cached": False, "error": str(exc)}

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "have", "how", "i", "in", "is", "it", "me", "my",
    "non", "of", "on", "or", "patient", "patients", "prevent", "prevention",
    "safe", "should", "sugar", "that", "the", "this", "to", "what", "when",
    "which", "with", "method", "methods",
}


def _fallback_broad_queries(query: str) -> list[str]:
    tokens = [
        t
        for t in re.findall(r"[A-Za-z0-9]+", (query or "").lower())
        if len(t) >= 3 and t not in _STOPWORDS
    ]
    tokens = list(dict.fromkeys(tokens))
    candidates = []
    if len(tokens) >= 4:
        candidates.append(" ".join(tokens[:3]))
    if len(tokens) >= 3:
        candidates.append(" ".join(tokens[:2]))
    if len(tokens) >= 2:
        candidates.append(f"{tokens[0]} {tokens[-1]}")
    lower_orig = (query or "").strip().lower()
    return [c for c in dict.fromkeys(candidates) if c and c != lower_orig]


def fetch_live_pubmed(
    query: str,
    max_search: int = 12,
    max_papers: int = 5,
) -> dict:
    clean_query = query.strip()
    if not clean_query:
        return {"papers": [], "cached": False, "error": "Empty PubMed query"}

    cached_papers = get_live_query_cache(clean_query, max_age_days=7)
    if cached_papers:
        return {
            "papers": cached_papers[:max_papers],
            "cached": True,
            "error": None,
        }

    try:
        client = PubMedClient(tool="medgraph")
        pmids = client.search_pmids(f"({clean_query}) AND hasabstract", max_results=max_search)
        if not pmids:
            pmids = client.search_pmids(clean_query, max_results=max_search)
        if not pmids:
            return {"papers": [], "cached": False, "error": None}
        raw_papers = client.fetch_papers(pmids, batch_size=max_search)
        live_papers = []
        for paper in raw_papers[:max_papers]:
            live_papers.append(
                {
                    **paper,
                    "sources": ["pubmed_live"],
                    "rrf_score": None,
                    "vector_rank": None,
                    "bm25_rank": None,
                    "graph_rank": None,
                    "graph_hits": 0,
                    "live_fetched": True,
                }
            )
        if live_papers:
            upsert_live_papers(live_papers)
            save_live_query_cache(clean_query, [str(p["pmid"]) for p in live_papers])
        return {"papers": live_papers, "cached": False, "error": None}
    except Exception as exc:
        return {"papers": [], "cached": False, "error": str(exc)}


def fetch_live_pubmed_multi(
    queries: list[str],
    max_search: int = 12,
    max_papers: int = 6,
) -> dict:
    ordered: list[str] = []
    seen_q: set[str] = set()
    for raw in queries or []:
        cleaned = re.sub(r"\s+", " ", (raw or "").strip())
        if cleaned and cleaned.lower() not in seen_q:
            seen_q.add(cleaned.lower())
            ordered.append(cleaned)
    if not ordered:
        return {"papers": [], "cached": False, "queries_run": [], "error": "Empty PubMed query"}

    merged: list[dict] = []
    seen_pmids: set[str] = set()
    queries_run: list[str] = []
    ran_lower: set[str] = set()
    errors: list[str] = []
    all_cached = True
    per_query = 4 if len(ordered) >= 2 else max_papers

    def _run_batch(batch_queries: list[str]) -> None:
        nonlocal all_cached
        for q in batch_queries:
            if len(merged) >= max_papers:
                break
            if q.lower() in ran_lower:
                continue
            ran_lower.add(q.lower())
            queries_run.append(q)
            outcome = fetch_live_pubmed(q, max_search=max_search, max_papers=per_query)
            if outcome.get("error"):
                errors.append(f"{q}: {outcome['error']}")
            if not outcome.get("cached"):
                all_cached = False
            for paper in outcome.get("papers") or []:
                pmid = str(paper.get("pmid") or "").strip()
                if pmid and pmid not in seen_pmids:
                    seen_pmids.add(pmid)
                    merged.append(paper)
                    if len(merged) >= max_papers:
                        break

    _run_batch(ordered[:3])
    if not merged:
        _run_batch(_fallback_broad_queries(ordered[0]))

    return {
        "papers": merged[:max_papers],
        "cached": bool(merged) and all_cached,
        "queries_run": queries_run,
        "error": "; ".join(errors) if (not merged and errors) else None,
    }