from backend.agent.graph import build_medgraph_agent, run_medgraph_agent
from backend.graph.neo4j_client import neo4j_client
from backend.rag.generator import GroundedRAGGenerator
from backend.retrieval.hybrid_retriever import HybridGraphRetriever

QUERIES = [
    "which drug treats pnemonia",
    "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?",
    "Which drugs are contraindicated for Type 2 Diabetes Mellitus?",
]


def main():
    retriever = HybridGraphRetriever()
    generator = GroundedRAGGenerator()
    agent_app = build_medgraph_agent(retriever, generator)
    try:
        for idx, query in enumerate(QUERIES, start=1):
            result = run_medgraph_agent(agent_app, query, max_steps=4, allow_live_pubmed=True)
            print(f"\n=== Agent Test {idx}: {query} ===")
            print("Local relevant:", result["local_relevant"])
            print("Live PubMed used:", result["live_pubmed_used"], f"({result['live_pubmed_count']} papers)")
            print("Strength:", result["evidence_strength"])
            print("Citations:", [c["pmid"] for c in result["citations"]])
            print("Unverified PMIDs:", result["unverified_pmids"])
            print("Trace:")
            for item in result["trace"]:
                print(f"  [{item['node']} step={item['step']}] {item['detail']}")
            print("\nAnswer:\n", result["answer"])
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
