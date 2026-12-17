"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, BridgeEvent, ProjectRuntime, RuntimeMode, RuntimeSwitchPreview } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";

import { useProjectEvents } from "./project-events";

/**
 * Runtime mode of the project (docs/07-bridge-va-chay-kich-ban.md): SHARED = the system's default CARLA machine, OWN = the
 * user's CARLA through a paired Bridge, null = not chosen yet (lists behave like OWN). Kept live from the project socket
 * (`runtime.changed`, `shared.status`).
 */

export const SHARED_ADS = "simple";

/** Catalog source the generation / builder requests send: the shared machine's DEFAULT snapshots, else the project's. */
export const catalogSourceFor = (mode: RuntimeMode | null | undefined): "DEFAULT" | "PROJECT" => (mode === "SHARED" ? "DEFAULT" : "PROJECT");

export function useRuntime(projectId: number | null | undefined) {
  const { session } = useSession();
  const token = session?.access_token;
  const tokenRef = useRef(token);
  useEffect(() => { tokenRef.current = token; }, [token]);

  const [runtime, setRuntime] = useState<ProjectRuntime | null>(null);
  const [error, setError] = useState("");
  const [switching, setSwitching] = useState(false);

  const reload = useCallback(async () => {
    const current = tokenRef.current;
    if (!current || !projectId) return;
    try {
      setRuntime(await api.getRuntime(current, projectId));
      setError("");
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Không tải được chế độ chạy của Project.");
    }
  }, [projectId]);

  // Only a new project or the first token reloads (refreshed access tokens do not).
  const hasToken = Boolean(token);
  useEffect(() => { if (hasToken) void reload(); }, [reload, hasToken]);

  const handle = useCallback((event: BridgeEvent) => {
    if (event.type === "runtime.changed") {
      setRuntime((previous) => (previous ? { ...previous, mode: event.mode } : previous));
      void reload(); // the shared machine's maps / queue come with the full GET
      return;
    }
    if (event.type === "shared.status") {
      setRuntime((previous) => previous && {
        ...previous,
        shared: { ...previous.shared, online: event.online, carla_reachable: event.carla_reachable, queue_length: event.queue_length },
      });
      return;
    }
    // Pairing a Bridge switches the project to OWN.
    if (event.type === "bridge.paired") void reload();
  }, [reload]);
  const live = useProjectEvents(projectId, handle, () => void reload());

  const preview = useCallback(async (mode: RuntimeMode): Promise<RuntimeSwitchPreview | null> => {
    const current = tokenRef.current;
    if (!current || !projectId) return null;
    try {
      return await api.previewRuntimeSwitch(current, projectId, mode);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Không kiểm tra được ảnh hưởng của việc đổi chế độ.");
      return null;
    }
  }, [projectId]);

  /** PUT the new mode; returns the ids of the runs the Backend cancelled (null on failure). */
  const switchTo = useCallback(async (mode: RuntimeMode): Promise<number[] | null> => {
    const current = tokenRef.current;
    if (!current || !projectId) return null;
    setSwitching(true);
    try {
      const next = await api.setRuntime(current, projectId, mode);
      setRuntime(next);
      setError("");
      return next.cancelled_runs ?? [];
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Không đổi được chế độ chạy.");
      return null;
    } finally {
      setSwitching(false);
    }
  }, [projectId]);

  return { runtime, mode: runtime?.mode ?? null, loaded: runtime !== null, error, live, switching, reload, preview, switchTo };
}

export type RuntimeState = ReturnType<typeof useRuntime>;

export type SharedStatus = { label: string; tone: "ready" | "demo" | "pending"; detail: string };

/** Status pill of the shared machine. */
export function sharedStatus(runtime: ProjectRuntime | null): SharedStatus {
  if (!runtime) return { label: "Đang kiểm tra…", tone: "pending", detail: "Đang tải trạng thái máy CARLA mặc định." };
  const shared = runtime.shared;
  const queue = shared.queue_length > 0 ? ` · ${shared.queue_length} phiên trong hàng đợi` : " · hàng đợi trống";
  if (!shared.available) return { label: "Chưa có máy mặc định", tone: "pending", detail: "Hệ thống chưa đăng ký máy CARLA mặc định." };
  if (!shared.online) return { label: "Máy mặc định offline", tone: "pending", detail: `Phiên chạy vẫn được xếp hàng và chạy khi máy online lại${queue}.` };
  if (!shared.carla_reachable) return { label: "Máy mặc định · CARLA chưa sẵn sàng", tone: "pending", detail: `Bridge online nhưng CARLA chưa phản hồi${queue}.` };
  return { label: "Máy mặc định sẵn sàng", tone: "ready", detail: `${shared.name} online, CARLA đang chạy${queue}.` };
}

/** Readable message for the Backend's run errors (rate limit, case of the other mode). */
export function runErrorText(reason: unknown, fallback: string): string {
  if (!(reason instanceof ApiError)) return fallback;
  if (reason.status === 429 || reason.code === "RATE_LIMITED") {
    return `Bạn đã tạo quá nhiều phiên chạy trên máy mặc định trong 1 giờ qua. Hãy thử lại sau. (${reason.message})`;
  }
  if (reason.code === "CASE_NOT_IN_RUNTIME_MODE") {
    return "Có test case không thuộc chế độ chạy hiện tại của Project (được tạo cho máy CARLA khác). Bỏ chọn các test case đó rồi thử lại.";
  }
  return reason.message || fallback;
}
