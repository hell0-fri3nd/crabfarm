'use server';

import type { ActionResult } from '@/types/api';

import { feedsApi } from '../api/feeds-api';
import { feedInputSchema } from '../types/feeding';

import type { Feed, FeedInput } from '../types/feeding';

export const feedCages = async (input: FeedInput): Promise<ActionResult<Feed>> => {
  const parsed = feedInputSchema.safeParse(input);
  if (!parsed.success) return { ok: false, message: "Those cages aren't valid.", errors: [] };

  const result = await feedsApi.create(parsed.data);
  if (!result.ok) return { ok: false, message: result.message, errors: result.errors };

  return { ok: true, message: result.message, data: result.data };
};
