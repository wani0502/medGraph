from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query
from backend.agent.provenance import annotate_edge_conflicts
from backend.agent.memory import (
    compact_result_for_storage,
    ensure_chat_exists,
    save_message,
)
from backend.agent.tools import (
    get_cached_live_entity,
    get_cached_live_paper,
    get_cached_live_paper_relations,
)
from backend.api.schemas import AskRequest, AskResponse, SearchResponse
from backend.graph.neo4j_client import neo4j_client
from backend.rag.generator import GroundedRAGGenerator
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

router = APIRouter(prefix="/api", tags=["medgraph"])


@lru_cache(maxsize=1)
def get_retriever() -> HybridGraphRetriever:
    return HybridGraphRetriever()


@lru_cache(maxsize=1)
def get_generator() -> GroundedRAGGenerator:
    return GroundedRAGGenerator()


@router.get("/stats")
def get_stats():
    try:
        papers = neo4j_client.run_query("MATCH (p:Paper) RETURN count(p) AS count")[0]["count"]
        entities = neo4j_client.run_query("MATCH (e:Entity) RETURN count(e) AS count")[0]["count"]
        rel_rows = neo4j_client.run_query(
            """
            MATCH (:Entity)-[r]->(:Entity)
            WHERE type(r) <> 'MENTIONS'
            RETURN type(r) AS relation, count(r) AS count
            ORDER BY count DESC
            """
        )
        type_rows = neo4j_client.run_query(
            """
            MATCH (e:Entity)
            RETURN e.type AS type, count(e) AS count
            ORDER BY count DESC
            """
        )
        return {
            "papers": papers,
            "entities": entities,
            "relations": {row["relation"]: row["count"] for row in rel_rows},
            "total_relations": sum(row["count"] for row in rel_rows),
            "entity_types": {row["type"]: row["count"] for row in type_rows},
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/search", response_model=SearchResponse)
def search_graph(
    q: str = Query(..., min_length=2, max_length=500),
    mode: str = Query("hybrid", pattern="^(hybrid|vector|bm25)$"),
    top_k_papers: int = Query(8, ge=1, le=20),
    top_k_entities: int = Query(6, ge=1, le=12),
    edge_limit: int = Query(25, ge=5, le=60),
    path_limit: int = Query(8, ge=1, le=20),
):
    try:
        retriever = get_retriever()
        retrieved = retriever.retrieve(
            query=q,
            top_k_papers=top_k_papers,
            top_k_entities=top_k_entities,
            edge_limit=edge_limit,
            path_limit=path_limit,
            mode=mode,
        )
        retrieved["evidence_edges"] = annotate_edge_conflicts(
            retrieved.get("evidence_edges") or [],
            default_source="curated_neo4j",
        )
        if isinstance(retrieved.get("subgraph"), dict):
            retrieved["subgraph"]["edges"] = annotate_edge_conflicts(
                retrieved["subgraph"].get("edges") or [],
                default_source="curated_neo4j",
            )
        return retrieved
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Retrieval failed: {exc}")
@router.post("/ask", response_model=AskResponse)
def ask_medgraph(payload: AskRequest):
    try:
        retriever = get_retriever()
        retrieved = retriever.retrieve(
            query=payload.query,
            top_k_papers=payload.top_k_papers,
            top_k_entities=payload.top_k_entities,
            edge_limit=payload.edge_limit,
            path_limit=payload.path_limit,
            mode=payload.mode,
        )
        retrieved["evidence_edges"] = annotate_edge_conflicts(
            retrieved.get("evidence_edges") or [],
            default_source="curated_neo4j",
        )
        if isinstance(retrieved.get("subgraph"), dict):
            retrieved["subgraph"]["edges"] = annotate_edge_conflicts(
                retrieved["subgraph"].get("edges") or [],
                default_source="curated_neo4j",
            )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Retrieval failed: {exc}")

    if not payload.generate_answer:
        return AskResponse(**retrieved)

    try:
        generated = get_generator().generate(retrieved)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM generation failed: {exc}")

    chat = ensure_chat_exists(payload.chat_id, payload.session_id, payload.query)
    response_payload = AskResponse(
        **retrieved,
        chat_id=chat["id"],
        answer=generated["answer"],
        key_findings=generated["key_findings"],
        polarity_or_conflict_notes=generated["polarity_or_conflict_notes"],
        evidence_strength=generated["evidence_strength"],
        citations=generated["citations"],
        unverified_pmids=generated["unverified_pmids"],
        model=generated["model"],
    )
    try:
        save_message(
            payload.session_id,
            "user",
            payload.query,
            meta={"engine": "standard", "mode": payload.mode},
            chat_id=chat["id"],
        )
        save_message(
            payload.session_id,
            "assistant",
            response_payload.answer or "",
            meta={
                "engine": "standard",
                "mode": payload.mode,
                "citations": [c.get("pmid") for c in response_payload.citations],
                "evidence_strength": response_payload.evidence_strength,
                "result": compact_result_for_storage(response_payload.model_dump()),
            },
            chat_id=chat["id"],
        )
    except Exception:
        pass
    return response_payload


@router.get("/entity/{entity_id}")
def get_entity(entity_id: str, limit: int = Query(40, ge=1, le=100)):
    try:
        rows = neo4j_client.run_query(
            """
            MATCH (e:Entity {id: $id})
            RETURN e.id AS id,
                   e.name AS name,
                   e.type AS type,
                   e.all_types AS all_types,
                   e.aliases AS aliases,
                   e.mention_count AS mention_count,
                   e.paper_count AS paper_count
            """,
            {"id": entity_id},
        )
        if not rows:
            live_entity = get_cached_live_entity(entity_id, limit=limit)
            if live_entity is not None:
                return live_entity
            raise HTTPException(status_code=404, detail="Entity not found")
        entity = rows[0]
        edges = neo4j_client.run_query(
            """
            MATCH (e:Entity {id: $id})-[r]-(other:Entity)
            WHERE type(r) <> 'MENTIONS'
            RETURN r.evidence_id AS id,
                   startNode(r).id AS source_id,
                   startNode(r).name AS source_name,
                   startNode(r).type AS source_type,
                   type(r) AS relation,
                   endNode(r).id AS target_id,
                   endNode(r).name AS target_name,
                   endNode(r).type AS target_type,
                   r.pmid AS pmid,
                   r.polarity AS polarity,
                   r.confidence AS confidence,
                   r.evidence_sentence AS evidence_sentence
            ORDER BY coalesce(r.confidence, 0.0) DESC
            LIMIT $limit
            """,
            {"id": entity_id, "limit": limit},
        )
        entity["trust_tier"] = "curated"
        return {
            "entity": entity,
            "edges": annotate_edge_conflicts(edges, default_source="curated_neo4j"),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/paper/{pmid}")
def get_paper(pmid: str):
    try:
        rows = neo4j_client.run_query(
            """
            MATCH (p:Paper {pmid: $pmid})
            RETURN p.pmid AS pmid,
                   p.pmcid AS pmcid,
                   p.doi AS doi,
                   p.title AS title,
                   p.abstract AS abstract,
                   p.authors AS authors,
                   p.publication_date AS publication_date,
                   p.journal AS journal,
                   p.publication_types AS publication_types,
                   p.source_url AS source_url
            """,
            {"pmid": pmid},
        )
        if not rows:
            live_paper = get_cached_live_paper(pmid)
            if live_paper is not None:
                return {
                    "paper": live_paper,
                    "relations": get_cached_live_paper_relations(pmid),
                    "live_fetched": True,
                }
            raise HTTPException(status_code=404, detail="Paper not found")
        paper = rows[0]
        relations = neo4j_client.run_query(
            """
            MATCH (s:Entity)-[r]->(o:Entity)
            WHERE type(r) <> 'MENTIONS' AND r.pmid = $pmid
            RETURN r.evidence_id AS id,
                   s.id AS source_id,
                   s.name AS source_name,
                   s.type AS source_type,
                   type(r) AS relation,
                   o.id AS target_id,
                   o.name AS target_name,
                   o.type AS target_type,
                   r.polarity AS polarity,
                   r.confidence AS confidence,
                   r.evidence_sentence AS evidence_sentence
            ORDER BY coalesce(r.confidence, 0.0) DESC
            """,
            {"pmid": pmid},
        )
        annotated_rels = annotate_edge_conflicts(
            [{**r, "pmid": pmid} for r in relations],
            default_source="curated_neo4j",
        )
        return {"paper": paper, "relations": annotated_rels}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/graph")
def get_graph_slice(
    entity_type: str | None = Query(None),
    relation: str | None = Query(None),
    limit: int = Query(80, ge=1, le=500),
):
    try:
        filters = ["type(r) <> 'MENTIONS'"]
        params: dict = {"limit": limit}
        if entity_type and entity_type.lower() != "all":
            filters.append("(s.type = $entity_type OR o.type = $entity_type)")
            params["entity_type"] = entity_type.upper()
        if relation and relation.lower() != "all":
            filters.append("type(r) = $relation")
            params["relation"] = relation.upper()

        where_clause = " AND ".join(filters)
        rows = neo4j_client.run_query(
            f"""
            MATCH (s:Entity)-[r]->(o:Entity)
            WHERE {where_clause}
            RETURN r.evidence_id AS id,
                   s.id AS source_id,
                   s.name AS source_name,
                   s.type AS source_type,
                   s.mention_count AS source_mentions,
                   type(r) AS relation,
                   o.id AS target_id,
                   o.name AS target_name,
                   o.type AS target_type,
                   o.mention_count AS target_mentions,
                   r.pmid AS pmid,
                   r.polarity AS polarity,
                   r.confidence AS confidence,
                   r.evidence_sentence AS evidence_sentence
            ORDER BY (coalesce(s.mention_count, 0) + coalesce(o.mention_count, 0)) DESC
            LIMIT $limit
            """,
            params,
        )
        nodes = {}
        edges = []
        for row in rows:
            nodes.setdefault(
                row["source_id"],
                {
                    "id": row["source_id"],
                    "name": row["source_name"],
                    "type": row["source_type"],
                    "mention_count": row["source_mentions"],
                },
            )
            nodes.setdefault(
                row["target_id"],
                {
                    "id": row["target_id"],
                    "name": row["target_name"],
                    "type": row["target_type"],
                    "mention_count": row["target_mentions"],
                },
            )
            edges.append(
                {
                    "id": row["id"],
                    "source": row["source_id"],
                    "target": row["target_id"],
                    "relation": row["relation"],
                    "pmid": row["pmid"],
                    "polarity": row["polarity"],
                    "confidence": row["confidence"],
                    "evidence_sentence": row["evidence_sentence"],
                }
            )
        annotated_nodes = [{**n, "trust_tier": "curated"} for n in nodes.values()]
        return {
            "nodes": annotated_nodes,
            "edges": annotate_edge_conflicts(edges, default_source="curated_neo4j"),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))