"use client";

import { useEffect, useRef, useState } from "react";

import { api, ApiError, AuthProviders, Session } from "@/lib/api";

/** Mã 6 chữ số trong email. Chỉ giữ chữ số để dán "123 456" vẫn được. */
export function CodeInput({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <input
      className="code-input"
      required
      autoFocus
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="\d{6}"
      maxLength={6}
      value={value}
      onChange={(event) => onChange(event.target.value.replace(/\D/g, "").slice(0, 6))}
      placeholder="••••••"
      aria-label="Mã gồm 6 chữ số"
    />
  );
}

/** Nút "Gửi lại mã" bị khoá trong thời gian chờ gửi lại của backend. */
export function ResendCode({ seconds, onResend }: { seconds: number; onResend: () => Promise<void> }) {
  const [left, setLeft] = useState(seconds);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (left <= 0) return;
    const timer = window.setTimeout(() => setLeft((value) => value - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [left]);
  return (
    <button
      type="button"
      className="text-button"
      disabled={left > 0 || busy}
      onClick={async () => {
        setBusy(true);
        try { await onResend(); setLeft(seconds); } finally { setBusy(false); }
      }}
    >
      {left > 0 ? `Gửi lại mã sau ${left}s` : busy ? "Đang gửi…" : "Gửi lại mã"}
    </button>
  );
}

type GoogleId = {
  initialize: (options: { client_id: string; callback: (response: { credential: string }) => void; ux_mode?: string }) => void;
  renderButton: (element: HTMLElement, options: Record<string, unknown>) => void;
};
declare global { interface Window { google?: { accounts: { id: GoogleId } } } }

const GIS_SRC = "https://accounts.google.com/gsi/client";
let gisLoading: Promise<void> | null = null;
function loadGoogleScript() {
  gisLoading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = GIS_SRC;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => { gisLoading = null; reject(new Error("Google script failed to load")); };
    document.head.appendChild(script);
  });
  return gisLoading;
}

/** Các cách đăng nhập mà backend hỗ trợ (Google, khách). Là null khi đang tải hoặc không gọi được backend. */
export function useAuthProviders() {
  const [providers, setProviders] = useState<AuthProviders | null>(null);
  useEffect(() => {
    api.authProviders().then(setProviders).catch(() => setProviders(null));
  }, []);
  return providers;
}

/** Nút "Sign in with Google" (Google Identity Services). Ẩn khi backend chưa có GOOGLE_CLIENT_ID.
 * `guestToken`: tài khoản khách đang đăng nhập trở thành tài khoản Google này và giữ sandbox của mình. */
export function GoogleButton({ text, clientId, guestToken, onSession, onError }: {
  text: "signin_with" | "signup_with"; clientId: string | null | undefined; guestToken?: string;
  onSession: (session: Session) => void; onError: (message: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // Giữ callback mới nhất mà không render lại nút của Google mỗi lần component cha render.
  const handlers = useRef({ onSession, onError, guestToken });
  useEffect(() => { handlers.current = { onSession, onError, guestToken }; });

  useEffect(() => {
    if (!clientId || !ref.current) return;
    let cancelled = false;
    loadGoogleScript().then(() => {
      const google = window.google?.accounts.id;
      if (cancelled || !google || !ref.current) return;
      google.initialize({
        client_id: clientId,
        callback: async ({ credential }) => {
          try {
            handlers.current.onSession(await api.googleLogin(credential, handlers.current.guestToken));
          } catch (reason) {
            handlers.current.onError(reason instanceof ApiError ? reason.message : "Không đăng nhập được bằng Google.");
          }
        },
      });
      google.renderButton(ref.current, { theme: "outline", size: "large", shape: "rectangular", text, locale: "vi", width: ref.current.clientWidth || 360 });
    }).catch(() => handlers.current.onError("Không tải được nút đăng nhập Google."));
    return () => { cancelled = true; };
  }, [clientId, text]);

  if (!clientId) return null;
  return (
    <>
      <div className="auth-divider"><span>hoặc</span></div>
      <div className="google-button" ref={ref} />
    </>
  );
}
