'use client';

import { useDashboardSummaryStream } from '@/events/use-dashboard-summary-stream';

// Lives in the portal layout, so the sidebar's next feed stays live on every page
const CustomDashboardSummaryBridge = () => {
  useDashboardSummaryStream();
  return null;
};

export default CustomDashboardSummaryBridge;
