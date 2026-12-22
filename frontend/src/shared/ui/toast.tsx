"use client";

import { ReactNode, useSyncExternalStore } from "react";

import { Icon } from "@/shared/ui/icons";

/** Thời gian một toast hiển thị (tạm dừng khi rê chuột lên). */
export const TOAST_MS = 4000;

type ToastAction = { label: string; onClick: () => void };
type ToastItem = { id: number; message: ReactNode; tone: "info" | "error"; action?: ToastAction };

// Store ở cấp module: toast vẫn còn khi đổi route (ví dụ tự chuyển sang test case khác).
let items: ToastItem[] = [];
let seq = 0;
const listeners = new Set<() => void>();
const EMPTY: ToastItem[] = [];
const emit = () => listeners.forEach((listener) => listener());
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

export function toast(message: ReactNode, options: { tone?: "info" | "error"; action?: ToastAction } = {}) {
  items = [...items, { id: ++seq, message, tone: options.tone ?? "info", action: options.action }].slice(-4);
  emit();
}

function dismiss(id: number) {
  items = items.filter((item) => item.id !== id);
  emit();
}

export function Toaster() {
  const list = useSyncExternalStore(subscribe, () => items, () => EMPTY);
  if (!list.length) return null;
  return (
    <div className="toaster" role="region" aria-label="Thông báo">
      {list.map((item) => (
        <div key={item.id} className={`toast toast-${item.tone}`} role={item.tone === "error" ? "alert" : "status"}>
          <span className="toast-icon" aria-hidden>
            <Icon name={item.tone === "error" ? "x" : "tick"} size={14} />
          </span>
          <div className="toast-message">{item.message}</div>
          {item.action && (
            <button
              type="button"
              className="toast-action"
              onClick={() => {
                item.action!.onClick();
                dismiss(item.id);
              }}
            >
              {item.action.label}
            </button>
          )}
          <button type="button" className="toast-close" aria-label="Đóng thông báo" onClick={() => dismiss(item.id)}>
            <Icon name="x" size={14} />
          </button>
          {/* Animation của thanh chính là bộ đếm giờ: dừng khi rê chuột và xóa toast khi chạy xong. */}
          <span className="toast-timer" style={{ animationDuration: `${TOAST_MS}ms` }} onAnimationEnd={() => dismiss(item.id)} />
        </div>
      ))}
    </div>
  );
}
