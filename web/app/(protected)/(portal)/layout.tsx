import { Suspense } from 'react';

import CustomAppShell from '@/components/custom/custom-app-shell';
import CustomAppSidebar from '@/components/custom/custom-app-sidebar';
import CustomBubbles from '@/components/custom/custom-bubbles';
import CustomDashboardSummaryBridge from '@/components/custom/custom-dashboard-summary-bridge';
import CustomDeviceStatusBridge from '@/components/custom/custom-device-status-bridge';
import CustomFooter from '@/components/custom/custom-footer';
import CustomSessionGate from '@/components/custom/custom-session-gate';
import CustomTabBar from '@/components/custom/custom-tab-bar';
import CustomTopBar from '@/components/custom/custom-top-bar';
import { PREVIEW_HIGH_ALERT_COUNT } from '@/lib/preview';

import CustomPortalSidebar from './components/custom-portal-sidebar';
import CustomPortalTabBar from './components/custom-portal-tab-bar';

const PortalLayout = ({ children }: LayoutProps<'/'>) => (
  <>
    <CustomSessionGate stage="portal" />
    <CustomAppShell>
      <CustomDeviceStatusBridge />
      <CustomDashboardSummaryBridge />
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to main content
      </a>
      <Suspense fallback={<CustomAppSidebar alertCount={PREVIEW_HIGH_ALERT_COUNT} />}>
        <CustomPortalSidebar />
      </Suspense>
      <div className="relative isolate flex min-w-0 flex-1 flex-col">
        <CustomBubbles className="fixed" />
        <CustomTopBar />
        <main id="content" tabIndex={-1} className="min-h-[calc(100dvh-4rem)] flex-1 px-4 pt-6 pb-28 outline-none sm:pt-8 md:px-8 md:pb-12">
          {children}
        </main>
        <CustomFooter className="mb-20 md:mb-0 max-md:[body:has([data-fullscreen])_&]:hidden" />
        <Suspense fallback={<CustomTabBar alertCount={PREVIEW_HIGH_ALERT_COUNT} />}>
          <CustomPortalTabBar />
        </Suspense>
      </div>
    </CustomAppShell>
  </>
);

export default PortalLayout;
