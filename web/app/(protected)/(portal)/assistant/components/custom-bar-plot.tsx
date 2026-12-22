'use client';

import { Bar, BarChart, CartesianGrid, ReferenceLine, XAxis, YAxis } from 'recharts';

import { ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart';

import { toPlotConfig, toPlotRows, toSeriesKey } from '../lib/chart-plot';

import type { ChartPanel } from '../types/assistant';

type CustomBarPlotProps = {
  panel: ChartPanel;
};

const CustomBarPlot = ({ panel }: CustomBarPlotProps) => {
  const hasLoss = panel.series.some(({ values }) => values.some((value) => value !== null && value < 0));

  return (
    <ChartContainer config={toPlotConfig(panel)} className="aspect-auto h-44 w-full">
      <BarChart data={toPlotRows(panel)} margin={{ top: 8, right: 12, bottom: 4, left: 4 }} accessibilityLayer>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} minTickGap={4} />
        <YAxis tickLine={false} axisLine={false} width={44} />
        <ChartTooltip cursor={false} content={<ChartTooltipContent hideIndicator />} />
        {hasLoss && <ReferenceLine y={0} stroke="var(--foreground)" strokeOpacity={0.5} ifOverflow="extendDomain" />}
        {panel.series.map(({ name }, index) => (
          <Bar
            key={name}
            dataKey={toSeriesKey(index)}
            fill={`var(--color-${toSeriesKey(index)})`}
            radius={3}
            isAnimationActive={false}
          />
        ))}
      </BarChart>
    </ChartContainer>
  );
};

export default CustomBarPlot;
