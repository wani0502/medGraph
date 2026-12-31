import argparse
import json
import math
import statistics
import time
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from backend.retrieval.hybrid_retriever import HybridGraphRetriever

EVAL_DIR = Path("backend/eval")
BENCHMARK_PATH = EVAL_DIR / "benchmark_40.json"
EMBED_CACHE_PATH = EVAL_DIR / "query_embeddings_cache.json"
AGENT_CACHE_PATH = EVAL_DIR / "agent_ablation_cache.json"
RESULTS_JSON = EVAL_DIR / "ablation_results.json"
RESULTS_MD = EVAL_DIR / "ablation_results.md"

MODES = ["bm25", "vector", "hybrid_rrf", "full_graphrag"]


def _dcg_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    score = 0.0
    for idx, pmid in enumerate(ranked[:k], start=1):
        if pmid in relevant:
            score += 1.0 / math.log2(idx + 1)
    return score


def _ndcg_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return (_dcg_at_k(ranked, relevant, k) / idcg) if idcg > 0 else 0.0


def _recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def _mrr_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    for idx, pmid in enumerate(ranked[:k], start=1):
        if pmid in relevant:
            return 1.0 / idx
    return 0.0


def _hit_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    return 1.0 if (set(ranked[:k]) & relevant) else 0.0


def _load_json(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _save_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _avg(values: list[float]) -> float:
    return round(statistics.mean(values), 3) if values else 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(math.ceil(0.95 * len(s))) - 1)
    return round(s[idx], 1)


def _summarize_rows(rows: list[dict]) -> dict:
    return {
        "n": len(rows),
        "recall_5": _avg([r["recall_5"] for r in rows]),
        "recall_10": _avg([r["recall_10"] for r in rows]),
        "mrr_10": _avg([r["mrr_10"] for r in rows]),
        "ndcg_10": _avg([r["ndcg_10"] for r in rows]),
        "hit_5": _avg([r["hit_5"] for r in rows]),
        "retrieval_ms": round(statistics.mean([r["retrieval_ms"] for r in rows]), 1) if rows else 0.0,
        "total_est_ms": round(statistics.mean([r["total_est_ms"] for r in rows]), 1) if rows else 0.0,
        "p95_total_ms": _p95([r["total_est_ms"] for r in rows]),
    }


def _find_best_multihop_case(records_by_mode: dict[str, dict[str, dict]], items_by_id: dict[str, dict]) -> dict | None:
    best = None
    best_key = (0.0, 0.0, False)
    for qid, item in items_by_id.items():
        if item.get("category") != "multi_hop":
            continue
        vec = records_by_mode["vector"].get(qid)
        rrf = records_by_mode["hybrid_rrf"].get(qid)
        full = records_by_mode["full_graphrag"].get(qid)
        if not (vec and rrf and full):
            continue
        gain_vs_vec = full["recall_10"] - vec["recall_10"]
        gain_vs_rrf = full["recall_10"] - rrf["recall_10"]
        gain_mrr = full["mrr_10"] - max(vec["mrr_10"], rrf["mrr_10"])
        if gain_vs_vec <= 0 and gain_vs_rrf <= 0 and gain_mrr <= 0:
            continue
        has_cross_path = any(p.get("cross_paper") for p in full.get("paths", []))
        rank_key = (round(gain_vs_vec + gain_vs_rrf, 3), round(gain_mrr, 3), has_cross_path)
        if rank_key > best_key:
            best_key = rank_key
            best = {
                "id": qid,
                "query": item["query"],
                "expected_pmids": item["expected_pmids"],
                "bridge_meta": item.get("bridge_meta"),
                "vector_recall_10": round(vec["recall_10"], 3),
                "hybrid_rrf_recall_10": round(rrf["recall_10"], 3),
                "full_graphrag_recall_10": round(full["recall_10"], 3),
                "vector_top5": vec["ranked_pmids"][:5],
                "hybrid_rrf_top5": rrf["ranked_pmids"][:5],
                "full_graphrag_top10": full["ranked_pmids"][:10],
                "sample_paths": full.get("paths", [])[:3],
            }
    return best


def _run_retrieval_ablation(items: list[dict]) -> dict:
    in_corpus = [it for it in items if it.get("in_corpus") and it.get("expected_pmids")]
    items_by_id = {it["id"]: it for it in in_corpus}
    retriever = HybridGraphRetriever()
    retriever.load_bm25_index()

    embed_cache = _load_json(EMBED_CACHE_PATH)
    records_by_mode: dict[str, dict[str, dict]] = {m: {} for m in MODES}
    rows_by_mode: dict[str, list[dict]] = {m: [] for m in MODES}
    rows_by_mode_cat: dict[str, dict[str, list[dict]]] = {m: defaultdict(list) for m in MODES}

    print(f"Running 4-way retrieval ablation across {len(in_corpus)} in-corpus questions...")
    for idx, item in enumerate(in_corpus, start=1):
        qid = item["id"]
        query = item["query"]
        cat = item["category"]
        relevant = {str(p) for p in item["expected_pmids"]}

        cache_key = query.strip().lower()
        if cache_key in embed_cache:
            qvec = embed_cache[cache_key]["vector"]
            embed_ms = float(embed_cache[cache_key]["embed_ms"])
        else:
            t0 = time.perf_counter()
            qvec = retriever.embedder.embed_query(query)
            embed_ms = (time.perf_counter() - t0) * 1000.0
            embed_cache[cache_key] = {"vector": qvec, "embed_ms": round(embed_ms, 1)}
            _save_json(EMBED_CACHE_PATH, embed_cache)

        for mode in MODES:
            t0 = time.perf_counter()
            res = retriever.retrieve(
                query=query,
                mode=mode,
                top_k_papers=10,
                top_k_entities=6,
                edge_limit=35,
                path_limit=10,
                query_vector=None if mode == "bm25" else qvec,
            )
            ret_ms = (time.perf_counter() - t0) * 1000.0
            total_ms = ret_ms if mode == "bm25" else (ret_ms + embed_ms)
            ranked = [str(p["pmid"]) for p in (res.get("papers") or [])]

            rec = {
                "id": qid,
                "category": cat,
                "recall_5": _recall_at_k(ranked, relevant, 5),
                "recall_10": _recall_at_k(ranked, relevant, 10),
                "mrr_10": _mrr_at_k(ranked, relevant, 10),
                "ndcg_10": _ndcg_at_k(ranked, relevant, 10),
                "hit_5": _hit_at_k(ranked, relevant, 5),
                "retrieval_ms": round(ret_ms, 1),
                "total_est_ms": round(total_ms, 1),
                "ranked_pmids": ranked,
                "paths": res.get("multi_hop_paths") or [] if mode == "full_graphrag" else [],
            }
            records_by_mode[mode][qid] = rec
            rows_by_mode[mode].append(rec)
            rows_by_mode_cat[mode][cat].append(rec)

        print(f"  [{idx}/{len(in_corpus)}] {qid} ({cat}) done")

    overall = {m: _summarize_rows(rows_by_mode[m]) for m in MODES}
    by_category: dict[str, dict[str, dict]] = {}
    categories = sorted({it["category"] for it in in_corpus})
    for cat in categories:
        by_category[cat] = {m: _summarize_rows(rows_by_mode_cat[m][cat]) for m in MODES}

    case_study = _find_best_multihop_case(records_by_mode, items_by_id)
    return {
        "question_count": len(in_corpus),
        "overall": overall,
        "by_category": by_category,
        "best_multihop_case": case_study,
    }


def _pick_agent_subset(items: list[dict], limit: int) -> list[dict]:
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        by_cat[it["category"]].append(it)
    for cat in by_cat:
        by_cat[cat].sort(key=lambda x: (not bool(x.get("rag_check")), x["id"]))
    ordered_cats = ["single_hop", "multi_hop", "relationship", "out_of_corpus", "unanswerable_gap"]
    selected = []
    round_idx = 0
    while len(selected) < limit:
        added = False
        for cat in ordered_cats:
            bucket = by_cat.get(cat) or []
            if round_idx < len(bucket) and len(selected) < limit:
                selected.append(bucket[round_idx])
                added = True
        if not added:
            break
        round_idx += 1
    return selected


def _run_agent_subset(items: list[dict], limit: int, sleep_sec: float) -> dict:
    from backend.agent.graph import build_medgraph_agent, run_medgraph_agent
    from backend.rag.generator import GroundedRAGGenerator

    subset = _pick_agent_subset(items, limit=limit)
    cache = _load_json(AGENT_CACHE_PATH)
    retriever = HybridGraphRetriever()
    generator = GroundedRAGGenerator()
    agent_app = build_medgraph_agent(retriever, generator)

    rows = []
    print(f"\nRunning end-to-end Phase 2 Agent check on {len(subset)} stratified questions...")
    for idx, item in enumerate(subset, start=1):
        qid = item["id"]
        allow_live = True
        cache_key = f"{qid}:live={allow_live}"
        if cache_key in cache:
            entry = cache[cache_key]
            rows.append(entry)
            print(f"  [{idx}/{len(subset)}] {qid} (cached)")
            continue

        t0 = time.perf_counter()
        res = run_medgraph_agent(
            agent_app=agent_app,
            query=item["query"],
            mode="hybrid",
            top_k_papers=6,
            max_steps=4,
            allow_live_pubmed=allow_live,
            session_id="eval_phase3",
            chat_id=f"eval_{qid}",
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        cv = res.get("claim_verification") or {}
        entry = {
            "id": qid,
            "category": item["category"],
            "in_corpus": bool(item.get("in_corpus")),
            "local_relevant": bool(res.get("local_relevant", True)),
            "live_pubmed_used": bool(res.get("live_pubmed_used")),
            "evidence_strength": res.get("evidence_strength"),
            "verified_citations": len(res.get("citations") or []),
            "unverified_pmids": len(res.get("unverified_pmids") or []),
            "claim_status": cv.get("status"),
            "claim_total": int(cv.get("total_claims") or 0),
            "claim_entailed": int(cv.get("entailed_count") or 0),
            "claim_contradicted": int(cv.get("contradicted_count") or 0),
            "claim_unsupported": int(cv.get("unsupported_count") or 0),
            "claim_support_rate": res.get("claim_support_rate"),
            "latency_ms": latency_ms,
        }
        cache[cache_key] = entry
        _save_json(AGENT_CACHE_PATH, cache)
        rows.append(entry)
        print(
            f"  [{idx}/{len(subset)}] {qid} ({item['category']}) "
            f"local_rel={entry['local_relevant']} live={entry['live_pubmed_used']} "
            f"claims={entry['claim_entailed']}/{entry['claim_total']} {latency_ms}ms"
        )
        if sleep_sec > 0 and idx < len(subset):
            time.sleep(sleep_sec)

    ooc_items = [it for it in subset if not it.get("in_corpus")][:4]
    abstention_rows = []
    for item in ooc_items:
        qid = item["id"]
        cache_key = f"{qid}:live=False"
        if cache_key in cache:
            abstention_rows.append(cache[cache_key])
            continue
        t0 = time.perf_counter()
        res = run_medgraph_agent(
            agent_app=agent_app,
            query=item["query"],
            mode="hybrid",
            top_k_papers=6,
            max_steps=3,
            allow_live_pubmed=False,
            session_id="eval_phase3",
            chat_id=f"eval_abs_{qid}",
        )
        entry = {
            "id": qid,
            "category": item["category"],
            "local_relevant": bool(res.get("local_relevant", True)),
            "evidence_strength": res.get("evidence_strength"),
            "abstained": (not res.get("local_relevant", True)) or res.get("evidence_strength") in {"insufficient", "weak"},
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
        cache[cache_key] = entry
        _save_json(AGENT_CACHE_PATH, cache)
        abstention_rows.append(entry)
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    total_claims = sum(r["claim_total"] for r in rows)
    total_entailed = sum(r["claim_entailed"] for r in rows)
    ooc_live = [r for r in rows if not r["in_corpus"]]
    ooc_detected = sum(1 for r in ooc_live if not r["local_relevant"])
    abstain_ok = sum(1 for r in abstention_rows if r["abstained"])

    return {
        "n": len(rows),
        "overall_claim_support_rate": round(total_entailed / total_claims, 3) if total_claims else None,
        "total_claims_audited": total_claims,
        "total_entailed": total_entailed,
        "total_contradicted": sum(r["claim_contradicted"] for r in rows),
        "total_unsupported": sum(r["claim_unsupported"] for r in rows),
        "zero_unverified_pmid_rate": round(sum(1 for r in rows if r["unverified_pmids"] == 0) / len(rows), 3) if rows else 0.0,
        "ooc_detection_rate": round(ooc_detected / len(ooc_live), 3) if ooc_live else None,
        "ooc_live_recovery_rate": round(sum(1 for r in ooc_live if r["live_pubmed_used"]) / len(ooc_live), 3) if ooc_live else None,
        "offline_abstention_rate": round(abstain_ok / len(abstention_rows), 3) if abstention_rows else None,
        "avg_latency_ms": round(statistics.mean([r["latency_ms"] for r in rows]), 1) if rows else 0.0,
        "rows": rows,
        "abstention_rows": abstention_rows,
    }


def _render_markdown(ret: dict, agent: dict | None) -> str:
    lines = [
        "# MedGraph Phase 3 Ablation Results",
        "",
        f"4-way retrieval ablation across **{ret['question_count']} in-corpus questions** (`top_k=10`). "
        "Query embeddings are computed once and cached so `vector`, `hybrid_rrf`, and `full_graphrag` "
        "share identical dense queries. `Total Est. Latency` includes embedding time for vector-based modes.",
        "",
        "## Overall Retrieval Ablation",
        "",
        "| Mode | n | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@5 | Retrieval (ms) | Total Est. (ms) | p95 (ms) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in MODES:
        s = ret["overall"][m]
        lines.append(
            f"| `{m}` | {s['n']} | {s['recall_5']:.3f} | {s['recall_10']:.3f} | "
            f"{s['mrr_10']:.3f} | {s['ndcg_10']:.3f} | {s['hit_5']:.3f} | "
            f"{s['retrieval_ms']:.1f} | {s['total_est_ms']:.1f} | {s['p95_total_ms']:.1f} |"
        )

    lines.extend(["", "## Breakdown by Category (`Recall@10` / `MRR@10`)", ""])
    lines.append("| Category | n | `bm25` | `vector` | `hybrid_rrf` | `full_graphrag` |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for cat, stats_map in ret["by_category"].items():
        n = stats_map["vector"]["n"]
        cells = [
            f"{stats_map[m]['recall_10']:.3f} / {stats_map[m]['mrr_10']:.3f}"
            for m in MODES
        ]
        lines.append(f"| `{cat}` | {n} | " + " | ".join(cells) + " |")

    lines.extend(["", "## Worked Multi-Hop Case Study", ""])
    cs = ret.get("best_multihop_case")
    if cs:
        lines.append(f"- **Query (`{cs['id']}`):** {cs['query']}")
        lines.append(f"- **Expected PMIDs:** {', '.join(cs['expected_pmids'])}")
        if cs.get("bridge_meta"):
            bm = cs["bridge_meta"]
            lines.append(
                f"- **Bridge Path:** `{bm['start']}` —[`{bm['rel1']}`, PMID {bm['pmid1']}]→ "
                f"**`{bm['bridge']}`** —[`{bm['rel2']}`, PMID {bm['pmid2']}]→ `{bm['end']}`"
            )
        lines.append(
            f"- **Recall@10:** `vector`={cs['vector_recall_10']:.3f}, "
            f"`hybrid_rrf`={cs['hybrid_rrf_recall_10']:.3f}, "
            f"`full_graphrag`={cs['full_graphrag_recall_10']:.3f}"
        )
        lines.append(f"- **`vector` top-5:** {', '.join(cs['vector_top5'])}")
        lines.append(f"- **`full_graphrag` top-10:** {', '.join(cs['full_graphrag_top10'])}")
    else:
        lines.append(
            "No `multi_hop` question in this run showed higher `Recall@10` or `MRR@10` for "
            "`full_graphrag` over `vector` and `hybrid_rrf` (report this honestly as a latency/recall trade-off)."
        )

    if agent:
        lines.extend(
            [
                "",
                "## Phase 2 End-to-End Agent & Claim-Verification Check",
                "",
                f"- Stratified questions tested: **{agent['n']}**",
                f"- Claims audited: **{agent['total_claims_audited']}** "
                f"(`entailed`: {agent['total_entailed']}, `contradicted`: {agent['total_contradicted']}, "
                f"`unsupported`: {agent['total_unsupported']})",
                f"- Overall claim-support rate: **{agent['overall_claim_support_rate']}**",
                f"- Zero-unverified-PMID rate: **{agent['zero_unverified_pmid_rate']}**",
                f"- Out-of-corpus / gap detection rate: **{agent['ooc_detection_rate']}**",
                f"- Live PubMed recovery rate (when enabled): **{agent['ooc_live_recovery_rate']}**",
                f"- Offline abstention rate (`allow_live_pubmed=False`): **{agent['offline_abstention_rate']}**",
                f"- Avg end-to-end latency: **{agent['avg_latency_ms']:.1f} ms**",
            ]
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-agent", action="store_true")
    parser.add_argument("--agent-limit", type=int, default=12)
    parser.add_argument("--sleep-sec", type=float, default=2.0)
    args = parser.parse_args()

    items = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    ret = _run_retrieval_ablation(items)
    agent = _run_agent_subset(items, limit=args.agent_limit, sleep_sec=args.sleep_sec) if args.with_agent else None

    payload = {"retrieval": ret, "agent": agent}
    RESULTS_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md = _render_markdown(ret, agent)
    RESULTS_MD.write_text(md, encoding="utf-8")
    print(f"\nSaved:\n  - {RESULTS_MD}\n  - {RESULTS_JSON}\n")
    print(md)


if __name__ == "__main__":
    main()