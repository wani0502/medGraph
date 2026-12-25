import argparse
import json
import time
from pathlib import Path

from backend.agent.graph import build_medgraph_agent, run_medgraph_agent
from backend.eval.run_eval import CachedEmbedder
from backend.graph.neo4j_client import neo4j_client
from backend.rag.generator import GroundedRAGGenerator
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

EVAL_DIR = Path(__file__).parent
JSON_OUT = EVAL_DIR / "agent_results.json"
MD_OUT = EVAL_DIR / "agent_results.md"

BENCHMARK_QUERIES = [
    {
        "id": "a01",
        "category": "In-corpus multi-entity",
        "query": "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
    },
    {
        "id": "a02",
        "category": "In-corpus uncertainty",
        "query": "Is acyl-ghrelin established for treating Type 2 Diabetes Mellitus?",
    },
    {
        "id": "a03",
        "category": "Out-of-corpus (typo)",
        "query": "which drug treats pnemonia",
    },
    {
        "id": "a04",
        "category": "Local relation gap",
        "query": "Which drugs are contraindicated for Type 2 Diabetes Mellitus?",
    },
]


def render_md(rows: list[dict]) -> str:
    lines = [
        "# MedGraph: GraphRAG vs. Agentic MedGraph Comparison",
        "",
        "| ID | Category | Engine | Latency (ms) | Steps | Live PubMed | Strength | Verified Citations | Unverified |",
        "| :--- | :--- | :--- | ---: | ---: | :---: | :--- | ---: | ---: |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['id']}` | {r['category']} | `{r['engine']}` | {r['latency_ms']:.1f} | "
            f"{r['steps']} | {r['live_pubmed_count']} | `{r['evidence_strength']}` | "
            f"{r['verified_citations']} | {len(r['unverified_pmids'])} |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sleep", type=float, default=6.0)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--max-steps", type=int, default=4)
    args = parser.parse_args()

    retriever = HybridGraphRetriever()
    retriever.embedder = CachedEmbedder(retriever.embedder)
    retriever.load_bm25_index()
    generator = GroundedRAGGenerator()
    agent_app = build_medgraph_agent(retriever, generator)

    rows = []
    try:
        for idx, item in enumerate(BENCHMARK_QUERIES, start=1):
            print(f"\n[{idx}/{len(BENCHMARK_QUERIES)}] {item['category']}: {item['query']}")

            t0 = time.perf_counter()
            retrieved = retriever.retrieve(
                query=item["query"],
                top_k_papers=args.top_k,
                top_k_entities=6,
                edge_limit=25,
                path_limit=8,
                mode="hybrid",
            )
            rag = generator.generate(retrieved)
            rag_ms = (time.perf_counter() - t0) * 1000.0
            rows.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "query": item["query"],
                    "engine": "graphrag",
                    "latency_ms": round(rag_ms, 1),
                    "steps": 1,
                    "local_relevant": True,
                    "live_pubmed_count": 0,
                    "evidence_strength": rag.get("evidence_strength") or "",
                    "verified_citations": len(rag.get("citations") or []),
                    "unverified_pmids": rag.get("unverified_pmids") or [],
                }
            )
            time.sleep(args.sleep)

            t1 = time.perf_counter()
            agent = run_medgraph_agent(
                agent_app=agent_app,
                query=item["query"],
                mode="hybrid",
                top_k_papers=args.top_k,
                max_steps=args.max_steps,
                allow_live_pubmed=True,
            )
            agent_ms = (time.perf_counter() - t1) * 1000.0
            rows.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "query": item["query"],
                    "engine": "agent",
                    "latency_ms": round(agent_ms, 1),
                    "steps": agent["steps_taken"],
                    "local_relevant": agent["local_relevant"],
                    "live_pubmed_count": agent["live_pubmed_count"],
                    "evidence_strength": agent["evidence_strength"],
                    "verified_citations": len(agent["citations"]),
                    "unverified_pmids": agent["unverified_pmids"],
                }
            )
            if idx < len(BENCHMARK_QUERIES) and args.sleep > 0:
                time.sleep(args.sleep)

        md = render_md(rows)
        JSON_OUT.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        MD_OUT.write_text(md, encoding="utf-8")
        print("\n" + md)
        print(f"Saved {JSON_OUT} and {MD_OUT}")
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
