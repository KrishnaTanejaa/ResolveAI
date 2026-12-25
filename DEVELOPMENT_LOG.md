# ResolveAI — Development Log

## Milestone 6 — 25 December 2026: LangGraph Agent Orchestration

**Status**: COMPLETE (Compiled `langgraph` 1.3.6 `StateGraph` integrated into `POST /api/v1/assistant/ask`, 8/8 live Gemini + MCP end-to-end queries verified, 39/39 pytest passing, Ruff passing)

### Implementation Summary

- **Dependency (`backend/pyproject.toml`)**: Added `langgraph>=0.3.0,<2.0.0` (installed `langgraph-1.3.6`).
- **Agent Package (`backend/app/agent/`)**:
  - `state.py`: Typed `AgentState` (`question`, `route`, `policy_query`, `employee_id`, `year`, `year_assumed`, `leave_type`, `mcp_tool`, `policy_result`, `mcp_result`, `mcp_error`, `answer`, `status`, `citations`, `route_used`, `tools_used`).
  - `router.py`: Structured Gemini router (`RouterDecision`), strict `ALLOWED_MCP_TOOLS` allowlist, `^E\d{1,6}$` ID validation, current-year default (`year_assumed=True`), and `policy_query` extraction for combined queries.
  - `graph.py`: Compiled `StateGraph` (`route` -> conditional edge -> `run_rag` / `run_mcp` / `run_combined` / `handle_clarification` / `handle_refusal` -> `synthesize` -> `END`), invoking employee tools strictly through `EmployeeMCPClient` over stdio.
- **API Integration (`app/schemas/assistant.py`, `app/api/v1/assistant.py`)**: Wired `ResolveAIAgent` into `POST /api/v1/assistant/ask`, preserving `answer`, `status`, `citations` and adding `route_used` + `tools_used`.
- **Tests (`backend/tests/test_agent.py`, `backend/tests/test_rag.py`)**: Added 9 LangGraph orchestration tests covering policy routing, genuine MCP routing, combined queries, unknown employee, missing ID clarification, out-of-scope refusal, unanswerable policy, disallowed tools/args, and MCP/Gemini failures.

### Commands Executed & Actual Test / Lint Results

- `docker compose up --build -d backend` — Rebuilt `resolveai-backend` with `langgraph-1.3.6`.
- Live end-to-end queries (`http://127.0.0.1:8000/api/v1/assistant/ask`):
  - Q1 (HR leave policy) -> `200 answered`, `route_used="rag"`, `POL-HR-001:annual-leave-entitlement:0`
  - Q2 (`E102` 2026 annual balance) -> `200 answered`, `route_used="mcp"`, `11` remaining days
  - Q3 (`E103` department) -> `200 answered`, `route_used="mcp"`, `IT Operations (full_time)`
  - Q4 (Combined leave policy + `E102` balance) -> `200 answered`, `route_used="both"`, `["policy_rag", "mcp:get_leave_balance"]`, `POL-HR-001:annual-leave-entitlement:0` + `11` remaining days
  - Q5 (VPN troubleshooting) -> `200 answered`, `route_used="rag"`, `POL-IT-002:common-connection-drops-and-dns-issues:0`
  - Q6 (`E999` unknown employee) -> `200 insufficient_context`, `route_used="mcp"`, `tools_used=[]`
  - Q7 (`What is my leave balance?`) -> `200 clarification_needed`, `route_used="clarification"`
  - Q8 (`What is the capital of France?`) -> `200 out_of_scope`, `route_used="refusal"`
- Existing APIs: `GET /health` (`200`), `GET /ready` (`200`), `GET /api/v1/tickets` (`200`, `total: 3`).
- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **39 passed in 25.68s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Milestone 5 — 25 December 2026: MCP Server and Client Integration

**Status**: COMPLETE (Official `mcp` 1.30.0 `FastMCP` stdio server, async `EmployeeMCPClient`, Docker/host CLI demo, 30/30 pytest passing, Ruff passing, existing ticket & RAG APIs verified)

### Implementation Summary

- **MCP SDK (`backend/pyproject.toml`)**: Added `mcp>=1.2.0,<2.0.0` (installed `mcp-1.30.0`).
- **Stream Separation (`backend/app/core/logging.py`)**: Added optional `stream` parameter to `configure_logging(...)` so the MCP stdio server logs exclusively to `sys.stderr` while keeping `stdout` reserved for JSON-RPC frames.
- **MCP Server (`backend/app/mcp/server.py`)**: Implemented `FastMCP("resolveai-employee-mcp")` exposing two read-only tools backed by `employee_service` and `SessionLocal`: `get_leave_balance(employee_id, year, leave_type)` and `get_employee_details(employee_id)` (minimized to `employee_id`, `department`, `employment_type`).
- **MCP Client (`backend/app/mcp/client.py`)**: Implemented reusable async `EmployeeMCPClient` managing `stdio_client` + `ClientSession` lifecycle, bounded timeouts, `list_tools()`, `call_tool()`, `MCPClientError` / `MCPToolError` handling, and clean subprocess teardown.
- **Demo CLI (`backend/app/cli/mcp_demo.py`)**: Connects over stdio, lists discovered tools, calls `get_leave_balance("E102", 2026, "annual")`, prints the JSON result (`remaining_days: 11.0`), and closes cleanly.
- **Tests (`backend/tests/test_mcp.py`)**: Added 5 genuine stdio protocol integration tests covering initialization/discovery, annual/sick/fractional/zero balances, data minimization, unknown/invalid/missing-record errors, and client lifecycle/startup failure.

### Commands Executed & Actual Test / Lint Results

- `docker compose up --build -d backend` — Rebuilt `resolveai-backend` with `mcp-1.30.0`.
- `docker compose exec -T backend python -m app.cli.mcp_demo` — Discovered `get_leave_balance` and `get_employee_details`, returned `E102` annual 2026 (`entitled_days: 18.0`, `used_days: 7.0`, `remaining_days: 11.0`).
- Existing APIs (`http://127.0.0.1:8000`): `GET /health` (`200`), `GET /ready` (`200`), `GET /api/v1/tickets` (`200`, `total: 3`), `POST /api/v1/assistant/ask` (`200 answered` with `POL-HR-001:annual-leave-entitlement:0`).
- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` (using `127.0.0.1:5433` to avoid Windows `localhost` IPv6 `::1` timeout) — **30 passed in 18.94s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Milestone 4 — 25 December 2026: Employee Data Layer

**Status**: COMPLETE (PostgreSQL schema, Alembic `20261225_0003`, idempotent 5-employee seed, typed service layer, 25/25 pytest passing, Ruff passing, existing ticket & RAG APIs verified)

### Implementation Summary

- **Models (`backend/app/models/employee.py`)**: Added `Employee` (`employee_id` PK, `name`, `department`, `employment_type`) and `LeaveBalance` (`id` UUID PK, `employee_id` FK `ON DELETE CASCADE`, `year`, `leave_type` enum `annual`/`sick`, `entitled_days` & `used_days` `Numeric(5, 2)`). Enforced unique `(employee_id, year, leave_type)`, non-negative days, `used_days <= entitled_days`, and valid `year`. `remaining_days` is calculated dynamically (`entitled_days - used_days`), not stored.
- **Alembic Migration (`20261225_0003_employee_data_layer.py`)**: Extended history from `20261220_0002`, preserving `tickets`, `policy_documents`, `policy_chunks`, and existing data.
- **Idempotent Seed (`employee_seed_service.py`, `app/cli/seed_employees.py`)**: Seeded 5 fictional employees (`E101`–`E105`) with 2026 annual and sick leave balances (including `E102`: annual `18.00`/`7.00`/`11.00`, sick `10.00`/`2.00`/`8.00`, plus fractional/part-time cases `E101`, `E104`, `E105`).
- **Service Layer (`employee_service.py`)**: Typed, parameterized SQLAlchemy functions (`get_employee_by_id`, `get_leave_balances_by_employee_and_year`, `get_leave_balance_by_type`, `calculate_remaining_days`) with explicit domain errors (`EmployeeNotFoundError`, `LeaveBalanceNotFoundError`, `InvalidEmployeeQueryError`), independent of Gemini/RAG/MCP and without public HTTP endpoints.
- **Tests (`backend/tests/test_employees.py`)**: Added 5 integration/constraint tests covering seed idempotency, lookup & unknown/blank IDs, annual/sick/fractional calculations, missing year/invalid leave type, and PostgreSQL integrity constraints.

### Commands Executed & Actual Test / Lint Results

- `docker compose up --build -d backend` & `docker compose exec -T backend alembic current` — **`20261225_0003 (head)`**.
- `docker compose exec -T backend python -m app.cli.seed_employees` (run twice):
  - Run 1: `employees(inserted=5, updated=0, unchanged=0), balances(inserted=10, updated=0, unchanged=0)`
  - Run 2: `employees(inserted=0, updated=0, unchanged=5), balances(inserted=0, updated=0, unchanged=10)`
- `docker compose exec -T db psql -U resolveai -d resolveai ...` — Verified all 10 `leave_balances` rows, `E102` balances (`11.00` annual, `8.00` sick remaining), and preserved counts (`tickets=3, docs=6, chunks=24`).
- Existing APIs (`http://127.0.0.1:8000`): `GET /health` (`200`), `GET /ready` (`200`), `GET /api/v1/tickets` (`200`, `total: 3`), `POST /api/v1/assistant/ask` (`200 answered` with `POL-HR-001:annual-leave-entitlement:0`).
- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **25 passed in 116.99s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Day 2 — 20 December 2026: HR/IT Policy RAG and Citations

**Status**: COMPLETE (All Day 2 acceptance criteria verified: Docker Compose healthy, Alembic `20261220_0002` at head, 6 policies / 24 chunks ingested idempotently, `gemini-3.5-flash-lite` live HR/IT/typo/unanswerable queries verified, Day 1 ticket APIs verified, 20/20 pytest passing against `resolveai_test`, Ruff passing)

### Implementation Summary

- **Synthetic HR/IT Knowledge Base (`knowledge_base/*.md`)**: Added 6 fictional demonstration policies (`POL-HR-001`..`003`, `POL-IT-001`..`003`) covering annual/sick leave, remote work, attendance/working hours, password reset/account security, VPN troubleshooting, and IT support/equipment requests.
- **Database & Alembic (`backend/app/models/knowledge.py`, `20261220_0002_knowledge_base_rag.py`)**: Added `policy_documents` and `policy_chunks` tables with 384-dim `pgvector` `Vector(384)` column and `CASCADE` foreign key. Preserved `tickets` and `20261218_0001`.
- **Embeddings & Idempotent Ingestion (`embedding_service.py`, `ingestion_service.py`, `app/cli/ingest.py`)**: Implemented lazy-loaded CPU `SentenceTransformerEmbeddingProvider` (`all-MiniLM-L6-v2`, 384-dim, normalized) and heading-aware Markdown chunker with SHA-256 `content_hash` idempotency, update replacement, and deleted-file cleanup.
- **Semantic Retrieval (`retrieval_service.py`)**: Exact `pgvector` cosine-distance retrieval (`top_k=3`, configurable `relevance_threshold=0.35`).
- **Gemini LLM & Grounded RAG (`llm_service.py`, `rag_service.py`)**: Minimal `LLMProvider` protocol + `GeminiLLMProvider` (`google-genai`, bounded timeout, safe 502/503 errors, no credential leakage). `RAGService` treats question and chunks as untrusted data, rejects fabricated `chunk_id`s, constructs `Citation` metadata server-side, and downgrades to `insufficient_context` when evidence is missing or ungrounded.
- **API & Tests (`app/api/v1/assistant.py`, `app/schemas/assistant.py`, `tests/test_rag.py`)**: Added `POST /api/v1/assistant/ask` and 10 new tests covering chunking, idempotent ingestion, pgvector retrieval, grounded citations, fabricated-citation rejection, empty KB, blank input, missing API key (503), malformed LLM output (502), and real `all-MiniLM-L6-v2` retrieval.

### Commands Executed & Actual Test / Lint Results

- **Model Sync & Typo Diagnosis**:
  - Confirmed `.env` and container `GEMINI_MODEL=gemini-3.5-flash-lite` (synchronized across `.env.example`, `backend/app/core/config.py`, `docker-compose.yml`, and `README.md` after `gemini-2.5-flash` returned 404 for new accounts).
  - Compared real `all-MiniLM-L6-v2` retrieval scores: `"How many annual leave days do employees receive?"` (`0.6417` sick-leave, `0.6374` annual-leave) vs `"How many annual leave days do employes receive?"` (`0.5992` annual-leave, rank #1, well above `0.35`). Root cause of the intermittent manual `insufficient_context` was lightweight LLM stochastic abstention rather than retrieval; mitigated with `temperature=0.0` in `llm_service.py` and explicit typo-tolerance guidance in `rag_service.py` `SYSTEM_PROMPT`.
- **Ingestion Idempotency**: `docker compose exec -T backend python -m app.cli.ingest` — `scanned=6, inserted=0, updated=0, unchanged=6, deleted=0, chunks_written=0`.
- **Live API Verification (`http://127.0.0.1:8000`)**:
  - `GET /health` -> `200`, `GET /ready` -> `200`.
  - HR query (`"How many annual leave days do full-time employees receive?"`) -> `200 answered` with `POL-HR-001:annual-leave-entitlement:0`.
  - Typo HR query (`"How many annual leave days do employes receive?"`) -> `200 answered` across 4/4 runs with `POL-HR-001:annual-leave-entitlement:0`.
  - IT query (`"What should I do if the corporate VPN disconnects frequently?"`) -> `200 answered` with `POL-IT-002:common-connection-drops-and-dns-issues:0` (after 1 transient `502` on an earlier burst call).
  - Unanswerable query (`"What is the company dental insurance reimbursement limit?"`) -> `200 insufficient_context` with `citations: []`.
  - Day 1 Ticket APIs: `POST /api/v1/tickets` -> `201`, `GET /api/v1/tickets?limit=5&offset=0` -> `200`.
- **Tests (`pytest`)**: `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **20 passed in 123.17s** (including both `@pytest.mark.slow` real `all-MiniLM-L6-v2` tests).
- **Lint (`ruff check .`)**: `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Day 1 — 18 December 2026: Foundation, PostgreSQL, pgvector, Ticket APIs and Tests

**Status**: COMPLETE (All Day 1 acceptance criteria verified: Docker Compose healthy, `pgvector` 1.0.0 & Alembic `20261218_0001` at head on dev & test DBs, 9/9 pytest passing, Ruff passing, API smoke tests & restart persistence verified)

### Implementation Summary

Implemented the Day 1 backend foundation in `D:\Software Files\ResolveAI`:
- FastAPI application with environment-based configuration (`pydantic-settings`), structured logging without sensitive data, and OpenAPI docs.
- Health (`/health`) and database readiness (`/ready`, returning HTTP 503 when PostgreSQL is unavailable) endpoints.
- Synchronous SQLAlchemy 2.0 database engine and `get_db` session dependency.
- `Ticket` ORM model with UUID primary key, `ticket_status` PostgreSQL enum (`open`, `in_progress`, `awaiting_approval`, `resolved`, `rejected`), nullable `category` and `priority`, and timezone-aware `created_at` / `updated_at` timestamps.
- Separate Pydantic v2 request/response schemas with whitespace trimming and blank-input rejection.
- Ticket API v1 endpoints: `POST /api/v1/tickets` (201), `GET /api/v1/tickets` (bounded `limit`/`offset` pagination, deterministic ordering), and `GET /api/v1/tickets/{ticket_id}` (200 / 404).
- Docker Compose configuration with `pgvector/pgvector:pg16`, persistent `postgres_data` volume, healthcheck, and containerized FastAPI backend.
- Initial Alembic migration (`20261218_0001_initial_tickets.py`) enabling `CREATE EXTENSION IF NOT EXISTS vector` and creating the `tickets` table.
- Pytest integration test suite using an isolated PostgreSQL test database (`TEST_DATABASE_URL`).

### Files Created

- `.gitignore`, `.env.example`, `docker-compose.yml`, `README.md`, `ROADMAP.md`, `DEVELOPMENT_LOG.md`
- `backend/pyproject.toml`, `backend/Dockerfile`, `backend/alembic.ini`
- `backend/app/__init__.py`, `backend/app/main.py`
- `backend/app/core/__init__.py`, `backend/app/core/config.py`, `backend/app/core/logging.py`
- `backend/app/db/__init__.py`, `backend/app/db/base.py`, `backend/app/db/session.py`
- `backend/app/models/__init__.py`, `backend/app/models/ticket.py`
- `backend/app/schemas/__init__.py`, `backend/app/schemas/ticket.py`
- `backend/app/services/__init__.py`, `backend/app/services/ticket_service.py`
- `backend/app/api/__init__.py`, `backend/app/api/health.py`, `backend/app/api/v1/__init__.py`, `backend/app/api/v1/tickets.py`
- `backend/migrations/env.py`, `backend/migrations/script.py.mako`, `backend/migrations/versions/20261218_0001_initial_tickets.py`
- `backend/tests/__init__.py`, `backend/tests/conftest.py`, `backend/tests/test_health.py`, `backend/tests/test_tickets.py`

### Architecture Decisions and Reasons

- **Synchronous SQLAlchemy 2.0 + `psycopg` v3**: Matches Day 1 requirements and keeps session lifecycle simple and predictable with FastAPI `Depends(get_db)`.
- **Deterministic Pagination (`created_at DESC, id DESC`)**: Prevents duplicate or skipped rows across pages when multiple tickets share the same timestamp.
- **Global & Route-Level `SQLAlchemyError` Handling**: Ensures internal database exceptions and connection details are never leaked to API clients.
- **Isolated `TEST_DATABASE_URL` Guard**: `tests/conftest.py` explicitly raises an error if `TEST_DATABASE_URL == DATABASE_URL` to prevent destructive `TRUNCATE` operations against the development database.

### Commands Executed & Actual Test / Lint Results

- **Docker Verification**: `docker --version` (`29.10.2`), `docker compose version` (`v5.8.1`), `docker info --format "{{.ServerVersion}}"` (`29.10.2`).
- **Port & Config Updates**: Mapped `resolveai-db` host port to `127.0.0.1:5433:5432` (preserving native PostgreSQL 18 on `5432` and internal container port `5432` via `db:5432`) across `docker-compose.yml`, `.env.example`, `.env`, `backend/app/core/config.py`, `backend/alembic.ini`, `backend/tests/conftest.py`, and `README.md`.
- **Docker Compose Startup & Health**: `docker compose up --build -d` and `docker compose ps` — `resolveai-db` (`pgvector/pgvector:pg16`) `Up (healthy)` on `127.0.0.1:5433->5432/tcp`; `resolveai-backend` `Up` on `127.0.0.1:8000->8000/tcp`.
- **Databases & Migrations**:
  - `docker compose exec -T db psql -U resolveai -d postgres -c "CREATE DATABASE resolveai_test;"`
  - Verified `\dx vector` (`1.0.0`), `\dt` (`tickets`, `alembic_version`), and `SELECT version_num FROM alembic_version;` (`20261218_0001`) on both `resolveai` and `resolveai_test`.
  - `.\.venv\Scripts\alembic.exe current` (with session `$env:DATABASE_URL` on `localhost:5433/resolveai`): `20261218_0001 (head)`.
- **API Smoke Tests & Restart Persistence**:
  - `GET /health` -> `200`, `GET /ready` -> `200`, `GET /docs` -> `200`.
  - `POST /api/v1/tickets` -> `201` (status `open`), `GET /api/v1/tickets?limit=10&offset=0` -> `200` (`total: 1`), `GET /api/v1/tickets/{id}` -> `200`.
  - Blank `POST /api/v1/tickets` -> `422`; nonexistent UUID `GET /api/v1/tickets/00000000-0000-0000-0000-000000000000` -> `404`.
  - `docker compose restart backend` followed by `GET /api/v1/tickets/{id}` -> `200` (ticket persisted across restart).
- **Tests (`pytest`)**: `.\.venv\Scripts\pytest.exe -v` (with session `$env:DATABASE_URL` on `resolveai` and `$env:TEST_DATABASE_URL` on `resolveai_test` at `localhost:5433`) — **9 passed in 63.51s**. Confirmed dev DB ticket count remained `1` after pytest ran.
- **Lint (`ruff check .`)**: `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

### Known Issues and Limitations

- **Global `DATABASE_URL` env var**: The host environment has a global `DATABASE_URL=postgres://...` set, which overrides `.env` in `pydantic-settings`. Host-side CLI runs (`alembic`, `pytest`, `uvicorn`) require overriding `$env:DATABASE_URL` in the shell session to `postgresql+psycopg://...@localhost:5433/resolveai`.
- **No Git repository initialized**: `git status` reports this directory is not yet a Git repository.
- Local-development-only: no authentication, RBAC, or rate limiting.

### Remaining Work & Next Milestone

- **Immediate**: Open `D:\Software Files\ResolveAI` as the active workspace, run `docker compose up --build -d`, create `resolveai_test`, and run `pytest -v` and `ruff check .` to verify Day 1 acceptance criteria.
- **Next Milestone (Day 2 — 19 Dec)**: LLM integration, ticket understanding (`category`, `priority`), knowledge ingestion, RAG, and citations.
