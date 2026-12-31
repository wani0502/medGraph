import json
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.agent.graph import (
    build_medgraph_agent,
    run_medgraph_agent,
    stream_medgraph_agent,
)
from backend.agent.memory import (
    clear_messages,
    clear_session_memory,
    create_chat,
    delete_chat,
    delete_health_report,
    delete_profile_fact,
    ensure_chat_exists,
    get_chat_messages,
    get_chat_record,
    get_memory_snapshot,
    list_chats,
    log_checkup,
    rename_chat,
    save_profile_facts,
)
from backend.agent.proactive import generate_proactive_checkin
from backend.agent.reports import MAX_REPORT_BYTES, parse_and_store_report
from backend.api.routes import get_generator, get_retriever
from backend.auth.dependencies import get_current_user

router = APIRouter(prefix="/api/agent", tags=["agent"])


class AgentAskRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    top_k_papers: int = Field(default=6, ge=1, le=12)
    max_steps: int = Field(default=4, ge=1, le=6)
    allow_live_pubmed: bool = True
    chat_id: str | None = None


class AgentAskResponse(BaseModel):
    session_id: str
    chat_id: str
    query: str
    mode: str
    sub_queries: list[str]
    pubmed_query: str | None = None
    steps_taken: int
    local_graph_available: bool = True
    local_graph_error: str | None = None
    curated_edge_count: int = 0
    live_edge_count: int = 0
    conflict_count: int = 0
    conflict_pairs: list[dict] = Field(default_factory=list)
    claim_support_rate: float | None = None
    claim_checks: list[dict] = Field(default_factory=list)
    claim_verification: dict = Field(default_factory=dict)
    local_relevant: bool
    evidence_sufficient: bool
    live_pubmed_used: bool
    live_pubmed_count: int
    live_graph_used: bool
    saved_facts_count: int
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


class CreateChatRequest(BaseModel):
    title: str = "New chat"


class RenameChatRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ManualFactRequest(BaseModel):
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
    ] = "condition"
    fact: str = Field(min_length=3, max_length=280)


class CheckupCompleteRequest(BaseModel):
    checkup_type: str = "routine_review"
    note: str = "Reviewed check-in reminders"


@lru_cache(maxsize=1)
def get_agent_app():
    return build_medgraph_agent(get_retriever(), get_generator())


def _sse_frame(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


@router.get("/chats")
def get_chats(current_user: dict = Depends(get_current_user)):
    return {"chats": list_chats(current_user["id"])}


@router.post("/chats")
def new_chat(
    payload: CreateChatRequest,
    current_user: dict = Depends(get_current_user),
):
    return create_chat(session_id=current_user["id"], title=payload.title)


@router.get("/chats/{chat_id}")
def get_chat(
    chat_id: str,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    chat = get_chat_record(chat_id, session_id=user_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {
        "chat": chat,
        "messages": get_chat_messages(chat_id, session_id=user_id, limit=100),
    }


@router.patch("/chats/{chat_id}")
def update_chat(
    chat_id: str,
    payload: RenameChatRequest,
    current_user: dict = Depends(get_current_user),
):
    updated = rename_chat(chat_id, payload.title, session_id=current_user["id"])
    if not updated:
        raise HTTPException(status_code=404, detail="Chat not found")
    return updated


@router.delete("/chats/{chat_id}")
def remove_chat(
    chat_id: str,
    current_user: dict = Depends(get_current_user),
):
    deleted = delete_chat(chat_id, session_id=current_user["id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {"deleted": True, "id": chat_id}


@router.post("/ask", response_model=AgentAskResponse)
def ask_agent(
    payload: AgentAskRequest,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    try:
        chat = ensure_chat_exists(payload.chat_id, user_id, payload.query)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Chat not found") from exc

    try:
        result = run_medgraph_agent(
            agent_app=get_agent_app(),
            query=payload.query,
            mode=payload.mode,
            top_k_papers=payload.top_k_papers,
            max_steps=payload.max_steps,
            allow_live_pubmed=payload.allow_live_pubmed,
            session_id=user_id,
            chat_id=chat["id"],
        )
        return AgentAskResponse(**result)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Agent run failed: {exc}")


@router.post("/stream")
def ask_agent_stream(
    payload: AgentAskRequest,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    try:
        chat = ensure_chat_exists(payload.chat_id, user_id, payload.query)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Chat not found") from exc

    chat_id = chat["id"]

    def event_generator():
        yield _sse_frame("meta", {"chat_id": chat_id, "title": chat["title"]})
        try:
            for item in stream_medgraph_agent(
                agent_app=get_agent_app(),
                query=payload.query,
                mode=payload.mode,
                top_k_papers=payload.top_k_papers,
                max_steps=payload.max_steps,
                allow_live_pubmed=payload.allow_live_pubmed,
                session_id=user_id,
                chat_id=chat_id,
            ):
                yield _sse_frame(item["event"], item["data"])
        except Exception as exc:
            yield _sse_frame("error", {"detail": f"Agent stream failed: {exc}"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/reports")
async def upload_health_report(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    raw_bytes = await file.read(MAX_REPORT_BYTES + 1)
    if len(raw_bytes) > MAX_REPORT_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit.")
    try:
        result = await run_in_threadpool(
            parse_and_store_report,
            get_generator().client,
            file.filename or "report",
            file.content_type,
            raw_bytes,
            current_user["id"],
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Report analysis failed: {exc}")


@router.get("/memory")
def get_memory(
    chat_id: str | None = Query(None),
    current_user: dict = Depends(get_current_user),
):
    return get_memory_snapshot(current_user["id"], chat_id=chat_id)


@router.post("/memory/facts")
def add_memory_fact(
    payload: ManualFactRequest,
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    saved = save_profile_facts(
        session_id=user_id,
        facts=[{"category": payload.category, "fact": payload.fact}],
        source="manual",
    )
    return {"saved": saved, "facts": get_memory_snapshot(user_id)["facts"]}


@router.delete("/memory/facts/{fact_id}")
def remove_memory_fact(
    fact_id: int,
    current_user: dict = Depends(get_current_user),
):
    deleted = delete_profile_fact(fact_id, current_user["id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory fact not found")
    return {"deleted": True, "id": fact_id}


@router.delete("/reports/{report_id}")
def remove_health_report(
    report_id: int,
    current_user: dict = Depends(get_current_user),
):
    deleted = delete_health_report(report_id, current_user["id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Report not found")
    return {"deleted": True, "id": report_id}


@router.delete("/messages")
def reset_messages(
    chat_id: str | None = Query(None),
    current_user: dict = Depends(get_current_user),
):
    user_id = current_user["id"]
    deleted = clear_messages(user_id, chat_id=chat_id)
    return {"cleared": True, "deleted": deleted, "session_id": user_id, "chat_id": chat_id}


@router.delete("/memory")
def reset_memory(current_user: dict = Depends(get_current_user)):
    user_id = current_user["id"]
    clear_session_memory(user_id)
    return {"cleared": True, "session_id": user_id}


@router.post("/checkup")
def run_checkup(current_user: dict = Depends(get_current_user)):
    try:
        return generate_proactive_checkin(get_generator().client, current_user["id"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Check-in failed: {exc}")


@router.post("/checkup/complete")
def complete_checkup(
    payload: CheckupCompleteRequest,
    current_user: dict = Depends(get_current_user),
):
    return log_checkup(current_user["id"], payload.checkup_type, payload.note)