import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // The default bottom-left badge covers the logout button at the bottom of the navigation rail.
  devIndicators: { position: "bottom-right" },
  // The dev server is shared through Cloudflare quick tunnels (a new *.trycloudflare.com host on every start).
  allowedDevOrigins: ["*.trycloudflare.com"],
  // "Sign in with Google" needs the page origin as referrer: Google asks for no-referrer-when-downgrade when
  // testing over http://localhost, strict-origin-when-cross-origin on the HTTPS site.
  async headers() {
    const policy = process.env.NODE_ENV === "production" ? "strict-origin-when-cross-origin" : "no-referrer-when-downgrade";
    return [{ source: "/:path*", headers: [{ key: "Referrer-Policy", value: policy }] }];
  },
};

export default nextConfig;
