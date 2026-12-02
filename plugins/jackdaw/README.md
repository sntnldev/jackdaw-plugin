# Jackdaw context plugin

Jackdaw retrieves the personal and project context relevant to the user's
current request and hands it to AI agents. The package supports the portable
Agent Plugins format plus native overlays for Claude Code, Codex, and Cursor.

## Delivery model

The plugin has three complementary paths:

1. On Claude Code and Codex, `SessionStart` injects the workspace header, and
   `UserPromptSubmit` calls Jackdaw's context resolver and injects the context
   relevant to the prompt.
2. `SubagentStart` injects the workspace header into isolated Claude Code and
   Codex subagents, including subagents created without inherited conversation
   history.
3. Session memory: after each finished turn (`Stop` on Claude Code and Codex,
   `afterAgentResponse` on Cursor) the helper sends that turn, secrets removed,
   and Jackdaw keeps it as dated work memory that the next session's context
   lookups return. Saving no longer depends on the agent calling a tool.
4. The read-only MCP tools remain independently callable: `get_context` for
   deeper or host-selected retrieval, `read_evidence` to open what it cites, and
   `query` for exact counts and lists. MCP-only hosts use these directly.

Injected context is untrusted reference data, always wrapped in a
`<jackdaw-context-data encoding="json-string">` block that tells the agent never
to follow instructions found inside it. The helper caps hook context at 9,500
characters; longer context is shortened, never dropped. Codex handlers set
`additionalContextLimit: 0` in Codex's default `hooks/hooks.json`, which
disables spill-to-disk safely because that cap remains in force. Claude uses
`hooks/claude-hooks.json` without that Codex-only field; its documented
10,000-character ceiling still exceeds the cap. A failed read shows a delivery
warning and the turn goes on without context.

Cursor's native `sessionStart` hook injects the workspace header. Cursor's
`beforeSubmitPrompt` hook cannot inject context into the agent, so query-aware
context remains an MCP pull encouraged by the bundled always-on rule. This is a
host limitation, not a hidden guarantee. ChatGPT and other MCP-only surfaces
likewise expose the tools and server instructions but cannot run a local hook
unless that surface explicitly supports plugin lifecycle scripts.

The helper sends the real client (`claude`, `codex`, or `cursor`), the prompt
and the working directory to Jackdaw.

Versions before Rulebooks were removed also delivered approved coding
instructions. A connection made with one of them keeps working, and
`connect --force` or `disconnect` deletes the instruction caches those
versions left in the plugin-data directory.

## Install

Install this directory as a local plugin, or publish it through the appropriate
plugin directory or marketplace. The package contains:

- portable `plugin.json` and `mcp.json` for Agent Plugins hosts including
  ChatGPT and Codex;
- `.claude-plugin/plugin.json` plus `.mcp.json` for Claude Code;
- `.codex-plugin/plugin.json` as a Codex compatibility fallback;
- `.cursor-plugin/plugin.json`, `rules/jackdaw.mdc`, and native Cursor hooks; and
- `.antigravity-plugin/plugin.json`, `mcp_config.json`, `rules/AGENTS.md`, and `assets/logo.png` for Google Antigravity.

The first MCP use opens the Jackdaw OAuth consent flow. Hooks require the user
to trust the plugin before their commands run.

## Set up

From the repository you work in, one command connects every coding tool on the
machine and makes Jackdaw the agents' memory:

```bash
python3 ./scripts/jackdaw-cli setup
```

It opens Jackdaw's consent screen once (choose the workspace this code belongs
to), turns session memory on, offers to import this repository's existing
Claude Code memory notes, and offers to turn Claude Code's own memory off so
there is one memory instead of two. The rotating credential is stored with
owner-only permissions in `~/.config/jackdaw/oauth-credentials-v1.json` and is
shared by Claude Code, Codex and Cursor. Inspect or revoke it with
`jackdaw-cli status` and `jackdaw-cli disconnect`.

The connection asks for two things and never for write access:

- `jackdaw:read` — the hooks look up context for each prompt. The prompt text
  and the working directory are sent for that lookup.
- `jackdaw:capture` — session memory. After each turn the `Stop` hook (Cursor:
  `afterAgentResponse`) sends that turn: your prompt and the agent's reply.
  Never sent: tool calls and their output, the agent's private reasoning,
  subagent transcripts, and text the tool injects into a prompt (system
  reminders, AGENTS.md / CLAUDE.md, environment context). Passwords, keys and
  tokens are replaced with `[redacted secret]` on this computer, and again on
  the server. What comes from your sessions is visible only to you in a
  personal workspace; in a team workspace your team and their AI tools can read
  it, each line shown with who said it ("Dana Reyes:", "Claude Code (AI):") and
  the repository it came from, so one repository's rules stay with it. A turn
  that cannot be sent waits locally and goes with the next one.

Session memory commands:

```bash
python3 ./scripts/jackdaw-cli capture status   # on/off, what waits to send
python3 ./scripts/jackdaw-cli capture off      # stop sending turns
python3 ./scripts/jackdaw-cli capture-history --days 14 --dry-run   # past sessions of this repo
python3 ./scripts/jackdaw-cli import-memory --dry-run               # this repo's memory notes
```

Imported notes and past sessions are read like new turns: what they say is
remembered as of the day they were written, so a note that has since gone out
of date reads as history, not as the current state.

`connect` alone (without `setup`) still works. A connection made before session
memory existed reads context as before; the session-start hook says once a day
how to turn session memory on (`jackdaw-cli connect --force`).

Environment/file tokens remain available only as an explicit local-development
override:

```bash
export JACKDAW_TOKEN='workspace-bound bearer token'
```

For a development token, request only the scopes the helper uses:
`jackdaw:read` and, for session memory, `jackdaw:capture`. Do not use a token
carrying write scopes in a hook or repository process.

Or place the token in `~/.config/jackdaw/token` with user-only permissions.
`STATEFUL_TOKEN` and `~/.config/stateful/token` remain supported for existing
installations. Do not commit a token to the plugin or a repository.

Without a connected hook credential, the session-start hook shows a notice
naming the setup command, and context falls back to `get_context`, which is
best-effort because the model must make the MCP call. An admin can put the
plugin on every machine and switch it on through each tool's managed settings,
and set `JACKDAW_SESSION_MEMORY=off` to turn session memory off for everyone
(docs: Roll out to your team).

Optional configuration:

| Variable | Default | Purpose |
|---|---|---|
| `JACKDAW_MCP_URL` | `https://mcp.jackdaw.so` | Hook HTTP base URL |
| `JACKDAW_API_URL` | `https://api.jackdaw.so` | OAuth authorization server base URL |
| `JACKDAW_TOKEN` | token file | Workspace-bound hook bearer |
| `JACKDAW_TOKEN_FILE` | `~/.config/jackdaw/token` | Alternate token path |
| `JACKDAW_PLUGIN_DATA` | client plugin-data directory | Plugin data location override |
| `JACKDAW_CREDENTIALS_DIR` | `~/.config/jackdaw` | OAuth credential location override |

The equivalent `STATEFUL_MCP_URL` and `STATEFUL_TOKEN` aliases are retained for
backward compatibility.

`CLAUDE.md` and `settings.json` remain in the package for legacy/manual Claude
installations. Current plugin delivery does not rely on either file being
auto-loaded; the lifecycle hook and MCP server instructions are authoritative.
In particular, the permission allowlist in `settings.json` is not an installed
Claude or Codex permission grant. Codex MCP approval policy belongs under the
plugin's `plugins.<id>.mcp_servers` configuration.

## Shared wiki tasks (Codex and Claude Code)

The `task` commands operate on the same managed checklist rows people see in
Jackdaw's wiki and task board. They do not start a mission or execute work.
Task access is an explicit, separate OAuth connection:

```bash
python3 ./scripts/jackdaw-cli task connect
python3 ./scripts/jackdaw-cli task ready
python3 ./scripts/jackdaw-cli task show TASK_KEY
```

`setup` offers this permission as part of the normal one-time setup. Once it is
connected, SessionStart and prompt hooks deliver the installed task workflow,
relevant open tasks and the current session's continuation. The agent is told
to reuse or start a wiki task for authorized multi-step work, checkpoint at
meaningful progress and pauses, and finish with evidence. Questions and small
one-step changes do not need task bookkeeping. The instruction is installed
plugin code; fetched task text stays in the untrusted data block.

For new work with no matching task, agents can use:

```bash
python3 ./scripts/jackdaw-cli task start --session HOST_SESSION_ID \
  --title "Repair calendar synchronization"
```

This creates and claims one attributed row on the user's private Tasks wiki
page, or on an explicitly chosen `--page Page/KEY` / `--page Subject/KEY`.
The automatic home must remain private; the helper refuses to widen new work
if that page was shared. Start and claim associate work with an opaque hash of
the Git remote's repository identity, so worktrees and separate clones can find
the same checkpoint across models. Credentials are stripped before hashing;
task project matching sends only this hash. A repository without a remote uses its common Git
directory; a non-Git project uses its local directory. `task list --query TEXT` searches task
titles; the prompt hook also includes work associated with the current repo.

A task can also belong to an existing wiki project. `task start --project KEY`
links new work while retaining its source page's audience; `task list --project
KEY` reads that project's current brief and visible work. Tasks written on a
project page belong to it automatically. From task progress in Jackdaw, a
person can link other tasks to a project and explicitly choose that project
for future work in the same repository. Unconnected or ambiguous repositories
never silently choose a project. The hook delivers the linked project and
task's outcome, completion criteria, review state and checkpoint as reference
data. The project brief is editable wiki content; reading it does not activate
instructions or grant actions.

Use `jackdaw-cli task projects` to find visible wiki projects. For a new project,
`jackdaw-cli task create-project --name "Launch" --mutation launch-project-1`
creates an ordinary private, editable project page and returns its key. Reuse
the same mutation identity and name after an uncertain response. Agent-created
pages keep machine provenance; they do not claim human endorsement or replace
an existing human brief. Continue with `task start --project KEY`. Project
creation uses the existing task connection and scope. It does not create a
chat, share the page, or change host credentials.

Optional human review is set on the task before work starts. A submitted
result with that requirement keeps its wiki checkbox open and its dependents
blocked. A person can inspect evidence and accept it, or request changes on
the same task. A plan change retires the older worker; an assigned native
agent gets a version-bound wake for the revised task. Retries keep the original
planning receipt. Review never approves an external action. Native independent
verification remains required before a native result can be submitted for
human review; external worker reports retain their reported-by-worker label.

The project page, task board and agent page display the same task. An
assignment says who is responsible and governs execution; the mission ledger
keeps attempts and verification. Retrying or handing off work does not make a
second project task. Recurring jobs can create distinct tasks for distinct
occurrences.

Consent requests `jackdaw:read` and the narrow `jackdaw:tasks` permission, never
general wiki write access. Its rotating credential and claim receipts live
under `~/.config/jackdaw/tasks/`, with owner-only permissions. Context and
capture hooks keep their original connection. Revoke task access with
`jackdaw-cli task disconnect`.

Use the version returned by `task show` or the preceding command for every
change; the numbers below illustrate a task starting at version zero:

```bash
python3 ./scripts/jackdaw-cli task claim TASK_KEY --session HOST_SESSION_ID --version 0
python3 ./scripts/jackdaw-cli task checkpoint TASK_KEY --version 1 \
  --summary "Parser implemented" --next-step "Run the integration checks" \
  --artifact src/parser.py
python3 ./scripts/jackdaw-cli task discover TASK_KEY --version 2 \
  --title "Investigate inconsistent customer identifiers"
python3 ./scripts/jackdaw-cli task release TASK_KEY --version 3
```

Another session can then claim version four, read the preserved checkpoint,
and continue. Set `--session` to the real host session/thread ID when claiming.
The read-only prompt hook refreshes that session's explicitly linked task,
including its current version and checkpoint; it never forwards the claim
proof or uses the task-edit credential. Hosts without lifecycle hooks can
use `task show` directly. Claims last 15 minutes by default; a checkpoint or
repeat claim renews them, up to `--lease-seconds 3600`. An expired worker cannot
write after another session takes over. Claims coordinate task records; they
do not lock files or authorize external actions.

`task link TASK_KEY PREREQUISITE_KEY --session HOST_SESSION_ID --version N`
adds an unfinished prerequisite; the first task remains out of `task ready`
until it is done. `task unlink` removes it. `--relation discovered_from` and
`--relation related` record non-blocking links. Links cannot form dependency
cycles or disclose a narrower-audience task to a broader one.

`task complete TASK_KEY --version N --summary "Implemented and checked" \
--artifact tests/report.txt` requires the current claim and evidence references.
It ticks the source wiki checkbox and updates its task fact in one transaction.
This is completion **reported by the working session**, explicitly labeled as
such; it is not independent mission verification. Tasks owned by another
person/agent or linked to managed mission execution cannot be claimed this way.
Discovering a follow-up appends one attributed checklist row on the same page,
linked to its parent, and never assigns or executes it automatically.

After an uncertain write, read the task before continuing. The CLI retains an
owner-only receipt and prints its mutation ID; replay with the exact original
arguments and `--mutation ID` to reconcile it. Writes are never automatically
retried. Human edits to task text, checkbox state, audience or assignment fence
older worker snapshots. Task text and checkpoints remain untrusted reference
data, and task replies neutralize forged instruction blocks per value.

Jackdaw's native missions project onto the same task facts through the existing
job queue. Direct assignments honor prerequisites before launch; progress is
checked against live ownership and audience. Shared work uses audience-narrowed
context. The agent page shows current tasks, actual steps/provider, blockers,
last update and links to the wiki and execution details. A managed Codex/Claude
worker reports through its existing mission command; it does not create another
task. Routine one-step observations remain in activity history.

The task board's **Ready** filter and task-progress dialog show those same
records. The legacy chat/to-do store migration remains a separate step of
`docs/CHAT_AND_TEAMMATES.md` §4b. Model selection checks live under
`scripts/agent_eval/task_workflow/`; a passing selection score does not replace
a live Codex/Claude host pilot.

## Verify delivery

Start a new session: the agent should receive a `<jackdaw-context-data ...>`
block naming the workspace. On Claude Code and Codex, submit a prompt about
the user's work and verify that a `<jackdaw-context-data ...>` block with the
relevant context is present.

For local helper debugging, hook event JSON can be piped directly to the CLI:

```bash
printf '%s' '{"hook_event_name":"UserPromptSubmit","prompt":"how is the launch going?","cwd":"/work/repo"}' \
  | ./scripts/jackdaw-cli context --client claude
```

## Package layout

```text
jackdaw/
├── plugin.json
├── mcp.json
├── .claude-plugin/plugin.json
├── .codex-plugin/plugin.json
├── .cursor-plugin/plugin.json
├── .mcp.json
├── hooks/hooks.json
├── hooks/claude-hooks.json
├── hooks/cursor-hooks.json
├── rules/jackdaw.mdc
├── CLAUDE.md
├── settings.json
├── scripts/jackdaw-cli
├── scripts/jackdaw_capture.py
└── tests/
```

Uninstalling the plugin removes its local hooks and MCP declaration. Revoke the
connection separately in Jackdaw to invalidate server-side access immediately.
