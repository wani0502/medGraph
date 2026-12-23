import json
import os
import re
import time
from typing import Literal
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel
from backend.retrieval.embeddings import _extract_retry_delay

load_dotenv()

BRACKET_GROUP_PATTERN = re.compile(r"\[[^\]]*PMID:[^\]]*\]")
PMID_ITEM_PATTERN = re.compile(r"PMID:\s*(\d+)")

SYSTEM_INSTRUCTION = (
    "You are MedGraph, an evidence-grounded biomedical research assistant. "
    "Answer strictly from the provided retrieved PubMed abstracts, knowledge-graph "
    "evidence edges, and multi-hop paths. "
    "Cite supporting sources inline using separate tags formatted as [PMID: <number>] (for example [PMID: 12345678] [PMID: 87654321], not comma-grouped inside one bracket). Include only PMIDs actually cited in the answer, key findings, or notes inside cited_pmids. Distinguish investigational agents from established or guideline-supported therapies. "
    "Never invent PMIDs, drugs, mechanisms, dosages, or clinical claims not supported "
    "by the context. "
    "Explicitly note when evidence is marked 'negative' (no effect/association), "
    "'uncertain' (tentative/hedged), or conflicting across papers. "
    "If the retrieved corpus lacks enough evidence to answer part of the question, "
    "state that clearly rather than speculating. "
    "Include a brief reminder that this output summarizes research literature and is "
    "not medical advice."
)


class GeneratedAnswer(BaseModel):
    answer: str
    cited_pmids: list[str]
    key_findings: list[str]
    polarity_or_conflict_notes: list[str]
    evidence_strength: Literal["strong", "moderate", "limited", "insufficient"]


class GroundedRAGGenerator:
    def __init__(
        self,
        model_name: str | None = None,
        timeout_ms: int = 45000,
    ):
        self.model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("Missing GEMINI_API_KEY in .env file.")
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

    def _build_context(self, retrieval_result: dict) -> tuple[str, dict[str, dict]]:
        paper_map: dict[str, dict] = {}
        papers = retrieval_result.get("papers", [])
        edges = retrieval_result.get("evidence_edges", [])
        paths = retrieval_result.get("multi_hop_paths", [])

        paper_lines = []
        for p in papers:
            pmid = str(p["pmid"])
            paper_map[pmid] = {
                "pmid": pmid,
                "title": p.get("title", ""),
                "journal": p.get("journal", ""),
                "publication_date": p.get("publication_date", ""),
                "source_url": p.get("source_url", f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"),
                "sources": p.get("sources", []),
                "rrf_score": p.get("rrf_score"),
            }
            abstract = (p.get("abstract") or "").strip()[:1400]
            paper_lines.append(
                f"[PMID: {pmid}] Title: {p.get('title', '')}\n"
                f"Journal: {p.get('journal', '')} | Date: {p.get('publication_date', '')}\n"
                f"Abstract: {abstract}"
            )

        edge_lines = []
        for e in edges[:20]:
            pmid = str(e["pmid"])
            paper_map.setdefault(
                pmid,
                {
                    "pmid": pmid,
                    "title": "",
                    "journal": "",
                    "publication_date": "",
                    "source_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                    "sources": ["graph"],
                    "rrf_score": None,
                },
            )
            edge_lines.append(
                f"- {e['source_name']} ({e['source_type']}) "
                f"-[{e['relation']} | polarity={e['polarity']} | conf={e['confidence']}]-> "
                f"{e['target_name']} ({e['target_type']}) "
                f"[PMID: {pmid}] Quote: \"{e['evidence_sentence']}\""
            )

        path_lines = []
        for path in paths[:8]:
            tag = "cross-paper" if path.get("cross_paper") else "same-paper"
            path_lines.append(
                f"- ({tag}) {path['start_name']} -[{path['rel1']} | PMID:{path['pmid1']}]-> "
                f"{path['bridge_name']} -[{path['rel2']} | PMID:{path['pmid2']}]-> "
                f"{path['end_name']}"
            )

        sections = [
            f"QUESTION: {retrieval_result['query']}",
            "RETRIEVED PAPERS:\n" + ("\n\n".join(paper_lines) or "None"),
            "KNOWLEDGE GRAPH EVIDENCE EDGES:\n" + ("\n".join(edge_lines) or "None"),
            "MULTI-HOP PATHS:\n" + ("\n".join(path_lines) or "None"),
        ]
        return "\n\n".join(sections), paper_map

    def generate(self, retrieval_result: dict, max_retries: int = 3) -> dict:
        context_text, paper_map = self._build_context(retrieval_result)
        allowed_pmids = set(paper_map.keys())

        if not allowed_pmids:
            return {
                "query": retrieval_result["query"],
                "answer": "No matching papers or knowledge-graph evidence were found in the current corpus.",
                "key_findings": [],
                "polarity_or_conflict_notes": [],
                "evidence_strength": "insufficient",
                "citations": [],
                "unverified_pmids": [],
                "model": self.model_name,
            }

        last_exc = None
        for attempt in range(max_retries):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=context_text,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        response_mime_type="application/json",
                        response_schema=GeneratedAnswer,
                        thinking_config=types.ThinkingConfig(
                            thinking_level=types.ThinkingLevel.LOW
                        ),
                    ),
                )
                if not response.text:
                    raise ValueError("Empty response from Gemini.")
                parsed = GeneratedAnswer.model_validate(json.loads(response.text))

                text_blobs = [
                    parsed.answer,
                    *parsed.key_findings,
                    *parsed.polarity_or_conflict_notes,
                ]
                inline_pmids = []
                for blob in text_blobs:
                    for group in BRACKET_GROUP_PATTERN.findall(blob):
                        inline_pmids.extend(PMID_ITEM_PATTERN.findall(group))
                inline_pmids = list(dict.fromkeys(inline_pmids))
                model_pmids = [
                    str(p).strip()
                    for p in parsed.cited_pmids
                    if str(p).strip().isdigit()
                ]
                all_cited = inline_pmids if inline_pmids else list(dict.fromkeys(model_pmids))
                verified = [p for p in all_cited if p in allowed_pmids]
                unverified = [
                    p for p in dict.fromkeys(inline_pmids + model_pmids) if p not in allowed_pmids
                ]

                citations = [paper_map[p] for p in verified]

                return {
                    "query": retrieval_result["query"],
                    "answer": parsed.answer,
                    "key_findings": parsed.key_findings,
                    "polarity_or_conflict_notes": parsed.polarity_or_conflict_notes,
                    "evidence_strength": parsed.evidence_strength,
                    "citations": citations,
                    "unverified_pmids": unverified,
                    "model": self.model_name,
                }
            except Exception as exc:
                last_exc = exc
                print(f"Generation error (attempt {attempt + 1}/{max_retries}): {exc}")
                if attempt < max_retries - 1:
                    time.sleep(_extract_retry_delay(str(exc), attempt))
        raise RuntimeError(f"Failed to generate grounded answer: {last_exc}")
