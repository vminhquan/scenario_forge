# 05 — Frontend

Tài liệu này mô tả cấu trúc Frontend: cây route, việc của từng thư mục feature, cách gọi API, cách giữ phiên đăng nhập, cách cập nhật dữ liệu trực tiếp và màn hình nào hiện theo quyền nào.
Frontend chỉ ẩn hoặc hiện nút theo dữ liệu Backend trả về. Backend luôn kiểm tra quyền lại ở mỗi request ([03](03-backend.md)).

Nguồn code: [frontend/src/app](../frontend/src/app), [frontend/src/features](../frontend/src/features), [lib/api.ts](../frontend/src/lib/api.ts), [session-context.tsx](../frontend/src/shared/auth/session-context.tsx), [app-shell.tsx](../frontend/src/shared/ui/app-shell.tsx), [project-route-guard.tsx](../frontend/src/shared/ui/project-route-guard.tsx).

## 1. Công nghệ

| Thành phần | Giá trị | Nguồn |
|---|---|---|
| Framework | Next.js `16.3.6`, App Router | [package.json](../frontend/package.json) |
| UI | React `19.2.8`, Tailwind CSS `^4`, `motion` `14.2.0` (chỉ landing page) | [package.json](../frontend/package.json) |
| Build | `output: "standalone"`, image `node:22-alpine`, cổng 3000 | [next.config.ts](../frontend/next.config.ts), [Dockerfile](../frontend/Dockerfile) |
| Địa chỉ Backend | `NEXT_PUBLIC_API_BASE_URL`, mặc định `http://localhost:8000/api/v1` | [lib/api.ts](../frontend/src/lib/api.ts) |
| Test tự động | Không có script test trong `package.json` (chỉ `dev`, `build`, `start`, `lint`) | [package.json](../frontend/package.json) |

Cảnh báo: bản Next.js này có thay đổi không tương thích với tài liệu Next.js cũ. Trước khi sửa code, đọc `node_modules/next/dist/docs/` theo [frontend/AGENTS.md](../frontend/AGENTS.md).

`NEXT_PUBLIC_API_BASE_URL` được nhúng vào bundle lúc build (`ARG` trong stage `builder` của Dockerfile). Đổi địa chỉ Backend PHẢI build lại image Frontend.

## 2. Cấu trúc thư mục

```text
frontend/src/
├── app/                      # route; mỗi page.tsx chỉ render một screen trong features/
│   ├── layout.tsx            # SessionProvider + Toaster, lang="vi"
│   ├── page.tsx              # "/" chuyển hướng theo phiên đăng nhập
│   ├── landing-page/
│   ├── (public)/             # login, register, forgot-password
│   └── (protected)/          # ProtectedShell; projects/...
├── features/                 # màn hình và store theo nghiệp vụ
├── lib/api.ts                # type API + client fetch (`api.*`)
├── lib/zip.ts                # đóng gói ZIP .xosc trong trình duyệt
└── shared/
    ├── auth/session-context.tsx   # SessionProvider, useSession, can(), labels
    └── ui/                   # app-shell, project-route-guard, project-path, back-target, components, filters, modal, toast, icons
```

## 3. Cây route

```text
/                                   -> /landing-page (chưa đăng nhập) | /projects/{id}/dashboard | /projects
/landing-page
(public)/login
(public)/register
(public)/forgot-password?email=
(protected)/projects
(protected)/projects/[projectId]                 -> /projects/{id}/dashboard
  ├── start-up
  ├── dashboard
  ├── test-case-builder
  │   ├── create
  │   └── [id]
  ├── test-cases                                 -> /projects/{id}/test-suite
  │   └── [id]
  │       └── versions/[versionId]               -> /projects/{id}/test-cases/{id}
  ├── test-suite
  ├── simulator-runs
  │   └── [id]
  │       └── cases/[caseId]
  └── users
```

| Route | Screen (file) | Việc chính |
|---|---|---|
| `/` | [app/page.tsx](../frontend/src/app/page.tsx) | Chờ `ready`, rồi chuyển tới `/landing-page` hoặc `appHomePath(active_project.id)`. |
| `/landing-page` | `LandingPage` ([features/landing](../frontend/src/features/landing)) | Trang giới thiệu công khai. |
| `/login`, `/register` | `AuthScreen` ([auth-screen.tsx](../frontend/src/features/console/auth-screen.tsx)) | Đăng nhập, đăng ký 2 bước (mã 6 chữ số), Google, "Dùng thử". |
| `/forgot-password` | `ForgotPasswordScreen` | Gửi mã và đặt lại mật khẩu. |
| `/projects` | `ProjectsScreen` ([project-screens.tsx](../frontend/src/features/projects/project-screens.tsx)) | Danh sách Project, tạo Project. |
| `/projects/{id}/start-up` | `StartUpScreen` ([startup-screen.tsx](../frontend/src/features/startup/startup-screen.tsx)) | Chọn máy CARLA mặc định (SHARED) hoặc CARLA của người dùng (OWN), ghép Bridge, đồng bộ dữ liệu CARLA. |
| `/projects/{id}/dashboard` | `DashboardScreen` ([dashboard.tsx](../frontend/src/features/console/dashboard.tsx)) | "Tổng quan vận hành": số test case, báo cáo sinh, kết quả mô phỏng theo ngày. |
| `/projects/{id}/test-case-builder` | `AgentSessionListScreen` ([session-screens.tsx](../frontend/src/features/agent-sessions/session-screens.tsx)) | Danh sách phiên sinh, tìm và lọc. |
| `/projects/{id}/test-case-builder/create` | `AgentSessionCreateScreen` | Form tạo phiên sinh ([composer.tsx](../frontend/src/features/agent-sessions/composer.tsx)). |
| `/projects/{id}/test-case-builder/{id}` | `AgentSessionDetailScreen` | Đầu vào của phiên (chỉ đọc) và danh sách test case để duyệt. |
| `/projects/{id}/test-cases/{id}` | `TestCaseDetailScreen` ([console/screens.tsx](../frontend/src/features/console/screens.tsx)) | Chi tiết, duyệt, sửa, loại bỏ, preview, lịch sử duyệt, lịch sử chạy. |
| `/projects/{id}/test-suite` | `ApprovedTestSuiteScreen` ([test-suite-screen.tsx](../frontend/src/features/test-suite/test-suite-screen.tsx)) | Danh sách test case `APPROVED`, tìm kiếm, chọn để chạy, tải ZIP `.xosc`. |
| `/projects/{id}/simulator-runs` | `SimRunListScreen` ([run-screens.tsx](../frontend/src/features/simulator-runs/run-screens.tsx)) | Danh sách phiên chạy. |
| `/projects/{id}/simulator-runs/{id}` | `SimRunDetailScreen` | Tiến độ, phán quyết từng job, bảng "Tỉ lệ xử lý được theo yếu tố". |
| `/projects/{id}/simulator-runs/{id}/cases/{caseId}` | `SimRunCaseScreen` | Kết quả một job và preview từ trace ([run-replay.tsx](../frontend/src/features/simulator-runs/run-replay.tsx)). |
| `/projects/{id}/users` | `ProjectUsersScreen` | "Phân quyền": thành viên, vai trò, nhiệm vụ. |

Ba route chỉ chuyển hướng: `/projects/{id}` → `dashboard`, `/test-cases` → `test-suite`, `/test-cases/{id}/versions/{versionId}` → `/test-cases/{id}`. Route `versions` giữ lại cho link cũ vì test case không còn version ([08](08-vong-doi-test-case.md)).

## 4. Layout và bảo vệ route

```mermaid
flowchart TD
  A[RootLayout: SessionProvider + Toaster] --> B{Nhóm route}
  B -->|"(public)"| P[AuthScreen / ForgotPasswordScreen]
  B -->|"(protected)"| S[ProtectedShell]
  S -->|ready và không có session| L["/login"]
  S -->|có session, không có active_project, URL ngoài /projects/id| PL["/projects"]
  S --> G["ProjectRouteGuard (projects/[projectId]/layout.tsx)"]
  G -->|không là thành viên ACTIVE của project trên URL| PL
  G -->|active_project khác project trên URL| SP["selectProject: POST /auth/select-project"]
  G -->|active_project trùng URL| C[render screen]
```

| Thành phần | Quy tắc |
|---|---|
| `ProtectedShell` ([app-shell.tsx](../frontend/src/shared/ui/app-shell.tsx)) | Vẽ rail bên trái (Projects, Cài đặt AI, Thông tin cá nhân, Đăng xuất) và thanh điều hướng của project. Thanh project chỉ hiện khi `active_project.id` trùng `projectId` trên URL. |
| `ProjectRouteGuard` ([project-route-guard.tsx](../frontend/src/shared/ui/project-route-guard.tsx)) | Giữ project đang chọn trong access token trùng project trên URL. Trong lúc đổi project, guard hiện "Đang mở Project…". |
| Banner khách | Tài khoản `GUEST` thấy "Bạn đang dùng thử bằng tài khoản khách. Dữ liệu sẽ bị xoá sau 7 ngày không hoạt động." và link "Đăng ký để giữ lại dữ liệu". |
| Ô tìm nhanh | Ô "Tìm trong Test Suite…" chuyển tới `/projects/{id}/test-suite?q=...`. |
| Link quay lại | Trang chi tiết nhận `?from=` (URL danh sách gốc). `safeFrom()` chỉ nhận đường dẫn nội bộ bắt đầu bằng `/test-suite`, `/test-case-builder` hoặc `/simulator-runs` ([back-target.ts](../frontend/src/shared/ui/back-target.ts)). |
| Lỗi trang | [(protected)/error.tsx](../frontend/src/app/%28protected%29/error.tsx) hiện tên và nội dung lỗi. Lỗi tải chunk sau deploy (`ChunkLoadError`...) hiện "Ứng dụng vừa được cập nhật. Tải lại trang để dùng bản mới." |

## 5. Thư mục feature

| Thư mục | Việc | API chính |
|---|---|---|
| `account` | Dialog "Thông tin cá nhân": đổi tên hiển thị, đổi mật khẩu. | `PATCH /auth/me`, `POST /auth/me/password` |
| `agent-sessions` | Form tạo phiên sinh (`composer.tsx`), chọn xe ego, bản đồ và tùy chọn từng bản đồ (`map-options.tsx`), danh sách và chi tiết phiên (`session-screens.tsx`). | `/builder-sessions`, `/carla-catalog/snapshots`, `/carla-catalog/metadata-options`, `/test-cases/batch/*` |
| `console` | Màn hình đăng nhập (`auth-screen.tsx`, `auth-parts.tsx`), Tổng quan (`dashboard.tsx`), chi tiết test case (`screens.tsx`), form metadata, preview `.xosc`, đặc tả ISO (`test-spec.tsx`). | `/auth/*`, `/test-cases/*`, `/reports/generation` |
| `generation` | `scene-preview.tsx` dùng trong preview `.xosc`. `catalog-source-picker.tsx` không được file nào import. | — |
| `landing` | Landing page công khai. | — |
| `llm-settings` | Dialog "Cài đặt AI", store dùng chung, thông báo thiếu key (`llm-gate.tsx`). | `/me/llm`, `/me/llm/models` |
| `projects` | Danh sách Project, tạo, sửa, rời, xóa Project, màn hình "Phân quyền". | `/projects`, `/projects/{id}/users` |
| `simulator-runs` | Danh sách và chi tiết phiên chạy, kết quả job, preview từ trace, lịch sử chạy của test case. | `/simulator-runs/*`, `/test-cases/{id}/validation-trace`, `/carla-catalog/snapshots/{id}/lanes` |
| `startup` | Màn hình Start up, store chế độ chạy (`runtime-store.ts`), store Bridge (`bridge-store.ts`), WebSocket của project (`project-events.ts`). | `/projects/{id}/runtime`, `/bridges/*` |
| `test-suite` | Danh sách test case `APPROVED`, bộ lọc, tìm kiếm ngôn ngữ tự nhiên, menu "Simulator Runner", tải ZIP `.xosc`. | `GET /test-cases?approved_only=true`, `/simulator-runs`, `/simulator-runs/ads` |

## 6. Gọi API

Mọi request đi qua `request()` trong [lib/api.ts](../frontend/src/lib/api.ts).

| Bước | Quy tắc |
|---|---|
| Header | `Content-Type: application/json` (trừ `FormData`). `Authorization: Bearer <access_token>` khi có token. |
| Đường dẫn theo project | Đường dẫn bắt đầu bằng một tiền tố trong `PROJECT_SCOPED` được đổi thành `/projects/{project_id}{path}`. |
| Chọn `project_id` | Lấy từ URL trang (`/projects/{id}/...`). Ngoài trang project, lấy `project_id` trong payload của access token. |
| Lỗi | `parseError()` đọc `error.message` và `error.code` của Backend, hoặc `detail` của FastAPI. Kết quả là `ApiError(message, status, code)`. |
| `204` | `request()` trả `undefined`. |
| Tải file | `download()` trả `Blob` (`.xosc`). |

`PROJECT_SCOPED` gồm: `/test-cases`, `/test-case-decisions`, `/rag-search`, `/test-suites`, `/suite-runs`, `/run-jobs`, `/run-results`, `/artifacts`, `/audit-logs`, `/dashboard`, `/carla-catalog`, `/scenario-generations`, `/odd-profile`, `/reports`, `/builder-sessions`, `/bridges`, `/simulator-runs`.

Mã lỗi Frontend đọc riêng:

| `ApiError.code` / status | Nơi đọc | Frontend làm gì |
|---|---|---|
| `LLM_KEY_REQUIRED` | `AgentSessionCreateScreen` | Đặt `keyRequired`, tải lại Cài đặt AI, mở dialog "Cài đặt AI". |
| `RATE_LIMITED` hoặc `429` | `runErrorText()` ([runtime-store.ts](../frontend/src/features/startup/runtime-store.ts)) | Báo đã tạo quá nhiều phiên chạy trên máy mặc định trong 1 giờ. |
| `CASE_NOT_IN_RUNTIME_MODE` | `runErrorText()` | Báo có test case không thuộc chế độ chạy hiện tại. |
| `LLM_KEY_INVALID`, `LLM_MODEL_UNAVAILABLE`, `LLM_UNAVAILABLE` | `llmErrorText()` ([llm-settings-dialog.tsx](../frontend/src/features/llm-settings/llm-settings-dialog.tsx)) | Hiện câu tiếng Việt tương ứng. |
| `NOT_PENDING`, `NOT_FOUND`, `FORBIDDEN`, `TEST_CASE_LOCKED` | `batchSummary()` ([session-screens.tsx](../frontend/src/features/agent-sessions/session-screens.tsx)) | Gộp lý do bỏ qua trong toast của thao tác hàng loạt. |

Các hàm trong `api` mà không screen nào gọi: `searchCases`, `ragSearch`, `lockCases`, `cancelBridgePairCode`, `workSummary`, `listDecisions`, mọi hàm `*Suite*` (`listSuites`, `createSuite`, `runSuite`...), `getSuiteRun`, `listRunJobs`, `getRunJob`, `listRunResults`, `cancelRunJob`, `importCatalogSnapshot`, `refineScenarioSpec`, `getOdd`, `checkOdd`, `saveOdd`, `planCases`, `createGeneration`, `getGeneration`, `listAudit`. `uploadCatalogFile` chỉ được gọi trong `catalog-source-picker.tsx`, file này không được import.

## 7. Giữ phiên đăng nhập

`SessionProvider` ([session-context.tsx](../frontend/src/shared/auth/session-context.tsx)) giữ `Session = { access_token, refresh_token, user, projects, active_project }`.

| Hằng số / khóa | Giá trị | Ý nghĩa |
|---|---|---|
| `SESSION_KEY` | `"scenario-forge.session"` | Khóa `localStorage` lưu toàn bộ `Session`. |
| `REFRESH_WINDOW_MS` | `90_000` (90 s) | Access token hết hạn trong ≤ 90 s thì Frontend refresh. |
| `REFRESH_CHECK_MS` | `30_000` (30 s) | Chu kỳ kiểm tra hạn token. Frontend cũng kiểm tra khi cửa sổ nhận `focus`. |
| `jwt_access_ttl_minutes` | `15` | Thời hạn access token, đặt ở Backend ([config.py](../backend/app/shared/config.py)). |
| `jwt_refresh_ttl_days` | `7` | Thời hạn refresh token, đặt ở Backend. |

```mermaid
sequenceDiagram
  participant B as Trình duyệt
  participant F as SessionProvider
  participant API as Backend
  B->>F: Tải trang
  F->>F: Đọc localStorage[SESSION_KEY]
  alt token hết hạn trong 90 s
    F->>API: POST /auth/refresh
  end
  F->>API: GET /auth/me
  API-->>F: user, projects, active_project
  F->>B: lưu lại localStorage, ready = true
  loop mỗi 30 s và khi focus
    F->>F: accessTokenExpiresSoon?
    F->>API: POST /auth/refresh (khi cần)
  end
```

Quy tắc:

1. Lỗi mạng (`TypeError`) hoặc lỗi `5xx` lúc khôi phục: Frontend giữ phiên trong `localStorage` để lần tải sau thử lại.
2. Lỗi khác lúc khôi phục: Frontend xóa phiên.
3. Refresh thất bại: Frontend đọc lại `localStorage`. Nếu tab khác đã refresh (refresh token khác), Frontend dùng phiên đó. Nếu không, Frontend xóa phiên. Lý do: refresh token xoay vòng sau mỗi lần dùng.
4. Sự kiện `storage` đồng bộ phiên giữa các tab.
5. Object `session` mà screen nhận giữ nguyên identity khi chỉ token đổi. `access_token` và `refresh_token` là getter đọc giá trị mới nhất. Lý do: effect tải dữ liệu theo `session` KHÔNG ĐƯỢC chạy lại sau mỗi lần refresh, vì sẽ xóa dữ liệu form đang sửa.
6. `logout()` xóa `localStorage` rồi gọi `POST /auth/logout` với refresh token.
7. `selectProject(id)` gọi `POST /auth/select-project` và thay toàn bộ phiên bằng token mới.

`localStorage` còn lưu `scenario-forge.review-auto-next` (`"0"`/`"1"`): lựa chọn "Tự chuyển tiếp" trên trang chi tiết test case.

## 8. Cập nhật dữ liệu

### 8.1. Polling

| Màn hình / hook | Chu kỳ | Điều kiện poll | Nguồn |
|---|---|---|---|
| Danh sách phiên sinh | 4000 ms (`POLL_MS`) | Có phiên `GENERATING` | [session-screens.tsx](../frontend/src/features/agent-sessions/session-screens.tsx) |
| Chi tiết phiên sinh | 4000 ms | Phiên đang `GENERATING` | như trên |
| `useSimulatorRuns()` | 3000 ms (`POLL_MS`) | Có phiên chạy `QUEUED` hoặc `RUNNING` | [run-store.ts](../frontend/src/features/simulator-runs/run-store.ts) |
| `useSimulatorRun(id)` | 3000 ms | Phiên chạy `QUEUED` hoặc `RUNNING` | như trên |
| `useCaseRuns(caseId)` | 3000 ms | Có job `QUEUED`, `CLAIMED` hoặc `RUNNING` | như trên |

Ô tìm kiếm có debounce: danh sách phiên sinh 300 ms, Test Suite 400 ms.

### 8.2. WebSocket của project

`useProjectEvents()` ([project-events.ts](../frontend/src/features/startup/project-events.ts)) mở một WebSocket cho mỗi project, dùng chung cho mọi hook trên trang.

| Thuộc tính | Giá trị |
|---|---|
| URL | `ws(s)://<API_BASE>/projects/{id}/bridges/events?token=<access_token>` (`bridgeEventsUrl()`). Token nằm trong query vì trình duyệt không gửi header trên WebSocket. |
| Kết nối lại | Chờ 1000 ms, nhân đôi sau mỗi lần lỗi, tối đa 30 000 ms (`RECONNECT_MAX_MS`). Dùng access token mới nhất. |
| Khi kết nối lại | Gọi `onOpen` để hook tải lại dữ liệu bị lỡ. |

Sự kiện (`BridgeEvent` trong [lib/api.ts](../frontend/src/lib/api.ts)):

| `type` | Hook nhận | Hành động |
|---|---|---|
| `bridge.paired` | `useBridges`, `useRuntime` | Đánh dấu mã ghép đã dùng, tải lại danh sách Bridge và chế độ chạy. |
| `bridge.online`, `bridge.offline`, `bridge.status` | `useBridges` | Cập nhật trạng thái online và `carla_reachable`. |
| `bridge.unpaired` | `useBridges` | Bỏ Bridge khỏi danh sách. |
| `catalog.sync.progress`, `catalog.sync.done`, `catalog.synced` | `useBridges` | Cập nhật tiến độ đồng bộ dữ liệu CARLA. |
| `runtime.changed` | `useRuntime` | Đổi `mode`, tải lại trạng thái máy mặc định. |
| `shared.status` | `useRuntime` | Cập nhật `online`, `carla_reachable`, `queue_length` của máy mặc định. |
| `run.updated` | UNKNOWN: không hook nào trong `frontend/src` xử lý `run.updated`; trang phiên chạy dùng polling. | — |

## 9. Quyền và màn hình

### 9.1. Quyền Backend trả về

Backend tính `permissions` của thành viên trong project ([policies.py](../backend/app/shared/domain/policies.py)). Frontend đọc mảng này qua `can(permission)`.

| Nguồn quyền | Quyền |
|---|---|
| Mọi thành viên (`BASE_PERMISSIONS`) | `testcase:read`, `suite:read`, `suite:run`, `member:read` |
| Vai trò `ADMIN` | `member:manage`, `project:update`, `audit:read`, `catalog:import`, `odd:manage` |
| Người tạo project (`OWNER_PERMISSIONS`) | `project:delete` |
| Nhiệm vụ `TESTCASE_CREATE` | `testcase:create`, `testcase:edit`, `testcase:discard`, `suite:manage`, `catalog:import`, `odd:manage` |
| Nhiệm vụ `TESTCASE_REVIEW` | `testcase:edit`, `review:decide` |
| Nhiệm vụ `TESTCASE_SELF_REVIEW` | `review:decide_own` (Backend yêu cầu kèm `TESTCASE_REVIEW`) |

Người tạo project có vai trò `ADMIN` và đủ ba nhiệm vụ (`OWNER_DEFAULT_RESPONSIBILITIES`). Tài khoản khách cũng nhận như vậy trong project "Sandbox dùng thử" ([guest.py](../backend/app/modules/identity/guest.py)).

### 9.2. Màn hình theo quyền

| Màn hình / nút | Điều kiện hiện trong Frontend | File |
|---|---|---|
| Menu Start up, Tổng quan, Test Case Builder, Test Suite, Simulator Runner | `can("testcase:read")` | [app-shell.tsx](../frontend/src/shared/ui/app-shell.tsx) |
| Menu Phân quyền | `can("member:read")` | như trên |
| Ô "Tìm trong Test Suite…" | `can("testcase:read")` | như trên |
| Nút "Phiên mới" (danh sách phiên) | `can("testcase:create")` | [session-screens.tsx](../frontend/src/features/agent-sessions/session-screens.tsx) |
| Trang tạo phiên | `can("testcase:create")`; nếu thiếu: "Bạn không có quyền tạo test case trong Project này." | như trên |
| Nút "Tạo kịch bản" trên Tổng quan | `can("testcase:create")` | [dashboard.tsx](../frontend/src/features/console/dashboard.tsx) |
| Biểu đồ kết quả mô phỏng trên Tổng quan | `can("suite:read")` | như trên |
| Nút "Thêm thành viên", sửa và xóa thành viên | `can("member:manage")` | [project-screens.tsx](../frontend/src/features/projects/project-screens.tsx) |
| Menu Project: "Chỉnh sửa" | `permissions` có `project:update` | [project-actions.tsx](../frontend/src/features/projects/project-actions.tsx) |
| Menu Project: "Rời Project" | Không phải người tạo (`!is_owner`) | như trên |
| Menu Project: "Xóa Project" | `permissions` có `project:delete` | như trên |
| Nút "Tạo Project" | Tài khoản không phải `GUEST` | [project-screens.tsx](../frontend/src/features/projects/project-screens.tsx) |

Nút trên một test case dùng mảng `can` Backend tính cho từng test case (`actions_for()` trong [testcase/service.py](../backend/app/modules/testcase/service.py)), không dùng `can()` của phiên:

| Giá trị trong `TestCase.can` | Nút Frontend hiện |
|---|---|
| `edit` | "Sửa" (phím E) |
| `decide` | "Phê duyệt" (A), "Không phê duyệt" (R); ô chọn trong danh sách phiên |
| `discard` | "Loại bỏ test case" trong menu ⋯; "Loại bỏ (n)" trong danh sách phiên |
| `restore` | "Khôi phục về Chờ duyệt" trong menu ⋯ |

Quy tắc chi tiết của từng thao tác ở [08](08-vong-doi-test-case.md).

Start up không kiểm tra quyền trong Frontend. Backend yêu cầu `testcase:read` để tạo mã ghép và đồng bộ, `suite:run` để đổi chế độ chạy ([runtime/router.py](../backend/app/modules/runtime/router.py)). Mọi thành viên có hai quyền này.

## 10. Nhãn hiển thị chính

Nhãn chung nằm trong `labels` ([session-context.tsx](../frontend/src/shared/auth/session-context.tsx)).

| Nhóm | Giá trị → nhãn |
|---|---|
| `status` (test case) | `PENDING` Chờ duyệt · `APPROVED` Đã phê duyệt · `REJECTED` Không phê duyệt · `DISCARDED` Đã loại bỏ |
| `danger` (mức độ khó) | `LOW` Trung bình · `MEDIUM` Khó · `HIGH` Rất khó · `CRITICAL` Vượt người lái |
| `verdict` (phán quyết) | `PASS` Xử lý được · `FAIL` Không xử lý được · `INVALID` Không hợp lệ · `ERROR` Lỗi |
| `run` (job) | `QUEUED` Đang xếp hàng · `CLAIMED` Đã nhận · `RUNNING` Đang chạy · `COMPLETED` Hoàn tất · `FAILED` Thất bại · `CANCELLED` Đã hủy |
| `role` | `ADMIN` Quản trị viên · `MEMBER` Thành viên |
| `responsibility` | `TESTCASE_CREATE` Tạo test case · `TESTCASE_REVIEW` Duyệt test case · `TESTCASE_SELF_REVIEW` Tự duyệt test case của mình |
| `account` | `PENDING_REGISTRATION` Chưa đăng ký · `ACTIVE` Đang hoạt động · `SUSPENDED` Đã tạm khóa · `GUEST` Khách dùng thử |
| `project` | `ACTIVE` Hoạt động · `SUSPENDED` Tạm dừng · `ARCHIVED` Lưu trữ |

Mức độ khó tính từ `t_avail` theo `LEVELS` trong [agent/app/scenario/check.py](../agent/app/scenario/check.py) ([06](06-agent-sinh-kich-ban.md)).

Nhãn cục bộ khác `labels`:

| Vị trí | Nhãn | Khác biệt |
|---|---|---|
| Danh sách test case trong phiên sinh (`scenarioStatusLabel`) | `APPROVED` Đã duyệt; thêm `GENERATING` Đang sinh, `FAILED` Sinh lỗi | `labels.status.APPROVED` là "Đã phê duyệt". |
| Trạng thái phiên sinh (`sessionStatusLabel`) | `GENERATING` Đang sinh · `COMPLETED` Hoàn tất · `PARTIAL` Hoàn tất một phần · `FAILED` Sinh lỗi | — |
| Job đã xong (`jobStatus()` trong [run-store.ts](../frontend/src/features/simulator-runs/run-store.ts)) | `ERROR` Lỗi kịch bản | `labels.verdict.ERROR` là "Lỗi". |
| Job chưa xong (`jobStatus()`) | `QUEUED` Đang chờ · `CLAIMED` Bridge đã nhận · `RUNNING` Đang chạy · `FAILED` Lỗi · `CANCELLED` Đã hủy; `MODE_SWITCHED` Đã huỷ (đổi chế độ) | Khác `labels.run`. |
| Phiên chạy (`runStatusText()`) | SHARED `QUEUED`: "Đang chờ: vị trí #n"; OWN `QUEUED`: "Chờ Bridge kết nối", "Bridge đã nhận" hoặc "Đang gửi tới Bridge"; `FAILED` "Hoàn tất · có lỗi"; `CANCELLED` "Đã dừng" | — |
| Lỗi job (`ERROR_LABELS`) | Ví dụ `CARLA_UNREACHABLE` "Không kết nối được CARLA", `TIMEOUT` "Quá thời gian", `MISSING_RESULT` "Bridge không gửi kết quả" | — |
| Yếu tố phủ (`test-spec.tsx`) | `BEHAVIOUR_LABEL` (ví dụ `cut_in` "Tạt đầu / chen ngang"), `LIGHTING_LABEL` (`day` Ban ngày, `sunset` Hoàng hôn, `night` Ban đêm), `SPEED_BAND_LABEL` (`slow` Chậm, `legal` Đúng tốc độ, `over` Quá tốc độ, `stated` Theo mô tả) | — |
| Biểu đồ Tổng quan | "Pass", "Fail", "Error" | Tiếng Anh, khác `labels.verdict`. |
