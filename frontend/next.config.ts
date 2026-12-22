import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // Huy hiệu mặc định ở góc dưới trái che nút đăng xuất ở cuối thanh điều hướng.
  devIndicators: { position: "bottom-right" },
  // Dev server được chia sẻ qua Cloudflare quick tunnel (mỗi lần khởi động có host *.trycloudflare.com mới).
  allowedDevOrigins: ["*.trycloudflare.com"],
  // "Sign in with Google" cần origin của trang làm referrer.
  // Google yêu cầu no-referrer-when-downgrade khi thử qua http://localhost,
  // và strict-origin-when-cross-origin trên site HTTPS.
  async headers() {
    const policy = process.env.NODE_ENV === "production" ? "strict-origin-when-cross-origin" : "no-referrer-when-downgrade";
    return [{ source: "/:path*", headers: [{ key: "Referrer-Policy", value: policy }] }];
  },
};

export default nextConfig;
