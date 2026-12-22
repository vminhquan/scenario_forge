"use client";

import { Fragment } from "react";

import type { TestCase } from "@/lib/api";

/** scenario_input.test_spec do Backend ghi (generation/test_spec.py), theo cấu trúc ISO 34505:2025. */
type TestObjective = {
  category: "FUNCTIONAL_SAFETY" | "SOTIF" | "NON_SAFETY";
  statement: string;
  odd_position: "INSIDE" | "BOUNDARY" | "OUTSIDE";
  requirement_ref: string | null;
};
type ScenarioTag = { group: "dynamic" | "scenery" | "environment" | "scenario"; key: string; value: string };
type TestScenario = {
  map_name: string; title: string; behaviour: string; critical_actor_kind: string; supporting_actor_kinds: string[];
  side: string | null; road: string | null; ego_speed_kmh: number; weather_preset: string; lighting: string;
  expected?: string; details: string; speed_band?: string | null;
  parked_vehicles?: number; bystanders?: number;
};
type TestPlatform = {
  type: string; simulator: string; carla_version: string; carla_source: "SHARED" | "BRIDGE" | "IMPORT";
  scenario_format: string; runner: string;
  opendrive?: { format: string; version: string | null; hash: string | null } | null;
};
type TestSpec = {
  spec_version: string; standard: string; objective: TestObjective | null; test_scenario: TestScenario | null;
  pass_criteria: { pass: string; fail: string; invalid?: string; metric: string }; platform: TestPlatform;
  tags_iso34504?: ScenarioTag[];
};

// Quy tắc pass/fail duy nhất dùng để chấm mọi run (Backend bridge/verdict.py), kể cả test case lưu không có spec.
const PASS_CRITERIA: { pass: string; fail: string; invalid?: string; metric: string } = {
  pass: "Ego không va chạm", fail: "Ego va chạm (CollisionTest > 0)", metric: "CollisionTest",
};

export const TAG_GROUP_LABEL: Record<string, string> = {
  dynamic: "Dynamic elements", scenery: "Scenery", environment: "Environmental conditions", scenario: "Thông tin kịch bản",
};
export const TAG_KEY_LABEL: Record<string, string> = {
  critical_behaviour: "Hành vi tác nhân", critical_actor: "Tác nhân gây sự cố", supporting_actor: "Xe phụ",
  ego_behaviour: "Hành vi ego", critical_side: "Phía tác nhân", road: "Loại đường", weather: "Thời tiết",
  lighting: "Ánh sáng", expected_outcome: "Diễn biến dự kiến", objective_category: "Loại mục tiêu",
};

const CATEGORY_LABEL: Record<TestObjective["category"], string> = {
  FUNCTIONAL_SAFETY: "An toàn chức năng (ISO 26262)",
  SOTIF: "SOTIF (ISO 21448)",
  NON_SAFETY: "Không liên quan an toàn",
};
const ODD_LABEL: Record<TestObjective["odd_position"], string> = {
  INSIDE: "Trong ODD",
  BOUNDARY: "Biên ODD",
  OUTSIDE: "Ngoài ODD",
};
export const BEHAVIOUR_LABEL: Record<string, string> = {
  cut_in: "Tạt đầu / chen ngang",
  cut_in_brake: "Tạt đầu rồi phanh gấp",
  overtake_cut_in: "Vượt từ phía sau rồi tạt đầu",
  occluded_cut_in: "Xe bị che khuất lao ra",
  weaving: "Lạng lách / đánh võng",
  sudden_brake: "Xe phía trước phanh gấp",
  slow_vehicle: "Xe phía trước chạy rất chậm",
  stopped_vehicle: "Xe dừng giữa làn",
  cut_out_reveal: "Xe phía trước tránh, lộ ra xe dừng",
  pedestrian_crossing: "Người đi bộ băng qua đường",
  occluded_pedestrian: "Người đi bộ lao ra từ sau xe đỗ",
};
const ROAD_LABEL: Record<string, string> = {
  straight: "Đường thẳng", curve: "Khúc cua", junction_approach: "Gần giao lộ", intersection_4way_approach: "Gần ngã tư",
};
export const LIGHTING_LABEL: Record<string, string> = { day: "Ban ngày", sunset: "Hoàng hôn", night: "Ban đêm" };
// Các dải tốc độ của ego (agent app/scenario/coverage.py SPEED_BANDS), tính theo giới hạn OpenDRIVE của đường.
export const SPEED_BAND_LABEL: Record<string, string> = { slow: "Chậm", legal: "Đúng tốc độ", over: "Quá tốc độ", stated: "Theo mô tả" };
const EXPECTED_LABEL: Record<string, string> = { near_miss: "Suýt va chạm", collision: "Va chạm" };
const SOURCE_LABEL: Record<TestPlatform["carla_source"], string> = {
  SHARED: "máy mặc định", BRIDGE: "từ Bridge của bạn", IMPORT: "dữ liệu được import",
};

export function testSpecOf(testCase: TestCase): TestSpec | null {
  const spec = testCase.scenario_input?.test_spec;
  return spec && typeof spec === "object" && "spec_version" in spec ? (spec as TestSpec) : null;
}

function measured(input: Record<string, unknown>): { entry: number | null; min: number | null } {
  const incident = (input?.validation as { incident?: Record<string, unknown> } | undefined)?.incident ?? {};
  const value = (key: string) => (typeof incident[key] === "number" ? (incident[key] as number) : null);
  return { entry: value("entry_ttc_s"), min: value("min_ttc_s") };
}

function Panel({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">{title}</div>
          {subtitle && <div className="panel-subtitle">{subtitle}</div>}
        </div>
      </div>
      {children}
    </div>
  );
}

const MISSING = "Chưa có đặc tả (test case tạo trước khi hỗ trợ).";

/** Các khối test case theo ISO 34505: định danh, mục tiêu, test scenario, pass/fail, nền tảng, phép đo mức nguy hiểm. */
export function TestSpecSection({ testCase }: { testCase: TestCase }) {
  const spec = testSpecOf(testCase);
  const objective = spec?.objective ?? null;
  const scenario = spec?.test_scenario ?? null;
  const criteria = spec?.pass_criteria ?? PASS_CRITERIA;
  const platform = spec?.platform ?? testCase.platform;
  const ttc = measured(testCase.scenario_input);
  const tags = spec?.tags_iso34504 ?? [];
  return (
    <section className="detail-grid">
      <Panel title="Định danh & phiên bản">
        <dl className="details">
          <dt>Mã test case</dt><dd>{testCase.case_key}</dd>
          <dt>Lần sửa</dt><dd>#{testCase.revision}</dd>
          <dt>Đặc tả</dt><dd>{spec ? `${spec.spec_version} · ${spec.standard}` : "—"}</dd>
          <dt>XOSC sha256</dt><dd>{testCase.xosc_sha256 ? testCase.xosc_sha256.slice(0, 12) : "—"}</dd>
        </dl>
      </Panel>

      <Panel title="Mục tiêu kiểm thử">
        {objective ? (
          <dl className="details">
            <dt>Mục tiêu</dt><dd>{objective.statement}</dd>
            <dt>Loại</dt><dd>{CATEGORY_LABEL[objective.category] ?? objective.category}</dd>
            <dt>Vị trí so với ODD</dt>
            <dd>{ODD_LABEL[objective.odd_position] ?? objective.odd_position} <span className="muted">(planner ước lượng)</span></dd>
            <dt>Yêu cầu liên quan</dt><dd>{objective.requirement_ref ?? "—"}</dd>
          </dl>
        ) : <div className="inline-note">{MISSING}</div>}
      </Panel>

      <Panel title="Test scenario">
        {scenario ? (
          <dl className="details">
            <dt>Tình huống</dt><dd>{BEHAVIOUR_LABEL[scenario.behaviour] ?? scenario.behaviour}</dd>
            <dt>Tác nhân gây sự cố</dt><dd>{scenario.critical_actor_kind}{scenario.supporting_actor_kinds.length ? ` · xe phụ: ${scenario.supporting_actor_kinds.join(", ")}` : ""}</dd>
            <dt>Map · đường</dt><dd>{scenario.map_name} · {scenario.road ? ROAD_LABEL[scenario.road] ?? scenario.road : "bất kỳ"}{scenario.side ? ` · làn ${scenario.side === "left" ? "trái" : "phải"}` : ""}</dd>
            {scenario.speed_band && <><dt>Dải tốc độ</dt><dd>{SPEED_BAND_LABEL[scenario.speed_band] ?? scenario.speed_band}</dd></>}
            <dt>Thời tiết · ánh sáng</dt><dd>{scenario.weather_preset} · {LIGHTING_LABEL[scenario.lighting] ?? scenario.lighting}</dd>
            <dt>Tốc độ ego</dt><dd>{scenario.ego_speed_kmh} km/h</dd>
            {(scenario.parked_vehicles || scenario.bystanders) ? <><dt>Nền theo mô tả</dt><dd>{scenario.parked_vehicles ?? 0} xe đỗ ven đường · {scenario.bystanders ?? 0} người đứng</dd></> : null}
            {scenario.expected && <><dt>Diễn biến dự kiến</dt><dd>{EXPECTED_LABEL[scenario.expected] ?? scenario.expected} (khi ego không phản ứng)</dd></>}
            {scenario.details && <><dt>Chi tiết giữ từ mô tả</dt><dd>{scenario.details}</dd></>}
          </dl>
        ) : <div className="inline-note">{MISSING}</div>}
      </Panel>

      <Panel title="Kết quả mong đợi (Pass/Fail)" subtitle={`Tiêu chí: ${criteria.metric}`}>
        <dl className="details">
          <dt><span className="verdict PASS">Pass</span></dt><dd>{criteria.pass}</dd>
          <dt><span className="verdict FAIL">Fail</span></dt><dd>{criteria.fail}</dd>
          {criteria.invalid && <><dt><span className="verdict INVALID">Không hợp lệ</span></dt><dd>{criteria.invalid}</dd></>}
          <dt>Criticality đo được</dt>
          <dd>
            TTC lúc vào đường ego {ttc.entry ?? "—"} s · TTC nhỏ nhất {ttc.min ?? "—"} s
            <span className="muted"> (mô phỏng, ego không phản ứng)</span>
          </dd>
        </dl>
      </Panel>

      <Panel title="Nền tảng kiểm thử (Platform)">
        {platform ? (
          <dl className="details">
            <dt>Môi trường</dt><dd>Mô phỏng · {platform.simulator} {platform.carla_version} · {SOURCE_LABEL[platform.carla_source] ?? platform.carla_source}</dd>
            <dt>Bộ chạy</dt><dd>{platform.runner}</dd>
            <dt>Định dạng kịch bản</dt><dd>{platform.scenario_format}</dd>
            <dt>Bản đồ</dt>
            <dd>
              {platform.opendrive
                ? <>ASAM OpenDRIVE {platform.opendrive.version ?? ""}{platform.opendrive.hash && <span className="muted"> · sha256 {platform.opendrive.hash.slice(0, 12)}</span>}</>
                : "ASAM OpenDRIVE (bản đồ CARLA)"}
            </dd>
          </dl>
        ) : <div className="inline-note">Test case chưa gắn dữ liệu CARLA nên chưa xác định được phiên bản.</div>}
      </Panel>

      <Panel title="Tag phân loại kịch bản">
        {tags.length ? (
          <dl className="details">
            {Object.keys(TAG_GROUP_LABEL).filter((group) => tags.some((tag) => tag.group === group)).map((group) => (
              <Fragment key={group}>
                <dt>{TAG_GROUP_LABEL[group]}</dt>
                <dd>{tags.filter((tag) => tag.group === group).map((tag) => (
                  <span key={`${tag.key}:${tag.value}`} className="tag" title={TAG_KEY_LABEL[tag.key] ?? tag.key}>
                    {TAG_KEY_LABEL[tag.key] ?? tag.key}: {tag.value}
                  </span>
                ))}</dd>
              </Fragment>
            ))}
          </dl>
        ) : <div className="inline-note">{MISSING}</div>}
      </Panel>
    </section>
  );
}
