def _infer_source_and_tier(edge: dict, default_source: str) -> tuple[str, str]:
    raw_source = str(edge.get("extraction_source") or "").strip()
    src_id = str(edge.get("source_id") or edge.get("source") or "").strip()
    tgt_id = str(edge.get("target_id") or edge.get("target") or "").strip()
    is_live = (
        bool(edge.get("live_extracted"))
        or raw_source == "live_pubmed_llm"
        or str(edge.get("trust_tier") or "").strip() == "on_the_fly"
        or src_id.startswith("live:")
        or tgt_id.startswith("live:")
    )
    if is_live:
        return "live_pubmed_llm", "on_the_fly"
    source = raw_source or default_source or "curated_neo4j"
    tier = "on_the_fly" if source == "live_pubmed_llm" else "curated"
    return source, tier


def normalize_edge_provenance(
    edge: dict,
    default_source: str = "curated_neo4j",
    default_model: str = "",
) -> dict:
    item = dict(edge)
    extraction_source, trust_tier = _infer_source_and_tier(item, default_source)
    polarity = str(item.get("polarity") or "positive").strip().lower()
    if polarity not in {"positive", "negative", "uncertain"}:
        polarity = "uncertain"
    confidence = item.get("confidence")
    if confidence is not None:
        confidence = round(float(confidence), 2)
    item["polarity"] = polarity
    item["confidence"] = confidence
    item["confidence_calibrated"] = False
    item["extraction_source"] = extraction_source
    item["trust_tier"] = trust_tier
    item["model_name"] = str(item.get("model_name") or default_model or "")
    item["extraction_method"] = str(item.get("extraction_method") or extraction_source)
    item["live_extracted"] = trust_tier == "on_the_fly"
    return item


def annotate_edge_conflicts(
    edges: list[dict],
    default_source: str = "curated_neo4j",
    default_model: str = "",
) -> list[dict]:
    normalized = [
        normalize_edge_provenance(
            edge,
            default_source=default_source,
            default_model=default_model,
        )
        for edge in (edges or [])
    ]
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for edge in normalized:
        src = str(edge.get("source_id") or edge.get("source") or "").strip()
        tgt = str(edge.get("target_id") or edge.get("target") or "").strip()
        rel = str(edge.get("relation") or "").strip().upper()
        if not src or not tgt or not rel:
            continue
        groups.setdefault((src, rel, tgt), []).append(edge)

    for edge in normalized:
        src = str(edge.get("source_id") or edge.get("source") or "").strip()
        tgt = str(edge.get("target_id") or edge.get("target") or "").strip()
        rel = str(edge.get("relation") or "").strip().upper()
        group = groups.get((src, rel, tgt), [edge])
        polarities = {str(e.get("polarity") or "positive").lower() for e in group}
        current = str(edge.get("polarity") or "positive").lower()
        opposing = sorted(p for p in polarities if p != current)
        opposing_pmids = sorted(
            {
                str(e.get("pmid"))
                for e in group
                if str(e.get("polarity") or "positive").lower() != current
                and e.get("pmid")
            }
        )
        edge["conflict"] = "positive" in polarities and "negative" in polarities
        edge["mixed_polarity"] = len(polarities) > 1
        edge["conflict_polarities"] = opposing
        edge["conflict_pmids"] = opposing_pmids

    return normalized


def summarize_provenance(edges: list[dict]) -> dict:
    curated_count = sum(1 for e in edges if e.get("trust_tier") == "curated")
    live_count = sum(1 for e in edges if e.get("trust_tier") == "on_the_fly")
    conflict_edges = [e for e in edges if e.get("conflict")]
    pair_map: dict[tuple[str, str, str], dict] = {}
    for edge in conflict_edges:
        src_name = str(edge.get("source_name") or edge.get("source_id") or edge.get("source") or "")
        tgt_name = str(edge.get("target_name") or edge.get("target_id") or edge.get("target") or "")
        rel = str(edge.get("relation") or "").upper()
        key = (src_name, rel, tgt_name)
        entry = pair_map.setdefault(
            key,
            {
                "source_name": src_name,
                "relation": rel,
                "target_name": tgt_name,
                "polarities": set(),
                "pmids": set(),
            },
        )
        entry["polarities"].add(str(edge.get("polarity") or "positive"))
        if edge.get("pmid"):
            entry["pmids"].add(str(edge["pmid"]))

    conflict_pairs = [
        {
            "source_name": item["source_name"],
            "relation": item["relation"],
            "target_name": item["target_name"],
            "polarities": sorted(item["polarities"]),
            "pmids": sorted(item["pmids"]),
        }
        for item in pair_map.values()
    ]
    return {
        "curated_edge_count": curated_count,
        "live_edge_count": live_count,
        "conflict_edge_count": len(conflict_edges),
        "conflict_pairs": conflict_pairs,
    }