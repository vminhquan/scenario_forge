"use client";

import { useCallback, useEffect, useSyncExternalStore } from "react";

import { api, ApiError, LlmSettings } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";

/**
 * Cài đặt AI của người dùng đang đăng nhập (docs/03-backend.md). Tải một lần mỗi phiên đăng nhập.
 * Mọi component (chấm trên navbar, dialog, màn hình sinh kịch bản) dùng chung qua cache cấp module có subscriber.
 */

type LlmState = {
  /** Người dùng sở hữu cài đặt trong cache. Đăng nhập tài khoản khác thì tải lại. */
  userId: number | null;
  settings: LlmSettings | null;
  loading: boolean;
  error: string;
  /** Dialog Cài đặt AI đang mở. Shell chỉ render dialog này một lần. */
  dialogOpen: boolean;
};

let state: LlmState = { userId: null, settings: null, loading: false, error: "", dialogOpen: false };
const listeners = new Set<() => void>();
let inflight: Promise<void> | null = null;

function setState(patch: Partial<LlmState>) {
  state = { ...state, ...patch };
  listeners.forEach((listener) => listener());
}
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
const snapshot = () => state;

function load(token: string, userId: number): Promise<void> {
  if (state.userId !== userId) {
    inflight = null;
    setState({ userId, settings: null, error: "" });
  }
  if (inflight) return inflight;
  setState({ loading: true });
  const request = api.getLlmSettings(token)
    .then((settings) => { if (state.userId === userId) setState({ settings, error: "", loading: false }); })
    .catch((reason) => {
      if (state.userId === userId) setState({ loading: false, error: reason instanceof ApiError ? reason.message : "Không tải được Cài đặt AI." });
    })
    .finally(() => { if (inflight === request) inflight = null; });
  inflight = request;
  return request;
}

/** Lưu response mới. PUT / DELETE trả về cùng dạng với GET. */
export function setLlmSettings(settings: LlmSettings) {
  setState({ settings, error: "" });
}

/** Mở dialog Cài đặt AI từ bất kỳ đâu, ví dụ màn hình sinh kịch bản bị chặn vì thiếu key. */
export function openLlmSettings() {
  setState({ dialogOpen: true });
}
export function closeLlmSettings() {
  setState({ dialogOpen: false });
}

/** Không thể sinh kịch bản: hệ thống không cấp key và người dùng chưa lưu key nào. */
export const llmKeyMissing = (settings: LlmSettings | null) => Boolean(settings?.required && !settings.configured);

/** Trả về "gpt-4.1-mini · key của bạn" / "· key hệ thống". Trả về null khi không thể sinh kịch bản. */
export function effectiveModelText(settings: LlmSettings | null) {
  if (!settings?.source || !settings.effective_model) return null;
  const quota = settings.source === "system" && settings.guest_quota_left != null ? ` · còn ${settings.guest_quota_left} lượt dùng thử` : "";
  return `${settings.effective_model} · ${settings.source === "user" ? "key của bạn" : "key hệ thống"}${quota}`;
}

export function useLlmSettings() {
  const { session } = useSession();
  const token = session?.access_token;
  const userId = session?.user.id ?? null;
  const current = useSyncExternalStore(subscribe, snapshot, snapshot);

  // Chỉ tải một lần cho mỗi người dùng đăng nhập. Access token được làm mới thì không tải lại.
  const hasToken = Boolean(token);
  useEffect(() => {
    if (!hasToken || userId === null || !token) return;
    if (state.userId === userId && (state.settings || inflight || state.error)) return;
    void load(token, userId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasToken, userId]);

  const reload = useCallback(async () => {
    if (!token || userId === null) return;
    inflight = null;
    await load(token, userId);
  }, [token, userId]);

  const mine = current.userId === userId;
  return {
    settings: mine ? current.settings : null,
    loading: mine ? current.loading : hasToken,
    error: mine ? current.error : "",
    dialogOpen: current.dialogOpen,
    /** True khi cài đặt cho biết người dùng phải thêm key trước khi sinh kịch bản. */
    keyMissing: llmKeyMissing(mine ? current.settings : null),
    reload,
  };
}
