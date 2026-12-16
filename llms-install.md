# Installing Jackdaw MCP Server (`https://mcp.jackdaw.so/mcp/`)

This guide is for AI coding agents (such as Cline, Claude Code, Codex, Cursor, and Windsurf) configuring the hosted **Jackdaw** team-memory MCP server for a user.

## Server details

- **Name:** `jackdaw`
- **Transport:** Streamable HTTP (`streamableHttp` / `http`)
- **URL:** `https://mcp.jackdaw.so/mcp/`
- **Authentication:** OAuth 2.1 with PKCE (`S256`) and Dynamic Client Registration (RFC 7591). No API keys or environment variables are needed.
- **Protected resource metadata:** `https://mcp.jackdaw.so/.well-known/oauth-protected-resource`
- **One-command setup CLI:** `npx jackdaw-mcp` (auto-detects Cursor, Windsurf, Cline, VS Code, Claude Code, Codex; supports `--dry-run`, `--scope project`, and `--remove`)
- **Zero-signup read-only sandbox:** `https://demo.jackdaw.so/mcp` (or `npx jackdaw-mcp --demo` to register as `jackdaw-demo`; read-only `get_context`, `read_evidence`, `query` against the sample Mostly Birds workspace, no OAuth required)
- **Documentation:** `https://jackdaw.so/docs/using-your-context/mcp`

## Configuration

Add the following entry to the client's MCP configuration file (for example, Cline's `cline_mcp_settings.json`, Cursor's `~/.cursor/mcp.json`, or Windsurf's `~/.codeium/windsurf/mcp_config.json`):

```json
{
  "mcpServers": {
    "jackdaw": {
      "url": "https://mcp.jackdaw.so/mcp/"
    }
  }
}
```

If the client requires an explicit transport type field, set `"type": "streamableHttp"` (Cline) or `"type": "http"` (Claude Code / VS Code).

### CLI clients

- **Claude Code:**
  ```sh
  claude mcp add --transport http --scope user jackdaw https://mcp.jackdaw.so/mcp/
  ```
- **Codex:**
  ```sh
  codex mcp add jackdaw --url https://mcp.jackdaw.so/mcp/
  ```

## Completing authentication

1. After saving the configuration, prompt the user to trigger OAuth sign-in in the client (for example, `/mcp` in Claude Code, or clicking **Connect** / **Authenticate** beside `jackdaw` in Cline or Cursor).
2. The browser opens Jackdaw's sign-in and workspace-consent screen (`https://app.jackdaw.so` — free tier includes unlimited human seats and 250,000 free MCP read tokens/month).
3. Ask the user to select the workspace they want this client connected to and approve `jackdaw:read` (and optionally `jackdaw:write`).

## Verifying the connection

Once authenticated, call `get_context` with `{"query": "", "pages": true, "limit": 5}` (read-only) to confirm the workspace responds. Never save test data without asking the user.
