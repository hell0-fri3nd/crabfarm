import { create } from 'zustand';

import type { DashboardSummary } from '@/types/dashboard-summary';

type DashboardSummaryState = {
  summary: DashboardSummary | undefined;
  setSummary: (summary: DashboardSummary) => void;
};

// Filled by the portal-wide `dashboard.summary` stream, so the sidebar and the Dashboard share one connection
export const useDashboardSummaryStore = create<DashboardSummaryState>((set) => ({
  summary: undefined,
  setSummary: (summary) => set({ summary }),
}));
