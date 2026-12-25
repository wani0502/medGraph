import json
import os
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from backend.agent.memory import save_health_report, save_profile_facts
from backend.retrieval.embeddings import _extract_retry_delay

load_dotenv()

MAX_REPORT_BYTES = 10 * 1024 * 1024

EXT_TO_MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
}

BINARY_MIMES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
TEXT_MIMES = {"text/plain", "text/markdown", "text/csv"}

REPORT_INSTRUCTION = (
    "You extract structured data from user-provided health reports, lab panels, "
    "prescriptions, imaging summaries, or discharge notes for a research-support assistant. "
    "Transcribe values, units, reference ranges, and drug doses accurately without inventing "
    "missing numbers. Mark status strictly as normal, high, low, borderline, or unknown. "
    "List urgent_signs only for clearly critical or emergency-level values or red flags "
    "that warrant prompt medical attention. Put concise durable user health facts "
    "(conditions, medications, allergies, notable lab flags) in patient_facts. "
    "Provide 2 to 5 practical questions_for_doctor."
)


class ReportFinding(BaseModel):
    name: str
    value: str
    unit: str | None = None
    reference_range: str | None = None
    status: Literal["normal", "high", "low", "borderline", "unknown"] = "unknown"
    notes: str | None = None


class MedicationItem(BaseModel):
    name: str
    dose: str | None = None
    frequency: str | None = None
    purpose: str | None = None


class ReportFact(BaseModel):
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


class ParsedHealthReport(BaseModel):
    report_type: Literal[
        "lab_report",
        "prescription",
        "imaging_summary",
        "discharge_summary",
        "other",
    ] = "other"
    report_date: str | None = None
    summary: str
    findings: list[ReportFinding] = Field(default_factory=list)
    medications: list[MedicationItem] = Field(default_factory=list)
    abnormal_flags: list[str] = Field(default_factory=list)
    urgent_signs: list[str] = Field(default_factory=list)
    patient_facts: list[ReportFact] = Field(default_factory=list)
    questions_for_doctor: list[str] = Field(default_factory=list)


def resolve_mime_type(filename: str, content_type: str | None) -> str:
    ext = Path(filename or "").suffix.lower()
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in BINARY_MIMES or ct in TEXT_MIMES:
        return ct
    if ext in EXT_TO_MIME:
        return EXT_TO_MIME[ext]
    raise ValueError(
        f"Unsupported file type ({ct or ext or 'unknown'}). "
        "Upload PDF, PNG, JPG, WEBP, TXT, MD, or CSV."
    )


def parse_and_store_report(
    client: genai.Client,
    filename: str,
    content_type: str | None,
    raw_bytes: bytes,
    session_id: str = "default",
    max_retries: int = 3,
) -> dict:
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > MAX_REPORT_BYTES:
        raise ValueError("File exceeds the 10 MB limit.")

    safe_name = Path(filename or "report").name
    mime_type = resolve_mime_type(safe_name, content_type)
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    prompt = (
        f"Filename: {safe_name}\n"
        "Extract structured findings, medications, abnormal flags, urgent signs, "
        "durable patient facts, and questions for the patient's doctor."
    )
    if mime_type in BINARY_MIMES:
        contents = [prompt, types.Part.from_bytes(data=raw_bytes, mime_type=mime_type)]
    else:
        decoded = raw_bytes.decode("utf-8", errors="replace")[:25000]
        contents = f"{prompt}\n\nREPORT TEXT:\n{decoded}"

    last_exc = None
    parsed = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=REPORT_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=ParsedHealthReport,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel.LOW
                    ),
                ),
            )
            if not response.text:
                raise ValueError("Empty response from Gemini while parsing report.")
            parsed = ParsedHealthReport.model_validate(json.loads(response.text))
            break
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(_extract_retry_delay(str(exc), attempt))

    if parsed is None:
        raise RuntimeError(f"Report parsing failed after retries: {last_exc}")

    record = {
        "filename": safe_name,
        "mime_type": mime_type,
        "report_type": parsed.report_type,
        "report_date": parsed.report_date,
        "summary": parsed.summary,
        "findings": [f.model_dump() for f in parsed.findings],
        "medications": [m.model_dump() for m in parsed.medications],
        "abnormal_flags": parsed.abnormal_flags,
        "urgent_signs": parsed.urgent_signs,
        "questions_for_doctor": parsed.questions_for_doctor,
    }
    stored_report = save_health_report(session_id, record)

    facts_to_save = [f.model_dump() for f in parsed.patient_facts]
    for med in parsed.medications:
        parts = [p for p in [med.name, med.dose, med.frequency] if p]
        if parts:
            facts_to_save.append({"category": "medication", "fact": " ".join(parts)})
    for flag in parsed.abnormal_flags[:6]:
        facts_to_save.append({"category": "lab_flag", "fact": flag})

    saved_facts = save_profile_facts(
        session_id=session_id,
        facts=facts_to_save,
        source=f"report:{safe_name}",
    )
    return {
        "report": stored_report,
        "saved_facts": saved_facts,
        "model": model_name,
    }
