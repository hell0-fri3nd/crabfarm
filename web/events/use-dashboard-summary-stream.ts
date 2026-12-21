'use client';

import { useDashboardSummaryStore } from '@/stores/dashboard-summary-store';
import { dashboardSummarySchema } from '@/types/dashboard-summary';

import { useEventStream } from './use-event-stream';

const DASHBOARD_STREAM_PATH = 'dashboard/stream';
const SUMMARY_EVENTS = ['dashboard.summary'] as const;

// The API sends the summary at once, then again whenever a figure changes (it re-reads PostgreSQL every 3 s)
export const useDashboardSummaryStream = () => {
  const setSummary = useDashboardSummaryStore((state) => state.setSummary);

  useEventStream({
    path: DASHBOARD_STREAM_PATH,
    events: SUMMARY_EVENTS,
    schema: dashboardSummarySchema,
    onEvent: (_, summary) => setSummary(summary),
  });
};
