import json
import os
import re
import time
from typing import Literal
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()

RelationType = Literal[
    "HAS_SYMPTOM",
    "TREATS",
    "RISK_FACTOR_FOR",
    "ASSOCIATED_WITH",
    "CAUSES",
    "CONTRAINDICATED_FOR",
    "INTERACTS_WITH",
]

EntityType = Literal[
    "DISEASE",
    "SYMPTOM",
    "DRUG",
    "TREATMENT",
    "GENE",
    "PROTEIN",
    "RISK_FACTOR",
    "PROCEDURE",
]

PolarityType = Literal["positive", "negative", "uncertain"]

RULE_PATTERNS = {
    "RISK_FACTOR_FOR": [
        r"\brisk factor for\b",
        r"\bincreases? the risk of\b",
        r"\bhigher risk of\b",
        r"\bpredisposes? to\b",
    ],
    "TREATS": [
        r"\btreats?\b",
        r"\bused to treat\b",
        r"\bmanagement of\b",
        r"\btherapy for\b",
        r"\bimproves?\b",
    ],
    "HAS_SYMPTOM": [
        r"\bcharacterized by\b",
        r"\bpresents? with\b",
        r"\bassociated symptoms?\b",
        r"\bmanifest(?:s|ed)? as\b",
    ],
    "CAUSES": [
        r"\bcauses?\b",
        r"\bleads? to\b",
        r"\binduces?\b",
        r"\bresults? in\b",
    ],
    "CONTRAINDICATED_FOR": [
        r"\bcontraindicated (?:in|for)\b",
        r"\bshould be avoided in\b",
    ],
    "INTERACTS_WITH": [
        r"\binteracts? with\b",
        r"\bdrug interaction\b",
    ],
    "ASSOCIATED_WITH": [
        r"\bassociated with\b",
        r"\bcorrelated with\b",
        r"\blinked to\b",
        r"\brelated to\b",
    ],
}

NEGATION_PATTERN = re.compile(
    r"\b(no|not|neither|without|lack of|failed to|no significant)\b",
    re.IGNORECASE,
)

UNCERTAINTY_PATTERN = re.compile(
    r"\b(may|might|could|suggests?|suggested|potential|possibly|appears? to|hypothesiz\w*)\b",
    re.IGNORECASE,
)

FRAGMENT_PATTERN = re.compile(
    r"^(type\s*[12]|phase\s*\d+|group\s*\d+|stage\s*\d+)$",
    re.IGNORECASE,
)

BAD_TERMS = {
    "balance",
    "disease",
    "diseases",
    "condition",
    "conditions",
    "disorder",
    "disorders",
    "patient",
    "patients",
    "subject",
    "subjects",
    "study",
    "studies",
    "group",
    "groups",
    "control",
    "controls",
    "level",
    "levels",
    "effect",
    "effects",
    "risk",
    "result",
    "results",
    "factor",
    "factors",
    "change",
    "changes",
    "increase",
    "decrease",
    "treatment",
    "therapy",
    "symptom",
    "symptoms",
    "pathology",
    "pathologies",
}

SYSTEM_INSTRUCTION = (
    "You are a precise biomedical relation extraction engine. "
    "You will receive all sentences from a biomedical abstract along with optional "
    "ner_hints detected by a biomedical NER model. The ner_hints may be incomplete or "
    "truncated (for example 'type 2' instead of 'Type 2 Diabetes', or vague nouns like "
    "'balance'). Use them as hints, not strict constraints. "
    "Extract every biomedical relationship explicitly supported by each sentence using "
    "complete, clean canonical biomedical noun phrases (for example 'Type 2 Diabetes', "
    "'Obesity', 'Insulin Resistance', 'Metformin'). Never output truncated fragments, "
    "pronouns, or vague words like 'balance', 'patients', 'disease', or 'pathologies'. "
    "Only use allowed relation labels: HAS_SYMPTOM, TREATS, RISK_FACTOR_FOR, "
    "ASSOCIATED_WITH, CAUSES, CONTRAINDICATED_FOR, INTERACTS_WITH. "
    "Only use allowed entity types: DISEASE, SYMPTOM, DRUG, TREATMENT, GENE, PROTEIN, "
    "RISK_FACTOR, PROCEDURE. "
    "Set polarity to 'negative' for findings reporting no association or effect, "
    "'uncertain' for tentative or hedged wording (may, might, could, suggests, potential), "
    "and 'positive' for directly supported findings. "
    "Set confidence between 0.0 and 1.0. Do not infer relations from co-occurrence alone."
)


class ExtractedTriple(BaseModel):
    sentence_index: int
    subject: str
    subject_type: EntityType
    relation: RelationType
    object: str
    object_type: EntityType
    polarity: PolarityType
    confidence: float


class TripleBatch(BaseModel):
    triples: list[ExtractedTriple]


def _is_valid_entity(text: str) -> bool:
    cleaned = text.strip()
    if len(cleaned) < 3:
        return False
    lowered = cleaned.lower()
    if lowered in BAD_TERMS:
        return False
    if FRAGMENT_PATTERN.match(lowered):
        return False
    return True


class HybridRelationExtractor:
    def __init__(self, use_gemini: bool = True, model_name: str | None = None, timeout_ms: int = 30000):
        self.use_gemini = use_gemini
        self.model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.client = None
        if self.use_gemini:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("Missing GEMINI_API_KEY in .env file.")
            self.client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )

    def extract_rule_triples(self, pmid: str, sentence_item: dict) -> list[dict]:
        sentence = sentence_item.get("sentence", "")
        s_idx = sentence_item.get("sentence_index", 0)
        entities = sentence_item.get("entities", [])
        if len(entities) < 2 or not sentence:
            return []

        positioned = []
        for ent in entities:
            ent_text = ent.get("text", "").strip()
            if not _is_valid_entity(ent_text):
                continue
            match = re.search(rf"\b{re.escape(ent_text)}\b", sentence, re.IGNORECASE)
            if not match:
                continue
            trailing = sentence[match.end():match.end() + 15]
            if ent_text.lower() == "type 2" and re.match(r"^\s+(diabetes|mellitus)\b", trailing, re.IGNORECASE):
                continue
            positioned.append((match.start(), match.end(), ent))
        positioned.sort(key=lambda item: item[0])

        triples = []
        for i in range(len(positioned)):
            _, end1, ent1 = positioned[i]
            for j in range(i + 1, len(positioned)):
                pos2, _, ent2 = positioned[j]
                if ent1["text"].lower() == ent2["text"].lower():
                    continue
                if pos2 < end1 or (pos2 - end1) > 100:
                    continue
                between = sentence[end1:pos2]
                for rel_name, patterns in RULE_PATTERNS.items():
                    if not any(re.search(p, between, re.IGNORECASE) for p in patterns):
                        continue
                    if NEGATION_PATTERN.search(between):
                        polarity = "negative"
                    elif UNCERTAINTY_PATTERN.search(between):
                        polarity = "uncertain"
                    else:
                        polarity = "positive"
                    triples.append(
                        {
                            "pmid": pmid,
                            "sentence_index": s_idx,
                            "subject": ent1["text"].strip(),
                            "subject_type": ent1["type"],
                            "relation": rel_name,
                            "object": ent2["text"].strip(),
                            "object_type": ent2["type"],
                            "polarity": polarity,
                            "confidence": 0.72,
                            "evidence_sentence": sentence,
                            "extraction_method": "rule_based",
                        }
                    )
                    break
        return triples

    def extract_gemini_triples(
        self,
        pmid: str,
        sentences: list[dict],
        max_retries: int = 2,
    ) -> tuple[list[dict], bool]:
        if not self.use_gemini or not sentences:
            return [], True

        sentence_lookup = {s["sentence_index"]: s["sentence"] for s in sentences}
        payload = [
            {
                "sentence_index": s["sentence_index"],
                "sentence": s["sentence"],
                "ner_hints": [
                    {"text": e["text"], "type": e["type"]}
                    for e in s.get("entities", [])
                    if _is_valid_entity(e.get("text", ""))
                ],
            }
            for s in sentences
        ]

        prompt = json.dumps(payload, ensure_ascii=False)

        for attempt in range(max_retries):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        response_mime_type="application/json",
                        response_schema=TripleBatch,
                    ),
                )
                if not response.text:
                    raise ValueError("Empty response from Gemini.")
                raw = json.loads(response.text)
                parsed = TripleBatch.model_validate(raw)
                results = []
                for item in parsed.triples:
                    if item.sentence_index not in sentence_lookup:
                        continue
                    subj = item.subject.strip()
                    obj = item.object.strip()
                    if not _is_valid_entity(subj) or not _is_valid_entity(obj):
                        continue
                    if subj.lower() == obj.lower():
                        continue
                    conf = max(0.0, min(1.0, float(item.confidence)))
                    results.append(
                        {
                            "pmid": pmid,
                            "sentence_index": item.sentence_index,
                            "subject": subj,
                            "subject_type": item.subject_type,
                            "relation": item.relation,
                            "object": obj,
                            "object_type": item.object_type,
                            "polarity": item.polarity,
                            "confidence": round(conf, 4),
                            "evidence_sentence": sentence_lookup[item.sentence_index],
                            "extraction_method": "gemini_json",
                        }
                    )
                return results, True
            except Exception as exc:
                print(f"Gemini error on PMID {pmid} (attempt {attempt + 1}/{max_retries}): {exc}")
                if attempt < max_retries - 1:
                    time.sleep(3 * (attempt + 1))
        return [], False

    def extract_from_paper(self, paper: dict) -> tuple[list[dict], str]:
        pmid = str(paper.get("pmid", ""))
        sentences = [
            s for s in paper.get("sentences", [])
            if s.get("sentence", "").strip()
        ]
        if not sentences:
            return [], "ok"

        rule_triples = []
        for s in sentences:
            rule_triples.extend(self.extract_rule_triples(pmid, s))

        status = "ok"
        if not self.use_gemini:
            all_triples = rule_triples
        else:
            rule_keys = {
                (
                    t["subject"].lower(),
                    t["relation"],
                    t["object"].lower(),
                    t["sentence_index"],
                )
                for t in rule_triples
            }
            gemini_triples, ok = self.extract_gemini_triples(pmid, sentences)
            if ok:
                all_triples = gemini_triples
                for triple in all_triples:
                    key = (
                        triple["subject"].lower(),
                        triple["relation"],
                        triple["object"].lower(),
                        triple["sentence_index"],
                    )
                    if key in rule_keys:
                        triple["extraction_method"] = "hybrid_verified"
                        triple["confidence"] = round(min(1.0, triple["confidence"] + 0.08), 4)
            else:
                all_triples = rule_triples
                status = "fallback_rules"

        deduped = {}
        for triple in all_triples:
            key = (
                triple["subject"].lower(),
                triple["relation"],
                triple["object"].lower(),
                triple["sentence_index"],
            )
            existing = deduped.get(key)
            if existing is None or triple["confidence"] > existing["confidence"]:
                deduped[key] = triple
        return list(deduped.values()), status
