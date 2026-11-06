#!/usr/bin/env python3
"""
Unified AI log sync — one command to rule them all.

Usage:
    python scripts/sync_ai_log.py                  # Show explicit tool workflows
  python scripts/sync_ai_log.py chatgpt "prompt"  # Quick-log ChatGPT prompt
  python scripts/sync_ai_log.py codex <thread-id>  # Import Codex session
  python scripts/sync_ai_log.py antigravity <id>   # Import Antigravity conversation
  python scripts/sync_ai_log.py clip               # Log from clipboard
  python scripts/sync_ai_log.py status              # Show log summary
  python scripts/sync_ai_log.py submit              # Push logs to server

Shortcut: ailog.cmd (at repo root) wraps this script.
"""
import argparse
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

VN_TZ = timezone(timedelta(hours=7))
SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent

# Fix Windows console encoding
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def git(cmd: str) -> str:
    try:
        return subprocess.check_output(
            cmd.split(), shell=False, text=True,
            stderr=subprocess.DEVNULL, cwd=REPO_ROOT,
        ).strip()
    except Exception:
        return ""


def run_script(script_name: str, *args: str, stdin_data: str = "") -> int:
    """Run a sibling script and return its exit code."""
    cmd = [sys.executable, str(SCRIPTS_DIR / script_name), *args]
    try:
        proc = subprocess.run(
            cmd, cwd=REPO_ROOT, text=True,
            input=stdin_data if stdin_data else None,
            capture_output=False,
        )
        return proc.returncode
    except Exception as e:
        print(f"  ⚠️  Lỗi khi chạy {script_name}: {e}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# Subcommand: auto (default)
# ---------------------------------------------------------------------------

def cmd_auto(args: argparse.Namespace) -> None:
    print("Chọn workflow cụ thể: `ailog codex list` hoặc `ailog antigravity list`.")


# ---------------------------------------------------------------------------
# Subcommand: chatgpt / manual
# ---------------------------------------------------------------------------

def cmd_chatgpt(args: argparse.Namespace) -> None:
    """Log nhanh một prompt ChatGPT (hoặc tool web khác)."""
    tool = getattr(args, "manual_tool", None) or "chatgpt"
    prompt = args.prompt

    if not prompt:
        # Interactive mode
        prompt = input("📝 Nhập prompt đã hỏi trên ChatGPT: ").strip()
        if not prompt:
            print("❌ Prompt trống. Hủy.", file=sys.stderr)
            sys.exit(1)

    cli_args = ["--tool", tool, "--prompt", prompt]
    if hasattr(args, "model") and args.model:
        cli_args.extend(["--model", args.model])

    run_script("log_manual.py", *cli_args)


# ---------------------------------------------------------------------------
# Subcommand: codex
# ---------------------------------------------------------------------------

def cmd_codex(args: argparse.Namespace) -> None:
    """Import session Codex CLI từ SQLite."""
    thread_id = args.thread_id
    if thread_id in ("import-all", "preview-all"):
        db_path = Path.home() / ".codex" / "state_5.sqlite"
        if not db_path.exists():
            print(f"Không tìm thấy Codex DB tại {db_path}", file=sys.stderr)
            return
        con = __import__("sqlite3").connect(db_path)
        rows = con.execute(
            "SELECT id FROM threads WHERE (cwd LIKE '%P-065%' OR git_origin_url=?) AND source NOT LIKE '%subagent%' ORDER BY updated_at_ms",
            ("https://github.com/AI20K-Build-Phase-Cohort-4/P-065.git",),
        ).fetchall()
        con.close()
        for (candidate,) in rows:
            cli_args = ["--thread-id", candidate]
            if args.since:
                cli_args.extend(["--since", args.since])
            if thread_id == "preview-all":
                cli_args.append("--dry-run")
            run_script("import_codex_session.py", *cli_args)
        return
    if thread_id in ("list", "preview", "import"):
        if thread_id == "list":
            thread_id = ""
        else:
            if not args.extra:
                print(f"Usage: ailog codex {thread_id} <thread-id>", file=sys.stderr)
                return
            thread_id = args.extra

    if not thread_id:
        # Try to list recent threads
        db_path = Path.home() / ".codex" / "state_5.sqlite"
        if db_path.exists():
            _list_codex_threads(db_path)
        else:
            print(f"❌ Không tìm thấy Codex DB tại {db_path}", file=sys.stderr)
        return

    cli_args = ["--thread-id", thread_id]
    if args.since:
        cli_args.extend(["--since", args.since])
    if args.thread_id == "preview" or args.dry_run:
        cli_args.append("--dry-run")
    raise SystemExit(run_script("import_codex_session.py", *cli_args))


def _list_codex_threads(db_path: Path) -> None:
    """Show recent Codex threads for the user to pick."""
    try:
        import sqlite3
        con = sqlite3.connect(str(db_path))
        rows = con.execute(
            "SELECT id, title, cwd, git_origin_url, has_user_event "
            "FROM threads WHERE (cwd LIKE '%P-065%' OR git_origin_url=?) AND source NOT LIKE '%subagent%' "
            "ORDER BY updated_at_ms DESC LIMIT 10",
            ("https://github.com/AI20K-Build-Phase-Cohort-4/P-065.git",),
        ).fetchall()
        con.close()

        if not rows:
            print("Không tìm thấy thread Codex nào.")
            return

        print("📋 10 thread Codex gần nhất:")
        print(f"  {'Thread ID':<40} {'Title':<24} {'CWD':<35} {'Has user':>8}")
        for tid, title, cwd, origin, has_user in rows:
            print(f"  {tid:<40} {str(title or '')[:24]:<24} {str(cwd or '')[:35]:<35} {has_user:>8}")
        print()
        print("Chạy: ailog codex <thread-id>")
    except Exception as e:
        print(f"⚠️  Lỗi đọc DB Codex: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Subcommand: antigravity
# ---------------------------------------------------------------------------

def cmd_antigravity(args: argparse.Namespace) -> None:
    """Import conversation Antigravity cụ thể."""
    conv_id = args.conv_id
    action = conv_id if conv_id in ("list", "preview", "import") else "import"
    if action != "import":
        conv_id = args.extra

    if not conv_id:
        # List recent conversations
        _list_antigravity_convs()
        return

    cli_args = ["--conv-id", conv_id, "--dry-run"]
    if action == "import":
        cli_args.remove("--dry-run")
    if args.all:
        cli_args.append("--all")
    run_script("log_antigravity.py", *cli_args)


def cmd_chatgpt_import(args: argparse.Namespace) -> None:
    if args.command == "chatgpt-import":
        raise SystemExit("Refusing: this source is Copilot Chat, not ChatGPT. Use `ailog copilot-import`. ChatGPT web/app requires verified source prompts.")
    print("This imports GitHub Copilot Chat only, not ChatGPT web/app.")
    cli_args = ["--dry-run"] if args.dry_run else []
    for session_id in args.session_id:
        cli_args.extend(["--session-id", session_id])
    run_script("import_chatgpt_sessions.py", *cli_args)


def _list_antigravity_convs() -> None:
    """Show recent Antigravity conversations."""
    brain_candidates = [
        Path.home() / ".gemini" / "antigravity-ide" / "brain",
        Path.home() / ".gemini" / "antigravity" / "brain",
    ]
    convs = []
    for brain in brain_candidates:
        if not brain.exists():
            continue
        for conv_dir in brain.iterdir():
            if not conv_dir.is_dir():
                continue
            transcript = (
                conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            )
            if not transcript.exists():
                continue
            try:
                mtime = transcript.stat().st_mtime
                size = transcript.stat().st_size
                # Count user inputs
                count = 0
                with open(transcript, encoding="utf-8") as f:
                    for line in f:
                        try:
                            entry = json.loads(line.strip())
                            if (entry.get("type") == "USER_INPUT"
                                    and entry.get("source") == "USER_EXPLICIT"):
                                count += 1
                        except Exception:
                            continue
                convs.append((conv_dir.name, mtime, size, count))
            except OSError:
                continue

    if not convs:
        print("Không tìm thấy conversation Antigravity nào.")
        return

    convs.sort(key=lambda x: x[1], reverse=True)
    print("📋 Conversations Antigravity gần nhất:")
    print(f"  {'Conversation ID':<40} {'Cập nhật lần cuối':<22} {'Prompts':>7}")
    print(f"  {'─' * 40} {'─' * 22} {'─' * 7}")
    for cid, mtime, size, count in convs[:15]:
        dt = datetime.fromtimestamp(mtime, VN_TZ)
        print(f"  {cid:<40} {dt.strftime('%Y-%m-%d %H:%M'):<22} {count:>7}")
    print()
    print("Chạy: ailog antigravity <conversation-id>")


# ---------------------------------------------------------------------------
# Subcommand: clip (clipboard quick-log)
# ---------------------------------------------------------------------------

def cmd_clip(args: argparse.Namespace) -> None:
    """Đọc prompt từ clipboard và ghi vào log."""
    tool = getattr(args, "clip_tool", None) or "chatgpt"

    # Read clipboard
    text = _read_clipboard()
    if not text:
        print("❌ Clipboard trống hoặc không đọc được.", file=sys.stderr)
        sys.exit(1)

    # Preview and confirm
    preview = text[:200].replace("\n", " ")
    if len(text) > 200:
        preview += "..."
    print(f"📋 Clipboard ({len(text)} ký tự):")
    print(f"   {preview}")
    print()

    confirm = input(f"Ghi vào AI log với tool={tool}? [Y/n] ").strip().lower()
    if confirm and confirm != "y":
        print("Hủy.")
        return

    run_script("log_manual.py", "--tool", tool, "--prompt", text[:1000])


def _read_clipboard() -> str:
    """Read text from system clipboard. Cross-platform."""
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                ["powershell", "-Command", "Get-Clipboard"],
                capture_output=True, text=True, timeout=5,
            )
            return result.stdout.strip()
        except Exception:
            pass
    else:
        # macOS / Linux
        for cmd in (["pbpaste"], ["xclip", "-selection", "clipboard", "-o"],
                    ["xsel", "--clipboard", "--output"]):
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    return result.stdout.strip()
            except Exception:
                continue
    return ""


# ---------------------------------------------------------------------------
# Subcommand: status
# ---------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> None:
    """Hiển thị tóm tắt AI log."""
    _show_summary(verbose=True)


def _show_summary(verbose: bool = False) -> None:
    """Print a summary of logged entries."""
    log_dir = REPO_ROOT / os.environ.get("AI_LOG_DIR", ".ai-log")
    session_file = log_dir / "session.jsonl"
    archive_dir = log_dir / "archive"

    # Count pending entries
    pending = _count_entries(session_file)

    # Count archived entries
    archived_total = 0
    archived_by_day: dict[str, int] = defaultdict(int)
    if archive_dir.exists():
        for f in sorted(archive_dir.glob("*.jsonl")):
            count = _count_entries(f)
            archived_total += count
            archived_by_day[f.stem] = count

    # Count by tool
    tool_counts: Counter = Counter()
    all_entries = _read_all_entries(session_file)
    if archive_dir.exists():
        for f in archive_dir.glob("*.jsonl"):
            all_entries.extend(_read_all_entries(f))
    for entry in all_entries:
        tool_counts[entry.get("tool", "unknown")] += 1

    total = pending + archived_total
    print(f"📊 AI Log Summary — {REPO_ROOT.name}")
    print(f"   Tổng entries: {total}  (pending: {pending}, đã gửi: {archived_total})")
    if tool_counts:
        print(f"   Theo tool: {', '.join(f'{t}={c}' for t, c in tool_counts.most_common())}")

    if verbose and archived_by_day:
        print()
        print("   📅 Theo ngày (đã gửi):")
        for day, count in sorted(archived_by_day.items(), reverse=True)[:7]:
            print(f"      {day}: {count} entries")

    if pending > 0:
        print()
        print(f"   💡 Có {pending} entries chưa gửi. Review rồi chạy `ailog submit`.")


def _count_entries(path: Path) -> int:
    if not path.exists():
        return 0
    count = 0
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                count += 1
    return count


def _read_all_entries(path: Path) -> list[dict]:
    entries = []
    if not path.exists():
        return entries
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            try:
                entries.append(json.loads(line.strip()))
            except (json.JSONDecodeError, ValueError):
                continue
    return entries


# ---------------------------------------------------------------------------
# Subcommand: submit
# ---------------------------------------------------------------------------

def cmd_submit(args: argparse.Namespace) -> None:
    entries = _read_all_entries(REPO_ROOT / os.environ.get("AI_LOG_DIR", ".ai-log") / "session.jsonl")
    print(f"Submit preview: {len(entries)} entries")
    for entry in entries[:10]:
        print(f"  tool={entry.get('tool', '')} session={entry.get('session_id', '')} prompt={entry.get('prompt', '')[:120].replace(chr(10), ' ')}")
    if not entries:
        return
    confirm = input("Send these entries now? Type YES to confirm: ").strip()
    if confirm != "YES":
        print("Canceled.")
        return
    raise SystemExit(run_script("submit_log.py"))


def cmd_clean(args: argparse.Namespace) -> None:
    log_dir = REPO_ROOT / os.environ.get("AI_LOG_DIR", ".ai-log")
    paths = [log_dir / "session.jsonl", *((log_dir / "archive").glob("*.jsonl") if (log_dir / "archive").exists() else [])]
    candidates = []
    for path in paths:
        for entry in _read_all_entries(path):
            if args.tool and entry.get("tool") != args.tool:
                continue
            if args.entry_id and entry.get("entry_id") != args.entry_id:
                continue
            candidates.append((path, entry))
    print(f"Clean preview: {len(candidates)} candidate(s)")
    for path, entry in candidates:
        print(f"  file={path} entry_id={entry.get('entry_id')} tool={entry.get('tool')} session={entry.get('session_id')} prompt={entry.get('prompt', '')[:120].replace(chr(10), ' ')}")
    if not args.apply or not candidates:
        return
    if args.confirm != "P065-CLEAN":
        print("Refusing clean apply: pass --confirm P065-CLEAN", file=sys.stderr)
        return
    by_file = defaultdict(list)
    candidate_ids = {entry.get("entry_id") for _, entry in candidates}
    for path in paths:
        kept = [entry for entry in _read_all_entries(path) if entry.get("entry_id") not in candidate_ids]
        if path.exists():
            tmp = path.with_suffix(path.suffix + ".clean.tmp")
            with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                for entry in kept:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            os.replace(tmp, path)
    print(f"Removed {len(candidates)} selected log entr(y/ies).")


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ailog",
        description="🤖 AI Log Sync — một lệnh đồng bộ tất cả",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  ailog                             Quét + đồng bộ tất cả tool tự động
  ailog chatgpt "prompt đã hỏi"    Log nhanh 1 prompt ChatGPT
  ailog chatgpt                     Chế độ nhập tương tác
  ailog codex                       Liệt kê threads Codex gần đây
  ailog codex <thread-id>           Import session Codex
  ailog antigravity                 Liệt kê conversations Antigravity
  ailog antigravity <conv-id>       Import conversation cụ thể
  ailog clip                        Log từ clipboard (copy prompt rồi gõ lệnh)
  ailog status                      Xem tóm tắt log
  ailog submit                      Đẩy log lên server
""",
    )

    sub = parser.add_subparsers(dest="command")

    # auto (default)
    p_auto = sub.add_parser("auto", help="Quét và đồng bộ tất cả tool tự động")
    p_auto.set_defaults(func=cmd_auto)

    # chatgpt
    p_chat = sub.add_parser("chatgpt", help="Log nhanh prompt ChatGPT/web tool")
    p_chat.add_argument("prompt", nargs="?", default="", help="Prompt đã hỏi")
    p_chat.add_argument("--model", default="", help="Model đã dùng (vd: gpt-4o)")
    p_chat.add_argument("--tool", dest="manual_tool", default="chatgpt",
                         help="Tên tool (mặc định: chatgpt)")
    p_chat.set_defaults(func=cmd_chatgpt)

    p_chat_import = sub.add_parser("copilot-import", help="Preview/import GitHub Copilot Chat sessions, not ChatGPT")
    p_chat_import.add_argument("--session-id", action="append", default=[])
    p_chat_import.add_argument("--dry-run", action="store_true")
    p_chat_import.set_defaults(func=cmd_chatgpt_import)
    p_legacy_import = sub.add_parser("chatgpt-import", help="Retired misleading alias; refuses import")
    p_legacy_import.set_defaults(func=cmd_chatgpt_import)

    # manual (alias for chatgpt with different tool)
    p_manual = sub.add_parser("manual", help="Log thủ công bất kỳ tool nào")
    p_manual.add_argument("prompt", nargs="?", default="", help="Prompt đã hỏi")
    p_manual.add_argument("--tool", dest="manual_tool", default="",
                           help="Tên tool (vd: perplexity, gemini-web)")
    p_manual.add_argument("--model", default="", help="Model đã dùng")
    p_manual.set_defaults(func=cmd_chatgpt)

    # codex
    p_codex = sub.add_parser("codex", help="Import session Codex CLI")
    p_codex.add_argument("thread_id", nargs="?", default="list",
                          help="list, preview/import <id>, or preview-all/import-all")
    p_codex.add_argument("extra", nargs="?", default="")
    p_codex.add_argument("--dry-run", action="store_true")
    p_codex.add_argument("--since", help="Only source prompts at/after an ISO timestamp")
    p_codex.set_defaults(func=cmd_codex)

    # antigravity
    p_agy = sub.add_parser("antigravity", help="Import conversation Antigravity")
    p_agy.add_argument("conv_id", nargs="?", default="list",
                        help="list, preview <id>, or import <id>")
    p_agy.add_argument("extra", nargs="?", default="")
    p_agy.add_argument("--all", action="store_true",
                        help="Không giới hạn thời gian")
    p_agy.set_defaults(func=cmd_antigravity)

    # clip
    p_clip = sub.add_parser("clip", help="Log prompt từ clipboard")
    p_clip.add_argument("--tool", dest="clip_tool", default="chatgpt",
                         help="Tên tool (mặc định: chatgpt)")
    p_clip.set_defaults(func=cmd_clip)

    # status
    p_status = sub.add_parser("status", help="Xem tóm tắt AI log")
    p_status.set_defaults(func=cmd_status)

    # submit
    p_submit = sub.add_parser("submit", help="Đẩy log lên server")
    p_submit.set_defaults(func=cmd_submit)

    p_clean = sub.add_parser("clean", help="Preview cleanup; never deletes by default")
    p_clean.add_argument("--dry-run", action="store_true", default=True)
    p_clean.add_argument("--apply", action="store_true")
    p_clean.add_argument("--tool", default="", help="Only remove entries from this tool")
    p_clean.add_argument("--entry-id", default="", help="Only remove this exact entry")
    p_clean.add_argument("--confirm", default="")
    p_clean.set_defaults(func=cmd_clean)

    args = parser.parse_args()

    if not args.command:
        # Default: explicit workflow required
        args.func = cmd_auto
        cmd_auto(args)
    else:
        args.func(args)


if __name__ == "__main__":
    main()
