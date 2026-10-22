/**
 * Next.js catch-all API proxy route.
 *
 * All requests to /api/* on the frontend (Vercel) are transparently forwarded
 * to the FastAPI backend on Render. This avoids:
 *   - CORS issues (the fetch is server-side)
 *   - NEXT_PUBLIC_API_URL env-var build-time baking problems
 *   - Relative-URL 404s when no env var is set
 *
 * Example:
 *   Browser → POST /api/chat/stream
 *   → This handler → POST https://mits-chat-bot-backend.onrender.com/api/chat/stream
 *   → Streams response back to browser
 */

import { NextRequest } from 'next/server';

const BACKEND_URL = process.env.BACKEND_URL || 'https://mits-chat-bot-backend.onrender.com';

async function handler(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  // The incoming URL is /api/chat/stream → path = ['chat', 'stream']
  // Backend expects /api/chat/stream → prepend /api/
  const targetPath = '/api/' + path.join('/');
  
  // Forward query params
  const searchParams = req.nextUrl.searchParams.toString();
  const targetUrl = `${BACKEND_URL}${targetPath}${searchParams ? '?' + searchParams : ''}`;

  // Build headers to forward (strip host to avoid SSL issues)
  const headers = new Headers();
  headers.set('content-type', req.headers.get('content-type') || 'application/json');
  const auth = req.headers.get('authorization');
  if (auth) headers.set('authorization', auth);

  const body = req.method !== 'GET' && req.method !== 'HEAD' ? req.body : null;

  const backendRes = await fetch(targetUrl, {
    method: req.method,
    headers,
    body,
    // Required for streaming (SSE) — do not buffer
    // @ts-ignore
    duplex: 'half',
  });

  // Stream the response back as-is
  return new Response(backendRes.body, {
    status: backendRes.status,
    statusText: backendRes.statusText,
    headers: backendRes.headers,
  });
}

export const GET = handler;
export const POST = handler;
export const PUT = handler;
export const PATCH = handler;
export const DELETE = handler;
