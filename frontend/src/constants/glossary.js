export const GLOSSARY_CATEGORIES = [
  "All",
  "Retrieval",
  "Reasoning",
  "Verification",
  "Benchmarks",
];

export const GLOSSARY_TERMS = [
  {
    id: "bm25",
    term: "BM25 (Keyword Search)",
    category: "Retrieval",
    short: "Matches the exact words and medical terms in your question against paper titles and abstracts.",
    detail:
      "BM25 scores papers based on how often your query terms appear and how rare those words are across the corpus. It excels at exact drug names, gene symbols, acronyms, and PMIDs, though it can miss synonyms.",
    example: "Searching for \"M1 macrophages\" directly surfaces papers containing that exact phrase.",
  },
  {
    id: "vector",
    term: "Vector (Semantic Search)",
    category: "Retrieval",
    short: "Finds papers with similar meaning even when they use different wording than your question.",
    detail:
      "Your question and each paper are converted into numerical embeddings that capture meaning. Papers pointing in a similar direction rank higher, helping bridge medical synonyms and phrasing differences.",
    example: "Asking about \"high blood sugar\" can still match papers discussing \"hyperglycemia.\"",
  },
  {
    id: "hybrid",
    term: "Hybrid Search & RRF",
    category: "Retrieval",
    short: "Combines keyword (BM25) and semantic (vector) search into a single merged ranking.",
    detail:
      "Reciprocal Rank Fusion (RRF) merges the ranked lists from BM25 and vector search by rewarding papers that appear high in either—or both—lists without needing their raw scores to share the same scale. This usually produces stronger overall ranking for direct questions.",
    example: "In MedGraph's ablation, hybrid_rrf achieved the highest overall MRR@10 (0.861).",
  },
  {
    id: "graphrag",
    term: "GraphRAG (full_graphrag)",
    category: "Retrieval",
    short: "Extends hybrid search by following connected entities and papers inside the Neo4j knowledge graph.",
    detail:
      "After finding initial seed papers, GraphRAG expands along curated biomedical relationships (such as CAUSES, TREATS, or RISK_FACTOR_FOR) to pull in related evidence that pure text search may miss. This typically improves recall on multi-step questions at the cost of extra latency.",
    example: "In MedGraph's ablation, full_graphrag reached 0.914 Recall@10 and 1.000 Hit@5.",
  },
  {
    id: "top_k",
    term: "Top-K",
    category: "Retrieval",
    short: "The maximum number of top-ranked papers retrieved for a single search or answer.",
    detail:
      "Higher values pull in broader supporting evidence before synthesis, while lower values keep retrieval tighter and faster. The chat composer defaults to 6 papers; retrieval benchmarks evaluate at 10.",
    example: "Recall@10 checks how many expected reference papers appear inside the top 10 results.",
  },
  {
    id: "multi_hop",
    term: "Multi-Hop Reasoning",
    category: "Reasoning",
    short: "Connects two concepts through one or more intermediate stepping stones across multiple papers.",
    detail:
      "Some biomedical questions cannot be answered by a single paper mentioning both terms together. Multi-hop retrieval stitches together linked facts—Paper A links X to Y, and Paper B links Y to Z—to explain the full chain.",
    example: "mh09: M1 macrophages -> CAUSES -> Insulin Resistance -> RISK_FACTOR_FOR -> Metabolic Syndrome.",
  },
  {
    id: "bridge_entity",
    term: "Bridge Entity",
    category: "Reasoning",
    short: "The hidden middle concept that links two ideas together in a multi-hop path.",
    detail:
      "Even when a question leaves out the connecting mechanism, traversing the knowledge graph lets MedGraph recover that intermediate node and pull papers from both sides of the link.",
    example: "In mh09, \"Insulin Resistance\" bridges M1 macrophages (PMID 25092994) and Metabolic Syndrome (PMID 35277073).",
  },
  {
    id: "subgraph",
    term: "Knowledge Graph & Subgraph",
    category: "Reasoning",
    short: "A network of biomedical entities (nodes) connected by typed relationships (edges).",
    detail:
      "Instead of storing only raw text, Neo4j models concepts like diseases, drugs, genes, and biomarkers as nodes with labeled edges backed by source papers. A subgraph is the small slice of that network relevant to your current question.",
    example: "Clicking any node or edge in the Graph & Evidence panel opens its underlying paper or entity drawer.",
  },
  {
    id: "live_pubmed",
    term: "Live PubMed Fallback",
    category: "Reasoning",
    short: "Searches PubMed online automatically when the local graph does not have enough relevant evidence.",
    detail:
      "When the agent grades local retrieval as weak or incomplete, it fetches fresh abstracts from PubMed, extracts temporary entities and relationships, and labels those results clearly so you can distinguish local corpus hits from live literature.",
    example: "An out-of-corpus query triggers live PubMed fetch badges alongside the final answer.",
  },
  {
    id: "agent_trace",
    term: "Agent Trace",
    category: "Reasoning",
    short: "A step-by-step log of the decisions MedGraph made while answering your question.",
    detail:
      "Shows whether the assistant queried the local graph, refined terms, fell back to live PubMed, or ran verification checks before composing its final response.",
    example: "Streamed live during Agent mode before the finished answer card renders.",
  },
  {
    id: "citations_pmid",
    term: "Citations & PMID",
    category: "Verification",
    short: "Links every factual claim back to its exact PubMed paper ID (PMID).",
    detail:
      "A PMID (PubMed Identifier) is a unique number assigned to each indexed biomedical article. MedGraph attaches PMIDs to claims so you can open the source drawer and read the abstract yourself instead of trusting the model blindly.",
    example: "PMID 25092994 and PMID 35277073 back the two edges in the mh09 bridge path.",
  },
  {
    id: "claim_verification",
    term: "Claim Verification",
    category: "Verification",
    short: "Checks each generated statement against the cited abstract text.",
    detail:
      "Individual claims are audited and labeled as entailed (supported by the abstract), contradicted (conflicts with the abstract), or unsupported (not stated in the cited text). Because the same model family currently assists both generation and checking, treat these labels as a helpful check rather than a clinical guarantee.",
    example: "Across the 12-query internal agent audit, 32 of 32 checked claims were labeled entailed.",
  },
  {
    id: "unverified_pmid",
    term: "Unverified PMID",
    category: "Verification",
    short: "A paper ID mentioned in text that does not match any paper actually retrieved for that turn.",
    detail:
      "Language models can occasionally invent or mistype citation numbers. MedGraph cross-checks every cited PMID against the retrieved evidence pool and flags any mismatch explicitly.",
    example: "A healthy grounded run reports zero unverified PMIDs.",
  },
  {
    id: "polarity_conflict",
    term: "Polarity & Conflict Notes",
    category: "Verification",
    short: "Highlights when different studies disagree or report opposite effects.",
    detail:
      "Medical literature often contains mixed evidence—one paper may find a protective link while another finds no effect or increased risk. Conflict notes surface those disagreements instead of flattening them into one statement.",
    example: "Flagged whenever retrieved edges carry opposing relationship directions or caveats.",
  },
  {
    id: "abstention",
    term: "Abstention (Gap Detection)",
    category: "Verification",
    short: "Explicitly says when evidence is missing instead of guessing an answer.",
    detail:
      "When neither the local corpus nor allowed external search supports a question (for example, in offline mode on an out-of-corpus query), MedGraph declines to fabricate a medical conclusion.",
    example: "Offline abstention rate was 1.000 (4/4) on out-of-corpus test queries.",
  },
  {
    id: "recall_hit",
    term: "Recall@10 & Hit@5",
    category: "Benchmarks",
    short: "Measures whether the search actually found the relevant papers near the top.",
    detail:
      "Recall@10 is the fraction of all expected reference papers that appear in the top 10 results. Hit@5 checks whether at least one relevant paper shows up in the top 5 results.",
    example: "full_graphrag scored 0.914 Recall@10 and 1.000 Hit@5 across 32 in-corpus queries.",
  },
  {
    id: "mrr_ndcg",
    term: "MRR@10 & nDCG@10",
    category: "Benchmarks",
    short: "Measures how high up the ranked list the best relevant papers appear.",
    detail:
      "MRR@10 (Mean Reciprocal Rank) rewards placing the first right paper at rank 1 instead of rank 5. nDCG@10 rewards having all relevant papers ordered near the top. Graph expansion can occasionally push a broad hub paper above the single best match, which is why hybrid_rrf scored slightly higher MRR@10 (0.861 vs. 0.808).",
    example: "Compare Recall@10 (completeness) alongside MRR@10 (top-spot precision).",
  },
  {
    id: "p95_latency",
    term: "p95 Latency",
    category: "Benchmarks",
    short: "The speed ceiling that 95% of searches finish faster than.",
    detail:
      "Unlike an average—which can hide slow outliers—p95 shows what the slowest typical queries feel like in practice. Multi-hop graph traversal adds overhead compared with pure BM25 keyword lookup.",
    example: "GraphRAG retrieval p95 was ~1.72 s versus ~2.4 ms for BM25 in the benchmark suite.",
  },
];