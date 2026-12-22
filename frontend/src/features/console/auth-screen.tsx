"use client";

import { projectPath } from "@/shared/ui/project-path";
import Link from "next/link";
import { FormEvent, ReactNode, useState } from "react";
import { useRouter } from "next/navigation";

import { api, ApiError, CodeSent, isGuest, Session } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { ErrorNotice } from "@/shared/ui/components";

import { CodeInput, GoogleButton, ResendCode, useAuthProviders } from "./auth-parts";

function errorText(reason: unknown, fallback: string) {
  return reason instanceof ApiError ? reason.message : fallback;
}

/** Khung trang dùng chung cho đăng nhập, đăng ký và đặt lại mật khẩu. */
function AuthFrame({ switchHref, switchLabel, children }: { switchHref: string; switchLabel: string; children: ReactNode }) {
  return (
    <main className="auth">
      <header className="auth-top">
        <Link className="brand" href="/landing-page">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="brand-lockup" src="/landing/logo-lockup.svg" alt="Scenario Forge" />
        </Link>
        <Link className="button" href={switchHref}>{switchLabel}</Link>
      </header>
      <div className="auth-body">{children}</div>
    </main>
  );
}

export function AuthScreen({ mode }: { mode: "login" | "register" }) {
  const { session, setSession } = useSession();
  const router = useRouter();
  const providers = useAuthProviders();
  // Đăng ký khi đang là khách: tài khoản khách trở thành tài khoản mới và giữ sandbox project.
  const guestToken = mode === "register" && isGuest(session?.user) ? session?.access_token : undefined;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  // Bước 2 của đăng ký: nhập mã đã gửi tới `email`.
  const [sent, setSent] = useState<CodeSent | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function enter(session: Session) {
    setSession(session);
    router.replace(session.active_project ? projectPath(session.active_project.id, "/dashboard") : "/projects");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "login") enter(await api.login(email, password));
      else if (!sent) { setSent(await api.register(email, password, displayName)); setCode(""); }
      else enter(await api.verifyRegistration(email, code, guestToken));
    } catch (reason) {
      setError(errorText(reason, "Không thể xác thực tài khoản."));
    } finally {
      setBusy(false);
    }
  }
  async function resend() {
    setError("");
    try { setSent(await api.register(email, password, displayName)); }
    catch (reason) { setError(errorText(reason, "Không gửi lại được mã.")); }
  }
  async function tryAsGuest() {
    setBusy(true);
    setError("");
    try { enter(await api.guestLogin()); }
    catch (reason) { setError(errorText(reason, "Không tạo được phiên dùng thử.")); }
    finally { setBusy(false); }
  }

  const isLogin = mode === "login";
  if (!isLogin && sent) {
    return (
      <AuthFrame switchHref="/login" switchLabel="Đăng nhập">
        <form className="auth-card" onSubmit={submit}>
          <div className="auth-kicker">Bước 2 / 2</div>
          <h1>Xác minh email</h1>
          <p>Mã gồm 6 chữ số đã được gửi tới <strong>{sent.email}</strong>. Mã có hiệu lực trong {Math.round(sent.expires_in_seconds / 60)} phút.</p>
          {error && <ErrorNotice>{error}</ErrorNotice>}
          <div className="form">
            <label className="field">Mã xác minh<CodeInput value={code} onChange={setCode} /></label>
            <button className="button primary wide" disabled={busy || code.length !== 6}>{busy ? "Đang xác minh…" : "Xác minh và tạo tài khoản"}</button>
          </div>
          <p className="auth-switch">
            Không nhận được mã? <ResendCode seconds={sent.resend_after_seconds} onResend={resend} />
            {" · "}
            <button type="button" className="text-button" onClick={() => { setSent(null); setError(""); }}>Đổi email</button>
          </p>
        </form>
      </AuthFrame>
    );
  }

  return (
    <AuthFrame switchHref={isLogin ? "/register" : "/login"} switchLabel={isLogin ? "Đăng ký" : "Đăng nhập"}>
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-kicker">{isLogin ? "Quản lý & kiểm duyệt kịch bản" : "Bước 1 / 2"}</div>
        <h1>{isLogin ? "Đăng nhập Scenario Forge" : "Tạo tài khoản"}</h1>
        {guestToken && <p>Bạn đang dùng thử. Đăng ký bằng email mới để giữ lại Project và test case đã tạo.</p>}
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="form">
          {!isLogin && (
            <label className="field">
              Họ và tên
              <input autoFocus required autoComplete="name" value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="Nguyễn Văn A" />
            </label>
          )}
          <label className="field">
            Email
            <input autoFocus={isLogin} required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="ban@example.com" />
          </label>
          <label className="field">
            <span className="field-label-row">
              Mật khẩu
              {isLogin && <Link className="field-link" href={`/forgot-password${email ? `?email=${encodeURIComponent(email)}` : ""}`}>Quên mật khẩu?</Link>}
            </span>
            <input
              required
              type="password"
              autoComplete={isLogin ? "current-password" : "new-password"}
              minLength={isLogin ? 1 : 12}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={isLogin ? "Mật khẩu" : "Tối thiểu 12 ký tự"}
            />
          </label>
          <button className="button primary wide" disabled={busy}>
            {busy ? "Đang xử lý…" : isLogin ? "Đăng nhập" : "Gửi mã xác minh"}
          </button>
        </div>
        <GoogleButton text={isLogin ? "signin_with" : "signup_with"} clientId={providers?.google_client_id} guestToken={guestToken} onSession={enter} onError={setError} />
        {providers?.guest_enabled && !guestToken && (
          <>
            {!providers.google_client_id && <div className="auth-divider"><span>hoặc</span></div>}
            <button type="button" className="button wide guest-button" disabled={busy} onClick={tryAsGuest}>
              Dùng thử không cần đăng nhập
            </button>
          </>
        )}
        <p className="auth-switch">
          {isLogin ? "Chưa có tài khoản?" : "Đã có tài khoản?"}{" "}
          <Link href={isLogin ? "/register" : "/login"}>{isLogin ? "Đăng ký tài khoản" : "Đăng nhập"}</Link>
        </p>
      </form>
    </AuthFrame>
  );
}

/** /forgot-password: email → mã + mật khẩu mới → quay lại đăng nhập. */
export function ForgotPasswordScreen({ initialEmail = "" }: { initialEmail?: string }) {
  const router = useRouter();
  const [email, setEmail] = useState(initialEmail);
  const [sent, setSent] = useState<CodeSent | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (sent && password !== confirm) { setError("Mật khẩu nhập lại không khớp."); return; }
    setBusy(true);
    try {
      if (!sent) setSent(await api.forgotPassword(email));
      else { await api.resetPassword(email, code, password); setDone(true); }
    } catch (reason) {
      setError(errorText(reason, "Không đặt lại được mật khẩu."));
    } finally {
      setBusy(false);
    }
  }
  async function resend() {
    setError("");
    try { setSent(await api.forgotPassword(email)); }
    catch (reason) { setError(errorText(reason, "Không gửi lại được mã.")); }
  }

  return (
    <AuthFrame switchHref="/login" switchLabel="Đăng nhập">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-kicker">Khôi phục tài khoản</div>
        <h1>{done ? "Đã đặt lại mật khẩu" : "Quên mật khẩu"}</h1>
        {done ? (
          <>
            <p>Mật khẩu mới đã được lưu và mọi phiên đăng nhập cũ đã bị đăng xuất.</p>
            <button type="button" className="button primary wide" onClick={() => router.replace("/login")}>Đăng nhập</button>
          </>
        ) : (
          <>
            <p>{sent
              ? <>Nếu <strong>{sent.email}</strong> có tài khoản, mã gồm 6 chữ số đã được gửi tới email này (hiệu lực {Math.round(sent.expires_in_seconds / 60)} phút).</>
              : "Nhập email đăng ký, chúng tôi sẽ gửi mã để đặt lại mật khẩu."}</p>
            {error && <ErrorNotice>{error}</ErrorNotice>}
            <div className="form">
              {!sent ? (
                <label className="field">
                  Email
                  <input autoFocus required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="ban@example.com" />
                </label>
              ) : (
                <>
                  <label className="field">Mã xác minh<CodeInput value={code} onChange={setCode} /></label>
                  <label className="field">
                    Mật khẩu mới
                    <input required type="password" autoComplete="new-password" minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Tối thiểu 12 ký tự" />
                  </label>
                  <label className="field">
                    Nhập lại mật khẩu mới
                    <input required type="password" autoComplete="new-password" minLength={12} value={confirm} onChange={(event) => setConfirm(event.target.value)} />
                  </label>
                </>
              )}
              <button className="button primary wide" disabled={busy || (Boolean(sent) && code.length !== 6)}>
                {busy ? "Đang xử lý…" : sent ? "Đặt lại mật khẩu" : "Gửi mã"}
              </button>
            </div>
            {sent && (
              <p className="auth-switch">
                Không nhận được mã? <ResendCode seconds={sent.resend_after_seconds} onResend={resend} />
                {" · "}
                <button type="button" className="text-button" onClick={() => { setSent(null); setCode(""); setError(""); }}>Đổi email</button>
              </p>
            )}
          </>
        )}
        {!done && <p className="auth-switch"><Link href="/login">Quay lại đăng nhập</Link></p>}
      </form>
    </AuthFrame>
  );
}
