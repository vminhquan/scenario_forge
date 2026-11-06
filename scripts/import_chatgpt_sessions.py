#!/usr/bin/env python3
"""Import P-065 GitHub Copilot Chat prompts (NOT ChatGPT web/app)."""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

VN_TZ = timezone(timedelta(hours=7))
P065_ORIGIN = "https://github.com/AI20K-Build-Phase-Cohort-4/P-065.git"
DEFAULT_DB = Path.home() / "AppData/Roaming/Code/User/globalStorage/github.copilot-chat/session-store.db"

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def read_entries(log_file: Path) -> list[dict]:
    if not log_file.exists():
        return []
    entries = []
    for line in log_file.read_text(encoding="utf-8-sig").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            entries.append(value)
    return entries


def logged_ids(log_dir: Path) -> set[str]:
    paths = [log_dir / "session.jsonl", *((log_dir / "archive").glob("*.jsonl") if (log_dir / "archive").exists() else [])]
    return {entry["entry_id"] for path in paths for entry in read_entries(path) if entry.get("entry_id")}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def select_sessions(con: sqlite3.Connection, session_ids: list[str]) -> list[tuple]:
    params = ["%P-065%", P065_ORIGIN]
    where = "(cwd LIKE ? OR repository = ?) AND agent_name = 'GitHub Copilot Chat'"
    if session_ids:
        marks = ",".join("?" for _ in session_ids)
        where = f"id IN ({marks}) AND {where}"
        params = session_ids + params
    return con.execute(
        f"SELECT id, summary, cwd, repository, created_at, updated_at FROM sessions WHERE {where} ORDER BY updated_at",
        params,
    ).fetchall()


def parse_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(VN_TZ).isoformat()
    except ValueError:
        return datetime.now(VN_TZ).isoformat()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--session-id", action="append", default=[])
    parser.add_argument("--log-dir", default=os.environ.get("AI_LOG_DIR", ".ai-log"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    log_dir = Path(args.log_dir)
    existing = logged_ids(log_dir)
    con = sqlite3.connect(args.db)
    sessions = select_sessions(con, args.session_id)
    entries = []
    for session_id, summary, cwd, repository, created_at, updated_at in sessions:
        turns = con.execute(
            "SELECT turn_index, timestamp, user_message FROM turns WHERE session_id=? AND user_message IS NOT NULL AND trim(user_message) != '' ORDER BY turn_index",
            (session_id,),
        ).fetchall()
        for turn_index, timestamp, prompt in turns:
            entry_id = f"copilot-{session_id}-{turn_index:05d}"
            legacy_id = f"chatgpt-{session_id}-{turn_index:05d}"
            if entry_id in existing or legacy_id in existing:
                continue
            entries.append({
                "ts": parse_time(timestamp or created_at),
                "tool": "copilot",
                "event": "UserPromptSubmit",
                "entry_id": entry_id,
                "session_id": session_id,
                "model": "",
                "repo": "P-065",
                "branch": "",
                "commit": "",
                "student": "",
                "prompt": prompt[:1000],
                "response_summary": "",
                "source_session_summary": summary or "",
                "source_cwd": cwd,
                "source_repository": repository,
            })
    con.close()

    print(f"Copilot Chat preview (not ChatGPT web/app): {len(entries)} prompt(s) from {len(sessions)} P-065 session(s)")
    for entry in entries[:50]:
        print(f"  session={entry['session_id']} timestamp={entry['ts']} prompt={entry['prompt'][:120].replace(chr(10), ' ')}")
    if args.dry_run or not entries:
        return
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "session.jsonl").open("a", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"Imported {len(entries)} Copilot Chat prompt(s).")


if __name__ == "__main__":
    main()
