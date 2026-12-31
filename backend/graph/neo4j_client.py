import os
import time
import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, SessionExpired

load_dotenv()

_RETRYABLE_ERRORS = (ServiceUnavailable, SessionExpired, ConnectionResetError)


class Neo4jClient:
    def __init__(self):
        self.uri = os.getenv("NEO4J_URI")
        self.user = os.getenv("NEO4J_USERNAME", "neo4j")
        self.password = os.getenv("NEO4J_PASSWORD")

        if not self.uri or not self.password:
            raise ValueError("Missing NEO4J_URI or NEO4J_PASSWORD in .env file.")

        self.driver = GraphDatabase.driver(
            self.uri,
            auth=(self.user, self.password),
            max_connection_lifetime=300,
            liveness_check_timeout=60,
            keep_alive=True,
            connection_acquisition_timeout=30,
            max_transaction_retry_time=30,
        )

    def close(self):
        if self.driver:
            self.driver.close()

    def verify_connection(self) -> bool:
        for attempt in range(2):
            try:
                self.driver.verify_connectivity()
                return True
            except _RETRYABLE_ERRORS as e:
                if attempt == 0:
                    time.sleep(0.2)
                    continue
                print(f"Neo4j connection error: {e}")
                return False
            except Exception as e:
                print(f"Neo4j connection error: {e}")
                return False
        return False

    def run_query(self, query: str, parameters: dict | None = None):
        params = parameters or {}
        for attempt in range(2):
            try:
                with self.driver.session() as session:
                    result = session.run(query, params)
                    return [record.data() for record in result]
            except _RETRYABLE_ERRORS:
                if attempt == 0:
                    time.sleep(0.2)
                    continue
                raise


neo4j_client = Neo4jClient()