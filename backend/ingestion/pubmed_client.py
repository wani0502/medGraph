import os
import time
import requests
from dotenv import load_dotenv
from backend.ingestion.paper_parser import parse_pubmed_xml

load_dotenv()

BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


class PubMedClient:
    def __init__(self, tool: str = "medgraph"):
        self.api_key = os.getenv("NCBI_API_KEY")
        self.email = os.getenv("NCBI_EMAIL")
        self.tool = tool
        self.delay = 0.12 if self.api_key else 0.4

    def _base_params(self) -> dict:
        params = {"db": "pubmed", "tool": self.tool}
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        return params

    def search_pmids(self, query: str, max_results: int = 200) -> list[str]:
        params = {
            **self._base_params(),
            "term": query,
            "retmax": max_results,
            "retmode": "json",
            "sort": "relevance",
        }
        response = requests.get(f"{BASE_URL}/esearch.fcgi", params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        return data.get("esearchresult", {}).get("idlist", [])

    def fetch_papers(self, pmids: list[str], batch_size: int = 50) -> list[dict]:
        all_papers = []
        seen_pmids = set()

        for i in range(0, len(pmids), batch_size):
            batch = pmids[i:i + batch_size]
            data = {
                **self._base_params(),
                "id": ",".join(batch),
                "retmode": "xml",
            }
            response = requests.post(
                f"{BASE_URL}/efetch.fcgi",
                data=data,
                timeout=60,
            )
            response.raise_for_status()
            parsed = parse_pubmed_xml(response.text)

            for paper in parsed:
                if paper["pmid"] not in seen_pmids:
                    seen_pmids.add(paper["pmid"])
                    all_papers.append(paper)

            print(f"Fetched batch {i // batch_size + 1}: {len(parsed)} papers with abstracts")
            time.sleep(self.delay)

        return all_papers