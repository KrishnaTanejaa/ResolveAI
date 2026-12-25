# ResolveAI — Autonomous HR/IT Helpdesk Agent

ResolveAI is an HR and IT support backend built with FastAPI, PostgreSQL (`pgvector`), `sentence-transformers`, and Google Gemini (`google-genai`).
- **Day 1** established the FastAPI foundation, Docker Compose (`pgvector/pgvector:pg16` on `127.0.0.1:5433`), Alembic migrations, and ticket CRUD APIs.
- **Day 2** adds a synthetic 6-document HR/IT policy knowledge base, heading-aware Markdown chunking, idempotent ingestion with 384-dimensional `all-MiniLM-L6-v2` embeddings, exact pgvector cosine-distance retrieval, and grounded answer generation with server-validated citations via `POST /api/v1/assistant/ask`.

> [!WARNING]
> **Local Development Only**: The application currently has no authentication, RBAC, PII redaction, or full prompt-injection guardrails (scheduled for Day 4 / Dec 22). Do **not** deploy publicly.

## Current Technology Stack (Day 2)

- **Python**: 3.12
- **Web Framework**: FastAPI + Uvicorn
- **Validation & Config**: Pydantic v2 + `pydantic-settings`
- **ORM & Migrations**: SQLAlchemy 2.0 (synchronous sessions) + Alembic + `pgvector`
- **Embeddings**: `sentence-transformers/all-MiniLM-L6-v2` (384-dim, CPU-compatible)
- **LLM**: Google Gen AI Python SDK (`google-genai`)
- **Agent Orchestration**: Official `langgraph` (`1.3.6`) compiled `StateGraph`
- **MCP**: Official Python `mcp` SDK (`1.30.0`, `FastMCP` + `stdio` transport)
- **Database**: PostgreSQL 16 with `pgvector` extension (`psycopg` v3 driver)
- **Testing & Linting**: Pytest, HTTPX, Ruff
- **Containerization**: Docker & Docker Compose

## RAG Architecture & Data Flow

1. **Knowledge Base (`knowledge_base/*.md`)**: Six fictional demonstration HR/IT policy Markdown files (`POL-HR-001`..`003`, `POL-IT-001`..`003`).
2. **Ingestion (`python -m app.cli.ingest`)**: Splits each policy into heading-aware chunks (`900` chars max, `120` chars overlap), computes a SHA-256 `content_hash` for idempotency, embeds chunks with `all-MiniLM-L6-v2` (384-dim, L2-normalized), and stores `PolicyDocument` + `PolicyChunk` rows in PostgreSQL.
3. **Retrieval (`retrieval_service.py`)**: Embeds the user's question with the same lazy-loaded singleton model and queries PostgreSQL using exact `pgvector` cosine distance (`1 - cosine_similarity`), returning up to `RAG_TOP_K` (default `3`) chunks above `RAG_RELEVANCE_THRESHOLD` (default `0.35`).
   > [!NOTE]
   > Cosine similarity scores are **uncalibrated vector-space ranking metrics**, not calibrated confidence probabilities.
4. **Grounded Generation & Citation Validation (`rag_service.py`)**:
   - If no chunks pass the threshold, returns `status: "insufficient_context"` immediately without calling Gemini.
   - Otherwise, sends `<user_question>` and `<policy_context>` (delimited as untrusted data) to Gemini with JSON output instructions.
   - Validates returned `cited_chunk_ids` strictly against the retrieved chunks; fabricated IDs are rejected, and answers without valid citations downgrade to `insufficient_context`. Final `Citation` objects (`document`, `section`, `source`, `chunk_id`) are built server-side.

## Local Setup & Gemini Configuration

1. **Copy environment configuration**:
   ```powershell
   Copy-Item .env.example .env
   ```

2. **Configure Gemini in `.env` (or shell environment)**:
   - Set `GEMINI_API_KEY` to a valid Google AI Studio / Gemini API key.
   - Set `GEMINI_MODEL` to a model supported by your account (default: `gemini-3.5-flash-lite`; `gemini-2.5-flash` may return 404 for newer accounts).
   - Missing `GEMINI_API_KEY` does **not** break `/health`, `/ready`, or `/api/v1/tickets`; `/api/v1/assistant/ask` will return HTTP `503` until configured.

3. **Start PostgreSQL and Backend with Docker Compose**:
   ```powershell
   docker compose up --build -d
   ```
   This starts:
   - `resolveai-db` (`pgvector/pgvector:pg16`) on `127.0.0.1:5433` (internal port `5432`, avoiding conflict with any native PostgreSQL on `5432`)
   - `resolveai-backend` (FastAPI) on `127.0.0.1:8000` (runs `alembic upgrade head` on startup, mounts `./knowledge_base`, and caches HuggingFace weights in the `hf_cache` volume at `/app/.cache/huggingface`)

4. **Local Python Virtual Environment (for running CLI, tests, and lint locally)**:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```

## Model Download & Caching

On the first ingestion or retrieval call, `sentence-transformers/all-MiniLM-L6-v2` (~90 MB) is downloaded from Hugging Face and cached:
- **In Docker**: Persisted in the `hf_cache` volume (`HF_HOME=/app/.cache/huggingface`).
- **Locally**: Cached in your user Hugging Face cache (`~/.cache/huggingface` or `%USERPROFILE%\.cache\huggingface`).

## Database Migration & Ingestion Commands

Run from repository root (Docker):
```powershell
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.cli.ingest
docker compose exec backend python -m app.cli.seed_employees
```

Or locally from `backend/` (with session env vars if a global `DATABASE_URL` is set):
```powershell
$env:DATABASE_URL = "postgresql+psycopg://resolveai:resolveai_dev_password@localhost:5433/resolveai"
alembic upgrade head
python -m app.cli.ingest
python -m app.cli.seed_employees
```

## Example API Requests

- **Ask HR/IT Assistant (`POST /api/v1/assistant/ask`)**:
  ```bash
  curl -X POST http://127.0.0.1:8000/api/v1/assistant/ask \
    -H "Content-Type: application/json" \
    -d '{"question": "How many annual leave days do full-time employees receive?"}'
  ```
  Example answered response:
  ```json
  {
    "answer": "Full-time employees receive 18 paid annual leave days per calendar year, accrued monthly at 1.5 days per month.",
    "status": "answered",
    "citations": [
      {
        "document": "Annual and Sick Leave Policy",
        "section": "Annual Leave Entitlement",
        "source": "knowledge_base/annual_and_sick_leave_policy.md",
        "chunk_id": "POL-HR-001:annual-leave-entitlement:0"
      }
    ]
  }
  ```
  Example insufficient-context response:
  ```json
  {
    "answer": "I do not have enough information in the HR/IT policy knowledge base to answer that question.",
    "status": "insufficient_context",
    "citations": []
  }
  ```

- **Health, Readiness & Tickets (Day 1)**:
  - `GET http://127.0.0.1:8000/health`
  - `GET http://127.0.0.1:8000/ready`
  - `POST http://127.0.0.1:8000/api/v1/tickets`
  - `GET http://127.0.0.1:8000/api/v1/tickets?limit=20&offset=0`
  - `GET http://127.0.0.1:8000/api/v1/tickets/{ticket_id}`
  - OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`

## Test and Lint Commands

1. **Create the isolated test database** (one-time setup on PostgreSQL):
   ```powershell
   docker compose exec -T db psql -U resolveai -d postgres -c "CREATE DATABASE resolveai_test;"
   ```

2. **Set session environment variables** (overrides any conflicting global `DATABASE_URL`):
   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://resolveai:resolveai_dev_password@localhost:5433/resolveai"
   $env:TEST_DATABASE_URL = "postgresql+psycopg://resolveai:resolveai_dev_password@localhost:5433/resolveai_test"
   ```

3. **Run Pytest** (from `backend/`):
   ```powershell
   pytest -v
   ```
   To skip the slow real-model embedding test:
   ```powershell
   pytest -v -m "not slow"
   ```

4. **Run Ruff lint checks** (from `backend/`):
   ```powershell
   ruff check .
   ```

## MCP Architecture (Milestone 5)

ResolveAI uses the official Python `mcp` SDK (`1.30.0`) with **stdio** transport to expose read-only employee data tools without direct SQL access or public HTTP endpoints:

- **Host / Caller** (`app.cli.mcp_demo`, future LangGraph agent): Launches and owns the `EmployeeMCPClient` lifecycle.
- **MCP Client** (`app.mcp.client.EmployeeMCPClient`): Spawns the MCP server subprocess over stdio, initializes the `ClientSession`, discovers tools (`tools/list`), invokes tools (`tools/call`) with bounded timeouts, and tears down the subprocess cleanly.
- **MCP Server** (`app.mcp.server`, `FastMCP("resolveai-employee-mcp")`): Listens on `stdin`/`stdout` for JSON-RPC frames, directs all application logs exclusively to `stderr`, validates arguments, and delegates to `app.services.employee_service`.
- **Available Read-Only Tools**:
  1. `get_leave_balance(employee_id: str, year: int, leave_type: "annual" | "sick")` → returns `employee_id`, `year`, `leave_type`, `entitled_days`, `used_days`, `remaining_days`.
  2. `get_employee_details(employee_id: str)` → returns only `employee_id`, `department`, `employment_type` (no employee names or unnecessary PII).

### MCP Verification Commands

```powershell
# Run the MCP demonstration inside Docker (discovers tools & queries E102 annual 2026)
docker compose exec -T backend python -m app.cli.mcp_demo

# Or run locally from backend/ (use 127.0.0.1 on Windows to avoid IPv6 ::1 lookup delay)
$env:DATABASE_URL = "postgresql+psycopg://resolveai:resolveai_dev_password@127.0.0.1:5433/resolveai"
python -m app.cli.mcp_demo
```

## LangGraph Agent Architecture (Milestone 6)

`POST /api/v1/assistant/ask` is orchestrated by a compiled `langgraph` `StateGraph` (`app.agent.graph.ResolveAIAgent`) using typed `AgentState`:

- **Nodes**: `route` → conditional edge (`policy_rag` | `employee_mcp` | `combined` | `clarification` | `out_of_scope`) → `run_rag` / `run_mcp` / `run_combined` → `synthesize` → `END` (or `handle_clarification` / `handle_refusal` → `END`).
- **Structured LLM Routing (`app.agent.router`)**: Classifies queries with Gemini JSON output, validates arguments with Pydantic (`RouterDecision`), enforces `ALLOWED_MCP_TOOLS = {"get_leave_balance", "get_employee_details"}`, defaults omitted leave year to the current calendar year (`year_assumed=True`), and extracts `policy_query` for `combined` queries.
- **Response Schema (`AskResponse`)**: Preserves `answer`, `status` (`answered`, `insufficient_context`, `clarification_needed`, `out_of_scope`), and `citations`, and adds non-sensitive execution metadata `route_used` (`rag`, `mcp`, `both`, `clarification`, `refusal`) and `tools_used`.

## Current Limitations (Milestone 6)

- Local-development-only: no authentication, RBAC, PII redaction, or rate limiting.
- Basic router/RAG prompt delimiting and tool allowlisting only; comprehensive prompt-injection protection and voice interface are scheduled for the next milestone.
- Employee & leave balance data is synthetic (`E101`–`E105` for 2026); MCP tools are read-only.
- `tickets.category` and `tickets.priority` remain `null`.
