import argparse
import time
from backend.graph.neo4j_client import neo4j_client
from backend.retrieval.embeddings import GeminiEmbedder


def chunks(items: list[dict], size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def setup_vector_indexes(dimensions: int):
    statements = [
        f"""
        CREATE VECTOR INDEX paper_embedding_idx IF NOT EXISTS
        FOR (p:Paper)
        ON p.embedding
        OPTIONS {{
          indexConfig: {{
            `vector.dimensions`: {dimensions},
            `vector.similarity_function`: 'cosine'
          }}
        }}
        """,
        f"""
        CREATE VECTOR INDEX entity_embedding_idx IF NOT EXISTS
        FOR (e:Entity)
        ON e.embedding
        OPTIONS {{
          indexConfig: {{
            `vector.dimensions`: {dimensions},
            `vector.similarity_function`: 'cosine'
          }}
        }}
        """,
    ]
    for stmt in statements:
        neo4j_client.run_query(stmt)


def index_papers(embedder: GeminiEmbedder, batch_size: int, sleep_s: float, force: bool):
    where_clause = "" if force else "WHERE p.embedding IS NULL"
    rows = neo4j_client.run_query(
        f"""
        MATCH (p:Paper)
        {where_clause}
        RETURN p.pmid AS id, p.title AS title, p.abstract AS abstract
        ORDER BY p.pmid
        """
    )
    if not rows:
        print("Papers: all nodes already embedded.")
        return False

    update_query = """
    UNWIND $rows AS row
    MATCH (p:Paper {pmid: row.id})
    SET p.embedding = row.embedding,
        p.embedding_model = $model,
        p.embedding_dim = $dim
    """
    batches = list(chunks(rows, batch_size))
    for idx, batch in enumerate(batches, start=1):
        texts = [
            f"{(r.get('title') or '').strip()}. {(r.get('abstract') or '').strip()}".strip()
            for r in batch
        ]
        vectors = embedder.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")
        payload = [
            {"id": row["id"], "embedding": vec}
            for row, vec in zip(batch, vectors)
        ]
        neo4j_client.run_query(
            update_query,
            {
                "rows": payload,
                "model": embedder.model_name,
                "dim": embedder.dimensions,
            },
        )
        print(f"Papers batch [{idx}/{len(batches)}]: indexed {len(payload)} nodes")
        if idx < len(batches):
            time.sleep(sleep_s)
    return True


def index_entities(embedder: GeminiEmbedder, batch_size: int, sleep_s: float, force: bool):
    where_clause = "" if force else "WHERE e.embedding IS NULL"
    rows = neo4j_client.run_query(
        f"""
        MATCH (e:Entity)
        {where_clause}
        RETURN e.id AS id, e.name AS name, e.type AS type, e.aliases_text AS aliases_text
        ORDER BY e.id
        """
    )
    if not rows:
        print("Entities: all nodes already embedded.")
        return

    update_query = """
    UNWIND $rows AS row
    MATCH (e:Entity {id: row.id})
    SET e.embedding = row.embedding,
        e.embedding_model = $model,
        e.embedding_dim = $dim
    """
    batches = list(chunks(rows, batch_size))
    for idx, batch in enumerate(batches, start=1):
        texts = [
            f"{r['name']} ({r['type']})"
            + (f". Also known as: {r['aliases_text']}" if r.get("aliases_text") else "")
            for r in batch
        ]
        vectors = embedder.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")
        payload = [
            {"id": row["id"], "embedding": vec}
            for row, vec in zip(batch, vectors)
        ]
        neo4j_client.run_query(
            update_query,
            {
                "rows": payload,
                "model": embedder.model_name,
                "dim": embedder.dimensions,
            },
        )
        print(f"Entities batch [{idx}/{len(batches)}]: indexed {len(payload)} nodes")
        if idx < len(batches):
            time.sleep(sleep_s)


def print_summary():
    paper_stats = neo4j_client.run_query(
        """
        MATCH (p:Paper)
        RETURN count(p) AS total,
               count(p.embedding) AS embedded,
               max(size(p.embedding)) AS dim
        """
    )[0]
    entity_stats = neo4j_client.run_query(
        """
        MATCH (e:Entity)
        RETURN count(e) AS total,
               count(e.embedding) AS embedded,
               max(size(e.embedding)) AS dim
        """
    )[0]
    indexes = neo4j_client.run_query(
        """
        SHOW VECTOR INDEXES
        YIELD name, state, populationPercent
        RETURN name, state, populationPercent
        ORDER BY name
        """
    )
    print(
        f"Papers embedded: {paper_stats['embedded']}/{paper_stats['total']} "
        f"(dim={paper_stats['dim']})"
    )
    print(
        f"Entities embedded: {entity_stats['embedded']}/{entity_stats['total']} "
        f"(dim={entity_stats['dim']})"
    )
    for row in indexes:
        print(
            f"Vector index {row['name']}: state={row['state']} "
            f"({row['populationPercent']}%)"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--sleep", type=float, default=1.0)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--skip-entities", action="store_true")
    args = parser.parse_args()

    if not neo4j_client.verify_connection():
        raise RuntimeError("Could not connect to Neo4j AuraDB.")

    embedder = GeminiEmbedder()
    try:
        setup_vector_indexes(embedder.dimensions)
        did_papers = index_papers(embedder, args.batch_size, args.sleep, args.force)
        if not args.skip_entities:
            if did_papers:
                time.sleep(args.sleep)
            index_entities(embedder, args.batch_size, args.sleep, args.force)
        print_summary()
    finally:
        neo4j_client.close()


if __name__ == "__main__":
    main()
