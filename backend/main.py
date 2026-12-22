from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from backend.graph.neo4j_client import neo4j_client

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: check DB connection
    if neo4j_client.verify_connection():
        print("Connected to Neo4j AuraDB successfully.")
    else:
        print("Warning: Could not connect to Neo4j AuraDB on startup.")
    yield
    # Shutdown: close driver
    neo4j_client.close()

app = FastAPI(
    title="MedGraph API",
    description="Biomedical Knowledge Graph + GraphRAG Research Assistant",
    version="0.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health_check():
    db_connected = neo4j_client.verify_connection()
    if not db_connected:
        raise HTTPException(status_code=503, detail="Neo4j database is unreachable.")
    return {
        "status": "ok",
        "neo4j": "connected"
    }