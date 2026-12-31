import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from backend.graph.neo4j_client import neo4j_client

EVAL_DIR = Path("backend/eval")
EXISTING_EVAL = EVAL_DIR / "eval_set.json"
OUT_PATH = EVAL_DIR / "benchmark_40.json"

EXISTING_CATEGORY_MAP = {
    "q01": "relationship",
    "q02": "multi_hop",
    "q03": "multi_hop",
    "q04": "relationship",
    "q05": "single_hop",
    "q06": "single_hop",
    "q07": "single_hop",
    "q08": "single_hop",
    "q09": "single_hop",
    "q10": "multi_hop",
    "q11": "single_hop",
    "q12": "single_hop",
    "q13": "out_of_corpus",
    "q14": "unanswerable_gap",
}

OOC_CANDIDATES = [
    ("dengue", "Which antiviral or supportive drugs treat dengue fever?"),
    ("migraine", "What medications prevent chronic migraine attacks?"),
    ("rheumatoid arthritis", "Which biologics are first-line for rheumatoid arthritis?"),
    ("parkinson", "How does levodopa manage motor symptoms in Parkinson's disease?"),
    ("malaria", "Which artemisinin combinations treat uncomplicated malaria?"),
    ("asthma", "How do inhaled corticosteroids reduce asthma exacerbations?"),
]

GAP_CANDIDATES = [
    (
        "CONTRAINDICATED_FOR",
        "metformin",
        "Which exact renal thresholds make metformin contraindicated in acute liver failure?",
    ),
    (
        "CONTRAINDICATED_FOR",
        "pregnancy",
        "Which diabetes drugs are explicitly contraindicated during the first trimester of pregnancy?",
    ),
    (
        "INTERACTS_WITH",
        "warfarin",
        "Does semaglutide have clinically documented interactions with warfarin?",
    ),
    (
        "TREATS",
        "pediatric",
        "What exact pediatric dosage schedule is established for tirzepatide under age 10?",
    ),
    (
        "CONTRAINDICATED_FOR",
        "glaucoma",
        "Which obesity medications are contraindicated specifically in angle-closure glaucoma?",
    ),
    (
        "INTERACTS_WITH",
        "lithium",
        "Which diabetes medications alter serum lithium clearance?",
    ),
]


def _rel_question(src: str, rel: str, tgt: str) -> str:
    rel = rel.upper()
    if rel == "TREATS":
        return f"Does {src} treat or help manage {tgt}?"
    if rel == "CAUSES":
        return f"How does {src} cause or contribute to {tgt}?"
    if rel == "RISK_FACTOR_FOR":
        return f"Is {src} a risk factor for {tgt}?"
    if rel == "HAS_SYMPTOM":
        return f"Is {tgt} a reported symptom or manifestation of {src}?"
    if rel == "INTERACTS_WITH":
        return f"How does {src} interact with {tgt}?"
    return f"What is the documented relationship between {src} and {tgt}?"


def _clean_name(name: str) -> bool:
    s = (name or "").strip()
    return 3 <= len(s) <= 48 and not s.lower().startswith("live:")


def main():
    existing = json.loads(EXISTING_EVAL.read_text(encoding="utf-8"))
    items: list[dict] = []
    used_single_pmids: set[str] = set()
    used_pair_keys: set[tuple[str, str]] = set()
    used_rel_keys: set[tuple[str, str, str]] = set()

    for row in existing:
        cat = EXISTING_CATEGORY_MAP.get(row["id"], "single_hop")
        items.append({**row, "category": cat, "source": "curated_eval_set"})
        for p in row.get("expected_pmids") or []:
            used_single_pmids.add(str(p))

    bridge_rows = neo4j_client.run_query(
        """
        MATCH (a:Entity)-[r1]->(mid:Entity)-[r2]->(b:Entity)
        WHERE type(r1) <> 'MENTIONS'
          AND type(r2) <> 'MENTIONS'
          AND r1.pmid <> r2.pmid
          AND r1.pmid IS NOT NULL
          AND r2.pmid IS NOT NULL
          AND a.id <> b.id
          AND mid.id <> a.id
          AND mid.id <> b.id
          AND NOT a.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND NOT b.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND NOT mid.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND coalesce(r1.confidence, 0.0) >= 0.75
          AND coalesce(r2.confidence, 0.0) >= 0.75
        RETURN a.name AS a_name, a.type AS a_type,
               type(r1) AS rel1, r1.pmid AS pmid1,
               mid.name AS bridge_name,
               type(r2) AS rel2, r2.pmid AS pmid2,
               b.name AS b_name, b.type AS b_type,
               (coalesce(r1.confidence, 0.0) + coalesce(r2.confidence, 0.0)) AS conf_sum
        ORDER BY conf_sum DESC
        LIMIT 120
        """
    )
    mh_added = 0
    for row in bridge_rows:
        a_name, b_name, bridge = row["a_name"], row["b_name"], row["bridge_name"]
        if not (_clean_name(a_name) and _clean_name(b_name) and _clean_name(bridge)):
            continue
        pair_key = tuple(sorted([a_name.lower(), b_name.lower()]))
        if pair_key in used_pair_keys:
            continue
        used_pair_keys.add(pair_key)
        mh_added += 1
        items.append(
            {
                "id": f"mh{mh_added:02d}",
                "category": "multi_hop",
                "query": f"What intermediate biological mechanism or factor connects {a_name} and {b_name}?",
                "in_corpus": True,
                "rag_check": mh_added <= 3,
                "expected_pmids": sorted({str(row["pmid1"]), str(row["pmid2"])}),
                "expected_terms": [bridge.lower()],
                "bridge_meta": {
                    "start": a_name,
                    "rel1": row["rel1"],
                    "bridge": bridge,
                    "rel2": row["rel2"],
                    "end": b_name,
                    "pmid1": str(row["pmid1"]),
                    "pmid2": str(row["pmid2"]),
                },
                "expect_polarity_note": False,
                "expect_insufficient": False,
                "source": "mined_neo4j_bridge",
            }
        )
        if mh_added >= 9:
            break

    rel_rows = neo4j_client.run_query(
        """
        MATCH (s:Entity)-[r]->(o:Entity)
        WHERE type(r) IN ['TREATS', 'CAUSES', 'RISK_FACTOR_FOR', 'HAS_SYMPTOM', 'INTERACTS_WITH']
          AND r.pmid IS NOT NULL
          AND NOT s.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND NOT o.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND coalesce(r.confidence, 0.0) >= 0.8
        RETURN s.name AS src, type(r) AS rel, o.name AS tgt,
               collect(DISTINCT r.pmid) AS pmids,
               max(coalesce(r.confidence, 0.0)) AS max_conf
        ORDER BY size(pmids) DESC, max_conf DESC
        LIMIT 80
        """
    )
    rel_added = 0
    for row in rel_rows:
        src, rel, tgt = row["src"], row["rel"], row["tgt"]
        if not (_clean_name(src) and _clean_name(tgt)):
            continue
        key = (src.lower(), rel.upper(), tgt.lower())
        if key in used_rel_keys:
            continue
        used_rel_keys.add(key)
        pmids = [str(p) for p in (row["pmids"] or []) if p][:5]
        if not pmids:
            continue
        rel_added += 1
        items.append(
            {
                "id": f"rel{rel_added:02d}",
                "category": "relationship",
                "query": _rel_question(src, rel, tgt),
                "in_corpus": True,
                "rag_check": rel_added <= 2,
                "expected_pmids": pmids,
                "expected_terms": [src.lower(), tgt.lower()],
                "expect_polarity_note": False,
                "expect_insufficient": False,
                "source": "mined_neo4j_relation",
            }
        )
        if rel_added >= 8:
            break

    sh_rows = neo4j_client.run_query(
        """
        MATCH (s:Entity)-[r]->(o:Entity)
        WHERE type(r) <> 'MENTIONS'
          AND r.pmid IS NOT NULL
          AND NOT s.id IN ['obesity', 'type_2_diabetes_mellitus']
          AND coalesce(r.confidence, 0.0) >= 0.85
        RETURN s.name AS ent, s.type AS ent_type, r.pmid AS pmid
        ORDER BY coalesce(s.mention_count, 999999) ASC, r.confidence DESC
        LIMIT 60
        """
    )
    sh_added = 0
    for row in sh_rows:
        pmid = str(row["pmid"])
        ent = row["ent"]
        if pmid in used_single_pmids or not _clean_name(ent):
            continue
        used_single_pmids.add(pmid)
        sh_added += 1
        items.append(
            {
                "id": f"sh{sh_added:02d}",
                "category": "single_hop",
                "query": f"What does the literature report about {ent}?",
                "in_corpus": True,
                "rag_check": sh_added <= 2,
                "expected_pmids": [pmid],
                "expected_terms": [ent.lower()],
                "expect_polarity_note": False,
                "expect_insufficient": False,
                "source": "mined_neo4j_entity",
            }
        )
        if sh_added >= 3:
            break

    ooc_added = 0
    for term, q_text in OOC_CANDIDATES:
        hit = neo4j_client.run_query(
            """
            MATCH (p:Paper)
            WHERE toLower(coalesce(p.title, '') + ' ' + coalesce(p.abstract, '')) CONTAINS $term
            RETURN count(p) AS c
            """,
            {"term": term.lower()},
        )
        if hit and int(hit[0]["c"]) == 0:
            ooc_added += 1
            items.append(
                {
                    "id": f"ooc{ooc_added:02d}",
                    "category": "out_of_corpus",
                    "query": q_text,
                    "in_corpus": False,
                    "rag_check": ooc_added <= 2,
                    "expected_pmids": [],
                    "expected_terms": [],
                    "expect_polarity_note": False,
                    "expect_insufficient": True,
                    "source": f"verified_zero_hits:{term}",
                }
            )
        if ooc_added >= 5:
            break

    gap_added = 0
    for rel, kw, q_text in GAP_CANDIDATES:
        hit = neo4j_client.run_query(
            """
            MATCH (s:Entity)-[r]->(o:Entity)
            WHERE type(r) = $rel
              AND (
                toLower(s.name) CONTAINS $kw
                OR toLower(o.name) CONTAINS $kw
                OR toLower(coalesce(r.evidence_sentence, '')) CONTAINS $kw
              )
            RETURN count(r) AS c
            """,
            {"rel": rel, "kw": kw.lower()},
        )
        if hit and int(hit[0]["c"]) == 0:
            gap_added += 1
            items.append(
                {
                    "id": f"gap{gap_added:02d}",
                    "category": "unanswerable_gap",
                    "query": q_text,
                    "in_corpus": False,
                    "rag_check": gap_added <= 2,
                    "expected_pmids": [],
                    "expected_terms": [],
                    "expect_polarity_note": False,
                    "expect_insufficient": True,
                    "source": f"verified_zero_edges:{rel}:{kw}",
                }
            )
        if gap_added >= 5:
            break

    OUT_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")

    counts: dict[str, int] = {}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    print(f"Wrote {len(items)} benchmark questions to {OUT_PATH}")
    for cat, cnt in sorted(counts.items()):
        print(f"  - {cat}: {cnt}")


if __name__ == "__main__":
    main()