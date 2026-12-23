import os
import certifi
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

class Neo4jClient:
    def __init__(self):
        self.uri = os.getenv("NEO4J_URI")
        self.user = os.getenv("NEO4J_USERNAME", "neo4j")
        self.password = os.getenv("NEO4J_PASSWORD")

        if not self.uri or not self.password:
            raise ValueError("Missing NEO4J_URI or NEO4J_PASSWORD in .env file.")

        self.driver = GraphDatabase.driver(
            self.uri,
            auth=(self.user, self.password)
        )

    def close(self):
        if self.driver:
            self.driver.close()

    def verify_connection(self) -> bool:
        try:
            self.driver.verify_connectivity()
            return True
        except Exception as e:
            print(f"Neo4j connection error: {e}")
            return False

    def run_query(self, query: str, parameters: dict = None):
        with self.driver.session() as session:
            result = session.run(query, parameters or {})
            return [record.data() for record in result]

# Shared instance
neo4j_client = Neo4jClient()