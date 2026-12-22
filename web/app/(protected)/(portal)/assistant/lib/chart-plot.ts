import type { ChartConfig } from '@/components/ui/chart';

import type { ChartPanel } from '../types/assistant';

export type PlotRow = Record<string, string | number | null>;

const SERIES_COLORS = {
  solid: 'var(--primary)',
  dashed: 'var(--muted-foreground)',
} as const;

export const toSeriesKey = (index: number) => `series${index}`;

export const toPlotRows = ({ labels, series }: ChartPanel): PlotRow[] =>
  labels.map((label, point) => ({
    label,
    ...Object.fromEntries(series.map(({ values }, index) => [toSeriesKey(index), values[point] ?? null])),
  }));

// A sensor's line sits on the green normal band, so it takes the text colour to stay readable
export const toPlotConfig = ({ series, statuses }: ChartPanel): ChartConfig =>
  Object.fromEntries(
    series.map(({ name, style }, index) => [
      toSeriesKey(index),
      { label: name, color: statuses ? 'var(--foreground)' : SERIES_COLORS[style] },
    ]),
  );

// Recharts runs a missing y1 to the top of the plot and a missing y2 to the bottom, so the upper edge goes in y1
export const toBandEdges = ({ band }: ChartPanel) =>
  band && (band.min !== null || band.max !== null) ? { y1: band.max ?? undefined, y2: band.min ?? undefined } : null;

export const toDaysAhead = ({ labels, series }: ChartPanel) => {
  const actual = series.find(({ style }) => style === 'solid');
  if (!actual || !series.some(({ style }) => style === 'dashed')) return null;

  const first = labels[actual.values.findLastIndex((value) => value !== null) + 1];
  const last = labels.at(-1);
  return first === undefined || last === undefined ? null : { first, last };
};

export const toFlaggedPoints = ({ labels, series, statuses }: ChartPanel) =>
  (statuses ?? []).flatMap((status, point) => {
    const label = labels[point];
    const value = series[0]?.values[point];
    return status === 'normal' || label === undefined || typeof value !== 'number' ? [] : [{ status, label, value }];
  });
