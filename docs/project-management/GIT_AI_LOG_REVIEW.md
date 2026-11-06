# Rà Git, AI logs và XP — 02/10/2026

## Kết quả đã xác minh

- Phoenix nhận đúng **39 prompt nguồn thật / 13 session Codex P-065**, sau mốc 28/09 14:16:02 +07 đến batch của session này. HTTP 202: `accepted=39`, `duplicates=0`, `mismatched_repos=0`; dashboard tăng **230 → 269**, Codex **160 → 199**. ChatGPT web/app không nhập theo quyết định của Minh.
- Receipt, preview đã duyệt và raw prompt chỉ lưu local trong `.ai-log/` / `audit/`, không đưa lên Git. Câu trả lời duyệt gửi batch đến sau thời điểm preview nên không thêm vào 39 prompt này.
- Archive cũ local có 204 dòng / 198 entry ID khác nhau, không phải toàn bộ 230 log server. Có **95 dòng cần rà** với lý do chồng lấp: 81 nguồn agent nội bộ, 13 injected context, 6 dòng lặp ID. Đây là ứng viên local cần đối chiếu từng ID với server; không khẳng định 95 log server phải xóa. Dashboard thực sự có AGENTS.md và codex-auto-review trong lịch sử.
- Importer mới bỏ agent nội bộ/reviewer/context, giữ prompt thật và câu trả lời người dùng; dùng ID nguồn ổn định, timestamp/model thực. Không gán branch/commit hiện tại cho prompt cũ. Nguồn Copilot được gọi đúng tên, không giả thành ChatGPT.
- Windows task `ScenarioForge-AI-Log` và file bật auto-sync không có trên máy đang kiểm. Không coi thiết lập máy trước là đang hoạt động ở đây. Quy trình hiện dùng preview → import → duyệt → submit → kiểm receipt/dashboard.

## Main và nhánh của Minh

Main đã kiểm tại `99c8b049f49d8bc45ac200addebc1c965784b467`. [Danh sách PR](https://github.com/AI20K-Build-Phase-Cohort-4/P-065/pulls?q=is%3Apr+is%3Amerged) có 7 merged (#1–#7), không có PR mở ở lần kiểm ban đầu.

| Thay đổi trước đây | Nhận định / cách xử lý |
|---|---|
| `452677d`, `126363a`, `3daafec`, `c54d554`: deliverables, log tooling, tổ chức/cập nhật tài liệu | Direct push bỏ qua review; không đủ căn cứ để hủy toàn bộ. Sửa nguồn/log/link hiện hành bằng commit mới qua PR |
| `b448419`: bỏ non-Markdown artifacts | Đã thực hiện; không revert để đưa lại mọi Word/Excel lên main |
| `1cedc23` thêm HANDOFF_QUAN, `60bdba4` revert | Cặp thay đổi đã triệt tiêu; không revert lần nữa |
| PR #4 `Minh-ui-be-handoff` | UI cũ đã merge qua PR. Bàn giao UI mới là delta cần review, không phải lý do xóa UI đã merge |
| 22 file `docs/history/` còn được track dù đã ignore | Gỡ khỏi Git index bằng PR sửa phạm vi riêng; giữ archive trên máy. Ignore không tự bỏ file đã track |
| `backups/scenario_forge_legacy_20260927.dump` | Backup do người khác thêm; cần người phụ trách quyết định lưu ở đâu. Chưa xóa. Ignore thêm dump mới để tránh đưa tiếp lên repo |

Nhánh cá nhân hiện hành: **`Minh-ui-be-handoff`**. Theo quyết định Minh ngày 02/10, toàn bộ công việc đã push được gom về nhánh này; draft PR #8 đóng và nhánh phụ `codex/minh-mvp-ui-handoff-20261002` được bỏ sau khi kiểm mọi commit còn trên nhánh Minh. Tiếp tục push cùng nhánh cá nhân, chưa đề nghị merge main. Gói thay đổi gồm UI/handoff, sửa log integrity và bảo vệ artifact; không reset/force-push main. Các nghiên cứu, nguồn Word/Excel và build tài liệu chưa thuộc gói đã kiểm vẫn giữ local. Việc bảo vệ main, CODEOWNERS còn trỏ template và nơi lưu backup cần maintainer nhóm xử lý sau review.

## XP: biết gì, còn thiếu gì

[Sổ tay kỹ thuật Phoenix](https://phoenix.note.transformerlabs.ai/technical-book) xác nhận repo chính thức được theo dõi qua webhook và quy trình branch/PR. Chưa tìm được quy tắc xác định **XP mỗi push/PR, branch nào hợp lệ, tác giả/email, giới hạn hay cách chống trùng**. Discord chưa có phiên đăng nhập để đọc quy định bot. Vì vậy không gán số XP cho push hoặc HTTP nhận log.

Push, commit, PR mở và PR merged là bốn trạng thái khác nhau. Gate 2 yêu cầu **10 PR merged**, còn +100 XP/member theo ảnh là thưởng khi pass gate. Chưa có bằng chứng các push nhánh trong lượt này được cộng XP. Cần BTC cung cấp quy định hoặc đối chiếu event/XP ledger sau push thật; không tạo commit/PR rỗng để lấy điểm.

## Kiểm chứng và việc tiếp theo

- Log regression: 16 tests; UI model: 39; browser: Projects 36, workflow 30, ODD 21, chat 30 checks đều pass ở lần kiểm. Full Python discovery đã thử: 3 pass, 12 import errors vì môi trường thiếu dependencies; chưa chứng minh toàn bộ suite pass.
- [CI main run 36316278225](https://github.com/AI20K-Build-Phase-Cohort-4/P-065/actions/runs/36316278225) không bắt đầu do thanh toán/hạn mức Actions của tổ chức. Chủ repo/BTC cần xử lý; không suy thành code test fail.
- Nhóm review bàn giao UI, chốt state machine run/review, project roles, metrics/profile CARLA; dùng [MVP checklist](MVP_G2_CHECKLIST.md) để chuẩn bị 5 case có output thật và video.
- BTC/admin hệ thống xử lý correction log cũ sau đối chiếu nguồn; session này không sửa/xóa lịch sử server và chưa nộp gate.
