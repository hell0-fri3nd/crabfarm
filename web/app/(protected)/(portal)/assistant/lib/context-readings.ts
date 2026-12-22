import { toFarmTime } from '@/lib/format';
import { WATER_SENSOR_DISPLAY, toReadingText, toReadingValue } from '@/lib/water-sensors';

import type { SensorConnection } from '@/lib/water-sensors';
import type { WaterSensorReading } from '@/types/water-sensor-reading';

import type { ContextReading } from '../types/assistant';

export const toContextReadings = (reading: WaterSensorReading | null, connection: SensorConnection): ContextReading[] =>
  WATER_SENSOR_DISPLAY.map((sensor) => {
    const current = connection === 'connected' ? reading : null;

    return {
      kind: sensor.kind,
      label: sensor.label,
      value: current && toReadingText(toReadingValue(current, sensor.kind), sensor),
      status: current?.statuses[sensor.kind] ?? null,
    };
  });

export const toContextStatus = (reading: WaterSensorReading | null, connection: SensorConnection) => {
  switch (connection) {
    case 'connected':
      return 'Live from the water sensors';
    case 'checking':
      return 'Listening for the water sensors…';
    case 'disconnected':
      return reading ? `No water reading since ${toFarmTime(reading.received_at)}` : 'Water sensors not connected';
    case 'offline':
      return 'Reconnecting to the live feed…';
  }
};
