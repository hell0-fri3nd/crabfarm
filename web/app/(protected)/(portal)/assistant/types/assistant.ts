import { z } from 'zod';

import { chatKindSchema } from '@/types/assistant-chat';
import { sensorKindSchema, sensorStatusSchema } from '@/types/sensor';
import { waterSensorThresholdSchema } from '@/types/water-sensor-threshold';

const proposalBaseSchema = z.object({
  id: z.string(),
  title: z.string(),
  detail: z.string(),
  confirm_title: z.string(),
  confirm_body: z.string(),
  confirm_label: z.string(),
  pending_label: z.string(),
  success_title: z.string(),
});

export const actionProposalSchema = z.discriminatedUnion('kind', [
  proposalBaseSchema.extend({
    kind: z.literal('feed'),
    cage_ids: z.array(z.uuid()).min(1),
    cage_names: z.array(z.string()).default([]),
  }),
  proposalBaseSchema.extend({
    kind: z.literal('schedule_switch'),
    schedule_id: z.uuid(),
    is_enabled: z.boolean(),
  }),
  proposalBaseSchema.extend({
    kind: z.literal('cage_switch'),
    cage_id: z.uuid(),
    is_enabled: z.boolean(),
  }),
]);
export type ActionProposal = z.infer<typeof actionProposalSchema>;
export type ProposalKind = ActionProposal['kind'];

export const chartViewSchema = z.enum(['chart', 'table']);
export type ChartView = z.infer<typeof chartViewSchema>;

const chartSeriesSchema = z.object({
  name: z.string(),
  style: z.enum(['solid', 'dashed']).default('solid'),
  values: z.array(z.number().nullable()),
});
export type ChartSeries = z.infer<typeof chartSeriesSchema>;

// The API leaves null fields out of every event, so a missing limit reads as "no limit on that side"
const chartBandSchema = z.object({
  min: z.number().nullable().default(null),
  max: z.number().nullable().default(null),
});

export const chartPanelSchema = z.object({
  mark: z.enum(['line', 'bar']),
  title: z.string(),
  summary: z.string(),
  unit: z.string().default(''),
  labels: z.array(z.string()),
  series: z.array(chartSeriesSchema).min(1),
  band: chartBandSchema.optional(),
  statuses: z.array(sensorStatusSchema).optional(),
});
export type ChartPanel = z.infer<typeof chartPanelSchema>;

export const chartMeterSchema = waterSensorThresholdSchema.extend({
  normal_min: z.number().nullable().default(null),
  normal_max: z.number().nullable().default(null),
  value: z.number(),
  status: sensorStatusSchema,
});
export type ChartMeter = z.infer<typeof chartMeterSchema>;

export const chartTableSchema = z.object({
  columns: z.array(z.string()),
  rows: z.array(z.array(z.string())),
  note: z.string().optional(),
});
export type ChartTable = z.infer<typeof chartTableSchema>;

const chartBaseSchema = z.object({
  id: z.string(),
  view: chartViewSchema.default('chart'),
  title: z.string(),
  table: chartTableSchema,
});

export const assistantChartSchema = z.discriminatedUnion('kind', [
  chartBaseSchema.extend({ kind: z.literal('series'), panels: z.array(chartPanelSchema).min(1) }),
  chartBaseSchema.extend({ kind: z.literal('meters'), meters: z.array(chartMeterSchema).min(1) }),
]);
export type AssistantChart = z.infer<typeof assistantChartSchema>;

export const assistantEventSchema = z.discriminatedUnion('event', [
  z.object({ event: z.literal('thread'), data: z.object({ thread_id: z.uuid() }) }),
  z.object({ event: z.literal('tool'), data: z.object({ name: z.string(), label: z.string() }) }),
  z.object({ event: z.literal('token'), data: z.object({ content: z.string() }) }),
  z.object({ event: z.literal('proposal'), data: actionProposalSchema }),
  z.object({ event: z.literal('chart'), data: assistantChartSchema }),
  z.object({ event: z.literal('suggestions'), data: z.object({ questions: z.array(z.string()) }) }),
  z.object({ event: z.literal('done'), data: z.object({}) }),
  z.object({ event: z.literal('error'), data: z.object({ detail: z.string() }) }),
]);
export type AssistantEvent = z.infer<typeof assistantEventSchema>;

export const answerStatusSchema = z.enum(['streaming', 'done', 'stopped', 'error']);
export type AnswerStatus = z.infer<typeof answerStatusSchema>;

export const questionMessageSchema = z.object({
  id: z.string(),
  role: z.literal('user'),
  text: z.string(),
});
export type QuestionMessage = z.infer<typeof questionMessageSchema>;

export const proposalOutcomeSchema = z.enum(['dismissed', 'sent', 'done']);
export type ProposalOutcome = z.infer<typeof proposalOutcomeSchema>;

export const answerMessageSchema = z.object({
  id: z.string(),
  role: z.literal('assistant'),
  kind: chatKindSchema,
  question: z.string(),
  text: z.string(),
  reading: z.string().nullable(),
  sources: z.array(z.string()),
  proposals: z.array(actionProposalSchema),
  // Chats saved before charts existed have none
  charts: z.array(assistantChartSchema).default([]),
  outcomes: z.record(z.string(), proposalOutcomeSchema),
  suggestions: z.array(z.string()),
  status: answerStatusSchema,
  error: z.string().nullable(),
});
export type AnswerMessage = z.infer<typeof answerMessageSchema>;

export const chatMessageSchema = z.discriminatedUnion('role', [questionMessageSchema, answerMessageSchema]);
export type ChatMessage = z.infer<typeof chatMessageSchema>;

export const savedChatSchema = z.object({
  ownerId: z.uuid().nullable(),
  threadId: z.uuid().nullable(),
  messages: z.array(chatMessageSchema),
});
export type SavedChat = z.infer<typeof savedChatSchema>;

export const contextReadingSchema = z.object({
  kind: sensorKindSchema,
  label: z.string(),
  value: z.string().nullable(),
  status: sensorStatusSchema.nullable(),
});
export type ContextReading = z.infer<typeof contextReadingSchema>;
