"use client";

import { FormEvent, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { ErrorNotice } from "@/shared/ui/components";
import { toast } from "@/shared/ui/toast";
import { Modal } from "@/shared/ui/modal";

function errorText(reason: unknown, fallback: string) {
  return reason instanceof ApiError ? reason.message : fallback;
}

type Tab = "profile" | "password";

/** Mở từ avatar phía trên nút đăng xuất: tên hiển thị và mật khẩu. */
export function AccountDialog({ onClose }: { onClose: () => void }) {
  const { session } = useSession();
  const [tab, setTab] = useState<Tab>("profile");
  const [busy, setBusy] = useState(false);
  if (!session) return null;
  // Tài khoản tạo bằng Google chưa có mật khẩu: họ đặt mật khẩu mà không cần mật khẩu hiện tại.
  const hasPassword = session.user.has_password !== false;
  // Khách không có email thật để đăng nhập: đăng ký sẽ cho họ một mật khẩu.
  const guest = session.user.account_status === "GUEST";
  const formId = `account-${tab}`;

  return (
    <Modal
      title="Thông tin cá nhân"
      onClose={onClose}
      footer={<>
        <button type="button" className="button" onClick={onClose}>Đóng</button>
        <button type="submit" form={formId} className="button primary" disabled={busy}>
          {busy ? "Đang lưu…" : tab === "profile" ? "Lưu thay đổi" : hasPassword ? "Đổi mật khẩu" : "Đặt mật khẩu"}
        </button>
      </>}
    >
      <div className="account-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "profile"} className={tab === "profile" ? "active" : ""} onClick={() => setTab("profile")}>Hồ sơ</button>
        {!guest && (
          <button type="button" role="tab" aria-selected={tab === "password"} className={tab === "password" ? "active" : ""} onClick={() => setTab("password")}>
            {hasPassword ? "Đổi mật khẩu" : "Đặt mật khẩu"}
          </button>
        )}
      </div>
      {tab === "profile"
        // Key theo tên đã lưu, nên ô nhập bắt đầu lại từ tên đó sau khi lưu.
        ? <ProfileForm key={session.user.display_name ?? ""} id={formId} onBusy={setBusy} />
        : <PasswordForm id={formId} hasPassword={hasPassword} onBusy={setBusy} />}
    </Modal>
  );
}

function ProfileForm({ id, onBusy }: { id: string; onBusy: (busy: boolean) => void }) {
  const { session, setSession } = useSession();
  const [name, setName] = useState(session?.user.display_name ?? "");
  const [error, setError] = useState("");
  if (!session) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!session) return;
    setError("");
    if (name.trim() === (session.user.display_name ?? "")) { toast("Không có thay đổi."); return; }
    onBusy(true);
    try {
      const user = await api.updateProfile(session.access_token, name.trim());
      setSession({ ...session, user });
      toast("Đã lưu tên hiển thị.");
    } catch (reason) {
      setError(errorText(reason, "Không lưu được tên hiển thị."));
    } finally {
      onBusy(false);
    }
  }

  return (
    <form id={id} className="form account-form" onSubmit={submit}>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      <label className="field">
        Tên hiển thị
        <input autoFocus required maxLength={160} value={name} onChange={(event) => setName(event.target.value)} placeholder="Nguyễn Văn A" />
        <span className="field-help">Hiện ở các phiên, test case và lịch sử duyệt.</span>
      </label>
      <label className="field">
        Email
        <input value={session.user.email} disabled />
        <span className="field-help">Email dùng để đăng nhập và không đổi được.</span>
      </label>
    </form>
  );
}

function PasswordForm({ id, hasPassword, onBusy }: { id: string; hasPassword: boolean; onBusy: (busy: boolean) => void }) {
  const { session } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  if (!session) return null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!session) return;
    setError("");
    if (next !== confirm) { setError("Mật khẩu nhập lại không khớp."); return; }
    onBusy(true);
    try {
      await api.changePassword(session.access_token, hasPassword ? current : null, next, session.refresh_token);
      setCurrent(""); setNext(""); setConfirm("");
      toast("Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất.");
    } catch (reason) {
      setError(errorText(reason, "Không đổi được mật khẩu."));
    } finally {
      onBusy(false);
    }
  }

  return (
    <form id={id} className="form account-form" onSubmit={submit}>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {hasPassword && (
        <label className="field">
          Mật khẩu hiện tại
          <input autoFocus required type="password" autoComplete="current-password" value={current} onChange={(event) => setCurrent(event.target.value)} />
        </label>
      )}
      <label className="field">
        Mật khẩu mới
        <input autoFocus={!hasPassword} required type="password" autoComplete="new-password" minLength={12} value={next} onChange={(event) => setNext(event.target.value)} placeholder="Tối thiểu 12 ký tự" />
      </label>
      <label className="field">
        Nhập lại mật khẩu mới
        <input required type="password" autoComplete="new-password" minLength={12} value={confirm} onChange={(event) => setConfirm(event.target.value)} />
        <span className="field-help">Sau khi đổi, mọi phiên đăng nhập trên thiết bị khác sẽ bị đăng xuất.</span>
      </label>
    </form>
  );
}
