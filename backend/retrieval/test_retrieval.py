from backend.graph.neo4j_client import neo4j_client
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

QUERIES = [
    "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
    "How is obesity linked to insulin resistance and cardiovascular disease?",
    "What role does gut microbiota or short sleep duration play in metabolic risk?",
]


def main():
    retriever = HybridGraphRetriever()
    try:
        for idx, query in enumerate(QUERIES, start=1):
            result = retriever.retrieve(query, top_k_papers=5, top_k_entities=5, edge_limit=15, path_limit=5)
            print(f"\n=== Query {idx}: {query} ===")
            print(
                "Linked entities:",
                [(e["name"], e["type"], e["match_sources"]) for e in result["linked_entities"]],
            )
            print("Top papers (RRF):")
            for p in result["papers"]:
                print(
                    f"  PMID {p['pmid']} | rrf={p['rrf_score']} | "
                    f"sources={p['sources']} | vec_r={p['vector_rank']} | "
                    f"bm25_r={p['bm25_rank']} | graph_hits={p['graph_hits']} | "
                    f"{p['title'][:75]}"
                )
            print(f"Evidence edges: {len(result['evidence_edges'])}")
            for e in result["evidence_edges"][:4]:
                print(
                    f"  {e['source_name']} -[:{e['relation']} | {e['polarity']}]-> "
                    f"{e['target_name']} (PMID {e['pmid']}, conf={e['confidence']})"
                )
            if result["multi_hop_paths"]:
                print(f"Multi-hop paths ({len(result['multi_hop_paths'])}):")
                for path in result["multi_hop_paths"][:3]:
                    tag = "cross-paper" if path["cross_paper"] else "same-paper"
                    print(
                        f"  [{tag}] {path['start_name']} -[{path['rel1']}]-> "
                        f"{path['bridge_name']} -[{path['rel2']}]-> {path['end_name']}"
                    )
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
