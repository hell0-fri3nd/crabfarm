import CustomSensorStatusBadge from '@/components/custom/custom-sensor-status-badge';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

import type { SensorConnection } from '@/lib/water-sensors';

import CustomContextStatus from './custom-context-status';

import type { ContextReading } from '../types/assistant';

type CustomAssistantContextProps = {
  readings: ContextReading[];
  connection: SensorConnection;
  status: string;
};

const CustomAssistantContext = ({ readings, connection, status }: CustomAssistantContextProps) => (
  <aside aria-labelledby="assistant-sees" className="hidden min-h-0 lg:block">
    <Card className="max-h-full gap-4 overflow-y-auto rounded-2xl p-6 [scrollbar-width:thin]">
      <div className="flex flex-col gap-1">
        <h2 id="assistant-sees" className="text-base font-semibold tracking-tight">
          What it can see
        </h2>
        <CustomContextStatus connection={connection} status={status} />
      </div>
      <dl className="divide-y divide-border">
        {readings.map(({ kind, label, value, status: sensorStatus }) => (
          <div key={kind} className="flex min-h-10 items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
            <dt className="flex min-w-0 items-center gap-2 text-sm font-medium">
              {label}
              {sensorStatus && sensorStatus !== 'normal' && <CustomSensorStatusBadge status={sensorStatus} />}
            </dt>
            <dd
              className={cn(
                'shrink-0 text-sm tabular-nums',
                value ? 'font-semibold' : 'font-medium text-muted-foreground',
              )}
            >
              {value ?? 'No reading'}
            </dd>
          </div>
        ))}
      </dl>
    </Card>
  </aside>
);

export default CustomAssistantContext;
