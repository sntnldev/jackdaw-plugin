"""Unit tests for jackdaw-cli commands, HTTP transport, setup, and dispatch."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import os
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest


CLI_PATH = Path(__file__).resolve().parents[1] / "scripts" / "jackdaw-cli"
LOADER = importlib.machinery.SourceFileLoader("jackdaw_cli_cmds", str(CLI_PATH))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
assert SPEC is not None
cli = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(cli)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JACKDAW_PLUGIN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("JACKDAW_CREDENTIALS_DIR", str(tmp_path / "creds"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.delenv("JACKDAW_SESSION_MEMORY", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


class _FakeResponse:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_request_handles_success_oversized_and_http_network_errors(monkeypatch):
    # 200 OK (GET and POST)
    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b'{"ok":true}'))
    assert cli._request("/ping", token="tok", accept="application/json", timeout=1.0) == '{"ok":true}'
    assert cli._request("/post", token="tok", payload={"a": 1}, accept="application/json", timeout=1.0) == '{"ok":true}'

    # Oversized body raises FetchError
    oversized = b"x" * (cli._MAX_RESPONSE_BYTES + 1)
    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, oversized))
    with pytest.raises(cli.FetchError, match="oversized"):
        cli._request("/big", token="tok", accept="text/plain", timeout=1.0)

    # Non-200 status codes
    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(503, b""))
    with pytest.raises(cli.TransientFetchError):
        cli._request("/503", token="tok", accept="text/plain", timeout=1.0)

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(400, b""))
    with pytest.raises(cli.FetchError):
        cli._request("/400", token="tok", accept="text/plain", timeout=1.0)

    # HTTPError 401/403 -> AuthenticationError; 502 -> TransientFetchError
    def _raise(exc):
        def _opener(_req, timeout=None):
            raise exc
        return _opener

    monkeypatch.setattr(
        cli._URL_OPENER, "open", _raise(urllib.error.HTTPError("http://x", 401, "Unauth", {}, io.BytesIO()))
    )
    with pytest.raises(cli.AuthenticationError):
        cli._request("/401", token="tok", accept="text/plain", timeout=1.0)

    monkeypatch.setattr(
        cli._URL_OPENER, "open", _raise(urllib.error.HTTPError("http://x", 502, "Bad GW", {}, io.BytesIO()))
    )
    with pytest.raises(cli.TransientFetchError):
        cli._request("/502", token="tok", accept="text/plain", timeout=1.0)

    monkeypatch.setattr(cli._URL_OPENER, "open", _raise(urllib.error.URLError("offline")))
    with pytest.raises(cli.TransientFetchError):
        cli._request("/net", token="tok", accept="text/plain", timeout=1.0)

    monkeypatch.setattr(cli._URL_OPENER, "open", _raise(TimeoutError("timed out")))
    with pytest.raises(cli.TransientFetchError):
        cli._request("/to", token="tok", accept="text/plain", timeout=1.0)


def test_disconnect_handles_missing_revoke_failure_and_success(isolated_env, monkeypatch, capsys):
    # Already disconnected
    assert cli.disconnect() == 0
    assert "already disconnected" in capsys.readouterr().out

    # Save creds, fail revoke -> retains local creds
    creds = {
        "version": cli._OAUTH_CREDENTIALS_VERSION,
        "client_id": "c1",
        "access_token": "tok",
        "refresh_token": "ref",
        "scope": "jackdaw:read",
        "token_type": "Bearer",
        "expires_at": 9_999_999_999,
        "api_base": "https://api.example.test",
        "resource": cli._OAUTH_RESOURCE,
    }
    cli._save_oauth_credentials(creds)
    monkeypatch.setattr(cli, "_revoke_oauth_credentials", mock.Mock(side_effect=cli.FetchError("network")))
    assert cli.disconnect() == 1
    assert cli._oauth_credentials_path().exists()

    # Revoke succeeds -> unlinks creds
    monkeypatch.setattr(cli, "_revoke_oauth_credentials", mock.Mock(return_value=None))
    assert cli.disconnect() == 0
    assert not cli._oauth_credentials_path().exists()
    assert "disconnected" in capsys.readouterr().out


def test_capture_setting_on_off_status_and_org_policy(isolated_env, monkeypatch, capsys):
    monkeypatch.setenv("JACKDAW_SESSION_MEMORY", "off")
    assert cli.capture_setting("on") == 1
    assert "organization" in capsys.readouterr().out

    monkeypatch.delenv("JACKDAW_SESSION_MEMORY")
    monkeypatch.setattr(cli, "_capture_granted", lambda: False)
    assert cli.capture_setting("on") == 0
    out = capsys.readouterr().out
    assert "session memory is on" in out
    assert "--force" in out

    assert cli.capture_setting("status") == 0
    assert "Sessions sent from this computer: 0" in capsys.readouterr().out

    assert cli.capture_setting("off") == 0
    assert "session memory is off" in capsys.readouterr().out


def test_claude_memory_settings_backup_and_toggle(isolated_env):
    assert cli._claude_own_memory_on() is True

    settings_path = cli._claude_settings_path()
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text('{"theme": "dark"}\n', encoding="utf-8")

    assert cli._turn_off_claude_memory() is True
    assert cli._claude_own_memory_on() is False
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved == {"theme": "dark", "autoMemoryEnabled": False}
    backup = settings_path.with_name("settings.json.before-jackdaw")
    assert backup.read_text(encoding="utf-8") == '{"theme": "dark"}\n'

    # Non-dict JSON returns False safely
    settings_path.write_text("[1, 2, 3]", encoding="utf-8")
    assert cli._turn_off_claude_memory() is False


def test_import_memory_and_capture_history_flows(isolated_env, monkeypatch, capsys):
    # Empty repo -> 0
    assert cli.import_memory(yes=False, dry_run=False) == 0
    assert cli.capture_history(days=30, yes=False, dry_run=False) == 0

    # Seed a fake memory source
    turn = SimpleNamespace(turn_id="note.md#0", user="hello", assistant="world")
    session = SimpleNamespace(client="claude_code", session_id="memory-test", turns=[turn])
    monkeypatch.setattr(cli, "_memory_sources", lambda _root: [session])

    assert cli.import_memory(yes=False, dry_run=True) == 0
    assert cli.import_memory(yes=False, dry_run=False) == 1

    monkeypatch.setattr(cli, "_read_token", lambda: None)
    assert cli.import_memory(yes=True, dry_run=False) == 1

    monkeypatch.setattr(cli, "_read_token", lambda: "tok")
    monkeypatch.setattr(cli, "_capture_sender", lambda _tok: lambda _p: (200, {}))
    monkeypatch.setattr(cli.capture_lib, "send_session", lambda _s, _st, _snd: {"sent": 1, "waiting": 0, "error": None})
    assert cli.import_memory(yes=True, dry_run=False) == 0
    assert "Imported 1 notes" in capsys.readouterr().out

    # Capture history with one transcript
    fake_file = isolated_env / "transcript.jsonl"
    fake_file.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(cli.capture_lib, "claude_transcripts_for", lambda _r, _p: [fake_file])
    monkeypatch.setattr(cli.capture_lib, "codex_transcripts_for", lambda _r, _p: [])
    monkeypatch.setattr(cli.capture_lib, "read_claude_transcript", lambda _p: SimpleNamespace(
        client="claude_code", session_id="s1", turns=[SimpleNamespace(turn_id="t1", user="hi", assistant="ok")]
    ))
    assert cli.capture_history(days=30, yes=False, dry_run=True) == 0
    assert cli.capture_history(days=30, yes=False, dry_run=False) == 1

    cli.capture_setting("on")
    assert cli.capture_history(days=30, yes=True, dry_run=False) == 0
    assert "Sent 1 turns." in capsys.readouterr().out


def test_setup_and_main_dispatch(isolated_env, monkeypatch, capsys):
    # Setup when already connected with capture scope, no memory notes, Claude memory already off, tasks connected
    creds = {
        "version": cli._OAUTH_CREDENTIALS_VERSION,
        "client_id": "c1",
        "access_token": "tok",
        "refresh_token": "ref",
        "scope": f"{cli._CONTEXT_OAUTH_SCOPE} {cli._CAPTURE_OAUTH_SCOPE}",
        "token_type": "Bearer",
        "expires_at": 9_999_999_999,
        "api_base": "https://api.example.test",
        "resource": cli._OAUTH_RESOURCE,
    }
    cli._save_oauth_credentials(creds)
    task_creds = cli._oauth_credentials_dir() / "tasks" / "oauth-credentials-v1.json"
    task_creds.parent.mkdir(parents=True, exist_ok=True)
    task_creds.write_text("{}", encoding="utf-8")
    cli._turn_off_claude_memory()

    assert cli.setup(yes=True) == 0
    out = capsys.readouterr().out
    assert "1. Connected" in out
    assert "5. Wiki task tracking is connected" in out

    # main() dispatches capture hook failures without failing the client (exit 0)
    monkeypatch.setattr(cli, "capture_hook", mock.Mock(side_effect=RuntimeError("hook crash")))
    assert cli.main(["jackdaw-cli", "capture", "hook"]) == 0
    assert "skipped this turn" in capsys.readouterr().err

    # main() dispatches status, capture status, import-memory, task disconnect (restoring env)
    before_dir = os.environ["JACKDAW_CREDENTIALS_DIR"]
    monkeypatch.setattr(cli, "disconnect", mock.Mock(return_value=0))
    assert cli.main(["jackdaw-cli", "task", "disconnect"]) == 0
    assert os.environ["JACKDAW_CREDENTIALS_DIR"] == before_dir
    assert cli.main(["jackdaw-cli", "capture", "status"]) == 0
    assert cli.main(["jackdaw-cli", "import-memory", "--dry-run"]) == 0
    assert cli.main(["jackdaw-cli", "capture-history", "--dry-run"]) == 0


def test_oauth_json_unwraps_data_and_raises_on_errors(monkeypatch):
    monkeypatch.setattr(
        cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b'{"data":{"client_id":"c1"}}')
    )
    assert cli._oauth_json("/oauth/register", {"a": 1}) == {"client_id": "c1"}

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(500, b""))
    with pytest.raises(cli.FetchError, match="HTTP 500"):
        cli._oauth_json("/oauth/register", {})

    def _raise(exc):
        def _opener(_req, timeout=None):
            raise exc
        return _opener

    monkeypatch.setattr(
        cli._URL_OPENER, "open", _raise(urllib.error.HTTPError("http://x", 400, "Bad", {}, io.BytesIO()))
    )
    with pytest.raises(cli.FetchError, match="HTTP 400"):
        cli._oauth_json("/oauth/register", {})

    monkeypatch.setattr(cli._URL_OPENER, "open", _raise(urllib.error.URLError("down")))
    with pytest.raises(cli.FetchError, match="unreachable"):
        cli._oauth_json("/oauth/register", {})

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b"not-json"))
    with pytest.raises(cli.FetchError, match="invalid JSON"):
        cli._oauth_json("/oauth/register", {})

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b"[1,2]"))
    with pytest.raises(cli.FetchError, match="invalid response"):
        cli._oauth_json("/oauth/register", {})


def test_context_header_outputs_wrapped_header_or_warnings(isolated_env, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_read_token", lambda: None)
    assert cli.context_header("claude") == 0
    out_unauth = json.loads(capsys.readouterr().out)
    assert "not connected" in out_unauth["systemMessage"] or "isn't connected" in out_unauth["systemMessage"]

    monkeypatch.setattr(cli, "_read_token", lambda: "tok")
    monkeypatch.setattr(cli, "_fetch_header", lambda _tok: "Christian · Founder")
    assert cli.context_header("claude") == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert "<jackdaw-context>\nChristian · Founder\n</jackdaw-context>" in out_ok["hookSpecificOutput"]["additionalContext"]

    monkeypatch.setattr(cli, "_fetch_header", mock.Mock(side_effect=cli.FetchError("backend down")))
    assert cli.context_header("claude") == 0
    out_err = json.loads(capsys.readouterr().out)
    assert "backend down" in out_err["systemMessage"]


def test_capture_sender_and_session_warning_notices(isolated_env, monkeypatch):
    sender = cli._capture_sender("tok")

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b'{"stored":2}'))
    assert sender({"turns": []}) == (200, {"stored": 2})

    http_err = urllib.error.HTTPError("http://x", 403, "Forbidden", {}, io.BytesIO(b'{"error":"capture_not_granted"}'))
    monkeypatch.setattr(cli._URL_OPENER, "open", mock.Mock(side_effect=http_err))
    assert sender({"turns": []}) == (403, {"error": "capture_not_granted"})

    monkeypatch.setattr(cli._URL_OPENER, "open", mock.Mock(side_effect=urllib.error.URLError("down")))
    assert sender({"turns": []}) == (0, {})

    monkeypatch.setattr(cli._URL_OPENER, "open", lambda _req, timeout=None: _FakeResponse(200, b"not-json"))
    assert sender({"turns": []}) == (200, {})

    # Notices & rate limiting
    cli.capture_setting("on")
    state = cli._capture_state()
    cli._note_capture_result(state, {"status": 402})
    state.save()
    warn1 = cli._capture_session_warning()
    assert warn1 and "subscription" in warn1
    # Suppressed within daily window
    assert cli._capture_session_warning() is None

    # 200 clears notice
    state = cli._capture_state()
    cli._note_capture_result(state, {"status": 200})
    assert "capture" not in state.data.get("notice", {})


def test_connect_existing_scopes_and_full_pkce_flow_with_fake_server(isolated_env, monkeypatch, capsys):
    def _creds(scope: str) -> dict:
        return {
            "version": cli._OAUTH_CREDENTIALS_VERSION,
            "client_id": "c1",
            "access_token": "tok",
            "refresh_token": "ref",
            "scope": scope,
            "token_type": "Bearer",
            "expires_at": 9_999_999_999,
            "api_base": cli._api_base_url(),
            "resource": cli._OAUTH_RESOURCE,
        }

    # Existing connection missing context scope (legacy instructions-only) -> asks to upgrade
    cli._save_oauth_credentials(_creds("jackdaw:instructions"))
    monkeypatch.setattr(cli, "_read_oauth_token", lambda: "tok")
    assert cli.connect(open_browser=False) == 1
    assert "upgrade" in capsys.readouterr().out.lower()

    # Existing connection missing capture scope -> asks to turn on
    cli._save_oauth_credentials(_creds(cli._CONTEXT_OAUTH_SCOPE))
    assert cli.connect(open_browser=False) == 1
    assert "session memory is not on" in capsys.readouterr().out

    # Existing connection missing task scope when task_access=True
    assert cli.connect(open_browser=False, task_access=True) == 1
    assert "Task changes need permission" in capsys.readouterr().out

    # Existing connection with full scopes -> 0
    cli._save_oauth_credentials(_creds(cli._OAUTH_SCOPE))
    assert cli.connect(open_browser=False) == 0
    assert "already connected" in capsys.readouterr().out

    # --force when revoke fails -> 1 and retains file
    monkeypatch.setattr(cli, "_revoke_oauth_credentials", mock.Mock(side_effect=cli.FetchError("revoke fail")))
    assert cli.connect(open_browser=False, force=True) == 1
    assert cli._oauth_credentials_path().exists()

    # Full fresh PKCE flow with a fake HTTPServer (no socket bind)
    cli._oauth_credentials_path().unlink()

    class _FakeServer:
        def __init__(self, _addr, handler_cls):
            self.server_address = ("127.0.0.1", 43210)
            self._handler_cls = handler_cls
            self.timeout = 0

        def handle_request(self):
            self._handler_cls.callback_result["code"] = "auth-code-123"

        def server_close(self):
            return None

    monkeypatch.setattr(cli.http.server, "HTTPServer", _FakeServer)

    def _fake_oauth_json(path, payload, *, api_base=None, timeout=10.0):
        if path == "/oauth/register":
            return {"client_id": "mcp_cli_1"}
        if path == "/oauth/token":
            assert payload["code"] == "auth-code-123"
            return {
                "access_token": "new-access-tok",
                "refresh_token": "new-refresh-tok",
                "scope": cli._OAUTH_SCOPE,
                "token_type": "Bearer",
                "expires_in": 3600,
            }
        raise AssertionError(f"unexpected path {path}")

    monkeypatch.setattr(cli, "_oauth_json", _fake_oauth_json)
    assert cli.connect(open_browser=False) == 0
    saved = cli._load_oauth_credentials()
    assert saved is not None
    assert saved["access_token"] == "new-access-tok"
    assert saved["client_id"] == "mcp_cli_1"

