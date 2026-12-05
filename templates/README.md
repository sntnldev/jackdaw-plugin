# Starter templates for small teams running AI agents

These MIT-licensed templates work standalone in any repository and pair cleanly with
[Jackdaw](https://jackdaw.so) when your team wants decisions, customer context, and operational
memory shared across every person and every agent.

| Template | What it is for |
|---|---|
| [`CLAUDE.md`](CLAUDE.md) | A lean team `CLAUDE.md` that keeps durable repo rules in Git and leaves evolving decisions to shared memory |
| [`AGENTS.md`](AGENTS.md) | One cross-tool instruction file shared across Claude Code, Codex, and Cursor |
| [`teammates/support-agent.md`](teammates/support-agent.md) | Job spec and approval boundaries for a Support AI teammate |
| [`teammates/release-manager.md`](teammates/release-manager.md) | Job spec and approval boundaries for a Releases AI teammate |
| [`teammates/research-analyst.md`](teammates/research-analyst.md) | Job spec and approval boundaries for a Research AI teammate |

## Why keep instruction files short?

`CLAUDE.md` and `AGENTS.md` work best for **slow-changing codebase rules** (build commands,
architecture boundaries, testing gates). They break down when teams stuff fast-moving context
into them—customer promises, launch dates, incident follow-ups, and why a decision changed last
Tuesday—because nobody updates four repos' markdown files after a Slack thread.

Keep static repo conventions in Git, and put living team memory behind MCP (`https://mcp.jackdaw.so/mcp/`)
so every coding tool and teammate reads the same current truth with citations.
