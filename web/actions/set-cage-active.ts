'use server';

import { cagesApi } from '@/api/cages-api';
import { requestSourceSchema } from '@/types/api';
import { cageActiveSchema } from '@/types/feeding';

import type { ActionResult, RequestSource } from '@/types/api';
import type { Cage, CageActiveInput } from '@/types/feeding';

export const setCageActive = async (input: CageActiveInput, source?: RequestSource): Promise<ActionResult<Cage>> => {
  const parsed = cageActiveSchema.safeParse(input);
  const parsedSource = requestSourceSchema.optional().safeParse(source);
  if (!parsed.success || !parsedSource.success) return { ok: false, message: "That cage isn't valid.", errors: [] };

  const result = await cagesApi.setActive(parsed.data, parsedSource.data);
  if (!result.ok) return { ok: false, message: result.message, errors: result.errors };

  return { ok: true, message: result.message, data: result.data };
};
