from backend.graph.neo4j_client import neo4j_client
from backend.rag.generator import GroundedRAGGenerator
from backend.retrieval.hybrid_retriever import HybridGraphRetriever


def main():
    retriever = HybridGraphRetriever()
    generator = GroundedRAGGenerator()
    query = "Which drugs treat Type 2 Diabetes Mellitus or fractures related to obesity?"
    try:
        retrieved = retriever.retrieve(
            query,
            top_k_papers=6,
            top_k_entities=6,
            edge_limit=20,
            path_limit=6,
        )
        result = generator.generate(retrieved)
        print("Evidence strength:", result["evidence_strength"])
        print("Verified citations:", [c["pmid"] for c in result["citations"]])
        print("Unverified PMIDs:", result["unverified_pmids"])
        print("\nAnswer:\n", result["answer"])
        if result["key_findings"]:
            print("\nKey findings:")
            for item in result["key_findings"]:
                print(f"  - {item}")
        if result["polarity_or_conflict_notes"]:
            print("\nPolarity / conflict notes:")
            for note in result["polarity_or_conflict_notes"]:
                print(f"  - {note}")
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
