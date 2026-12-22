import argparse
import json
import time
from collections import Counter
from pathlib import Path
from backend.nlp.relation_extraction import HybridRelationExtractor

INPUT_PATH = Path("data/processed/papers_with_entities.json")
OUTPUT_PATH = Path("data/processed/papers_with_relations.json")


def save_output(path: Path, data: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    tmp_path.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--sleep", type=float, default=1.5)
    parser.add_argument("--skip-gemini", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--input", type=Path, default=INPUT_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Missing {args.input}. Run Day 3 NER in Colab first.")

    with args.input.open("r", encoding="utf-8") as f:
        papers = json.load(f)

    if args.limit > 0:
        papers = papers[: args.limit]

    existing_by_pmid = {}
    if args.resume and args.output.exists():
        with args.output.open("r", encoding="utf-8") as f:
            for item in json.load(f):
                pmid = str(item.get("pmid", ""))
                if pmid and item.get("relation_status") == "ok":
                    existing_by_pmid[pmid] = item

    extractor = HybridRelationExtractor(use_gemini=not args.skip_gemini)
    processed = []
    rel_counts = Counter()
    method_counts = Counter()
    fallback_count = 0

    for idx, paper in enumerate(papers, start=1):
        pmid = str(paper.get("pmid", ""))
        if pmid in existing_by_pmid:
            entry = existing_by_pmid[pmid]
            relations = entry.get("relations", [])
            status = "cached"
        else:
            relations, status = extractor.extract_from_paper(paper)
            entry = {**paper, "relations": relations, "relation_status": status}
            if status == "fallback_rules":
                fallback_count += 1

        for rel in relations:
            rel_counts[rel["relation"]] += 1
            method_counts[rel["extraction_method"]] += 1

        processed.append(entry)
        print(f"[{idx}/{len(papers)}] PMID {pmid}: {len(relations)} relations ({status})")

        if status != "cached":
            save_output(args.output, processed)
            if not args.skip_gemini and idx < len(papers):
                time.sleep(args.sleep)

    save_output(args.output, processed)
    print(f"Saved {len(processed)} papers to {args.output}")
    print("Relations by type:", dict(rel_counts))
    print("Relations by method:", dict(method_counts))
    if fallback_count:
        print(f"Fallback papers (rerun with --resume later): {fallback_count}")


if __name__ == "__main__":
    main()
