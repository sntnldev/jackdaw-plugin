# Cross-Tool AGENTS.md Template (Claude Code · Codex · Cursor)

> Place this file at the repository root as `AGENTS.md`. If your team also uses Claude Code, keep
> `CLAUDE.md` and `AGENTS.md` identical via a one-line CI check so Claude Code, Codex, and Cursor
> never drift apart on repo rules.

## Scope

This file defines repository-level engineering rules for every coding agent working in this repo.
Fast-moving operational context (customer commitments, launch schedules, active incidents, design
history) lives outside Git in shared workspace memory so it stays current across tools.

## Architecture & Service Rules

- **Data ownership:** [Service A] owns [Postgres / auth / billing]; [Service B] owns [search / jobs].
  Never cross storage boundaries directly—go through the service API.
- **Security & isolation:** Every query on tenant-owned tables must explicitly scope by `tenant_id`
  or `user_id` in addition to database policies. Never weaken or skip security tests.
- **Error handling:** Use structured errors from `[core/errors]` and never swallow failed lookups
  by returning empty success responses.

## Verification Gates

Run the relevant gate before reporting work complete:

| Area touched | Required check |
|---|---|
| Frontend / UI | `[pnpm type-check && pnpm test:ui]` + visual check on desktop and mobile |
| API / backend | `[pytest tests/unit]` + auth/isolation tests |
| Schema / migrations | Verify clean upgrade on a fresh database |

## Using Shared Memory Across Tools (MCP)

When the Jackdaw MCP server (`https://mcp.jackdaw.so/mcp/`) is attached to Claude Code, Codex, or
Cursor:

- Call `get_context(query=..., cwd=...)` before changing an unfamiliar module to read why the
  current design exists and what past failures shaped it.
- Use `read_evidence` to inspect the full message, email, or wiki page behind any citation ref.
- Use `query` for exact counts or filtered lists from connected tools (issues, PRs, deals) and
  collections instead of estimating from prose.
- Call `remember` when a human states a durable team preference or decision; call `edit_page` to
  record finished architectural decisions on the owning wiki page.
