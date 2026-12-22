import CustomRangeMeter from '@/components/custom/custom-range-meter';
import CustomSensorStatusBadge from '@/components/custom/custom-sensor-status-badge';
import { SENSOR_ICONS } from '@/lib/sensor-icons';
import { toWaterSensorInfos } from '@/lib/water-sensors';

import type { ChartMeter } from '../types/assistant';

type CustomWaterMetersProps = {
  meters: ChartMeter[];
};

const CustomWaterMeters = ({ meters }: CustomWaterMetersProps) => (
  <ul className="grid grid-cols-1 gap-x-8 gap-y-5 sm:grid-cols-2">
    {toWaterSensorInfos(meters).flatMap((sensor) => {
      const meter = meters.find((item) => item.sensor === sensor.kind);
      if (!meter) return [];
      const Icon = SENSOR_ICONS[sensor.kind];

      return (
        <li key={sensor.kind} className="flex min-w-0 flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-2 text-sm font-semibold">
              <Icon className="size-4 text-muted-foreground" aria-hidden />
              {sensor.label}
            </span>
            <CustomSensorStatusBadge status={meter.status} />
          </div>
          <p className="flex items-baseline gap-1.5">
            <span className="text-2xl font-semibold tracking-tight tabular-nums">
              {meter.value.toFixed(sensor.decimals)}
            </span>
            {sensor.unit && <span className="text-sm font-medium text-muted-foreground">{sensor.unit}</span>}
          </p>
          <CustomRangeMeter
            value={meter.value}
            safeMin={sensor.safe_min}
            safeMax={sensor.safe_max}
            scaleMin={sensor.scale_min}
            scaleMax={sensor.scale_max}
            status={meter.status}
          />
          <span className="text-xs text-muted-foreground tabular-nums">Normal {sensor.normal_range}</span>
        </li>
      );
    })}
  </ul>
);

export default CustomWaterMeters;
