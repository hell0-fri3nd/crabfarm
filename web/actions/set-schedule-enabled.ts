'use server';

import { schedulesApi } from '@/api/schedules-api';
import { requestSourceSchema } from '@/types/api';
import { scheduleEnabledSchema } from '@/types/feeding';

import type { ActionResult, RequestSource } from '@/types/api';
import type { Schedule, ScheduleEnabledInput } from '@/types/feeding';

export const setScheduleEnabled = async (
  input: ScheduleEnabledInput,
  source?: RequestSource,
): Promise<ActionResult<Schedule>> => {
  const parsed = scheduleEnabledSchema.safeParse(input);
  const parsedSource = requestSourceSchema.optional().safeParse(source);
  if (!parsed.success || !parsedSource.success) return { ok: false, message: "That schedule isn't valid.", errors: [] };

  const result = await schedulesApi.setEnabled(parsed.data, parsedSource.data);
  if (!result.ok) return { ok: false, message: result.message, errors: result.errors };

  return { ok: true, message: result.message, data: result.data };
};
