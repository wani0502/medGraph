import re
from collections import Counter, defaultdict
from backend.graph.neo4j_client import Neo4jClient, neo4j_client
from backend.retrieval.bm25_index import PureBM25Index, tokenize
from backend.retrieval.embeddings import GeminiEmbedder

LUCENE_ESCAPE_PATTERN = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')

INTENT_PATTERNS = {
    "TREATS": re.compile(r"\b(drug|drugs|treat|treats|treatment|therapy|therapies|medication|medications|pharmacolog\w*|manage|management)\b", re.IGNORECASE),
    "RISK_FACTOR_FOR": re.compile(r"\b(risk|factor|factors|predispos\w*|increase|increases|develop|developing)\b", re.IGNORECASE),
    "CAUSES": re.compile(r"\b(cause|causes|causal|lead|leads|induce|induces|mechanism|mechanisms|trigger)\b", re.IGNORECASE),
    "HAS_SYMPTOM": re.compile(r"\b(symptom|symptoms|sign|signs|manifest\w*|present|presents)\b", re.IGNORECASE),
    "INTERACTS_WITH": re.compile(r"\b(interact|interacts|interaction|interactions|combine|combined)\b", re.IGNORECASE),
    "CONTRAINDICATED_FOR": re.compile(r"\b(contraindicat\w*|avoid|unsafe|adverse)\b", re.IGNORECASE),
}

GENERIC_HUB_IDS = {"obesity", "type_2_diabetes_mellitus"}


def _build_lucene_query(text: str) -> str:
    tokens = tokenize(text)
    if not tokens:
        return ""
    escaped = []
    for token in dict.fromkeys(tokens):
        clean = LUCENE_ESCAPE_PATTERN.sub(r"\\\1", token)
        if clean:
            escaped.append(clean)
    return " OR ".join(escaped[:10])


def _is_syntax_error(exc: Exception) -> bool:
    code = getattr(exc, "code", "") or ""
    if "SyntaxError" in code:
        return True
    msg = str(exc)
    return "SyntaxError" in msg or "Invalid input 'SEARCH'" in msg


def _detect_target_relations(query: str) -> set[str]:
    matched = set()
    for rel_name, pattern in INTENT_PATTERNS.items():
        if pattern.search(query):
            matched.add(rel_name)
    return matched


class HybridGraphRetriever:
    def __init__(
        self,
        client: Neo4jClient | None = None,
        embedder: GeminiEmbedder | None = None,
        rrf_k: int = 60,
    ):
        self.client = client or neo4j_client
        self.embedder = embedder or GeminiEmbedder()
        self.rrf_k = rrf_k
        self._bm25: PureBM25Index | None = None
        self._paper_cache: dict[str, dict] = {}
        self._use_legacy_vector = False
        self._use_legacy_fulltext = False

    def load_bm25_index(self, force_reload: bool = False):
        if self._bm25 is not None and not force_reload:
            return
        rows = self.client.run_query(
            """
            MATCH (p:Paper)
            RETURN p.pmid AS pmid,
                   p.title AS title,
                   p.abstract AS abstract,
                   p.publication_date AS publication_date,
                   p.journal AS journal,
                   p.source_url AS source_url
            ORDER BY p.pmid
            """
        )
        self._paper_cache = {row["pmid"]: row for row in rows}
        self._bm25 = PureBM25Index(rows)

    def vector_search_papers(
        self,
        query_vector: list[float],
        top_k: int = 10,
    ) -> list[dict]:
        search_cypher = """
        MATCH (p:Paper)
        SEARCH p IN (
          VECTOR INDEX paper_embedding_idx FOR $embedding
          LIMIT $top_k
        ) SCORE AS score
        RETURN p.pmid AS pmid,
               p.title AS title,
               p.abstract AS abstract,
               p.publication_date AS publication_date,
               p.journal AS journal,
               p.source_url AS source_url,
               score
        ORDER BY score DESC
        """
        legacy_cypher = """
        CALL db.index.vector.queryNodes('paper_embedding_idx', $top_k, $embedding)
        YIELD node AS p, score
        RETURN p.pmid AS pmid,
               p.title AS title,
               p.abstract AS abstract,
               p.publication_date AS publication_date,
               p.journal AS journal,
               p.source_url AS source_url,
               score
        ORDER BY score DESC
        """
        params = {"embedding": query_vector, "top_k": int(top_k)}
        if self._use_legacy_vector:
            return self.client.run_query(legacy_cypher, params)
        try:
            return self.client.run_query(search_cypher, params)
        except Exception as exc:
            if _is_syntax_error(exc):
                self._use_legacy_vector = True
                return self.client.run_query(legacy_cypher, params)
            raise

    def vector_search_entities(
        self,
        query_vector: list[float],
        top_k: int = 6,
    ) -> list[dict]:
        search_cypher = """
        MATCH (e:Entity)
        SEARCH e IN (
          VECTOR INDEX entity_embedding_idx FOR $embedding
          LIMIT $top_k
        ) SCORE AS score
        RETURN e.id AS id,
               e.name AS name,
               e.type AS type,
               e.mention_count AS mention_count,
               e.paper_count AS paper_count,
               score
        ORDER BY score DESC
        """
        legacy_cypher = """
        CALL db.index.vector.queryNodes('entity_embedding_idx', $top_k, $embedding)
        YIELD node AS e, score
        RETURN e.id AS id,
               e.name AS name,
               e.type AS type,
               e.mention_count AS mention_count,
               e.paper_count AS paper_count,
               score
        ORDER BY score DESC
        """
        params = {"embedding": query_vector, "top_k": int(top_k)}
        if self._use_legacy_vector:
            return self.client.run_query(legacy_cypher, params)
        try:
            return self.client.run_query(search_cypher, params)
        except Exception as exc:
            if _is_syntax_error(exc):
                self._use_legacy_vector = True
                return self.client.run_query(legacy_cypher, params)
            raise

    def fulltext_search_entities(
        self,
        query: str,
        top_k: int = 6,
    ) -> list[dict]:
        lucene_query = _build_lucene_query(query)
        if not lucene_query:
            return []
        search_cypher = """
        MATCH (e:Entity)
        SEARCH e IN (
          FULLTEXT INDEX entity_fulltext FOR $query
          LIMIT $top_k
        ) SCORE AS score
        RETURN e.id AS id,
               e.name AS name,
               e.type AS type,
               e.mention_count AS mention_count,
               e.paper_count AS paper_count,
               score
        ORDER BY score DESC
        """
        legacy_cypher = """
        CALL db.index.fulltext.queryNodes('entity_fulltext', $query)
        YIELD node AS e, score
        RETURN e.id AS id,
               e.name AS name,
               e.type AS type,
               e.mention_count AS mention_count,
               e.paper_count AS paper_count,
               score
        ORDER BY score DESC
        LIMIT $top_k
        """
        params = {"query": lucene_query, "top_k": int(top_k)}
        if self._use_legacy_fulltext:
            return self.client.run_query(legacy_cypher, params)
        try:
            return self.client.run_query(search_cypher, params)
        except Exception as exc:
            if _is_syntax_error(exc):
                self._use_legacy_fulltext = True
                return self.client.run_query(legacy_cypher, params)
            raise

    def link_entities(
        self,
        query: str,
        query_vector: list[float],
        top_k: int = 6,
    ) -> list[dict]:
        ft_hits = self.fulltext_search_entities(query, top_k=top_k)
        vec_hits = self.vector_search_entities(query_vector, top_k=top_k)

        scores: dict[str, float] = defaultdict(float)
        meta: dict[str, dict] = {}
        sources: dict[str, set[str]] = defaultdict(set)

        for rank, item in enumerate(ft_hits, start=1):
            eid = item["id"]
            scores[eid] += 1.0 / (self.rrf_k + rank)
            meta[eid] = item
            sources[eid].add("fulltext")

        for rank, item in enumerate(vec_hits, start=1):
            eid = item["id"]
            scores[eid] += 1.0 / (self.rrf_k + rank)
            meta.setdefault(eid, item)
            sources[eid].add("vector")

        ranked_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)[:top_k]
        linked = []
        for eid in ranked_ids:
            row = meta[eid]
            linked.append(
                {
                    "id": eid,
                    "name": row["name"],
                    "type": row["type"],
                    "mention_count": row.get("mention_count", 0),
                    "paper_count": row.get("paper_count", 0),
                    "rrf_score": round(scores[eid], 5),
                    "match_sources": sorted(sources[eid]),
                }
            )
        return linked

    def _score_edge(
        self,
        edge: dict,
        query_tokens: set[str],
        target_relations: set[str],
        entity_id_set: set[str],
        top_paper_pmids: set[str],
    ) -> float:
        score = float(edge.get("confidence") or 0.0)
        rel = edge.get("relation", "")
        src_id = edge.get("source_id", "")
        tgt_id = edge.get("target_id", "")
        pmid = edge.get("pmid", "")

        if rel in target_relations:
            score += 2.2
        if "TREATS" in target_relations and (
            edge.get("source_type") == "DRUG" or edge.get("target_type") == "DRUG"
        ):
            score += 1.0
        if pmid in top_paper_pmids:
            score += 1.8
        if src_id in entity_id_set and tgt_id in entity_id_set:
            score += 0.9
        elif src_id in entity_id_set or tgt_id in entity_id_set:
            score += 0.4

        edge_tokens = set(
            tokenize(
                f"{edge.get('source_name', '')} {edge.get('target_name', '')} "
                f"{edge.get('evidence_sentence', '')}"
            )
        )
        overlap = len(query_tokens & edge_tokens)
        score += min(overlap, 5) * 0.35

        if {src_id, tgt_id} == GENERIC_HUB_IDS and rel in {"ASSOCIATED_WITH", "RISK_FACTOR_FOR"}:
            if not target_relations or rel not in target_relations:
                score -= 1.0

        return score

    def fetch_graph_evidence(
        self,
        query: str,
        entity_ids: list[str],
        top_paper_pmids: list[str],
        edge_limit: int = 35,
        path_limit: int = 10,
    ) -> tuple[list[dict], list[dict]]:
        if not entity_ids and not top_paper_pmids:
            return [], []

        candidate_limit = max(edge_limit * 8, 200)
        edge_query = """
        MATCH (s:Entity)-[r]->(o:Entity)
        WHERE type(r) <> 'MENTIONS'
          AND (
            s.id IN $entity_ids
            OR o.id IN $entity_ids
            OR r.pmid IN $top_pmids
          )
        RETURN DISTINCT
               r.evidence_id AS evidence_id,
               s.id AS source_id,
               s.name AS source_name,
               s.type AS source_type,
               type(r) AS relation,
               o.id AS target_id,
               o.name AS target_name,
               o.type AS target_type,
               r.pmid AS pmid,
               r.sentence_index AS sentence_index,
               r.evidence_sentence AS evidence_sentence,
               r.polarity AS polarity,
               r.confidence AS confidence,
               r.extraction_method AS extraction_method
        LIMIT $limit
        """
        raw_edges = self.client.run_query(
            edge_query,
            {
                "entity_ids": entity_ids,
                "top_pmids": top_paper_pmids,
                "limit": int(candidate_limit),
            },
        )

        query_tokens = set(tokenize(query))
        target_relations = _detect_target_relations(query)
        entity_id_set = set(entity_ids)
        top_paper_set = set(top_paper_pmids)

        scored_edges = []
        for edge in raw_edges:
            relevance = self._score_edge(
                edge,
                query_tokens,
                target_relations,
                entity_id_set,
                top_paper_set,
            )
            scored_edges.append((relevance, edge))
        scored_edges.sort(key=lambda item: item[0], reverse=True)

        selected_edges = []
        pair_counts = Counter()
        for relevance, edge in scored_edges:
            pair_key = (edge["source_id"], edge["relation"], edge["target_id"])
            cap = 1 if {edge["source_id"], edge["target_id"]} == GENERIC_HUB_IDS else 2
            if pair_counts[pair_key] >= cap:
                continue
            pair_counts[pair_key] += 1
            enriched = {**edge, "relevance_score": round(relevance, 3)}
            selected_edges.append(enriched)
            if len(selected_edges) >= edge_limit:
                break

        paths = []
        if len(entity_ids) >= 2:
            path_query = """
            MATCH (a:Entity)-[r1]->(mid:Entity)-[r2]->(b:Entity)
            WHERE a.id IN $entity_ids
              AND b.id IN $entity_ids
              AND a.id <> b.id
              AND mid.id <> a.id
              AND mid.id <> b.id
              AND type(r1) <> 'MENTIONS'
              AND type(r2) <> 'MENTIONS'
            RETURN a.name AS start_name,
                   type(r1) AS rel1,
                   r1.pmid AS pmid1,
                   r1.polarity AS polarity1,
                   mid.name AS bridge_name,
                   type(r2) AS rel2,
                   r2.pmid AS pmid2,
                   r2.polarity AS polarity2,
                   b.name AS end_name,
                   (r1.pmid <> r2.pmid) AS cross_paper,
                   (coalesce(r1.confidence, 0.0) + coalesce(r2.confidence, 0.0)) AS conf_sum
            ORDER BY cross_paper DESC, conf_sum DESC
            LIMIT $limit
            """
            raw_paths = self.client.run_query(
                path_query,
                {"entity_ids": entity_ids, "limit": int(max(path_limit * 8, 60))},
            )
            grouped_paths: dict[tuple, dict] = {}
            for row in raw_paths:
                key = (
                    row["start_name"],
                    row["rel1"],
                    row["bridge_name"],
                    row["rel2"],
                    row["end_name"],
                )
                pmid_pair = (row["pmid1"], row["pmid2"])
                existing = grouped_paths.get(key)
                if existing is None:
                    grouped_paths[key] = {
                        "start_name": row["start_name"],
                        "rel1": row["rel1"],
                        "pmid1": row["pmid1"],
                        "polarity1": row["polarity1"],
                        "bridge_name": row["bridge_name"],
                        "rel2": row["rel2"],
                        "pmid2": row["pmid2"],
                        "polarity2": row["polarity2"],
                        "end_name": row["end_name"],
                        "cross_paper": bool(row["cross_paper"]),
                        "support_pairs": {pmid_pair},
                    }
                else:
                    existing["support_pairs"].add(pmid_pair)
                    if row["cross_paper"] and not existing["cross_paper"]:
                        existing["cross_paper"] = True
                        existing["pmid1"] = row["pmid1"]
                        existing["pmid2"] = row["pmid2"]

            ranked_paths = sorted(
                grouped_paths.values(),
                key=lambda p: (
                    p["cross_paper"],
                    p["rel1"] in target_relations or p["rel2"] in target_relations,
                    len(p["support_pairs"]),
                ),
                reverse=True,
            )[:path_limit]

            for item in ranked_paths:
                paths.append(
                    {
                        "start_name": item["start_name"],
                        "rel1": item["rel1"],
                        "pmid1": item["pmid1"],
                        "polarity1": item["polarity1"],
                        "bridge_name": item["bridge_name"],
                        "rel2": item["rel2"],
                        "pmid2": item["pmid2"],
                        "polarity2": item["polarity2"],
                        "end_name": item["end_name"],
                        "cross_paper": item["cross_paper"],
                        "supporting_pairs": len(item["support_pairs"]),
                    }
                )
        return selected_edges, paths

    def _fuse_papers(
        self,
        vector_papers: list[dict],
        bm25_papers: list[dict],
        graph_edges: list[dict],
        top_k: int,
    ) -> list[dict]:
        graph_counts = Counter()
        graph_rel = defaultdict(float)
        for edge in graph_edges:
            pmid = edge.get("pmid")
            if not pmid:
                continue
            graph_counts[pmid] += 1
            graph_rel[pmid] += float(edge.get("relevance_score") or edge.get("confidence") or 0.0)

        graph_ranked = sorted(
            graph_counts.keys(),
            key=lambda p: (graph_counts[p], graph_rel[p]),
            reverse=True,
        )

        rrf_scores: dict[str, float] = defaultdict(float)
        paper_meta: dict[str, dict] = {}
        trace: dict[str, dict] = defaultdict(
            lambda: {
                "vector_rank": None,
                "vector_score": None,
                "bm25_rank": None,
                "bm25_score": None,
                "graph_rank": None,
                "graph_hits": 0,
                "sources": [],
            }
        )

        for rank, item in enumerate(vector_papers, start=1):
            pmid = item["pmid"]
            rrf_scores[pmid] += 1.0 / (self.rrf_k + rank)
            paper_meta.setdefault(pmid, item)
            trace[pmid]["vector_rank"] = rank
            trace[pmid]["vector_score"] = round(float(item.get("score") or 0.0), 4)
            trace[pmid]["sources"].append("vector")

        for rank, item in enumerate(bm25_papers, start=1):
            pmid = item["pmid"]
            rrf_scores[pmid] += 1.0 / (self.rrf_k + rank)
            paper_meta.setdefault(pmid, item)
            trace[pmid]["bm25_rank"] = rank
            trace[pmid]["bm25_score"] = round(float(item.get("score") or 0.0), 4)
            trace[pmid]["sources"].append("bm25")

        for rank, pmid in enumerate(graph_ranked[: max(top_k * 2, 12)], start=1):
            if pmid not in self._paper_cache:
                continue
            rrf_scores[pmid] += 1.0 / (self.rrf_k + rank)
            paper_meta.setdefault(pmid, self._paper_cache[pmid])
            trace[pmid]["graph_rank"] = rank
            trace[pmid]["graph_hits"] = graph_counts[pmid]
            trace[pmid]["sources"].append("graph")

        ranked_pmids = sorted(
            rrf_scores.keys(),
            key=lambda p: rrf_scores[p],
            reverse=True,
        )[:top_k]

        fused = []
        for pmid in ranked_pmids:
            base = paper_meta[pmid]
            t = trace[pmid]
            fused.append(
                {
                    "pmid": pmid,
                    "title": base.get("title", ""),
                    "abstract": base.get("abstract", ""),
                    "publication_date": base.get("publication_date", ""),
                    "journal": base.get("journal", ""),
                    "source_url": base.get("source_url", ""),
                    "rrf_score": round(rrf_scores[pmid], 5),
                    "vector_rank": t["vector_rank"],
                    "vector_score": t["vector_score"],
                    "bm25_rank": t["bm25_rank"],
                    "bm25_score": t["bm25_score"],
                    "graph_rank": t["graph_rank"],
                    "graph_hits": t["graph_hits"],
                    "sources": t["sources"],
                }
            )
        return fused

    def _build_subgraph(
        self,
        linked_entities: list[dict],
        edges: list[dict],
    ) -> dict:
        seed_ids = {e["id"] for e in linked_entities}
        nodes_by_id: dict[str, dict] = {}
        for ent in linked_entities:
            nodes_by_id[ent["id"]] = {
                "id": ent["id"],
                "name": ent["name"],
                "type": ent["type"],
                "seed": True,
            }
        clean_edges = []
        for edge in edges:
            src = edge["source_id"]
            tgt = edge["target_id"]
            nodes_by_id.setdefault(
                src,
                {
                    "id": src,
                    "name": edge["source_name"],
                    "type": edge["source_type"],
                    "seed": src in seed_ids,
                },
            )
            nodes_by_id.setdefault(
                tgt,
                {
                    "id": tgt,
                    "name": edge["target_name"],
                    "type": edge["target_type"],
                    "seed": tgt in seed_ids,
                },
            )
            clean_edges.append(
                {
                    "id": edge["evidence_id"],
                    "source": src,
                    "target": tgt,
                    "relation": edge["relation"],
                    "polarity": edge["polarity"],
                    "confidence": edge["confidence"],
                    "pmid": edge["pmid"],
                    "evidence_sentence": edge["evidence_sentence"],
                }
            )
        return {
            "nodes": list(nodes_by_id.values()),
            "edges": clean_edges,
        }

    def retrieve(
        self,
        query: str,
        top_k_papers: int = 8,
        top_k_entities: int = 6,
        edge_limit: int = 35,
        path_limit: int = 10,
        mode: str = "hybrid",
        query_vector: list[float] | None = None,
    ) -> dict:
        valid_modes = {"vector", "bm25", "hybrid_rrf", "hybrid", "full_graphrag"}
        if mode not in valid_modes:
            raise ValueError(f"Unsupported retrieval mode: {mode}")

        use_vector = mode in ("vector", "hybrid_rrf", "hybrid", "full_graphrag")
        use_bm25 = mode in ("bm25", "hybrid_rrf", "hybrid", "full_graphrag")
        use_graph = mode in ("hybrid", "full_graphrag")

        self.load_bm25_index()
        vector_papers = []
        bm25_papers = []
        linked_entities = []
        graph_edges = []
        multi_hop_paths = []

        if use_vector:
            if query_vector is None:
                query_vector = self.embedder.embed_query(query)
            vector_papers = self.vector_search_papers(
                query_vector, top_k=max(top_k_papers * 2, 12)
            )

        if use_bm25:
            bm25_papers = self._bm25.search(query, top_k=max(top_k_papers * 2, 12))

        if use_graph and query_vector is not None:
            linked_entities = self.link_entities(
                query, query_vector, top_k=top_k_entities
            )
            entity_ids = [e["id"] for e in linked_entities]
            top_paper_pmids = list(
                dict.fromkeys(
                    [p["pmid"] for p in vector_papers[:6]]
                    + [p["pmid"] for p in bm25_papers[:6]]
                )
            )
            graph_edges, multi_hop_paths = self.fetch_graph_evidence(
                query=query,
                entity_ids=entity_ids,
                top_paper_pmids=top_paper_pmids,
                edge_limit=edge_limit,
                path_limit=path_limit,
            )

        papers = self._fuse_papers(
            vector_papers, bm25_papers, graph_edges, top_k=top_k_papers
        )
        subgraph = self._build_subgraph(linked_entities, graph_edges)

        return {
            "query": query,
            "mode": mode,
            "linked_entities": linked_entities,
            "papers": papers,
            "evidence_edges": graph_edges,
            "multi_hop_paths": multi_hop_paths,
            "subgraph": subgraph,
        }