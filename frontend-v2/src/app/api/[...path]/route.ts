import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

function resolveBackendOrigin(): string | null {
  const raw = (process.env.BACKEND_URL || process.env.NEXT_PUBLIC_API_URL || "")
    .trim()
    .replace(/\/+$/, "");
  if (!raw || raw.startsWith("/")) {
    return null;
  }
  return raw.endsWith("/api") ? raw.slice(0, -4) : raw;
}

async function proxyRequest(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<Response> {
  const backendOrigin = resolveBackendOrigin();
  if (!backendOrigin) {
    return NextResponse.json(
      {
        detail:
          "Backend API URL is not configured on Vercel. Set NEXT_PUBLIC_API_URL (or BACKEND_URL) to your Render backend URL and redeploy.",
      },
      { status: 503 }
    );
  }

  const { path } = await context.params;
  const targetPath = `/api/${(path || []).join("/")}`;
  const targetUrl = `${backendOrigin}${targetPath}${req.nextUrl.search}`;

  const forwardHeaders = new Headers();
  for (const key of ["authorization", "content-type", "accept", "x-guest-token", "cookie"]) {
    const val = req.headers.get(key);
    if (val) forwardHeaders.set(key, val);
  }

  const hasBody = !["GET", "HEAD", "OPTIONS"].includes(req.method);
  const upstream = await fetch(targetUrl, {
    method: req.method,
    headers: forwardHeaders,
    body: hasBody ? await req.arrayBuffer() : undefined,
    redirect: "manual",
  });

  const respHeaders = new Headers();
  for (const key of [
    "content-type",
    "cache-control",
    "x-guest-token",
    "x-conversation-id",
    "set-cookie",
    "location",
  ]) {
    const val = upstream.headers.get(key);
    if (val) respHeaders.set(key, val);
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: respHeaders,
  });
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
export async function PUT(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
export async function PATCH(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
export async function DELETE(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
export async function OPTIONS(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyRequest(req, ctx);
}
