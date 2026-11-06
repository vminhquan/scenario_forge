"use client";
/* eslint-disable react-hooks/set-state-in-effect */

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { AdsOption, api, ApiError, CaseMatch, LibraryFacets, ProjectRuntime, TestCase, TestCasePage } from "@/lib/api";
import { buildZip, ZipEntry } from "@/lib/zip";
import { useSimulatorRuns } from "@/features/simulator-runs/run-store";
import { Bridge, useBridges } from "@/features/startup/bridge-store";
import { runErrorText, SHARED_ADS, sharedStatus, useRuntime } from "@/features/startup/runtime-store";
import { labels, useSession } from "@/shared/auth/session-context";
import { DangerBadge, downloadBlob, Empty, ErrorNotice, formatDate, Loading } from "@/shared/ui/components";
import { toast } from "@/shared/ui/toast";
import { withFrom } from "@/shared/ui/back-target";
import { appendDayRange, AppliedFilters, DateFilter, DateRange, dateRangeSummary, FilterChip, FilterOption, MultiFilter } from "@/shared/ui/filters";
import { useProjectPath } from "@/shared/ui/project-path";
import { Icon } from "@/shared/ui/icons";
import { useConfirm } from "@/shared/ui/modal";

const PAGE_SIZE = 20;
const LIST_KEYS = ["map_code", "adversary_type", "environment_code", "danger_level", "tag"] as const;
type ListKey = (typeof LIST_KEYS)[number];
// decided = approval days (yyyy-mm-dd, local) as shown in the "Ngày duyệt" column.
type Filters = { q: string; decided: DateRange } & Record<ListKey, string[]>;

function readFilters(params: URLSearchParams): Filters {
  return {
    q: params.get("q") ?? "",
    decided: { from: params.get("from") ?? "", to: params.get("to") ?? "" },
    ...Object.fromEntries(LIST_KEYS.map((key) => [key, params.getAll(key)])),
  } as Filters;
}
/** The page URL: readable days. `apiQuery` turns them into the timestamps the API filters on. */
function toQuery(filters: Filters, page?: number) {
  const query = new URLSearchParams();
  if (filters.q.trim()) query.set("q", filters.q.trim());
  LIST_KEYS.forEach((key) => filters[key].forEach((value) => query.append(key, value)));
  if (filters.decided.from) query.set("from", filters.decided.from);
  if (filters.decided.to) query.set("to", filters.decided.to);
  if (page && page > 1) query.set("page", String(page));
  return query;
}
function apiQuery(filters: Filters) {
  const query = toQuery({ ...filters, decided: { from: "", to: "" } });
  appendDayRange(query, "decided", filters.decided);
  return query;
}

/** Approved test cases; putting them into a Simulator Runner run locks them for good. */
export function ApprovedTestSuiteScreen() {
  const p = useProjectPath();
  const { session } = useSession();
  const { data: runs } = useSimulatorRuns();
  const { bridges } = useBridges(session?.active_project?.id);
  const runtime = useRuntime(session?.active_project?.id);
  const shared = runtime.mode === "SHARED";
  const [exporting, setExporting] = useState(false);
  // ADS that drives the ego in the run; the user must pick one (nothing is preselected).
  const [adsOptions, setAdsOptions] = useState<AdsOption[]>([]);
  const [ads, setAds] = useState("");
  // The shared machine offers the ADS flagged `shared`; the first one is preselected (falls back to SHARED_ADS).
  const sharedAdsOptions = useMemo(() => adsOptions.filter((option) => option.shared), [adsOptions]);
  const [sharedAdsPick, setSharedAdsPick] = useState("");
  const sharedAds = sharedAdsOptions.some((option) => option.id === sharedAdsPick) ? sharedAdsPick : sharedAdsOptions[0]?.id ?? SHARED_ADS;
  const { confirm, dialog } = useConfirm();
  // Number of Simulator Runner runs that include each case.
  const runCounts = useMemo(() => {
    const counts = new Map<number, number>();
    (runs ?? []).forEach((run) => new Set(run.test_case_ids).forEach((id) => counts.set(id, (counts.get(id) ?? 0) + 1)));
    return counts;
  }, [runs]);
  const router = useRouter();
  const urlParams = useSearchParams();
  const urlQuery = urlParams.toString();
  const filters = useMemo(() => readFilters(new URLSearchParams(urlQuery)), [urlQuery]);
  const page = Math.max(1, Number.parseInt(urlParams.get("page") ?? "1", 10) || 1);
  // The search box is typed into locally and reaches the URL (and the request) after a pause.
  const [draftQ, setDraftQ] = useState(filters.q);
  const pushedQ = useRef(filters.q);
  const [facets, setFacets] = useState<LibraryFacets>({ map_codes: [], adversary_types: [], environment_codes: [], tags: [] });
  const [items, setItems] = useState<TestCase[]>([]);
  const [total, setTotal] = useState(0);
  const [matches, setMatches] = useState<Map<number, CaseMatch>>(new Map());
  const [retrievalMode, setRetrievalMode] = useState<TestCasePage["retrieval_mode"]>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  // Selected cases survive paging and filtering, so a run can mix cases from several pages.
  const [selected, setSelected] = useState<Map<number, TestCase>>(new Map());
  // Only the newest request may write state, so a slow response cannot overwrite a newer filter.
  const requestId = useRef(0);

  // Follow the URL (back button, chip removed) unless it only echoes what was just typed.
  useEffect(() => {
    if (filters.q !== pushedQ.current) { pushedQ.current = filters.q; setDraftQ(filters.q); }
  }, [filters.q]);

  const load = useCallback(async () => {
    if (!session) return;
    const id = ++requestId.current;
    setLoading(true);
    setError("");
    try {
      const query = apiQuery(filters);
      query.set("approved_only", "true");
      // A typed description is ranked by meaning (pgvector + keywords), best match first.
      if (filters.q.trim()) query.set("semantic", "true");
      query.set("page", String(page));
      query.set("page_size", String(PAGE_SIZE));
      const response = await api.listCases(session.access_token, query);
      if (id !== requestId.current) return;
      setItems(response.items);
      setTotal(response.total);
      setMatches(new Map((response.matches ?? []).map((match) => [match.case_id, match])));
      setRetrievalMode(response.retrieval_mode ?? null);
    } catch (reason) {
      if (id !== requestId.current) return;
      setItems([]);
      setTotal(0);
      setMatches(new Map());
      setError(reason instanceof ApiError ? reason.message : "Không thể tải Test Suite.");
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [filters, page, session]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!session) return;
    api.listAds(session.access_token).then(setAdsOptions).catch(() => setAdsOptions([]));
  }, [session]);

  useEffect(() => {
    if (!session) return;
    api.libraryFacets(session.access_token).then(setFacets).catch(() => undefined);
  }, [session]);

  /** Filters apply at once (back to page 1); replace, so the back button does not step through every tick. */
  const applyFilters = useCallback((next: Filters) => {
    pushedQ.current = next.q;
    const query = toQuery(next).toString();
    router.replace(p(query ? `/test-suite?${query}` : "/test-suite"));
  }, [p, router]);
  useEffect(() => {
    if (draftQ === filters.q) return;
    const timer = window.setTimeout(() => applyFilters({ ...filters, q: draftQ }), 400);
    return () => window.clearTimeout(timer);
  }, [draftQ, filters, applyFilters]);
  const setList = (key: ListKey, values: string[]) => applyFilters({ ...filters, q: draftQ, [key]: values });
  const clearAll = () => { setDraftQ(""); applyFilters(readFilters(new URLSearchParams())); };

  const asOptions = (values: string[]): FilterOption[] => values.map((value) => ({ value, label: value }));
  const options: Record<ListKey, FilterOption[]> = {
    map_code: asOptions(facets.map_codes),
    adversary_type: asOptions(facets.adversary_types),
    environment_code: asOptions(facets.environment_codes),
    danger_level: Object.entries(labels.danger).map(([value, label]) => ({ value, label })),
    tag: asOptions(facets.tags),
  };
  const searching = Boolean(filters.q.trim());
  const filtered = searching || LIST_KEYS.some((key) => filters[key].length > 0) || Boolean(filters.decided.from || filters.decided.to);
  const chips: FilterChip[] = [
    ...(searching ? [{ key: "q", label: `“${filters.q.trim()}”`, onRemove: () => { setDraftQ(""); applyFilters({ ...filters, q: "" }); } }] : []),
    ...LIST_KEYS.flatMap((key) => filters[key].map((value) => ({
      key: `${key}:${value}`,
      label: options[key].find((option) => option.value === value)?.label ?? value,
      onRemove: () => setList(key, filters[key].filter((item) => item !== value)),
    }))),
    ...(filters.decided.from || filters.decided.to
      ? [{ key: "decided", label: `Duyệt: ${dateRangeSummary(filters.decided)}`, onRemove: () => applyFilters({ ...filters, q: draftQ, decided: { from: "", to: "" } }) }]
      : []),
  ];
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  // Detail pages link back to this exact list (filters + page).
  const from = urlQuery ? p(`/test-suite?${urlQuery}`) : p("/test-suite");
  const allOnPage = items.length > 0 && items.every((item) => selected.has(item.id));
  function toggle(item: TestCase) {
    setSelected((previous) => {
      const next = new Map(previous);
      if (next.has(item.id)) next.delete(item.id);
      else next.set(item.id, item);
      return next;
    });
  }
  function togglePage() {
    setSelected((previous) => {
      const next = new Map(previous);
      items.forEach((item) => (allOnPage ? next.delete(item.id) : next.set(item.id, item)));
      return next;
    });
  }
  /** SHARED: one run on the shared machine (ADS fixed, at most max_cases_per_run cases); the Backend queues it. */
  async function startSharedRun() {
    const limits = runtime.runtime?.shared;
    if (!session || !limits || selected.size === 0) return;
    setError("");
    if (selected.size > limits.max_cases_per_run) {
      setError(`Máy mặc định chạy tối đa ${limits.max_cases_per_run} test case mỗi phiên; bạn đang chọn ${selected.size}.`);
      return;
    }
    const ok = await confirm({
      title: `Chạy ${selected.size} test case trên ${limits.name}?`,
      message: <>
        <p>Xe ego do <strong>{sharedAdsOptions.find((option) => option.id === sharedAds)?.name ?? `ADS ${sharedAds}`}</strong> lái: va chạm là FAIL, né được là PASS. Phiên chạy vào hàng đợi chung của máy mặc định{limits.queue_length ? ` (đang có ${limits.queue_length} phiên chờ/chạy)` : ""}{limits.online ? "" : "; máy đang offline, phiên sẽ chạy khi máy online lại"}.</p>
        <p>Test case đưa vào chạy sẽ bị khóa chỉnh sửa vĩnh viễn.</p>
      </>,
      confirmLabel: "Chạy",
      tone: "default",
    });
    if (!ok) return;
    try {
      const run = await api.createSimulatorRun(session.access_token, [...selected.keys()], { ads: sharedAds });
      router.push(p(`/simulator-runs/${run.id}${run.skipped.length ? `?skipped=${run.skipped.length}` : ""}`));
    } catch (reason) {
      setError(runErrorText(reason, "Không tạo được phiên chạy."));
      void load();
    }
  }
  async function startRun(bridge: Bridge) {
    const project = session?.active_project;
    const driver = adsOptions.find((option) => option.id === ads);
    if (!session || !project || selected.size === 0 || !driver) return;
    setError("");
    const ok = await confirm({
      title: `Chạy ${selected.size} test case trên ${bridge.name} với ${driver.name}?`,
      message: `Xe ego do ${driver.name} lái: va chạm là FAIL, né được là PASS. Backend gửi cả phiên chạy xuống Bridge để chạy trên CARLA. Test case đưa vào chạy sẽ bị khóa chỉnh sửa vĩnh viễn.`,
      confirmLabel: "Chạy",
      tone: "default",
    });
    if (!ok) return;
    try {
      // The backend locks the approved cases, skips the rest and sends run.assign to the Bridge.
      const run = await api.createSimulatorRun(session.access_token, [...selected.keys()], { connection_uid: bridge.connection_uid, ads: driver.id });
      router.push(p(`/simulator-runs/${run.id}${run.skipped.length ? `?skipped=${run.skipped.length}` : ""}`));
    } catch (reason) {
      setError(runErrorText(reason, "Không tạo được phiên chạy."));
      void load();
    }
  }
  /** Bundles the .xosc of every selected case into one ZIP. */
  async function exportXoscZip() {
    if (!session || selected.size === 0) return;
    setExporting(true);
    setError("");
    const encoder = new TextEncoder();
    const entries: ZipEntry[] = [];
    const missing: string[] = [];
    const used = new Set<string>();
    for (const item of selected.values()) {
      if (!item.xosc_artifact_id) {
        missing.push(item.case_key);
        continue;
      }
      try {
        const blob = await api.downloadXosc(session.access_token, item.id);
        let name = `${item.case_key}_r${item.revision}.xosc`.replace(/[\\/:*?"<>|\s]+/g, "_");
        while (used.has(name)) name = name.replace(/\.xosc$/, "_1.xosc");
        used.add(name);
        entries.push({ name, data: new Uint8Array(await blob.arrayBuffer()) });
      } catch {
        missing.push(item.case_key);
      }
    }
    if (entries.length) {
      const manifest = entries.map((entry) => entry.name).join("\n");
      entries.push({ name: "MANIFEST.txt", data: encoder.encode(`Scenario Forge – ${entries.length} file .xosc\nProject: ${session.active_project?.name ?? ""}\nXuất lúc: ${new Date().toISOString()}\n\n${manifest}\n${missing.length ? `\nKhông có .xosc: ${missing.join(", ")}\n` : ""}`) });
      const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
      downloadBlob(buildZip(entries), `xosc-test-suite-${stamp}.zip`);
    }
    if (!entries.length) setError("Không test case nào đã chọn có file .xosc để tải.");
    else if (missing.length) toast(`Đã tải ${entries.length - 1} file .xosc. Bỏ qua ${missing.length} test case không có .xosc: ${missing.join(", ")}.`);
    setExporting(false);
  }
  return (
    <main className="main">
      {dialog}
      <section className="heading">
        <div>
          <h1>Test Suite</h1>
        </div>
        <div className="heading-actions">
          {selected.size > 0 && (
            <button className="button" onClick={() => setSelected(new Map())}>
              Bỏ chọn ({selected.size})
            </button>
          )}
          <RunnerMenu
            count={selected.size}
            runtime={shared ? runtime.runtime : null}
            bridges={bridges}
            adsOptions={adsOptions}
            ads={ads}
            onAdsChange={setAds}
            sharedAdsOptions={sharedAdsOptions}
            sharedAds={sharedAds}
            onSharedAdsChange={setSharedAdsPick}
            exporting={exporting}
            startUpHref={p("/start-up")}
            onRun={(bridge) => void startRun(bridge)}
            onRunShared={() => void startSharedRun()}
            onExport={() => void exportXoscZip()}
          />
          <button className="button" onClick={() => void load()}>
            <Icon name="refresh" size={14} />
            Làm mới
          </button>
        </div>
      </section>
      <section className="panel">
        <div className="filter-bar">
          <div className="search-field">
            <Icon name="search" size={14} />
            <input
              value={draftQ}
              onChange={(event) => setDraftQ(event.target.value)}
              placeholder="Mô tả kịch bản cần tìm, ví dụ: xe máy tạt đầu ô tô ở ngã tư khi trời mưa"
              aria-label="Tìm test case bằng ngôn ngữ tự nhiên"
            />
          </div>
          <MultiFilter icon="layers" label="Bản đồ" options={options.map_code} selected={filters.map_code} onChange={(values) => setList("map_code", values)} searchable />
          <MultiFilter icon="users" label="Tác nhân" options={options.adversary_type} selected={filters.adversary_type} onChange={(values) => setList("adversary_type", values)} />
          <MultiFilter icon="sliders" label="Môi trường" options={options.environment_code} selected={filters.environment_code} onChange={(values) => setList("environment_code", values)} searchable />
          <MultiFilter icon="activity" label="Mức nguy hiểm" options={options.danger_level} selected={filters.danger_level} onChange={(values) => setList("danger_level", values)} />
          <MultiFilter icon="file" label="Thẻ" options={options.tag} selected={filters.tag} onChange={(values) => setList("tag", values)} searchable />
          <DateFilter label="Ngày duyệt" value={filters.decided} onChange={(range) => applyFilters({ ...filters, q: draftQ, decided: range })} />
        </div>
        <AppliedFilters count={loading ? "Đang tải…" : searching ? `${total} kết quả` : `${total} test case`} chips={chips} onClearAll={clearAll}>
          {searching && !loading && (
            <span className="filter-mode" title={retrievalMode === "hybrid" ? "Xếp hạng theo ý nghĩa (pgvector) kết hợp từ khóa" : "Chưa bật embedding: chỉ khớp từ khóa"}>
              {retrievalMode === "hybrid" ? "Sắp xếp theo mức liên quan" : "Chỉ khớp từ khóa"}
            </span>
          )}
        </AppliedFilters>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        {loading ? (
          <Loading />
        ) : !items.length ? (
          <Empty>{filtered
            ? <>Không có test case nào khớp. Thử mô tả khác hoặc <button type="button" className="text-button" onClick={clearAll}>xóa tất cả bộ lọc</button>.</>
            : "Chưa có test case nào được duyệt. Hãy tạo trong Test Case Builder và gửi duyệt."}</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th className="col-check">
                    <input type="checkbox" checked={allOnPage} onChange={togglePage} aria-label="Chọn tất cả test case trong trang" />
                  </th>
                  <th>Kịch bản</th>
                  <th>Map / môi trường</th>
                  <th>Tác nhân</th>
                  <th>Nguy hiểm</th>
                  <th>Ngày duyệt</th>
                  <th>Số lần chạy</th>
                  <th>Thẻ</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  return (
                    <tr
                      key={item.id}
                      className="row-link"
                      title="Bấm để mở chi tiết test case ở tab mới"
                      onClick={(event) => {
                        if ((event.target as HTMLElement).closest("a, button, input, .col-check")) return;
                        window.open(withFrom(p(`/test-cases/${item.id}`), from), "_blank", "noopener");
                      }}
                    >
                      <td className="col-check" onClick={() => toggle(item)}>
                        <input type="checkbox" checked={selected.has(item.id)} onChange={() => toggle(item)} onClick={(event) => event.stopPropagation()} aria-label={`Chọn ${item.title}`} />
                      </td>
                      <td>
                        <Link className="case-title link" href={withFrom(p(`/test-cases/${item.id}`), from)} target="_blank" rel="noopener noreferrer">{item.title}</Link>
                        <div className="case-key">
                          {item.case_key}
                          {item.locked_at && <span title="Đã đưa vào chạy mô phỏng, khóa chỉnh sửa"> · 🔒</span>}
                        </div>
                        {matches.get(item.id) && <MatchNote match={matches.get(item.id)!} />}
                      </td>
                      <td>
                        <div>{item.map_code}</div>
                        <div className="muted">{item.environment_code}</div>
                      </td>
                      <td>{item.adversary_type}</td>
                      <td><DangerBadge level={item.danger_level} /></td>
                      <td>{formatDate(item.decided_at)}</td>
                      <td>{runCounts.get(item.id) ? <strong>{runCounts.get(item.id)} phiên</strong> : <span className="muted">Chưa chạy</span>}</td>
                      <td>
                        {item.tags.map((tag) => (
                          <span className="tag" key={tag}>{tag}</span>
                        ))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="pagination">
          <button className="button" disabled={page <= 1} onClick={() => router.push(p(`/test-suite?${toQuery(filters, page - 1)}`))}>
            ← Trang trước
          </button>
          <span>Trang {page} / {pages}</span>
          <button className="button" disabled={page >= pages} onClick={() => router.push(p(`/test-suite?${toQuery(filters, page + 1)}`))}>
            Trang sau →
          </button>
        </div>
      </section>
    </main>
  );
}

/** Relevance of a search hit; the tooltip splits it into meaning (vector) and keyword parts. */
function MatchNote({ match }: { match: CaseMatch }) {
  const parts = [
    match.semantic !== null ? `ý nghĩa ${Math.round(match.semantic * 100)}%` : "chưa có vector",
    `từ khóa ${Math.round(match.keyword * 100)}%`,
  ];
  return <div className="match-note" title={parts.join(" · ")}>Khớp {Math.round(match.score * 100)}%</div>;
}

/** "Simulator Runner" dropdown: run on the shared default machine (SHARED) or on one connected Scenario Forge Bridge
 * (OWN), or download every selected .xosc as a ZIP. */
function RunnerMenu({ count, runtime, bridges, adsOptions, ads, onAdsChange, sharedAdsOptions, sharedAds, onSharedAdsChange, exporting, startUpHref, onRun, onRunShared, onExport }: {
  count: number;
  /** Set only in SHARED mode. */
  runtime: ProjectRuntime | null;
  bridges: Bridge[];
  adsOptions: AdsOption[];
  ads: string;
  onAdsChange: (ads: string) => void;
  sharedAdsOptions: AdsOption[];
  sharedAds: string;
  onSharedAdsChange: (ads: string) => void;
  exporting: boolean;
  startUpHref: string;
  onRun: (bridge: Bridge) => void;
  onRunShared: () => void;
  onExport: () => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [open]);

  return (
    <div className="runner-menu" ref={ref}>
      <button
        className="button primary"
        disabled={count === 0 || exporting}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        title="Chọn cách chạy các test case đã tích"
      >
        <Icon name="activity" size={14} />
        {exporting ? "Đang đóng gói .xosc…" : `Simulator Runner${count > 0 ? ` (${count})` : ""}`}
        <Icon name="chevronDown" size={14} />
      </button>
      {open && runtime && (
        <div className="card-menu-list" role="menu">
          <SharedRunnerItems
            runtime={runtime}
            count={count}
            adsOptions={sharedAdsOptions}
            ads={sharedAds}
            onAdsChange={onSharedAdsChange}
            onRun={() => { setOpen(false); onRunShared(); }}
          />
          <div className="card-menu-sep" />
          <button type="button" role="menuitem" className="card-menu-item" onClick={() => { setOpen(false); onExport(); }}>
            <Icon name="file" size={14} />Tải ZIP toàn bộ .xosc ({count})
          </button>
        </div>
      )}
      {open && !runtime && (
        <div className="card-menu-list" role="menu">
          <AdsPicker options={adsOptions} value={ads} onChange={onAdsChange} placeholder />
          <div className="card-menu-label">Chạy với Scenario Forge Bridge</div>
          {bridges.length ? (
            bridges.map((bridge) => (
              <button
                key={bridge.connection_uid}
                type="button"
                role="menuitem"
                className="card-menu-item"
                disabled={!bridge.online || !ads}
                title={!bridge.online ? "Bridge đang offline" : !ads ? "Chọn ADS ở trên trước" : `Chạy ${count} test case trên ${bridge.name} (${bridge.connection_uid})`}
                onClick={() => { setOpen(false); onRun(bridge); }}
              >
                <Icon name="activity" size={14} />
                {bridge.name}
                <span className="case-key">{!bridge.online ? "Offline" : bridge.carla_reachable ? "CARLA sẵn sàng" : "Chưa thấy CARLA"}</span>
              </button>
            ))
          ) : (
            <Link className="card-menu-item" role="menuitem" href={startUpHref}>
              <Icon name="plus" size={14} />Chưa có Bridge – kết nối ở Start up
            </Link>
          )}
          <div className="card-menu-sep" />
          <button type="button" role="menuitem" className="card-menu-item" onClick={() => { setOpen(false); onExport(); }}>
            <Icon name="file" size={14} />Tải ZIP toàn bộ .xosc ({count})
          </button>
        </div>
      )}
    </div>
  );
}

/** "ADS lái xe ego" select of the runner menu; `placeholder`: nothing preselected, the user must pick. */
function AdsPicker({ options, value, onChange, placeholder = false }: {
  options: AdsOption[]; value: string; onChange: (ads: string) => void; placeholder?: boolean;
}) {
  return (
    <>
      <div className="card-menu-label">ADS lái xe ego</div>
      <div className="runner-ads">
        <select
          aria-label="ADS lái xe ego"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          title={options.find((option) => option.id === value)?.description ?? "Chọn ADS trước khi chạy"}
        >
          {placeholder && <option value="">— Chọn ADS —</option>}
          {options.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
        </select>
      </div>
    </>
  );
}

/** SHARED part of the runner menu: the shared machine's status and queue, its ADS, and the one run button. */
function SharedRunnerItems({ runtime, count, adsOptions, ads, onAdsChange, onRun }: {
  runtime: ProjectRuntime; count: number; adsOptions: AdsOption[]; ads: string; onAdsChange: (ads: string) => void; onRun: () => void;
}) {
  const shared = runtime.shared;
  const status = sharedStatus(runtime);
  const tooMany = count > shared.max_cases_per_run;
  return (
    <>
      <div className="card-menu-label">{shared.name}</div>
      <div className="runner-shared">
        <span className={`pill carla-pill-${status.tone}`} title={status.detail}>{status.label}</span>
        <div className="case-key">Hàng đợi: {shared.queue_length} phiên</div>
        <div className={tooMany ? "runner-shared-warn" : "case-key"}>
          {tooMany ? `Đang chọn ${count} test case, vượt giới hạn ${shared.max_cases_per_run} test case mỗi phiên.` : `Tối đa ${shared.max_cases_per_run} test case mỗi phiên.`}
        </div>
      </div>
      {adsOptions.length > 0 && <AdsPicker options={adsOptions} value={ads} onChange={onAdsChange} />}
      <button
        type="button"
        role="menuitem"
        className="card-menu-item runner-shared-run"
        disabled={!shared.available || tooMany || count === 0}
        title={!shared.available ? "Hệ thống chưa có máy CARLA mặc định" : tooMany ? `Bỏ bớt test case (tối đa ${shared.max_cases_per_run})` : `Chạy ${count} test case trên ${shared.name}`}
        onClick={onRun}
      >
        <Icon name="activity" size={14} />Chạy trên máy mặc định
      </button>
    </>
  );
}
