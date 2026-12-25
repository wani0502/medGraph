from collections import OrderedDict
import threading

from backend.graph.neo4j_client import neo4j_client
from backend.ingestion.pubmed_client import PubMedClient
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

_CACHE_LOCK = threading.Lock()
_LIVE_PAPER_CACHE: OrderedDict[str, dict] = OrderedDict()
_PUBMED_QUERY_CACHE: OrderedDict[str, list[dict]] = OrderedDict()
_MAX_PAPER_CACHE = 200
_MAX_QUERY_CACHE = 50


def cache_live_papers(papers: list[dict]) -> None:
    with _CACHE_LOCK:
        for paper in papers:
            pmid = str(paper.get("pmid", "")).strip()
            if not pmid:
                continue
            _LIVE_PAPER_CACHE[pmid] = dict(paper)
            _LIVE_PAPER_CACHE.move_to_end(pmid)
            while len(_LIVE_PAPER_CACHE) > _MAX_PAPER_CACHE:
                _LIVE_PAPER_CACHE.popitem(last=False)


def get_cached_live_paper(pmid: str) -> dict | None:
    key = str(pmid).strip()
    with _CACHE_LOCK:
        paper = _LIVE_PAPER_CACHE.get(key)
        if paper is not None:
            _LIVE_PAPER_CACHE.move_to_end(key)
            return dict(paper)
    return None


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


def fetch_live_pubmed(
    query: str,
    max_search: int = 8,
    max_papers: int = 5,
) -> dict:
    clean_query = query.strip()
    if not clean_query:
        return {"papers": [], "cached": False, "error": "Empty PubMed query"}

    cache_key = clean_query.lower()
    with _CACHE_LOCK:
        cached_papers = _PUBMED_QUERY_CACHE.get(cache_key)
        if cached_papers is not None:
            _PUBMED_QUERY_CACHE.move_to_end(cache_key)
            return {
                "papers": [dict(p) for p in cached_papers],
                "cached": True,
                "error": None,
            }

    try:
        client = PubMedClient(tool="medgraph")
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
            cache_live_papers(live_papers)
            with _CACHE_LOCK:
                _PUBMED_QUERY_CACHE[cache_key] = [dict(p) for p in live_papers]
                _PUBMED_QUERY_CACHE.move_to_end(cache_key)
                while len(_PUBMED_QUERY_CACHE) > _MAX_QUERY_CACHE:
                    _PUBMED_QUERY_CACHE.popitem(last=False)
        return {"papers": live_papers, "cached": False, "error": None}
    except Exception as exc:
        return {"papers": [], "cached": False, "error": str(exc)}
