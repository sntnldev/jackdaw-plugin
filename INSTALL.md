# Install Jackdaw for your coding agents

Jackdaw gives Claude Code and Codex your team's memory: relevant context on
every prompt, and each finished turn remembered for the next session.

## Install

From the repository you work in, run:

```sh
sh /path/to/jackdaw-agent-plugin/install.sh
```

It installs the plugin into Claude Code and/or Codex, then runs
`jackdaw-cli setup`, which:

1. opens one sign-in (choose the workspace this code belongs to);
2. imports this repository's existing Claude Code memory notes, if you agree;
3. turns Claude Code's own memory off, if you agree, so Jackdaw is the one memory.

## What leaves your computer

- Each prompt you send, to look up relevant context.
- After each turn, your prompt and the agent's reply. Tool calls and their output,
  the agent's private reasoning, and text the tools inject are not sent, and
  passwords, keys and tokens are removed on your computer first.
- In a personal workspace only you can see what comes from your sessions. In a team
  workspace your team and their AI tools can read it.

Turn session memory off any time: `jackdaw-cli capture off`.
Credentials stay in `~/.config/jackdaw/` with owner-only permissions.

## Cursor

The plugin package includes Cursor's hooks and rule; see
`plugins/jackdaw/README.md`.

Bundle version: 0.7.0+codex.20261102000000
