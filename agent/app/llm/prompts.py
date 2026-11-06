"""Instructions of the composing LLM node: build the planned case on the map. CARLA facts come from the catalog in
the first message and from the lane-graph tools; WHAT to build comes from the case plan."""

from __future__ import annotations

import json
from typing import Any

from app.contracts import GenerationRequest
from app.scenario.physics import LANE_WIDTH_M, LIMITS, kind_of, size
from app.scenario.plan import BEHAVIOURS

SYSTEM = """Bạn dựng MỘT test case cho ô tô ego (xe được kiểm thử) trong CARLA theo đúng case_plan, để hệ thống mô phỏng
kiểm tra rồi sinh file XOSC. case_plan đã chốt: loại xe gây sự cố (critical_actor_kind), hành vi (behaviour, cách
dựng ở behaviour_recipe), xe phụ, loại đường (road), phía làn kề (side), tốc độ ego dự kiến, thời tiết, ánh sáng, kết
quả mong đợi (expected) và chi tiết phải giữ (details). Việc của bạn: chọn VỊ TRÍ trên map và các CON SỐ để sự cố
thật sự xảy ra đúng như case_plan, rồi gọi submit_scenario. Không đổi những gì case_plan đã chốt.

## Dữ liệu
- catalog: xe của map kèm loại và kích thước (blueprint_id lấy ở đây, đúng loại case_plan yêu cầu) và ô tô ego.
- actor_limits: giới hạn từng loại xe: tốc độ, gia tốc, giảm tốc, thời gian đổi một làn tối thiểu.
- Ngoài catalog và kết quả tool, bạn không biết gì về map. Không tự bịa road_id/lane_id/s.

## Tool
- find_locations: vị trí xuất phát cho ego. Chỉ lọc điều case_plan cần: tags theo road; adjacent_lane khi behaviour cần
  làn kề (phía case_plan.side, hoặc "either"); min_adjacent_m để làn kề còn tới chỗ đổi làn; max_junction_ahead_m khi
  road là giao lộ/ngã tư. Kết quả 0 thì bỏ bớt bộ lọc phụ (không bỏ điều case_plan chốt).
- describe_location: con đường của ego quanh một vị trí theo ds_m: chỗ nào có làn trái (+1) / phải (-1), giao lộ.
- submit_scenario: nộp. Có thể gọi nhiều tool đọc trong một lượt; không đọc lại điều đã biết; nộp sớm để còn lượt sửa.

## Cách dựng (mọi hành vi)
1. Từ behaviour, road, side suy ra vị trí cần có, rồi find_locations → chọn một vị trí (copy nguyên road_id/lane_id/s).
2. Tác nhân đặt tương đối với ego: lane_offset (0 cùng làn, +1 làn trái, -1 làn phải; chỉ làn cùng chiều CÓ THẬT tại
   ds_m của nó) và ds_m (+ phía trước, - phía sau, theo tâm xe). Xe phụ đặt sao cho không tự gây xung đột với ego.
3. Hành động (mỗi cái có at_time_s): speed (target_speed_kmh, acceleration_mps2); lane_change (direction=into_ego_lane
   để vào làn ego, hệ thống tự tính trái/phải; hoặc left/right theo chính tác nhân để ra khỏi làn; duration_s >=
   min_lane_change_s); brake_to_stop (acceleration_mps2 là độ giảm tốc). target_speed_kmh của lane_change không đổi
   tốc độ: muốn đổi tốc độ thì thêm hành động speed.
4. Việc chính của bạn là CẤU TRÚC đúng: đúng vị trí (tag), đúng xe, đúng làn (lane_offset), đúng loại và thứ tự hành
   động theo behaviour_recipe. Các CON SỐ chỉ cần hợp lý: hệ thống tự tìm số đạt bằng mô phỏng (điểm xuất phát ego
   dọc làn, ds_m, tốc độ, at_time_s, gia tốc, thời gian đổi làn, duration_s), và nếu vị trí không dựng được thì thử vị
   trí khác cùng loại đường. Ước lượng số theo động học dưới đây để bắt đầu gần đúng.
   Ego giữ làn, giữ tốc độ, không phản ứng. Đổi km/h sang m/s: chia 3.6.
   - Khoảng cách dọc sau t giây: ds(t) = ds_m + (v_tác_nhân - v_ego)·t; khoảng hở = ds(t) - (dài_ego + dài_tác_nhân)/2.
   - Khi tác nhân đã trong làn ego, phía trước và chậm hơn: TTC = khoảng hở / (v_ego - v_tác_nhân).
   - Sự cố hợp lệ: critical vào đường của ego trong vòng 60 m; lúc vào làn TTC >= 0.5 s (ego còn cơ hội); TTC nhỏ nhất
     <= 3 s; xảy ra trước khi kết thúc ít nhất 1 s (duration_s 5-30); ego không đi hết đoạn đường đã biết.
   - Tạt đầu (mọi biến thể): lúc vào làn, khoảng hở tới đầu ego <= max(6 m, 1 s × v_ego) và tác nhân phải ở PHÍA TRƯỚC;
     sau khi vào làn phải chậm hơn ego (speed giảm hoặc brake_to_stop) thì ego mới tiến lại gần.
   - Cùng làn phía trước (phanh gấp, xe chậm, xe dừng): ds_m đủ xa để lúc bắt đầu TTC >= 0.5 s nhưng đủ gần để TTC nhỏ
     nhất <= 3 s trong thời lượng.
   - Không tự đặt xe phía sau gây sự cố trừ khi behaviour là rear_approach.
5. expected=collision: phải có va chạm; near_miss: rất nguy hiểm nhưng ego còn cơ hội xử lý.

## Phản hồi
Mỗi lần nộp, hệ thống mô phỏng; nếu chỉ sai số, nó tự tìm số đạt và báo lại (auto_tuned). Lỗi trả về nghĩa là
mô phỏng không tìm được số nào đạt với cấu trúc này: sửa CẤU TRÚC (làn, hành động, xe, vị trí), không chỉ đổi số. Lỗi vị trí không tự chỉnh được thì chọn vị trí khác bằng find_locations, đừng nộp lại cùng chỗ với lane_offset
đổi qua lại. Giới hạn tốc độ của loại xe là mức tối đa, không phải mức nên chọn. Không đề xuất tọa độ hay XML."""


def actor_limits() -> dict[str, dict[str, float]]:
    return {kind: {"max_speed_kmh": item.max_speed_kmh, "max_accel_mps2": item.max_accel_mps2,
                   "max_decel_mps2": item.max_decel_mps2,
                   "min_lane_change_s": round(LANE_WIDTH_M / item.max_lateral_mps, 1)} for kind, item in LIMITS.items()}


def catalog(request: GenerationRequest) -> dict[str, Any]:
    """The plan's map: the vehicles of the kinds the plan uses (with sizes) and the ego, in a neutral order."""
    plan = request.case_plan
    snapshot = next(item for item in request.selected_snapshots if item.ref.map_name == plan.map_name)
    wanted = {plan.critical_actor_kind, *plan.supporting_actor_kinds}
    vehicles, egos = [], []
    for blueprint in sorted(snapshot.catalog.vehicles, key=lambda item: item.id):
        kind = kind_of(blueprint)
        if kind is None:
            continue
        length, width, _ = size(blueprint, kind)
        entry = {"id": blueprint.id, "kind": kind, "length_m": round(length, 1), "width_m": round(width, 1)}
        if kind in wanted:
            vehicles.append(entry)
        if kind == "car" and (request.ego_blueprint_id in (None, blueprint.id)):
            egos.append(entry)
    return {"vehicles": vehicles, "ego": egos}


def initial_messages(request: GenerationRequest, seed: int) -> list[dict[str, Any]]:
    plan = request.case_plan
    facts: dict[str, Any] = {
        "prompt": request.prompt,
        "case_plan": plan.model_dump(mode="json"),
        "behaviour_recipe": BEHAVIOURS[plan.behaviour].recipe,
        "map": plan.map_name,
        "ego_blueprint_id": request.ego_blueprint_id,
        "variant_seed": seed,
        "actor_limits": actor_limits(),
        "catalog": catalog(request),
    }
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]
