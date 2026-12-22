import CustomSensorStatusBadge from '@/components/custom/custom-sensor-status-badge';
import { cn } from '@/lib/utils';

import type { ContextReading } from '../types/assistant';

type CustomContextChipsProps = {
  readings: ContextReading[];
};

const CustomContextChips = ({ readings }: CustomContextChipsProps) => (
  <ul
    aria-label="Readings the assistant can see"
    className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none] [mask-image:linear-gradient(to_right,black_85%,transparent)] sm:mx-0 sm:px-0"
  >
    {readings.map(({ kind, label, value, status }) => (
      <li
        key={kind}
        className={cn(
          'flex shrink-0 items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-sm whitespace-nowrap',
          status === 'danger' && 'border-destructive/50',
        )}
      >
        <span className="text-muted-foreground">{label}</span>
        <span className={cn('tabular-nums', value ? 'font-semibold' : 'text-muted-foreground')}>
          {value ?? 'No reading'}
        </span>
        {status && status !== 'normal' && <CustomSensorStatusBadge status={status} />}
      </li>
    ))}
  </ul>
);

export default CustomContextChips;
