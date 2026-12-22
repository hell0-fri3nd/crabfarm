import 'server-only';

import { bff } from '@/lib/bff/api-client';
import { toSourceHeaders } from '@/lib/bff/request-source';
import { feedSchema } from '@/types/feeding';

import type { RequestSource } from '@/types/api';
import type { FeedInput } from '@/types/feeding';

export const feedsApi = {
  create: (input: FeedInput, source?: RequestSource) =>
    bff.post('/feeds', input, feedSchema, { headers: toSourceHeaders(source) }),
};
