import { cn } from '@/lib/utils';

import type { SensorConnection } from '@/lib/water-sensors';

type CustomContextStatusProps = {
  connection: SensorConnection;
  status: string;
};

const CONNECTION_DOT = {
  checking: 'bg-muted-foreground',
  connected: 'bg-primary motion-safe:animate-pulse',
  disconnected: 'bg-warning',
  offline: 'bg-destructive',
} as const satisfies Record<SensorConnection, string>;

const CustomContextStatus = ({ connection, status }: CustomContextStatusProps) => (
  <p className="flex items-center gap-2 text-sm text-muted-foreground">
    <span aria-hidden className={cn('size-2 shrink-0 rounded-full', CONNECTION_DOT[connection])} />
    {status}
  </p>
);

export default CustomContextStatus;
