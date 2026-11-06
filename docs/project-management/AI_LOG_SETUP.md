# AI log P-065 — quy trình hiện hành 02/10/2026

## Trạng thái đã kiểm

Phoenix nhận batch đã được Minh duyệt: **39 prompt / 13 session Codex**, HTTP 202 (`accepted=39`, `duplicates=0`, `mismatched_repos=0`). Dashboard **230 → 269**. Mốc nguồn sau 28/09/2026 14:16:02 +07; không nhập ChatGPT web/app theo quyết định của Minh. Receipt tại `.ai-log/receipts.jsonl`; preview tại `audit/ai-log-codex-preview-2026-10-02.json`; các file này chỉ lưu local, không commit.

Máy đang kiểm **không có** scheduled task `ScenarioForge-AI-Log` và file `.ai-log/auto_sync_codex.json`. Có code installer không có nghĩa task đang chạy. Lịch sử thiết lập máy trước được giữ trong archive tài liệu; chưa bật lại auto-submit trong lượt này.

## Nguồn hợp lệ và chống nhập thừa

- Chọn session đúng cwd/origin P-065, đọc SQLite ở chế độ read-only và rollout nguồn thật. Bỏ subagent/guardian, model `codex-auto-review`, injected `AGENTS.md`, environment/browser context.
- Giữ yêu cầu thực sau `My request:` và giải mã câu hỏi/câu trả lời async của người dùng. Không suy session từ file đã tạo hay tên folder. Hai lần gửi thật có ID khác nhau không bị xóa chỉ vì giống chữ.
- Dùng ID session + message ID; bản cũ thiếu message ID dùng timestamp nguồn. Bỏ timestamp không hợp lệ; không thay bằng giờ import. Model lấy từ `turn_context`, branch/commit lịch sử để trống nếu không có chứng cứ.
- Hook Codex thiếu model hoặc ID nguồn nhường cho rollout importer. Hook bỏ ID đã có trong pending/archive. Chỉ sự tồn tại `.codex/hooks.json` không chứng minh hook đã trust hoặc chạy.
- `import_chatgpt_sessions.py` thực tế đọc **Copilot Chronicle**, không phải ChatGPT web/app. Dùng `copilot-import`; alias `chatgpt-import` từ chối. Không dùng nguồn này để bổ sung ChatGPT.

## Các bước chuẩn

1. Kiểm kê bằng `ailog status` và `ailog codex list`; chọn session và mốc thời gian có chứng cứ.
2. Preview rồi đọc các prompt trước khi import. `--since` là timestamp ISO có timezone; có thể preview/import từng session để giữ phạm vi rõ.
3. Kiểm ID/model/timestamp, nguồn, pending và dữ liệu riêng tư; hỏi người dùng duyệt đúng batch nếu cần.
4. Submit rồi kiểm exit code, receipt và dashboard. HTTP success chưa chứng minh XP hoặc pass gate.

```powershell
.\ailog.cmd status
.\ailog.cmd codex list
.\ailog.cmd codex preview <thread-id> --since "2026-09-28T14:16:02.364845+07:00"
.\ailog.cmd codex import <thread-id> --since "2026-09-28T14:16:02.364845+07:00"
.\ailog.cmd submit
.\ailog.cmd copilot-import --dry-run
```

Không tái dùng mốc ví dụ để gửi lại batch đã nhận; importer đối chiếu ID pending/archive. Archive local không phải ledger đầy đủ của server. `codex preview-all/import-all` chỉ dùng sau kiểm phạm vi. `chatgpt`/`clip` là nhập thủ công, không xác minh lịch sử ChatGPT tự động.

Submit tối đa 500 entry/batch: chỉ archive phần thực sự gửi, giữ phần còn lại và prompt đến trong khi gửi. Lỗi HTTP/JSON trả lỗi và giữ nguồn để rà; receipt ghi response và ID, không ghi API key. `.env`, raw logs, archive, audit và QA artifacts phải bị ignore.

Git pre-push ở checkout hiện tại chỉ preview Antigravity, không submit. Setup hook/task là cơ chế riêng; push thành công không đồng nghĩa AI log được nhận. Auto-sync chỉ hoạt động sau khi chủ động cài/bật, có thể gửi tự động dữ liệu mới nên cần review phạm vi trước khi bật.

## Lịch sử cần rà

Có 95 dòng local cần đối chiếu nguồn/ID; không khẳng định đó là 95 log server cần xóa. Raw archive cũ chưa sửa và Phoenix chưa xóa. Xem [rà Git/XP/log](GIT_AI_LOG_REVIEW.md) và file local `audit/ai-log-existing-correction-candidates-2026-10-02.json` để chuẩn bị correction cho BTC/admin.

Kiểm chứng log regression: 16 tests pass. Full project discovery bị chặn bởi dependency import errors; chưa chứng minh full suite pass.
