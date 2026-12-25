import argparse
import json
import statistics
import time
from pathlib import Path

from backend.graph.neo4j_client import neo4j_client
from backend.rag.generator import GroundedRAGGenerator
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

EVAL_DIR = Path(__file__).parent
DEFAULT_EVAL_SET = EVAL_DIR / "eval_set.json"
DEFAULT_JSON_OUT = EVAL_DIR / "results.json"
DEFAULT_MD_OUT = EVAL_DIR / "results.md"


class CachedEmbedder:
    def __init__(self, base_embedder):
        self.base = base_embedder
        self.cache: dict[str, list[float]] = {}

    def embed_query(self, query: str) -> list[float]:
        key = query.strip().lower()
        if key not in self.cache:
            self.cache[key] = self.base.embed_query(query)
        return self.cache[key]

    def __getattr__(self, name):
        return getattr(self.base, name)


def compute_recall_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    exp_set = set(expected)
    if not exp_set:
        return 0.0
    hits = len(set(retrieved[:k]) & exp_set)
    return hits / len(exp_set)


def compute_mrr(retrieved: list[str], expected: list[str], k: int) -> float:
    exp_set = set(expected)
    for rank, pmid in enumerate(retrieved[:k], start=1):
        if pmid in exp_set:
            return 1.0 / rank
    return 0.0


def compute_hit_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    return 1.0 if (set(retrieved[:k]) & set(expected)) else 0.0


def verify_expected_pmids(items: list[dict]) -> list[str]:
    all_expected = sorted({str(p) for item in items for p in item.get("expected_pmids", [])})
    if not all_expected:
        return []
    rows = neo4j_client.run_query(
        "MATCH (p:Paper) WHERE p.pmid IN $pmids RETURN p.pmid AS pmid",
        {"pmids": all_expected},
    )
    present = {str(r["pmid"]) for r in rows}
    return [p for p in all_expected if p not in present]


def evaluate_retrieval(retriever: HybridGraphRetriever, items: list[dict], top_k: int) -> dict:
    in_corpus_items = [item for item in items if item.get("in_corpus", True) and item.get("expected_pmids")]
    modes = ["bm25", "vector", "hybrid"]
    summary = {}
    details = {mode: [] for mode in modes}

    for mode in modes:
        recalls = []
        mrrs = []
        hits = []
        latencies = []

        for item in in_corpus_items:
            t0 = time.perf_counter()
            res = retriever.retrieve(
                query=item["query"],
                top_k_papers=top_k,
                top_k_entities=6,
                edge_limit=25,
                path_limit=8,
                mode=mode,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            pmids = [str(p["pmid"]) for p in res.get("papers", [])]
            expected = [str(p) for p in item["expected_pmids"]]

            rec = compute_recall_at_k(pmids, expected, top_k)
            mrr = compute_mrr(pmids, expected, top_k)
            hit = compute_hit_at_k(pmids, expected, top_k)

            recalls.append(rec)
            mrrs.append(mrr)
            hits.append(hit)
            latencies.append(elapsed_ms)

            details[mode].append(
                {
                    "id": item["id"],
                    "query": item["query"],
                    "expected_pmids": expected,
                    "retrieved_pmids": pmids,
                    "recall_at_k": round(rec, 4),
                    "mrr": round(mrr, 4),
                    "hit_at_k": int(hit),
                    "latency_ms": round(elapsed_ms, 1),
                }
            )

        summary[mode] = {
            "num_queries": len(in_corpus_items),
            "top_k": top_k,
            "recall_at_k": round(statistics.mean(recalls), 4) if recalls else 0.0,
            "mrr": round(statistics.mean(mrrs), 4) if mrrs else 0.0,
            "hit_at_k": round(statistics.mean(hits), 4) if hits else 0.0,
            "avg_latency_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        }

    return {"summary": summary, "details": details}


def evaluate_rag(
    retriever: HybridGraphRetriever,
    generator: GroundedRAGGenerator,
    items: list[dict],
    top_k: int,
    run_all: bool,
    sleep_s: float,
) -> dict:
    selected = items if run_all else [item for item in items if item.get("rag_check")]
    records = []
    zero_unverified = 0
    in_corpus_total = 0
    in_corpus_term_hits = 0
    polarity_expected = 0
    polarity_flagged = 0
    refusal_expected = 0
    refusal_passed = 0

    for idx, item in enumerate(selected, start=1):
        retrieved = retriever.retrieve(
            query=item["query"],
            top_k_papers=top_k,
            top_k_entities=6,
            edge_limit=25,
            path_limit=8,
            mode="hybrid",
        )
        t0 = time.perf_counter()
        generated = generator.generate(retrieved)
        gen_ms = (time.perf_counter() - t0) * 1000.0

        unverified = generated.get("unverified_pmids", [])
        if not unverified:
            zero_unverified += 1

        answer_text = (generated.get("answer") or "").lower()
        notes = generated.get("polarity_or_conflict_notes") or []
        strength = generated.get("evidence_strength") or ""

        term_hit_rate = None
        if item.get("in_corpus", True) and item.get("expected_terms"):
            in_corpus_total += 1
            terms = [t.lower() for t in item["expected_terms"]]
            matched = sum(1 for t in terms if t in answer_text)
            term_hit_rate = round(matched / len(terms), 4)
            if matched > 0:
                in_corpus_term_hits += 1

        polarity_ok = None
        if item.get("expect_polarity_note"):
            polarity_expected += 1
            polarity_ok = bool(notes) or ("uncertain" in answer_text)
            if polarity_ok:
                polarity_flagged += 1

        refusal_ok = None
        if item.get("expect_insufficient"):
            refusal_expected += 1
            refusal_ok = strength in {"insufficient", "limited"} or (
                "no mention" in answer_text
                or "lacks enough evidence" in answer_text
                or "not found" in answer_text
                or "no evidence" in answer_text
            )
            if refusal_ok:
                refusal_passed += 1

        records.append(
            {
                "id": item["id"],
                "query": item["query"],
                "in_corpus": item.get("in_corpus", True),
                "evidence_strength": strength,
                "verified_citation_count": len(generated.get("citations", [])),
                "unverified_pmids": unverified,
                "polarity_notes_count": len(notes),
                "term_hit_rate": term_hit_rate,
                "polarity_ok": polarity_ok,
                "refusal_ok": refusal_ok,
                "generation_ms": round(gen_ms, 1),
            }
        )

        if idx < len(selected) and sleep_s > 0:
            time.sleep(sleep_s)

    total = len(records)
    return {
        "summary": {
            "num_queries": total,
            "zero_unverified_rate": round(zero_unverified / total, 4) if total else 0.0,
            "in_corpus_term_presence_rate": round(in_corpus_term_hits / in_corpus_total, 4) if in_corpus_total else None,
            "polarity_flag_rate": round(polarity_flagged / polarity_expected, 4) if polarity_expected else None,
            "refusal_pass_rate": round(refusal_passed / refusal_expected, 4) if refusal_expected else None,
        },
        "records": records,
    }


def render_markdown(report: dict) -> str:
    top_k = report["top_k"]
    lines = [
        "# MedGraph Evaluation Results",
        "",
        f"Retrieval benchmark across {report['in_corpus_queries']} in-corpus queries (`top_k={top_k}`).",
        "",
        f"| Mode | Recall@{top_k} | MRR@{top_k} | Hit@{top_k} | Avg Latency (ms) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for mode in ["bm25", "vector", "hybrid"]:
        row = report["retrieval"]["summary"][mode]
        lines.append(
            f"| `{mode}` | {row['recall_at_k']:.3f} | {row['mrr']:.3f} | {row['hit_at_k']:.3f} | {row['avg_latency_ms']:.1f} |"
        )

    rag = report.get("rag")
    if rag:
        s = rag["summary"]
        lines.extend(
            [
                "",
                "## Grounded Generation Checks (Hybrid Mode)",
                "",
                f"- Queries audited: {s['num_queries']}",
                f"- Zero unverified PMIDs rate: {s['zero_unverified_rate']:.3f}",
                f"- In-corpus key-term presence rate: {s['in_corpus_term_presence_rate'] if s['in_corpus_term_presence_rate'] is not None else 'n/a'}",
                f"- Polarity/uncertainty flag rate: {s['polarity_flag_rate'] if s['polarity_flag_rate'] is not None else 'n/a'}",
                f"- Out-of-corpus refusal pass rate: {s['refusal_pass_rate'] if s['refusal_pass_rate'] is not None else 'n/a'}",
            ]
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--eval-set", type=Path, default=DEFAULT_EVAL_SET)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--with-rag", action="store_true")
    parser.add_argument("--all-rag", action="store_true")
    parser.add_argument("--rag-sleep", type=float, default=5.0)
    args = parser.parse_args()

    items = json.loads(args.eval_set.read_text(encoding="utf-8"))
    missing = verify_expected_pmids(items)
    if missing:
        print(f"Warning: expected PMIDs missing from Neo4j: {missing}")

    retriever = HybridGraphRetriever()
    retriever.embedder = CachedEmbedder(retriever.embedder)
    retriever.load_bm25_index()

    try:
        retrieval_report = evaluate_retrieval(retriever, items, args.top_k)
        rag_report = None
        if args.with_rag:
            generator = GroundedRAGGenerator()
            rag_report = evaluate_rag(
                retriever=retriever,
                generator=generator,
                items=items,
                top_k=args.top_k,
                run_all=args.all_rag,
                sleep_s=args.rag_sleep,
            )

        report = {
            "top_k": args.top_k,
            "in_corpus_queries": sum(1 for i in items if i.get("in_corpus", True) and i.get("expected_pmids")),
            "total_queries": len(items),
            "missing_expected_pmids": missing,
            "retrieval": retrieval_report,
            "rag": rag_report,
        }
        md = render_markdown(report)
        DEFAULT_JSON_OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
        DEFAULT_MD_OUT.write_text(md, encoding="utf-8")
        print(md)
        print(f"Saved {DEFAULT_JSON_OUT} and {DEFAULT_MD_OUT}")
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
