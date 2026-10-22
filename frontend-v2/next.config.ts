import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // NOTE: output:"standalone" is for Docker/self-hosting ONLY.
  // It BREAKS custom API route handlers on Vercel — do NOT use it on Vercel.

  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "https://mits-chat-bot-backend.onrender.com/api/:path*",
      },
    ];
  },
};

export default nextConfig;
