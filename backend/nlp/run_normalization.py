import argparse
import json
from collections import Counter
from pathlib import Path
from backend.nlp.entity_normalization import normalize_corpus

INPUT_PATH = Path("data/processed/papers_with_relations.json")
OUTPUT_PATH = Path("data/processed/normalized_graph.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=INPUT_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--fuzzy-threshold", type=float, default=0.92)
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Missing {args.input}. Run Day 4 first.")

    with args.input.open("r", encoding="utf-8") as f:
        papers = json.load(f)

    graph_data = normalize_corpus(papers, fuzzy_threshold=args.fuzzy_threshold)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(graph_data, f, indent=2, ensure_ascii=False)

    stats = graph_data["stats"]
    type_counts = Counter(e["type"] for e in graph_data["entities"])
    rel_counts = Counter(r["relation"] for r in graph_data["relations"])
    top_entities = sorted(
        graph_data["entities"],
        key=lambda e: e["mention_count"],
        reverse=True,
    )[:15]

    print(f"Saved normalized graph to {args.output}")
    print(
        f"Entities: {stats['raw_entity_keys']} raw -> {stats['normalized_entities']} canonical "
        f"({stats['entities_merged']} merged)"
    )
    print(
        f"Relations: {stats['normalized_relations']} kept "
        f"(dropped {stats['dropped_noise_triples']} noise, {stats['dropped_self_loops']} self-loops)"
    )
    print("Entity types:", dict(type_counts))
    print("Relations by type:", dict(rel_counts))
    print("Fuzzy merges sample:", stats["fuzzy_merges"])
    print("Top 15 entities:", [(e["name"], e["type"], e["mention_count"]) for e in top_entities])


if __name__ == "__main__":
    main()
