from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.agent.graph import build_medgraph_agent, run_medgraph_agent
from backend.api.routes import get_generator, get_retriever

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentAskRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    top_k_papers: int = Field(default=6, ge=1, le=12)
    max_steps: int = Field(default=4, ge=1, le=6)
    allow_live_pubmed: bool = True


class AgentAskResponse(BaseModel):
    query: str
    mode: str
    sub_queries: list[str]
    pubmed_query: str | None = None
    steps_taken: int
    local_relevant: bool
    evidence_sufficient: bool
    live_pubmed_used: bool
    live_pubmed_count: int
    missing_info: list[str]
    answer: str
    key_findings: list[str]
    polarity_or_conflict_notes: list[str]
    evidence_strength: str
    citations: list[dict]
    unverified_pmids: list[str]
    linked_entities: list[dict]
    papers: list[dict]
    evidence_edges: list[dict]
    multi_hop_paths: list[dict]
    subgraph: dict
    trace: list[dict]
    model: str


@lru_cache(maxsize=1)
def get_agent_app():
    return build_medgraph_agent(get_retriever(), get_generator())


@router.post("/ask", response_model=AgentAskResponse)
def ask_agent(payload: AgentAskRequest):
    try:
        result = run_medgraph_agent(
            agent_app=get_agent_app(),
            query=payload.query,
            mode=payload.mode,
            top_k_papers=payload.top_k_papers,
            max_steps=payload.max_steps,
            allow_live_pubmed=payload.allow_live_pubmed,
        )
        return AgentAskResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Agent run failed: {exc}")
