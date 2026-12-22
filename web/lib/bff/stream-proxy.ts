import 'server-only';

import { cookies } from 'next/headers';
import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

import { env } from '@/lib/env';
import { ACCESS_TOKEN_COOKIE } from '@/lib/session';
import { apiErrorSchema } from '@/types/api';

const STREAM_PATH = /^[a-z0-9-]+(\/[a-z0-9-]+)*\/stream$/;

const SSE_HEADERS = {
  'Content-Type': 'text/event-stream',
  'Cache-Control': 'no-cache, no-transform',
  'X-Accel-Buffering': 'no',
} as const;

const PASSED_ERROR_HEADERS = ['Retry-After'] as const;

export const errorResponse = (status: number, detail: string, init: ResponseInit = {}) =>
  NextResponse.json({ detail, errors: [] }, { ...init, status });

const toUpstreamHeaders = (request: NextRequest, accessToken: string) => {
  const headers = new Headers({
    Accept: 'text/event-stream',
    Authorization: `Bearer ${accessToken}`,
    'X-Correlation-ID': crypto.randomUUID(),
  });
  const forwardedFor = request.headers.get('x-forwarded-for');
  if (forwardedFor) headers.set('X-Forwarded-For', forwardedFor);
  return headers;
};

const toPassedHeaders = (upstream: Response) =>
  Object.fromEntries(
    PASSED_ERROR_HEADERS.flatMap((name) => {
      const value = upstream.headers.get(name);
      return value ? [[name, value]] : [];
    }),
  );

// Pipes FastAPI's SSE body straight through; request.signal aborts upstream when the browser leaves
const relayStream = async (request: NextRequest, path: string, init: RequestInit) => {
  const accessToken = (await cookies()).get(ACCESS_TOKEN_COOKIE)?.value;
  if (!accessToken) return errorResponse(401, 'Not authenticated');

  const headers = toUpstreamHeaders(request, accessToken);
  if (init.body) headers.set('Content-Type', 'application/json');

  let upstream: Response;
  try {
    upstream = await fetch(`${env.API_URL}${env.API_PREFIX}${path}`, {
      ...init,
      headers,
      cache: 'no-store',
      signal: request.signal,
    });
  } catch (error) {
    console.error(`[bff] stream ${path} failed to reach FastAPI`, error);
    return errorResponse(502, "Couldn't reach the server");
  }

  if (!upstream.ok || !upstream.body) {
    const parsed = apiErrorSchema.safeParse(await upstream.json().catch(() => undefined));
    return NextResponse.json(
      parsed.success ? parsed.data : { detail: 'Stream unavailable', errors: [] },
      { status: upstream.ok ? 502 : upstream.status, headers: toPassedHeaders(upstream) },
    );
  }

  return new Response(upstream.body, { status: 200, headers: SSE_HEADERS });
};

// EventSource can't follow redirects or read status codes, so failures are plain JSON errors and the hook reports them
export const proxyEventStream = async (request: NextRequest, segments: string[]) => {
  const path = segments.join('/');
  if (!STREAM_PATH.test(path)) return errorResponse(404, 'Not a stream');

  return relayStream(request, `/${path}${request.nextUrl.search}`, { method: 'GET' });
};

export const proxyPostStream = (request: NextRequest, path: string, body: unknown) =>
  relayStream(request, path, { method: 'POST', body: JSON.stringify(body) });
