"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError, RunTrace, RunVerdict, SimulatorRunJob, SnapshotLanes, TraceFrame } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { Icon } from "@/shared/ui/icons";
import { parseXosc } from "@/features/console/xosc-preview";

/**
 * Replay nhìn từ trên xuống cho một test case của simulator run, dựng từ trace.v1 mà Bridge ghi lại
 * (docs/07-bridge-va-chay-kich-ban.md).
 *
 * Toạ độ: trace và làn đường dùng toạ độ thế giới của CARLA (x hướng tới trước, y sang phải, hệ tay trái).
 * Vẽ trục y của CARLA hướng xuống trên canvas cho đúng góc nhìn từ trên của spectator CARLA, không bị lật gương.
 * Khi đó yaw của CARLA (độ, theo chiều kim đồng hồ khi nhìn từ trên) chỉ là một phép xoay canvas thông thường.
 * Tuyến dự kiến lấy từ .xosc, vốn theo hệ toạ độ OpenSCENARIO (hệ tay phải).
 * Agent ghi y và heading với dấu đảo (XOSC_FLIP_Y, docs/19), nên ở đây y được đảo lại.
 * Việc đảo được đối chiếu với trace (vị trí ghi đầu tiên của ego) và bỏ qua khi tệp không bị đảo.
 */

type Pose = { x: number; y: number; yaw: number; speed: number };
type Point = { x: number; y: number };
type Camera = "follow" | "fit";
type Prepared = {
  trace: RunTrace;
  egoId: number | null;
  duration: number;
  frames: TraceFrame[];
  /** actor id -> [x, y, yaw, speed] ở từng frame. */
  byFrame: Map<number, [number, number, number, number]>[];
  egoPath: (Point & { t: number; speed: number })[];
  bounds: { minX: number; minY: number; maxX: number; maxY: number };
};
type Planned = { points: Point[]; flipped: boolean } | null;
type Palette = Record<"bg" | "road" | "laneEdge" | "center" | "fg" | "muted" | "ego" | "actor" | "walker" | "collision" | "planned" | "font", string>;

const SPEEDS = [0.5, 1, 2] as const;
const FOLLOW_SCALE = 7; // px trên mỗi mét, trước khi zoom
const EGO_ROLES = new Set(["hero", "ego"]);

function egoOf(trace: RunTrace): number | null {
  const entries = Object.entries(trace.actors);
  const ego = entries.find(([, actor]) => EGO_ROLES.has((actor.role ?? "").toLowerCase())) ?? entries[0];
  return ego ? Number(ego[0]) : null;
}

function prepare(trace: RunTrace): Prepared {
  const frames = [...(trace.frames ?? [])].sort((a, b) => a.t - b.t);
  const egoId = egoOf(trace);
  const byFrame = frames.map((frame) => new Map(frame.a.map(([id, x, y, yaw, speed]) => [id, [x, y, yaw, speed] as [number, number, number, number]])));
  const egoPath: Prepared["egoPath"] = [];
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  frames.forEach((frame, index) => {
    frame.a.forEach(([, x, y]) => {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
    });
    const ego = egoId === null ? undefined : byFrame[index].get(egoId);
    if (ego) egoPath.push({ t: frame.t, x: ego[0], y: ego[1], speed: ego[3] });
  });
  if (!Number.isFinite(minX)) { minX = -50; minY = -50; maxX = 50; maxY = 50; }
  const last = frames.length ? frames[frames.length - 1].t : 0;
  const duration = Math.max(last, trace.summary?.duration_s ?? 0, 0.1);
  return { trace, egoId, duration, frames, byFrame, egoPath, bounds: { minX, minY, maxX, maxY } };
}

/** Chỉ số frame cuối cùng có thời điểm <= t. */
function frameIndex(frames: TraceFrame[], t: number): number {
  let lo = 0, hi = frames.length - 1;
  if (hi < 0 || t <= frames[0].t) return 0;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].t <= t) lo = mid; else hi = mid - 1;
  }
  return lo;
}

function poseAt(data: Prepared, id: number, t: number, index = frameIndex(data.frames, t)): Pose | null {
  const a = data.byFrame[index]?.get(id);
  if (!a) return null;
  const next = data.byFrame[index + 1]?.get(id);
  if (!next) return { x: a[0], y: a[1], yaw: a[2], speed: a[3] };
  const t0 = data.frames[index].t;
  const t1 = data.frames[index + 1].t;
  const k = t1 > t0 ? Math.min(1, Math.max(0, (t - t0) / (t1 - t0))) : 0;
  const turn = ((((next[2] - a[2]) % 360) + 540) % 360) - 180; // xoay theo chiều ngắn nhất
  return { x: a[0] + (next[0] - a[0]) * k, y: a[1] + (next[1] - a[1]) * k, yaw: a[2] + turn * k, speed: a[3] + (next[3] - a[3]) * k };
}

/** Tuyến dự kiến của ego trong .xosc, theo toạ độ CARLA: vị trí xuất phát của ego, rồi các waypoint của tuyến. */
function plannedRoute(xosc: string, data: Prepared | null): Planned {
  const parsed = parseXosc(xosc);
  const hero = parsed.entities.find((item) => EGO_ROLES.has(item.name.toLowerCase())) ?? parsed.entities[0];
  const raw: Point[] = [
    ...(hero && hero.x !== null && hero.y !== null ? [{ x: hero.x, y: hero.y }] : []),
    ...parsed.route,
  ];
  if (raw.length < 2) return null;
  let flipped = true; // mặc định của Agent (XOSC_FLIP_Y=true)
  const start = data?.egoPath[0];
  if (start && hero && hero.x !== null && hero.y !== null) {
    const asIs = Math.hypot(hero.x - start.x, hero.y - start.y);
    const mirrored = Math.hypot(hero.x - start.x, -hero.y - start.y);
    flipped = mirrored <= asIs;
  }
  return { points: raw.map((p) => ({ x: p.x, y: flipped ? -p.y : p.y })), flipped };
}

function readPalette(): Palette {
  const style = getComputedStyle(document.body);
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    bg: v("--bg-subtle", "#fafafa"),
    road: v("--bg-active", "#ebebeb"),
    laneEdge: v("--border-strong", "#d4d4d4"),
    center: v("--faint", "#8f8f8f"),
    fg: v("--fg", "#171717"),
    muted: v("--muted", "#666666"),
    ego: v("--blue", "#006bff"),
    actor: v("--amber", "#a35200"),
    walker: v("--green", "#107d32"),
    collision: v("--red", "#cb2a2f"),
    planned: v("--purple", "#7d25b9"),
    // Font của canvas không dùng được var(). Giá trị custom property trả về đã được thay sẵn các tham chiếu var().
    font: v("--font-sans", "sans-serif"),
  };
}

/** Đường tim làn gom theo bề rộng (bước 0.5 m) thành path trong không gian thế giới, để một lần stroke vẽ cả nhóm. */
function lanePaths(lanes: SnapshotLanes | null) {
  if (!lanes) return null;
  const groups = new Map<number, Path2D>();
  const centre = new Path2D();
  lanes.lanes.forEach((lane) => {
    if (lane.points.length < 2) return;
    const width = Math.max(1, Math.round((lane.width || 3.5) * 2) / 2);
    const path = groups.get(width) ?? new Path2D();
    groups.set(width, path);
    lane.points.forEach(([x, y], index) => {
      if (index === 0) { path.moveTo(x, y); centre.moveTo(x, y); } else { path.lineTo(x, y); centre.lineTo(x, y); }
    });
  });
  return { groups: [...groups.entries()], centre };
}

const fmt = (value: number | null | undefined, digits = 1, unit = "") => (value === null || value === undefined || !Number.isFinite(value) ? "—" : `${value.toFixed(digits)}${unit}`);

/** Bản ghi cần replay: một simulator run của test case, hoặc lần chạy no-brain lúc sinh test case. */
type ReplaySource = { kind: "run"; runId: number; caseId: number } | { kind: "validation"; caseId: number };
/** Thông tin panel bên cạnh hiển thị kèm bản ghi. */
type ReplayResult = {
  title: string; verdict: RunVerdict | null; collision: boolean | null; minTtc: number | null;
  /** Người lái ego được hiển thị: luôn là `ads` nếu có; nếu không thì lấy từ trace, rồi tới `fallbackAds`. */
  ads?: string; fallbackAds?: string | null;
};

/** Tải trace, test case (catalog snapshot + .xosc) và làn đường. Chỉ trace là bắt buộc. */
function useReplayData(source: ReplaySource) {
  const { kind, caseId } = source;
  const runId = source.kind === "run" ? source.runId : null;
  const { session } = useSession();
  const token = session?.access_token;
  const [state, setState] = useState<{ data: Prepared | null; lanes: SnapshotLanes | null; xosc: string | null; error: string; notes: string[]; loading: boolean }>(
    { data: null, lanes: null, xosc: null, error: "", notes: [], loading: true },
  );
  useEffect(() => {
    if (!token) return;
    let active = true;
    const notes: string[] = [];
    const trace = (runId !== null ? api.getRunTrace(token, runId, caseId) : api.getValidationTrace(token, caseId)).then(prepare);
    const extras = api.getCase(token, caseId).then(async (testCase) => {
      if (!testCase.catalog_snapshot_id) notes.push("Test case không gắn snapshot bản đồ nên không vẽ được làn đường.");
      const [lanes, xosc] = await Promise.all([
        testCase.catalog_snapshot_id
          ? api.getSnapshotLanes(token, testCase.catalog_snapshot_id).catch(() => { notes.push("Không tải được làn đường của bản đồ."); return null; })
          : null,
        testCase.xosc_artifact_id
          ? api.downloadXosc(token, caseId).then((blob) => blob.text()).catch(() => { notes.push("Không tải được tệp .xosc (tuyến dự kiến)."); return null; })
          : null,
      ]);
      return { lanes, xosc };
    }).catch(() => { notes.push("Không tải được chi tiết test case (làn đường, tuyến dự kiến)."); return { lanes: null, xosc: null }; });
    Promise.all([trace, extras])
      .then(([data, { lanes, xosc }]) => { if (active) setState({ data, lanes, xosc, error: "", notes, loading: false }); })
      .catch((reason) => {
        if (!active) return;
        const error = reason instanceof ApiError && reason.status === 404
          ? kind === "validation"
            ? "Test case chưa có bản ghi chạy thử với ego vô tri: chỉ có khi lúc sinh, kịch bản được kiểm chứng trên CARLA qua Bridge (bản 0.9.0 trở lên) và chưa bị sửa sau đó."
            : "Chưa có bản ghi preview cho test case này (Bridge chưa gửi trace)."
          : reason instanceof ApiError ? reason.message : "Không tải được bản ghi preview.";
        setState({ data: null, lanes: null, xosc: null, error, notes: [], loading: false });
      });
    return () => { active = false; };
  }, [token, kind, runId, caseId]);
  return state;
}

function Replay({ source, result, onClose }: { source: ReplaySource; result: ReplayResult; onClose?: () => void }) {
  const { data, lanes, xosc, error, notes, loading } = useReplayData(source);
  if (loading) return <div className="inline-note"><span className="spinner" />Đang tải bản ghi preview…</div>;
  if (error || !data) {
    const tone = source.kind === "validation" ? "notice-info" : "notice-error";
    return <div className={`notice ${tone} replay-note`}>{error || "Không có dữ liệu preview."}</div>;
  }
  if (!data.frames.length) return <div className="inline-note">Bản ghi preview không có khung hình nào.</div>;
  const hit = source.kind === "validation" ? (data.trace.events ?? []).find((event) => event.type === "collision") : undefined;
  return (
    <>
      {source.kind === "validation" && (
        <div className={`replay-callout ${hit ? "is-crash" : ""}`} role="note">
          {hit
            ? <>Không có ADS: ego giữ làn, giữ tốc độ và <strong>va chạm lúc {hit.t.toFixed(1)} s</strong>. ADS phải xử lý được tình huống này.</>
            : <>Không có ADS: lần chạy này không ghi nhận va chạm.</>}
        </div>
      )}
      <ReplayView data={data} lanes={lanes} xosc={xosc} notes={notes} result={result} onClose={onClose} />
    </>
  );
}

/** Bản ghi simulator run của một test case (ego do ADS của run lái). */
export function RunReplay({ runId, job, runAds, onClose }: { runId: number; job: SimulatorRunJob; runAds: string | null; onClose?: () => void }) {
  return (
    <Replay
      source={{ kind: "run", runId, caseId: job.test_case_id }}
      result={{ title: "Phiên chạy", verdict: job.verdict, collision: job.collision, minTtc: job.min_ttc_seconds, fallbackAds: runAds }}
      onClose={onClose}
    />
  );
}

/** Test case như lúc được sinh: lần chạy CARLA no-brain (ego giữ làn, giữ tốc độ), ghi lại khi kiểm chứng. */
export function CaseReplay({ caseId }: { caseId: number }) {
  return (
    <Replay
      source={{ kind: "validation", caseId }}
      result={{ title: "Kiểm chứng khi sinh", verdict: null, collision: null, minTtc: null, ads: "no-brain (vô tri)" }}
    />
  );
}

function ReplayView({ data, lanes, xosc, notes, result, onClose }: {
  data: Prepared; lanes: SnapshotLanes | null; xosc: string | null; notes: string[]; result: ReplayResult; onClose?: () => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const [camera, setCamera] = useState<Camera>("follow");
  const [zoom, setZoom] = useState(1);

  const planned = useMemo(() => {
    if (!xosc) return null;
    try { return plannedRoute(xosc, data); } catch { return null; }
  }, [xosc, data]);
  const paths = useMemo(() => lanePaths(lanes), [lanes]);
  const collisions = useMemo(() => (data.trace.events ?? []).filter((event) => event.type === "collision").sort((a, b) => a.t - b.t), [data]);
  const fitBounds = useMemo(() => {
    const b = { ...data.bounds };
    planned?.points.forEach((p) => { b.minX = Math.min(b.minX, p.x); b.maxX = Math.max(b.maxX, p.x); b.minY = Math.min(b.minY, p.y); b.maxY = Math.max(b.maxY, p.y); });
    return b;
  }, [data, planned]);

  // Vòng lặp animation đọc các ref này. State của React sao chép chúng cho các nút điều khiển.
  const timeRef = useRef(0);
  const view = useRef({ playing: false, speed: 1, camera: "follow" as Camera, zoom: 1, dirty: true });
  useEffect(() => { view.current = { ...view.current, playing, speed, camera, zoom, dirty: true }; }, [playing, speed, camera, zoom]);
  const seek = useCallback((t: number) => {
    const next = Math.min(Math.max(0, t), data.duration);
    timeRef.current = next;
    view.current.dirty = true;
    setTime(next);
  }, [data.duration]);

  // Vòng lặp vẽ và phát.
  useEffect(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let palette = readPalette();
    let width = 0, height = 0, dpr = 1;
    const resize = () => {
      dpr = window.devicePixelRatio || 1;
      width = wrap.clientWidth;
      height = wrap.clientHeight;
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      view.current.dirty = true;
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(wrap);
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const onScheme = () => { palette = readPalette(); view.current.dirty = true; };
    scheme.addEventListener("change", onScheme);
    // Đổi theme qua class / data attribute trên <html> cũng làm đổi token màu.
    const themeObserver = new MutationObserver(onScheme);
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-theme", "style"] });

    const draw = (t: number) => {
      const { camera: cam, zoom: z } = view.current;
      const index = frameIndex(data.frames, t);
      const ego = data.egoId !== null ? poseAt(data, data.egoId, t, index) : null;
      let scale: number, cx: number, cy: number;
      if (cam === "follow" && ego) {
        scale = FOLLOW_SCALE * z;
        cx = ego.x; cy = ego.y;
      } else {
        const b = fitBounds;
        const spanX = Math.max(20, b.maxX - b.minX + 20);
        const spanY = Math.max(20, b.maxY - b.minY + 20);
        scale = Math.min(width / spanX, height / spanY) * z;
        cx = (b.minX + b.maxX) / 2; cy = (b.minY + b.maxY) / 2;
      }
      const sx = (x: number) => (x - cx) * scale + width / 2;
      const sy = (y: number) => (y - cy) * scale + height / 2;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = palette.bg;
      ctx.fillRect(0, 0, width, height);

      // Làn đường, vẽ trong không gian thế giới.
      if (paths) {
        ctx.save();
        ctx.setTransform(dpr * scale, 0, 0, dpr * scale, dpr * (width / 2 - cx * scale), dpr * (height / 2 - cy * scale));
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.strokeStyle = palette.laneEdge;
        paths.groups.forEach(([w, path]) => { ctx.lineWidth = w + 2 / scale; ctx.stroke(path); });
        ctx.strokeStyle = palette.road;
        paths.groups.forEach(([w, path]) => { ctx.lineWidth = w; ctx.stroke(path); });
        ctx.strokeStyle = palette.center;
        ctx.globalAlpha = 0.5;
        ctx.lineWidth = 1 / scale;
        ctx.setLineDash([2, 3]);
        ctx.stroke(paths.centre);
        ctx.restore();
      }

      const polyline = (points: Point[], until = points.length) => {
        ctx.beginPath();
        for (let i = 0; i < until; i++) {
          const p = points[i];
          if (i === 0) ctx.moveTo(sx(p.x), sy(p.y)); else ctx.lineTo(sx(p.x), sy(p.y));
        }
      };
      // Tuyến dự kiến (nét đứt), toàn bộ quỹ đạo ego (mờ), đoạn đã đi tới thời điểm hiện tại.
      if (planned) {
        ctx.save();
        ctx.strokeStyle = palette.planned;
        ctx.lineWidth = 2;
        ctx.setLineDash([8, 6]);
        ctx.globalAlpha = 0.85;
        polyline(planned.points);
        ctx.stroke();
        ctx.restore();
      }
      if (data.egoPath.length > 1) {
        ctx.save();
        ctx.strokeStyle = palette.ego;
        ctx.lineWidth = 2;
        ctx.globalAlpha = 0.2;
        polyline(data.egoPath);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.lineWidth = 3;
        ctx.lineJoin = "round";
        const upto = data.egoPath.findIndex((p) => p.t > t);
        polyline(data.egoPath, upto === -1 ? data.egoPath.length : upto);
        if (ego) ctx.lineTo(sx(ego.x), sy(ego.y));
        ctx.stroke();
        ctx.restore();
      }

      // Dấu va chạm: đậm khi đã xảy ra, chỉ viền khi chưa xảy ra.
      collisions.forEach((event) => {
        const x = sx(event.x), y = sy(event.y);
        ctx.save();
        ctx.strokeStyle = palette.collision;
        ctx.fillStyle = palette.collision;
        ctx.lineWidth = 2;
        ctx.globalAlpha = event.t <= t ? 1 : 0.45;
        ctx.beginPath();
        ctx.arc(x, y, 9, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(x - 5, y - 5); ctx.lineTo(x + 5, y + 5); ctx.moveTo(x + 5, y - 5); ctx.lineTo(x - 5, y + 5);
        ctx.stroke();
        ctx.restore();
      });

      // Các actor của frame hiện tại. Vẽ ego sau cùng để nằm trên cùng.
      const ids = [...(data.byFrame[index]?.keys() ?? [])].sort((a, b) => (a === data.egoId ? 1 : b === data.egoId ? -1 : 0));
      ids.forEach((id) => {
        const pose = id === data.egoId ? ego : poseAt(data, id, t, index);
        if (!pose) return;
        const meta = data.trace.actors[String(id)];
        const isEgo = id === data.egoId;
        const walker = meta?.kind === "walker";
        const length = Math.max(0.5, meta?.length || (walker ? 0.6 : 4.5)) * scale;
        const widthPx = Math.max(0.5, meta?.width || (walker ? 0.6 : 2)) * scale;
        const color = isEgo ? palette.ego : walker ? palette.walker : palette.actor;
        ctx.save();
        ctx.translate(sx(pose.x), sy(pose.y));
        ctx.rotate((pose.yaw * Math.PI) / 180);
        ctx.fillStyle = color;
        ctx.strokeStyle = palette.bg;
        ctx.lineWidth = 1;
        if (walker) {
          ctx.beginPath();
          ctx.arc(0, 0, Math.max(3, length / 2), 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          const l = Math.max(6, length), w = Math.max(3, widthPx);
          ctx.beginPath();
          ctx.rect(-l / 2, -w / 2, l, w);
          ctx.fill();
          ctx.stroke();
          // Dấu đầu xe: cho biết xe đang hướng về phía nào.
          ctx.fillStyle = palette.bg;
          ctx.globalAlpha = 0.85;
          ctx.fillRect(l / 2 - Math.max(2, l * 0.18), -w / 2 + 1, Math.max(1.5, l * 0.08), w - 2);
        }
        ctx.restore();
        const label = isEgo ? "Ego" : meta?.role || `#${id}`;
        ctx.font = `${isEgo ? 600 : 500} 11px ${palette.font}`;
        ctx.fillStyle = isEgo ? palette.ego : palette.fg;
        ctx.fillText(label, sx(pose.x) + Math.max(8, length / 2), sy(pose.y) - Math.max(8, widthPx / 2));
      });

      // Thước tỉ lệ.
      const metres = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((m) => m * scale >= 60) ?? 500;
      ctx.strokeStyle = palette.muted;
      ctx.fillStyle = palette.muted;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(12, height - 14); ctx.lineTo(12 + metres * scale, height - 14);
      ctx.stroke();
      ctx.font = `11px ${palette.font}`;
      ctx.fillText(`${metres} m`, 12, height - 20);
    };

    let frame = 0;
    let last = performance.now();
    let lastUi = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const state = view.current;
      if (state.playing) {
        const next = timeRef.current + dt * state.speed;
        if (next >= data.duration) {
          timeRef.current = data.duration;
          state.playing = false;
          setPlaying(false);
        } else {
          timeRef.current = next;
        }
        state.dirty = true;
        // Nút điều khiển cập nhật ở khoảng 20 fps, còn canvas theo tần số của màn hình.
        if (now - lastUi > 50 || !state.playing) { lastUi = now; setTime(timeRef.current); }
      }
      if (state.dirty) {
        state.dirty = false;
        draw(timeRef.current);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      themeObserver.disconnect();
      scheme.removeEventListener("change", onScheme);
    };
  }, [data, paths, planned, collisions, fitBounds]);

  // Zoom bằng con lăn chuột (non-passive để trang không bị cuộn).
  useEffect(() => {
    const wrap = wrapRef.current;
    if (!wrap) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      setZoom((value) => Math.min(30, Math.max(0.1, value * Math.exp(-event.deltaY * 0.0015))));
    };
    wrap.addEventListener("wheel", onWheel, { passive: false });
    return () => wrap.removeEventListener("wheel", onWheel);
  }, []);

  function togglePlay() {
    if (!playing && timeRef.current >= data.duration) seek(0);
    setPlaying(!playing);
  }
  function onKeyDown(event: React.KeyboardEvent) {
    if ((event.target as HTMLElement).closest("input, select, button")) return;
    if (event.key === " ") { event.preventDefault(); togglePlay(); }
    if (event.key === "ArrowRight") seek(timeRef.current + 1);
    if (event.key === "ArrowLeft") seek(timeRef.current - 1);
  }

  const summary = data.trace.summary ?? { duration_s: null, ego_max_speed: null, min_ttc_s: null, min_distance_m: null };
  const firstCollision = collisions[0] ?? null;
  const verdict = result.verdict;
  const egoNow = data.egoId !== null ? poseAt(data, data.egoId, time) : null;

  return (
    <div className="replay" tabIndex={0} onKeyDown={onKeyDown} aria-label="Preview lần chạy">
      <div className="replay-stage">
        <div className="replay-canvas" ref={wrapRef}>
          <canvas ref={canvasRef} role="img" aria-label={`Bản đồ ${data.trace.map_name} nhìn từ trên xuống, xe ego và các tác nhân theo thời gian`} />
          <div className="replay-overlay">
            <div className="replay-segmented" role="group" aria-label="Camera">
              <button type="button" className={camera === "follow" ? "active" : ""} onClick={() => { setCamera("follow"); setZoom(1); }}>Bám ego</button>
              <button type="button" className={camera === "fit" ? "active" : ""} onClick={() => { setCamera("fit"); setZoom(1); }}>Toàn cảnh</button>
            </div>
            {onClose && <button type="button" className="icon-button replay-close" aria-label="Đóng preview" onClick={onClose}><Icon name="x" size={14} /></button>}
          </div>
          <div className="replay-legend">
            <span><i className="legend-ego" />Ego</span>
            <span><i className="legend-actor" />Tác nhân</span>
            <span><i className="legend-path" />Đã đi</span>
            {planned && <span><i className="legend-planned" />Tuyến dự kiến (.xosc)</span>}
            {collisions.length > 0 && <span><i className="legend-collision" />Va chạm</span>}
          </div>
        </div>
        <div className="replay-controls">
          <button type="button" className="button primary replay-play" onClick={togglePlay} aria-label={playing ? "Tạm dừng" : "Phát"}>
            {playing ? "❚❚" : "▶"}
          </button>
          <div className="replay-scrubber">
            <input
              type="range"
              min={0}
              max={data.duration}
              step={0.01}
              value={time}
              onChange={(event) => seek(Number(event.target.value))}
              aria-label="Thời điểm"
            />
            <div className="replay-ticks" aria-hidden="true">
              {collisions.map((event, index) => (
                <button
                  key={index}
                  type="button"
                  tabIndex={-1}
                  className="replay-tick"
                  style={{ left: `${(event.t / data.duration) * 100}%` }}
                  title={`Va chạm lúc ${event.t.toFixed(1)} s`}
                  onClick={() => seek(event.t)}
                />
              ))}
            </div>
          </div>
          <span className="replay-time">{time.toFixed(1)} / {data.duration.toFixed(1)} s</span>
          <select aria-label="Tốc độ phát" value={speed} onChange={(event) => setSpeed(Number(event.target.value) as (typeof SPEEDS)[number])}>
            {SPEEDS.map((value) => <option key={value} value={value}>{value}x</option>)}
          </select>
        </div>
      </div>
      <aside className="replay-side">
        <dl className="details details-compact">
          <dt>Lần chạy</dt><dd>{result.title}</dd>
          {verdict && <><dt>Kết quả</dt><dd><span className={`verdict ${verdict}`}>{{ PASS: "Xử lý được", FAIL: "Không xử lý được", ERROR: "Lỗi kịch bản", INVALID: "Không hợp lệ" }[verdict]}</span></dd></>}
          <dt>ADS</dt><dd>{result.ads ?? (data.trace.ads || result.fallbackAds || "no-brain")}</dd>
          <dt>Va chạm</dt><dd>{firstCollision ? `lúc ${firstCollision.t.toFixed(1)} s` : collisions.length === 0 && result.collision ? "Có (không rõ thời điểm)" : "Không"}</dd>
          <dt>TTC nhỏ nhất</dt><dd>{fmt(summary.min_ttc_s ?? result.minTtc, 2, " s")}</dd>
          <dt>Khoảng cách nhỏ nhất</dt><dd>{fmt(summary.min_distance_m, 1, " m")}</dd>
          <dt>Tốc độ ego lớn nhất</dt><dd>{summary.ego_max_speed !== null && summary.ego_max_speed !== undefined ? `${(summary.ego_max_speed * 3.6).toFixed(1)} km/h` : "—"}</dd>
          <dt>Tốc độ ego hiện tại</dt><dd>{egoNow ? `${(egoNow.speed * 3.6).toFixed(1)} km/h` : "—"}</dd>
          <dt>Bản đồ</dt><dd>{data.trace.map_name || "—"}</dd>
        </dl>
        <SpeedSparkline data={data} time={time} collisions={collisions.map((event) => event.t)} onSeek={seek} />
        {planned && !planned.flipped && <div className="field-help">Tệp .xosc không đảo dấu y; tuyến dự kiến vẽ theo toạ độ gốc.</div>}
        {notes.map((note) => <div key={note} className="field-help">{note}</div>)}
        <div className="field-help">Phím tắt: Space phát / dừng, ← → tua 1 s, cuộn chuột để phóng to.</div>
      </aside>
    </div>
  );
}

/** Tốc độ ego theo thời gian, kèm vạch thời điểm phát và thời điểm va chạm. Bấm để tua. */
function SpeedSparkline({ data, time, collisions, onSeek }: { data: Prepared; time: number; collisions: number[]; onSeek: (t: number) => void }) {
  const W = 240, H = 56;
  const max = Math.max(1, ...data.egoPath.map((p) => p.speed));
  const x = (t: number) => (t / data.duration) * W;
  const y = (speed: number) => H - 4 - (speed / max) * (H - 10);
  const points = data.egoPath.map((p) => `${x(p.t).toFixed(1)},${y(p.speed).toFixed(1)}`).join(" ");
  return (
    <figure className="replay-sparkline">
      <figcaption className="muted">Tốc độ ego (tối đa {(max * 3.6).toFixed(0)} km/h)</figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label="Biểu đồ tốc độ xe ego theo thời gian"
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          onSeek(((event.clientX - box.left) / box.width) * data.duration);
        }}
      >
        <rect width={W} height={H} fill="var(--bg-subtle)" />
        {collisions.map((t, index) => <line key={index} x1={x(t)} x2={x(t)} y1={0} y2={H} stroke="var(--red)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />)}
        {points && <polyline points={points} fill="none" stroke="var(--blue)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />}
        <line x1={x(time)} x2={x(time)} y1={0} y2={H} stroke="var(--fg)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      </svg>
    </figure>
  );
}
