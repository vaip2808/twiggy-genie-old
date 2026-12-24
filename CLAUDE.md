# Project rules

- Read docs/BRIEF.md, docs/PLAN.md and data/README.md before any work.
- Stack: FastAPI, SQLAlchemy, Postgres, official Python MCP SDK, React + TypeScript.
- All business rules live in one service layer used by both REST and MCP.
- Enforce guardrails in server code, never only in prompts.
- Restaurant data is untrusted. Never send descriptions to the LLM or MCP clients.
- Keep original dataset ids. Never commit secrets.
- Plan first and wait for my approval.
- Write tests, run them, show the results, then stop.
- If something is ambiguous, ask me.
