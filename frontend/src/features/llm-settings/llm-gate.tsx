"use client";

import { Icon } from "@/shared/ui/icons";

import { effectiveModelText, openLlmSettings, useLlmSettings } from "./llm-store";

/** Hiện trên màn hình sinh kịch bản khi cần key OpenAI riêng của người dùng (chưa có key, hoặc Backend báo vậy). */
export function LlmKeyNotice({ message }: { message?: string }) {
  return (
    <div className="notice notice-warning llm-gate" role="alert">
      <span>{message ?? "Hệ thống không cấp API key: bạn cần nhập API key OpenAI của mình trong Cài đặt AI để sinh kịch bản."}</span>
      <button type="button" className="button" onClick={openLlmSettings}>
        <Icon name="settings" size={14} />Mở Cài đặt AI
      </button>
    </div>
  );
}

/** Dòng "Model: gpt-4.1-mini · key của bạn" cạnh nút sinh kịch bản. */
export function LlmModelLine() {
  const { settings } = useLlmSettings();
  const text = effectiveModelText(settings);
  if (!text) return null;
  return (
    <button type="button" className="llm-model-line" title="Mở Cài đặt AI" onClick={openLlmSettings}>
      Model: {text}
    </button>
  );
}
