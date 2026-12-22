import type { NextRequest } from 'next/server';

import { errorResponse, proxyPostStream } from '@/lib/bff/stream-proxy';
import { chatRequestSchema } from '@/types/assistant-chat';

const ASSISTANT_CHAT_PATH = '/assistant/chat';

export const POST = async (request: NextRequest) => {
  const body: unknown = await request.json().catch(() => undefined);
  const parsed = chatRequestSchema.safeParse(body);
  if (!parsed.success) return errorResponse(422, parsed.error.issues[0]?.message ?? 'That question isn’t valid.');

  return proxyPostStream(request, ASSISTANT_CHAT_PATH, parsed.data);
};
