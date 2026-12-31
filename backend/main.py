import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend.api.routes import router as api_router
from backend.agent.routes import router as agent_router
from backend.auth.routes import router as auth_router
from backend.auth.store import init_auth_db
from backend.graph.neo4j_client import neo4j_client

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_auth_db()
    if neo4j_client.verify_connection():
        print("Connected to Neo4j AuraDB successfully.")
    else:
        print("Warning: Could not connect to Neo4j AuraDB on startup.")
    yield
    neo4j_client.close()


app = FastAPI(
    title="MedGraph API",
    description="Biomedical Knowledge Graph + GraphRAG Research Assistant",
    version="0.1.0",
    lifespan=lifespan,
)

raw_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
)
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth_router)
app.include_router(api_router)
app.include_router(agent_router)


@app.get("/")
def root():
    return {
        "service": "MedGraph API",
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
        "stats": "/api/stats",
    }


@app.get("/health")
@app.get("/api/health")
def health_check():
    db_connected = neo4j_client.verify_connection()
    if not db_connected:
        raise HTTPException(status_code=503, detail="Neo4j database is unreachable.")
    return {
        "status": "ok",
        "neo4j_connected": True,
        "neo4j": "connected",
    }