import json
import os
import re
import time
from typing import TypedDict

from dotenv import load_dotenv
from google import genai
from google.genai import types
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from backend.agent.tools import (
    fetch_live_pubmed,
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

PLAN_INSTRUCTION = (
    "You decompose biomedical research questions for MedGraph, which has a curated "
    "local PubMed knowledge graph focused on Type 2 Diabetes Mellitus, obesity, and "
    "metabolic comorbidities, plus an optional live PubMed fallback tool. "
    "Return 1 focused sub-query for simple questions or 2 to 3 distinct sub-queries "
    "for multi-part comparisons. Fix spelling errors in medical terms. "
    "Also provide a concise keyword-style pubmed_query suitable for NCBI PubMed search."
)

GRADE_INSTRUCTION = (
    "You audit whether the retrieved local PubMed papers and knowledge-graph edges "
    "actually address the biomedical question. "
    "Set local_relevant=false if the retrieved papers are mostly about an unrelated "
    "condition (for example, diabetes or obesity papers returned for a pneumonia question). "
    "Set sufficient=true only when the retrieved local evidence directly answers the "
    "key parts of the question. "
    "When local_relevant=false or key facts are missing (such as drug contraindications "
    "or interactions absent from local edges), set sufficient=false, needs_live_pubmed=true, "
    "and write a clean, concise PubMed keyword query (fixing typos and stripping question phrasing) "
    "in pubmed_query. "
    "Only propose refined_query or expand_entity_ids when local_relevant=true."
)

LIVE_PUBMED_SYNTH_NOTE = (
    " When papers include live PubMed abstracts fetched for this session, cite them "
    "inline as [PMID: <number>] exactly like local papers, and briefly note whether "
    "evidence came from live PubMed search because the local graph lacked coverage."
)


class QueryPlan(BaseModel):
    sub_queries: list[str] = Field(min_length=1, max_length=3)
    pubmed_query: str
    reasoning: str


class EvidenceGrade(BaseModel):
    sufficient: bool
    local_relevant: bool = True
    needs_live_pubmed: bool = False
    pubmed_query: str | None = None
    missing_info: list[str] = Field(default_factory=list)
    refined_query: str | None = None
    expand_entity_ids: list[str] = Field(default_factory=list)
    reasoning: str


class AgentState(TypedDict):
    original_query: str
    mode: str
    top_k_papers: int
    allow_live_pubmed: bool
    step: int
    max_steps: int
    sub_queries: list[str]
    pending_queries: list[str]
    seen_queries: list[str]
    pubmed_query: str
    expanded_entities: list[str]
    linked_entities: list[dict]
    papers: list[dict]
    live_papers: list[dict]
    evidence_edges: list[dict]
    multi_hop_paths: list[dict]
    subgraph: dict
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
    paper_map: dict[str, dict]
    synthesis_runs: int
    max_synthesis_runs: int
    trace: list[dict]
    model: str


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
            prev_sources = prev.get("sources") or []
            new_sources = p.get("sources") or []
            prev["sources"] = list(dict.fromkeys(prev_sources + new_sources))
            if float(p.get("rrf_score") or 0.0) > float(prev.get("rrf_score") or 0.0):
                prev["rrf_score"] = p.get("rrf_score")
    ranked = sorted(
        by_pmid.values(),
        key=lambda x: float(x.get("rrf_score") or 0.0),
        reverse=True,
    )
    return ranked[:limit]


def _merge_entities(existing: list[dict], incoming: list[dict], limit: int = 12) -> list[dict]:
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


def _merge_edges(existing: list[dict], incoming: list[dict], limit: int = 35) -> list[dict]:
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
    ranked = sorted(
        by_id.values(),
        key=lambda e: float(e.get("relevance_score") or e.get("confidence") or 0.0),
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
        if key not in by_key:
            by_key[key] = dict(path)
        elif path.get("cross_paper") and not by_key[key].get("cross_paper"):
            by_key[key] = dict(path)
    ranked = sorted(
        by_key.values(),
        key=lambda p: (bool(p.get("cross_paper")), int(p.get("supporting_pairs") or 1)),
        reverse=True,
    )
    return ranked[:limit]


def _build_subgraph(entities: list[dict], edges: list[dict]) -> dict:
    seed_ids = {e["id"] for e in entities}
    nodes_by_id: dict[str, dict] = {
        e["id"]: {
            "id": e["id"],
            "name": e["name"],
            "type": e["type"],
            "seed": True,
        }
        for e in entities
    }
    clean_edges = []
    for edge in edges:
        src = edge["source_id"]
        tgt = edge["target_id"]
        nodes_by_id.setdefault(
            src,
            {
                "id": src,
                "name": edge["source_name"],
                "type": edge["source_type"],
                "seed": src in seed_ids,
            },
        )
        nodes_by_id.setdefault(
            tgt,
            {
                "id": tgt,
                "name": edge["target_name"],
                "type": edge["target_type"],
                "seed": tgt in seed_ids,
            },
        )
        clean_edges.append(
            {
                "id": edge.get("evidence_id") or edge.get("id"),
                "source": src,
                "target": tgt,
                "relation": edge["relation"],
                "polarity": edge["polarity"],
                "confidence": edge["confidence"],
                "pmid": edge["pmid"],
                "evidence_sentence": edge["evidence_sentence"],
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
        plan = _call_gemini_json(
            client=client,
            model_name=model_name,
            system_instruction=PLAN_INSTRUCTION,
            contents=f"User question: {state['original_query']}",
            schema=QueryPlan,
        )
        cleaned = [q.strip() for q in plan.sub_queries if q.strip()]
        if not cleaned:
            cleaned = [state["original_query"]]
        pubmed_q = (plan.pubmed_query or state["original_query"]).strip()
        trace = list(state["trace"])
        trace.append(
            {
                "node": "plan",
                "step": state["step"],
                "detail": plan.reasoning,
            }
        )
        return {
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

        res = search_hybrid(
            retriever=retriever,
            query=query_to_run,
            mode=state["mode"],
            top_k_papers=state["top_k_papers"],
            top_k_entities=6,
            edge_limit=20,
            path_limit=6,
        )
        merged_papers = _merge_papers(state["papers"], res["papers"], limit=10)
        merged_entities = _merge_entities(
            state["linked_entities"], res["linked_entities"], limit=12
        )
        merged_edges = _merge_edges(
            state["evidence_edges"], res["evidence_edges"], limit=35
        )
        merged_paths = _merge_paths(
            state["multi_hop_paths"], res["multi_hop_paths"], limit=10
        )
        subgraph = _build_subgraph(merged_entities, merged_edges)
        step = state["step"] + 1
        trace = list(state["trace"])
        trace.append(
            {
                "node": "retrieve",
                "step": step,
                "detail": (
                    f"Query '{query_to_run}' returned {len(res['papers'])} local papers, "
                    f"{len(res['evidence_edges'])} edges, {len(res['multi_hop_paths'])} paths"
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
        paper_lines = [
            f"- PMID {p['pmid']}: {p.get('title', '')}" for p in state["papers"][:8]
        ]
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

        next_pubmed_query = (grade.pubmed_query or state["pubmed_query"]).strip()
        trace = list(state["trace"])
        trace.append(
            {
                "node": "grade_evidence",
                "step": state["step"],
                "detail": grade.reasoning,
            }
        )
        return {
            "local_relevant": grade.local_relevant,
            "evidence_sufficient": grade.sufficient,
            "needs_live_pubmed": grade.needs_live_pubmed or (not grade.local_relevant),
            "pubmed_query": next_pubmed_query,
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

        merged_edges = _merge_edges(state["evidence_edges"], new_edges, limit=35)
        merged_paths = _merge_paths(state["multi_hop_paths"], new_paths, limit=10)
        subgraph = _build_subgraph(state["linked_entities"], merged_edges)
        step = state["step"] + 1
        trace = list(state["trace"])
        trace.append(
            {
                "node": "expand",
                "step": step,
                "detail": f"Expanded {target_ids}; added {len(new_edges)} edges and {len(new_paths)} bridge paths",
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
        q = (state["pubmed_query"] or state["original_query"]).strip()
        outcome = fetch_live_pubmed(q, max_search=8, max_papers=5)
        live_papers = outcome["papers"]
        step = state["step"] + 1
        trace = list(state["trace"])
        if outcome["error"]:
            detail = f"Live PubMed lookup for '{q}' failed: {outcome['error']}"
        elif outcome["cached"]:
            detail = f"Loaded {len(live_papers)} cached live PubMed papers for '{q}'"
        else:
            detail = f"Fetched {len(live_papers)} live PubMed papers for '{q}' (session-only cache)"
        trace.append(
            {
                "node": "live_pubmed",
                "step": step,
                "detail": detail,
            }
        )
        return {
            "step": step,
            "live_papers": live_papers,
            "live_pubmed_attempted": True,
            "live_pubmed_error": outcome["error"],
            "trace": trace,
        }

    def synthesize_node(state: AgentState) -> dict:
        has_live = bool(state["live_papers"])
        if not state["local_relevant"]:
            papers_for_ctx = list(state["live_papers"])
            edges_for_ctx = []
            paths_for_ctx = []
        elif has_live:
            papers_for_ctx = list(state["live_papers"]) + [
                p
                for p in state["papers"]
                if str(p["pmid"]) not in {str(lp["pmid"]) for lp in state["live_papers"]}
            ][:4]
            edges_for_ctx = state["evidence_edges"]
            paths_for_ctx = state["multi_hop_paths"]
        else:
            papers_for_ctx = state["papers"]
            edges_for_ctx = state["evidence_edges"]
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
            detail = "No relevant local or live PubMed papers available for grounded synthesis"
            if state["live_pubmed_error"]:
                detail += f" (PubMed error: {state['live_pubmed_error']})"
            trace.append({"node": "synthesize", "step": state["step"], "detail": detail})
            msg = (
                "The local knowledge graph lacked relevant papers for this question, "
                "and live PubMed fallback did not return usable abstracts."
            )
            if state["live_pubmed_error"]:
                msg += f" PubMed lookup error: {state['live_pubmed_error']}."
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
            }

        extra_rules = ""
        if has_live and not state["local_relevant"]:
            extra_rules += (
                "\n\nCONTEXT SOURCE: These abstracts were fetched live from PubMed for this "
                "session because the local Type 2 Diabetes/obesity graph had no relevant papers."
            )
        elif has_live:
            extra_rules += (
                "\n\nCONTEXT SOURCE: Combines local knowledge-graph evidence with live PubMed "
                "abstracts fetched to fill coverage gaps."
            )
        if state["missing_info"]:
            extra_rules += (
                f"\nAcknowledge remaining gaps if the abstracts still do not cover: {state['missing_info']}"
            )
        if runs > 1:
            extra_rules += (
                f"\n\nCORRECTION REQUIRED: Previous draft cited unverified PMIDs {state['unverified_pmids']} "
                f"or omitted inline citations. Rewrite strictly using ONLY PMIDs from: {allowed_pmids}."
            )

        parsed = _call_gemini_json(
            client=client,
            model_name=model_name,
            system_instruction=SYSTEM_INSTRUCTION + LIVE_PUBMED_SYNTH_NOTE,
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
                    f"(strength={parsed.evidence_strength}, live_papers={len(state['live_papers'])})"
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
        trace = list(state["trace"])
        trace.append(
            {
                "node": "verify",
                "step": state["step"],
                "detail": (
                    f"Verified {len(verified_citations)} citations"
                    if not unverified_ids
                    else f"Flagged {len(unverified_ids)} unverified PMIDs: {unverified_ids}"
                ),
            }
        )
        return {
            "citations": verified_citations,
            "unverified_pmids": unverified_ids,
            "trace": trace,
        }

    def route_after_retrieve(state: AgentState) -> str:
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

    def route_after_verify(state: AgentState) -> str:
        needs_fix = bool(state["unverified_pmids"]) or (
            bool(state["paper_map"]) and len(state["citations"]) == 0
        )
        if needs_fix and state["synthesis_runs"] < state["max_synthesis_runs"]:
            return "synthesize"
        return END

    workflow = StateGraph(AgentState)
    workflow.add_node("plan", plan_node)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("grade_evidence", grade_evidence_node)
    workflow.add_node("expand", expand_node)
    workflow.add_node("live_pubmed", live_pubmed_node)
    workflow.add_node("synthesize", synthesize_node)
    workflow.add_node("verify", verify_citations_node)

    workflow.add_edge(START, "plan")
    workflow.add_edge("plan", "retrieve")
    workflow.add_conditional_edges(
        "retrieve",
        route_after_retrieve,
        {
            "retrieve": "retrieve",
            "grade_evidence": "grade_evidence",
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
    workflow.add_edge("live_pubmed", "synthesize")
    workflow.add_edge("synthesize", "verify")
    workflow.add_conditional_edges(
        "verify",
        route_after_verify,
        {
            "synthesize": "synthesize",
            END: END,
        },
    )
    return workflow.compile()


def run_medgraph_agent(
    agent_app,
    query: str,
    mode: str = "hybrid",
    top_k_papers: int = 6,
    max_steps: int = 4,
    allow_live_pubmed: bool = True,
) -> dict:
    initial_state: AgentState = {
        "original_query": query,
        "mode": mode,
        "top_k_papers": top_k_papers,
        "allow_live_pubmed": allow_live_pubmed,
        "step": 0,
        "max_steps": max_steps,
        "sub_queries": [],
        "pending_queries": [],
        "seen_queries": [],
        "pubmed_query": query,
        "expanded_entities": [],
        "linked_entities": [],
        "papers": [],
        "live_papers": [],
        "evidence_edges": [],
        "multi_hop_paths": [],
        "subgraph": {"nodes": [], "edges": []},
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
        "paper_map": {},
        "synthesis_runs": 0,
        "max_synthesis_runs": 2,
        "trace": [],
        "model": "",
    }
    final_state = agent_app.invoke(initial_state)

    live_papers = final_state["live_papers"]
    local_relevant = final_state["local_relevant"]

    if not local_relevant:
        out_papers = live_papers
        out_edges = []
        out_paths = []
        out_entities = []
        out_subgraph = {"nodes": [], "edges": []}
    elif live_papers:
        live_ids = {str(p["pmid"]) for p in live_papers}
        out_papers = live_papers + [
            p for p in final_state["papers"] if str(p["pmid"]) not in live_ids
        ][:6]
        out_edges = final_state["evidence_edges"]
        out_paths = final_state["multi_hop_paths"]
        out_entities = final_state["linked_entities"]
        out_subgraph = final_state["subgraph"]
    else:
        out_papers = final_state["papers"]
        out_edges = final_state["evidence_edges"]
        out_paths = final_state["multi_hop_paths"]
        out_entities = final_state["linked_entities"]
        out_subgraph = final_state["subgraph"]

    return {
        "query": final_state["original_query"],
        "mode": final_state["mode"],
        "sub_queries": final_state["sub_queries"],
        "pubmed_query": final_state["pubmed_query"] if final_state["live_pubmed_attempted"] else None,
        "steps_taken": final_state["step"],
        "local_relevant": local_relevant,
        "evidence_sufficient": final_state["evidence_sufficient"],
        "live_pubmed_used": bool(live_papers),
        "live_pubmed_count": len(live_papers),
        "missing_info": final_state["missing_info"],
        "answer": final_state["answer"],
        "key_findings": final_state["key_findings"],
        "polarity_or_conflict_notes": final_state["polarity_or_conflict_notes"],
        "evidence_strength": final_state["evidence_strength"],
        "citations": final_state["citations"],
        "unverified_pmids": final_state["unverified_pmids"],
        "linked_entities": out_entities,
        "papers": out_papers,
        "evidence_edges": out_edges,
        "multi_hop_paths": out_paths,
        "subgraph": out_subgraph,
        "trace": final_state["trace"],
        "model": final_state["model"],
    }
