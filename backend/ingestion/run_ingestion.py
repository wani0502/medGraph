import json
from pathlib import Path
from backend.ingestion.pubmed_client import PubMedClient

QUERY = '("Type 2 Diabetes"[Title/Abstract] AND "Obesity"[Title/Abstract]) AND hasabstract[text] AND English[Language]'
TARGET_COUNT = 200
OUTPUT_PATH = Path("data/raw/papers.json")


def main():
    client = PubMedClient()

    print(f"Searching PubMed for: {QUERY}")
    pmids = client.search_pmids(QUERY, max_results=TARGET_COUNT + 40)
    print(f"Found {len(pmids)} PMIDs")

    papers = client.fetch_papers(pmids, batch_size=50)[:TARGET_COUNT]

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(papers, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(papers)} unique papers to {OUTPUT_PATH}")
    if papers:
        print(f"Sample title: {papers[0]['title']}")
        print(f"Sample PMID: {papers[0]['pmid']} | DOI: {papers[0]['doi']}")


if __name__ == "__main__":
    main()