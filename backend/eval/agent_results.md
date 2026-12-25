# MedGraph: GraphRAG vs. Agentic MedGraph Comparison

| ID | Category | Engine | Latency (ms) | Steps | Live PubMed | Strength | Verified Citations | Unverified |
| :--- | :--- | :--- | ---: | ---: | :---: | :--- | ---: | ---: |
| `a01` | In-corpus multi-entity | `graphrag` | 6389.8 | 1 | 0 | `strong` | 5 | 0 |
| `a01` | In-corpus multi-entity | `agent` | 21604.2 | 4 | 0 | `strong` | 4 | 0 |
| `a02` | In-corpus uncertainty | `graphrag` | 5264.9 | 1 | 0 | `limited` | 1 | 0 |
| `a02` | In-corpus uncertainty | `agent` | 26148.4 | 4 | 0 | `limited` | 1 | 0 |
| `a03` | Out-of-corpus (typo) | `graphrag` | 6804.1 | 1 | 0 | `insufficient` | 0 | 0 |
| `a03` | Out-of-corpus (typo) | `agent` | 15269.3 | 2 | 5 | `moderate` | 3 | 0 |
| `a04` | Local relation gap | `graphrag` | 7039.3 | 1 | 0 | `insufficient` | 0 | 0 |
| `a04` | Local relation gap | `agent` | 24257.5 | 2 | 5 | `moderate` | 2 | 0 |
