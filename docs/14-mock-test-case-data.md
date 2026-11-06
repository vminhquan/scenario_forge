# 14 — Dữ liệu mẫu (seed)

Hai script trong `backend/app/`, chỉ dùng cho môi trường dev. API khởi động không tự seed.

| Script | Lệnh | Tạo |
|---|---|---|
| `seed.py` | `docker compose exec backend python -m app.seed` | 1 admin + 1 project |
| `seed_test_suite.py` | `docker compose exec backend python -m app.seed_test_suite [PROJECT_CODE]` | 24 test case APPROVED |

## 1. `app.seed` — admin và project đầu tiên

Biến môi trường:

| Biến | Mặc định |
|---|---|
| `INITIAL_ADMIN_EMAIL` | bắt buộc (lưu lowercase) |
| `INITIAL_ADMIN_PASSWORD` | bắt buộc |
| `INITIAL_ADMIN_DISPLAY_NAME` | `Scenario Forge Admin` |
| `INITIAL_PROJECT_NAME` | `Scenario Forge` |
| `INITIAL_PROJECT_CODE` | `DEFAULT` |

- User `ACTIVE`, membership vai trò `ADMIN` với mọi trách nhiệm mặc định của owner (`OWNER_DEFAULT_RESPONSIBILITIES`).
- Idempotent: user theo email, project theo `code`, membership theo `(project, user)` — đã có thì giữ, không đổi mật khẩu.

## 2. `app.seed_test_suite` — test case cho màn Test Suite

- Không truyền `PROJECT_CODE` ⇒ seed vào **mọi** project `ACTIVE` chưa xoá.
- Idempotent theo `title` trong project (đã có title thì bỏ qua).
- Mỗi case: `status = APPROVED`, `revision = 1`, `scenario_input = {"source": "SEED"}`, `created_by = decided_by = project.created_by`, `decided_at` rải trong 12 ngày gần nhất, `case_key = TC-{id:06d}`, `config_sha256` tính bằng `config_sha256(case)`, kèm 1 dòng `test_case_decisions` APPROVED. Tag tạo theo project nếu chưa có.
- Không có XOSC, không gắn `catalog_snapshot_id` ⇒ case thuộc chế độ `OWN` ([22](22-shared-runtime.md)); project ở `SHARED` không thấy chúng.
- Script không tạo `test_case_search_documents`; [Chưa xác minh] tài liệu tìm kiếm chỉ có sau lần khởi động API tiếp theo (`refresh_search_documents` dựng lại cho mọi case APPROVED).

### Dữ liệu (thứ tự trong `CASES`)

| # | Title | Map | Adversary | Environment | Danger | Tags |
|---:|---|---|---|---|---|---|
| 1 | Xe máy tạt đầu ở ngã tư khi trời mưa | Town03 | motorcycle | MidRainSunset | HIGH | intersection, rain, cut-in |
| 2 | Người đi bộ băng ngang đường ban đêm | Town10HD_Opt | pedestrian | MidRainyNight | HIGH | pedestrian, night |
| 3 | Xe tải phanh gấp trên cao tốc | Town04 | vehicle | ClearNoon | CRITICAL | highway, hard-brake |
| 4 | Ô tô vượt đèn đỏ cắt ngang từ bên trái | Town05 | vehicle | HardRainSunset | HIGH | red-light, intersection |
| 5 | Xe đạp đi ngược chiều ở đường hẹp | Town02 | cyclist | HardRainNight | MEDIUM | cyclist, oncoming |
| 6 | Trẻ em chạy ra từ sau xe đỗ | Town01 | pedestrian | ClearNoon | CRITICAL | pedestrian, occlusion, residential |
| 7 | Xe khách chuyển làn đột ngột trên cao tốc | Town04 | vehicle | CloudyNoon | HIGH | highway, lane-change |
| 8 | Xe máy vượt phải ở vòng xuyến | Town03 | motorcycle | SoftRainSunset | MEDIUM | roundabout, overtake |
| 9 | Xe phía trước dừng đột ngột khi tắc đường | Town10HD_Opt | vehicle | WetCloudyNoon | MEDIUM | traffic-jam, hard-brake |
| 10 | Người đi bộ băng qua vạch kẻ khi đèn xanh cho xe | Town05 | pedestrian | ClearSunset | HIGH | pedestrian, crosswalk, intersection |
| 11 | Xe rẽ trái cắt mặt tại ngã tư không đèn | Town07 | vehicle | ClearNoon | HIGH | intersection, left-turn |
| 12 | Xe đạp lạng lách giữa hai làn xe | Town10HD_Opt | cyclist | CloudySunset | MEDIUM | cyclist, lane-split |
| 13 | Xe nhập làn từ đường nhánh cao tốc | Town04 | vehicle | MidRainyNoon | CRITICAL | highway, merge |
| 14 | Người đi bộ say rượu đi dọc lòng đường | Town02 | pedestrian | ClearNight | HIGH | pedestrian, night, erratic |
| 15 | Xe máy chở hàng cồng kềnh lùi ra đường | Town01 | motorcycle | WetNoon | LOW | alley, reverse |
| 16 | Ô tô quay đầu giữa đường | Town05 | vehicle | CloudyNoon | HIGH | u-turn |
| 17 | Xe cứu thương vượt đèn đỏ | Town03 | vehicle | ClearSunset | CRITICAL | emergency, intersection, red-light |
| 18 | Người đi bộ mở cửa xe đỗ ven đường | Town10HD_Opt | pedestrian | SoftRainNoon | MEDIUM | dooring, occlusion |
| 19 | Xe tải lùi ra từ bãi đỗ | Town07 | vehicle | ClearNoon | LOW | parking, reverse |
| 20 | Xe máy ngã trước mặt khi đường trơn | Town03 | motorcycle | HardRainNoon | HIGH | rain, fall |
| 21 | Xe con chạy chậm ở làn trái cao tốc | Town04 | vehicle | ClearNoon | LOW | highway, slow-vehicle |
| 22 | Nhóm người đi bộ băng qua đường đông | Town05 | pedestrian | CloudySunset | HIGH | pedestrian, group |
| 23 | Xe đạp rẽ trái không xi nhan | Town02 | cyclist | WetCloudySunset | MEDIUM | cyclist, left-turn |
| 24 | Ô tô đi ngược chiều trên đường một chiều | Town01 | vehicle | ClearNight | CRITICAL | wrong-way, night |

Ego vehicle (`vehicle.tesla.model3`, `vehicle.toyota.prius`, `vehicle.nissan.micra`, `vehicle.mini.cooper_s`, `vehicle.audi.a2`, `vehicle.lincoln.mkz_2020`) và mô tả tiếng Việt: xem `CASES` trong script.

Phân bố:

| Field | Số case |
|---|---|
| Map | Town03 4, Town04 4, Town05 4, Town10HD_Opt 4, Town01 3, Town02 3, Town07 2 |
| Adversary | vehicle 11, pedestrian 6, motorcycle 4, cyclist 3 |
| Danger | HIGH 10, MEDIUM 6, CRITICAL 5, LOW 3 |

## 3. Kết quả filter mong đợi (`GET /test-cases`, project vừa seed, chế độ OWN)

| Filter | Case (# ở bảng trên) |
|---|---|
| `adversary_type=pedestrian` | 2, 6, 10, 14, 18, 22 |
| `map_code=Town05&danger_level=HIGH&danger_level=CRITICAL` | 4, 10, 16, 22 |
| `adversary_type=motorcycle&map_code=Town03` | 1, 8, 20 |
| `danger_level=CRITICAL` | 3, 6, 13, 17, 24 |
| `tag=intersection` | 1, 4, 10, 11, 17 |

## 4. Lưu ý khi test tìm kiếm

- `environment_code` của seed là tên preset thời tiết CARLA (`MidRainSunset`, `ClearNight`…). `POST /rag-search` suy filter môi trường thành `heavy_rain`, `wet_cloudy`, `night`, `fog` ([13](13-rag-search-filter.md)) ⇒ prompt có "mưa"/"ban đêm" sẽ **không** khớp case seed nào qua filter môi trường suy ra.
- Seed chỉ có `APPROVED`: không có case PENDING/REJECTED/DISCARDED để test luồng duyệt hay quy tắc suite chỉ nhận APPROVED; tạo thủ công hoặc qua Agent.
- Không có test case nào có version (không còn khái niệm version, [20](20-kich-ban-khong-version.md)).
- Không có seed user creator/reviewer riêng; thêm thành viên qua màn quản lý project.
