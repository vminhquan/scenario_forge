---
description: "AI usage logging is fully automatic — do NOT call any log_* script manually"
activation: always-on
---

# AI Usage Logging — Automatic

Logging prompt vào `.ai-log/session.jsonl` đã được **tự động hoá hoàn toàn**. Bạn (AI agent) **KHÔNG** cần — và **KHÔNG** nên — chạy bất kỳ lệnh logging nào sau mỗi task.

## Cơ chế

**Trong lúc code** — Antigravity 2.0 đã hỗ trợ hooks. `.agents/hooks.json` đăng ký một hook `PreInvocation` (chạy mỗi lượt user gửi prompt) gọi `scripts/log_antigravity.py --hook`. Antigravity truyền `transcriptPath` của conversation hiện tại qua stdin, script đọc đúng file đó và append mọi prompt (`USER_INPUT` + `USER_EXPLICIT`) chưa có trong `.ai-log/session.jsonl`.

Codex hooks cần được review và trust rõ ràng bằng lệnh `/hooks` trước khi sử dụng.

**Khi `git push`:**
1. Pre-push hook chạy `scripts/log_antigravity.py --auto --dry-run` — preview/validate `~/.gemini/antigravity-ide/brain/<conv>/.system_generated/logs/transcript.jsonl` trong 24 giờ gần nhất.
2. Pre-push chỉ preview/validate; không tự submit. Dùng `./ailog.ps1 submit` sau khi review rõ tool, session và số lượng.

Hai đường này khử trùng lặp bằng `entry_id`, chạy chồng nhau cũng không tạo entry trùng.

Toàn bộ prompt user đã gõ trong Antigravity IDE được capture **nguyên văn từ disk**, không cần AI tự tóm tắt.

> Lần đầu mở workspace, Antigravity sẽ hỏi có tin tưởng hook `log-prompt` không — phải bấm đồng ý, nếu không hook sẽ không chạy (chỉ còn lưới an toàn lúc push).

## Không làm những việc sau

- ❌ **KHÔNG** gọi `scripts/log_antigravity.py "<summary>" "<model>"` sau mỗi task. Lệnh này đã bị deprecate; nếu vô tình gọi sẽ tạo log entry giả mạo dạng "TaskComplete" không phải prompt thật của user.
- ❌ **KHÔNG** chạy `scripts/log_manual.py` cho Antigravity — chỉ dùng nó cho ChatGPT / web tool (xem `.agents/workflows/log.md`).
- ❌ **KHÔNG** sửa hoặc xoá file trong `.ai-log/` bằng tay. Nếu cần loại entry sai, dùng `./ailog.ps1 clean --dry-run`, sau đó chỉ apply với bộ lọc cụ thể và mã xác nhận.

## Khi nào cần can thiệp

- Nếu pre-push hook báo lỗi → báo lại cho user, đừng tự ý bypass `--no-verify`.
- Nếu student dùng tool không nằm trong list auto-hook (ChatGPT, Gemini Web, v.v.) → trỏ họ tới `.agents/workflows/log.md` để log thủ công.

## Cài đặt một lần sau khi clone repo

```bash
# Linux / macOS / Git Bash
bash scripts/setup_hooks.sh

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File scripts\setup_hooks.ps1
```
