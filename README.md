# Jackdaw for Claude Code, Codex and Cursor

Your team's memory, in your coding agent.

[Jackdaw](https://jackdaw.so) is the workspace that turns people and agents into a team, with chat, a
wiki, and one shared memory. This plugin connects Claude Code, Codex and Cursor to your Jackdaw workspace, so
every session starts with what your team already decided.

- **Context on every prompt.** Before your agent answers, Jackdaw looks up what is relevant to the
  prompt (decisions, rules, traps, the state of the work, the people and projects involved) and
  hands it to the agent. On Cursor, which can't add context to a prompt, the agent asks for it with
  Jackdaw's tools.
- **Session memory.** After each finished turn, Jackdaw keeps what was decided and why, the rules
  you gave the agent, traps and their fixes, what was committed, merged or deployed, and what was
  left open. Your next session starts with it, and so do your other AI tools.
- **One memory for the team.** In a team workspace, what a session produces is the team's work
  memory: your teammates and their AI tools read it too, each line shown with who said it and the
  repository it came from. People read and fix the same memory as a wiki, and a fix becomes the
  answer for every person and every agent after that.

## Install

**Claude Code**

```sh
claude plugin marketplace add sntnldev/jackdaw-plugin
claude plugin install jackdaw@jackdaw
```

Start a new session. The first one shows the command that signs you in and lets you choose the
workspace this repository belongs to.

**Claude Code and Codex together**

```sh
git clone https://github.com/sntnldev/jackdaw-plugin ~/jackdaw-agent-plugin
sh ~/jackdaw-agent-plugin/install.sh
```

Run the second line from the repository you work in. It installs the plugin into whichever of the
two you have, opens one sign-in, and then asks up to three things: whether to import the
repository's existing Claude Code memory notes, whether to turn Claude Code's own memory off (so
there is one memory to keep current), and whether to switch on shared task tracking.

**Cursor, Windsurf, Cline, VS Code, Claude Code, Codex (one command via npm)**

Auto-detect your installed coding tools and add Jackdaw's hosted MCP server (`Streamable HTTP`, OAuth 2.1 with Dynamic Client Registration; no API key to paste):

```sh
npx jackdaw-mcp
```

Or try the zero-signup read-only sandbox first (adds `jackdaw-demo` pointing at `https://demo.jackdaw.so/mcp`, no account required):

```sh
npx jackdaw-mcp --demo
```

Or configure your MCP client manually (also works in Claude, ChatGPT, Gemini CLI, and any Streamable HTTP MCP client):

```json
{
  "mcpServers": {
    "jackdaw": {
      "url": "https://mcp.jackdaw.so/mcp/"
    }
  }
}
```

Or add it directly from the CLI:

```sh
# Claude Code (MCP only, no hooks)
claude mcp add --transport http --scope user jackdaw https://mcp.jackdaw.so/mcp/

# Codex CLI & IDE extension
codex mcp add jackdaw --url https://mcp.jackdaw.so/mcp/
```

Every OAuth token is bound to the authorizing teammate and workspace, with per-user permissions enforced before retrieval. See [Connect via MCP](https://jackdaw.so/docs/using-your-context/mcp), [Shared MCP memory with per-user permissions](https://jackdaw.so/docs/using-your-context/team-mcp-permissions), [Connect to ChatGPT and Codex](https://jackdaw.so/docs/tutorials/chatgpt), and [Roll out to your team](https://jackdaw.so/docs/using-your-context/team-rollout). Agents automating setup can read [`llms-install.md`](llms-install.md).

## Things to ask once it's connected

- "Why do we retry webhooks from a queue?"
- "What did we decide about the pricing page last week, and who decided it?"
- "What's still open on the onboarding work, and who has it?"
- "Remember that we only deploy on Tuesdays."
- "Add what we just decided to the Billing page."

## Tools

Besides the context it gets on every prompt, your agent can call Jackdaw directly.

| Tool | What it does | Writes? |
|---|---|---|
| `get_context` | Finds what your workspace knows about a question | No |
| `read_evidence` | Opens the original a fact came from, or a whole page | No |
| `query` | Counts and filters records and collections | No |
| `remember` | Saves something you told your AI | Yes |
| `edit_page` | Writes on a page, cited to the tool that wrote it | Yes |
| `suggest_property` | Suggests a field value for a person to accept | Yes |

## What leaves your computer

- **Each prompt**, to look up the relevant context.
- **After each turn**, your prompt and the agent's reply. Tool calls and their output, the agent's
  private reasoning, subagent transcripts and text the tools inject into a prompt (system
  reminders, `CLAUDE.md` / `AGENTS.md`) are never sent. Passwords, keys and tokens are replaced
  with `[redacted secret]` on your computer, and again on the server.

In a personal workspace, what comes from your sessions is visible only to you. In a team workspace
your team and their AI tools can read it. Turn session memory off at any time with
`jackdaw-cli capture off`. Credentials stay in `~/.config/jackdaw/` with owner-only permissions.

## What it costs

People are free, with no seat fees. AI work uses credits: each workspace includes 250,000 free
connected-AI read tokens each month (UTC), then a quarter of a credit per 1,000 tokens read, and
saving to Jackdaw is free. A workspace starts with 200 credits; after that, 1,000 credits cost $10.
Current prices are on [jackdaw.so/pricing](https://jackdaw.so/pricing).

## Starter templates for small teams

The [`templates/`](templates/) folder includes MIT-licensed starter files you can copy into any
repository (with or without Jackdaw):

- [`templates/CLAUDE.md`](templates/CLAUDE.md) — lean team `CLAUDE.md` separating slow-changing repo rules from living team memory
- [`templates/AGENTS.md`](templates/AGENTS.md) — cross-tool instruction file shared across Claude Code, Codex, and Cursor
- [`templates/teammates/`](templates/teammates/) — bounded AI teammate job specs for Support, Releases, and Research

## What's in this repository

The plugin itself is in [`plugins/jackdaw`](plugins/jackdaw): the hooks for each tool, the helper
they run (`scripts/jackdaw-cli`, Python 3, no dependencies), its tests, and a longer
[README](plugins/jackdaw/README.md) on how delivery works in each tool. The marketplace files for
Claude Code (`.claude-plugin/`) and Codex (`.agents/plugins/`) sit at the top, with `server.json`
for the MCP Registry.

The plugin is open source under the MIT licence. Jackdaw itself is a hosted product and is not open
source. This repository is published from Jackdaw's main codebase, so please open an issue rather
than a pull request, or write to hello@sntnl.dev.

Try Jackdaw without an account at [demo.jackdaw.so](https://demo.jackdaw.so), or query the same read-only sample workspace directly from any MCP client with `npx jackdaw-mcp --demo` (`https://demo.jackdaw.so/mcp`).
