"use client";

import { useCallback, useEffect, useSyncExternalStore } from "react";

import { api, ApiError, LlmSettings } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";

/**
 * Cài đặt AI of the signed-in user (docs/23-user-llm-key.md), loaded once per session and shared by every component
 * (navbar dot, dialog, generation screens) through a module-level cache with subscribers.
 */

type LlmState = {
  /** User the cached settings belong to (a different login reloads). */
  userId: number | null;
  settings: LlmSettings | null;
  loading: boolean;
  error: string;
  /** The Cài đặt AI dialog is open (rendered once by the shell). */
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

/** Store a fresh response (PUT / DELETE return the same shape as GET). */
export function setLlmSettings(settings: LlmSettings) {
  setState({ settings, error: "" });
}

/** Opens the Cài đặt AI dialog from anywhere (e.g. a generation screen blocked by a missing key). */
export function openLlmSettings() {
  setState({ dialogOpen: true });
}
export function closeLlmSettings() {
  setState({ dialogOpen: false });
}

/** Generation is impossible: the system supplies no key and the user saved none. */
export const llmKeyMissing = (settings: LlmSettings | null) => Boolean(settings?.required && !settings.configured);

/** "gpt-4.1-mini · key của bạn" / "· key hệ thống"; null when nothing can generate. */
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

  // Once per signed-in user; refreshed access tokens do not reload.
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
    /** True once the settings say the user must add a key before generating. */
    keyMissing: llmKeyMissing(mine ? current.settings : null),
    reload,
  };
}
