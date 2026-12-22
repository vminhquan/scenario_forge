"use client";

// Mọi trang của project nằm dưới /projects/{projectId}/…; các helper này tạo và đọc các URL đó.

import { useParams } from "next/navigation";
import { useCallback } from "react";

import { useSession } from "@/shared/auth/session-context";

const PROJECT_PREFIX = /^\/projects\/(\d+)(?=\/|$)/;

/** "/test-suite" -> "/projects/12/test-suite". */
export function projectPath(projectId: number | string, path: string) {
  return `/projects/${projectId}${path.startsWith("/") ? path : `/${path}`}`;
}

/** Trang bắt đầu của người đã đăng nhập: dashboard của project đang hoạt động, nếu không có thì danh sách project. */
export function appHomePath(activeProjectId: number | null | undefined) {
  return activeProjectId ? projectPath(activeProjectId, "/dashboard") : "/projects";
}

/** Id project trong pathname ("/projects/12/test-suite" -> 12), hoặc null khi ở ngoài project. */
export function projectIdOf(pathname: string): number | null {
  const match = PROJECT_PREFIX.exec(pathname);
  return match ? Number(match[1]) : null;
}

/** Đường dẫn bên trong project ("/projects/12/test-suite?x=1" -> "/test-suite?x=1"). */
export function innerPath(pathname: string) {
  return pathname.replace(PROJECT_PREFIX, "") || "/";
}

/** Tạo link theo project trên URL (hoặc project đang hoạt động khi ở ngoài trang project). */
export function useProjectPath() {
  const { session } = useSession();
  const params = useParams<{ projectId?: string }>();
  const id = params?.projectId ?? session?.active_project?.id;
  return useCallback((path: string) => (id ? projectPath(id, path) : path), [id]);
}
