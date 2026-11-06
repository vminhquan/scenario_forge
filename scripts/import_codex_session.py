#!/usr/bin/env python3
"""Import user prompts from a Codex session into the local AI log."""
import argparse
from bisect import bisect_right
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

VN_TZ = timezone(timedelta(hours=7))
P065_ORIGIN = "https://github.com/AI20K-Build-Phase-Cohort-4/P-065.git"

if sys.platform == "win32":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def git(command: str) -> str:
    try:
        return subprocess.check_output(
            command, shell=True, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return ""


def repo_root() -> Path:
    value = git("git rev-parse --show-toplevel")
    return Path(value).resolve() if value else Path.cwd().resolve()


def allowed_cwd(value: str, root: Path) -> bool:
    try:
        normalized = value.removeprefix("\\\\?\\")
        Path(normalized).resolve().relative_to(root)
        return True
    except (ValueError, OSError):
        return False


def thread_metadata(con: sqlite3.Connection, thread_id: str) -> dict:
    columns = {row[1] for row in con.execute("PRAGMA table_info(threads)")}
    if not columns:
        raise SystemExit("Codex DB has no threads table")
    key = "thread_id" if "thread_id" in columns else "id"
    fields = [name for name in (key, "title", "cwd", "git_origin_url", "rollout_path", "source") if name in columns]
    row = con.execute(
        f"SELECT {', '.join(fields)} FROM threads WHERE {key}=? LIMIT 1",
        (thread_id,),
    ).fetchone()
    if not row:
        raise SystemExit(f"Codex thread not found: {thread_id}")
    return dict(zip(fields, row))


def user_text(item_json: str) -> str:
    item = json.loads(item_json)
    content = item.get("content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        return "\n".join(part for part in parts if part).strip()
    return ""


def clean_rollout_prompt(text: str) -> str:
    """Remove Codex-injected context while retaining the user's request."""
    text = text.strip()
    if text.startswith("# AGENTS.md instructions for "):
        return ""
    if text.startswith("<send_user_message_question_reply>"):
        # This envelope contains a real human answer, but the IDs are app metadata.
        raw = text.split(">", 1)[1].split("</send_user_message_question_reply>", 1)[0]
        try:
            replies = json.loads(raw)
            return "\n\n".join(
                f"{reply.get('question', '').strip()}\n{reply['answer'].strip()}".strip()
                for reply in replies if isinstance(reply, dict)
                and isinstance(reply.get("answer"), str) and reply["answer"].strip()
            )
        except (ValueError, TypeError):
            return ""  # Do not guess at an unreadable human answer.
    if "# My request:" in text:
        text = text.split("# My request:", 1)[1]
    for tag in ("recommended_plugins", "environment_context", "external_codex_apps_open_page", "in-app-browser-context"):
        text = re.sub(rf"<{tag}\b[^>]*>.*?</{tag}>", "", text, flags=re.DOTALL)
    return text.strip()


def human_thread_source(source: str) -> bool:
    """Unknown legacy source is allowed; explicit internal agents are not humans."""
    return "subagent" not in str(source or "").lower()


def entry_id(thread_id: str, item_id: str, timestamp: str) -> str:
    if not item_id and not timestamp:
        raise ValueError("A source message needs an ID or timestamp")
    return f"codex-{thread_id}-{item_id or timestamp}"


def rollout_user_messages_with_models(path: Path) -> list[tuple[str, str, str, str, str]]:
    messages = []
    contexts = []
    if not path.is_file():
        return messages
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = record.get("payload") or {}
            if record.get("type") == "session_meta" and not human_thread_source(payload.get("source", "")):
                return []
            if record.get("type") == "turn_context" and payload.get("model"):
                contexts.append((record.get("timestamp", ""), str(payload["model"])))
                continue
            if record.get("type") != "response_item" or payload.get("role") != "user":
                continue
            parts = payload.get("content") or []
            text = "\n".join(
                part.get("text", "")
                for part in parts
                if isinstance(part, dict) and part.get("type") == "input_text"
            )
            text = clean_rollout_prompt(text)
            if text:
                messages.append((payload.get("id", ""), payload.get("id", ""), record.get("timestamp", ""), text))
    contexts.sort()
    context_times = [timestamp for timestamp, _ in contexts]
    with_models = []
    for item_id, turn_id, timestamp, text in messages:
        index = bisect_right(context_times, timestamp) - 1
        if index < 0 and contexts:
            # The first user message can precede its turn_context by milliseconds.
            index = 0
        model = contexts[index][1] if index >= 0 else ""
        if model == "codex-auto-review":
            continue
        with_models.append((item_id, turn_id, timestamp, text, model))
    return with_models


def rollout_user_messages(path: Path) -> list[tuple[str, str, str, str]]:
    """Backward-compatible four-field view used by existing import callers."""
    return [row[:4] for row in rollout_user_messages_with_models(path)]


def read_entries(log_file: Path) -> list[dict]:
    entries: list[dict] = []
    if not log_file.exists():
        return entries
    with log_file.open(encoding="utf-8-sig") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


def archived_ids(log_dir: Path) -> set[str]:
    ids: set[str] = set()
    archive_dir = log_dir / "archive"
    if not archive_dir.exists():
        return ids
    for path in archive_dir.glob("*.jsonl"):
        for entry in read_entries(path):
            if entry.get("entry_id"):
                ids.add(entry["entry_id"])
    return ids


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--thread-id", required=True)
    parser.add_argument(
        "--db",
        default=os.path.expanduser("~/.codex/state_5.sqlite"),
    )
    parser.add_argument("--log-dir", default=os.environ.get("AI_LOG_DIR", ".ai-log"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--since", help="Only source prompts at/after an ISO timestamp")
    args = parser.parse_args()

    log_dir = Path(args.log_dir)
    log_file = log_dir / "session.jsonl"
    archived = archived_ids(log_dir)
    logged = archived | {
        entry.get("entry_id")
        for entry in read_entries(log_file)
        if entry.get("entry_id")
    }

    con = sqlite3.connect(f"file:{Path(args.db).resolve().as_posix()}?mode=ro", uri=True)
    metadata = thread_metadata(con, args.thread_id)
    cwd = str(metadata.get("cwd") or "")
    origin = str(metadata.get("git_origin_url") or "").rstrip("/")
    print(f"title: {metadata.get('title', '')}")
    print(f"cwd: {cwd}")
    print(f"origin: {origin}")
    if not allowed_cwd(cwd, repo_root()) or origin != P065_ORIGIN:
        con.close()
        raise SystemExit("Refusing import: thread cwd/origin is outside P-065")
    if not human_thread_source(metadata.get("source", "")):
        con.close()
        raise SystemExit("Refusing import: internal agent/reviewer is not a human session")
    repo = "P-065"
    rollout = str(metadata.get("rollout_path") or "").replace("\\\\?\\", "")
    if "rollout_path" in metadata and rollout:
        rows = rollout_user_messages_with_models(Path(rollout))
    elif con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='thread_items'").fetchone():
        rows = [
            (item_id, turn_id, datetime.fromtimestamp(created_at_ms / 1000, timezone.utc).isoformat(), user_text(raw), "")
            for item_id, turn_id, created_at_ms, raw in con.execute(
                "SELECT item_id, turn_id, created_at_ms, item_json FROM thread_items WHERE thread_id=? AND item_type='userMessage' ORDER BY created_at_ms",
                (args.thread_id,),
            )
        ]
    else:
        rows = []
    con.close()

    entries = []
    for item_id, turn_id, timestamp_text, raw, model in rows:
        prompt = clean_rollout_prompt(raw)
        if not prompt or not timestamp_text or model == "codex-auto-review":
            continue
        try:
            timestamp = datetime.fromisoformat(timestamp_text.replace("Z", "+00:00")).astimezone(VN_TZ).isoformat()
        except ValueError:
            continue  # Never replace an unknown historical time with now.
        if args.since and datetime.fromisoformat(timestamp) < datetime.fromisoformat(args.since.replace("Z", "+00:00")):
            continue
        source_id = entry_id(args.thread_id, item_id, timestamp_text)
        if source_id in logged:
            continue
        logged.add(source_id)
        entries.append({
            "ts": timestamp,
            "tool": "codex",
            "event": "UserPromptSubmit",
            "entry_id": source_id,
            "session_id": args.thread_id,
            "model": model,
            "repo": repo,
            # The current checkout is not evidence of the historical prompt's ref.
            "branch": "",
            "commit": "",
            "student": git("git config user.email"),
            "prompt": prompt[:1000],
            "turn_id": turn_id,
            "transcript_path": "",
        })

    if entries:
        print(f"prompt preview ({len(entries)}):")
        for entry in entries:
            preview = entry["prompt"][:120].replace("\n", " ")
            print(f"  session={entry['session_id']} timestamp={entry['ts']} prompt={preview}")
    if entries and not args.dry_run:
        log_dir.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    action = "Would import" if args.dry_run else "Imported"
    print(f"{action} {len(entries)} prompt(s) from {len(rows)} user message(s).")


if __name__ == "__main__":
    main()
