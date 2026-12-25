# MedGraph Evaluation Results

Retrieval benchmark across 12 in-corpus queries (`top_k=5`).

| Mode | Recall@5 | MRR@5 | Hit@5 | Avg Latency (ms) |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 0.879 | 0.757 | 0.917 | 0.6 |
| `vector` | 0.921 | 0.903 | 1.000 | 701.4 |
| `hybrid` | 0.896 | 0.794 | 1.000 | 614.5 |

## Grounded Generation Checks (Hybrid Mode)

- Queries audited: 6
- Zero unverified PMIDs rate: 1.000
- In-corpus key-term presence rate: 1.0
- Polarity/uncertainty flag rate: 1.0
- Out-of-corpus refusal pass rate: 1.0
