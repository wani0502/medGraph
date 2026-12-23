import hashlib
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from backend.nlp.relation_extraction import BAD_TERMS, FRAGMENT_PATTERN

DEMONSTRATIVE_PATTERN = re.compile(
    r"\b(this|these|that|those|such)\b",
    re.IGNORECASE,
)

PREFIX_GUARDS = ("non", "hyper", "hypo", "pre", "post", "micro", "macro", "anti")

GUARD_TOKENS = {
    "non",
    "no",
    "not",
    "anti",
    "pre",
    "post",
    "hyper",
    "hypo",
    "micro",
    "macro",
    "short",
    "long",
    "high",
    "low",
    "upper",
    "lower",
    "left",
    "right",
    "acute",
    "chronic",
    "mild",
    "severe",
    "early",
    "late",
    "male",
    "female",
    "fasting",
    "postprandial",
    "vertebral",
    "nonvertebral",
    "paternal",
    "maternal",
    "healthy",
    "unhealthy",
    "normal",
    "abnormal",
    "primary",
    "secondary",
    "visceral",
    "subcutaneous",
    "systolic",
    "diastolic",
    "lean",
    "active",
    "inactive",
    "benign",
    "malignant",
    "saturated",
    "unsaturated",
    "direct",
    "indirect",
    "good",
    "bad",
    "positive",
    "negative",
    "agonist",
    "agonists",
    "antagonist",
    "antagonists",
}

SYNONYM_MAP = {
    "t2d": "Type 2 Diabetes Mellitus",
    "t2dm": "Type 2 Diabetes Mellitus",
    "type 2 diabetes": "Type 2 Diabetes Mellitus",
    "type ii diabetes": "Type 2 Diabetes Mellitus",
    "type 2 diabetes mellitus": "Type 2 Diabetes Mellitus",
    "type ii diabetes mellitus": "Type 2 Diabetes Mellitus",
    "diabetes mellitus type 2": "Type 2 Diabetes Mellitus",
    "non insulin dependent diabetes mellitus": "Type 2 Diabetes Mellitus",
    "niddm": "Type 2 Diabetes Mellitus",
    "t1d": "Type 1 Diabetes Mellitus",
    "t1dm": "Type 1 Diabetes Mellitus",
    "type 1 diabetes": "Type 1 Diabetes Mellitus",
    "type i diabetes": "Type 1 Diabetes Mellitus",
    "type 1 diabetes mellitus": "Type 1 Diabetes Mellitus",
    "type i diabetes mellitus": "Type 1 Diabetes Mellitus",
    "obesity": "Obesity",
    "obese": "Obesity",
    "overweight": "Overweight",
    "bmi": "Body Mass Index",
    "body mass index": "Body Mass Index",
    "cvd": "Cardiovascular Disease",
    "cardiovascular disease": "Cardiovascular Disease",
    "cardiovascular diseases": "Cardiovascular Disease",
    "chd": "Coronary Artery Disease",
    "coronary heart disease": "Coronary Artery Disease",
    "cad": "Coronary Artery Disease",
    "coronary artery disease": "Coronary Artery Disease",
    "nafld": "Non-Alcoholic Fatty Liver Disease",
    "nonalcoholic fatty liver disease": "Non-Alcoholic Fatty Liver Disease",
    "non alcoholic fatty liver disease": "Non-Alcoholic Fatty Liver Disease",
    "masld": "Metabolic Dysfunction-Associated Steatotic Liver Disease",
    "metabolic dysfunction associated steatotic liver disease": "Metabolic Dysfunction-Associated Steatotic Liver Disease",
    "nash": "Non-Alcoholic Steatohepatitis",
    "nonalcoholic steatohepatitis": "Non-Alcoholic Steatohepatitis",
    "non alcoholic steatohepatitis": "Non-Alcoholic Steatohepatitis",
    "htn": "Hypertension",
    "hypertension": "Hypertension",
    "high blood pressure": "Hypertension",
    "ir": "Insulin Resistance",
    "insulin resistance": "Insulin Resistance",
    "hba1c": "HbA1c",
    "a1c": "HbA1c",
    "glycated hemoglobin": "HbA1c",
    "glycosylated hemoglobin": "HbA1c",
    "hemoglobin a1c": "HbA1c",
    "fpg": "Fasting Plasma Glucose",
    "fasting plasma glucose": "Fasting Plasma Glucose",
    "fasting blood glucose": "Fasting Plasma Glucose",
    "glp 1": "GLP-1",
    "glucagon like peptide 1": "GLP-1",
    "glp 1ra": "GLP-1 Receptor Agonist",
    "glp 1 receptor agonist": "GLP-1 Receptor Agonist",
    "glp 1 receptor agonists": "GLP-1 Receptor Agonist",
    "glucagon like peptide 1 receptor agonist": "GLP-1 Receptor Agonist",
    "glucagon like peptide 1 receptor agonists": "GLP-1 Receptor Agonist",
    "sglt2i": "SGLT2 Inhibitor",
    "sglt2 inhibitor": "SGLT2 Inhibitor",
    "sglt2 inhibitors": "SGLT2 Inhibitor",
    "sodium glucose cotransporter 2 inhibitor": "SGLT2 Inhibitor",
    "sodium glucose cotransporter 2 inhibitors": "SGLT2 Inhibitor",
    "mets": "Metabolic Syndrome",
    "metabolic syndrome": "Metabolic Syndrome",
    "ckd": "Chronic Kidney Disease",
    "chronic kidney disease": "Chronic Kidney Disease",
    "fragility fracture": "Fragility Fracture",
    "fragility fractures": "Fragility Fracture",
    "vertebral fracture": "Vertebral Fracture",
    "vertebral fractures": "Vertebral Fracture",
    "non vertebral fracture": "Non-Vertebral Fracture",
    "non vertebral fractures": "Non-Vertebral Fracture",
    "nonvertebral fracture": "Non-Vertebral Fracture",
    "nonvertebral fractures": "Non-Vertebral Fracture",
    "fracture": "Fracture",
    "fractures": "Fracture",
    "hyperglycemia": "Hyperglycemia",
    "hyperglycaemia": "Hyperglycemia",
    "sleep apnea": "Sleep Apnea",
    "sleep apnoea": "Sleep Apnea",
    "polycystic ovary syndrome": "Polycystic Ovary Syndrome",
    "polycystic ovarian syndrome": "Polycystic Ovary Syndrome",
    "pcos": "Polycystic Ovary Syndrome",
}


def clean_lookup_key(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r"^(the|a|an)\s+", "", s)
    s = re.sub(r"[-_/]+", " ", s)
    s = re.sub(r"[^\w\s]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def make_entity_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def is_noisy_entity(text: str) -> bool:
    cleaned = text.strip()
    if len(cleaned) < 3:
        return True
    lowered = cleaned.lower()
    if lowered in BAD_TERMS:
        return True
    if FRAGMENT_PATTERN.match(lowered):
        return True
    if DEMONSTRATIVE_PATTERN.search(cleaned):
        return True
    return False


def _singular_candidate(key: str) -> str:
    parts = key.split()
    if not parts:
        return key
    last = parts[-1]
    if len(last) > 5 and last.endswith("ies"):
        parts[-1] = last[:-3] + "y"
    elif len(last) > 5 and last.endswith(("ches", "shes", "xes", "zes", "ses")):
        parts[-1] = last[:-2]
    elif len(last) > 4 and last.endswith("s") and not last.endswith(("ss", "is", "us", "as", "os")):
        parts[-1] = last[:-1]
    return " ".join(parts)


def _has_conflicting_tokens(a: str, b: str) -> bool:
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return True
    roman_a = re.findall(r"\b(?:i|ii|iii|iv|v)\b", a)
    roman_b = re.findall(r"\b(?:i|ii|iii|iv|v)\b", b)
    if roman_a != roman_b:
        return True
    tokens_a = set(a.split())
    tokens_b = set(b.split())
    if (tokens_a & GUARD_TOKENS) != (tokens_b & GUARD_TOKENS):
        return True
    compact_a = a.replace(" ", "")
    compact_b = b.replace(" ", "")
    for prefix in PREFIX_GUARDS:
        if compact_a.startswith(prefix) != compact_b.startswith(prefix):
            return True
    return False


def _pick_display_name(key: str, variants: Counter) -> str:
    if key in SYNONYM_MAP:
        return SYNONYM_MAP[key]
    best = sorted(
        variants.items(),
        key=lambda item: (item[1], any(c.isupper() for c in item[0]), -len(item[0]), item[0]),
        reverse=True,
    )[0][0]
    cleaned = re.sub(r"^(the|a|an)\s+", "", best.strip(), flags=re.IGNORECASE)
    if cleaned and cleaned.islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def normalize_corpus(papers: list[dict], fuzzy_threshold: float = 0.92) -> dict:
    raw_variant_counts: dict[str, Counter] = defaultdict(Counter)
    dropped_noise = 0
    valid_raw_triples = []

    for paper in papers:
        pmid = str(paper.get("pmid", ""))
        for rel in paper.get("relations", []):
            subj = str(rel.get("subject", "")).strip()
            obj = str(rel.get("object", "")).strip()
            if is_noisy_entity(subj) or is_noisy_entity(obj):
                dropped_noise += 1
                continue
            subj_key = clean_lookup_key(subj)
            obj_key = clean_lookup_key(obj)
            if not subj_key or not obj_key or subj_key == obj_key:
                dropped_noise += 1
                continue
            raw_variant_counts[subj_key][subj] += 1
            raw_variant_counts[obj_key][obj] += 1
            valid_raw_triples.append((pmid, rel, subj, obj, subj_key, obj_key))

    all_keys = sorted(raw_variant_counts.keys())
    key_map: dict[str, str] = {}

    for key in all_keys:
        if key in SYNONYM_MAP:
            target_key = clean_lookup_key(SYNONYM_MAP[key])
            key_map[key] = target_key
        else:
            key_map[key] = key

    canonical_keys = set(key_map.values())
    for key in list(all_keys):
        mapped = key_map[key]
        if key in SYNONYM_MAP:
            continue
        cand = _singular_candidate(mapped)
        if cand != mapped and cand in canonical_keys:
            key_map[key] = cand

    key_freq = Counter()
    for key, mapped in key_map.items():
        key_freq[mapped] += sum(raw_variant_counts[key].values())

    ranked_canonicals = [k for k, _ in key_freq.most_common()]
    accepted_canonicals: list[str] = []
    fuzzy_remap: dict[str, str] = {}
    fuzzy_merges: list[tuple[str, str, float]] = []

    for cand in ranked_canonicals:
        if len(cand) < 8 or cand in SYNONYM_MAP:
            accepted_canonicals.append(cand)
            fuzzy_remap[cand] = cand
            continue
        matched_target = None
        best_ratio = 0.0
        for existing in accepted_canonicals:
            if len(existing) < 8:
                continue
            if abs(len(cand) - len(existing)) > max(3, int(len(existing) * 0.15)):
                continue
            if _has_conflicting_tokens(cand, existing):
                continue
            ratio = SequenceMatcher(None, cand, existing).ratio()
            if ratio >= fuzzy_threshold and ratio > best_ratio:
                best_ratio = ratio
                matched_target = existing
        if matched_target is not None:
            fuzzy_remap[cand] = matched_target
            fuzzy_merges.append((cand, matched_target, round(best_ratio, 3)))
        else:
            accepted_canonicals.append(cand)
            fuzzy_remap[cand] = cand

    final_key_map = {k: fuzzy_remap.get(v, v) for k, v in key_map.items()}

    cluster_variants: dict[str, Counter] = defaultdict(Counter)
    cluster_types: dict[str, Counter] = defaultdict(Counter)

    for key, mapped in final_key_map.items():
        cluster_variants[mapped].update(raw_variant_counts[key])

    deduped_relations: dict[tuple, dict] = {}
    dropped_self_loops = 0

    for pmid, rel, subj, obj, subj_key, obj_key in valid_raw_triples:
        s_norm = final_key_map[subj_key]
        o_norm = final_key_map[obj_key]
        if s_norm == o_norm:
            dropped_self_loops += 1
            continue
        cluster_types[s_norm][rel["subject_type"]] += 1
        cluster_types[o_norm][rel["object_type"]] += 1

        s_id = make_entity_id(s_norm)
        o_id = make_entity_id(o_norm)
        s_idx = int(rel.get("sentence_index", 0))
        rel_type = rel["relation"]
        dedup_key = (pmid, s_idx, s_id, rel_type, o_id)

        evidence_id = hashlib.sha1(
            f"{pmid}|{s_idx}|{s_id}|{rel_type}|{o_id}".encode("utf-8")
        ).hexdigest()[:16]

        entry = {
            "evidence_id": evidence_id,
            "pmid": pmid,
            "sentence_index": s_idx,
            "subject_id": s_id,
            "subject_key": s_norm,
            "relation": rel_type,
            "object_id": o_id,
            "object_key": o_norm,
            "polarity": rel["polarity"],
            "confidence": float(rel["confidence"]),
            "evidence_sentence": rel["evidence_sentence"],
            "extraction_method": rel["extraction_method"],
            "original_subject": subj,
            "original_object": obj,
        }

        existing = deduped_relations.get(dedup_key)
        if existing is None or entry["confidence"] > existing["confidence"]:
            deduped_relations[dedup_key] = entry

    entity_mention_counts = Counter()
    entity_papers: dict[str, set[str]] = defaultdict(set)
    for rel in deduped_relations.values():
        entity_mention_counts[rel["subject_key"]] += 1
        entity_mention_counts[rel["object_key"]] += 1
        entity_papers[rel["subject_key"]].add(rel["pmid"])
        entity_papers[rel["object_key"]].add(rel["pmid"])

    entities = []
    key_to_meta = {}
    for norm_key in sorted(entity_mention_counts.keys()):
        display_name = _pick_display_name(norm_key, cluster_variants[norm_key])
        eid = make_entity_id(norm_key)
        primary_type = cluster_types[norm_key].most_common(1)[0][0]
        all_types = sorted(cluster_types[norm_key].keys())
        aliases = sorted(
            {
                v
                for v in cluster_variants[norm_key].keys()
                if v.lower() != display_name.lower()
            }
        )
        record = {
            "id": eid,
            "name": display_name,
            "type": primary_type,
            "all_types": all_types,
            "aliases": aliases,
            "aliases_text": " | ".join(aliases),
            "mention_count": entity_mention_counts[norm_key],
            "paper_count": len(entity_papers[norm_key]),
        }
        entities.append(record)
        key_to_meta[norm_key] = record

    relations = []
    for rel in deduped_relations.values():
        s_meta = key_to_meta[rel["subject_key"]]
        o_meta = key_to_meta[rel["object_key"]]
        relations.append(
            {
                "evidence_id": rel["evidence_id"],
                "pmid": rel["pmid"],
                "sentence_index": rel["sentence_index"],
                "subject_id": s_meta["id"],
                "subject_name": s_meta["name"],
                "subject_type": s_meta["type"],
                "relation": rel["relation"],
                "object_id": o_meta["id"],
                "object_name": o_meta["name"],
                "object_type": o_meta["type"],
                "polarity": rel["polarity"],
                "confidence": rel["confidence"],
                "evidence_sentence": rel["evidence_sentence"],
                "extraction_method": rel["extraction_method"],
                "original_subject": rel["original_subject"],
                "original_object": rel["original_object"],
            }
        )

    paper_records = [
        {
            "pmid": str(p.get("pmid", "")),
            "pmcid": p.get("pmcid", ""),
            "doi": p.get("doi", ""),
            "title": p.get("title", ""),
            "abstract": p.get("abstract", ""),
            "authors": p.get("authors", []),
            "publication_date": p.get("publication_date", ""),
            "journal": p.get("journal", ""),
            "publication_types": p.get("publication_types", []),
            "source_url": p.get("source_url", ""),
        }
        for p in papers
    ]

    stats = {
        "raw_entity_keys": len(all_keys),
        "normalized_entities": len(entities),
        "entities_merged": len(all_keys) - len(entities),
        "dropped_noise_triples": dropped_noise,
        "dropped_self_loops": dropped_self_loops,
        "normalized_relations": len(relations),
        "fuzzy_merges": fuzzy_merges[:25],
    }

    return {
        "papers": paper_records,
        "entities": entities,
        "relations": relations,
        "stats": stats,
    }
