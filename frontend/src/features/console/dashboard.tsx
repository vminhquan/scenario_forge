"use client";
/* eslint-disable react-hooks/set-state-in-effect */

import Link from "next/link";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";

import { api, ApiError, GenerationReport, SimulatorRun, TestCaseStatus } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { ErrorNotice } from "@/shared/ui/components";
import { useProjectPath } from "@/shared/ui/project-path";
import { Icon } from "@/shared/ui/icons";
import { bridgeStatus, useBridges } from "@/features/startup/bridge-store";
import { useRuntime } from "@/features/startup/runtime-store";

// Màu đã chạy qua validator (dataviz): xanh/tím cho chuỗi sinh, xanh/đỏ cho Pass/Fail, Error xám trung tính.
const C = { attempts: "#006bff", valid: "#7d25b9", pass: "#006bff", fail: "#cb2a2f", error: "#a1a1a1" };
const PERIODS = [7, 30, 90] as const;
type Period = (typeof PERIODS)[number];

type Day = { day: string; attempts: number; valid: number; pass: number; fail: number; error: number; cases: number };

const DAY_MS = 86_400_000;
const isoDay = (t: number) => new Date(t).toISOString().slice(0, 10);
const shortDay = (d: string) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;
const nf = new Intl.NumberFormat("vi-VN");
const fmt = (n: number) => nf.format(n);
const pct = (n: number | null) => (n === null ? "—" : `${Math.round(n * 1000) / 10}%`);

/** Hai cửa sổ liên tiếp cùng độ dài: [prev][current], mỗi ngày đều có dòng (kể cả 0). */
function buildDays(period: Period, report: GenerationReport | null, runs: SimulatorRun[]) {
  const today = Date.now();
  const keys = Array.from({ length: period * 2 }, (_, i) => isoDay(today - (period * 2 - 1 - i) * DAY_MS));
  const map = new Map<string, Day>(keys.map((day) => [day, { day, attempts: 0, valid: 0, pass: 0, fail: 0, error: 0, cases: 0 }]));
  for (const d of report?.daily ?? []) {
    const row = map.get(d.day);
    if (row) Object.assign(row, { attempts: d.attempts, valid: d.valid });
  }
  for (const r of runs) {
    const row = map.get(isoDay(new Date(r.created_at).getTime()));
    if (!row) continue;
    row.pass += r.passed;
    row.fail += r.failed;
    row.error += r.errors;
    row.cases += r.done;
  }
  const all = keys.map((k) => map.get(k)!);
  return { prev: all.slice(0, period), cur: all.slice(period) };
}

const sum = (rows: Day[], k: keyof Omit<Day, "day">) => rows.reduce((s, r) => s + r[k], 0);
const passRate = (rows: Day[]) => {
  const total = sum(rows, "pass") + sum(rows, "fail") + sum(rows, "error");
  return total ? sum(rows, "pass") / total : null;
};

export function DashboardScreen() {
  const p = useProjectPath();
  const { session, can } = useSession();
  const runtime = useRuntime(session?.active_project?.id);
  const bridges = useBridges(session?.active_project?.id);
  const [period, setPeriod] = useState<Period>(30);
  const [counts, setCounts] = useState<{ total: number; approved: number; inReview: number } | null>(null);
  const [report, setReport] = useState<GenerationReport | null>(null);
  const [history, setHistory] = useState<GenerationReport | null>(null);
  const [runs, setRuns] = useState<SimulatorRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const canRuns = can("suite:read");

  const load = useCallback(async () => {
    if (!session) return;
    setError("");
    setLoading(true);
    const token = session.access_token;
    const countCases = (status?: TestCaseStatus) =>
      api.listCases(token, new URLSearchParams(status ? { status, page_size: "1" } : { page_size: "1" })).then((page) => page.total);
    try {
      const [total, approved, inReview, cur, both, runList] = await Promise.all([
        countCases(),
        countCases("APPROVED"),
        countCases("PENDING"),
        api.getGenerationReport(token, period),
        api.getGenerationReport(token, period * 2),
        canRuns ? api.listSimulatorRuns(token, 500) : Promise.resolve([] as SimulatorRun[]),
      ]);
      setCounts({ total, approved, inReview });
      setReport(cur);
      setHistory(both);
      setRuns(runList);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Không thể tải số liệu tổng quan.");
    } finally {
      setLoading(false);
    }
  }, [session, period, canRuns]);

  useEffect(() => {
    void load();
  }, [load]);

  const { prev, cur } = useMemo(() => buildDays(period, history, runs), [period, history, runs]);
  const status = bridgeStatus(bridges.loaded ? bridges.bridges : null, runtime.runtime);
  const shared = runtime.mode === "SHARED" ? runtime.runtime?.shared ?? null : null;
  const periodLabel = `${period} ngày trước đó`;

  const kpis: KpiProps[] = [
    {
      label: "Lượt sinh kịch bản",
      value: fmt(sum(cur, "attempts")),
      delta: change(sum(cur, "attempts"), sum(prev, "attempts")),
      series: cur.map((d) => d.attempts),
      color: C.attempts,
      hint: `so với ${periodLabel}`,
    },
    {
      label: "Kịch bản hợp lệ",
      value: fmt(sum(cur, "valid")),
      sub: report ? `Tỷ lệ hợp lệ ${pct(report.valid_rate)}` : undefined,
      delta: change(sum(cur, "valid"), sum(prev, "valid")),
      series: cur.map((d) => d.valid),
      color: C.valid,
      hint: `so với ${periodLabel}`,
    },
    {
      label: "Ca đã chạy mô phỏng",
      value: canRuns ? fmt(sum(cur, "cases")) : "—",
      delta: canRuns ? change(sum(cur, "cases"), sum(prev, "cases")) : null,
      series: cur.map((d) => d.cases),
      color: C.pass,
      hint: `so với ${periodLabel}`,
    },
    {
      label: "Tỷ lệ Pass",
      value: canRuns ? pct(passRate(cur)) : "—",
      delta: canRuns ? pointChange(passRate(cur), passRate(prev)) : null,
      series: cur.map((d) => (d.pass + d.fail + d.error ? (d.pass / (d.pass + d.fail + d.error)) * 100 : 0)),
      color: C.pass,
      hint: `điểm % so với ${periodLabel}`,
    },
  ];

  return (
    <main className="main">
      <section className="heading">
        <div>
          <h1>Tổng quan vận hành</h1>
        </div>
        <div className="heading-actions">
          <Link
            href={p("/start-up")}
            className={`dash-startup tone-${status.tone}`}
            title={shared ? `${shared.name} · ${shared.maps.length} map · hàng đợi ${shared.queue_length}` : status.detail}
          >
            <span className="dash-startup-dot" aria-hidden />
            <strong>{status.label}</strong>
            <span className="dash-startup-cta">
              Start up <Icon name="arrowRight" size={12} />
            </span>
          </Link>
          {can("testcase:create") && (
            <Link className="button primary" href={p("/test-case-builder/create")}>
              <Icon name="plus" size={14} />
              Tạo kịch bản
            </Link>
          )}
        </div>
      </section>

      <div className="dash-toolbar">
        <div className="dash-segmented" role="radiogroup" aria-label="Khoảng thời gian">
          {PERIODS.map((d) => (
            <button key={d} role="radio" aria-checked={period === d} className={period === d ? "active" : ""} onClick={() => setPeriod(d)}>
              {d} ngày
            </button>
          ))}
        </div>
        <span className="dash-range">
          {shortDay(cur[0].day)} – {shortDay(cur[cur.length - 1].day)} · UTC
        </span>
      </div>

      {error && <ErrorNotice>{error}</ErrorNotice>}

      <section className={`dash-kpis${loading ? " is-loading" : ""}`}>
        {kpis.map((k) => (
          <Kpi key={k.label} {...k} />
        ))}
      </section>

      <div className="dash-charts">
        <ChartPanel
          title="Sinh kịch bản theo ngày"
          legend={[
            { label: "Lượt sinh", color: C.attempts },
            { label: "Hợp lệ", color: C.valid },
          ]}
          table={{
            head: ["Ngày", "Lượt sinh", "Hợp lệ"],
            rows: cur.map((d) => [shortDay(d.day), fmt(d.attempts), fmt(d.valid)]),
          }}
        >
          <LineChart
            key={`line-${period}`}
            days={cur}
            series={[
              { key: "attempts", label: "Lượt sinh", color: C.attempts },
              { key: "valid", label: "Hợp lệ", color: C.valid },
            ]}
          />
        </ChartPanel>

        <ChartPanel
          title="Kết quả mô phỏng theo ngày"
          subtitle={canRuns ? undefined : "Cần quyền xem Test Suite để thấy kết quả chạy."}
          legend={[
            { label: "Pass", color: C.pass },
            { label: "Fail", color: C.fail },
            { label: "Error", color: C.error },
          ]}
          table={{
            head: ["Ngày", "Pass", "Fail", "Error"],
            rows: cur.map((d) => [shortDay(d.day), fmt(d.pass), fmt(d.fail), fmt(d.error)]),
          }}
        >
          <StackedBars key={`bars-${period}`} days={cur} />
        </ChartPanel>
      </div>

      <div className="dash-row">
        <section className="panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">Test case</div>
            </div>
          </div>
          <CaseBreakdown counts={counts} />
        </section>
        <section className="panel">
          <div className="panel-header">
            <div>
              <div className="panel-title">Duyệt & chi phí LLM</div>
            </div>
          </div>
          <dl className="dash-facts">
            <Fact label="Tỷ lệ phê duyệt" value={pct(report?.review.approval_rate ?? null)} />
            <Fact label="Chi phí LLM" value={report ? `$${report.cost.usd.toFixed(2)}` : "—"} />
            <Fact label="Chi phí / kịch bản hợp lệ" value={report?.cost.usd_per_valid != null ? `$${report.cost.usd_per_valid.toFixed(3)}` : "—"} />
            <Fact label="Độ trễ sinh p50 · p95" value={report ? `${(report.cost.latency_p50_ms / 1000).toFixed(1)}s · ${(report.cost.latency_p95_ms / 1000).toFixed(1)}s` : "—"} />
          </dl>
        </section>
      </div>

    </main>
  );
}

/* ---------------- KPI ---------------- */

type Delta = { text: string; dir: "up" | "down" | "flat" } | null;

function change(cur: number, prev: number): Delta {
  if (!cur && !prev) return { text: "0%", dir: "flat" };
  if (!prev) return { text: "Mới", dir: "up" };
  const v = (cur - prev) / prev;
  const r = Math.round(v * 1000) / 10;
  return { text: `${Math.abs(r)}%`, dir: r > 0 ? "up" : r < 0 ? "down" : "flat" };
}
function pointChange(cur: number | null, prev: number | null): Delta {
  if (cur === null || prev === null) return null;
  const r = Math.round((cur - prev) * 1000) / 10;
  return { text: `${Math.abs(r)} điểm`, dir: r > 0 ? "up" : r < 0 ? "down" : "flat" };
}

type KpiProps = { label: string; value: string; sub?: string; delta: Delta; series: number[]; color: string; hint: string };

function Kpi({ label, value, sub, delta, series, color, hint }: KpiProps) {
  return (
    <div className="dash-kpi">
      <div className="dash-kpi-top">
        <span className="stat-label">{label}</span>
        {delta && (
          <span className={`dash-delta ${delta.dir}`} title={hint}>
            <span aria-hidden>{delta.dir === "up" ? "▲" : delta.dir === "down" ? "▼" : "–"}</span>
            {delta.text}
            <span className="sr-only">{delta.dir === "up" ? " tăng" : delta.dir === "down" ? " giảm" : " không đổi"} {hint}</span>
          </span>
        )}
      </div>
      <div className="dash-kpi-value">{value}</div>
      {sub && <div className="stat-delta">{sub}</div>}
      <Sparkline values={series} color={color} />
    </div>
  );
}

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const w = 200;
  const h = 36;
  const max = Math.max(1, ...values);
  const step = values.length > 1 ? w / (values.length - 1) : w;
  const pts = values.map((v, i) => [i * step, h - 2 - (v / max) * (h - 6)] as const);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  const last = pts[pts.length - 1];
  const clip = useId();
  return (
    <svg className="dash-spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden>
      <clipPath id={clip}>
        <rect className="dash-reveal" width={w} height={h} />
      </clipPath>
      <g clipPath={`url(#${clip})`}>
        <path d={`${line}L${w},${h}L0,${h}Z`} fill={color} opacity=".1" />
        <path d={line} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        {last && <circle cx={last[0]} cy={last[1]} r="3" fill={color} className="dash-spark-dot" />}
      </g>
    </svg>
  );
}

/* ---------------- Khung biểu đồ ---------------- */

function ChartPanel({
  title,
  subtitle,
  legend,
  table,
  children,
}: {
  title: string;
  subtitle?: string;
  legend: { label: string; color: string }[];
  table: { head: string[]; rows: string[][] };
  children: ReactNode;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="panel dash-chart-panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">{title}</div>
          {subtitle && <div className="panel-subtitle">{subtitle}</div>}
        </div>
        <button className="button" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}>
          {asTable ? "Biểu đồ" : "Bảng"}
        </button>
      </div>
      <ul className="dash-legend">
        {legend.map((l) => (
          <li key={l.label}>
            <span style={{ background: l.color }} />
            {l.label}
          </li>
        ))}
      </ul>
      {asTable ? (
        <div className="dash-table-wrap">
          <table className="dash-table">
            <thead>
              <tr>{table.head.map((h) => <th key={h}>{h}</th>)}</tr>
            </thead>
            <tbody>
              {table.rows.map((r) => (
                <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </section>
  );
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

function niceMax(v: number) {
  const raw = Math.max(1, v / 4);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const n = raw / mag;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag * 4;
}

const H = 220;
const PAD = { top: 12, right: 12, bottom: 26, left: 36 };

function Axes({ width, max, days }: { width: number; max: number; days: Day[] }) {
  const ih = H - PAD.top - PAD.bottom;
  const iw = width - PAD.left - PAD.right;
  // max luôn = 4 bước "đẹp"; khi bước lẻ (2.5) chia 5 khoảng để mốc là số nguyên.
  const parts = Number.isInteger(max / 4) ? 4 : 5;
  const ticks = Array.from({ length: parts + 1 }, (_, i) => (max / parts) * i);
  const every = Math.max(1, Math.ceil(days.length / Math.max(2, Math.floor(iw / 64))));
  const band = iw / days.length;
  return (
    <g className="dash-axes">
      {ticks.map((t) => {
        const y = PAD.top + ih - (t / max) * ih;
        return (
          <g key={t}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y} y2={y} />
            <text x={PAD.left - 8} y={y + 4} textAnchor="end">
              {t >= 1000 ? `${Math.round(t / 100) / 10}K` : t}
            </text>
          </g>
        );
      })}
      {days.map((d, i) =>
        i % every === 0 ? (
          <text key={d.day} x={PAD.left + band * i + band / 2} y={H - 6} textAnchor="middle">
            {shortDay(d.day)}
          </text>
        ) : null,
      )}
    </g>
  );
}

function Tooltip({ x, width, title, rows }: { x: number; width: number; title: string; rows: { label: string; color: string; value: string }[] }) {
  const left = Math.max(0, x + 192 > width ? x - 192 : x + 12);
  return (
    <div className="dash-tooltip" style={{ left }}>
      <div className="dash-tooltip-title">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="dash-tooltip-row">
          <span className="dash-key" style={{ background: r.color }} />
          <span>{r.label}</span>
          <strong>{r.value}</strong>
        </div>
      ))}
    </div>
  );
}

/* ---------------- Biểu đồ vùng/đường ---------------- */

function LineChart({ days, series }: { days: Day[]; series: { key: "attempts" | "valid"; label: string; color: string }[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const ih = H - PAD.top - PAD.bottom;
  const iw = Math.max(0, width - PAD.left - PAD.right);
  const max = niceMax(Math.max(0, ...days.flatMap((d) => series.map((s) => d[s.key]))));
  const band = days.length ? iw / days.length : 0;
  const x = (i: number) => PAD.left + band * i + band / 2;
  const y = (v: number) => PAD.top + ih - (v / max) * ih;
  const empty = days.every((d) => series.every((s) => !d[s.key]));
  const clip = useId();

  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.floor((e.clientX - r.left) / band);
    setHover(Math.min(days.length - 1, Math.max(0, i)));
  };

  return (
    <div ref={ref} className="dash-chart">
      {width > 0 && (
        <svg width={width} height={H} role="img" aria-label="Biểu đồ lượt sinh và kịch bản hợp lệ theo ngày">
          <Axes width={width} max={max} days={days} />
          <clipPath id={clip}>
            <rect className="dash-reveal" x={0} y={0} width={width} height={H} />
          </clipPath>
          <g clipPath={`url(#${clip})`}>
            {series.map((s) => {
              const d = days.map((row, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(row[s.key]).toFixed(1)}`).join("");
              return (
                <g key={s.key}>
                  <path d={`${d}L${x(days.length - 1)},${y(0)}L${x(0)},${y(0)}Z`} fill={s.color} opacity=".1" />
                  <path d={d} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
                </g>
              );
            })}
          </g>
          {hover !== null && (
            <g>
              <line className="dash-crosshair" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + ih} />
              {series.map((s) => (
                <circle key={s.key} cx={x(hover)} cy={y(days[hover][s.key])} r="4" fill={s.color} stroke="var(--bg)" strokeWidth="2" />
              ))}
            </g>
          )}
          <rect
            x={PAD.left}
            y={PAD.top}
            width={iw}
            height={ih}
            fill="transparent"
            onPointerMove={onMove}
            onPointerLeave={() => setHover(null)}
          />
        </svg>
      )}
      {empty && <div className="dash-empty">Chưa có lượt sinh trong khoảng này</div>}
      {hover !== null && (
        <Tooltip
          x={x(hover)}
          width={width}
          title={shortDay(days[hover].day)}
          rows={series.map((s) => ({ label: s.label, color: s.color, value: fmt(days[hover][s.key]) }))}
        />
      )}
    </div>
  );
}

/* ---------------- Cột chồng Pass/Fail/Error ---------------- */

const STACK = [
  { key: "pass", label: "Pass", color: C.pass },
  { key: "fail", label: "Fail", color: C.fail },
  { key: "error", label: "Error", color: C.error },
] as const;

function StackedBars({ days }: { days: Day[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const ih = H - PAD.top - PAD.bottom;
  const iw = Math.max(0, width - PAD.left - PAD.right);
  const totals = days.map((d) => d.pass + d.fail + d.error);
  const max = niceMax(Math.max(0, ...totals));
  const band = days.length ? iw / days.length : 0;
  const bw = Math.max(2, Math.min(24, band * 0.62));
  const GAP = 2;

  return (
    <div ref={ref} className="dash-chart">
      {width > 0 && (
        <svg width={width} height={H} role="img" aria-label="Biểu đồ cột Pass, Fail, Error theo ngày">
          <Axes width={width} max={max} days={days} />
          {days.map((d, i) => {
            const cx = PAD.left + band * i + band / 2;
            let base = PAD.top + ih;
            const visible = STACK.filter((s) => d[s.key] > 0);
            return (
              <g key={d.day} className="dash-bar" style={{ animationDelay: `${Math.min(i * 12, 400)}ms` }} opacity={hover === null || hover === i ? 1 : 0.45}>
                {visible.map((s, j) => {
                  const h = (d[s.key] / max) * ih;
                  const top = j === visible.length - 1;
                  const segH = Math.max(1, h - (j > 0 ? GAP : 0));
                  base -= h;
                  const yTop = base;
                  const r = top ? Math.min(4, segH / 2, bw / 2) : 0;
                  const x0 = cx - bw / 2;
                  const path = `M${x0},${yTop + segH}V${yTop + r}Q${x0},${yTop} ${x0 + r},${yTop}H${x0 + bw - r}Q${x0 + bw},${yTop} ${x0 + bw},${yTop + r}V${yTop + segH}Z`;
                  return <path key={s.key} d={path} fill={s.color} />;
                })}
              </g>
            );
          })}
          {days.map((d, i) => (
            <rect
              key={d.day}
              x={PAD.left + band * i}
              y={PAD.top}
              width={band}
              height={ih}
              fill="transparent"
              onPointerEnter={() => setHover(i)}
              onPointerLeave={() => setHover(null)}
            />
          ))}
        </svg>
      )}
      {totals.every((t) => !t) && <div className="dash-empty">Chưa có phiên chạy mô phỏng trong khoảng này</div>}
      {hover !== null && (
        <Tooltip
          x={PAD.left + band * hover + band / 2}
          width={width}
          title={`${shortDay(days[hover].day)} · ${fmt(totals[hover])} ca`}
          rows={STACK.map((s) => ({ label: s.label, color: s.color, value: fmt(days[hover][s.key]) }))}
        />
      )}
    </div>
  );
}

/* ---------------- Test case và dữ kiện ---------------- */

function CaseBreakdown({ counts }: { counts: { total: number; approved: number; inReview: number } | null }) {
  const total = counts?.total ?? 0;
  const approved = counts?.approved ?? 0;
  const pending = counts?.inReview ?? 0;
  const other = Math.max(0, total - approved - pending);
  const parts = [
    { label: "Đã duyệt", value: approved, color: C.attempts },
    { label: "Chờ duyệt", value: pending, color: C.valid },
    { label: "Khác", value: other, color: C.error },
  ];
  return (
    <div className="dash-cases">
      <div className="dash-cases-total">
        <span className="dash-kpi-value">{counts ? fmt(total) : "—"}</span>
        <span className="stat-delta">test case chưa lưu trữ</span>
      </div>
      <div className="dash-meter" role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(", ")}>
        {total > 0 &&
          parts
            .filter((p) => p.value)
            .map((p) => <span key={p.label} style={{ flexGrow: p.value, background: p.color }} title={`${p.label}: ${fmt(p.value)}`} />)}
      </div>
      <ul className="dash-cases-list">
        {parts.map((p) => (
          <li key={p.label}>
            <span className="dash-key" style={{ background: p.color }} />
            <span>{p.label}</span>
            <strong>{counts ? fmt(p.value) : "—"}</strong>
            <span className="muted">{total ? `${Math.round((p.value / total) * 100)}%` : ""}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
