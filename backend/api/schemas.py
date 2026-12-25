from typing import Literal

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    top_k_papers: int = Field(default=6, ge=1, le=15)
    top_k_entities: int = Field(default=6, ge=1, le=12)
    edge_limit: int = Field(default=25, ge=5, le=60)
    path_limit: int = Field(default=8, ge=1, le=20)
    generate_answer: bool = True
    session_id: str = "default"
    chat_id: str | None = None


class SearchResponse(BaseModel):
    query: str
    mode: str
    linked_entities: list[dict]
    papers: list[dict]
    evidence_edges: list[dict]
    multi_hop_paths: list[dict]
    subgraph: dict


class AskResponse(SearchResponse):
    chat_id: str | None = None
    answer: str | None = None
    key_findings: list[str] = Field(default_factory=list)
    polarity_or_conflict_notes: list[str] = Field(default_factory=list)
    evidence_strength: str | None = None
    citations: list[dict] = Field(default_factory=list)
    unverified_pmids: list[str] = Field(default_factory=list)
    model: str | None = None