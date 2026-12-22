'use client';

import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceDot, XAxis, YAxis } from 'recharts';

import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart';

import { toBandEdges, toDaysAhead, toFlaggedPoints, toPlotConfig, toPlotRows, toSeriesKey } from '../lib/chart-plot';

import type { ChartPanel } from '../types/assistant';

type CustomLinePlotProps = {
  panel: ChartPanel;
};

const FLAG_DOTS = {
  warning: { fill: 'var(--card)', stroke: 'var(--warning)' },
  danger: { fill: 'var(--destructive)', stroke: 'var(--destructive)' },
} as const;

const CustomLinePlot = ({ panel }: CustomLinePlotProps) => {
  const { series, statuses } = panel;
  const daysAhead = toDaysAhead(panel);
  const bandEdges = toBandEdges(panel);

  return (
    <ChartContainer config={toPlotConfig(panel)} className="aspect-auto h-44 w-full">
      <LineChart data={toPlotRows(panel)} margin={{ top: 8, right: 12, bottom: 4, left: 4 }} accessibilityLayer>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} minTickGap={24} />
        <YAxis tickLine={false} axisLine={false} width={44} domain={['auto', 'auto']} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" />} />
        {bandEdges && (
          <ReferenceArea
            y1={bandEdges.y1}
            y2={bandEdges.y2}
            fill="var(--primary)"
            fillOpacity={0.14}
            stroke="none"
            ifOverflow="extendDomain"
          />
        )}
        {daysAhead && (
          <ReferenceArea
            x1={daysAhead.first}
            x2={daysAhead.last}
            fill="var(--muted-foreground)"
            fillOpacity={0.08}
            strokeOpacity={0}
          />
        )}
        {series.map(({ name, style }, index) => {
          const color = `var(--color-${toSeriesKey(index)})`;
          const isDashed = style === 'dashed';

          return (
            <Line
              key={name}
              dataKey={toSeriesKey(index)}
              type="linear"
              stroke={color}
              strokeWidth={2}
              strokeDasharray={isDashed ? '6 5' : undefined}
              dot={
                !statuses && {
                  r: 3.5,
                  fill: isDashed ? 'var(--card)' : color,
                  stroke: isDashed ? color : 'var(--card)',
                  strokeWidth: 2,
                  strokeDasharray: '0',
                }
              }
              activeDot={{ r: 4.5 }}
              connectNulls
              isAnimationActive={false}
            />
          );
        })}
        {toFlaggedPoints(panel).map(({ status, label, value }) => (
          <ReferenceDot key={label} x={label} y={value} r={4} strokeWidth={2} {...FLAG_DOTS[status]} />
        ))}
      </LineChart>
    </ChartContainer>
  );
};

export default CustomLinePlot;
