import argparse
import json
from pathlib import Path
from backend.graph.graph_builder import GraphBuilder
from backend.graph.neo4j_client import neo4j_client

INPUT_PATH = Path("data/processed/normalized_graph.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=INPUT_PATH)
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Missing {args.input}. Run Day 5 normalization first.")

    if not neo4j_client.verify_connection():
        raise RuntimeError("Could not connect to Neo4j AuraDB. Check .env and instance status.")

    with args.input.open("r", encoding="utf-8") as f:
        graph_data = json.load(f)

    try:
        builder = GraphBuilder(neo4j_client, batch_size=args.batch_size)
        summary = builder.build(graph_data, reset=args.reset)
    finally:
        neo4j_client.close()

    print(f"Papers loaded: {summary['papers']}")
    print(f"Entities loaded: {summary['entities']}")
    print(f"MENTIONS edges: {summary['mentions']}")
    print("Biomedical relations:", summary["relations"])
    print("Top 10 entities:")
    for row in summary["top_entities"]:
        print(
            f"  {row['name']} ({row['type']}): "
            f"{row['mentions']} mentions across {row['papers']} papers"
        )


if __name__ == "__main__":
    main()
