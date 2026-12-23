from collections import defaultdict
from backend.graph.neo4j_client import Neo4jClient

ALLOWED_ENTITY_TYPES = {
    "DISEASE",
    "SYMPTOM",
    "DRUG",
    "TREATMENT",
    "GENE",
    "PROTEIN",
    "RISK_FACTOR",
    "PROCEDURE",
}

ALLOWED_RELATION_TYPES = {
    "HAS_SYMPTOM",
    "TREATS",
    "RISK_FACTOR_FOR",
    "ASSOCIATED_WITH",
    "CAUSES",
    "CONTRAINDICATED_FOR",
    "INTERACTS_WITH",
}


def _chunks(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class GraphBuilder:
    def __init__(self, client: Neo4jClient, batch_size: int = 200):
        self.client = client
        self.batch_size = batch_size

    def reset_database(self):
        self.client.run_query("MATCH (n) DETACH DELETE n")

    def setup_schema(self):
        statements = [
            "CREATE CONSTRAINT paper_pmid_unique IF NOT EXISTS FOR (p:Paper) REQUIRE p.pmid IS UNIQUE",
            "CREATE CONSTRAINT entity_id_unique IF NOT EXISTS FOR (e:Entity) REQUIRE e.id IS UNIQUE",
            "CREATE INDEX entity_name_idx IF NOT EXISTS FOR (e:Entity) ON (e.name)",
            "CREATE FULLTEXT INDEX entity_fulltext IF NOT EXISTS FOR (e:Entity) ON EACH [e.name, e.aliases_text]",
        ]
        for stmt in statements:
            self.client.run_query(stmt)

    def load_papers(self, papers: list[dict]):
        query = """
        UNWIND $rows AS row
        MERGE (p:Paper {pmid: row.pmid})
        SET p.pmcid = row.pmcid,
            p.doi = row.doi,
            p.title = row.title,
            p.abstract = row.abstract,
            p.authors = row.authors,
            p.publication_date = row.publication_date,
            p.journal = row.journal,
            p.publication_types = row.publication_types,
            p.source_url = row.source_url
        """
        for batch in _chunks(papers, self.batch_size):
            self.client.run_query(query, {"rows": batch})

    def load_entities(self, entities: list[dict]):
        base_query = """
        UNWIND $rows AS row
        MERGE (e:Entity {id: row.id})
        SET e.name = row.name,
            e.type = row.type,
            e.all_types = row.all_types,
            e.aliases = row.aliases,
            e.aliases_text = row.aliases_text,
            e.mention_count = row.mention_count,
            e.paper_count = row.paper_count
        """
        for batch in _chunks(entities, self.batch_size):
            self.client.run_query(base_query, {"rows": batch})

        grouped = defaultdict(list)
        for ent in entities:
            ent_type = ent.get("type", "")
            if ent_type in ALLOWED_ENTITY_TYPES:
                grouped[ent_type].append({"id": ent["id"]})

        for ent_type, rows in grouped.items():
            label_query = f"""
            UNWIND $rows AS row
            MATCH (e:Entity {{id: row.id}})
            SET e:{ent_type}
            """
            for batch in _chunks(rows, self.batch_size):
                self.client.run_query(label_query, {"rows": batch})

    def load_mentions(self, relations: list[dict]):
        pairs = sorted(
            {
                (r["pmid"], eid)
                for r in relations
                for eid in (r["subject_id"], r["object_id"])
            }
        )
        rows = [{"pmid": pmid, "entity_id": eid} for pmid, eid in pairs]
        query = """
        UNWIND $rows AS row
        MATCH (p:Paper {pmid: row.pmid})
        MATCH (e:Entity {id: row.entity_id})
        MERGE (p)-[:MENTIONS]->(e)
        """
        for batch in _chunks(rows, self.batch_size):
            self.client.run_query(query, {"rows": batch})

    def load_relations(self, relations: list[dict]):
        grouped = defaultdict(list)
        for rel in relations:
            rel_type = rel.get("relation", "")
            if rel_type in ALLOWED_RELATION_TYPES:
                grouped[rel_type].append(rel)

        for rel_type, rows in grouped.items():
            query = f"""
            UNWIND $rows AS row
            MATCH (s:Entity {{id: row.subject_id}})
            MATCH (o:Entity {{id: row.object_id}})
            MERGE (s)-[r:{rel_type} {{evidence_id: row.evidence_id}}]->(o)
            SET r.pmid = row.pmid,
                r.sentence_index = row.sentence_index,
                r.evidence_sentence = row.evidence_sentence,
                r.polarity = row.polarity,
                r.confidence = row.confidence,
                r.extraction_method = row.extraction_method,
                r.original_subject = row.original_subject,
                r.original_object = row.original_object
            """
            for batch in _chunks(rows, self.batch_size):
                self.client.run_query(query, {"rows": batch})

    def get_summary(self) -> dict:
        papers = self.client.run_query("MATCH (p:Paper) RETURN count(p) AS count")[0]["count"]
        entities = self.client.run_query("MATCH (e:Entity) RETURN count(e) AS count")[0]["count"]
        mentions = self.client.run_query("MATCH ()-[m:MENTIONS]->() RETURN count(m) AS count")[0]["count"]
        rel_rows = self.client.run_query(
            """
            MATCH (:Entity)-[r]->(:Entity)
            RETURN type(r) AS relation, count(r) AS count
            ORDER BY count DESC
            """
        )
        top_rows = self.client.run_query(
            """
            MATCH (e:Entity)
            RETURN e.name AS name, e.type AS type, e.mention_count AS mentions, e.paper_count AS papers
            ORDER BY e.mention_count DESC
            LIMIT 10
            """
        )
        return {
            "papers": papers,
            "entities": entities,
            "mentions": mentions,
            "relations": {row["relation"]: row["count"] for row in rel_rows},
            "top_entities": top_rows,
        }

    def build(self, graph_data: dict, reset: bool = False) -> dict:
        if reset:
            self.reset_database()
        self.setup_schema()
        self.load_papers(graph_data.get("papers", []))
        self.load_entities(graph_data.get("entities", []))
        self.load_mentions(graph_data.get("relations", []))
        self.load_relations(graph_data.get("relations", []))
        return self.get_summary()
