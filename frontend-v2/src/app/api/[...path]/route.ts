/**
 * DISABLED — route handler removed to avoid Vercel 10-second serverless timeout.
 *
 * All /api/* traffic is now proxied transparently by the Next.js rewrite rule
 * in next.config.ts:
 *
 *   source:      /api/:path*
 *   destination: https://mits-chat-bot-backend.onrender.com/api/:path*
 *
 * Vercel rewrites are edge-level proxies with NO timeout limit — they stream
 * SSE tokens from Render directly to the browser without going through a
 * serverless function, so there is no 10-second kill.
 *
 * DO NOT re-add a custom route handler here for /api/ — it will shadow the
 * rewrites and re-introduce the timeout bug.
 */

// This file intentionally exports nothing so Next.js skips it.
export {};
