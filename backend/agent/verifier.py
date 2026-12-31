import json
import re
import time
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from backend.retrieval.embeddings import _extract_retry_delay

VERDICT_TYPE = Literal[
    "ENTAILED",
    "CONTRADICTED",
    "UNSUPPORTED",
    "INSUFFICIENT_SCOPE",
]

VERIFY_INSTRUCTION = (
    "You are a strict biomedical claim-verification auditor. "
    "Given a DRAFT ANSWER, KEY FINDINGS, and the exact RETRIEVED EVIDENCE (PubMed titles, "
    "abstracts, and extracted relation sentences), extract up to 10 distinct factual "
    "biomedical claims from the draft and audit each one against ONLY the PMIDs attached "
    "to that claim.\n"
    "Rules:\n"
    "1. SKIP pure disclaimers (e.g., 'not medical advice'), transition sentences, and "
    "statements solely about the user's personal history, symptoms, or uploaded lab reports.\n"
    "2. Copy each claim concisely and put every PMID cited for that claim into cited_pmids "
    "(digits only). Leave cited_pmids empty if the draft made a factual biomedical claim "
    "without any citation.\n"
    "3. Classify each claim using ONLY the cited PMID's evidence:\n"
    "   - ENTAILED: directly supported by the cited title, abstract, or evidence sentence.\n"
    "   - CONTRADICTED: the cited text states the opposite or conflicts with the claim.\n"
    "   - UNSUPPORTED: the cited PMID is off-topic, omits the claim, or the claim exaggerates "
    "     or fabricates details not in the text (e.g., 'permanently cures' when the paper "
    "     only says 'improves glycemic control').\n"
    "   - INSUFFICIENT_SCOPE: partially related, but the abstract alone lacks enough detail "
    "     to confirm the full claim.\n"
    "4. Set supporting_pmid to the primary cited PMID checked, copy a short verbatim "
    "evidence_quote from that paper's title/abstract/edge sentence (empty string if none), "
    "and write a 1-sentence reason."
)


class ClaimCheckItem(BaseModel):
    claim: str
    cited_pmids: list[str] = Field(default_factory=list)
    verdict: VERDICT_TYPE
    supporting_pmid: str | None = None
    evidence_quote: str = ""
    reason: str = ""


class ClaimVerificationReport(BaseModel):
    claims: list[ClaimCheckItem] = Field(default_factory=list, max_length=10)


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _quote_in_text(quote: str, source_text: str) -> bool:
    norm_quote = _normalize_text(quote)
    if len(norm_quote) < 12:
        return False
    norm_source = _normalize_text(source_text)
    if not norm_source:
        return False
    return norm_quote in norm_source


def _call_verifier_json(
    client: genai.Client,
    model_name: str,
    contents: str,
    max_retries: int = 2,
) -> ClaimVerificationReport:
    last_exc = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=VERIFY_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=ClaimVerificationReport,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel.LOW
                    ),
                ),
            )
            if not response.text:
                raise ValueError("Empty response from claim verifier.")
            return ClaimVerificationReport.model_validate(json.loads(response.text))
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(_extract_retry_delay(str(exc), attempt))
    raise RuntimeError(f"Claim verifier failed: {last_exc}")


def _build_evidence_lookup(
    paper_map: dict[str, dict],
    source_papers: list[dict] | None = None,
    evidence_edges: list[dict] | None = None,
) -> tuple[dict[str, str], str]:
    by_pmid: dict[str, dict] = {}
    for paper in source_papers or []:
        pmid = str(paper.get("pmid") or "").strip()
        if pmid:
            by_pmid[pmid] = paper

    edges_by_pmid: dict[str, list[str]] = {}
    for edge in evidence_edges or []:
        pmid = str(edge.get("pmid") or "").strip()
        if not pmid:
            continue
        sent = str(edge.get("evidence_sentence") or "").strip()
        src = str(edge.get("source_name") or edge.get("source_id") or "")
        tgt = str(edge.get("target_name") or edge.get("target_id") or "")
        rel = str(edge.get("relation") or "")
        pol = str(edge.get("polarity") or "positive")
        line = f"{src} -[{rel}|{pol}]-> {tgt}" + (f": {sent}" if sent else "")
        edges_by_pmid.setdefault(pmid, []).append(line)

    raw_text_by_pmid: dict[str, str] = {}
    blocks: list[str] = []

    for raw_pmid, mapped in (paper_map or {}).items():
        pmid = str(raw_pmid).strip()
        fallback = by_pmid.get(pmid) or {}
        title = str(mapped.get("title") or fallback.get("title") or "").strip()
        abstract = str(mapped.get("abstract") or fallback.get("abstract") or "").strip()
        edge_lines = edges_by_pmid.get(pmid) or []

        raw_parts = [title, abstract, *edge_lines]
        raw_text_by_pmid[pmid] = " ".join(p for p in raw_parts if p)

        block_lines = [f"PMID: {pmid}"]
        if title:
            block_lines.append(f"Title: {title}")
        if abstract:
            block_lines.append(f"Abstract: {abstract[:1600]}")
        if edge_lines:
            block_lines.append("Graph evidence:")
            for line in edge_lines[:6]:
                block_lines.append(f"  - {line}")
        blocks.append("\n".join(block_lines))

    return raw_text_by_pmid, "\n\n---\n\n".join(blocks)


def _empty_report(status: str, error: str | None = None) -> dict:
    return {
        "status": status,
        "claims": [],
        "total_claims": 0,
        "entailed_count": 0,
        "contradicted_count": 0,
        "unsupported_count": 0,
        "insufficient_scope_count": 0,
        "claim_support_rate": None,
        "flagged_claims": [],
        "error": error,
    }


def verify_answer_claims(
    client: genai.Client,
    model_name: str,
    answer: str,
    key_findings: list[str],
    paper_map: dict[str, dict],
    source_papers: list[dict] | None = None,
    evidence_edges: list[dict] | None = None,
    memory_context: str = "",
) -> dict:
    if not (paper_map or {}):
        return _empty_report("skipped_no_sources")
    if not (answer or "").strip() and not key_findings:
        return _empty_report("skipped_no_sources")

    allowed_pmids = {str(p).strip() for p in paper_map.keys()}
    raw_text_by_pmid, evidence_block = _build_evidence_lookup(
        paper_map=paper_map,
        source_papers=source_papers,
        evidence_edges=evidence_edges,
    )

    findings_block = "\n".join(f"- {f}" for f in (key_findings or [])) or "None"
    prompt = (
        f"DRAFT ANSWER:\n{answer}\n\n"
        f"KEY FINDINGS:\n{findings_block}\n\n"
    )
    if memory_context:
        prompt += (
            "USER PERSONAL CONTEXT (do NOT audit pure restatements of this as literature claims):\n"
            f"{memory_context[:900]}\n\n"
        )
    prompt += f"RETRIEVED EVIDENCE:\n{evidence_block}"

    try:
        report = _call_verifier_json(
            client=client,
            model_name=model_name,
            contents=prompt,
        )
    except Exception as exc:
        return _empty_report("fallback_pmid_only", error=str(exc))

    checked_claims: list[dict] = []
    entailed = 0
    contradicted = 0
    unsupported = 0
    insufficient_scope = 0

    for item in report.claims:
        cited = list(
            dict.fromkeys(
                re.sub(r"\D+", "", str(p))
                for p in (item.cited_pmids or [])
                if re.sub(r"\D+", "", str(p))
            )
        )
        verdict = item.verdict
        reason = (item.reason or "").strip()
        sup_pmid = re.sub(r"\D+", "", str(item.supporting_pmid or "")) or None
        if not sup_pmid and cited:
            sup_pmid = cited[0]

        # Deterministic checks so hallucinated/missing PMIDs never pass as ENTAILED
        unknown_pmids = [p for p in cited if p not in allowed_pmids]
        if unknown_pmids:
            verdict = "UNSUPPORTED"
            extra = f"Cited PMID not in retrieved sources: {', '.join(unknown_pmids)}."
            reason = f"{extra} {reason}".strip()
        elif not cited and verdict == "ENTAILED":
            verdict = "UNSUPPORTED"
            reason = "Biomedical claim has no supporting PMID citation attached."

        quote = (item.evidence_quote or "").strip()
        quote_grounded = False
        if quote:
            candidate_pmids = (
                [sup_pmid] if (sup_pmid and sup_pmid in raw_text_by_pmid) else []
            ) + [p for p in cited if p in raw_text_by_pmid and p != sup_pmid]
            quote_grounded = any(
                _quote_in_text(quote, raw_text_by_pmid[p]) for p in candidate_pmids
            )

        if verdict == "ENTAILED":
            entailed += 1
        elif verdict == "CONTRADICTED":
            contradicted += 1
        elif verdict == "UNSUPPORTED":
            unsupported += 1
        else:
            insufficient_scope += 1

        checked_claims.append(
            {
                "claim": (item.claim or "").strip(),
                "cited_pmids": cited,
                "verdict": verdict,
                "supporting_pmid": sup_pmid,
                "evidence_quote": quote,
                "quote_grounded": quote_grounded,
                "reason": reason,
            }
        )

    total = len(checked_claims)
    rate = round(entailed / total, 2) if total > 0 else None
    flagged = [
        c for c in checked_claims if c["verdict"] in {"CONTRADICTED", "UNSUPPORTED"}
    ]

    return {
        "status": "verified",
        "claims": checked_claims,
        "total_claims": total,
        "entailed_count": entailed,
        "contradicted_count": contradicted,
        "unsupported_count": unsupported,
        "insufficient_scope_count": insufficient_scope,
        "claim_support_rate": rate,
        "flagged_claims": flagged,
        "error": None,
    }


def adjust_evidence_strength(current_strength: str, verification: dict) -> str:
    rank = {"insufficient": 0, "weak": 1, "moderate": 2, "strong": 3}
    strength = (current_strength or "insufficient").strip().lower()
    if strength not in rank:
        strength = "moderate"
    if strength == "insufficient":
        return "insufficient"
    if (verification or {}).get("status") != "verified":
        return strength

    total = int(verification.get("total_claims") or 0)
    if total == 0:
        return strength

    rate = verification.get("claim_support_rate")
    contradicted = int(verification.get("contradicted_count") or 0)

    cap = "strong"
    if rate is not None and rate < 0.5:
        cap = "weak"
    elif contradicted > 0 or (rate is not None and rate < 0.8):
        cap = "moderate"

    return cap if rank[cap] < rank[strength] else strength