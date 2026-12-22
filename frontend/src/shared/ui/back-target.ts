// Trang chi tiết test case được mở từ nhiều danh sách (thường ở tab mới, nên history.back() rỗng).
// Danh sách mở trang truyền URL của chính nó (/projects/{id}/…) qua `?from=`.
// Trang chi tiết dùng URL đó để tạo link quay lại.

import { innerPath } from "@/shared/ui/project-path";

const ORIGINS: { prefix: string; label: string }[] = [
  { prefix: "/test-suite", label: "Test Suite" },
  { prefix: "/test-case-builder", label: "Phiên Test Case Builder" },
  { prefix: "/simulator-runs", label: "Phiên chạy" },
];

/** Thêm `from` vào link chi tiết; `from` là URL của danh sách hiện tại (path + query). */
export function withFrom(href: string, from: string | null | undefined) {
  if (!from) return href;
  return `${href}${href.includes("?") ? "&" : "?"}${new URLSearchParams({ from }).toString()}`;
}

/** Danh sách nguồn ứng với URL (bỏ phần query), nếu có. */
function originOf(value: string) {
  const path = innerPath(value.split("?")[0]);
  return ORIGINS.find(({ prefix }) => path === prefix || path.startsWith(`${prefix}/`));
}

/** Chỉ nhận đường dẫn trong app thuộc một danh sách đã biết, để `from` không chuyển hướng ra ngoài. */
export function safeFrom(value: string | null) {
  if (!value || !value.startsWith("/") || value.startsWith("//")) return null;
  return originOf(value) ? value : null;
}

/** Đích của nút "quay lại": danh sách trong `from`, nếu không có thì Test Suite của project (`toProject` tạo link project). */
export function backTarget(from: string | null, toProject: (path: string) => string) {
  const safe = safeFrom(from);
  if (!safe) return { href: toProject("/test-suite"), label: "Test Suite" };
  return { href: safe, label: originOf(safe)?.label ?? "Test Suite" };
}
