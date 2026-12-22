"use client";

import { useEffect, useRef, useState } from "react";

import { BridgeEvent, bridgeEventsUrl } from "@/lib/api";
import { useSession } from "@/shared/auth/session-context";

/**
 * Mỗi project có một WebSocket (`/projects/{id}/bridges/events`), dùng chung cho mọi hook của trang.
 * Sự kiện Bridge, thay đổi chế độ runtime và trạng thái máy dùng chung đều đến qua socket này.
 * Socket kết nối lại có backoff, với access token mới nhất.
 */

type Listener = {
  /** Access token mới nhất của subscriber. */
  token: () => string | undefined;
  onEvent: (event: BridgeEvent) => void;
  /** Gọi mỗi lần kết nối (lại), để caller cập nhật những gì đã bỏ lỡ. */
  onOpen?: () => void;
  onLive?: (live: boolean) => void;
};
type Hub = {
  listeners: Set<Listener>;
  socket: WebSocket | null;
  live: boolean;
  retry: number | undefined;
  delay: number;
  stopped: boolean;
};

const RECONNECT_MAX_MS = 30_000;
const hubs = new Map<number, Hub>();

const tokenOf = (hub: Hub) => [...hub.listeners].map((listener) => listener.token()).find(Boolean);

function open(projectId: number, hub: Hub) {
  const token = tokenOf(hub);
  if (hub.stopped || !token) return;
  const socket = new WebSocket(bridgeEventsUrl(token, projectId));
  hub.socket = socket;
  socket.onopen = () => {
    hub.delay = 1000;
    hub.live = true;
    hub.listeners.forEach((listener) => { listener.onLive?.(true); listener.onOpen?.(); });
  };
  socket.onmessage = (message) => {
    let event: BridgeEvent;
    try { event = JSON.parse(message.data) as BridgeEvent; } catch { return; /* bỏ qua frame sai định dạng */ }
    hub.listeners.forEach((listener) => listener.onEvent(event));
  };
  socket.onclose = () => {
    hub.live = false;
    hub.listeners.forEach((listener) => listener.onLive?.(false));
    if (hub.stopped) return;
    hub.retry = window.setTimeout(() => open(projectId, hub), hub.delay);
    hub.delay = Math.min(hub.delay * 2, RECONNECT_MAX_MS);
  };
}

function subscribe(projectId: number, listener: Listener): () => void {
  let hub = hubs.get(projectId);
  if (!hub) {
    hub = { listeners: new Set(), socket: null, live: false, retry: undefined, delay: 1000, stopped: false };
    hubs.set(projectId, hub);
    hub.listeners.add(listener);
    open(projectId, hub);
  } else {
    hub.listeners.add(listener);
    if (hub.live) { listener.onLive?.(true); listener.onOpen?.(); }
  }
  const current = hub;
  return () => {
    current.listeners.delete(listener);
    if (current.listeners.size) return;
    current.stopped = true;
    window.clearTimeout(current.retry);
    current.socket?.close();
    hubs.delete(projectId);
  };
}

/** Đăng ký `onEvent` vào socket sự kiện của project. Trả về socket có đang kết nối hay không. */
export function useProjectEvents(projectId: number | null | undefined, onEvent: (event: BridgeEvent) => void, onOpen?: () => void) {
  const { session } = useSession();
  const token = session?.access_token;
  const tokenRef = useRef(token);
  const eventRef = useRef(onEvent);
  const openRef = useRef(onOpen);
  useEffect(() => { tokenRef.current = token; eventRef.current = onEvent; openRef.current = onOpen; });
  const [live, setLive] = useState(false);
  const hasToken = Boolean(token);

  useEffect(() => {
    if (!projectId || !hasToken) return;
    return subscribe(projectId, {
      token: () => tokenRef.current,
      onEvent: (event) => eventRef.current(event),
      onOpen: () => openRef.current?.(),
      onLive: setLive,
    });
  }, [projectId, hasToken]);
  return live;
}
