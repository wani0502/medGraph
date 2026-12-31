import json
import os
import re
import time
import uuid
from typing import Literal, TypedDict

from dotenv import load_dotenv
from google import genai
from google.genai import types
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from backend.agent.verifier import (
    adjust_evidence_strength,
    verify_answer_claims,
)
from backend.agent.memory import (
    build_memory_context,
    compact_result_for_storage,
    ensure_chat_exists,
    save_message,
    save_profile_facts,
)
from backend.agent.provenance import (
    annotate_edge_conflicts,
    summarize_provenance,
)
from backend.agent.tools import (
    cache_live_subgraph,
    fetch_live_pubmed_multi,
    find_multi_hop_path,
    inspect_entity,
    search_hybrid,
)
from backend.rag.generator import (
    GeneratedAnswer,
    GroundedRAGGenerator,
    SYSTEM_INSTRUCTION,
)
from backend.retrieval.embeddings import _extract_retry_delay
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

load_dotenv()

BRACKET_GROUP_PATTERN = re.compile(r"\[[^\]]*PMID:[^\]]*\]")
PMID_ITEM_PATTERN = re.compile(r"PMID:\s*(\d+)")

ALLOWED_ENTITY_TYPES = {
    "DISEASE",
    "DRUG",
    "SYMPTOM",
    "RISK_FACTOR",
    "GENE",
    "PROTEIN",
    "PROCEDURE",
    "TREATMENT",
}
ALLOWED_RELATIONS = {
    "ASSOCIATED_WITH",
    "RISK_FACTOR_FOR",
    "TREATS",
    "CAUSES",
    "HAS_SYMPTOM",
    "INTERACTS_WITH",
    "CONTRAINDICATED_FOR",
}

PLAN_INSTRUCTION = (
    "You decompose biomedical questions for MedGraph, which combines a curated local "
    "PubMed graph (Type 2 Diabetes Mellitus, obesity, metabolic disorders), live PubMed "
    "search for any disease or drug, and persistent user health memory/reports. "
    "Resolve pronouns or references using USER MEMORY and RECENT CONVERSATION when present. "
    "Return 1 focused sub-query for simple questions or 2 to 3 sub-queries for multi-part "
    "comparisons. Fix medical typos. Also provide a concise keyword pubmed_query (2 to 4 words) "
    "for NCBI PubMed search. Extract any durable personal health facts newly stated by the user "
    "(conditions, medications, allergies, symptoms, lifestyle, goals) into user_facts; "
    "leave user_facts empty if the user only asked a general medical question."
)

GRADE_INSTRUCTION = (
    "You audit whether the retrieved local PubMed papers and knowledge-graph edges "
    "actually address the biomedical question. "
    "Set local_relevant=false if the retrieved papers are mostly about an unrelated "
    "condition (for example, diabetes or obesity papers returned for pneumonia, asthma, "
    "nasal blockage, migraine, or dengue). "
    "Set sufficient=true only when the retrieved local evidence directly answers the "
    "key parts of the question. "
    "When local_relevant=false or key facts are missing, set sufficient=false, "
    "needs_live_pubmed=true, and populate pubmed_queries with 2 to 3 SHORT PubMed "
    "keyword queries (2 to 4 words each, no full sentences). "
    "PubMed treats spaces as strict AND, so split multi-condition questions into "
    "separate focused queries (for example: ['nasal congestion decongestant hypertension', "
    "'saline nasal irrigation congestion', 'decongestants type 2 diabetes']). "
    "Set pubmed_query to the single most important short query. "
    "Only propose refined_query or expand_entity_ids when local_relevant=true."
)

EXTRACT_GRAPH_INSTRUCTION = (
    "You extract a clean, grounded biomedical knowledge graph from the provided PubMed "
    "abstracts. Extract up to 20 high-value, distinct biomedical triples that directly "
    "help explain the user's question (drugs, diseases, symptoms, risk factors, genes, "
    "proteins, procedures, treatments). "
    "Preserve opposing findings as separate triples with distinct polarity values "
    "('positive', 'negative', or 'uncertain') rather than merging away contradictions. "
    "Use canonical names so repeated concepts share identical source_name/target_name "
    "spelling. Copy each pmid strictly from the provided abstracts and copy a short "
    "verbatim evidence_sentence from that abstract."
)

SYNTH_ADDENDUM = (
    " When papers include live PubMed abstracts fetched for this session, cite them "
    "inline as [PMID: <number>] exactly like local papers, and briefly note when claims "
    "rely on on-the-fly LLM extraction from live PubMed abstracts rather than the curated "
    "local graph. When contradictory or opposing-polarity relations exist for the same "
    "pair, present both findings explicitly in polarity_or_conflict_notes and the answer "
    "instead of choosing one side. When USER HEALTH MEMORY or uploaded reports are present, "
    "clearly connect relevant literature findings to the user's context, explicitly "
    "distinguish facts from the user's uploaded report/memory from PubMed literature, and "
    "never attach [PMID: ...] tags to personal report values or user statements. "
    "Do not diagnose or prescribe."
)


class ExtractedFact(BaseModel):
    category: Literal[
        "condition",
        "medication",
        "allergy",
        "symptom",
        "lab_flag",
        "vital",
        "lifestyle",
        "goal",
        "history",
    ]
    fact: str


class QueryPlan(BaseModel):
    sub_queries: list[str] = Field(min_length=1, max_length=3)
    pubmed_query: str
    user_facts: list[ExtractedFact] = Field(default_factory=list)
    reasoning: str


class EvidenceGrade(BaseModel):
    sufficient: bool
    local_relevant: bool = True
    needs_live_pubmed: bool = False
    pubmed_query: str | None = None
    pubmed_queries: list[str] = Field(default_factory=list, max_length=3)
    missing_info: list[str] = Field(default_factory=list)
    refined_query: str | None = None
    expand_entity_ids: list[str] = Field(default_factory=list)
    reasoning: str


class ExtractedTriple(BaseModel):
    source_name: str
    source_type: Literal[
        "DISEASE",
        "DRUG",
        "SYMPTOM",
        "RISK_FACTOR",
        "GENE",
        "PROTEIN",
        "PROCEDURE",
        "TREATMENT",
    ]
    relation: Literal[
        "ASSOCIATED_WITH",
        "RISK_FACTOR_FOR",
        "TREATS",
        "CAUSES",
        "HAS_SYMPTOM",
        "INTERACTS_WITH",
        "CONTRAINDICATED_FOR",
    ]
    target_name: str
    target_type: Literal[
        "DISEASE",
        "DRUG",
        "SYMPTOM",
        "RISK_FACTOR",
        "GENE",
        "PROTEIN",
        "PROCEDURE",
        "TREATMENT",
    ]
    polarity: Literal["positive", "negative", "uncertain"] = "positive"
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    pmid: str
    evidence_sentence: str


class LiveSubgraphExtraction(BaseModel):
    triples: list[ExtractedTriple] = Field(default_factory=list)


class AgentState(TypedDict):
    session_id: str
    chat_id: str
    original_query: str
    mode: str
    top_k_papers: int
    allow_live_pubmed: bool
    memory_context: str
    saved_facts_count: int
    step: int
    max_steps: int
    sub_queries: list[str]
    pending_queries: list[str]
    seen_queries: list[str]
    pubmed_query: str
    pubmed_queries: list[str]
    expanded_entities: list[str]
    linked_entities: list[dict]
    papers: list[dict]
    live_papers: list[dict]
    live_graph_nodes: list[dict]
    live_graph_edges: list[dict]
    evidence_edges: list[dict]
    multi_hop_paths: list[dict]
    subgraph: dict
    local_graph_available: bool
    local_graph_error: str | None
    local_relevant: bool
    evidence_sufficient: bool
    needs_live_pubmed: bool
    live_pubmed_attempted: bool
    live_pubmed_error: str | None
    missing_info: list[str]
    pending_expand_ids: list[str]
    answer: str
    key_findings: list[str]
    polarity_or_conflict_notes: list[str]
    evidence_strength: str
    citations: list[dict]
    unverified_pmids: list[str]
    claim_checks: list[dict]
    claim_support_rate: float | None
    claim_verification: dict
    paper_map: dict[str, dict]
    synthesis_runs: int
    max_synthesis_runs: int
    trace: list[dict]
    model: str


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def _call_gemini_json(
    client: genai.Client,
    model_name: str,
    system_instruction: str,
    contents: str,
    schema: type[BaseModel],
    max_retries: int = 3,
):
    last_exc = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=schema,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel.LOW
                    ),
                ),
            )
            if not response.text:
                raise ValueError("Empty response from Gemini.")
            return schema.model_validate(json.loads(response.text))
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(_extract_retry_delay(str(exc), attempt))
    raise RuntimeError(f"Gemini call failed after retries: {last_exc}")


def _merge_papers(existing: list[dict], incoming: list[dict], limit: int = 10) -> list[dict]:
    by_pmid: dict[str, dict] = {str(p["pmid"]): dict(p) for p in existing}
    for p in incoming:
        pmid = str(p["pmid"])
        if pmid not in by_pmid:
            by_pmid[pmid] = dict(p)
        else:
            prev = by_pmid[pmid]
            prev["sources"] = list(dict.fromkeys((prev.get("sources") or []) + (p.get("sources") or [])))
            if float(p.get("rrf_score") or 0.0) > float(prev.get("rrf_score") or 0.0):
                prev["rrf_score"] = p.get("rrf_score")
    ranked = sorted(
        by_pmid.values(),
        key=lambda x: float(x.get("rrf_score") or 0.0),
        reverse=True,
    )
    return ranked[:limit]


def _merge_entities(existing: list[dict], incoming: list[dict], limit: int = 14) -> list[dict]:
    by_id: dict[str, dict] = {e["id"]: dict(e) for e in existing}
    for ent in incoming:
        eid = ent["id"]
        if eid not in by_id:
            by_id[eid] = dict(ent)
        else:
            prev_src = by_id[eid].get("match_sources") or []
            new_src = ent.get("match_sources") or []
            by_id[eid]["match_sources"] = list(dict.fromkeys(prev_src + new_src))
            if float(ent.get("rrf_score") or 0.0) > float(by_id[eid].get("rrf_score") or 0.0):
                by_id[eid]["rrf_score"] = ent.get("rrf_score")
    ranked = sorted(
        by_id.values(),
        key=lambda x: float(x.get("rrf_score") or 0.0),
        reverse=True,
    )
    return ranked[:limit]


def _merge_edges(existing: list[dict], incoming: list[dict], limit: int = 40) -> list[dict]:
    by_id: dict[str, dict] = {}
    for edge in existing + incoming:
        eid = edge.get("evidence_id") or edge.get("id")
        if not eid:
            continue
        prev = by_id.get(eid)
        if prev is None:
            by_id[eid] = dict(edge)
        else:
            prev_score = float(prev.get("relevance_score") or prev.get("confidence") or 0.0)
            new_score = float(edge.get("relevance_score") or edge.get("confidence") or 0.0)
            if new_score > prev_score:
                by_id[eid] = dict(edge)
    annotated = annotate_edge_conflicts(list(by_id.values()))
    ranked = sorted(
        annotated,
        key=lambda e: (
            bool(e.get("conflict")),
            float(e.get("relevance_score") or e.get("confidence") or 0.0),
        ),
        reverse=True,
    )
    return ranked[:limit]


def _merge_paths(existing: list[dict], incoming: list[dict], limit: int = 10) -> list[dict]:
    by_key: dict[tuple, dict] = {}
    for path in existing + incoming:
        key = (
            path["start_name"],
            path["rel1"],
            path["bridge_name"],
            path["rel2"],
            path["end_name"],
        )
        if key not in by_key or (path.get("cross_paper") and not by_key[key].get("cross_paper")):
            by_key[key] = dict(path)
    ranked = sorted(
        by_key.values(),
        key=lambda p: (bool(p.get("cross_paper")), int(p.get("supporting_pairs") or 1)),
        reverse=True,
    )
    return ranked[:limit]


def _build_subgraph(entities: list[dict], edges: list[dict]) -> dict:
    annotated_edges = annotate_edge_conflicts(edges)
    seed_ids = {e["id"] for e in entities}
    nodes_by_id: dict[str, dict] = {
        e["id"]: {
            "id": e["id"],
            "name": e["name"],
            "type": e["type"],
            "mention_count": e.get("mention_count", 1),
            "seed": True,
            "trust_tier": "on_the_fly" if str(e["id"]).startswith("live:") else "curated",
        }
        for e in entities
    }
    clean_edges = []
    for edge in annotated_edges:
        src = edge.get("source_id") or edge.get("source")
        tgt = edge.get("target_id") or edge.get("target")
        if not src or not tgt or src == tgt:
            continue
        nodes_by_id.setdefault(
            src,
            {
                "id": src,
                "name": edge.get("source_name", src),
                "type": edge.get("source_type", "DISEASE"),
                "seed": src in seed_ids,
                "trust_tier": "on_the_fly" if str(src).startswith("live:") else "curated",
            },
        )
        nodes_by_id.setdefault(
            tgt,
            {
                "id": tgt,
                "name": edge.get("target_name", tgt),
                "type": edge.get("target_type", "DISEASE"),
                "seed": tgt in seed_ids,
                "trust_tier": "on_the_fly" if str(tgt).startswith("live:") else "curated",
            },
        )
        clean_edges.append(
            {
                "id": edge.get("evidence_id") or edge.get("id"),
                "source": src,
                "target": tgt,
                "source_name": edge.get("source_name") or nodes_by_id[src]["name"],
                "target_name": edge.get("target_name") or nodes_by_id[tgt]["name"],
                "relation": edge["relation"],
                "polarity": edge["polarity"],
                "confidence": edge["confidence"],
                "confidence_calibrated": False,
                "pmid": edge["pmid"],
                "evidence_sentence": edge.get("evidence_sentence", ""),
                "extraction_source": edge["extraction_source"],
                "trust_tier": edge["trust_tier"],
                "model_name": edge.get("model_name", ""),
                "live_extracted": edge["live_extracted"],
                "conflict": edge["conflict"],
                "mixed_polarity": edge["mixed_polarity"],
                "conflict_polarities": edge["conflict_polarities"],
                "conflict_pmids": edge["conflict_pmids"],
            }
        )
    return {"nodes": list(nodes_by_id.values()), "edges": clean_edges}


def _extract_inline_pmids(parsed: GeneratedAnswer) -> tuple[list[str], list[str]]:
    blobs = [
        parsed.answer,
        *parsed.key_findings,
        *parsed.polarity_or_conflict_notes,
    ]
    inline_pmids = []
    for blob in blobs:
        for group in BRACKET_GROUP_PATTERN.findall(blob):
            inline_pmids.extend(PMID_ITEM_PATTERN.findall(group))
    inline_pmids = list(dict.fromkeys(inline_pmids))
    model_pmids = [
        str(p).strip() for p in parsed.cited_pmids if str(p).strip().isdigit()
    ]
    return inline_pmids, list(dict.fromkeys(model_pmids))


def build_medgraph_agent(
    retriever: HybridGraphRetriever,
    generator: GroundedRAGGenerator,
):
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    client = generator.client

    def plan_node(state: AgentState) -> dict:
        memory_ctx = build_memory_context(
            state["session_id"],
            chat_id=state["chat_id"],
        )
        prompt = f"USER QUESTION: {state['original_query']}"
        if memory_ctx:
            prompt = f"{memory_ctx}\n\n{prompt}"
        plan = _call_gemini_json(
            client=client,
            model_name=model_name,
            system_instruction=PLAN_INSTRUCTION,
            contents=prompt,
            schema=QueryPlan,
        )
        cleaned = [q.strip() for q in plan.sub_queries if q.strip()] or [state["original_query"]]
        pubmed_q = (plan.pubmed_query or state["original_query"]).strip()
        saved_facts = save_profile_facts(
            session_id=state["session_id"],
            facts=[f.model_dump() for f in plan.user_facts],
            source="chat",
        )
        if saved_facts:
            memory_ctx = build_memory_context(
                state["session_id"],
                chat_id=state["chat_id"],
            )
        detail = plan.reasoning
        if saved_facts:
            detail += f" (saved {len(saved_facts)} fact(s) to memory)"
        trace = list(state["trace"])
        trace.append({"node": "plan", "step": state["step"], "detail": detail})
        return {
            "memory_context": memory_ctx,
            "saved_facts_count": len(saved_facts),
            "sub_queries": cleaned,
            "pending_queries": cleaned,
            "pubmed_query": pubmed_q,
            "trace": trace,
        }

    def retrieve_node(state: AgentState) -> dict:
        pending = list(state["pending_queries"])
        seen = list(state["seen_queries"])
        query_to_run = None
        while pending:
            cand = pending.pop(0).strip()
            if cand and cand.lower() not in seen:
                query_to_run = cand
                seen.append(cand.lower())
                break
        if query_to_run is None:
            return {"pending_queries": pending, "seen_queries": seen}

        step = state["step"] + 1
        trace = list(state["trace"])
        try:
            res = search_hybrid(
                retriever=retriever,
                query=query_to_run,
                mode=state["mode"],
                top_k_papers=state["top_k_papers"],
                top_k_entities=6,
                edge_limit=20,
                path_limit=6,
            )
        except Exception as exc:
            trace.append(
                {
                    "node": "retrieve",
                    "step": step,
                    "detail": (
                        f"Local Neo4j unavailable ({exc}); switching to live PubMed fallback"
                    ),
                }
            )
            return {
                "step": step,
                "pending_queries": [],
                "seen_queries": seen,
                "local_graph_available": False,
                "local_graph_error": str(exc),
                "local_relevant": False,
                "needs_live_pubmed": True,
                "trace": trace,
            }

        curated_edges = annotate_edge_conflicts(
            res["evidence_edges"],
            default_source="curated_neo4j",
        )
        merged_papers = _merge_papers(state["papers"], res["papers"], limit=10)
        merged_entities = _merge_entities(state["linked_entities"], res["linked_entities"], limit=12)
        merged_edges = _merge_edges(state["evidence_edges"], curated_edges, limit=40)
        merged_paths = _merge_paths(state["multi_hop_paths"], res["multi_hop_paths"], limit=10)
        subgraph = _build_subgraph(merged_entities, merged_edges)
        trace.append(
            {
                "node": "retrieve",
                "step": step,
                "detail": (
                    f"Query '{query_to_run}' returned {len(res['papers'])} curated papers, "
                    f"{len(curated_edges)} edges, {len(res['multi_hop_paths'])} paths"
                ),
            }
        )
        return {
            "step": step,
            "pending_queries": pending,
            "seen_queries": seen,
            "papers": merged_papers,
            "linked_entities": merged_entities,
            "evidence_edges": merged_edges,
            "multi_hop_paths": merged_paths,
            "subgraph": subgraph,
            "trace": trace,
        }

    def grade_evidence_node(state: AgentState) -> dict:
        paper_lines = [f"- PMID {p['pmid']}: {p.get('title', '')}" for p in state["papers"][:8]]
        edge_lines = [
            f"- {e['source_name']} -[{e['relation']}|{e['polarity']}]-> {e['target_name']} (PMID {e['pmid']})"
            for e in state["evidence_edges"][:15]
        ]
        entity_lines = [
            f"- id={e['id']} | name={e['name']} ({e['type']})"
            for e in state["linked_entities"][:10]
        ]
        prompt = (
            f"QUESTION: {state['original_query']}\n"
            f"LOCAL QUERIES ALREADY RUN: {state['seen_queries']}\n"
            f"ALREADY EXPANDED ENTITIES: {state['expanded_entities']}\n"
            f"LIVE PUBMED ALLOWED: {state['allow_live_pubmed']}\n"
            f"LIVE PUBMED ALREADY ATTEMPTED: {state['live_pubmed_attempted']}\n\n"
            "LINKED ENTITIES:\n" + ("\n".join(entity_lines) or "None") + "\n\n"
            "TOP LOCAL PAPERS:\n" + ("\n".join(paper_lines) or "None") + "\n\n"
            "LOCAL EVIDENCE EDGES:\n" + ("\n".join(edge_lines) or "None")
        )
        if state["memory_context"]:
            prompt = f"{state['memory_context'][:1500]}\n\n{prompt}"

        grade = _call_gemini_json(
            client=client,
            model_name=model_name,
            system_instruction=GRADE_INSTRUCTION,
            contents=prompt,
            schema=EvidenceGrade,
        )
        valid_ids = {e["id"] for e in state["linked_entities"]}
        already_expanded = set(state["expanded_entities"])
        expand_ids = []
        pending = list(state["pending_queries"])
        seen_set = set(state["seen_queries"])

        if grade.local_relevant:
            expand_ids = [
                eid
                for eid in grade.expand_entity_ids
                if eid in valid_ids and eid not in already_expanded
            ][:2]
            if not grade.sufficient and grade.refined_query:
                ref_q = grade.refined_query.strip()
                if ref_q and ref_q.lower() not in seen_set:
                    pending.append(ref_q)

        candidate_queries = [
            q.strip() for q in (grade.pubmed_queries or []) if q and q.strip()
        ]
        if grade.pubmed_query and grade.pubmed_query.strip():
            pq = grade.pubmed_query.strip()
            if pq.lower() not in {c.lower() for c in candidate_queries}:
                candidate_queries.insert(0, pq)
        if not candidate_queries and state["pubmed_query"]:
            candidate_queries = [state["pubmed_query"].strip()]
        next_pubmed_queries = candidate_queries[:3]
        next_pubmed_query = (
            next_pubmed_queries[0] if next_pubmed_queries else state["pubmed_query"]
        )

        trace = list(state["trace"])
        trace.append({"node": "grade_evidence", "step": state["step"], "detail": grade.reasoning})
        return {
            "local_relevant": grade.local_relevant,
            "evidence_sufficient": grade.sufficient,
            "needs_live_pubmed": grade.needs_live_pubmed or (not grade.local_relevant),
            "pubmed_query": next_pubmed_query,
            "pubmed_queries": next_pubmed_queries,
            "missing_info": grade.missing_info,
            "pending_queries": pending,
            "pending_expand_ids": expand_ids,
            "trace": trace,
        }

    def expand_node(state: AgentState) -> dict:
        target_ids = list(state["pending_expand_ids"])[:2]
        expanded = list(state["expanded_entities"])
        new_edges = []
        new_paths = []
        step = state["step"] + 1
        trace = list(state["trace"])

        try:
            for eid in target_ids:
                info = inspect_entity(eid, limit=20)
                new_edges.extend(info["edges"])
                if eid not in expanded:
                    expanded.append(eid)
            if len(target_ids) >= 2:
                new_paths.extend(find_multi_hop_path(target_ids[0], target_ids[1], limit=6))
            elif len(state["linked_entities"]) >= 2:
                new_paths.extend(
                    find_multi_hop_path(
                        state["linked_entities"][0]["id"],
                        state["linked_entities"][1]["id"],
                        limit=6,
                    )
                )
        except Exception as exc:
            trace.append(
                {
                    "node": "expand",
                    "step": step,
                    "detail": f"Graph expansion skipped due to Neo4j error: {exc}",
                }
            )
            return {
                "step": step,
                "pending_expand_ids": [],
                "local_graph_available": False,
                "local_graph_error": str(exc),
                "trace": trace,
            }

        curated_new = annotate_edge_conflicts(
            new_edges,
            default_source="curated_neo4j",
        )
        merged_edges = _merge_edges(state["evidence_edges"], curated_new, limit=40)
        merged_paths = _merge_paths(state["multi_hop_paths"], new_paths, limit=10)
        subgraph = _build_subgraph(state["linked_entities"], merged_edges)
        trace.append(
            {
                "node": "expand",
                "step": step,
                "detail": f"Expanded {target_ids}; added {len(curated_new)} curated edges and {len(new_paths)} bridge paths",
            }
        )
        return {
            "step": step,
            "expanded_entities": expanded,
            "pending_expand_ids": [],
            "evidence_edges": merged_edges,
            "multi_hop_paths": merged_paths,
            "subgraph": subgraph,
            "trace": trace,
        }

    def live_pubmed_node(state: AgentState) -> dict:
        candidate_queries = list(state.get("pubmed_queries") or [])
        if not candidate_queries:
            for q in [
                state.get("pubmed_query"),
                *(state.get("sub_queries") or []),
                state.get("original_query"),
            ]:
                cleaned = (q or "").strip()
                if cleaned and cleaned.lower() not in {c.lower() for c in candidate_queries}:
                    candidate_queries.append(cleaned)
                if len(candidate_queries) >= 3:
                    break

        outcome = fetch_live_pubmed_multi(candidate_queries, max_search=12, max_papers=6)
        live_papers = outcome["papers"]
        queries_label = " | ".join(outcome["queries_run"])
        step = state["step"] + 1
        trace = list(state["trace"])
        if outcome["error"]:
            detail = f"Live PubMed lookup [{queries_label}] failed: {outcome['error']}"
        elif outcome["cached"]:
            detail = f"Loaded {len(live_papers)} cached live PubMed papers from [{queries_label}]"
        else:
            detail = f"Fetched {len(live_papers)} live PubMed papers from [{queries_label}] (saved to SQLite)"
        trace.append({"node": "live_pubmed", "step": step, "detail": detail})
        return {
            "step": step,
            "live_papers": live_papers,
            "live_pubmed_attempted": True,
            "live_pubmed_error": outcome["error"],
            "trace": trace,
        }

    def extract_live_subgraph_node(state: AgentState) -> dict:
        live_papers = state["live_papers"]
        if not live_papers:
            return {"live_graph_nodes": [], "live_graph_edges": []}

        valid_pmids = {str(p["pmid"]) for p in live_papers}
        paper_blocks = [
            f"PMID: {p['pmid']}\nTitle: {p.get('title', '')}\nAbstract: {(p.get('abstract') or '')[:1400]}"
            for p in live_papers
        ]
        prompt = (
            f"QUESTION: {state['original_query']}\n\n"
            "ABSTRACTS:\n" + "\n\n---\n\n".join(paper_blocks)
        )
        trace = list(state["trace"])
        try:
            extracted = _call_gemini_json(
                client=client,
                model_name=model_name,
                system_instruction=EXTRACT_GRAPH_INSTRUCTION,
                contents=prompt,
                schema=LiveSubgraphExtraction,
            )
            nodes_by_id: dict[str, dict] = {}
            edges = []
            seen_edge_keys = set()
            for triple in extracted.triples:
                pmid = str(triple.pmid).strip()
                if pmid not in valid_pmids:
                    continue
                if triple.source_type not in ALLOWED_ENTITY_TYPES or triple.target_type not in ALLOWED_ENTITY_TYPES:
                    continue
                if triple.relation not in ALLOWED_RELATIONS:
                    continue
                src_slug = _slugify(triple.source_name)
                tgt_slug = _slugify(triple.target_name)
                if not src_slug or not tgt_slug or src_slug == tgt_slug:
                    continue
                polarity = str(triple.polarity or "positive").strip().lower()
                if polarity not in {"positive", "negative", "uncertain"}:
                    polarity = "uncertain"
                src_id = f"live:{src_slug}"
                tgt_id = f"live:{tgt_slug}"
                dedup_key = (src_id, triple.relation, tgt_id, pmid, polarity)
                if dedup_key in seen_edge_keys:
                    continue
                seen_edge_keys.add(dedup_key)

                nodes_by_id.setdefault(
                    src_id,
                    {
                        "id": src_id,
                        "name": triple.source_name.strip(),
                        "type": triple.source_type,
                        "mention_count": 0,
                        "paper_count": 0,
                        "match_sources": ["pubmed_live"],
                        "trust_tier": "on_the_fly",
                        "seed": False,
                    },
                )
                nodes_by_id.setdefault(
                    tgt_id,
                    {
                        "id": tgt_id,
                        "name": triple.target_name.strip(),
                        "type": triple.target_type,
                        "mention_count": 0,
                        "paper_count": 0,
                        "match_sources": ["pubmed_live"],
                        "trust_tier": "on_the_fly",
                        "seed": False,
                    },
                )
                nodes_by_id[src_id]["mention_count"] += 1
                nodes_by_id[tgt_id]["mention_count"] += 1

                edge_id = f"{src_id}:{triple.relation}:{tgt_id}:{pmid}:{polarity}"
                edges.append(
                    {
                        "id": edge_id,
                        "evidence_id": edge_id,
                        "source": src_id,
                        "target": tgt_id,
                        "source_id": src_id,
                        "source_name": nodes_by_id[src_id]["name"],
                        "source_type": nodes_by_id[src_id]["type"],
                        "relation": triple.relation,
                        "target_id": tgt_id,
                        "target_name": nodes_by_id[tgt_id]["name"],
                        "target_type": nodes_by_id[tgt_id]["type"],
                        "polarity": polarity,
                        "confidence": round(float(triple.confidence), 2),
                        "confidence_calibrated": False,
                        "pmid": pmid,
                        "evidence_sentence": triple.evidence_sentence.strip(),
                        "extraction_source": "live_pubmed_llm",
                        "model_name": model_name,
                        "trust_tier": "on_the_fly",
                        "live_extracted": True,
                    }
                )

            edges = annotate_edge_conflicts(
                edges,
                default_source="live_pubmed_llm",
                default_model=model_name,
            )
            nodes = list(nodes_by_id.values())
            for node in nodes:
                pmids_for_node = {
                    e["pmid"] for e in edges if e["source_id"] == node["id"] or e["target_id"] == node["id"]
                }
                node["paper_count"] = len(pmids_for_node)
                if len(pmids_for_node) >= 2 or node["mention_count"] >= 2:
                    node["seed"] = True

            if nodes and edges:
                cache_live_subgraph(nodes, edges)
            conflict_count = sum(1 for e in edges if e.get("conflict"))
            detail = (
                f"Auto-extracted {len(nodes)} live nodes and {len(edges)} edges "
                f"(model={model_name}, conflicts={conflict_count})"
            )
            trace.append(
                {
                    "node": "extract_graph",
                    "step": state["step"],
                    "detail": detail,
                }
            )
            return {
                "live_graph_nodes": nodes,
                "live_graph_edges": edges,
                "trace": trace,
            }
        except Exception as exc:
            trace.append(
                {
                    "node": "extract_graph",
                    "step": state["step"],
                    "detail": f"Dynamic graph extraction skipped: {exc}",
                }
            )
            return {"live_graph_nodes": [], "live_graph_edges": [], "trace": trace}

    def synthesize_node(state: AgentState) -> dict:
        has_live = bool(state["live_papers"])
        if not state["local_relevant"]:
            papers_for_ctx = list(state["live_papers"])
            edges_for_ctx = annotate_edge_conflicts(
                list(state["live_graph_edges"]),
                default_source="live_pubmed_llm",
                default_model=model_name,
            )
            paths_for_ctx = []
        elif has_live:
            live_ids = {str(p["pmid"]) for p in state["live_papers"]}
            papers_for_ctx = list(state["live_papers"]) + [
                p for p in state["papers"] if str(p["pmid"]) not in live_ids
            ][:4]
            edges_for_ctx = _merge_edges(state["evidence_edges"], state["live_graph_edges"], limit=40)
            paths_for_ctx = state["multi_hop_paths"]
        else:
            papers_for_ctx = state["papers"]
            edges_for_ctx = annotate_edge_conflicts(
                state["evidence_edges"],
                default_source="curated_neo4j",
            )
            paths_for_ctx = state["multi_hop_paths"]

        context_payload = {
            "query": state["original_query"],
            "papers": papers_for_ctx,
            "evidence_edges": edges_for_ctx,
            "multi_hop_paths": paths_for_ctx,
        }
        context_text, paper_map = generator._build_context(context_payload)
        allowed_pmids = sorted(paper_map.keys())
        runs = state["synthesis_runs"] + 1

        if not allowed_pmids:
            trace = list(state["trace"])
            if not state.get("local_graph_available", True):
                detail = "Local Neo4j was unavailable and live PubMed returned no usable abstracts"
                msg = (
                    "The local Neo4j knowledge graph is currently unreachable, and live PubMed "
                    "fallback did not return usable abstracts."
                )
            else:
                detail = "No relevant local or live PubMed papers available for grounded synthesis"
                msg = (
                    "The local knowledge graph lacked relevant papers for this question, "
                    "and live PubMed fallback did not return usable abstracts."
                )
            if state["live_pubmed_error"]:
                detail += f" (PubMed error: {state['live_pubmed_error']})"
                msg += f" PubMed lookup error: {state['live_pubmed_error']}."
            trace.append({"node": "synthesize", "step": state["step"], "detail": detail})
            return {
                "answer": msg,
                "key_findings": [],
                "polarity_or_conflict_notes": state["missing_info"],
                "evidence_strength": "insufficient",
                "citations": [],
                "unverified_pmids": [],
                "paper_map": {},
                "synthesis_runs": runs,
                "trace": trace,
                "model": model_name,
                "claim_checks": [],
                "claim_support_rate": None,
                "claim_verification": {
                "status": "skipped_no_sources",
                "claims": [],
                "total_claims": 0,
                "entailed_count": 0,
                "contradicted_count": 0,
                "unsupported_count": 0,
                "insufficient_scope_count": 0,
                "claim_support_rate": None,
                "flagged_claims": [],
                "error": None,
             },
            }

        prov = summarize_provenance(edges_for_ctx)
        extra_rules = ""
        if state["memory_context"]:
            extra_rules += (
                f"\n\n{state['memory_context']}\n\n"
                "Connect the retrieved PubMed literature to the user's saved context/reports where relevant, "
                "without attaching [PMID: ...] tags to personal report values."
            )
        if not state.get("local_graph_available", True):
            extra_rules += (
                "\n\nCONTEXT SOURCE: Local Neo4j graph was temporarily unreachable; all papers "
                "below came from live PubMed fallback with on-the-fly LLM relation extraction."
            )
        elif has_live and not state["local_relevant"]:
            extra_rules += (
                "\n\nCONTEXT SOURCE: These abstracts were fetched live from PubMed for this "
                "session because the local Type 2 Diabetes/obesity graph had no relevant papers."
            )
        elif has_live:
            extra_rules += (
                "\n\nCONTEXT SOURCE: Combines curated Neo4j graph evidence with live PubMed "
                "abstracts and auto-extracted relations fetched to fill coverage gaps."
            )

        extra_rules += (
            f"\nPROVENANCE COUNTS: curated_edges={prov['curated_edge_count']}, "
            f"auto_extracted_live_edges={prov['live_edge_count']}."
        )
        if prov["conflict_pairs"]:
            conflict_lines = [
                f"- {p['source_name']} -[{p['relation']}]-> {p['target_name']} "
                f"(polarities={p['polarities']}, PMIDs={p['pmids']})"
                for p in prov["conflict_pairs"][:8]
            ]
            extra_rules += (
                "\nCONTRADICTORY EVIDENCE DETECTED (report both sides explicitly):\n"
                + "\n".join(conflict_lines)
            )
        if state["missing_info"]:
            extra_rules += (
                f"\nAcknowledge remaining gaps if the abstracts still do not cover: {state['missing_info']}"
            )
        if runs > 1:
         correction_parts = []
         if state["unverified_pmids"]:
             correction_parts.append(
                 f"Previous draft cited unverified PMIDs {state['unverified_pmids']} or omitted inline citations."
             )
         flagged = (state.get("claim_verification") or {}).get("flagged_claims") or []
         if flagged:
             flagged_lines = "\n".join(
                 f"- [{c['verdict']}] {c['claim']} (reason: {c['reason']})"
                 for c in flagged[:6]
             )
             correction_parts.append(
                 "Claim-level verification flagged these claims as NOT entailed by their cited abstracts:\n"
                 f"{flagged_lines}\n"
                 "Remove, soften, or correct each flagged claim so every biomedical statement is strictly supported by its cited abstract."
             )
         extra_rules += (
             "\n\nCORRECTION REQUIRED:\n"
             + "\n".join(correction_parts)
             + f"\nCite strictly using ONLY PMIDs from: {allowed_pmids}."
         )

        parsed = _call_gemini_json(
            client=client,
            model_name=model_name,
            system_instruction=SYSTEM_INSTRUCTION + SYNTH_ADDENDUM,
            contents=context_text + extra_rules,
            schema=GeneratedAnswer,
        )
        inline_pmids, model_pmids = _extract_inline_pmids(parsed)
        trace = list(state["trace"])
        trace.append(
            {
                "node": "synthesize",
                "step": state["step"],
                "detail": (
                    f"Draft {runs}: {len(inline_pmids)} inline PMID tags "
                    f"(strength={parsed.evidence_strength}, live_papers={len(state['live_papers'])}, "
                    f"conflicts={prov['conflict_edge_count']})"
                ),
            }
        )
        return {
            "answer": parsed.answer,
            "key_findings": parsed.key_findings,
            "polarity_or_conflict_notes": parsed.polarity_or_conflict_notes,
            "evidence_strength": parsed.evidence_strength,
            "unverified_pmids": list(dict.fromkeys(inline_pmids + model_pmids)),
            "citations": [
                {"pmid": p} for p in (inline_pmids if inline_pmids else model_pmids)
            ],
            "paper_map": paper_map,
            "synthesis_runs": runs,
            "trace": trace,
            "model": model_name,
        }

    def verify_citations_node(state: AgentState) -> dict:
        paper_map = state["paper_map"]
        allowed = set(paper_map.keys())
        raw_cited = [c["pmid"] for c in state["citations"]]
        verified_ids = [p for p in raw_cited if p in allowed]
        unverified_ids = [
            p for p in dict.fromkeys(state["unverified_pmids"]) if p not in allowed
        ]
        verified_citations = [paper_map[p] for p in verified_ids]

        relevant_edges = [
            e
            for e in (state["evidence_edges"] + state["live_graph_edges"])
            if str(e.get("pmid") or "").strip() in allowed
        ]
        verification = verify_answer_claims(
            client=client,
            model_name=model_name,
            answer=state["answer"],
            key_findings=state["key_findings"],
            paper_map=paper_map,
            source_papers=list(state["live_papers"]) + list(state["papers"]),
            evidence_edges=relevant_edges,
            memory_context=state["memory_context"],
        )

        prev_strength = state["evidence_strength"]
        final_strength = adjust_evidence_strength(prev_strength, verification)

        parts = [f"PMIDs: {len(verified_citations)} valid"]
        if unverified_ids:
            parts.append(f"{len(unverified_ids)} unverified {unverified_ids}")
        if verification["status"] == "verified":
            total = verification["total_claims"]
            entailed = verification["entailed_count"]
            pct = (
                f"{round(verification['claim_support_rate'] * 100)}%"
                if verification["claim_support_rate"] is not None
                else "n/a"
            )
            parts.append(f"Claims: {entailed}/{total} entailed ({pct})")
            if verification["contradicted_count"]:
                parts.append(f"{verification['contradicted_count']} contradicted")
            if verification["unsupported_count"]:
                parts.append(f"{verification['unsupported_count']} unsupported")
        elif verification["status"] == "fallback_pmid_only":
            parts.append("Claim verifier unavailable (fell back to PMID check)")
        if final_strength != prev_strength:
            parts.append(f"strength {prev_strength} -> {final_strength}")

        trace = list(state["trace"])
        trace.append(
            {
                "node": "verify",
                "step": state["step"],
                "detail": " · ".join(parts),
            }
        )
        return {
            "citations": verified_citations,
            "unverified_pmids": unverified_ids,
            "evidence_strength": final_strength,
            "claim_checks": verification["claims"],
            "claim_support_rate": verification["claim_support_rate"],
            "claim_verification": verification,
            "trace": trace,
        }
    def save_memory_node(state: AgentState) -> dict:
        ensure_chat_exists(state["chat_id"], state["session_id"], state["original_query"])
        result_snapshot = compact_result_for_storage(format_agent_result(state))
        save_message(
            state["session_id"],
            "user",
            state["original_query"],
            meta={"engine": "agent", "mode": state["mode"]},
            chat_id=state["chat_id"],
        )
        save_message(
            state["session_id"],
            "assistant",
            state["answer"],
            meta={
                "engine": "agent",
                "mode": state["mode"],
                "citations": [c.get("pmid") for c in state["citations"]],
                "evidence_strength": state["evidence_strength"],
                "live_pubmed_used": bool(state["live_papers"]),
                "live_graph_used": bool(state["live_graph_edges"]),
                "result": result_snapshot,
            },
            chat_id=state["chat_id"],
        )
        return {}

    def route_after_retrieve(state: AgentState) -> str:
        if not state.get("local_graph_available", True):
            if state["allow_live_pubmed"] and not state["live_pubmed_attempted"]:
                return "live_pubmed"
            return "synthesize"
        if state["step"] >= state["max_steps"]:
            return "synthesize"
        if state["pending_queries"]:
            return "retrieve"
        return "grade_evidence"

    def route_after_grade(state: AgentState) -> str:
        if state["evidence_sufficient"] or state["step"] >= state["max_steps"]:
            return "synthesize"
        can_fetch_live = (
            state["allow_live_pubmed"]
            and not state["live_pubmed_attempted"]
            and state["needs_live_pubmed"]
        )
        if can_fetch_live and not state["local_relevant"]:
            return "live_pubmed"
        if state["pending_queries"]:
            return "retrieve"
        if state["pending_expand_ids"] and state["local_relevant"]:
            return "expand"
        if can_fetch_live:
            return "live_pubmed"
        return "synthesize"

    def route_after_expand(state: AgentState) -> str:
        if state["step"] >= state["max_steps"]:
            return "synthesize"
        return "grade_evidence"

    def route_after_live(state: AgentState) -> str:
        if state["live_papers"]:
            return "extract_graph"
        return "synthesize"
    def route_after_verify(state: AgentState) -> str:
        cv = state.get("claim_verification") or {}
        has_bad_claims = (
            int(cv.get("contradicted_count") or 0) > 0
            or int(cv.get("unsupported_count") or 0) > 0
        )
        needs_fix = (
            bool(state["unverified_pmids"])
            or (bool(state["paper_map"]) and len(state["citations"]) == 0)
            or (cv.get("status") == "verified" and has_bad_claims)
        )
        if needs_fix and state["synthesis_runs"] < state["max_synthesis_runs"]:
            return "synthesize"
        return "save_memory"
   
    workflow = StateGraph(AgentState)
    workflow.add_node("plan", plan_node)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("grade_evidence", grade_evidence_node)
    workflow.add_node("expand", expand_node)
    workflow.add_node("live_pubmed", live_pubmed_node)
    workflow.add_node("extract_graph", extract_live_subgraph_node)
    workflow.add_node("synthesize", synthesize_node)
    workflow.add_node("verify", verify_citations_node)
    workflow.add_node("save_memory", save_memory_node)

    workflow.add_edge(START, "plan")
    workflow.add_edge("plan", "retrieve")
    workflow.add_conditional_edges(
        "retrieve",
        route_after_retrieve,
        {
            "retrieve": "retrieve",
            "grade_evidence": "grade_evidence",
            "live_pubmed": "live_pubmed",
            "synthesize": "synthesize",
        },
    )
    workflow.add_conditional_edges(
        "grade_evidence",
        route_after_grade,
        {
            "retrieve": "retrieve",
            "expand": "expand",
            "live_pubmed": "live_pubmed",
            "synthesize": "synthesize",
        },
    )
    workflow.add_conditional_edges(
        "expand",
        route_after_expand,
        {
            "grade_evidence": "grade_evidence",
            "synthesize": "synthesize",
        },
    )
    workflow.add_conditional_edges(
        "live_pubmed",
        route_after_live,
        {
            "extract_graph": "extract_graph",
            "synthesize": "synthesize",
        },
    )
    workflow.add_edge("extract_graph", "synthesize")
    workflow.add_edge("synthesize", "verify")
    workflow.add_conditional_edges(
        "verify",
        route_after_verify,
        {
            "synthesize": "synthesize",
            "save_memory": "save_memory",
        },
    )
    workflow.add_edge("save_memory", END)
    return workflow.compile()


def make_initial_state(
    query: str,
    mode: str = "hybrid",
    top_k_papers: int = 6,
    max_steps: int = 4,
    allow_live_pubmed: bool = True,
    session_id: str = "default",
    chat_id: str | None = None,
    
) -> AgentState:
    resolved_chat_id = (chat_id or "").strip() or uuid.uuid4().hex[:12]
    return {
        "session_id": session_id or "default",
        "chat_id": resolved_chat_id,
        "original_query": query,
        "mode": mode,
        "top_k_papers": top_k_papers,
        "allow_live_pubmed": allow_live_pubmed,
        "memory_context": "",
        "saved_facts_count": 0,
        "step": 0,
        "max_steps": max_steps,
        "sub_queries": [],
        "pending_queries": [],
        "seen_queries": [],
        "pubmed_query": query,
        "pubmed_queries": [],
        "expanded_entities": [],
        "linked_entities": [],
        "papers": [],
        "live_papers": [],
        "live_graph_nodes": [],
        "live_graph_edges": [],
        "evidence_edges": [],
        "multi_hop_paths": [],
        "subgraph": {"nodes": [], "edges": []},
        "local_graph_available": True,
        "local_graph_error": None,
        "local_relevant": True,
        "evidence_sufficient": False,
        "needs_live_pubmed": False,
        "live_pubmed_attempted": False,
        "live_pubmed_error": None,
        "missing_info": [],
        "pending_expand_ids": [],
        "answer": "",
        "key_findings": [],
        "polarity_or_conflict_notes": [],
        "evidence_strength": "insufficient",
        "citations": [],
        "unverified_pmids": [],
        "claim_checks": [],
        "claim_support_rate": None,
        "claim_verification": {},
        "paper_map": {},
        "synthesis_runs": 0,
        "max_synthesis_runs": 2,
        "trace": [],
        "model": "",
        
    }


def format_agent_result(final_state: dict) -> dict:
    live_papers = final_state["live_papers"]
    live_nodes = final_state["live_graph_nodes"]
    live_edges = final_state["live_graph_edges"]
    local_relevant = final_state["local_relevant"]

    if not local_relevant:
        out_papers = live_papers
        out_edges = annotate_edge_conflicts(
            live_edges,
            default_source="live_pubmed_llm",
            default_model=final_state.get("model", ""),
        )
        out_paths = []
        out_entities = live_nodes
        out_subgraph = (
            _build_subgraph(live_nodes, out_edges)
            if out_edges
            else {"nodes": [], "edges": []}
        )
    elif live_papers:
        live_ids = {str(p["pmid"]) for p in live_papers}
        out_papers = live_papers + [
            p for p in final_state["papers"] if str(p["pmid"]) not in live_ids
        ][:6]
        out_entities = _merge_entities(final_state["linked_entities"], live_nodes, limit=18)
        out_edges = _merge_edges(final_state["evidence_edges"], live_edges, limit=40)
        out_paths = final_state["multi_hop_paths"]
        out_subgraph = _build_subgraph(out_entities, out_edges)
    else:
        out_papers = final_state["papers"]
        out_edges = annotate_edge_conflicts(
            final_state["evidence_edges"],
            default_source="curated_neo4j",
        )
        out_paths = final_state["multi_hop_paths"]
        out_entities = final_state["linked_entities"]
        out_subgraph = _build_subgraph(out_entities, out_edges)

    prov = summarize_provenance(out_edges)

    return {
        "session_id": final_state["session_id"],
        "chat_id": final_state["chat_id"],
        "query": final_state["original_query"],
        "mode": final_state["mode"],
        "sub_queries": final_state["sub_queries"],
        "pubmed_query": (
            final_state["pubmed_query"] if final_state["live_pubmed_attempted"] else None
        ),
        "steps_taken": final_state["step"],
        "local_graph_available": final_state.get("local_graph_available", True),
        "local_graph_error": final_state.get("local_graph_error"),
        "local_relevant": local_relevant,
        "evidence_sufficient": final_state["evidence_sufficient"],
        "live_pubmed_used": bool(live_papers),
        "live_pubmed_count": len(live_papers),
        "live_graph_used": bool(live_edges),
        "curated_edge_count": prov["curated_edge_count"],
        "live_edge_count": prov["live_edge_count"],
        "conflict_count": prov["conflict_edge_count"],
        "conflict_pairs": prov["conflict_pairs"],
        "saved_facts_count": final_state["saved_facts_count"],
        "missing_info": final_state["missing_info"],
        "answer": final_state["answer"],
        "key_findings": final_state["key_findings"],
        "polarity_or_conflict_notes": final_state["polarity_or_conflict_notes"],
        "evidence_strength": final_state["evidence_strength"],
        "citations": final_state["citations"],
        "unverified_pmids": final_state["unverified_pmids"],
        "claim_support_rate": final_state.get("claim_support_rate"),
        "claim_checks": final_state.get("claim_checks") or [],
        "claim_verification": final_state.get("claim_verification") or {},
        "linked_entities": out_entities,
        "papers": out_papers,
        "evidence_edges": out_edges,
        "multi_hop_paths": out_paths,
        "subgraph": out_subgraph,
        "trace": final_state["trace"],
        "model": final_state["model"],
        
    }


def run_medgraph_agent(
    agent_app,
    query: str,
    mode: str = "hybrid",
    top_k_papers: int = 6,
    max_steps: int = 4,
    allow_live_pubmed: bool = True,
    session_id: str = "default",
    chat_id: str | None = None,
) -> dict:
    initial_state = make_initial_state(
        query=query,
        mode=mode,
        top_k_papers=top_k_papers,
        max_steps=max_steps,
        allow_live_pubmed=allow_live_pubmed,
        session_id=session_id,
        chat_id=chat_id,
    )
    final_state = agent_app.invoke(initial_state)
    return format_agent_result(final_state)


def stream_medgraph_agent(
    agent_app,
    query: str,
    mode: str = "hybrid",
    top_k_papers: int = 6,
    max_steps: int = 4,
    allow_live_pubmed: bool = True,
    session_id: str = "default",
    chat_id: str | None = None,
):
    state = make_initial_state(
        query=query,
        mode=mode,
        top_k_papers=top_k_papers,
        max_steps=max_steps,
        allow_live_pubmed=allow_live_pubmed,
        session_id=session_id,
        chat_id=chat_id,
    )
    for chunk in agent_app.stream(state, stream_mode="updates"):
        if not isinstance(chunk, dict):
            continue
        for update in chunk.values():
            if not isinstance(update, dict):
                continue
            prev_len = len(state.get("trace", []))
            state.update(update)
            new_trace = state.get("trace", [])
            if len(new_trace) > prev_len:
                for entry in new_trace[prev_len:]:
                    yield {"event": "step", "data": entry}
    yield {"event": "done", "data": format_agent_result(state)}