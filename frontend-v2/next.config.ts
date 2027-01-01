import type { NextConfig } from "next";

const rawBackend = (
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  (process.env.VERCEL ? "https://mits-chat-bot-backend.onrender.com" : "")
)
  .trim()
  .replace(/\/+$/, "");

const backendOrigin = rawBackend.endsWith("/api")
  ? rawBackend.slice(0, -4)
  : rawBackend;

const nextConfig: NextConfig = {
  ...(process.env.VERCEL ? {} : { output: "standalone" as const }),
  async rewrites() {
    if (!backendOrigin || !/^https?:\/\//i.test(backendOrigin)) return [];
    return [
      {
        source: "/api/:path*",
        destination: `${backendOrigin}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
