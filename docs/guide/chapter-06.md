---
title: "Giao diện người dùng"
weight: 6
---

# Chương 6: Giao diện người dùng

Frontend (`frontend/`) là ứng dụng Next.js 16 (App Router, TypeScript). Chương này mô tả cách tổ chức màn hình, cách gọi API, cập nhật realtime và xử lý lỗi.

---

## 6.1 Cấu trúc thư mục

```
frontend/src/
├── app/
│   ├── landing-page/                # trang giới thiệu công khai
│   ├── (public)/                    # đăng nhập, đăng ký, quên mật khẩu
│   └── (protected)/                 # cần đăng nhập
│       ├── error.tsx                # trang báo lỗi cho mọi màn hình sau đăng nhập
│       └── projects/                # danh sách project
│           └── [projectId]/
│               ├── start-up/            # chọn SHARED/OWN, ghép Bridge, đồng bộ CARLA
│               ├── test-case-builder/   # danh sách phiên, create/, [id]/
│               ├── test-cases/[id]/     # chi tiết, duyệt (/test-cases chuyển sang /test-suite)
│               ├── simulator-runs/      # danh sách, [id]/, [id]/cases/[caseId]/ (replay)
│               └── test-suite/  dashboard/  users/
├── features/                        # logic và component theo nghiệp vụ
│   ├── agent-sessions/  generation/  console/  llm-settings/  account/
│   ├── startup/  test-suite/  simulator-runs/  projects/  landing/
├── lib/api.ts                       # client API có kiểu cho toàn bộ Backend
└── shared/                          # phiên đăng nhập, UI dùng chung
```

Route group `(public)` và `(protected)` chia trang theo yêu cầu đăng nhập mà không ảnh hưởng URL. File `page.tsx` trong `app/` chỉ gắn màn hình; phần lớn logic nằm trong `features/`.

> Lưu ý: Next.js 16 có thay đổi không tương thích so với các bản trước (ví dụ error boundary nhận prop `retry`). Khi viết code mới, đọc tài liệu đi kèm trong `node_modules/next/dist/docs/` thay vì dựa vào kinh nghiệm với bản cũ.

---

## 6.2 Gọi API

`lib/api.ts` là nơi duy nhất gọi Backend:

- khai báo kiểu TypeScript cho request và response, khớp với schema Pydantic của Backend;
- gắn access token, đọc lỗi JSON thống nhất của Backend thành `ApiError` có mã và thông điệp;
- URL Backend lấy từ `NEXT_PUBLIC_API_BASE_URL`, nạp lúc build.

Các màn hình chỉ gọi hàm trong `api`, không tự dựng `fetch`. Nhờ vậy khi Backend đổi contract, TypeScript báo lỗi ở đúng chỗ dùng.

---

## 6.3 Realtime

Mỗi project có một WebSocket tới Backend (`/projects/{pid}/bridges/events`, `features/startup/project-events.ts`, tự kết nối lại), dùng ở trang Start up để nhận:

- trạng thái Bridge (online, CARLA có chạy không) và máy CARLA mặc định (`shared.status`);
- tiến độ đồng bộ từng map;
- đổi chế độ runtime (`runtime.changed`).

Khi nhận sự kiện "xong", trang tải lại dữ liệu đầy đủ qua REST thay vì tự ghép trạng thái từ chuỗi sự kiện. Trang phiên Builder và trang phiên chạy dùng polling (4 s và 3 s) khi phiên chưa xong.

---

## 6.4 Các màn hình chính

### Start up

Chọn chế độ runtime: `SHARED` (máy CARLA mặc định, không cần cài gì) hoặc `OWN`. Ở `OWN`: hướng dẫn cài Bridge (script `install.sh` / `install.ps1` và file wheel đặt trong `public/bridge/`), ghép bằng mã 6 số, nút "Đồng bộ dữ liệu CARLA" kèm thanh tiến độ, và danh sách map đã đồng bộ.

### Test Case Builder

Người dùng nhập mô tả và chọn từng map cùng các tuỳ chọn:

- **đúng một xe ego là bắt buộc** cho cả phiên và chỉ lấy từ danh sách xe (`base_type = car`) trong dữ liệu đã đồng bộ, vì Agent không tự chọn xe ego;
- tác nhân và môi trường của từng map là tuỳ chọn; để trống thì planner của Agent tự chọn;
- số test case 1–30 (mặc định 10);
- mỗi map gửi kèm `catalog_snapshot_id` của snapshot đang hiển thị, để Backend sinh đúng trên dữ liệu người dùng vừa nhìn thấy. Danh sách map và snapshot lọc theo chế độ runtime.

Sau khi gửi, trang chi tiết phiên poll 4 s: case nào sinh được thì thành test case chờ duyệt (duyệt từng case hoặc hàng loạt), case lỗi hiện lý do của Agent. Mô tả thiếu tác nhân hoặc tình huống thì phiên bị từ chối kèm câu hỏi gợi ý.

Chưa có key OpenAI dùng được thì nút **Cài đặt AI** (`features/llm-settings`) cho người dùng nhập key và model của riêng mình ([docs/23](../23-user-llm-key.md)).

### Chi tiết test case

Hiện metadata, người tạo / sửa / quyết định, thanh duyệt nhanh, và hai bản xem trước:

- **Preview mô phỏng:** replay từ trace CARLA ghi khi Agent kiểm kịch bản (ego không phản ứng), vẽ trên làn của snapshot (`run-replay.tsx`).
- **Preview kịch bản:** file XOSC được phân tích ngay trên trình duyệt bằng `DOMParser`: danh sách xe, sự kiện, thời tiết, thời điểm dừng. Sơ đồ vị trí chỉ được vẽ khi file có `WorldPosition`; XOSC của Agent dùng vị trí theo làn nên trang hiển thị thông báo thay vì cố vẽ.

### Kết quả chạy

Trang một test case trong phiên chạy (`simulator-runs/[id]/cases/[caseId]`) hiện verdict, số va chạm và replay từ `trace.json` Bridge gửi lên.

---

## 6.5 Xử lý lỗi

- Lỗi API hiển thị ngay tại màn hình bằng thông điệp từ `ApiError`.
- `app/(protected)/error.tsx` bắt lỗi render của mọi trang sau đăng nhập và hiện tên cùng nội dung lỗi. Trang lỗi mặc định của Next.js ("This page couldn't load") che mất nội dung lỗi, khiến việc tìm nguyên nhân chậm.
- Nếu lỗi là do tab còn giữ bản build cũ sau khi deploy (không tải được file JS), trang chỉ hướng dẫn tải lại.

Bài học: **dữ liệu từ một dịch vụ khác phải được kiểm tra dạng trước khi dùng.** Một lần, trang chi tiết bị sập với mọi test case vì đọc `grounding.actors` theo dạng của agent cũ, trong khi agent mới trả dạng khác. Cách sửa là thêm hàm kiểm tra dạng (`hasPlacedEntities`) trước khi vẽ.

---

## Tóm tắt

- App Router với route group; logic theo nghiệp vụ nằm trong `features/`.
- Một client API có kiểu cho toàn bộ Backend; WebSocket cho tiến độ realtime.
- Error boundary riêng cho phần sau đăng nhập, và kiểm tra dạng dữ liệu trước khi vẽ.
