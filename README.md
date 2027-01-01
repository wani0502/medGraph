# MedGraph

**MedGraph** is a full-stack biomedical knowledge graph and agentic GraphRAG research assistant. It combines a curated Neo4j AuraDB literature graph (**200 PubMed papers**, **272 entities**, **772 relations**), hybrid BM25 + dense vector retrieval, live PubMed fallback, claim-level grounding checks, and an encrypted personal health workspace—orchestrated in plain Python without LangChain.

> **Research Tool Disclaimer:** MedGraph is built for traceable biomedical literature exploration and educational research support, not medical diagnosis, treatment, or clinical advice.

---

## Key Features

### Retrieval & Reasoning Engine
- **Four-Mode Retrieval Pipeline:** Switch between **BM25** (exact keyword/medical term matching), **Vector** (dense BioBERT-based semantic embeddings), **Hybrid + RRF** (Reciprocal Rank Fusion merging lexical and semantic rankings), and **full GraphRAG** (`full_graphrag`, expanding seed papers along Neo4j biomedical relationships).
- **Multi-Hop Bridge Discovery:** Connects concepts across separate papers via intermediate bridge entities—even when the linking mechanism is omitted from the prompt.
- **Dual Execution Modes:**
  - **Direct GraphRAG (`POST /api/ask`):** Single-pass retrieval and grounded answer generation.
  - **Streaming Agent Mode:** Multi-step iterative reasoning (`max_steps=4`) that streams live `agent_trace` steps—local graph search, term refinement, optional live PubMed fallback, and verification—before rendering the final answer.
- **Live PubMed Fallback & Caching:** When local corpus coverage is insufficient (toggleable per user via **Allow live PubMed fallback**), the agent queries PubMed live, extracts entities and edges on the fly, and caches results in SQLite (`live_papers`, `live_entities`, `live_edges`, and `live_query_cache` with a 7-day default window). Cached items retain distinct trust-tier labels (`curated` vs. `on_the_fly`) and can backfill from historical assistant turns.

### Grounded Generation & Provenance
- **PMID-Backed Citations:** Attaches PubMed Identifiers (`PMID`) to claims so every answer links back to inspectable paper abstracts.
- **Unverified PMID Flagging:** Cross-checks every PMID referenced in generated text against the retrieved paper pool for that turn and flags mismatches explicitly.
- **Claim-Level Auditing:** Checks generated statements against cited abstracts and classifies them as *entailed*, *contradicted*, or *unsupported*, alongside an `evidence_strength` indicator.
- **Polarity & Conflict Detection:** Runs `annotate_edge_conflicts` across curated Neo4j and live-extracted edges to surface opposing evidence or caveats instead of flattening disagreements.
- **Gap Detection & Abstention:** Declines to fabricate conclusions when neither the local corpus nor permitted live search supports the question.

### Interactive Graph & Evidence Explorer
- **Dual Graph Views:** Renders query-specific subgraphs inline below active answers and inside a toggleable slide-out **Graph & Evidence** inspector (`SubgraphViewer`, `RetrievalDetails`, and `StatsStrip`).
- **Graph Slice Filtering (`GET /api/graph`):** Filters Neo4j relationships (excluding `MENTIONS` links) by `entity_type` and `relation`.
- **Stacked Detail Drawer (`DetailDrawer`):** Click any node, edge, or PMID to open entity or paper details (`/api/entity/{entity_id}` and `/api/paper/{pmid}`) with back-navigation history, aliases, abstracts, mention/paper counts, extracted relations, and conflict notes.

### Personal Health Workspace & Memory
- **Structured Report Parsing:** Accepts **PDF, image, CSV, TXT, and Markdown** uploads up to **10 MB** (validated with magic-byte signatures) and extracts summaries, report types/dates, lab findings, medications, abnormal flags, urgent signs, and suggested doctor questions.
- **Durable Health Profile Facts:** Stores user-scoped facts in SQLite across 9 categories (`condition`, `medication`, `allergy`, `symptom`, `lab_flag`, `vital`, `lifestyle`, `goal`, and `history`) with deduplication.
- **Proactive Routine Check-Ins:** Logs review completions (`checkup_log`) and surfaces follow-up prompts inside the **Routine Check-In** modal, launching follow-up agent queries in one click.
- **Memory-Aware Context Injection:** `build_memory_context` supplies up to 25 saved facts, 3 recent health reports, and up to 6 recent messages from the active chat to personalize responses.
- **Multi-Chat Workspace:** Create, list, rename, switch, hydrate, and delete conversation threads with automatic titles and starter prompts.

### Onboarding, Help & Settings
- **Landing Page (`LandingPage.jsx`):** Includes a hero section featuring the worked `mh09` 2-hop trace, capability highlights, a 3-step workflow, the 4-way retrieval ablation table, a security summary, and the `BrandLogo` component.
- **Modal Authentication (`AuthScreen.jsx`):** Reusable Sign in / Create account dialog with Escape-key and backdrop closing plus inline validation.
- **Plain-English Glossary (`GlossaryGuide.jsx`):** Shared, searchable, category-filtered accordion covering **18 terms** across *Retrieval*, *Reasoning*, *Verification*, and *Benchmarks*, available both in the landing page **Need Help?** section and the in-app **`? Help`** modal.
- **Account Settings (`SettingsPanel.jsx`):** Manage display name, per-browser research defaults (`mode`, `engine`, `topK` from `3–12` defaulting to `6`, `allowLivePubmed`), password updates, JSON data export, memory clearing, and permanent account deletion (guarded by current password and typing `DELETE`).

---

## Knowledge Graph Corpus Snapshot

Current counts from `GET /api/stats`:

- **Scale:** 200 PubMed papers · 272 entities · 772 relations
- **Entity types:** `DISEASE` (102), `SYMPTOM` (41), `DRUG` (27), `RISK_FACTOR` (25), `PROCEDURE` (23), `GENE` (21), `PROTEIN` (18), `TREATMENT` (15)
- **Relation types:** `ASSOCIATED_WITH` (314), `RISK_FACTOR_FOR` (248), `TREATS` (126), `CAUSES` (63), `HAS_SYMPTOM` (20), `INTERACTS_WITH` (1)

---

## Worked Multi-Hop Example (`mh09`)

When a question spans two concepts not linked in a single abstract, Neo4j graph expansion recovers the missing bridge entity:

```text
M1 macrophages --[CAUSES]--> Insulin Resistance --[RISK_FACTOR_FOR]--> Metabolic Syndrome
  (PMID 25092994)                                  (PMID 35277073)
```

- **Bridge Entity:** `Insulin Resistance`
- **Impact on `mh09`:** Recall@10 improved from **`0.500`** to **`1.000`** once graph expansion pulled evidence from both sides of the bridge.

---

## Benchmarks & Evaluation

### 4-Way Retrieval Ablation
Evaluated across **32 in-corpus queries** (`top_k=10`, shared cached query embeddings across dense modes):

| Mode | Recall@10 | MRR@10 | Hit@5 | Avg Latency |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | `0.883` | `0.790` | `0.938` | `1.3 ms` |
| `vector` | `0.844` | `0.812` | `0.938` | `120.0 ms` |
| `hybrid_rrf` | `0.859` | **`0.861`** | `0.938` | `150.5 ms` |
| **`full_graphrag`** | **`0.914`** | `0.808` | **`1.000`** | `636.9 ms` |

- **Graph vs. RRF Trade-off:** `full_graphrag` achieves the highest completeness (`0.914` Recall@10, `1.000` Hit@5, and `+12.5` multi-hop points over RRF), while `hybrid_rrf` retains stronger top-spot ranking precision (`0.861` MRR@10) because graph expansion can occasionally promote broad hub papers.
- **Latency Profile:** Retrieval p95 latency was `~1.72 s` for GraphRAG versus `~2.4 ms` for BM25. End-to-end streaming Agent responses average `~25.8 s`.

### Internal Claim-Verification Check
Across a stratified sample of **12 queries**:
- **Entailed claims:** `32 / 32` audited claims labeled *entailed*
- **Unverified PMIDs:** `0` flagged
- **Offline out-of-corpus abstention:** `4 / 4` (`1.000`)

> **Caveat:** Because this sample is small and the same model family participates in both generation and entailment checking, treat these metrics as an internal regression benchmark rather than a clinical validation.

---

## Security & Multi-Tenant Architecture

- **Password Hashing:** **Argon2id** hashing with dummy-password verification on unknown emails to reduce timing side channels.
- **Session Tokens:** Signed **HS256 JWT** access tokens stored in `HttpOnly`, `SameSite=Lax` cookies (`medgraph_token`).
- **Encryption at Rest:** Sensitive user columns in `data/agent_memory.db`—chat message content and metadata JSON, profile facts, health report summaries and JSON lists, and check-in notes—are encrypted with **Fernet** symmetric encryption (`DATA_ENCRYPTION_KEY`).
- **External LLM Boundary:** Fernet protects stored data **at rest** in SQLite. When generating personalized answers, decrypted memory snippets assembled by `build_memory_context` are included in prompts sent to the Gemini API.
- **Server-Side Tenant Isolation:** Authenticated routes scope reads, writes, exports, deletions, and `POST /api/ask` to `current_user["id"]` from the session cookie rather than trusting client-supplied `session_id` fields, returning `404` for cross-user chat IDs.
- **Frontend Resilience:** React `ErrorBoundary`, request-epoch/ref guards against stale responses across rapid chat or user switches, and a `401` handler that resets workspace state back to the landing page.
- **Neo4j Pool Hardening:** `backend/graph/neo4j_client.py` configures `max_connection_lifetime=300`, `liveness_check_timeout=60`, `keep_alive=True`, `connection_acquisition_timeout=30`, `max_transaction_retry_time=30`, and retry logic for transient `ServiceUnavailable`, `SessionExpired`, and `ConnectionResetError` drops.

---

## Tech Stack & Project Structure

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python, FastAPI, Uvicorn, Pydantic |
| **Graph Database** | Neo4j AuraDB |
| **Retrieval & LLM** | BioBERT dense embeddings, BM25, RRF, Gemini API, PubMed live fetch |
| **Relational & Cache DB** | SQLite (`data/agent_memory.db`) |
| **Auth & Crypto** | Argon2id, PyJWT (HS256), `cryptography` (Fernet) |
| **Frontend** | React, Vite, Tailwind CSS v4 |
| **Testing** | pytest (`tests/test_security.py`) |

```text
medGraph/
├── backend/
│   ├── main.py                       # FastAPI app entrypoint & lifecycle
│   ├── api/
│   │   ├── routes.py                 # /stats, /search, /ask, /entity, /paper, /graph
│   │   └── schemas.py                # Pydantic request/response models
│   ├── auth/
│   │   ├── dependencies.py           # get_current_user cookie/JWT dependency
│   │   ├── routes.py                 # /api/auth/* routes (auth, profile, export, delete)
│   │   ├── security.py               # Argon2id, JWT, cookie helpers, Fernet crypto
│   │   └── store.py                  # SQLite users CRUD, export & cascade delete
│   ├── agent/
│   │   ├── memory.py                 # Encrypted chats, facts, reports, check-ins, live cache
│   │   ├── provenance.py             # Edge conflict & polarity annotation
│   │   └── tools.py                  # Live PubMed cache lookups
│   ├── graph/
│   │   └── neo4j_client.py           # Hardened Neo4j AuraDB driver & retry logic
│   ├── rag/
│   │   └── generator.py              # Grounded answer generation (Gemini API)
│   └── retrieval/
│       └── hybrid_retriever.py       # BM25, vector, RRF & graph expansion
├── frontend/
│   ├── index.html
│   ├── public/
│   │   └── MedGraphLogo.png          # Square app logo & favicon
│   └── src/
│       ├── App.jsx                   # Main workspace, modal router & ErrorBoundary
│       ├── authApi.js                # Auth & account settings API client
│       ├── api/
│       │   └── medgraph.js           # Graph, RAG, agent, memory & report API client
│       ├── constants/
│       │   └── glossary.js           # Shared 18-term plain-English glossary
│       ├── styles/
│       │   └── layout.css            # App shell layout & --mg-* design tokens
│       └── components/
│           ├── AuthScreen.jsx
│           ├── BrandLogo.jsx
│           ├── ChatComposer.jsx
│           ├── ChatSidebar.jsx
│           ├── ChatThread.jsx
│           ├── DetailDrawer.jsx
│           ├── GlossaryGuide.jsx
│           ├── HealthWorkspace.jsx
│           ├── LandingPage.jsx
│           ├── ProactiveCheckin.jsx
│           ├── RetrievalDetails.jsx
│           ├── SettingsPanel.jsx
│           ├── StatsStrip.jsx
│           └── SubgraphViewer.jsx
├── tests/
│   └── test_security.py              # Auth, encryption & tenant isolation tests
├── data/
│   └── agent_memory.db               # Runtime SQLite database (gitignored)
└── .env                              # Backend environment variables (gitignored)
```

---

## API Reference

### Auth & Account (`/api/auth`)
| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/auth/register` | Create user account and set `medgraph_token` cookie |
| `POST` | `/api/auth/login` | Authenticate user and set `medgraph_token` cookie |
| `POST` | `/api/auth/logout` | Clear auth cookie |
| `GET` | `/api/auth/me` | Return current authenticated user |
| `PATCH` | `/api/auth/me` | Update display name (`full_name`) |
| `POST` | `/api/auth/change-password` | Verify current password, update Argon2id hash, refresh cookie |
| `GET` | `/api/auth/me/export` | Export user-scoped SQLite records with decrypted text values as JSON |
| `DELETE` | `/api/auth/me` | Verify password, cascade-delete user data and account, clear cookie |

### Graph & RAG (`/api`)
| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Service and Neo4j connectivity check |
| `GET` | `/api/stats` | Counts of papers, entities, relations, and entity types |
| `GET` | `/api/search` | Search corpus (`q`, `mode`, `top_k_papers`, `top_k_entities`, `edge_limit`, `path_limit`) |
| `POST` | `/api/ask` | Direct GraphRAG answer generation (scoped to `current_user["id"]`) |
| `GET` | `/api/entity/{entity_id}` | Entity dossier and annotated edges (Neo4j or live cache) |
| `GET` | `/api/paper/{pmid}` | Paper metadata, abstract, and extracted relations (Neo4j or live cache) |
| `GET` | `/api/graph` | Filtered Neo4j subgraph slice (`entity_type`, `relation`, `limit`) |

### Agent, Chats, Memory & Reports (`/api/agent`)
- **Chats:** `POST /api/agent/chats`, `GET /api/agent/chats`, `GET /api/agent/chats/{chat_id}`, `PATCH /api/agent/chats/{chat_id}`, `DELETE /api/agent/chats/{chat_id}`
- **Memory & Facts:** `GET /api/agent/memory`, `POST /api/agent/memory/facts`, `DELETE /api/agent/memory/facts/{fact_id}`, `DELETE /api/agent/messages`
- **Reports:** `POST /api/agent/reports`, `DELETE /api/agent/reports/{report_id}`
- **Check-Ins:** `POST /api/agent/checkup`, `POST /api/agent/checkup/complete`
- **Streaming & Clear:** Streaming multi-step agent reasoning and health-memory clear helpers wired from `frontend/src/api/medgraph.js`.

---

## Local Setup & Running

### 1. Create and Activate the Python Virtual Environment
From the project root (`medGraph`):

```bash
python -m venv venv
source venv/Scripts/activate   # Git Bash on Windows
# macOS / Linux: source venv/bin/activate
```

Install the project's Python backend dependencies into `venv`, and install frontend packages inside `frontend/`:

```bash
cd frontend && npm install && cd ..
```

### 2. Configure Environment Variables

**Root `.env` (`medGraph/.env`):**

```env
NEO4J_URI=neo4j+s://your-instance.databases.neo4j.io
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your_neo4j_password
JWT_SECRET=a_random_secret_string_at_least_32_characters_long
DATA_ENCRYPTION_KEY=your_44_char_base64_fernet_key
COOKIE_SECURE=false
MEDGRAPH_DB_PATH=data/agent_memory.db
```

Also configure the Gemini API key variable expected by `backend/rag/generator.py` in the root `.env`.

Generate a valid 44-character **Fernet key** for `DATA_ENCRYPTION_KEY` (arbitrary passwords will fail `Fernet` validation):

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Verify that `.env` loads a valid key without printing it:

```bash
python -c "from dotenv import load_dotenv; import os; from cryptography.fernet import Fernet; load_dotenv(); k = os.getenv('DATA_ENCRYPTION_KEY', '').strip(); print('set:', bool(k), '| len:', len(k)); k and Fernet(k.encode()) and print('valid: True')"
```

**Frontend `.env` (`medGraph/frontend/.env`):**

```env
VITE_API_BASE_URL=[http://127.0.0.1:8000](http://127.0.0.1:8000)
```

> **Host Consistency:** Always open the app on **`http://127.0.0.1:5173`** (matching `http://127.0.0.1:8000`). Mixing `localhost` and `127.0.0.1` causes browsers to treat requests as cross-site and block the `SameSite=Lax` `medgraph_token` cookie.

### 3. Start Backend and Frontend

**Terminal 1 — Backend (from `medGraph/`):**
```bash
source venv/Scripts/activate
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```
*(Uvicorn `--reload` watches Python files, not `.env`—restart it manually after any `.env` edit.)*

**Terminal 2 — Frontend (from `medGraph/frontend/`):**
```bash
npm run dev -- --host 127.0.0.1
```

Open **`http://127.0.0.1:5173`**.

---

## Testing & Verification

Run the security and tenant-isolation test suite with `venv` active:

```bash
python -m pytest tests/test_security.py -v
```

Latest verified run covers **5 passing tests**:
- `test_unauthenticated_endpoints_return_401`
- `test_auth_lifecycle_and_token_validation`
- `test_cross_user_isolation_and_session_id_spoofing`
- `test_field_level_encryption_at_rest_and_legacy_plaintext`
- `test_upload_magic_byte_and_size_validation`

Verify route registration for auth and account management:

```bash
python -c "from backend.auth.routes import router; print('\n'.join(sorted(f'{sorted(r.methods)} {r.path}' for r in router.routes)))"
```

---

## Customization & Operational Notes

- **Brand Logo & Fallback:** `frontend/src/components/BrandLogo.jsx` loads `/MedGraphLogo.png` from `frontend/public/MedGraphLogo.png` across `LandingPage.jsx`, `AuthScreen.jsx`, `ChatSidebar.jsx`, and `ChatThread.jsx`, with an `onError` fallback to the `MG` monogram badge. To swap the image, replace the file in `frontend/public/` and keep the exact filename casing aligned in both `LOGO_SRC` (`BrandLogo.jsx`) and `<link rel="icon" ... />` (`frontend/index.html`).
- **Preserve `DATA_ENCRYPTION_KEY`:** Changing or regenerating `DATA_ENCRYPTION_KEY` after saving chats, facts, or reports makes existing encrypted rows in `data/agent_memory.db` unreadable. Back it up outside the repository.
- **Git Hygiene:** Keep `.env`, `frontend/.env`, `venv/`, and `data/agent_memory.db*` ignored in `.gitignore`.
- **Current CRUD Scope:** Chats support full create/read/rename/delete and accounts support create/read/update/export/delete. Health facts, health reports, and check-ins currently support create/read/delete without inline edit UI. Confirming **Clear health memory** in Settings calls `clear_session_memory()` (default `include_chats=False`), wiping `user_profile_facts`, `health_reports`, and `checkup_log` while keeping `chats` and `messages` intact.
- **Neo4j AuraDB Idle Drops:** Transient `ConnectionResetError(10054)` resets on Windows/AuraDB are typically recovered automatically by the pool liveness settings and retry loop in `backend/graph/neo4j_client.py`; if `/health` stays `503`, verify the AuraDB instance is **Running** (not paused) in the Neo4j console.