# ResolveAI — Development Roadmap

**Target Submission**: 25 December 2026

## Schedule

- **Day 1 — 18 Dec**: Foundation, PostgreSQL, pgvector, ticket APIs and tests. ✅ Verified (Docker Compose on `127.0.0.1:5433`, Alembic `20261218_0001`, 9/9 pytest passing, Ruff passing).
- **Day 2 — 20 Dec**: HR/IT RAG and citations (synthetic 6-policy Markdown KB, `all-MiniLM-L6-v2` embeddings, pgvector retrieval, Gemini grounded generation, `POST /api/v1/assistant/ask`). ✅ Verified (24 chunks ingested idempotently, `gemini-3.5-flash-lite` live HR/IT/typo/unanswerable checks passed, 20/20 pytest passing, Ruff passing).
- **Day 3 — 21 Dec / Milestone 4**: Employee database (`employees`, `leave_balances`, `20261225_0003`, idempotent seed for `E101`–`E105`, typed service layer). ✅ Verified (5 employees / 10 balances seeded idempotently, 25/25 pytest passing, Ruff passing).
- **Milestone 5 — 25 Dec**: Official Python `mcp` SDK (`1.30.0`, `FastMCP` stdio server + reusable async `EmployeeMCPClient` + `app.cli.mcp_demo`). ✅ Verified (Docker & host stdio demo, 30/30 pytest passing, Ruff passing).
- **Milestone 6 — 25 Dec**: LangGraph (`1.3.6`) compiled `StateGraph` orchestration routing `policy_rag`, `employee_mcp`, `combined`, `clarification`, and `out_of_scope` into `POST /api/v1/assistant/ask`. ✅ Verified (8/8 live Gemini + MCP queries, 39/39 pytest passing, Ruff passing).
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
