#!/usr/bin/env python3
"""Import new P-065 Codex prompts and submit them once per scheduled run."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import import_codex_session as importer
except ModuleNotFoundError:
    from scripts import import_codex_session as importer

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / ".ai-log"
STATE_FILE = LOG_DIR / "auto_sync_codex.json"
DB_FILE = Path.home() / ".codex" / "state_5.sqlite"


def existing_ids() -> set[str]:
    ids = importer.archived_ids(LOG_DIR)
    for entry in importer.read_entries(LOG_DIR / "session.jsonl"):
        if entry.get("entry_id"):
            ids.add(entry["entry_id"])
    return ids


def recent_hook_entries() -> dict[tuple[str, str], list[datetime]]:
    """Avoid sending the same prompt twice if the Codex project hook also fires."""
    paths = [LOG_DIR / "session.jsonl", *(LOG_DIR / "archive").glob("*.jsonl")]
    seen: dict[tuple[str, str], list[datetime]] = {}
    for path in paths:
        for entry in importer.read_entries(path):
            if entry.get("tool") != "codex" or entry.get("event") != "UserPromptSubmit":
                continue
            key = (str(entry.get("session_id") or ""), str(entry.get("prompt") or ""))
            if not all(key):
                continue
            try:
                timestamp = datetime.fromisoformat(entry["ts"])
            except (KeyError, ValueError):
                continue
            seen.setdefault(key, []).append(timestamp)
    return seen


def new_entries(since: datetime, db_file: Path = DB_FILE) -> list[dict]:
    if not db_file.exists():
        return []
    logged = existing_ids()
    hook_entries = recent_hook_entries()
    entries = []
    con = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        columns = {row[1] for row in con.execute("PRAGMA table_info(threads)")}
        if not {"id", "cwd", "git_origin_url", "rollout_path"}.issubset(columns):
            raise RuntimeError("Codex thread database has an unsupported schema")
        source_field = ", source" if "source" in columns else ", ''"
        updated_filter = " AND updated_at >= ?" if "updated_at" in columns else ""
        parameters = [importer.P065_ORIGIN, "%P-065%"]
        if updated_filter:
            parameters.append(int(since.timestamp()))
        rows = con.execute(
            "SELECT id, cwd, git_origin_url, rollout_path" + source_field + " FROM threads "
            "WHERE git_origin_url=? AND cwd LIKE ?" + updated_filter,
            parameters,
        ).fetchall()
        for thread_id, cwd, origin, rollout_path, source in rows:
            if not importer.human_thread_source(source):
                continue
            if not importer.allowed_cwd(str(cwd or ""), ROOT):
                continue
            if origin != importer.P065_ORIGIN or not rollout_path:
                continue
            rollout = Path(str(rollout_path).removeprefix("\\\\?\\"))
            if not rollout.is_file():
                continue
            for item_id, turn_id, timestamp_text, prompt, model in importer.rollout_user_messages_with_models(rollout):
                try:
                    timestamp = datetime.fromisoformat(timestamp_text.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=timezone.utc)
                if timestamp < since or not prompt:
                    continue
                entry_id = importer.entry_id(thread_id, item_id, timestamp_text)
                if entry_id in logged:
                    continue
                key = (thread_id, prompt[:1000])
                if any(abs((timestamp - seen_at).total_seconds()) < 60
                       for seen_at in hook_entries.get(key, [])):
                    continue
                logged.add(entry_id)
                entries.append({
                    "ts": timestamp.astimezone(importer.VN_TZ).isoformat(),
                    "tool": "codex",
                    "event": "UserPromptSubmit",
                    "entry_id": entry_id,
                    "session_id": thread_id,
                    "model": model,
                    "repo": "P-065",
                    "branch": "",
                    "commit": "",
                    "student": importer.git("git config user.email"),
                    "prompt": prompt[:1000],
                    "turn_id": turn_id,
                    "transcript_path": "",
                })
    finally:
        con.close()
    return entries


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backfill-minutes", type=int, default=0,
                        help="Import recent prompts on first enable only")
    args = parser.parse_args()
    os.chdir(ROOT)
    LOG_DIR.mkdir(exist_ok=True)
    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        since = datetime.fromisoformat(state["enabled_at"])
    else:
        since = datetime.now(timezone.utc) - timedelta(minutes=max(0, args.backfill_minutes))
        if not args.dry_run:
            STATE_FILE.write_text(json.dumps({"enabled_at": since.isoformat()}) + "\n", encoding="utf-8")
    entries = new_entries(since)
    if args.dry_run:
        print(f"[ai-log] {len(entries)} new P-065 Codex prompt(s) would be sent.")
        return 0
    if entries:
        with (LOG_DIR / "session.jsonl").open("a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"[ai-log] Imported {len(entries)} new P-065 Codex prompt(s).")
    if (LOG_DIR / "session.jsonl").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "submit_log.py")], cwd=ROOT, check=False)
    return 0


if __name__ == "__main__":
    if sys.stdout is None or sys.stderr is None:
        LOG_DIR.mkdir(exist_ok=True)
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        sys.stderr = open(LOG_DIR / "auto_sync_codex_errors.log", "a", encoding="utf-8")
    raise SystemExit(main())
