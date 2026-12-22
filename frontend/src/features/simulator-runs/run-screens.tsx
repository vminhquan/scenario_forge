"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { api, DangerLevel, SimulatorRun, SimulatorRunJob } from "@/lib/api";
import { BEHAVIOUR_LABEL, LIGHTING_LABEL, SPEED_BAND_LABEL } from "@/features/console/test-spec";
import { labels, useSession } from "@/shared/auth/session-context";
import { withFrom } from "@/shared/ui/back-target";
import { BackLink, DangerBadge, Empty, ErrorNotice, formatDate, Loading } from "@/shared/ui/components";
import { useProjectPath } from "@/shared/ui/project-path";
import { Icon } from "@/shared/ui/icons";

import { CaseReplay, RunReplay } from "./run-replay";
import { ERROR_LABELS, jobStatus, runBadge, runStatusText, targetLabel, useCaseRuns, useSimulatorRun, useSimulatorRuns } from "./run-store";

const runCode = (id: number) => `SIM-${String(id).padStart(4, "0")}`;
/** Ai lái ego: ADS được chọn cho run, hoặc ego vô tri (no-brain) với các run tạo trước khi có lựa chọn này. */
const egoDriver = (ads: string | null) => (ads ? `ADS ${ads}` : "no-brain");

function Heading({ title, description, actions }: { title: string; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="heading">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="heading-actions">{actions}</div>}
    </section>
  );
}

function Progress({ run }: { run: SimulatorRun }) {
  return (
    <span>
      {run.done}/{run.total} ·{" "}
      <span className="verdict PASS">{run.passed} {labels.verdict.PASS.toLowerCase()}</span>{" "}
      <span className="verdict FAIL">{run.failed} {labels.verdict.FAIL.toLowerCase()}</span>
      {(run.invalid ?? 0) > 0 && <> <span className="verdict INVALID">{run.invalid} {labels.verdict.INVALID.toLowerCase()}</span></>}
      {run.errors > 0 && <> <span className="verdict ERROR">{run.errors} lỗi</span></>}
    </span>
  );
}

function Outcome({ job }: { job: SimulatorRunJob }) {
  if (job.status === "COMPLETED") {
    const hit = typeof job.metrics.collision_with === "string" ? job.metrics.collision_with : null;
    const invalid = typeof job.metrics.invalid_reason === "string" ? job.metrics.invalid_reason : null;
    const collision = job.collision === null ? "Chưa có dữ liệu va chạm" : job.collision ? `Có va chạm${hit ? ` (${hit})` : ""}` : "Không va chạm";
    return <>{collision}{job.min_ttc_seconds !== null && <div className="case-key">TTC {job.min_ttc_seconds}s</div>}{invalid && <div className="case-key">{invalid}</div>}</>;
  }
  if (job.status === "CANCELLED" && job.error_code === "MODE_SWITCHED") return <span className="muted">{ERROR_LABELS.MODE_SWITCHED}</span>;
  if (job.status === "FAILED") {
    const code = job.error_code ?? "";
    return <span title={job.error_message ?? undefined}>{ERROR_LABELS[code] ?? code}{job.error_message && <div className="case-key">{job.error_message}</div>}</span>;
  }
  return <>—</>;
}

/* /simulator-runs: mọi run của project đang mở. */
export function SimRunListScreen() {
  const p = useProjectPath();
  const router = useRouter();
  const { data: runs, error, loading } = useSimulatorRuns();
  const [query, setQuery] = useState("");
  const visible = useMemo(() => {
    const text = query.trim().toLowerCase();
    if (!runs || !text) return runs ?? [];
    return runs.filter((run) => [runCode(run.id), run.requested_by_name ?? "", run.bridge?.name ?? "", targetLabel(run)].some((value) => value.toLowerCase().includes(text)));
  }, [runs, query]);

  return (
    <main className="main">
      <Heading
        title="Simulator Runner"
        actions={<Link className="button primary" href={p("/test-suite")}><Icon name="plus" size={14} />Chọn test case để chạy</Link>}
      />
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <section className="panel">
        <div className="filters">
          <input className="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm theo mã phiên, người tạo hoặc máy chạy" />
        </div>
        <div className="panel-header">
          <div>
            <div className="panel-title">{visible.length} phiên chạy</div>
          </div>
        </div>
        {loading ? <Loading /> : visible.length === 0 ? (
          <Empty>Chưa có phiên chạy. Vào Test Suite, tích chọn test case rồi bấm “Simulator Runner”.</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Mã phiên</th>
                  <th>Tạo lúc</th>
                  <th>Người tạo</th>
                  <th>Máy chạy</th>
                  <th>ADS</th>
                  <th>Test case</th>
                  <th>Kết quả</th>
                  <th>Trạng thái</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((run) => (
                  <tr key={run.id} className="row-link" title="Bấm để xem chi tiết phiên chạy" onClick={(event) => {
                    if ((event.target as HTMLElement).closest("a, button")) return;
                    router.push(p(`/simulator-runs/${run.id}`));
                  }}>
                    <td><Link className="case-title link session-code" href={p(`/simulator-runs/${run.id}`)}>{runCode(run.id)}</Link></td>
                    <td>{formatDate(run.created_at)}</td>
                    <td>{run.requested_by_name ?? "—"}</td>
                    <td>{targetLabel(run)}{run.target !== "SHARED" && run.bridge ? <div className="case-key">{run.bridge.name}</div> : null}</td>
                    <td>{egoDriver(run.ads)}</td>
                    <td>{run.total}</td>
                    <td><Progress run={run} /></td>
                    <td><span className={runBadge[run.status]}>{runStatusText(run)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </main>
  );
}

const SKIP_REASONS: Record<string, string> = { NOT_APPROVED: "chưa được phê duyệt", NOT_FOUND: "không tìm thấy", NO_XOSC: "chưa có tệp .xosc" };

/* /simulator-runs/[id]: pass / fail của từng test case trong một run. */
export function SimRunDetailScreen() {
  const p = useProjectPath();
  const params = useParams<{ id: string }>();
  const search = useSearchParams();
  const skipped = Number(search.get("skipped") ?? 0);
  const router = useRouter();
  const { data: run, error, loading } = useSimulatorRun(params.id);
  if (loading) return <main className="main"><Loading /></main>;
  if (!run)
    return (
      <main className="main">
        <BackLink href={p("/simulator-runs")}>Simulator Runner</BackLink>
        <ErrorNotice>{error || "Không tìm thấy phiên chạy."}</ErrorNotice>
      </main>
    );

  return (
    <main className="main">
      <Heading
        title={`Phiên chạy ${runCode(run.id)}`}
        description={<>{run.requested_by_name ?? "—"} · tạo {formatDate(run.created_at)} · {run.total} test case · {targetLabel(run)}{run.target !== "SHARED" && run.bridge ? <> ({run.bridge.name})</> : null} · ego: {egoDriver(run.ads)}</>}
        actions={<span className={runBadge[run.status]}>{runStatusText(run)}</span>}
      />
      <BackLink href={p("/simulator-runs")}>Simulator Runner</BackLink>
      {skipped > 0 && <div className="notice notice-info">Đã bỏ qua {skipped} test case không chạy được (chưa phê duyệt hoặc chưa có tệp .xosc).</div>}
      {run.skipped?.length > 0 && <div className="notice notice-info">Bỏ qua: {run.skipped.map((item) => `#${item.id} ${SKIP_REASONS[item.reason] ?? item.reason}`).join(", ")}</div>}
      {run.target === "SHARED" && (run.status === "QUEUED" || run.status === "RUNNING") && (
        <div className="notice notice-info">
          {run.status === "RUNNING" ? "Đang chạy trên máy CARLA mặc định." : run.queue_position ? `Đang chờ: vị trí #${run.queue_position} trong hàng đợi của máy CARLA mặc định (mỗi lúc chạy một phiên).` : "Đang chờ máy CARLA mặc định."}
          {run.bridge && !run.bridge.online ? " Máy mặc định đang offline; phiên vẫn giữ chỗ trong hàng đợi và chạy khi máy online lại." : ""}
        </div>
      )}
      {run.target !== "SHARED" && run.status === "QUEUED" && run.bridge && !run.bridge.online && (
        <div className="notice notice-info">Bridge “{run.bridge.name}” đang offline. Phiên chạy sẽ tự gửi đi khi Bridge kết nối lại (chạy <code>scenario-forge-bridge run</code> trên máy có CARLA).</div>
      )}
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <section className="stats stats-three">
        <div className="stat"><div className="stat-label">Tiến độ</div><div className="stat-value">{run.done}/{run.total}</div><div className="stat-delta">Test case đã có kết quả</div></div>
        <div className="stat"><div className="stat-label">Xử lý được / Không</div><div className="stat-value">{run.passed} / {run.failed}</div><div className="stat-delta">Ego có va chạm tác nhân gây sự cố không{run.invalid ? ` · ${run.invalid} không hợp lệ` : ""}</div></div>
        <div className="stat"><div className="stat-label">Lỗi</div><div className="stat-value">{run.errors}</div><div className="stat-delta">Không chạy được hoặc quá giờ</div></div>
      </section>
      <CoverageReport jobs={run.jobs} />
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">Kết quả từng test case</div>
          </div>
        </div>
        <div className="table-wrap run-jobs-wrap">
          <table className="table run-jobs-table">
            <colgroup>
              <col />
              <col className="col-result" />
              <col className="col-duration" />
              <col className="col-preview" />
            </colgroup>
            <thead>
              <tr>
                <th>Test case</th>
                <th>Kết quả</th>
                <th>Thời lượng</th>
                <th aria-label="Preview" />
              </tr>
            </thead>
            <tbody>
              {run.jobs.map((job) => {
                const href = caseResultPath(p, run.id, job.test_case_id);
                const status = jobStatus(job);
                return (
                  <tr key={job.test_case_id} className="row-link" title="Xem kết quả và preview của test case" onClick={(event) => {
                    if ((event.target as HTMLElement).closest("a, button")) return;
                    router.push(href);
                  }}>
                    <td>
                      <Link className="case-title link" href={href}>{job.title}</Link>
                      <div className="case-key">{job.case_key}{job.revision ? ` · lần sửa #${job.revision}` : ""}</div>
                      <div className="run-job-meta">
                        <span>{job.map_code}</span>
                        <span>{job.environment_code}</span>
                        <span>{job.adversary_type}</span>
                        <DangerBadge level={job.danger_level} />
                      </div>
                    </td>
                    <td>
                      <span className={status.className}>{status.label}</span>
                      <div className="run-job-outcome"><Outcome job={job} /></div>
                    </td>
                    <td className="nowrap">{job.duration_ms !== null ? `${(job.duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                    <td className="run-job-preview">
                      {job.has_trace ? (
                        <Link className="button" href={href} aria-label="Xem preview" title="Xem preview"><Icon name="activity" size={14} /><span className="run-job-preview-label">Xem preview</span></Link>
                      ) : <span className="muted">—</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}

const LEVEL_ORDER: DangerLevel[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
const FACTOR_GROUPS: { key: string; title: string; label: (value: string) => string }[] = [
  { key: "danger_level", title: "Mức độ khó", label: (value) => labels.danger[value as DangerLevel] ?? value },
  { key: "behaviour", title: "Hành vi", label: (value) => BEHAVIOUR_LABEL[value] ?? value },
  { key: "weather_preset", title: "Thời tiết", label: (value) => value },
  { key: "lighting", title: "Ánh sáng", label: (value) => LIGHTING_LABEL[value] ?? value },
  { key: "speed_band", title: "Dải tốc độ", label: (value) => SPEED_BAND_LABEL[value] ?? value },
];

/** Tỉ lệ test case ego xử lý được, theo từng yếu tố coverage. Chỉ tính PASS/FAIL, vì INVALID và lỗi không kiểm tra được gì. */
function CoverageReport({ jobs }: { jobs: SimulatorRunJob[] }) {
  const judged = jobs.filter((job) => job.verdict === "PASS" || job.verdict === "FAIL");
  if (!judged.length) return null;
  const rows = FACTOR_GROUPS.flatMap((group) => {
    const counts = new Map<string, { handled: number; total: number }>();
    for (const job of judged) {
      const value = group.key === "danger_level" ? job.danger_level : job.factors?.[group.key];
      if (!value) continue;
      const count = counts.get(value) ?? { handled: 0, total: 0 };
      count.total += 1;
      if (job.verdict === "PASS") count.handled += 1;
      counts.set(value, count);
    }
    const order = (value: string) => (group.key === "danger_level" ? LEVEL_ORDER.indexOf(value as DangerLevel) : 0);
    return [...counts.entries()]
      .sort(([a], [b]) => order(a) - order(b) || group.label(a).localeCompare(group.label(b)))
      .map(([value, count], index) => ({ group, value, count, first: index === 0 }));
  });
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">Tỉ lệ xử lý được theo yếu tố</div>
          <div className="panel-subtitle">Trên {judged.length} test case có kết quả xử lý được / không xử lý được (bỏ qua không hợp lệ và lỗi)</div>
        </div>
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Yếu tố</th><th>Giá trị</th><th>Xử lý được</th><th>Tỉ lệ</th></tr></thead>
          <tbody>
            {rows.map(({ group, value, count, first }) => (
              <tr key={`${group.key}:${value}`}>
                <td>{first ? group.title : ""}</td>
                <td>{group.label(value)}</td>
                <td className="nowrap">{count.handled}/{count.total}</td>
                <td className="nowrap">{Math.round((100 * count.handled) / count.total)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const caseResultPath = (p: (path: string) => string, runId: number, caseId: number) => p(`/simulator-runs/${runId}/cases/${caseId}`);

/* /simulator-runs/[id]/cases/[caseId]: một test case của run, gồm kết quả và bản replay ghi trên CARLA. */
export function SimRunCaseScreen() {
  const p = useProjectPath();
  const params = useParams<{ id: string; caseId: string }>();
  const { data: run, error, loading } = useSimulatorRun(params.id);
  // "run": bản ghi của run này (ego do ADS của run lái). "case": chính test case, tức lần chạy no-brain lúc sinh kịch bản.
  const [previewTab, setPreviewTab] = useState<"run" | "case">("run");
  const runPath = p(`/simulator-runs/${params.id}`);
  if (loading) return <main className="main"><Loading /></main>;
  const index = run ? run.jobs.findIndex((item) => item.test_case_id === Number(params.caseId)) : -1;
  const job = run && index >= 0 ? run.jobs[index] : null;
  if (!run || !job)
    return (
      <main className="main">
        <BackLink href={runPath}>Phiên chạy</BackLink>
        <ErrorNotice>{error || "Không tìm thấy test case trong phiên chạy này."}</ErrorNotice>
      </main>
    );

  const status = jobStatus(job);
  const previous = run.jobs[index - 1];
  const next = run.jobs[index + 1];
  const caseHref = withFrom(p(`/test-cases/${job.test_case_id}`), caseResultPath(p, run.id, job.test_case_id));
  return (
    <main className="main">
      <Heading
        title={job.title}
        description={<>{runCode(run.id)} · test case {index + 1}/{run.jobs.length} · {job.map_code} · {job.environment_code} · {job.adversary_type} · ego: {egoDriver(run.ads)}</>}
        actions={<>
          <span className={status.className}>{status.label}</span>
          <Link className="button" href={caseHref}><Icon name="file" size={14} />Mở test case</Link>
        </>}
      />
      <div className="run-case-nav">
        <BackLink href={runPath}>Phiên chạy {runCode(run.id)}</BackLink>
        <div className="run-case-steps">
          {previous ? <Link className="button" href={caseResultPath(p, run.id, previous.test_case_id)}>← Test case trước</Link> : <span />}
          {next && <Link className="button" href={caseResultPath(p, run.id, next.test_case_id)}>Test case sau →</Link>}
        </div>
      </div>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <section className="stats stats-three">
        <div className="stat"><div className="stat-label">Kết quả</div><div className="stat-value">{status.label}</div><div className="stat-delta">{job.case_key}{job.revision ? ` · lần sửa #${job.revision}` : ""}</div></div>
        <div className="stat"><div className="stat-label">Va chạm / TTC</div><div className="stat-value run-case-outcome"><Outcome job={job} /></div><div className="stat-delta"><DangerBadge level={job.danger_level} /></div></div>
        <div className="stat"><div className="stat-label">Thời lượng</div><div className="stat-value">{job.duration_ms !== null ? `${(job.duration_ms / 1000).toFixed(1)}s` : "—"}</div><div className="stat-delta">{job.finished_at ? `xong ${formatDate(job.finished_at)}` : job.started_at ? `bắt đầu ${formatDate(job.started_at)}` : "Chưa chạy"}</div></div>
      </section>
      <section className="panel">
        <div className="panel-header">
          <div>
            <div className="panel-title">Preview</div>
            <div className="panel-subtitle">
              {previewTab === "run"
                ? <>Ghi lại từ lần chạy này trên CARLA: xe ego do {egoDriver(run.ads)} điều khiển, đường nét đứt là lộ trình dự kiến trong kịch bản.</>
                : <>Kịch bản gốc: ego vô tri (giữ làn, giữ tốc độ) chạy trên CARLA khi test case được sinh.</>}
            </div>
          </div>
        </div>
        <NoAdsComparison caseId={job.test_case_id} job={job} ads={run.ads} />
        <div className="tabs run-preview-tabs" role="tablist" aria-label="Bản ghi preview">
          <button type="button" role="tab" aria-selected={previewTab === "run"} className={previewTab === "run" ? "active" : ""} onClick={() => setPreviewTab("run")}>
            Thực tế (phiên chạy)
          </button>
          <button type="button" role="tab" aria-selected={previewTab === "case"} className={previewTab === "case" ? "active" : ""} onClick={() => setPreviewTab("case")}>
            Kịch bản (ego vô tri)
          </button>
        </div>
        {previewTab === "case" ? (
          <CaseReplay key={`case-${job.test_case_id}`} caseId={job.test_case_id} />
        ) : job.has_trace ? (
          <RunReplay key={job.test_case_id} runId={run.id} job={job} runAds={run.ads} />
        ) : (
          <Empty>{job.status === "COMPLETED"
            ? "Lần chạy này không có bản ghi preview (Bridge chưa gửi hoặc bản Bridge cũ không ghi preview)."
            : job.status === "FAILED" || job.status === "CANCELLED"
              ? "Test case không chạy xong nên không có preview."
              : "Preview có sau khi test case chạy xong."}</Empty>
        )}
      </section>
    </main>
  );
}

/** Một dòng so sánh: ego no-brain đã làm gì trong test case (ghi lúc sinh kịch bản) bên cạnh ADS của run này. */
function NoAdsComparison({ caseId, job, ads }: { caseId: number; job: SimulatorRunJob; ads: string | null }) {
  const { session } = useSession();
  const token = session?.access_token;
  const [noAds, setNoAds] = useState<"crash" | "no-crash" | null>(null);
  useEffect(() => {
    if (!token) return;
    let active = true;
    api.getCase(token, caseId).then((testCase) => {
      const validation = (testCase.scenario_input?.validation ?? {}) as { carla?: { ran?: boolean; collision?: boolean } | null; incident?: { collision?: boolean } };
      const carla = validation.carla;
      const crashed = carla?.ran ? carla.collision : validation.incident?.collision;
      if (active && crashed !== undefined) setNoAds(crashed ? "crash" : "no-crash");
    }).catch(() => undefined);
    return () => { active = false; };
  }, [token, caseId]);
  if (!noAds || !job.verdict) return null;
  const withAds = { PASS: "tránh được · xử lý được", FAIL: "vẫn va chạm · không xử lý được", ERROR: "lỗi kịch bản",
    INVALID: "không hợp lệ (va vật khác hoặc sự cố chưa diễn ra)" }[job.verdict];
  return (
    <div className="run-compare" role="note">
      <span>Không có ADS: <strong className={noAds === "crash" ? "is-bad" : ""}>{noAds === "crash" ? "va chạm" : "không va chạm"}</strong></span>
      <span aria-hidden>→</span>
      <span>{ads ? `ADS ${ads}` : "Lần chạy này"}: <strong className={job.verdict === "PASS" ? "is-good" : "is-bad"}>{withAds}</strong></span>
    </div>
  );
}

/* Panel lịch sử chạy trên trang chi tiết test case: mọi run có chứa test case này. */
export function CaseRunHistory({ caseId }: { caseId: number }) {
  const p = useProjectPath();
  const { data, error } = useCaseRuns(caseId);
  const entries = data ?? [];
  const pass = entries.filter((item) => item.job.verdict === "PASS").length;
  const fail = entries.filter((item) => item.job.verdict === "FAIL").length;
  const invalid = entries.filter((item) => item.job.verdict === "INVALID").length;

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">Lịch sử chạy</div>
          <div className="panel-subtitle">Các phiên Simulator Runner có test case này · {pass} xử lý được · {fail} không xử lý được{invalid ? ` · ${invalid} không hợp lệ` : ""}</div>
        </div>
        <span className="muted">{entries.length} lần chạy</span>
      </div>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {entries.length === 0 ? (
        <Empty>Test case này chưa được chạy. Chọn nó trong Test Suite rồi bấm “Simulator Runner”.</Empty>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Phiên chạy</th>
                <th>Thời gian</th>
                <th>Va chạm / TTC</th>
                <th>Kết quả</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(({ run_id, created_at, requested_by_name, job }) => {
                const status = jobStatus(job);
                return (
                  <tr key={run_id}>
                    <td><Link className="link session-code" href={p(`/simulator-runs/${run_id}`)}>{runCode(run_id)}</Link><div className="case-key">{requested_by_name ?? "—"}</div></td>
                    <td>{formatDate(job.started_at ?? created_at)}</td>
                    <td><Outcome job={job} /></td>
                    <td>
                      <span className={status.className}>{status.label}</span>
                      {job.has_trace && <div><Link className="link" href={caseResultPath(p, run_id, job.test_case_id)}>Xem preview</Link></div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
