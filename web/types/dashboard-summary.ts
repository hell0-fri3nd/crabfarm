import { z } from 'zod';

export const nextFeedSchema = z.object({
  schedule_name: z.string(),
  feed_time: z.string(),
  at: z.string(),
  day_offset: z.number().int().nonnegative(),
});
export type NextFeed = z.infer<typeof nextFeedSchema>;

// GET /dashboard/summary and each `dashboard.summary` SSE event (api system/dashboard)
export const dashboardSummarySchema = z.object({
  crabs_logged_today: z.number().int().nonnegative(),
  crabs_total: z.number().int().nonnegative(),
  next_feed: nextFeedSchema.nullable(),
});
export type DashboardSummary = z.infer<typeof dashboardSummarySchema>;
