import 'server-only';

import { bff } from '@/lib/bff/api-client';

import { feedSchema } from '../types/feeding';

import type { FeedInput } from '../types/feeding';

export const feedsApi = {
  create: (input: FeedInput) => bff.post('/feeds', input, feedSchema),
};
