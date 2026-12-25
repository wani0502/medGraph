# MedGraph — Biomedical Knowledge Graph & Grounded GraphRAG

MedGraph is a full-stack biomedical research assistant built on 200 PubMed abstracts covering Type 2 Diabetes Mellitus, obesity, and metabolic comorbidities. It combines hybrid retrieval (vector similarity, pure-Python BM25, and Neo4j knowledge-graph traversal fused via Reciprocal Rank Fusion) with strictly cited Gemini generation and an interactive SVG subgraph explorer.

> **Disclaimer:** MedGraph summarizes retrieved PubMed research literature and is not medical advice.

## Architecture

### Offline Ingestion Pipeline
1. **PubMed Scraping:** Fetches 200 open-access/PubMed abstracts (`data/processed/papers_with_relations.json`).
2. **NER & Hybrid Relation Extraction:** Google Colab BioBERT NER (`run_ner.ipynb`) plus structured LLM triple extraction yielding 774 raw triples, normalized to 772 typed biomedical relations and 272 canonical entities.
3. **Graph & Vector Load:** Loaded into Neo4j AuraDB with 750 `:MENTIONS` edges, 772 typed biomedical edges, 768-dimensional L2-normalized `gemini-embedding-001` embeddings, vector indexes, and full-text indexes.

### Online Query Pipeline
1. **Intent-Aware Hybrid Retrieval (`backend/retrieval/`):** Pure-Python `BM25Okapi`, Cypher 25 `SEARCH` vector/full-text queries (with legacy procedure fallback), Reciprocal Rank Fusion (RRF), intent boosting (for example, `TREATS` + `DRUG` edges on drug/treatment questions), hub-edge capping, and deduplicated cross-paper multi-hop path traversal.
2. **Grounded Generation (`backend/rag/`):** `gemini-3.5-flash-lite` structured JSON generation enforcing inline `[PMID: ...]` tags, deterministic PMID validation separating verified vs. unverified citations, polarity/conflict notes (`positive`, `negative`, `uncertain`), and explicit `insufficient` evidence refusal for out-of-corpus questions.
3. **REST API (`backend/main.py`, `backend/api/`):** FastAPI server with Neo4j AuraDB connection checks, lifespan cleanup, and CORS configuration.
4. **Web UI (`frontend/`):** React, Vite, Tailwind CSS v4, and plain CSS design tokens featuring live corpus stats, mode switching (`hybrid`, `vector`, `bm25`), clickable inline PMID chips, an interactive SVG subgraph viewer with polarity styling and filters, and slide-over Paper/Entity detail drawers with Back history.

## Knowledge Graph Corpus Summary

| Metric | Count |
| :--- | ---: |
| PubMed Papers | 200 |
| Canonical Entities | 272 |
| `:MENTIONS` Edges | 750 |
| Typed Biomedical Relations | 772 |

**Entity Types (272):** `DISEASE` (102), `SYMPTOM` (41), `DRUG` (27), `RISK_FACTOR` (25), `PROCEDURE` (23), `GENE` (21), `PROTEIN` (18), `TREATMENT` (15).

## REST API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Service metadata and quick links |
| `GET` | `/health` | Health check with `neo4j_connected` status |
| `GET` | `/api/health` | Alias for `/health` |
| `GET` | `/api/stats` | Paper, entity, relation, and type counts |
| `GET` | `/api/search` | Retrieval-only endpoint (`q`, `mode`, `top_k_papers`) |
| `POST` | `/api/ask` | Full hybrid retrieval + grounded cited answer + subgraph payload |
| `GET` | `/api/entity/{entity_id}` | Entity metadata, aliases, counts, and connected edges |
| `GET` | `/api/paper/{pmid}` | Paper abstract, metadata, and extracted triples |
| `GET` | `/api/graph` | Filtered Neo4j subgraph slice (`entity_type`, `relation`, `limit`) |

## Evaluation

Run the benchmark comparing `bm25`, `vector`, and `hybrid` retrieval (`Recall@5`, `MRR@5`, `Hit@5`, average latency) alongside grounded generation checks:

```bash
python -m backend.eval.run_eval --top-k 5 --with-rag
```

Generated reports are saved to `backend/eval/results.json` and `backend/eval/results.md`. Paste the generated table from `backend/eval/results.md` into this section after running the benchmark.

## Local Setup

### Backend (FastAPI)

```bash
python -m venv venv
source venv/Scripts/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

Configure `.env` in the repository root with:
- `NEO4J_URI`
- `NEO4J_USERNAME`
- `NEO4J_PASSWORD`
- `NEO4J_DATABASE`
- `GEMINI_API_KEY`
- `GEMINI_MODEL=gemini-3.5-flash-lite`
- `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`
- `EMBEDDING_DIM=768`
- `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000`

On Windows, `certifi` is included for TLS certificate verification against Neo4j AuraDB. Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

### Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

Create `frontend/.env` from `frontend/.env.example` if pointing to a remote backend (`VITE_API_BASE_URL`).

**Windows Smart App Control note:** If `vite` / `npm run build` reports `An Application Control policy has blocked this file` for `rolldown-binding.win32-x64-msvc.node`, install Rolldown's matching WebAssembly fallback locally without modifying `package.json`:

```bash
ROLLDOWN_VER=$(node -p "require('./node_modules/rolldown/package.json').version")
npm install --no-save --force "@rolldown/binding-wasm32-wasi@${ROLLDOWN_VER}"
```

## Deployment

### Backend on Render
1. Push the repository to GitHub (`wani0502/medGraph`).
2. Create a new **Blueprint** (reads `render.yaml`) or **Web Service** in Render using Python (`3.14.10`).
3. Set secret environment variables in the Render Dashboard (`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `GEMINI_API_KEY`).
4. After deploying the frontend, set `CORS_ORIGINS` to your live Vercel origin (for example `https://medgraph.vercel.app`, with no trailing slash).

### Frontend on Vercel
1. Import `wani0502/medGraph` into Vercel.
2. Set **Root Directory** to `frontend`.
3. Add environment variable `VITE_API_BASE_URL` pointing to your live Render service URL.
4. `frontend/vercel.json` handles SPA rewrites to `index.html`.

### Operational Notes
- Render free web services spin down after ~15 minutes of inactivity, so the first request after idle periods experiences a cold start.
- Neo4j AuraDB Free instances pause after 3 days with no write queries (read queries do not reset the timer), and paused Free instances are deleted after 30 days. Resume the instance from the Aura Console before demos and keep an on-demand snapshot export.

## Known Limitations & Roadmap

- **Domain scope:** The current 200-paper corpus focuses on Type 2 Diabetes Mellitus, obesity, and related metabolic conditions. Unrelated topics (such as pneumonia) intentionally return `Insufficient evidence`.
- **Relation sparsity:** `CONTRAINDICATED_FOR` currently has 0 edges and `INTERACTS_WITH` has 1 edge in the extracted corpus.
- **Next stage — Agentic MedGraph:** Extend the pipeline with a LangGraph self-reflective loop (`plan` → `retrieve` → `grade_evidence` → `expand` → `synthesize` → `verify`) plus a read-only live PubMed fallback tool triggered when corpus evidence is insufficient.
