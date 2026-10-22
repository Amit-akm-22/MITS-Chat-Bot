/**
 * Next.js catch-all API proxy route.
 *
 * All /api/* requests from the browser are forwarded server-side to the
 * FastAPI backend on Render, so there are no CORS issues and no need for
 * NEXT_PUBLIC_API_URL environment variables.
 *
 * Streaming (SSE / text-event-stream) is fully supported.
 */

import { NextRequest } from 'next/server';

const BACKEND_URL = process.env.BACKEND_URL || 'https://mits-chat-bot-backend.onrender.com';

// Tell Next.js this route uses Node.js runtime (required for streaming proxy)
export const runtime = 'nodejs';
// Disable response buffering so SSE tokens reach the browser immediately
export const dynamic = 'force-dynamic';

async function handler(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;

  // /api/chat/stream arrives as path=['chat','stream'] → reconstruct /api/chat/stream
  const targetPath = '/api/' + path.join('/');

  // Preserve query string
  const searchParams = req.nextUrl.searchParams.toString();
  const targetUrl = `${BACKEND_URL}${targetPath}${searchParams ? '?' + searchParams : ''}`;

  // Only forward essential headers — forwarding all browser headers (host, origin, etc.)
  // can cause the backend to reject the request.
  const forwardHeaders: Record<string, string> = {
    'content-type': req.headers.get('content-type') ?? 'application/json',
  };
  const auth = req.headers.get('authorization');
  if (auth) forwardHeaders['authorization'] = auth;

  // Read body for POST/PUT/PATCH
  const body = (req.method !== 'GET' && req.method !== 'HEAD') ? await req.text() : undefined;

  const backendRes = await fetch(targetUrl, {
    method: req.method,
    headers: forwardHeaders,
    body,
  });

  // Copy response headers (content-type, cache-control, etc.) but strip
  // transfer-encoding which Next.js sets itself.
  const responseHeaders = new Headers();
  backendRes.headers.forEach((value, key) => {
    if (key.toLowerCase() === 'transfer-encoding') return;
    responseHeaders.set(key, value);
  });

  return new Response(backendRes.body, {
    status: backendRes.status,
    statusText: backendRes.statusText,
    headers: responseHeaders,
  });
}

export const GET = handler;
export const POST = handler;
export const PUT = handler;
export const PATCH = handler;
export const DELETE = handler;
