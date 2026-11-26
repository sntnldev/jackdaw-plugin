"""Session memory: send finished coding-session turns to Jackdaw.

After each turn the plugin's turn-end hook (Claude Code / Codex ``Stop``, Cursor
``afterAgentResponse``) runs ``jackdaw-cli capture``. This module turns the
client's own transcript into turns (the developer's prompt and the agent's
reply), strips secrets on this machine, and posts only turns not sent before to
``/agent/sessions/capture``. Jackdaw stores them as the developer's own work
memory: dated lines about decisions, traps and what changed, which every later
session can read back. ``jackdaw-cli capture-history`` sends past sessions of
the current repository the same way.

What is never sent: tool calls and their output, the agent's private reasoning,
subagent transcripts, text the client injects into a prompt (system reminders,
AGENTS.md / CLAUDE.md, environment context), and anything matching a secret
pattern below (replaced with "[redacted secret]").

Stdlib only, like jackdaw-cli. A turn that cannot be sent waits in a local queue
and goes with the next one; capture never blocks or slows a turn by more than its
short network timeout.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Pattern, Tuple

# The same patterns node applies at its capture boundary (packages/llm-guards
# soma_llm_guards/secrets.py). Pinned equal by tests/test_secret_patterns_parity.py:
# change both or neither.
REDACTED = "[redacted secret]"
SECRET_PATTERNS: List[Tuple[str, str, str]] = [
    ("private_key_block",
     r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----", "0"),
    ("aws_access_key_id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "0"),
    ("github_token", r"\bgh[pousr]_[A-Za-z0-9]{30,}\b", "0"),
    ("github_fine_grained_pat", r"\bgithub_pat_[A-Za-z0-9_]{22,}\b", "0"),
    ("gitlab_token", r"\bgl(?:pat|dt|rt|cbt|ptt|ft)-[A-Za-z0-9_\-]{20,}", "0"),
    ("openai_anthropic_key", r"\bsk-(?:ant-|proj-|svcacct-)?[A-Za-z0-9_\-]{20,}", "0"),
    ("slack_token", r"\bxox[abprse]-[A-Za-z0-9\-]{10,}", "0"),
    ("google_api_key", r"\bAIza[0-9A-Za-z_\-]{35}\b", "0"),
    ("stripe_key", r"\b(?:sk|rk|pk|whsec)_(?:live|test)_[A-Za-z0-9]{16,}", "0"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}", "0"),
    ("bearer_header", r"(?i)\bbearer\s+(?P<secret>[A-Za-z0-9._~+/\-]{20,}=*)", "secret"),
    ("url_credentials",
     r"(?i)\b[a-z][a-z0-9+.\-]*://(?P<secret>[^\s:/@]+:[^\s/@]+)@", "secret"),
    ("named_secret_assignment",
     r"(?i)\b[A-Z0-9_.\-]*(?:SECRET|TOKEN|PASSWORD|PASSWD|PASSPHRASE|API_?KEY|ACCESS_?KEY|"
     r"PRIVATE_?KEY|CLIENT_?SECRET)[A-Z0-9_.\-]*[\"']?\s*[:=]\s*[\"']?"
     r"(?P<secret>(?![$<{])[A-Za-z0-9_\-./+=~]{12,})", "secret"),
]
_COMPILED: List[Tuple[str, Pattern[str], str]] = [
    (name, re.compile(pattern), group) for name, pattern, group in SECRET_PATTERNS
]

CAPTURE_PATH = "/agent/sessions/capture"
MAX_TURNS_PER_REQUEST = 20
# Per side, like node's cut (it keeps the start and the end of a long reply).
MAX_SIDE_CHARS = 12_000
_CUT = "\n[…]\n"
PENDING_LIMIT = 200          # turns kept locally while Jackdaw is unreachable
SENT_IDS_PER_SESSION = 2_000
SESSIONS_REMEMBERED = 400

# Text a client puts into the user's message that the user did not type.
_INJECTED_BLOCK = re.compile(
    r"<(system-reminder|environment_context|INSTRUCTIONS|user_instructions|"
    r"jackdaw-context-data|jackdaw-context)\b[^>]*>[\s\S]*?</\1>", re.I)
_INJECTED_PREFIXES = ("# AGENTS.md instructions", "<environment_context", "<INSTRUCTIONS",
                      "<user_instructions", "<task-notification", "<command-name>",
                      "<local-command-", "Caveat: The messages below")


def redact_secrets(text: str) -> Tuple[str, int]:
    if not text:
        return text or "", 0
    count = 0

    def _sub(group: str):
        def repl(match: "re.Match[str]") -> str:
            nonlocal count
            span = match.span(0 if group == "0" else group)
            if span[0] < 0:
                return match.group(0)
            count += 1
            start = match.span(0)[0]
            whole = match.group(0)
            return whole[: span[0] - start] + REDACTED + whole[span[1] - start:]
        return repl

    for _name, pattern, group in _COMPILED:
        text = pattern.sub(_sub(group), text)
    return text, count


def clip(text: str) -> str:
    if len(text) <= MAX_SIDE_CHARS:
        return text
    head = MAX_SIDE_CHARS // 3
    return text[:head] + _CUT + text[-(MAX_SIDE_CHARS - head - len(_CUT)):]


def clean_prompt(text: str) -> str:
    """The developer's own words: injected blocks and client notices removed."""
    text = _INJECTED_BLOCK.sub("", text or "").strip()
    if any(text.startswith(p) for p in _INJECTED_PREFIXES):
        return ""
    return text


@dataclass
class Turn:
    turn_id: str
    at: str
    user: str
    assistant: str


@dataclass
class Session:
    client: str
    session_id: str
    cwd: str = ""
    branch: str = ""
    turns: Optional[List[Turn]] = None


def _iter_json_lines(path: Path) -> Iterable[Dict[str, Any]]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                yield value


def _text_blocks(content: Any, kinds: Tuple[str, ...]) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n\n".join(
        str(block.get("text") or "") for block in content
        if isinstance(block, dict) and block.get("type") in kinds and block.get("text")
    )


def read_claude_transcript(path: Path) -> Session:
    """Turns of one Claude Code transcript (~/.claude/projects/<slug>/<id>.jsonl).

    A turn starts at a prompt a person typed (origin.kind == "human", or, in
    transcripts written before that field existed, a non-meta user message that is
    not a tool result) and collects every text block the agent wrote until the next
    one. Subagent (sidechain) lines, thinking, tool calls and results are skipped.
    """
    session = Session(client="claude_code", session_id=path.stem, turns=[])
    current: Optional[Turn] = None
    for entry in _iter_json_lines(path):
        if entry.get("isSidechain"):
            continue
        session.cwd = session.cwd or str(entry.get("cwd") or "")
        if entry.get("gitBranch"):
            session.branch = str(entry["gitBranch"])
        kind = entry.get("type")
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        content = message.get("content")
        if kind == "user":
            if entry.get("isMeta"):
                continue
            if isinstance(content, list) and any(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            origin = entry.get("origin")
            if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
                continue
            prompt = clean_prompt(_text_blocks(content, ("text",)))
            if not prompt:
                continue
            current = Turn(
                turn_id=str(entry.get("uuid") or entry.get("promptId") or len(session.turns)),
                at=str(entry.get("timestamp") or ""), user=prompt, assistant="")
            session.turns.append(current)
        elif kind == "assistant" and current is not None:
            text = _text_blocks(content, ("text",)).strip()
            if text:
                current.assistant = f"{current.assistant}\n\n{text}".strip()
    return session


def read_codex_transcript(path: Path) -> Session:
    """Turns of one Codex rollout (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl).

    Turns are delimited by task_started; the prompt is the user message's typed
    text (AGENTS.md and environment context blocks skipped), the reply is every
    assistant message (commentary and final answer).
    """
    session = Session(client="codex", session_id="", turns=[])
    current: Optional[Turn] = None
    for entry in _iter_json_lines(path):
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        kind = entry.get("type")
        if kind == "session_meta":
            session.session_id = str(payload.get("id") or "")
            session.cwd = str(payload.get("cwd") or "")
            git = payload.get("git") if isinstance(payload.get("git"), dict) else {}
            session.branch = str(git.get("branch") or "")
        elif kind == "event_msg" and payload.get("type") == "task_started":
            current = Turn(turn_id=str(payload.get("turn_id") or len(session.turns)),
                           at=str(entry.get("timestamp") or ""), user="", assistant="")
            session.turns.append(current)
        elif kind == "response_item" and payload.get("type") == "message" and current is not None:
            role = payload.get("role")
            if role == "user":
                parts = [clean_prompt(str(c.get("text") or ""))
                         for c in payload.get("content") or []
                         if isinstance(c, dict) and c.get("type") == "input_text"]
                prompt = "\n\n".join(p for p in parts if p)
                if prompt:
                    current.user = f"{current.user}\n\n{prompt}".strip()
            elif role == "assistant":
                text = _text_blocks(payload.get("content"), ("output_text",)).strip()
                if text:
                    current.assistant = f"{current.assistant}\n\n{text}".strip()
    session.session_id = session.session_id or path.stem
    session.turns = [t for t in session.turns if t.user]
    return session


# ── Local state: what was sent, what waits ──────────────────────────────

class CaptureState:
    """~/.config/jackdaw/capture-state.json — shared by every client's hooks."""

    def __init__(self, path: Path):
        self.path = path
        self.data: Dict[str, Any] = {"sent": {}, "pending": [], "notice": {}, "cursor_prompts": {}}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update({k: loaded[k] for k in self.data if k in loaded})
        except (OSError, ValueError):
            pass

    def sent_ids(self, key: str) -> set:
        return set(self.data["sent"].get(key) or [])

    def mark_sent(self, key: str, ids: Iterable[str]) -> None:
        sent = self.data["sent"]
        merged = list(dict.fromkeys([*(sent.pop(key, None) or []), *ids]))[-SENT_IDS_PER_SESSION:]
        sent[key] = merged  # re-inserted last: the dict is oldest-first
        while len(sent) > SESSIONS_REMEMBERED:
            sent.pop(next(iter(sent)))

    def save(self) -> None:
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass


def session_key(client: str, session_id: str) -> str:
    return f"{client}:{session_id}"


def prepare(turn: Turn) -> Tuple[Dict[str, str], int]:
    user, n1 = redact_secrets(turn.user)
    assistant, n2 = redact_secrets(turn.assistant)
    return {"turn_id": turn.turn_id[:200], "at": turn.at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "user": clip(user.strip()), "assistant": clip(assistant.strip())}, n1 + n2


def repo_info(cwd: str, branch: str) -> Optional[Dict[str, str]]:
    if not cwd:
        return None
    root = Path(cwd)
    for candidate in [root, *root.parents]:
        if (candidate / ".git").exists():
            root = candidate
            break
    name = root.name
    # A Claude Code / Codex worktree lives inside the repo it belongs to.
    if ".claude" in root.parts or ".codex" in root.parts:
        parts = root.parts
        anchor = parts.index(".claude") if ".claude" in parts else parts.index(".codex")
        name = parts[anchor - 1] if anchor > 0 else name
    info = {"name": name[:200], **({"branch": branch[:200]} if branch else {})}
    ref = repository_ref(str(root))
    if ref:
        info["ref"] = ref
    return info


_REPOSITORY_REFS: Dict[str, Optional[str]] = {}


def repository_ref(root: str) -> Optional[str]:
    """The repository's identity, the same hash the task workflow and the context hook
    send (jackdaw_workflow.project_reference): stable across worktrees and clones, never
    a URL or path. Jackdaw stamps it on the session's memory lines so one repository's
    rules are not served in another. Cached per root; None when it can't be computed."""
    if root not in _REPOSITORY_REFS:
        try:
            import jackdaw_workflow
            value = jackdaw_workflow.project_reference(root)
        except Exception:  # noqa: BLE001 - a session is captured with or without it
            value = None
        _REPOSITORY_REFS[root] = value if isinstance(value, str) and re.fullmatch(
            r"[0-9a-f]{64}", value or "") else None
    return _REPOSITORY_REFS[root]


Sender = Callable[[Dict[str, Any]], Tuple[int, Dict[str, Any]]]


def send_session(session: Session, state: CaptureState, send: Sender,
                 *, only_unsent: bool = True) -> Dict[str, Any]:
    """Queue the session's unsent turns, then send everything waiting.

    Turns are queued as the local queue has room and sent before more are queued,
    so a session (or an import) longer than PENDING_LIMIT is sent whole: queued all
    at once, its first turns were cut to fit the queue before anything was sent.
    On a failure the turns not yet queued stay unsent; the next run (or import)
    finds them again, since only sent turns are remembered.

    Returns {"sent": n, "waiting": n, "status": http status of the last attempt or 0,
    "error": code or ""}. ``waiting`` counts the queued turns and the unqueued
    rest. Nothing here raises.
    """
    key = session_key(session.client, session.session_id)
    sent = state.sent_ids(key) if only_unsent else set()
    queued_ids = {(p.get("session"), p.get("turn", {}).get("turn_id")) for p in state.data["pending"]}
    fresh: List[Dict[str, Any]] = []
    for turn in session.turns or []:
        if turn.turn_id in sent or (key, turn.turn_id) in queued_ids:
            continue
        if not (turn.user or turn.assistant):
            continue
        payload, _n = prepare(turn)
        fresh.append({
            "session": key, "client": session.client, "session_id": session.session_id,
            "repo": repo_info(session.cwd, session.branch), "turn": payload,
        })
    total = {"sent": 0, "waiting": 0, "status": 0, "error": ""}
    # A flush without an error empties the queue, so every round makes room; the
    # bound only guards against a sender that breaks that.
    for _ in range(len(fresh) // PENDING_LIMIT + 2):
        room = max(0, PENDING_LIMIT - len(state.data["pending"]))
        state.data["pending"].extend(fresh[:room])
        fresh = fresh[room:]
        step = flush(state, send)
        total.update(status=step["status"], error=step["error"])
        total["sent"] += step["sent"]
        if step["error"] or not fresh:
            break
    total["waiting"] = len(state.data["pending"]) + len(fresh)
    return total


def flush(state: CaptureState, send: Sender) -> Dict[str, Any]:
    result = {"sent": 0, "waiting": 0, "status": 0, "error": ""}
    pending: List[Dict[str, Any]] = list(state.data["pending"])
    remaining: List[Dict[str, Any]] = []
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in pending:
        groups.setdefault(item["session"], []).append(item)
    for key, items in groups.items():
        for start in range(0, len(items), MAX_TURNS_PER_REQUEST):
            chunk = items[start:start + MAX_TURNS_PER_REQUEST]
            if result["error"]:
                remaining.extend(chunk)
                continue
            body = {"client": chunk[0]["client"], "session_id": chunk[0]["session_id"],
                    "turns": [c["turn"] for c in chunk]}
            if chunk[0].get("repo"):
                body["repo"] = chunk[0]["repo"]
            status, response = send(body)
            result["status"] = status
            if status == 200:
                state.mark_sent(key, [c["turn"]["turn_id"] for c in chunk])
                result["sent"] += len(chunk)
            elif status in (400, 413, 422):
                # The server will never accept these; keep the queue moving.
                state.mark_sent(key, [c["turn"]["turn_id"] for c in chunk])
            else:
                error = response.get("error") if isinstance(response, dict) else None
                result["error"] = (error or {}).get("code") if isinstance(error, dict) else ""
                result["error"] = result["error"] or f"http_{status or 'unreachable'}"
                remaining.extend(chunk)
    state.data["pending"] = remaining[-PENDING_LIMIT:]
    result["waiting"] = len(state.data["pending"])
    return result


# ── Finding a repository's past sessions (capture-history) ──────────────

def claude_slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def claude_transcripts_for(repo_root: Path, projects_dir: Path) -> List[Path]:
    """Claude Code transcripts of this repo and of worktrees inside it."""
    slug = claude_slug(str(repo_root))
    if not projects_dir.is_dir():
        return []
    out = []
    for folder in projects_dir.iterdir():
        # A worktree inside the repo: /repo/.claude/worktrees/x -> <slug>--claude-worktrees-x.
        # A sibling checkout (/repo-release) is a different repository and is left out.
        if folder.is_dir() and (folder.name == slug
                                or folder.name.startswith(slug + "--claude-worktrees-")):
            out.extend(sorted(folder.glob("*.jsonl")))
    return out


def codex_transcripts_for(repo_root: Path, sessions_dir: Path) -> List[Path]:
    out = []
    if not sessions_dir.is_dir():
        return out
    root = str(repo_root)
    for path in sorted(sessions_dir.rglob("rollout-*.jsonl")):
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                first = json.loads(handle.readline() or "{}")
        except (OSError, ValueError):
            continue
        cwd = str((first.get("payload") or {}).get("cwd") or "") if isinstance(first, dict) else ""
        if cwd == root or cwd.startswith(root + os.sep):
            out.append(path)
    return out


# ── Importing a tool's own memory notes (import-memory) ─────────────────

# A note longer than one stored message is split at paragraph breaks, so a long
# note reaches Jackdaw whole instead of losing its middle to the per-message cut.
NOTE_PART_CHARS = MAX_SIDE_CHARS - 2_000  # room for the note's header
_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def _frontmatter_value(block: str, key: str) -> str:
    match = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", block, re.M)
    return match.group(1).strip().strip('"').strip("'") if match else ""


def _split_note(text: str) -> List[str]:
    if len(text) <= NOTE_PART_CHARS:
        return [text]
    parts, current = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        while len(paragraph) > NOTE_PART_CHARS:
            if current:
                parts.append(current)
                current = ""
            parts.append(paragraph[:NOTE_PART_CHARS])
            paragraph = paragraph[NOTE_PART_CHARS:]
        if current and len(current) + len(paragraph) + 2 > NOTE_PART_CHARS:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        parts.append(current)
    return parts


def read_memory_notes(folder: Path, *, client: str, label: str, session_id: str) -> Session:
    """A folder of memory notes (Claude Code's memory/*.md, Codex's memories/*.md) as
    assistant-only turns: one per note (or per part of a long one), dated by the
    note's own ``modified`` date, else the file's. The index (MEMORY.md) is skipped:
    it only points at the notes."""
    session = Session(client=client, session_id=session_id, turns=[])
    for path in sorted(folder.glob("*.md")):
        if path.name.upper() == "MEMORY.MD" or not path.is_file():
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = _FRONTMATTER.match(raw)
        meta = match.group(1) if match else ""
        body = raw[match.end():] if match else raw
        name = _frontmatter_value(meta, "name") or path.stem
        description = _frontmatter_value(meta, "description")
        modified = _frontmatter_value(meta, "modified")
        if not re.match(r"\d{4}-\d{2}-\d{2}", modified):
            modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))
        parts = _split_note(body.strip())
        for index, part in enumerate(parts):
            header = f"{label} \"{name}\""
            if description:
                header += f" ({description})"
            if len(parts) > 1:
                header += f", part {index + 1} of {len(parts)}"
            header += f", last updated {modified[:10]}:"
            session.turns.append(Turn(
                turn_id=f"{path.name}#{index}" if len(parts) > 1 else path.name,
                at=modified, user="", assistant=f"{header}\n\n{part}".strip()))
    return session


def claude_memory_dir(repo_root: Path, projects_dir: Path) -> Path:
    return projects_dir / claude_slug(str(repo_root)) / "memory"


def to_dict(session: Session) -> Dict[str, Any]:
    return {**asdict(session), "turns": [asdict(t) for t in session.turns or []]}
