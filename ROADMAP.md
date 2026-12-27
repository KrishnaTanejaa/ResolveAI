# ResolveAI — Development Roadmap

**Target Submission**: 25 December 2026

## Schedule

- **Day 1 — 18 Dec**: Foundation, PostgreSQL, pgvector, ticket APIs and tests. ✅ Verified (Docker Compose on `127.0.0.1:5433`, Alembic `20261218_0001`, 9/9 pytest passing, Ruff passing).
- **Day 2 — 20 Dec**: HR/IT RAG and citations (synthetic 6-policy Markdown KB, `all-MiniLM-L6-v2` embeddings, pgvector retrieval, Gemini grounded generation, `POST /api/v1/assistant/ask`). ✅ Verified (24 chunks ingested idempotently, `gemini-3.5-flash-lite` live HR/IT/typo/unanswerable checks passed, 20/20 pytest passing, Ruff passing).
- **Day 3 — 21 Dec / Milestone 4**: Employee database (`employees`, `leave_balances`, `20261225_0003`, idempotent seed for `E101`–`E105`, typed service layer). ✅ Verified (5 employees / 10 balances seeded idempotently, 25/25 pytest passing, Ruff passing).
- **Milestone 5 — 25 Dec**: Official Python `mcp` SDK (`1.30.0`, `FastMCP` stdio server + reusable async `EmployeeMCPClient` + `app.cli.mcp_demo`). ✅ Verified (Docker & host stdio demo, 30/30 pytest passing, Ruff passing).
- **Milestone 6 — 25 Dec**: LangGraph (`1.3.6`) compiled `StateGraph` orchestration routing `policy_rag`, `employee_mcp`, `combined`, `clarification`, and `out_of_scope` into `POST /api/v1/assistant/ask`. ✅ Verified (8/8 live Gemini + MCP queries, 39/39 pytest passing, Ruff passing).
- **Milestone 7 — 25 Dec**: Layered input guardrails (deterministic + fail-closed semantic classifier) and output PII/credential redaction integrated into LangGraph. ✅ Verified (9/9 live security/RAG/MCP queries, 50/50 pytest passing, Ruff passing).
- **Milestone 8 — 25 Dec**: Minimal HTML/CSS/JS helpdesk frontend at `/` with browser `SpeechRecognition` (STT) and `SpeechSynthesis` (TTS) sharing `POST /api/v1/assistant/ask`. ✅ Verified (all 7 Chrome voice acceptance checks passed, 52/52 pytest passing, Ruff passing).
- **Performance & Resilience — 26 Dec**: Embedding pre-warming (`PREWARM_EMBEDDINGS`), singleton Gemini client reuse + shutdown cleanup, bounded transient retries (`429`/`503`) with deadline, and stage-wise profiling. ✅ Verified (60/60 pytest passing, Ruff passing, preliminary benchmarks: first Policy RAG `17.97 s -> 3.64 s`, Combined `9.42 s -> 4.31 s`).
- **UI/UX Redesign — 26 Dec**: Graphite × Electric Lime enterprise SaaS interface ("Work smarter. Resolve faster.") with collapsible sidebar, welcome cards, safe structured formatting, expandable citations & execution details, `Copy Answer`, and `New Chat`. ✅ Verified (live browser desktop/mobile checks, 60/60 pytest passing, Ruff passing).
- **Milestone 11 — 26 Dec**: HITL MCP `create_ticket` workflow (`ticket_drafts` + `tickets.source_draft_id` unique constraint, Alembic `20261226_0004`, server-side approval binding, transactional idempotency, Graphite × Electric Lime ticket preview UI). ✅ Verified (live API + PostgreSQL double-confirm verification, 67/67 pytest passing, Ruff passing).
- **Pre-Submission Validation — 26 Dec**: Closed `POST /api/v1/tickets` bypass by default (`ENABLE_DIRECT_TICKET_API=false` → `403`), verified MCP-failure approval recovery, passed all 10 live assignment questions + Q10 PostgreSQL verification, restructured `README.md`, and completed repository/secret audit. ✅ Verified (69/69 pytest passing, Ruff passing).
- **Day 4 — 22 Dec**: Security guardrails, PII redaction, voice interface and minimal UI.
- **Day 5 — 23 Dec**: Required ten-question evaluation, regression testing and feature freeze.
- **Day 6 — 24 Dec**: Examination; no development.
- **Day 7 — 25 Dec**: Final verification, documentation, Loom and submission.

## MVP Scope

The MVP must retain:
- HR/IT policy RAG and verifiable source citations
- Agentic framework (LangGraph) + MCP PostgreSQL access for employee-specific questions
- Prompt-injection protection, PII redaction, and out-of-domain refusal
- Voice input and spoken output with identical guardrails
- Essential automated tests and 10-question README evaluation

## Postponed Beyond MVP

- React frontend
- Multi-agent workflows
- Advanced analytics
- PDF ingestion
- Enterprise SSO
- Additional third-party integrations
