"use client";

import Link from "next/link";
import { ReactNode, useCallback, useEffect, useState } from "react";

import { API_BASE, api, ProjectRuntime, RuntimeMode, RuntimeSwitchPreview, ServerImpact } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { ErrorNotice, formatDate, Loading } from "@/shared/ui/components";
import { toast } from "@/shared/ui/toast";
import { useProjectPath } from "@/shared/ui/project-path";
import { Icon } from "@/shared/ui/icons";
import { useConfirm } from "@/shared/ui/modal";

import { Bridge, bridgeStatus, isPairExpired, PendingPair, useBridges } from "./bridge-store";
import { SHARED_ADS, sharedStatus, useRuntime } from "./runtime-store";

/* /start-up — first step of a project: pick where test cases run (the shared default CARLA machine, or the user's own
 * CARLA through Scenario Forge Bridge). The two modes exclude each other (docs/07-bridge-va-chay-kich-ban.md). */
export function StartUpScreen() {
  const p = useProjectPath();
  const { session } = useSession();
  const project = session?.active_project;
  const runtime = useRuntime(project?.id);
  const bridges = useBridges(project?.id);
  const { confirm, dialog } = useConfirm();
  const [os, setOs] = useState<GuideOs>("ubuntu");
  // A project uses one CARLA server; the newest connection is it (older ones only exist until the list reloads).
  const server = bridges.bridges.length ? bridges.bridges[bridges.bridges.length - 1] : null;
  const impact = useServerImpact(server ? `${server.connection_uid}:${server.synced_maps.join(",")}` : "");

  if (!session || !project) return <Loading text="Hãy chọn một Project…" />;
  const mode = runtime.mode;
  const sharedActive = mode === "SHARED";
  // Projects that never chose a mode but already paired a Bridge are treated as OWN (as the Backend does).
  const ownActive = mode === "OWN" || (mode === null && server !== null);
  const status = bridgeStatus(bridges.loaded ? bridges.bridges : null, runtime.runtime);

  /** Switch mode: preview what gets cancelled / disconnected, confirm when anything does, then PUT. */
  async function chooseMode(next: RuntimeMode) {
    const preview = await runtime.preview(next);
    if (!preview) return;
    if (preview.cancel_runs > 0 || preview.revoke_connection) {
      const ok = await confirm({
        title: next === "SHARED" ? "Chuyển sang máy CARLA mặc định?" : "Chuyển sang CARLA của bạn?",
        confirmLabel: "Chuyển chế độ",
        message: <SwitchWarning preview={preview} server={server} />,
      });
      if (!ok) return;
    }
    const cancelled = await runtime.switchTo(next);
    if (cancelled === null) return;
    if (next === "SHARED") {
      void bridges.cancelPair();
      void bridges.reload(); // the Backend revoked the project's Bridge connection
    }
    toast(`Đã chuyển sang ${next === "SHARED" ? "máy CARLA mặc định" : "CARLA của bạn"}.${cancelled.length ? ` Đã huỷ ${cancelled.length} phiên chạy của chế độ cũ.` : ""}`);
  }

  /** Changing the CARLA server: the existing test cases were generated against the current server's data. */
  async function changeServer() {
    if (!server) { void bridges.requestPair(); return; }
    const latest = await impact.reload();
    const ok = await confirm({
      title: "Đổi CARLA server?",
      confirmLabel: "Tiếp tục, tạo mã kết nối",
      message: <ChangeServerWarning server={server} impact={latest} />,
    });
    if (ok) void bridges.requestPair();
  }
  async function disconnect() {
    if (!server) return;
    const latest = await impact.reload();
    const ok = await confirm({
      title: "Ngắt CARLA server?",
      confirmLabel: "Ngắt kết nối",
      message: (
        <>
          <p>Ngắt <strong>{server.name}</strong> ({server.connection_uid}) khỏi Project {project?.name}. Máy này vẫn giữ kết nối với các Project khác.</p>
          <p>Khi chưa có CARLA server, Project không chạy được Simulator Runner{latest?.test_case_count ? ` cho ${latest.test_case_count} test case hiện có` : ""}.</p>
        </>
      ),
    });
    if (ok) void bridges.remove(server.connection_uid);
  }

  return (
    <main className="main">
      <section className="heading">
        <div>
          <p className="eyebrow">Bắt đầu</p>
          <h1>Start up</h1>
        </div>
        <div className="heading-actions">
          <span className={`pill carla-pill-${status.tone}`} title={status.detail}>{status.label}</span>
        </div>
      </section>
      {runtime.error && <ErrorNotice>{runtime.error}</ErrorNotice>}

      <section className="startup-choices">
        <SharedMachineCard
          runtime={runtime.runtime}
          active={sharedActive}
          busy={runtime.switching}
          createHref={p("/test-case-builder/create")}
          onChoose={() => void chooseMode("SHARED")}
        />

        <article className={`panel startup-choice ${ownActive ? "selected" : ""}`}>
          <div className="startup-choice-head">
            <span className="startup-choice-icon"><Icon name="refresh" /></span>
            <div>
              <div className="panel-title">CARLA của bạn</div>
              {ownActive
                ? server ? <span className="pill carla-pill-ready">Đang dùng · {server.name}</span> : <span className="pill carla-pill-ready">Đang dùng · chưa kết nối</span>
                : <span className="pill">{sharedActive ? "Không dùng" : "Chưa chọn"}</span>}
            </div>
          </div>

          {sharedActive || !ownActive ? (
            <>
              <ul className="startup-list">
                <li>Đúng map, đúng phiên bản CARLA, tự chọn ADS lái xe ego</li>
                <li>Chỉ cần cài Scenario Forge Bridge, không phải mở cổng mạng</li>
              </ul>
              {sharedActive && (
                <div className="inline-note">
                  Chuyển sang CARLA của bạn sẽ huỷ các phiên chạy đang chờ trên máy mặc định. Test case và phiên chạy chỉ hiện dữ liệu của chế độ đang bật.
                </div>
              )}
              <div className="card-actions">
                <button className={`button ${sharedActive ? "" : "primary"}`} type="button" disabled={!runtime.loaded || runtime.switching} onClick={() => void chooseMode("OWN")}>
                  <Icon name="plus" size={14} />Dùng CARLA của bạn
                </button>
              </div>
            </>
          ) : (
            <>
              {bridges.error && <ErrorNotice>{bridges.error}</ErrorNotice>}
              {!bridges.loaded ? <Loading text="Đang tải Bridge…" /> : (
                <OwnCarlaSetup
                  os={os}
                  onOs={setOs}
                  server={server}
                  pending={bridges.pending}
                  live={bridges.live}
                  impact={impact.data}
                  createHref={p("/test-case-builder/create")}
                  onPair={() => void changeServer()}
                  onRegenerate={() => void bridges.requestPair()}
                  onCancelPair={() => void bridges.cancelPair()}
                  onDisconnect={() => void disconnect()}
                  onSync={(uid) => void bridges.sync(uid)}
                />
              )}
            </>
          )}
        </article>
      </section>
      {ownActive && bridges.loaded && <DailyCommands os={os} />}
      {dialog}
    </main>
  );
}

/** Card of the system's shared CARLA machine: status, queue, synced maps, and the button that turns SHARED on. */
function SharedMachineCard({ runtime, active, busy, createHref, onChoose }: {
  runtime: ProjectRuntime | null;
  active: boolean;
  busy: boolean;
  createHref: string;
  onChoose: () => void;
}) {
  const shared = runtime?.shared ?? null;
  const status = sharedStatus(runtime);
  return (
    <article className={`panel startup-choice ${active ? "selected" : ""}`}>
      <div className="startup-choice-head">
        <span className="startup-choice-icon"><Icon name="layers" /></span>
        <div>
          <div className="panel-title">Máy CARLA mặc định</div>
          {active ? <span className="pill carla-pill-ready">Đang dùng</span> : <span className="pill">Không dùng</span>}
        </div>
      </div>
      <ul className="startup-list">
        <li>Không cần cài Bridge hay đồng bộ: map đã có sẵn</li>
        <li>ADS lái xe ego mặc định <strong>{SHARED_ADS}</strong>; các Project dùng chung một hàng đợi</li>
      </ul>
      {shared === null ? <Loading text="Đang tải trạng thái máy mặc định…" /> : (
        <>
          <div className="cs-checks">
            <span className={status.tone === "ready" ? "ok" : "wait"}>{status.label}</span>
            {shared.available && (
              <span className={shared.online && shared.carla_reachable ? "ok" : "wait"}>
                {!shared.online ? "Bridge offline" : shared.carla_reachable ? "CARLA đang chạy" : "CARLA chưa phản hồi"}
              </span>
            )}
            <span className="neutral">Hàng đợi {shared.queue_length} phiên</span>
          </div>
          <div className="shared-stats">
            <div><strong>{shared.max_cases_per_run}</strong><span>test case mỗi phiên</span></div>
            <div><strong>{shared.runs_per_user_per_hour}</strong><span>phiên mỗi người mỗi giờ</span></div>
            <div><strong>{shared.maps.length}</strong><span>map có sẵn</span></div>
          </div>
          {shared.maps.length > 0 ? (
            <div className="shared-maps">
              <div className="case-key">
                {shared.maps.length} map · CARLA {[...new Set(shared.maps.map((item) => item.carla_version))].join(", ")}
              </div>
              <div>{shared.maps.map((item) => <span key={item.snapshot_id} className="tag">{item.map_name}</span>)}</div>
            </div>
          ) : (
            <div className="inline-note">{shared.available ? "Máy mặc định chưa đồng bộ map nào." : "Hệ thống chưa đăng ký máy CARLA mặc định."}</div>
          )}
        </>
      )}
      <div className="shared-quick">
        <div className="case-key">Bắt đầu nhanh</div>
        <ol>
          <li className={active ? "done" : ""}><span>{active ? "✓" : 1}</span>{active ? "Đã bật máy mặc định" : "Bấm “Dùng máy mặc định”"}</li>
          <li><span>2</span>Mô tả tình huống ở Test Case Builder</li>
          <li><span>3</span>Chạy ở Test Suite, xem kết quả ở Simulator Runner</li>
        </ol>
      </div>
      <div className="card-actions">
        {active ? (
          <Link className="button primary" href={createHref}><Icon name="plus" size={14} />Tạo kịch bản</Link>
        ) : (
          <button className="button primary" type="button" disabled={!shared?.available || busy} onClick={onChoose}>
            {busy ? "Đang chuyển…" : "Dùng máy mặc định"}
          </button>
        )}
      </div>
    </article>
  );
}

/** Body of the mode switch confirmation: runs that get cancelled, Bridge that gets disconnected. */
function SwitchWarning({ preview, server }: { preview: RuntimeSwitchPreview; server: Bridge | null }) {
  return (
    <>
      {preview.cancel_runs > 0 && (
        <div className="notice notice-warning">
          <strong>Có {preview.cancel_runs} phiên chạy đang chạy/chờ sẽ bị huỷ</strong>
          <div>{preview.cancel_jobs} test case chưa chạy xong sẽ chuyển sang “Đã huỷ (đổi chế độ)”. Kết quả đã có vẫn được giữ.</div>
        </div>
      )}
      {preview.revoke_connection && (
        <p>
          Bridge đang ghép với Project{server ? <> (<strong>{server.name}</strong>)</> : null} sẽ bị ngắt kết nối khi rời chế độ CARLA của bạn.
          Muốn dùng lại phải ghép nối bằng mã mới.
        </p>
      )}
      <p className="muted">Sau khi chuyển, danh sách bản đồ, test case, Test Suite và phiên chạy chỉ hiện dữ liệu của chế độ mới.</p>
    </>
  );
}

/** Test cases of the project against the connected CARLA server; `key` changes when the server or its synced maps do. */
function useServerImpact(key: string) {
  const { session } = useSession();
  const token = session?.access_token;
  const [data, setData] = useState<ServerImpact | null>(null);
  const reload = useCallback(async () => {
    if (!token) return null;
    try {
      const next = await api.getServerImpact(token);
      setData(next);
      return next;
    } catch {
      return null; // the warning still shows, without the per-map list
    }
  }, [token]);
  useEffect(() => {
    if (!token) return;
    let active = true;
    api.getServerImpact(token).then((next) => { if (active) setData(next); }).catch(() => undefined);
    return () => { active = false; };
  }, [token, key]);
  return { data, reload };
}

function mapList(items: ServerImpact["maps"]) {
  return items.map((item) => `${item.map_code} (${item.count})`).join(", ");
}

/** Body of the "Đổi CARLA server?" confirmation. */
function ChangeServerWarning({ server, impact }: { server: Bridge; impact: ServerImpact | null }) {
  const versions = [...new Set(impact?.maps.flatMap((item) => item.carla_versions) ?? [])];
  return (
    <>
      <p>
        Project đang dùng CARLA server <strong>{server.name}</strong> ({server.hostname || server.connection_uid}). Mỗi Project chỉ kết nối một CARLA server:
        khi Bridge mới nhập mã, server hiện tại sẽ bị ngắt khỏi Project này (vẫn giữ kết nối với các Project khác).
      </p>
      {impact && impact.test_case_count > 0 ? (
        <div className="notice notice-warning">
          <strong>{impact.test_case_count} test case hiện có có thể không hoạt động với CARLA server mới.</strong>
          <div>
            Chúng được sinh từ dữ liệu của server cũ: bản đồ {mapList(impact.maps)}{versions.length ? `, CARLA ${versions.join(", ")}` : ""}.
            Nếu server mới thiếu bản đồ, khác phiên bản CARLA hoặc thiếu blueprint xe, Simulator Runner có thể chạy lỗi.
          </div>
        </div>
      ) : (
        <p className="muted">Project chưa có test case nào; đổi server không ảnh hưởng dữ liệu hiện có.</p>
      )}
      <p className="muted">Sau khi kết nối, hãy bấm “Đồng bộ dữ liệu CARLA” để Test Case Builder dùng bản đồ của server mới. Dữ liệu đã đồng bộ từ server cũ sẽ không còn được dùng để tạo test case.</p>
    </>
  );
}

/** After a server is connected and synced: which existing test cases are on maps or CARLA versions it lacks. */
function ServerCompatibility({ impact }: { impact: ServerImpact | null }) {
  if (!impact || impact.test_case_count === 0 || !impact.server_maps.length) return null;
  const missing = impact.maps.filter((item) => item.on_server === false);
  const otherVersion = impact.maps.filter((item) => item.on_server && item.carla_versions.some((version) => !impact.server_carla_versions.includes(version)));
  if (!missing.length && !otherVersion.length) return null;
  const count = (items: ServerImpact["maps"]) => items.reduce((total, item) => total + item.count, 0);
  const lines: ReactNode[] = [];
  if (missing.length) lines.push(<div key="maps">{count(missing)} test case trên bản đồ server này chưa có: {mapList(missing)}.</div>);
  if (otherVersion.length) {
    lines.push(<div key="versions">{count(otherVersion)} test case sinh từ phiên bản CARLA khác ({mapList(otherVersion)}); server này có CARLA {impact.server_carla_versions.join(", ")}.</div>);
  }
  return (
    <div className="notice notice-warning">
      <strong>Một số test case có thể không hoạt động với CARLA server này</strong>
      {lines}
    </div>
  );
}

/** 6-digit OTP the user types into Scenario Forge Bridge (`pair <code>`); turns into the success state when it is redeemed. */
function BridgeOtp({ pending, live, replacing, onRegenerate, onClose }: {
  pending: PendingPair;
  live: boolean;
  /** Server the new Bridge will replace (null when the project has none, or it re-paired the same one). */
  replacing: Bridge | null;
  onRegenerate: () => void;
  onClose: () => void;
}) {
  const [now, setNow] = useState(() => Date.now());
  const expired = !pending.paired && isPairExpired(pending, now);

  useEffect(() => {
    if (expired || pending.paired) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [expired, pending.paired]);

  if (pending.paired) {
    return (
      <div className="bridge-pair bridge-otp bridge-otp-success">
        <strong className="bridge-success-title"><Icon name="check" size={16} />Kết nối thành công</strong>
        <div>
          {pending.paired.name} · {pending.paired.hostname} · {pending.paired.os}
        </div>
        <div className="case-key">Mã kết nối <code className="session-code">{pending.paired.connection_uid}</code> (trùng với mã Bridge hiển thị)</div>
        <div className="field-help">Đây là CARLA server của Project. Tiếp theo: mở CARLA (bước 3) rồi đồng bộ dữ liệu (bước 4).</div>
        <div className="card-actions"><button className="button primary" type="button" onClick={onClose}>Tiếp tục</button></div>
      </div>
    );
  }

  const left = expired ? 0 : Math.max(0, Math.ceil((Date.parse(pending.expires_at) - now) / 1000));
  const countdown = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  const command = `scenario-forge-bridge pair ${pending.code} --server ${bridgeServerUrl()}`;

  return (
    <div className="bridge-pair bridge-otp">
      {replacing && (
        <div className="inline-note">Nhập mã trên máy khác sẽ thay thế CARLA server hiện tại ({replacing.name}). Nhập trên chính máy đó thì chỉ ghép lại.</div>
      )}
      <div className="otp-row">
        <div className={`otp-digits ${expired ? "expired" : ""}`} aria-label={`Mã kết nối ${pending.code.split("").join(" ")}`}>
          {pending.code.split("").map((digit, index) => <span key={index} className="otp-digit">{digit}</span>)}
        </div>
        <div className={expired ? "otp-expiry expired" : "otp-expiry"}>
          {expired ? "Mã đã hết hạn" : <>Còn <strong>{countdown}</strong> · dùng một lần</>}
        </div>
      </div>
      {!expired && (
        <>
          <CommandLine command={command} />
          <div className="otp-wait">
            <span className="spinner" />
            {live ? "Đang chờ Bridge nhập mã… Trang tự báo khi kết nối thành công." : "Đang kết nối kênh thông báo… (nếu lâu, hãy tải lại trang)"}
          </div>
        </>
      )}
      <div className="card-actions">
        <button className={`button ${expired ? "primary" : ""}`} type="button" onClick={onRegenerate}><Icon name="refresh" size={14} />Tạo mã mới</button>
        <button className="button" type="button" onClick={onClose}>Hủy</button>
      </div>
    </div>
  );
}

/** API address the Bridge on the CARLA machine dials; without --server it falls back to localhost:8000. */
function bridgeServerUrl(): string {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return API_BASE.startsWith("http") ? API_BASE : `${origin}${API_BASE}`;
}

type GuideOs = "ubuntu" | "windows";

// The installers live in frontend/public/bridge/: uv, the Bridge CLI, then `cs-runner`, which asks the CARLA version.
// SF_SITE: the scripts fetch the wheel from this site, not from their built-in default (the production site).
function installCommand(os: GuideOs, origin: string): string {
  return os === "ubuntu"
    ? `curl -LsSf ${origin}/bridge/install.sh | SF_SITE=${origin} sh`
    : `$env:SF_SITE = "${origin}"; irm ${origin}/bridge/install.ps1 | iex`;
}

// CARLA with a window, so the camera can follow the ego during a run (DX11 on Windows: DX12 fails on shader compilation).
function carlaCommand(os: GuideOs): string {
  return os === "ubuntu" ? "./CarlaUE4.sh" : "CarlaUE4.exe -dx11";
}

function dailyCommands(os: GuideOs, origin: string): { command: string; hint: string }[] {
  const runs = os === "ubuntu" ? "~/.config/scenario-forge-bridge/runs" : String.raw`$env:LOCALAPPDATA\ScenarioForge\scenario-forge-bridge\runs`;
  return [
    { command: "scenario-forge-bridge run", hint: "Bật lại Bridge (Online) sau khi tắt máy hoặc đóng cửa sổ" },
    { command: "scenario-forge-bridge status", hint: "Project đã ghép, trạng thái CARLA và môi trường chạy test" },
    { command: "scenario-forge-bridge cs-runner", hint: "Chọn lại phiên bản CARLA (khi đổi hoặc nâng cấp CARLA)" },
    { command: "scenario-forge-bridge sync", hint: "Đồng bộ dữ liệu mọi map (giống nút “Đồng bộ dữ liệu CARLA”)" },
    { command: installCommand(os, origin), hint: "Cập nhật Bridge lên bản mới (chạy lại lệnh cài)" },
    {
      command: os === "ubuntu" ? `ls -lt ${runs}/*/` : `Get-ChildItem "${runs}" -Recurse -Filter runner.log | Sort-Object LastWriteTime -Descending | Select-Object -First 5 FullName`,
      hint: "Log từng test case: runner.log (ScenarioRunner), camera.log và báo cáo JSON",
    },
  ];
}

type StepState = "done" | "active" | "todo";
type SetupStepItem = { title: string; short: string; state: StepState; summary: ReactNode; body: ReactNode };

/** OWN mode as a wizard: a 4-step bar and the body of one step at a time, so the card keeps the height of its neighbour.
 * Each step's state is derived from the server (paired, Bridge online + CARLA running, maps synced). */
function OwnCarlaSetup({ os, onOs, server, pending, live, impact, createHref, onPair, onRegenerate, onCancelPair, onDisconnect, onSync }: {
  os: GuideOs;
  onOs: (os: GuideOs) => void;
  server: Bridge | null;
  pending: PendingPair | null;
  live: boolean;
  impact: ServerImpact | null;
  createHref: string;
  onPair: () => void;
  onRegenerate: () => void;
  onCancelPair: () => void;
  onDisconnect: () => void;
  onSync: (connectionUid: string) => void;
}) {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const paired = server !== null;
  const running = paired && server.online && server.carla_reachable === true;
  const synced = paired && server.synced_maps.length > 0;
  const syncing = paired && server.sync !== null && !server.sync.finished;
  const ready = running && synced;
  // A new pairing code reopens step 2 even when a server exists.
  const pairing = pending !== null;
  const state = (done: boolean, previousDone: boolean): StepState => (done ? "done" : previousDone ? "active" : "todo");

  const steps: SetupStepItem[] = [
    {
      title: "Cài Bridge trên máy có CARLA",
      short: "Cài Bridge",
      state: paired ? "done" : "active",
      summary: <>Đã cài Bridge {server?.bridge_version || ""} trên <strong>{server?.hostname || server?.name}</strong>.</>,
      body: (
        <>
          <CommandLine command={installCommand(os, origin)} />
          <p className="cs-step-hint">
            Chạy trong {os === "ubuntu" ? "terminal" : "PowerShell"} trên máy có CARLA, chỉ một lần. Cần {os === "ubuntu" ? <code>git</code> : <code>winget install Git.Git</code>}.
            Trình cài sẽ hỏi phiên bản CARLA.
          </p>
        </>
      ),
    },
    {
      title: "Ghép máy với Project bằng mã 6 số",
      short: "Ghép nối",
      state: pairing ? "active" : state(paired, true),
      summary: (
        <div className="cs-server">
          <div>
            <strong>{server?.name}</strong>
            <span className={`pill ${server?.online ? "carla-pill-ready" : "carla-pill-pending"}`}>{server?.online ? "Online" : "Offline"}</span>
          </div>
          <div className="case-key">
            {server?.connection_uid} · {server?.os || "—"} · ghép {formatDate(server?.paired_at ?? null)}{server?.paired_by_name ? ` bởi ${server.paired_by_name}` : ""}
          </div>
          <div className="cs-server-actions">
            <button className="link-button" type="button" onClick={onPair}>Đổi CARLA server</button>
            <button className="link-button danger" type="button" onClick={onDisconnect}>Ngắt kết nối</button>
          </div>
        </div>
      ),
      body: pending ? (
        <BridgeOtp
          pending={pending}
          live={live}
          replacing={server && server.connection_uid !== pending.paired?.connection_uid ? server : null}
          onRegenerate={onRegenerate}
          onClose={onCancelPair}
        />
      ) : (
        <>
          <p className="cs-step-hint">Tạo mã rồi chạy lệnh ghép nối hiện ra trên máy đã cài Bridge. Mã dùng được một lần.</p>
          <div className="card-actions">
            <button className="button primary" type="button" onClick={onPair}><Icon name="plus" size={14} />Tạo mã kết nối</button>
          </div>
        </>
      ),
    },
    {
      title: "Mở CARLA và giữ Bridge chạy",
      short: "Mở CARLA",
      state: state(running, paired && !pairing),
      summary: <>CARLA {server?.carla_host ?? "127.0.0.1"}:{server?.carla_port ?? 2000} đang chạy, Bridge online.</>,
      body: (
        <>
          {paired && (
            <div className="cs-checks">
              <span className={server.online ? "ok" : "wait"}>{server.online ? "Bridge online" : "Bridge offline"}</span>
              <span className={server.carla_reachable ? "ok" : "wait"}>
                {server.carla_reachable === null ? "CARLA chưa kiểm tra" : server.carla_reachable ? "CARLA đang chạy" : "Chưa thấy CARLA"}
              </span>
            </div>
          )}
          <CommandLine command={carlaCommand(os)} />
          <p className="cs-step-hint">Mở CARLA có cửa sổ để camera bám xe ego. Bridge offline? Chạy <code>scenario-forge-bridge run</code> và để cửa sổ đó mở.</p>
        </>
      ),
    },
    {
      title: "Đồng bộ dữ liệu CARLA",
      short: "Đồng bộ",
      state: syncing ? "active" : state(synced, running && !pairing),
      summary: (
        <>
          {server?.synced_maps.length} map đã đồng bộ{server?.last_synced_at ? ` · ${formatDate(server.last_synced_at)}` : ""}
          {" · "}
          <button className="link-button" type="button" disabled={!running} onClick={() => server && onSync(server.connection_uid)}>Đồng bộ lại</button>
          {server && <BridgeSyncStatus bridge={server} resultOnly />}
        </>
      ),
      body: paired ? (
        <>
          <p className="cs-step-hint">Bridge mở lần lượt từng map để lấy làn đường, xe và thời tiết; đừng chạy mô phỏng khác lúc này.</p>
          <div className="card-actions">
            <button
              className="button primary"
              disabled={!server.online || !server.carla_reachable || syncing}
              title={!server.online ? "Bridge đang offline" : !server.carla_reachable ? "Chưa thấy CARLA trên máy này" : "Đọc mọi map từ CARLA của máy này"}
              onClick={() => onSync(server.connection_uid)}
            >
              <Icon name="refresh" size={14} />Đồng bộ dữ liệu CARLA
            </button>
          </div>
          <BridgeSyncStatus bridge={server} />
        </>
      ) : (
        <p className="cs-step-hint">Làm sau khi đã ghép máy và mở CARLA.</p>
      ),
    },
  ];

  const current = steps.findIndex((step) => step.state === "active");
  const doneCount = steps.filter((step) => step.state === "done").length;
  // The step on screen: follows progress, but the user can open any step to read it.
  const [picked, setPicked] = useState<number | null>(null);
  const [followed, setFollowed] = useState(current);
  if (followed !== current) {
    setFollowed(current);
    setPicked(null);
  }
  const shown = picked ?? (current === -1 ? steps.length - 1 : current);
  const step = steps[shown];

  return (
    <div className="cs">
      <div className="cs-head">
        <div>
          <strong>Kết nối CARLA của bạn</strong>
          <div className="case-key">{doneCount}/4 bước đã xong</div>
        </div>
        <div className="os-switch" role="tablist" aria-label="Hệ điều hành của máy chạy CARLA">
          {(["ubuntu", "windows"] as const).map((item) => (
            <button key={item} type="button" role="tab" aria-selected={os === item} className={os === item ? "selected" : ""} onClick={() => onOs(item)}>
              {item === "ubuntu" ? "Ubuntu" : "Windows"}
            </button>
          ))}
        </div>
      </div>

      <ol className="cs-nav" aria-label="Các bước kết nối">
        {steps.map((item, index) => (
          <li key={item.short}>
            <button
              type="button"
              className={`cs-nav-item ${item.state} ${index === shown ? "shown" : ""}`}
              aria-current={index === shown ? "step" : undefined}
              onClick={() => setPicked(index)}
            >
              <span className="cs-step-marker" aria-hidden>{item.state === "done" ? <Icon name="tick" size={13} strokeWidth={2.2} /> : index + 1}</span>
              <span className="cs-nav-label">{item.short}</span>
              {item.state === "done" && <span className="sr-only"> (đã xong)</span>}
            </button>
          </li>
        ))}
      </ol>

      <div className="cs-panel">
        <div className="cs-panel-title">
          <span className="case-key">Bước {shown + 1}/4</span>
          <strong>{step.title}</strong>
        </div>
        {step.state === "done" ? <div className="cs-step-summary">{step.summary}</div> : step.body}
      </div>

      {ready && !pairing ? (
        <div className="cs-ready">
          <Icon name="check" size={18} />
          <div>
            <strong>Sẵn sàng</strong>
            <div>{server.synced_maps.length} map từ {server.name} dùng được trong Test Case Builder.</div>
          </div>
          <Link className="button primary" href={createHref}><Icon name="plus" size={14} />Tạo kịch bản</Link>
        </div>
      ) : (
        <div className="cs-pager">
          <button className="button" type="button" disabled={shown === 0} onClick={() => setPicked(shown - 1)}>
            <Icon name="arrowLeft" size={14} />Bước trước
          </button>
          <button className="button" type="button" disabled={shown === steps.length - 1} onClick={() => setPicked(shown + 1)}>
            Bước tiếp<Icon name="arrowRight" size={14} />
          </button>
        </div>
      )}

      <ServerCompatibility impact={impact} />
    </div>
  );
}

/** Commands for later visits, below both cards so opening it never stretches the other card. */
function DailyCommands({ os }: { os: GuideOs }) {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return (
    <details className="bridge-guide startup-daily">
      <summary><Icon name="file" size={14} />Lệnh thường dùng trên máy chạy CARLA ({os === "ubuntu" ? "Ubuntu" : "Windows"})</summary>
      <div className="bridge-guide-body startup-daily-body">
        {dailyCommands(os, origin).map((item) => (
          <div key={item.command} className="cs-daily">
            <CommandLine command={item.command} />
            <div className="field-help">{item.hint}</div>
          </div>
        ))}
        <div className="inline-note">
          Không cần cùng mạng: Bridge chỉ kết nối ra ngoài tới máy chủ. Báo “hết thời gian chờ” thì chạy lại lệnh sau ít giây.
        </div>
      </div>
    </details>
  );
}

function CommandLine({ command }: { command: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div className="command-line">
      <code>{command}</code>
      <button type="button" className="button command-copy" onClick={() => void copy()} aria-label={`Sao chép lệnh ${command}`}>
        {copied ? "Đã chép" : "Chép"}
      </button>
    </div>
  );
}

/** What the Bridge synced from its CARLA, and the progress of a sync in flight. */
function BridgeSyncStatus({ bridge, resultOnly = false }: { bridge: Bridge; resultOnly?: boolean }) {
  const sync = bridge.sync;
  const running = sync !== null && !sync.finished;
  if (resultOnly) {
    // Step 4 is collapsed once maps exist: still show failures of the last sync.
    return sync?.finished && sync.failed.length ? (
      <div className="bridge-sync-result warn">
        Lần đồng bộ gần nhất: {sync.synced.length} map thành công, {sync.failed.length} lỗi.
        {sync.failed.map((item, index) => <div key={index} className="case-key">✗ {item.map_name ?? "CARLA"}: {item.error}</div>)}
      </div>
    ) : null;
  }
  return (
    <div className="bridge-sync">
      {running && (
        <div className="bridge-sync-progress">
          <span className="spinner" />
          {sync.status === "requested" || !sync.total
            ? "Đã gửi yêu cầu, Bridge đang kết nối CARLA…"
            : `Đang đọc map ${sync.index}/${sync.total}: ${sync.map_name} (Bridge mở lần lượt từng map trong CARLA)`}
          {sync.total ? <progress max={sync.total} value={Math.max(0, (sync.index ?? 1) - (sync.status === "loading" ? 1 : 0))} /> : null}
        </div>
      )}
      {sync?.finished && (
        <div className={sync.failed.length ? "bridge-sync-result warn" : "bridge-sync-result"}>
          Lần đồng bộ gần nhất: {sync.synced.length} map thành công{sync.failed.length ? `, ${sync.failed.length} lỗi` : ""}.
          {sync.failed.map((item, index) => (
            <div key={index} className="case-key">✗ {item.map_name ?? "CARLA"}: {item.error}</div>
          ))}
        </div>
      )}
      {bridge.synced_maps.length > 0 ? (
        <div className="bridge-sync-maps">
          <span className="case-key">Đã đồng bộ {bridge.synced_maps.length} map{bridge.last_synced_at ? ` · dữ liệu mới nhất ${formatDate(bridge.last_synced_at)}` : ""}:</span>
          <div>{bridge.synced_maps.map((map) => <span key={map} className="tag">{map}</span>)}</div>
        </div>
      ) : (
        !running && <div className="case-key">Chưa đồng bộ dữ liệu CARLA. Mở CARLA trên máy này rồi bấm “Đồng bộ dữ liệu CARLA”.</div>
      )}
    </div>
  );
}
