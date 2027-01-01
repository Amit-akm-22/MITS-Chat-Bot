/**
 * API Configuration
 *
 * Local development defaults to http://localhost:8100/api.
 * Production (Vercel) uses NEXT_PUBLIC_API_URL (e.g. https://your-backend.onrender.com/api),
 * or falls back to /api when proxied through Next.js API route / Nginx.
 */

const IS_PRODUCTION = process.env.NODE_ENV === "production";

function normalizeApiBaseUrl(rawUrl?: string): string {
  const trimmed = (rawUrl || "").trim().replace(/\/+$/, "");
  if (!trimmed) {
    return IS_PRODUCTION ? "/api" : "http://localhost:8100/api";
  }
  if (trimmed === "/api") {
    return "/api";
  }
  if (/^https?:\/\//i.test(trimmed)) {
    return trimmed.endsWith("/api") ? trimmed : `${trimmed}/api`;
  }
  return trimmed;
}

export const API_BASE_URL = normalizeApiBaseUrl(process.env.NEXT_PUBLIC_API_URL);

export const getApiUrl = (endpoint: string) => {
  const path = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
  const cleanPath = path.startsWith("/api") ? path.slice(4) || "/" : path;
  return `${API_BASE_URL}${cleanPath.startsWith("/") ? cleanPath : `/${cleanPath}`}`;
};
