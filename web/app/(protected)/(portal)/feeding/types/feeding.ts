import { z } from 'zod';

export const cageGroupSchema = z.object({
  id: z.string(),
  name: z.string(),
});
export type CageGroup = z.infer<typeof cageGroupSchema>;

export type FeedTarget = {
  label: string;
  cageIds: string[];
};

export const feedStatusEventSchema = z.object({
  cage_name: z.string().nullable(),
  status: z.enum(['completed', 'invalid_command']),
  received_at: z.string(),
});
export type FeedStatusEvent = z.infer<typeof feedStatusEventSchema>;
