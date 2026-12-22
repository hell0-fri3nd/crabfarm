import { z } from 'zod';

export const chatPromptSchema = z
  .string()
  .trim()
  .min(1, 'Type a question first.')
  .max(2000, 'Keep it under 2,000 characters.');

export const chatKindSchema = z.enum(['question', 'briefing']);
export type ChatKind = z.infer<typeof chatKindSchema>;

// A briefing is the assistant's opening recommendations, so it carries no message
export const chatRequestSchema = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('question'), message: chatPromptSchema, thread_id: z.uuid().nullable() }),
  z.object({ kind: z.literal('briefing'), thread_id: z.uuid().nullable() }),
]);
export type ChatRequest = z.infer<typeof chatRequestSchema>;
