"use client"; // Error boundary phải là Client Component

import { useEffect } from "react";

/** Hiện lỗi cụ thể thay cho trang "This page couldn't load" mặc định của Next, vốn giấu thông báo lỗi. */
export default function ProtectedError({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  // Sau một lần deploy mới, tab đang mở có thể tải chunk JavaScript không còn tồn tại.
  // Khi đó chỉ tải lại cả trang mới khắc phục được.
  const staleBuild = /ChunkLoadError|Loading chunk|Failed to fetch dynamically imported module/i.test(`${error.name} ${error.message}`);
  return (
    <div className="panel" style={{ maxWidth: 720, margin: "48px auto", padding: 24 }}>
      <h2>Trang này gặp lỗi</h2>
      <p className="inline-note">
        {staleBuild
          ? "Ứng dụng vừa được cập nhật. Tải lại trang để dùng bản mới."
          : "Lỗi bên dưới giúp xác định nguyên nhân; gửi kèm khi báo lỗi."}
      </p>
      <pre style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", fontSize: 12 }}>
        {error.name}: {error.message}
        {error.digest ? `\nmã lỗi máy chủ: ${error.digest}` : ""}
      </pre>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="button primary" type="button" onClick={() => window.location.reload()}>Tải lại trang</button>
        {!staleBuild && <button className="button" type="button" onClick={() => retry()}>Thử lại</button>}
      </div>
    </div>
  );
}
