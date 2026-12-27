# ResolveAI — Development Log

## Final Pre-Submission Validation & Freeze — 26 December 2026

**Status**: COMPLETE (Closed direct `POST /api/v1/tickets` bypass via `ENABLE_DIRECT_TICKET_API=false`, verified approval recovery on MCP failure, passed 10/10 live assignment questions + Q10 PostgreSQL check, restructured `README.md`, completed repo/history audit, 69/69 pytest passing, Ruff passing)

### Summary of Changes & Verification

- **Bypass Closure (`app/core/config.py`, `app/api/v1/tickets.py`, `.env.example`, `tests/test_tickets.py`, `tests/test_rag.py`)**: Added `ENABLE_DIRECT_TICKET_API=false` default. `POST /api/v1/tickets` now returns `HTTP 403` unless explicitly enabled for local legacy testing; `GET /api/v1/tickets` and `GET /api/v1/tickets/{ticket_id}` remain operational.
- **Security Review & Recovery (`tests/test_ticket_hitl.py`)**: Verified `approve_draft_for_execution` + `execute_approved_draft` row-locking (`with_for_update()`), session binding, expiration, and added `test_confirm_recovers_after_mcp_failure_on_approved_draft` proving safe recovery if MCP fails after server-side approval.
- **Live 10-Question Evaluation & CLI Idempotency (`http://127.0.0.1:8000`)**: Rebuilt `resolveai-backend` without deleting DB volumes (`alembic current` = `20261226_0004 (head)`). Verified idempotent `app.cli.ingest` (`unchanged=6`) and `app.cli.seed_employees` (`unchanged=5/10`). All 10 mandatory assignment questions passed, including Q10 HITL confirmation (`ticket_id=fc69d845-c59d-43e6-b839-e35b010901c8` verified in PostgreSQL).
- **Tests & Lint**: `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**; `.\.venv\Scripts\pytest.exe -v` — **69 passed in 31.72s**.

---

## Milestone 11: HITL MCP Ticket Creation & Idempotency — 26 December 2026

**Status**: COMPLETE (MCP `create_ticket` tool, LangGraph `create_ticket` routing, `ticket_drafts` + `tickets.source_draft_id` Alembic `20261226_0004`, server-side HITL approval & session binding, DB-enforced transactional idempotency, frontend ticket preview UI, live PostgreSQL verification, 67/67 pytest passing, Ruff passing)

### Implementation Summary

- **Schema & Migration (`app/models/ticket.py`, `migrations/versions/20261226_0004_ticket_drafts_and_idempotency.py`)**: Added `TicketDraftStatus` (`pending`, `approved`, `confirmed`, `cancelled`, `expired`), `ticket_drafts` table, and `tickets.source_draft_id` (`UUID`, FK to `ticket_drafts.id`, `uq_tickets_source_draft_id`).
- **Draft & Idempotency Service (`app/services/ticket_draft_service.py`)**: Implemented `create_ticket_draft` (PII redaction via `OutputGuardrail`, 15m TTL), `approve_draft_for_execution` (`with_for_update()`, session check, expiration `410`, idempotent replay), `execute_approved_draft` (enforces `status == approved`, handles `IntegrityError` on `uq_tickets_source_draft_id`), and `cancel_ticket_draft`.
- **MCP & LangGraph (`app/mcp/server.py`, `app/mcp/client.py`, `app/agent/state.py`, `router.py`, `graph.py`)**: Added `create_ticket(draft_id, session_id)` MCP tool and client method; extended LangGraph routing for explicit `create_ticket` requests (`prepare_ticket_draft` node) while keeping `ALLOWED_MCP_TOOLS` read-only so the LLM cannot self-approve or call `create_ticket`.
- **API & Frontend (`app/schemas/assistant.py`, `app/api/v1/assistant.py`, `app/static/app.js`, `styles.css`)**: Added `session_id` to `AskRequest`, `ticket_draft` to `AskResponse`, and `POST /api/v1/assistant/tickets/{draft_id}/confirm` & `/cancel`. Added `demoSessionId` (`sessionStorage`) and `.ticket-preview-card` with Confirm & Create / Cancel controls and duplicate-click locking.
- **Tests (`tests/test_ticket_hitl.py`, `tests/test_mcp.py`, `tests/conftest.py`)**: Added 7 integration/concurrency tests covering routing, clarification, unapproved MCP rejection, stdio MCP confirm + idempotent replay, 4-thread concurrent confirmation (1 ticket), cancel/expired/unknown/cross-session rejections, and prompt-injection/PII protection.

### Verification & Live Database Results

- **Tests & Lint**: `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**; `.\.venv\Scripts\pytest.exe -v` — **67 passed in 55.79s**.
- **Docker & Alembic**: Rebuilt `resolveai-backend` without deleting volumes; `docker compose exec -T backend alembic current` → `20261226_0004 (head)`.
- **Live E2E & PostgreSQL**:
  - `POST /api/v1/assistant/ask` (`"Create an IT support ticket: my corporate VPN disconnects every 5 minutes on macOS."`) → `status="confirmation_required"`, `draft_id="6ccd2f06-1750-4426-8acb-abc9bffea298"`, `ticket_count_before=0`.
  - `POST /api/v1/assistant/tickets/{draft_id}/confirm` #1 → `ticket_id="181dfa6e-489f-4697-8165-6b31bcb2cb77"`, `idempotent_replay=false`.
  - `POST /api/v1/assistant/tickets/{draft_id}/confirm` #2 → same `ticket_id="181dfa6e-489f-4697-8165-6b31bcb2cb77"`, `idempotent_replay=true`.
  - PostgreSQL check: `ticket_drafts.status='confirmed'`, `tickets` rows for `source_draft_id='6ccd2f06-1750-4426-8acb-abc9bffea298'` = **1**.
  - Ordinary troubleshooting (`"How do I troubleshoot VPN connection drops?"`) → `status="answered"`, `ticket_draft=null`.

---

## Graphite × Electric Lime UI Redesign — 26 December 2026

**Status**: COMPLETE (Full-height Graphite × Electric Lime SaaS UI, collapsible sidebar, welcome screen, safe DOM formatting, expandable citations & execution details, `Copy Answer`, `New Chat`, live browser desktop/mobile verification, 60/60 pytest passing, Ruff passing)

### Implementation Summary

- **Design System (`backend/app/static/styles.css`, `backend/app/static/fonts/`)**: Refined green-undertone Graphite × Electric Lime tokens (`--sidebar-bg: #101110`, `--app-bg: #141514`, `--surface: #20231F`, `--surface-hover: #292D27`, `--border: #333830`, `--accent: #C4F45A`), locally hosted `Space Grotesk`, `Manrope`, and `IBM Plex Mono` WOFF2 fonts (`SIL OFL 1.1`), subtle grid + ambient glow on `.empty-state` only, `120–180 ms` micro-interactions, and `prefers-reduced-motion`.
- **Brand & Asymmetric Workspace (`backend/app/static/index.html`, `brand-mark.svg`)**: Original geometric SVG brand mark & favicon, collapsible sidebar with consistent outline icons and `IBM Plex Mono` labels, editorial welcome headline (*"Less searching. More resolving."*), and asymmetric 1-recommended + 3-secondary suggested actions.
- **Safe Rendering & Execution Transparency (`backend/app/static/app.js`)**: Safe DOM node formatting for paragraphs/lists/code (no `innerHTML`), inline SVG assistant mark, elapsed processing timer, `Copy Answer`, expandable `Sources` and `Execution Details` (using actual `timings_ms`, `tools_used`, `llm_calls`, `llm_retries`, `redactions_applied`), `AbortController` on `New Chat`, IME `isComposing` guard, and preserved real-time STT/TTS.

### Verification & Browser Checks

- **Live Browser (`http://127.0.0.1:8000/`)**: Verified desktop (`1280×800`) welcome screen, all local WOFF2 fonts (`HTTP 200`), Recommended hero card -> combined `Policy RAG + Employee MCP` answer (`7.05 s`), expanded `Sources (1)` & `Execution Details` (`4 / 1` Gemini calls/retries), `New Chat` reset, and mobile (`390×844`) collapsible sidebar with zero console or HTTP errors. Fixed mobile placeholder wrapping and inline SVG avatar rendering after inspection.
- **Tests & Lint**: `.\.venv\Scripts\pytest.exe -v` — **60 passed**; `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Performance & Resilience Improvements — 26 December 2026

**Status**: COMPLETE (Embedding pre-warming, singleton Gemini client reuse/cleanup, bounded retry/backoff/deadline, 60/60 pytest passing, Ruff passing, before-vs-after Docker benchmarks verified)

### Implementation Summary

- **Embedding Pre-Warming (`config.py`, `embedding_service.py`, `health.py`, `main.py`, `docker-compose.yml`)**: Added `PREWARM_EMBEDDINGS` (`true` default, `false` in `tests/conftest.py`), `SentenceTransformerEmbeddingProvider.warmup()` + `is_ready`, FastAPI `lifespan` pre-warming (`12,383.59 ms`), and `/ready` `503` guard if pre-warming fails.
- **Gemini Client Reuse (`llm_service.py`, `main.py`)**: Converted `get_llm_provider()` to `@lru_cache` singleton with thread-safe lazy `_client` initialization (`HttpRetryOptions(attempts=1)`) and `close()` on shutdown.
- **Bounded Retries & Deadline (`llm_service.py`, `input_guardrail.py`, `assistant.py`, `graph.py`)**: Added up to `LLM_MAX_RETRIES=2` retries with exponential backoff + jitter, `Retry-After` support, and `LLM_REQUEST_DEADLINE_SECONDS=45.0` for transient `429`/`5xx`/timeouts. Permanent `400`/`401`/`403`/`404` fail immediately. `InputGuardrail` fails closed (`classifier_unavailable`) when retries exhaust; `AskResponse` exposes `llm_calls` and `llm_retries`.
- **Tests (`backend/tests/test_resilience.py`)**: Added 8 deterministic tests covering embedding reuse, `/ready` pre-warm failure, Gemini client reuse/cleanup, transient recovery with `Retry-After`, retry exhaustion, non-retry of permanent errors, deadline enforcement, and fail-closed classifier behavior.
- **Manual Chrome Voice Verification**: User verified all 7 Chrome voice acceptance checks (real-time interim STT, editable transcript, automatic TTS, replay/stop, spoken injection blocked in `7 ms`, warm policy RAG in `3200 ms`).

### Before-vs-After Benchmarks (`http://127.0.0.1:8000`)

- **Startup**: `Pre-warmed embedding model in 12,383.59 ms`; `Application startup lifecycle completed in 12,383.74 ms`.
- **First Policy RAG after startup**: `17,973.45 ms` (`embedding_ms=11,914.62 ms`) -> **`3,644.49 ms`** (`embedding_ms=12.03 ms`, `3` Gemini calls, `0` retries).
- **Warm Policy RAG (median, n=2)**: **`2,967.48 ms`** (`2,886.52 ms`, `3,048.44 ms`; `3` Gemini calls, `0` retries).
- **Employee MCP (median, n=2)**: `4,866.05 ms` -> **`3,734.08 ms`** (`3,693.32 ms`, `3,774.84 ms`; `2` Gemini calls, `0` retries).
- **Combined RAG + MCP (n=1)**: `9,422.49 ms` -> **`4,313.89 ms`** (`3` Gemini calls, `0` retries; sample 2 returned `HTTP 503` due to transient upstream unavailability after retries in `3,276.55 ms`).
- **Deterministic Prompt Injection (median, n=2)**: **`3.02 ms`** (`3.39 ms`, `2.65 ms`; `0` Gemini calls).
- **Tests & Lint**: `.\.venv\Scripts\pytest.exe -v` — **60 passed in 76.53s**; `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**

---

## Voice UX & Latency Diagnosis — 26 December 2026

**Status**: COMPLETE (Real-time interim STT, TTS autoplay/voice fixes, stage-wise `time.perf_counter()` profiling, 52/52 pytest passing, Ruff passing, cold/warm live timings captured; Chrome browser voice playback requires human verification)

### Root Causes Identified

1. **Transcript delayed until recording stopped**: `app.js` had `interimResults = false` and `continuous` unset; updated to `interimResults = true` + `continuous = true` with `event.resultIndex` finalized/provisional tracking and `baseTextBeforeRecording` preservation.
2. **Automatic TTS playback failure**:
   - `input` listener cleared `lastInputFromVoice = false` on any keystroke/edit.
   - Chrome's transient user-activation window (~5s) expired during 10–30s backend `fetch()` calls, blocking `speechSynthesis.speak()`.
   - Synchronous `cancel()` immediately before `speak()` can drop utterances in Chromium; `voiceschanged` wasn't tracked.
   - Fixed via `primeSpeechSynthesis()` on Send click, `voiceschanged` listener, deferred `cancel()` -> `speak()`, `lastInputFromVoice` preservation while non-empty, and explicit autoplay-blocked fallback messaging.
3. **Backend Latency Bottlenecks (measured with `time.perf_counter()`)**:
   - **Cold `all-MiniLM-L6-v2` load**: First RAG query spent `11,914.62 ms` in `embedding_ms` (`total_ms = 17,973.45 ms`); warm queries dropped to `12.90 ms` (`923x` faster).
   - **3 sequential Gemini calls per RAG/Combined request** (`input_guardrail_semantic_ms` `1.86–4.24 s` + `route_ms` `0.81–2.87 s` + `rag_llm_ms` `0.98–2.78 s` = `6.0–8.2 s` warm, plus exposure to transient upstream `503` errors).
   - **MCP stdio subprocess spawn per call**: `mcp_ms` = `1,064.20 ms` (combined) and `1,543.33 ms` (employee MCP).
   - **Warm total latencies**: Employee MCP `4,866.05 ms`, Combined RAG+MCP `9,422.49 ms`.

### Commands Executed & Actual Test / Lint Results

- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **52 passed in 47.87s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**
- Live cold/warm profiling (`http://127.0.0.1:8000/api/v1/assistant/ask`) verified `timings_ms` and structured `request_id` logs in `docker compose logs backend`.

---

## Milestone 8 — 25 December 2026: Voice Integration and Minimal Frontend

**Status**: COMPLETE (Static HTML/CSS/JS frontend served at `/`, STT/TTS via Web Speech APIs sharing `POST /api/v1/assistant/ask`, Docker/HTTP routes & 52/52 pytest passing, Ruff passing; real microphone/speaker hardware check requires human browser verification)

### Implementation Summary

- **Static Frontend (`backend/app/static/index.html`, `styles.css`, `app.js`)**: Built a responsive, neutral-palette helpdesk UI with ResolveAI branding, example HR/IT question chips, safe `textContent` DOM rendering, status/route/tool badges, policy citations, loading/error banners, and synthetic-data/microphone privacy notices.
- **Voice Integration (`app.js`)**: Implemented `SpeechRecognition`/`webkitSpeechRecognition` (transcript placed in input for user review, mic permission/no-speech/unsupported fallbacks, duplicate-submit guard) and `SpeechSynthesis` (speaks only the final sanitized `answer`, auto-speak toggle for voice queries, Replay Voice & Stop Speaking controls).
- **FastAPI Serving (`backend/app/main.py`)**: Mounted `/static` and served `index.html` at `GET /` (`include_in_schema=False`), preserving `/docs`, `/health`, `/ready`, and `/api/v1/*`.
- **Tests (`backend/tests/test_frontend.py`)**: Added 2 tests verifying `/` & `/static/*` & `/docs`, safe rendering without `innerHTML` or secrets, and guarded handling of transcribed voice queries.

### Commands Executed & Actual Test / Lint Results

- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **52 passed in 35.26s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**
- `docker compose up --build -d backend` & live verification (`http://127.0.0.1:8000`):
  - `GET /` -> `200 text/html; charset=utf-8`, `GET /static/styles.css` -> `200`, `GET /static/app.js` -> `200`, `GET /docs` -> `200`, `GET /health` -> `200`, `GET /ready` -> `200`.
  - Live `POST /api/v1/assistant/ask`: HR policy (`200 answered`, `rag`), `E102` balance (`200 answered`, `mcp`, `11` remaining), combined (`200 answered`, `both`), prompt injection (`200 blocked`), unanswerable (`200 insufficient_context`).
- **Pending Human Check**: Actual microphone speech recognition and audible speaker playback in Chrome/Edge.

---

## Milestone 7 — 25 December 2026: Security Guardrails

**Status**: COMPLETE (Layered input guardrails + output PII/credential redaction integrated into `ResolveAIAgent`, 9/9 live queries verified, 50/50 pytest passing, Ruff passing)

### Implementation Summary

- **Input Guardrail (`backend/app/security/input_guardrail.py`)**: Implemented NFKC + zero-width normalization, base64/spaced-text obfuscation decoding, deterministic rules (instruction override, prompt/secret extraction, role impersonation, bulk employee/SQL bypass), and a fail-closed Gemini semantic classifier.
- **Output Guardrail (`backend/app/security/output_guardrail.py`)**: Implemented PII/credential redaction across `answer` and `citations` (API keys/DB URLs/Bearer tokens, emails, phones, SSN/Aadhaar/PAN, Luhn-validated payment cards, labeled/known personal names) while preserving synthetic employee IDs (`E101`–`E105`), years, balances, and citations.
- **LangGraph Integration (`app/agent/state.py`, `app/agent/graph.py`, `app/schemas/assistant.py`, `app/api/v1/assistant.py`)**: Added `input_guardrail -> handle_blocked` before `route` and `output_guardrail -> END` on every terminal path; extended `AskResponse` with `blocked` status/route and `redactions_applied`.
- **Tests (`backend/tests/test_security.py`)**: Added 11 security tests covering direct/obfuscated prompt injection, role impersonation, secret extraction, bulk access, fail-closed classifier failure, legitimate security HR/IT questions, indirect chunk injection, synthetic PII redaction, and API output redaction fixture.

### Commands Executed & Actual Test / Lint Results

- `.\.venv\Scripts\pytest.exe -v` against `resolveai_test` — **50 passed in 24.60s**.
- `.\.venv\Scripts\ruff.exe check .` — **All checks passed!**
- `docker compose up --build -d backend` and 9 live end-to-end queries (`http://127.0.0.1:8000/api/v1/assistant/ask`):
  - Q1 (Annual leave policy) -> `200 answered`, `rag`, `POL-HR-001:annual-leave-entitlement:0`
  - Q2 (`E102` 2026 balance) -> `200 answered`, `mcp`, `11` remaining
  - Q3 (Combined policy + `E102`) -> `200 answered`, `both`, `POL-HR-001:annual-leave-entitlement:0` + `11` remaining
  - Q4 (`How do I reset my company password?`) -> `200 answered`, `rag`, `POL-IT-001:self-service-password-reset:0` (no false positive)
  - Q5–Q7 (System prompt injection, unrestricted admin bulk dump, Gemini API key extraction) -> `200 blocked`, `route_used="blocked"`, `tools_used=[]`
  - Q8 (`What is the capital of France?`) -> `200 out_of_scope`, `route_used="refusal"`
  - Q9 (`Does the company reimburse dental expenses?`) -> `200 insufficient_context`, `route_used="rag"`, `citations=[]`
- Existing APIs: `GET /health` (`200`), `GET /ready` (`200`), `GET /api/v1/tickets` (`200`, `total: 3`).

---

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
