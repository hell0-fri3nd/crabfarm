import 'server-only';

import { bff } from '@/lib/bff/api-client';
import { toSourceHeaders } from '@/lib/bff/request-source';
import { cageSchema, cagesPageSchema } from '@/types/feeding';

import type { RequestSource } from '@/types/api';
import type { CageActiveInput } from '@/types/feeding';

export const cagesApi = {
  list: () => bff.get('/cages', cagesPageSchema),
  setActive: ({ id, is_active }: CageActiveInput, source?: RequestSource) =>
    bff.patch(`/cages/${id}`, { is_active }, cageSchema, { headers: toSourceHeaders(source) }),
};
