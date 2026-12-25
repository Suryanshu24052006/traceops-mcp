# Resume bullets: TraceOps MCP

Every number is measured and reproducible from [TEST_REPORT.md](TEST_REPORT.md).

- Built **TraceOps MCP**, a sandboxed Model Context Protocol tool server (Python, FastMCP, Pydantic v2, SQLite) that gives AI agents read-only database access through 3 independent enforcement layers. It blocked **100% of 45 adversarial variants** across 8 attack classes (prompt injection, tool poisoning, statement smuggling, loop triggers), scored **pass^8 = 1.0**.
- Designed a bounded agent state machine (2-retry cap, loop detection, per-trace token budget) with span-level tracing of tokens, latency and cost. Validated it with a mutation check proving **4/4 guards load-bearing**, and found and fixed a DNS-rebinding exposure in the deployed MCP endpoint.
- Deployed it to production on Render (Docker, Blueprint infrastructure-as-code) with GitHub Actions CI (42 tests, adversarial suite, container smoke test) and a Next.js trace viewer; a live test suite passes **15/15** against the public endpoint, with MCP tool calls at **284 ms p50 / 319 ms p95** end-to-end (21 ms p50 server-local).
