'use server';

import { feedsApi } from '@/api/feeds-api';
import { requestSourceSchema } from '@/types/api';
import { feedInputSchema } from '@/types/feeding';

import type { ActionResult, RequestSource } from '@/types/api';
import type { Feed, FeedInput } from '@/types/feeding';

export const feedCages = async (input: FeedInput, source?: RequestSource): Promise<ActionResult<Feed>> => {
  const parsed = feedInputSchema.safeParse(input);
  const parsedSource = requestSourceSchema.optional().safeParse(source);
  if (!parsed.success || !parsedSource.success) return { ok: false, message: "Those cages aren't valid.", errors: [] };

  const result = await feedsApi.create(parsed.data, parsedSource.data);
  if (!result.ok) return { ok: false, message: result.message, errors: result.errors };

  return { ok: true, message: result.message, data: result.data };
};
