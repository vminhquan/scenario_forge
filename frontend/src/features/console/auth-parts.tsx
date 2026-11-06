"use client";

import { useEffect, useRef, useState } from "react";

import { api, ApiError, AuthProviders, Session } from "@/lib/api";

/** The 6-digit code from the email; keeps digits only so a pasted "123 456" works. */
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

/** "Gửi lại mã" disabled while the backend's resend cooldown runs. */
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

/** Sign-in options the backend offers (Google, guest); null while loading or unreachable. */
export function useAuthProviders() {
  const [providers, setProviders] = useState<AuthProviders | null>(null);
  useEffect(() => {
    api.authProviders().then(setProviders).catch(() => setProviders(null));
  }, []);
  return providers;
}

/** "Sign in with Google" (Google Identity Services); hidden while the backend has no GOOGLE_CLIENT_ID.
 * `guestToken`: the signed-in guest becomes this Google account and keeps its sandbox. */
export function GoogleButton({ text, clientId, guestToken, onSession, onError }: {
  text: "signin_with" | "signup_with"; clientId: string | null | undefined; guestToken?: string;
  onSession: (session: Session) => void; onError: (message: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // Latest callbacks without re-rendering Google's button on every parent render.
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
