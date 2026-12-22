import re
import torch
from transformers import AutoModelForTokenClassification, AutoTokenizer, pipeline

DEFAULT_MODEL = "d4data/biomedical-ner-all"

LABEL_MAP = {
    "Disease_disorder": "DISEASE",
    "Sign_symptom": "SYMPTOM",
    "Medication": "DRUG",
    "Therapeutic_procedure": "TREATMENT",
    "Diagnostic_procedure": "PROCEDURE",
}

ABBREVIATIONS = (
    "et al.",
    "e.g.",
    "i.e.",
    "vs.",
    "Fig.",
    "fig.",
    "No.",
    "Dr.",
    "approx.",
    "Ref.",
)


def split_sentences(text: str) -> list[str]:
    if not text:
        return []
    protected = text
    for idx, abbr in enumerate(ABBREVIATIONS):
        protected = protected.replace(abbr, f"__ABBR_{idx}__")
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])", protected.strip())
    sentences = []
    for part in parts:
        restored = part
        for idx, abbr in enumerate(ABBREVIATIONS):
            restored = restored.replace(f"__ABBR_{idx}__", abbr)
        cleaned = restored.strip()
        if cleaned:
            sentences.append(cleaned)
    return sentences


class BiomedicalEntityExtractor:
    def __init__(self, model_name: str = DEFAULT_MODEL, min_score: float = 0.65):
        self.model_name = model_name
        self.min_score = min_score
        device = 0 if torch.cuda.is_available() else -1
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        model = AutoModelForTokenClassification.from_pretrained(model_name)
        self.ner = pipeline(
            "token-classification",
            model=model,
            tokenizer=tokenizer,
            aggregation_strategy="simple",
            device=device,
        )

    def extract_from_sentences(self, sentences: list[str]) -> list[dict]:
        if not sentences:
            return []
        raw_outputs = self.ner(sentences)
        if raw_outputs and isinstance(raw_outputs[0], dict):
            raw_outputs = [raw_outputs]

        results = []
        for idx, (sentence, ents) in enumerate(zip(sentences, raw_outputs)):
            seen = set()
            clean_entities = []
            for ent in ents:
                score = float(ent.get("score", 0.0))
                if score < self.min_score:
                    continue
                word = str(ent.get("word", "")).strip()
                if len(word) < 2 or word.startswith("#"):
                    continue
                raw_label = str(ent.get("entity_group") or ent.get("entity") or "")
                mapped_type = LABEL_MAP.get(raw_label)
                if not mapped_type:
                    continue
                dedup_key = (word.lower(), mapped_type)
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                clean_entities.append(
                    {
                        "text": word,
                        "type": mapped_type,
                        "raw_label": raw_label,
                        "score": round(score, 4),
                        "start": int(ent.get("start", 0)),
                        "end": int(ent.get("end", 0)),
                    }
                )
            results.append(
                {
                    "sentence_index": idx,
                    "sentence": sentence,
                    "entities": clean_entities,
                }
            )
        return results

    def extract_from_paper(self, paper: dict) -> dict:
        text = f"{paper.get('title', '').strip()}. {paper.get('abstract', '').strip()}"
        sentences = split_sentences(text)
        sentence_results = self.extract_from_sentences(sentences)
        entity_summary = {}
        for item in sentence_results:
            for ent in item["entities"]:
                key = (ent["text"].lower(), ent["type"])
                existing = entity_summary.get(key)
                if existing is None or ent["score"] > existing["score"]:
                    entity_summary[key] = {
                        "text": ent["text"],
                        "type": ent["type"],
                        "score": ent["score"],
                    }
        return {
            **paper,
            "sentences": sentence_results,
            "entities": list(entity_summary.values()),
        }