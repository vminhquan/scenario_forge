# Tài liệu Scenario Forge

Mục lục tài liệu kỹ thuật và bảng thuật ngữ dùng chung. Giới thiệu và cách chạy nhanh: [README gốc](../README.md). Cài Bridge: [bridge/README.md](../bridge/README.md).

## Mục lục

| # | Tài liệu | Trả lời câu hỏi |
|---|---|---|
| 01 | [Tổng quan](01-tong-quan.md) | Hệ thống dùng để làm gì, ai làm gì |
| 02 | [Kiến trúc](02-kien-truc.md) | Thành phần nào gọi thành phần nào, qua giao thức gì |
| 03 | [Backend](03-backend.md) | Module, API, xác thực, phân quyền, duyệt |
| 04 | [Cơ sở dữ liệu](04-co-so-du-lieu.md) | Bảng, enum, migration, tìm kiếm, audit |
| 05 | [Frontend](05-frontend.md) | Route, feature, màn hình theo vai trò |
| 06 | [agent sinh kịch bản](06-agent-sinh-kich-ban.md) | Từ mô tả tới kịch bản `.xosc` đã kiểm tra |
| 07 | [Bridge và chạy kịch bản](07-bridge-va-chay-kich-ban.md) | Chạy trên CARLA, phán quyết, trace, Preview |
| 08 | [Vòng đời test case](08-vong-doi-test-case.md) | Trạng thái, duyệt, sửa, test suite, lịch sử chạy |
| 09 | [Vận hành](09-van-hanh.md) | Docker Compose, biến môi trường, deploy, script quản trị |
| 10 | [Kiểm thử](10-kiem-thu.md) | Bộ test, lệnh chạy, bản giả |
| 11 | [Hướng dẫn sử dụng](11-huong-dan-su-dung.md) | Thao tác từng bước trên giao diện |

Ảnh dùng trong README gốc nằm ở [readme-media/](readme-media/).

## Bảng thuật ngữ

Mọi tài liệu dùng đúng một thuật ngữ cho một khái niệm.

| Thuật ngữ | Nghĩa |
|---|---|
| kịch bản | File OpenSCENARIO 1.0 (`.xosc`) agent sinh ra |
| test case | Bản ghi `TestCase` trong Backend: XOSC + đặc tả, có trạng thái duyệt |
| phiên sinh | Một lần người dùng nhập mô tả và form để sinh test case (builder session) |
| case kế hoạch | Một dòng của bảng pairwise (`CasePlan`) |
| họ kịch bản | Các case kế hoạch cùng map, hành vi và loại xe gây sự cố (`Family`) |
| biến thể | Case kế hoạch còn lại của một họ, sinh bằng code từ kịch bản gốc của họ |
| tác nhân gây sự cố | Xe gây ra sự cố (critical actor) |
| ego | Xe được kiểm thử |
| ego không phản ứng | Ego giữ làn và giữ tốc độ (no-brain, `NpcVehicleControl`) |
| ADS | Hệ thống lái tự động hoặc ADAS điều khiển ego khi chạy test |
| mức độ khó | `DangerLevel`: `LOW` Trung bình, `MEDIUM` Khó, `HIGH` Rất khó, `CRITICAL` Vượt người lái; tính từ `t_avail` |
| `t_avail` | Thời gian còn lại để ego tránh va chạm (giây) |
| dải tốc độ | Speed band của ego: `slow`, `legal`, `over`, `stated` |
| phiên chạy | Simulator run (`TestSuiteRun`), gồm nhiều job |
| job | Một test case trong một phiên chạy (`RunJob`) |
| phán quyết | `RunVerdict`: `PASS` Xử lý được, `FAIL` Không xử lý được, `INVALID` Không hợp lệ, `ERROR` Lỗi |
| trace | File `trace.json` (schema `trace.v1`) Bridge ghi khi chạy; màn hình Preview (code: `run-replay.tsx`) phát lại file này |
| máy CARLA mặc định | Runtime `SHARED` |
| CARLA của người dùng | Runtime `OWN`, qua Bridge của người dùng |

## Quy ước viết

- Tài liệu viết theo FIS Simplified Technical: một ý mỗi câu, một thuật ngữ cho một khái niệm, không bịa số liệu.
- `UNKNOWN:` đánh dấu thông tin chưa có căn cứ trong code. `INFERENCE:` đánh dấu suy luận.
- Code là nguồn sự thật. Khi code đổi, sửa tài liệu trong cùng commit.
- Tài liệu cũ (PRD, brief, biên bản họp, guide, nghiên cứu) đã bị xóa ngày 2026-12-17; bản cũ còn trong lịch sử git trước commit xóa.
