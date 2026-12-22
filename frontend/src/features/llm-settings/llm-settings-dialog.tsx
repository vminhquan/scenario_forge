"use client";

import { FormEvent, useMemo, useState } from "react";

import { api, ApiError, LlmSettings } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";
import { ErrorNotice, formatDate, Loading } from "@/shared/ui/components";
import { toast } from "@/shared/ui/toast";
import { Modal, useConfirm } from "@/shared/ui/modal";

import { effectiveModelText, setLlmSettings, useLlmSettings } from "./llm-store";

const LLM_ERRORS: Record<string, string> = {
  LLM_KEY_INVALID: "API key không hợp lệ hoặc đã bị thu hồi. Kiểm tra lại key trên trang OpenAI.",
  LLM_MODEL_UNAVAILABLE: "Key này không dùng được model đã nhập. Chọn một model trong danh sách gợi ý.",
  LLM_UNAVAILABLE: "Không kết nối được OpenAI để kiểm tra key. Thử lại sau ít phút.",
  RATE_LIMITED: "Bạn đã thử quá nhiều lần (tối đa 5 lần/phút). Đợi một phút rồi thử lại.",
  LLM_KEY_REQUIRED: "Chưa có API key OpenAI. Nhập key của bạn trong Cài đặt AI để sinh kịch bản.",
};

/** Câu tiếng Việt cho mã lỗi LLM. Nếu không có thì dùng message của Backend. */
export function llmErrorText(reason: unknown, fallback: string) {
  if (reason instanceof ApiError) return (reason.code && LLM_ERRORS[reason.code]) || reason.message;
  return fallback;
}

const FORM_ID = "llm-settings-form";

/** Cài đặt AI: key OpenAI và model riêng của người dùng. Mở từ navbar hoặc từ màn hình sinh kịch bản bị chặn. */
export function LlmSettingsDialog({ onClose }: { onClose: () => void }) {
  const { settings, loading, error } = useLlmSettings();
  if (!settings)
    return (
      <Modal title="Cài đặt AI" onClose={onClose} footer={<button type="button" className="button" onClick={onClose}>Đóng</button>}>
        {loading ? <Loading text="Đang tải Cài đặt AI…" /> : <ErrorNotice>{error || "Không tải được Cài đặt AI."}</ErrorNotice>}
      </Modal>
    );
  return <LlmSettingsForm settings={settings} onClose={onClose} />;
}

function LlmSettingsForm({ settings, onClose }: { settings: LlmSettings; onClose: () => void }) {
  const { session } = useSession();
  const { confirm, dialog } = useConfirm();
  // Key đã lưu không bao giờ được gửi lại. Chỉ hiện gợi ý của key, và chỉ hỏi key mới sau khi bấm "Thay key".
  const [replacing, setReplacing] = useState(!settings.configured);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState(settings.model ?? settings.suggested_models[0] ?? "");
  const [available, setAvailable] = useState<string[]>(settings.available_models ?? []);
  const [busy, setBusy] = useState<"" | "save" | "delete" | "models">("");
  const [error, setError] = useState("");
  const options = useMemo(() => [...new Set([...settings.suggested_models, ...available])], [settings.suggested_models, available]);
  const source = effectiveModelText(settings);
  const keyInput = !settings.configured || replacing;

  function edited() {
    setError("");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!session || busy) return;
    edited();
    const key = apiKey.trim();
    const name = model.trim();
    if (keyInput && !key) { setError("Nhập API key OpenAI của bạn (bắt đầu bằng sk-)."); return; }
    if (!name) { setError("Nhập tên model."); return; }
    setBusy("save");
    try {
      const saved = await api.saveLlmSettings(session.access_token, key ? { api_key: key, model: name } : { model: name });
      setLlmSettings(saved);
      setApiKey("");
      setReplacing(false);
      setModel(saved.model ?? name);
      setAvailable(saved.available_models ?? []);
      toast("Đã lưu · key hợp lệ");
    } catch (reason) {
      setError(llmErrorText(reason, "Không lưu được Cài đặt AI."));
    } finally {
      setBusy("");
    }
  }

  async function remove() {
    if (!session || busy) return;
    const ok = await confirm({
      title: "Xoá API key?",
      message: settings.system_key
        ? "Key của bạn sẽ bị xoá. Các lần sinh kịch bản sau sẽ dùng key và model của hệ thống."
        : "Key của bạn sẽ bị xoá. Hệ thống không cấp API key nên bạn sẽ không sinh được kịch bản cho tới khi nhập key mới.",
      confirmLabel: "Xoá key",
    });
    if (!ok) return;
    edited();
    setBusy("delete");
    try {
      const cleared = await api.deleteLlmSettings(session.access_token);
      setLlmSettings(cleared);
      setApiKey("");
      setReplacing(true);
      setAvailable([]);
      toast("Đã xoá API key.");
    } catch (reason) {
      setError(llmErrorText(reason, "Không xoá được API key."));
    } finally {
      setBusy("");
    }
  }

  async function loadModels() {
    if (!session || busy) return;
    edited();
    setBusy("models");
    try {
      const result = await api.listLlmModels(session.access_token);
      setAvailable(result.models);
      toast(`Key của bạn dùng được ${result.models.length} model chat (đã thêm vào gợi ý của ô Model).`);
    } catch (reason) {
      setError(llmErrorText(reason, "Không tải được danh sách model."));
    } finally {
      setBusy("");
    }
  }

  return (
    <Modal
      title="Cài đặt AI"
      onClose={onClose}
      footer={<>
        <button type="button" className="button" onClick={onClose}>Đóng</button>
        <div className="llm-foot-actions">
          {settings.configured && (
            <button type="button" className="button danger" disabled={Boolean(busy)} onClick={() => void remove()}>
              {busy === "delete" ? <><span className="spinner" />Đang xoá…</> : "Xoá key"}
            </button>
          )}
          <button type="submit" form={FORM_ID} className="button primary" disabled={Boolean(busy)}>
            {busy === "save" ? <><span className="spinner" />Đang kiểm tra…</> : "Kiểm tra & lưu"}
          </button>
        </div>
      </>}
    >
      <form id={FORM_ID} className="form account-form llm-form" onSubmit={save} noValidate>
        <div className={`notice ${settings.system_key ? "notice-info" : "notice-warning"} llm-banner`}>
          {settings.system_key
            ? "Hệ thống đang cấp API key. Bạn có thể dùng key riêng (bạn tự trả phí)."
            : "Hệ thống không cấp API key: bạn cần nhập API key OpenAI của mình để sinh kịch bản."}
        </div>
        <div className="llm-status">
          <span className={`llm-status-dot ${settings.source ? "ok" : "missing"}`} aria-hidden="true" />
          {source
            ? <span>Đang dùng: <strong>{source}</strong>{settings.source === "user" && settings.validated_at ? ` · kiểm tra lúc ${formatDate(settings.validated_at)}` : ""}</span>
            : <span>Chưa có key: chưa sinh được kịch bản.</span>}
        </div>
        {error && <ErrorNotice>{error}</ErrorNotice>}

        <div className="field">
          <span id="llm-key-label">API key OpenAI</span>
          {keyInput ? (
            <div className="llm-key-row">
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                autoFocus
                aria-labelledby="llm-key-label"
                disabled={busy === "save"}
                value={apiKey}
                onChange={(event) => { setApiKey(event.target.value); edited(); }}
                placeholder="sk-…"
              />
              {settings.configured && (
                <button type="button" className="button" disabled={busy === "save"} onClick={() => { setReplacing(false); setApiKey(""); edited(); }}>Huỷ</button>
              )}
            </div>
          ) : (
            <div className="llm-key-row">
              <code className="llm-key-hint" aria-labelledby="llm-key-label">{settings.key_hint ?? "Đã lưu"}</code>
              <button type="button" className="button" disabled={Boolean(busy)} onClick={() => { setReplacing(true); edited(); }}>Thay key</button>
            </div>
          )}
          <span className="field-help">
            Key được mã hoá khi lưu và không bao giờ hiển thị lại. {settings.configured ? "Không thay key thì chỉ đổi model, giữ key đã lưu." : "Bạn tự trả phí cho phần sử dụng trên tài khoản OpenAI."}
          </span>
        </div>

        <div className="field">
          <label htmlFor="llm-model">Model</label>
          <div className="llm-key-row">
            <input
              id="llm-model"
              list="llm-model-options"
              maxLength={100}
              spellCheck={false}
              autoComplete="off"
              disabled={busy === "save"}
              value={model}
              onChange={(event) => { setModel(event.target.value); edited(); }}
              placeholder="gpt-4.1-mini"
            />
            {settings.configured && (
              <button type="button" className="button" disabled={Boolean(busy)} onClick={() => void loadModels()}>
                {busy === "models" ? <><span className="spinner" />Đang tải…</> : "Tải danh sách model"}
              </button>
            )}
          </div>
          <datalist id="llm-model-options">
            {options.map((item) => <option key={item} value={item} />)}
          </datalist>
          <span className="field-help">Model phải hỗ trợ tool calling (ví dụ gpt-4o-mini, gpt-4.1-mini).</span>
        </div>
      </form>
      {dialog}
    </Modal>
  );
}
