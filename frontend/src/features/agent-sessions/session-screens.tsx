"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ReactNode, useCallback, useEffect, useState } from "react";

import { api, ApiError, BatchItemResult, BuilderError, BuilderSession, BuilderSessionCreate, BuilderSessionDetail, BuilderSessionFacets, BuilderSessionStatus, Decision, TestCase } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { BackLink, DangerBadge, Empty, ErrorNotice, formatDate, Loading } from "@/shared/ui/components";
import { toast } from "@/shared/ui/toast";
import { withFrom } from "@/shared/ui/back-target";
import { useProjectPath } from "@/shared/ui/project-path";
import { appendDayRange, AppliedFilters, DateFilter, DateRange, dateRangeSummary, FilterChip, FilterOption, MultiFilter } from "@/shared/ui/filters";
import { Icon } from "@/shared/ui/icons";

import { llmErrorText } from "@/features/llm-settings/llm-settings-dialog";
import { LlmKeyNotice } from "@/features/llm-settings/llm-gate";
import { openLlmSettings, useLlmSettings } from "@/features/llm-settings/llm-store";

import { SessionInputForm, SessionInputView } from "./composer";

const POLL_MS = 4000;

type ScenarioStatus = "GENERATING" | "PENDING" | "APPROVED" | "REJECTED" | "DISCARDED" | "FAILED";
const scenarioStatusLabel: Record<ScenarioStatus, string> = {
  GENERATING: "Đang sinh",
  PENDING: "Chờ duyệt",
  APPROVED: "Đã duyệt",
  REJECTED: "Không phê duyệt",
  DISCARDED: "Đã loại bỏ",
  FAILED: "Sinh lỗi",
};
// Badge palette: grey = generating/discarded, blue = waiting, green = approved, red = rejected/failed.
const SCENARIO_BADGE: Record<ScenarioStatus, string> = { GENERATING: "DRAFT", PENDING: "PENDING", APPROVED: "APPROVED", REJECTED: "REJECTED", DISCARDED: "DISCARDED", FAILED: "REJECTED" };
const BATCH_ERRORS: Record<string, string> = {
  NOT_PENDING: "không còn chờ duyệt",
  NOT_FOUND: "không tìm thấy",
  FORBIDDEN: "không đủ quyền (tự duyệt / không phải người tạo)",
  TEST_CASE_LOCKED: "đã đưa vào chạy",
};

/** "Đã phê duyệt 8 · bỏ qua 2 (…)" from a batch response. */
function batchSummary(verb: string, results: BatchItemResult[]) {
  const done = results.filter((item) => !item.error).length;
  const skipped = results.filter((item) => item.error);
  const reasons = [...new Set(skipped.map((item) => BATCH_ERRORS[item.error ?? ""] ?? item.message ?? item.error))].join("; ");
  return `${verb} ${done}${skipped.length ? ` · bỏ qua ${skipped.length} (${reasons})` : ""}`;
}
const sessionStatusLabel: Record<BuilderSessionStatus, string> = {
  GENERATING: "Đang sinh",
  COMPLETED: "Hoàn tất",
  PARTIAL: "Hoàn tất một phần",
  FAILED: "Sinh lỗi",
};
const SESSION_BADGE: Record<BuilderSessionStatus, string> = { GENERATING: "badge IN_REVIEW", COMPLETED: "badge APPROVED", PARTIAL: "badge EDIT", FAILED: "badge REJECTED" };

function errorText(reason: unknown, fallback: string) {
  return reason instanceof ApiError ? reason.message : fallback;
}
function ScenarioBadge({ status }: { status: ScenarioStatus }) {
  return <span className={`badge ${SCENARIO_BADGE[status]}`}>{scenarioStatusLabel[status]}</span>;
}
function SessionBadge({ status }: { status: BuilderSessionStatus }) {
  return <span className={SESSION_BADGE[status]}>{sessionStatusLabel[status]}</span>;
}
function Heading({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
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
/** Polls `load` every few seconds while `active` is true. */
function usePolling(active: boolean, load: () => void) {
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, load]);
}

type SessionFilters = { q: string; status: string[]; createdBy: string[]; mapCode: string[]; dates: DateRange };
const NO_FILTERS: SessionFilters = { q: "", status: [], createdBy: [], mapCode: [], dates: { from: "", to: "" } };

/** Query string for GET /builder-sessions; dates are whole local days (the "to" day is included). */
function sessionQuery(filters: SessionFilters) {
  const query = new URLSearchParams();
  if (filters.q.trim()) query.set("q", filters.q.trim());
  filters.status.forEach((value) => query.append("status", value));
  filters.createdBy.forEach((value) => query.append("created_by", value));
  filters.mapCode.forEach((value) => query.append("map_code", value));
  appendDayRange(query, "created", filters.dates);
  return query;
}

/** `value`, updated only after it has stopped changing for `ms` (typing in the search box). */
function useDebounced<T>(value: T, ms: number) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

/* /test-case-builder — every Builder session of the project, searched and filtered on the server. */
export function AgentSessionListScreen() {
  const p = useProjectPath();
  const { session, can } = useSession();
  const router = useRouter();
  const [sessions, setSessions] = useState<BuilderSession[] | null>(null);
  const [facets, setFacets] = useState<BuilderSessionFacets>({ creators: [], map_codes: [] });
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<SessionFilters>(NO_FILTERS);
  const q = useDebounced(filters.q, 300);
  const token = session?.access_token;
  const filtered = Boolean(filters.q.trim() || filters.status.length || filters.createdBy.length || filters.mapCode.length
    || filters.dates.from || filters.dates.to);

  // A string, so `load` (and the request) changes only when the query does; typing waits for the debounce.
  const query = sessionQuery({ ...filters, q }).toString();
  const load = useCallback(() => {
    if (!token) return;
    api.listBuilderSessions(token, new URLSearchParams(query))
      .then((items) => { setSessions(items); setError(""); })
      .catch((reason) => { setSessions((previous) => previous ?? []); setError(errorText(reason, "Không tải được danh sách phiên.")); });
  }, [token, query]);
  useEffect(load, [load]);
  usePolling(Boolean(sessions?.some((item) => item.status === "GENERATING")), load);
  useEffect(() => {
    if (!token) return;
    api.builderSessionFacets(token).then(setFacets).catch(() => undefined);
  }, [token]);

  const visible = sessions ?? [];
  const set = <K extends keyof SessionFilters>(key: K, value: SessionFilters[K]) => setFilters((previous) => ({ ...previous, [key]: value }));
  const statusOptions: FilterOption[] = (Object.keys(sessionStatusLabel) as BuilderSessionStatus[]).map((value) => ({ value, label: sessionStatusLabel[value] }));
  const creatorOptions: FilterOption[] = facets.creators.map((creator) => ({ value: String(creator.id), label: creator.name }));
  const mapOptions: FilterOption[] = facets.map_codes.map((code) => ({ value: code, label: code }));
  const chipsFor = (key: "status" | "createdBy" | "mapCode", options: FilterOption[]): FilterChip[] => filters[key].map((value) => ({
    key: `${key}:${value}`,
    label: options.find((option) => option.value === value)?.label ?? value,
    onRemove: () => set(key, filters[key].filter((item) => item !== value)),
  }));
  const chips: FilterChip[] = [
    ...(filters.q.trim() ? [{ key: "q", label: `“${filters.q.trim()}”`, onRemove: () => set("q", "") }] : []),
    ...chipsFor("status", statusOptions),
    ...chipsFor("createdBy", creatorOptions),
    ...chipsFor("mapCode", mapOptions),
    ...(filters.dates.from || filters.dates.to
      ? [{ key: "dates", label: dateRangeSummary(filters.dates), onRemove: () => set("dates", { from: "", to: "" }) }] : []),
  ];

  return (
    <main className="main">
      <Heading
        title="Test Case Builder"
        actions={can("testcase:create") && <Link className="button primary" href={p("/test-case-builder/create")}><Icon name="plus" size={14} />Phiên mới</Link>}
      />
      <section className="panel">
        <div className="filter-bar">
          <div className="search-field">
            <Icon name="search" size={14} />
            <input value={filters.q} onChange={(event) => set("q", event.target.value)} placeholder="Tìm theo tiêu đề, mô tả, mã phiên, bản đồ, thẻ…" aria-label="Tìm phiên" />
          </div>
          <MultiFilter icon="activity" label="Trạng thái" options={statusOptions} selected={filters.status} onChange={(values) => set("status", values)} />
          <MultiFilter icon="users" label="Người tạo" options={creatorOptions} selected={filters.createdBy} onChange={(values) => set("createdBy", values)} searchable />
          <MultiFilter icon="layers" label="Bản đồ" options={mapOptions} selected={filters.mapCode} onChange={(values) => set("mapCode", values)} searchable />
          <DateFilter value={filters.dates} onChange={(range) => set("dates", range)} />
        </div>
        <AppliedFilters count={sessions === null ? "Đang tải…" : `${visible.length} phiên`} chips={chips} onClearAll={() => setFilters(NO_FILTERS)} />
        {error && <ErrorNotice>{error}</ErrorNotice>}
        {sessions === null ? <Loading /> : visible.length === 0 ? (
          <Empty>{filtered
            ? <>Không có phiên nào khớp bộ lọc. <button type="button" className="text-button" onClick={() => setFilters(NO_FILTERS)}>Xóa tất cả bộ lọc</button></>
            : "Chưa có phiên nào. Bấm “Phiên mới” để sinh test case."}</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Phiên</th><th>Bản đồ</th><th>Tiến độ</th><th>Người tạo</th></tr></thead>
              <tbody>
                {visible.map((item) => (
                  <tr key={item.id} className="row-link" onClick={() => router.push(p(`/test-case-builder/${item.id}`))}>
                    <td>
                      <Link className="link" href={p(`/test-case-builder/${item.id}`)} onClick={(event) => event.stopPropagation()}>{item.title}</Link>
                      <div className="muted session-row-sub"><span className="session-code">#{item.id}</span> · {item.prompt}</div>
                      <div>{item.tag_names.map((tag) => <span key={tag} className="tag">{tag}</span>)}</div>
                    </td>
                    <td>
                      {item.status === "GENERATING" ? <span className="muted">Đang xử lý…</span>
                        : item.generated_maps.length === 0 ? <span className="muted">—</span>
                        : item.generated_maps.map((map) => map.map_code).join(", ")}
                    </td>
                    <td>
                      <div>
                        {item.succeeded_count}/{item.target_count || "?"} test case{item.failed_count > 0 ? ` · ${item.failed_count} lỗi` : ""}
                      </div>
                      {item.pending_count > 0 && <span className="badge IN_REVIEW">{item.pending_count} chờ duyệt</span>}
                    </td>
                    <td>
                      <div>{item.created_by_name ?? `#${item.created_by}`}</div>
                      <div className="muted">{formatDate(item.updated_at)}</div>
                    </td>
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

/* /test-case-builder/create — full-width input form; submitting creates the session and opens its detail page. */
export function AgentSessionCreateScreen() {
  const p = useProjectPath();
  const { session, can } = useSession();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [keyRequired, setKeyRequired] = useState(false);
  const llm = useLlmSettings();

  if (!can("testcase:create"))
    return <main className="main"><ErrorNotice>Bạn không có quyền tạo test case trong Project này.</ErrorNotice></main>;

  async function submit(body: BuilderSessionCreate) {
    if (!session) return;
    setBusy(true);
    setError("");
    try {
      const created = await api.createBuilderSession(session.access_token, body);
      router.push(p(`/test-case-builder/${created.id}`));
    } catch (reason) {
      if (reason instanceof ApiError && reason.code === "LLM_KEY_REQUIRED") {
        // The system gives no key and the user has none: ask for it in Cài đặt AI (the composer shows the notice).
        setKeyRequired(true);
        void llm.reload();
        openLlmSettings();
      } else {
        setError(llmErrorText(reason, "Không tạo được phiên."));
      }
      setBusy(false);
    }
  }

  return (
    <main className="main chat-create-page">
      <div className="chat-create-top">
        <Link className="button" href={p("/test-case-builder")}><Icon name="clock" size={14} />Xem danh sách phiên</Link>
      </div>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <SessionInputForm busy={busy} keyRequired={keyRequired} onSubmit={(body) => void submit(body)} />
    </main>
  );
}

type ScenarioItem = { no: number; map_code: string; status: ScenarioStatus; testCase?: TestCase; error?: BuilderError };

/** One row per planned variant (1..target): saved test case, failure, or still generating. */
function scenarioItems(detail: BuilderSessionDetail): ScenarioItem[] {
  // variant_no 0: the whole session failed before any case (the planner rejected the description, the Agent was down).
  const sessionError = detail.errors.find((item) => item.variant_no === 0);
  return Array.from({ length: detail.target_count }, (_, index) => {
    const no = index + 1;
    // The Agent's planner picks each case's map: unknown until the case is saved or fails.
    const plannedMap = "";
    const testCase = detail.test_cases.find((item) => item.builder_variant_no === no);
    if (testCase) return { no, map_code: testCase.map_code, status: testCase.status, testCase };
    const error = detail.errors.find((item) => item.variant_no === no) ?? (sessionError && { ...sessionError, variant_no: no });
    if (error) return { no, map_code: error.map_code, status: "FAILED", error };
    return {
      no,
      map_code: plannedMap,
      status: detail.status === "GENERATING" ? "GENERATING" : "FAILED",
      error: detail.status === "GENERATING" ? undefined : { variant_no: no, map_code: plannedMap, code: "INTERRUPTED", message: "Phiên bị gián đoạn trước khi sinh xong biến thể này." },
    };
  });
}

type QueueFilter = "ALL" | ScenarioStatus;

function ScenarioRow({ sessionId, item, filter, selected, onToggle, onDecided }: {
  sessionId: number; item: ScenarioItem; filter: QueueFilter; selected: boolean; onToggle: () => void;
  onDecided: (message: string, undo?: { id: number; title: string }) => void;
}) {
  const p = useProjectPath();
  const { session } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const testCase = item.testCase;
  const canDecide = !!testCase?.can.includes("decide");
  const selectable = !!testCase && (canDecide || testCase.can.includes("discard"));

  async function decide(decision: Decision) {
    if (!session || !testCase) return;
    setBusy(true);
    setError("");
    try {
      await api.decideCase(session.access_token, testCase.id, decision, testCase.revision);
      onDecided(`${decision === "APPROVED" ? "Đã phê duyệt" : "Không phê duyệt"} ${testCase.case_key}`, { id: testCase.id, title: testCase.case_key });
    } catch (reason) {
      setError(errorText(reason, "Không lưu được quyết định duyệt."));
    } finally {
      setBusy(false);
    }
  }

  const title = testCase?.title ?? `Biến thể #${item.no}`;
  // The detail page walks the same list (session + tab) with Trước / Sau.
  const detailHref = testCase
    ? withFrom(p(`/test-cases/${testCase.id}?session=${sessionId}&filter=${filter}`), p(`/test-case-builder/${sessionId}`))
    : "";
  return (
    <li className={`session-scenario ${selected ? "is-selected" : ""}`}>
      <div className="version-card-head">
        <div className="session-scenario-main">
          {selectable && <input type="checkbox" className="session-select" checked={selected} onChange={onToggle} aria-label={`Chọn ${title}`} />}
          <div>
            <div className="version-title">
              {testCase ? <Link className="link" href={detailHref} title="Mở chi tiết test case">{title}</Link> : title}
            </div>
            <div className="muted">
              <span className="session-code">{testCase ? testCase.case_key : `#${item.no}`}</span>
              {/* The map is the planner's choice: shown once the Agent answers. */}
              {item.status !== "GENERATING" && item.map_code && <> · {item.map_code}</>}
              {testCase?.locked_at && <> · <span title="Đã đưa vào chạy mô phỏng, không sửa được nữa">🔒 đã khóa</span></>}
            </div>
          </div>
        </div>
        <div className="session-scenario-actions">
          {item.status === "PENDING" && canDecide && <>
            <button type="button" className="icon-button session-reject" title="Không phê duyệt" aria-label={`Không phê duyệt ${title}`} disabled={busy} onClick={() => void decide("REJECTED")}><Icon name="x" /></button>
            <button type="button" className="icon-button session-approve" title="Phê duyệt" aria-label={`Phê duyệt ${title}`} disabled={busy} onClick={() => void decide("APPROVED")}><Icon name="tick" /></button>
          </>}
          <ScenarioBadge status={item.status} />
        </div>
      </div>
      {item.status === "GENERATING" && <div className="muted"><span className="spinner" />Agent đang sinh…</div>}
      {item.error && <div className="error-code">{item.error.message}</div>}
      {error && <div className="error-code">{error}</div>}
      {testCase && (
        <div className="metadata-summary">
          <span><DangerBadge level={testCase.danger_level} /></span>
          <span><b>Xe ego</b> {testCase.ego_vehicle_code}</span>
          <span><b>Tác nhân</b> {testCase.adversary_type}</span>
          <span><b>Môi trường</b> {testCase.environment_code}</span>
          {testCase.revision > 1 && <span><b>Đã sửa</b> {testCase.revision - 1} lần</span>}
        </div>
      )}
    </li>
  );
}

function ScenarioReviewList({ detail, onChanged }: { detail: BuilderSessionDetail; onChanged: () => void }) {
  const { session } = useSession();
  const [filter, setFilter] = useState<QueueFilter>("ALL");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const items = scenarioItems(detail);
  const count = (status: ScenarioStatus) => items.filter((item) => item.status === status).length;
  const tabs: { key: QueueFilter; label: string; count: number }[] = [
    { key: "ALL", label: "Tất cả", count: items.length },
    { key: "PENDING", label: "Chờ duyệt", count: count("PENDING") },
    { key: "APPROVED", label: "Đã duyệt", count: count("APPROVED") },
    { key: "REJECTED", label: "Không phê duyệt", count: count("REJECTED") },
    { key: "DISCARDED", label: "Đã loại bỏ", count: count("DISCARDED") },
  ];
  const visible = filter === "ALL" ? items : items.filter((item) => item.status === filter);
  const cases = new Map(items.filter((item) => item.testCase).map((item) => [item.testCase!.id, item.testCase!]));
  const chosen = [...selected].map((id) => cases.get(id)).filter((item): item is TestCase => !!item);
  const decidable = chosen.filter((item) => item.can.includes("decide"));
  const discardable = chosen.filter((item) => item.can.includes("discard"));
  const selectableVisible = visible.map((item) => item.testCase).filter((item): item is TestCase => !!item && (item.can.includes("decide") || item.can.includes("discard")));


  function toggle(id: number) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  async function batch(kind: Decision | "DISCARD") {
    if (!session) return;
    setBusy(true);
    try {
      const result = kind === "DISCARD"
        ? await api.discardCases(session.access_token, discardable.map((item) => item.id))
        : await api.decideCases(session.access_token, decidable.map((item) => item.id), kind);
      const verb = kind === "DISCARD" ? "Đã loại bỏ" : kind === "APPROVED" ? "Đã phê duyệt" : "Không phê duyệt";
      toast(batchSummary(verb, result.results));
      setSelected(new Set());
      onChanged();
    } catch (reason) {
      toast(errorText(reason, "Không thực hiện được thao tác hàng loạt."), { tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function undo(target: { id: number; title: string }) {
    if (!session) return;
    try {
      await api.undoDecision(session.access_token, target.id);
      toast(`Đã hoàn tác quyết định cho ${target.title}`);
      onChanged();
    } catch (reason) {
      toast(errorText(reason, "Không hoàn tác được."), { tone: "error" });
    }
  }

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">Kịch bản đã sinh</div>
          <div className="panel-subtitle">
            {count("GENERATING") > 0 ? `Agent đang sinh ${count("GENERATING")}/${items.length}… · ` : ""}
            {count("PENDING")} chờ duyệt · {count("APPROVED")} đã duyệt · {count("REJECTED")} không phê duyệt · {count("DISCARDED") + count("FAILED")} bị loại
          </div>
        </div>
        <SessionBadge status={detail.status} />
      </div>
      <div className="tabs session-tabs" role="tablist">
        {tabs.map((tab) => (
          <button key={tab.key} type="button" role="tab" aria-selected={filter === tab.key} className={filter === tab.key ? "active" : ""} onClick={() => { setFilter(tab.key); setSelected(new Set()); }}>
            {tab.label} <span className="muted">{tab.count}</span>
          </button>
        ))}
      </div>
      {selectableVisible.length > 0 && (
        <div className="session-bulk">
          <label className="session-bulk-all">
            <input
              type="checkbox"
              checked={selectableVisible.every((item) => selected.has(item.id))}
              onChange={(event) => setSelected(event.target.checked ? new Set(selectableVisible.map((item) => item.id)) : new Set())}
            />
            {chosen.length ? `Đã chọn ${chosen.length}` : "Chọn tất cả"}
          </label>
          {chosen.length > 0 && <>
            {decidable.length > 0 && <>
              <button type="button" className="button primary" disabled={busy} onClick={() => void batch("APPROVED")}>Phê duyệt ({decidable.length})</button>
              <button type="button" className="button danger-button" disabled={busy} onClick={() => void batch("REJECTED")}>Không phê duyệt ({decidable.length})</button>
            </>}
            {discardable.length > 0 && <button type="button" className="button" disabled={busy} onClick={() => void batch("DISCARD")}>Loại bỏ ({discardable.length})</button>}
            <button type="button" className="text-button" onClick={() => setSelected(new Set())}>Bỏ chọn</button>
          </>}
        </div>
      )}
      {visible.length === 0 ? <Empty>Không có kịch bản ở trạng thái này.</Empty> : (
        <ul className="session-queue">
          {visible.map((item) => (
            <ScenarioRow
              key={item.no}
              sessionId={detail.id}
              item={item}
              filter={filter}
              selected={!!item.testCase && selected.has(item.testCase.id)}
              onToggle={() => item.testCase && toggle(item.testCase.id)}
              onDecided={(message, undoTarget) => {
                toast(message, undoTarget ? { action: { label: "Hoàn tác", onClick: () => void undo(undoTarget) } } : {});
                onChanged();
              }}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

/* /test-case-builder/[id] — left: the inputs of this session (read-only), right: generated test cases to review. */
export function AgentSessionDetailScreen() {
  const p = useProjectPath();
  const { session } = useSession();
  const params = useParams<{ id: string }>();
  const [detail, setDetail] = useState<BuilderSessionDetail | null>(null);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const token = session?.access_token;

  const load = useCallback(() => {
    if (!token) return;
    api.getBuilderSession(token, params.id)
      .then((result) => { setDetail(result); setError(""); })
      .catch((reason) => setError(errorText(reason, "Không tải được phiên.")))
      .finally(() => setLoaded(true));
  }, [token, params.id]);
  useEffect(load, [load]);
  usePolling(detail?.status === "GENERATING", load);

  if (!loaded) return <main className="main"><Loading /></main>;
  if (!detail)
    return (
      <main className="main">
        <BackLink href={p("/test-case-builder")}>Danh sách phiên</BackLink>
        <ErrorNotice>{error || "Không tìm thấy phiên."}</ErrorNotice>
      </main>
    );

  return (
    <main className="main">
      <Heading
        title={detail.title}
        description={<>
          <span className="session-code">#{detail.id}</span> · {detail.created_by_name ?? `#${detail.created_by}`} · tạo {formatDate(detail.created_at)} · cập nhật {formatDate(detail.updated_at)}
        </>}
      />
      <BackLink href={p("/test-case-builder")}>Danh sách phiên</BackLink>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {detail.errors.some((item) => item.code === "LLM_KEY_REQUIRED") && (
        <LlmKeyNotice message="Các biến thể sinh lỗi vì chưa có API key OpenAI: hệ thống không cấp key. Nhập key của bạn trong Cài đặt AI rồi tạo phiên mới." />
      )}
      <div className="session-workspace">
        <div className="session-col"><SessionInputView input={detail} /></div>
        <div className="session-col session-col-sticky">
          <ScenarioReviewList detail={detail} onChanged={load} />
        </div>
      </div>
    </main>
  );
}
