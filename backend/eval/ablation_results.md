# MedGraph Phase 3 Ablation Results

4-way retrieval ablation across **32 in-corpus questions** (`top_k=10`). Query embeddings are computed once and cached so `vector`, `hybrid_rrf`, and `full_graphrag` share identical dense queries. `Total Est. Latency` includes embedding time for vector-based modes.

## Overall Retrieval Ablation

| Mode | n | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@5 | Retrieval (ms) | Total Est. (ms) | p95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` | 32 | 0.830 | 0.883 | 0.790 | 0.776 | 0.938 | 1.3 | 1.3 | 2.4 |
| `vector` | 32 | 0.783 | 0.844 | 0.812 | 0.770 | 0.938 | 120.0 | 651.1 | 940.0 |
| `hybrid_rrf` | 32 | 0.814 | 0.859 | 0.861 | 0.808 | 0.938 | 150.5 | 681.6 | 1141.2 |
| `full_graphrag` | 32 | 0.828 | 0.914 | 0.808 | 0.795 | 1.000 | 636.9 | 1168.0 | 1721.3 |

## Breakdown by Category (`Recall@10` / `MRR@10`)

| Category | n | `bm25` | `vector` | `hybrid_rrf` | `full_graphrag` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `multi_hop` | 12 | 0.708 / 0.656 | 0.604 / 0.736 | 0.646 / 0.769 | 0.771 / 0.714 |
| `relationship` | 10 | 0.975 / 0.933 | 0.975 / 0.867 | 0.975 / 0.950 | 1.000 / 1.000 |
| `single_hop` | 10 | 1.000 / 0.808 | 1.000 / 0.848 | 1.000 / 0.883 | 1.000 / 0.728 |

## Worked Multi-Hop Case Study

- **Query (`mh09`):** What intermediate biological mechanism or factor connects M1 macrophages and Metabolic Syndrome?
- **Expected PMIDs:** 25092994, 35277073
- **Bridge Path:** `M1 macrophages` —[`CAUSES`, PMID 25092994]→ **`Insulin Resistance`** —[`RISK_FACTOR_FOR`, PMID 35277073]→ `Metabolic Syndrome`
- **Recall@10:** `vector`=0.500, `hybrid_rrf`=0.500, `full_graphrag`=1.000
- **`vector` top-5:** 25309549, 25092994, 38988822, 30593678, 24393706
- **`full_graphrag` top-10:** 25092994, 30593678, 35868310, 25309549, 31250219, 38988822, 25573740, 35277073, 33904577, 40205260

## Phase 2 End-to-End Agent & Claim-Verification Check

- Stratified questions tested: **12**
- Claims audited: **32** (`entailed`: 32, `contradicted`: 0, `unsupported`: 0)
- Overall claim-support rate: **1.0**
- Zero-unverified-PMID rate: **1.0**
- Out-of-corpus / gap detection rate: **1.0**
- Live PubMed recovery rate (when enabled): **1.0**
- Offline abstention rate (`allow_live_pubmed=False`): **1.0**
- Avg end-to-end latency: **25814.6 ms**
