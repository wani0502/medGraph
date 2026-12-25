import json
import os
import time
from datetime import datetime, timezone
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from backend.agent.memory import (
    list_checkup_logs,
    list_health_reports,
    list_profile_facts,
)
from backend.retrieval.embeddings import _extract_retry_delay

load_dotenv()

CHECKUP_INSTRUCTION = (
    "You are MedGraph's proactive health check-in coordinator. Based only on the "
    "user's stored profile facts, uploaded health reports, and checkup log, create a "
    "brief, calm routine check-in. Surface abnormal lab reminders, medication or "
    "interaction check topics, and sensible questions to ask a doctor. Suggest 2 to 3 "
    "concise follow_up_queries the user can click to search PubMed literature. "
    "Never diagnose, prescribe, or change doses. Flag urgent_signs plainly if present."
)


class ProactiveCheckin(BaseModel):
    greeting: str
    priority_level: Literal["routine", "attention", "urgent"] = "routine"
    routine_reminders: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    suggested_queries: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "This check-in summarizes stored context for literature exploration and "
        "doctor discussions; it is not medical advice."
    )


def _days_ago(iso_str: str | None) -> int | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return max(0, (datetime.now(timezone.utc) - dt).days)
    except Exception:
        return None


def generate_proactive_checkin(
    client: genai.Client,
    session_id: str = "default",
    max_retries: int = 3,
) -> dict:
    facts = list_profile_facts(session_id)
    reports = list_health_reports(session_id, limit=5)
    checkups = list_checkup_logs(session_id, limit=5)

    if not facts and not reports:
        return {
            "session_id": session_id,
            "personalized": False,
            "greeting": "Welcome back — no health memory or reports are saved yet.",
            "priority_level": "routine",
            "routine_reminders": [
                "Upload a lab report, prescription, or medical note to enable personalized review.",
                "Add current medications, allergies, or conditions in the Memory tab so follow-ups stay context-aware.",
            ],
            "follow_up_questions": [
                "Are you tracking any ongoing conditions or regular medications right now?",
            ],
            "suggested_queries": [
                "Which drug treats pneumonia?",
                "How is obesity linked to insulin resistance and cardiovascular disease?",
                "What routine blood tests are recommended for annual checkups?",
            ],
            "disclaimer": (
                "Upload a report or add profile facts to unlock tailored check-ins. "
                "Summaries are research-grounded and not medical advice."
            ),
            "last_checkup_days": None,
        }

    last_checkup_days = _days_ago(checkups[0]["created_at"]) if checkups else None
    last_report_days = _days_ago(reports[0]["created_at"]) if reports else None
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    context_lines = [
        f"CURRENT UTC DATE: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
        f"DAYS SINCE LAST CHECK-IN LOGGED: {last_checkup_days if last_checkup_days is not None else 'never'}",
        f"DAYS SINCE LAST UPLOADED REPORT: {last_report_days if last_report_days is not None else 'never'}",
        "\nSAVED FACTS:",
        "\n".join(f"- [{f['category']}] {f['fact']}" for f in facts[:25]) or "None",
        "\nUPLOADED REPORTS:",
    ]
    for rep in reports:
        line = f"- {rep['filename']} ({rep['report_type']}, date={rep.get('report_date') or 'unknown'}): {rep['summary']}"
        if rep.get("abnormal_flags"):
            line += f" | Abnormal: {', '.join(rep['abnormal_flags'][:5])}"
        if rep.get("urgent_signs"):
            line += f" | URGENT: {', '.join(rep['urgent_signs'][:4])}"
        if rep.get("medications"):
            meds = [m.get("name", "") for m in rep["medications"][:6] if m.get("name")]
            if meds:
                line += f" | Meds: {', '.join(meds)}"
        context_lines.append(line)

    last_exc = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents="\n".join(context_lines),
                config=types.GenerateContentConfig(
                    system_instruction=CHECKUP_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=ProactiveCheckin,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel.LOW
                    ),
                ),
            )
            if not response.text:
                raise ValueError("Empty response from Gemini.")
            parsed = ProactiveCheckin.model_validate(json.loads(response.text))
            return {
                "session_id": session_id,
                "personalized": True,
                "last_checkup_days": last_checkup_days,
                "model": model_name,
                **parsed.model_dump(),
            }
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(_extract_retry_delay(str(exc), attempt))

    raise RuntimeError(f"Proactive check-in failed: {last_exc}")
