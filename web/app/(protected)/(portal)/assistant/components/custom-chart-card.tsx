'use client';

import { useState } from 'react';
import { ChartLine, Rows3 } from 'lucide-react';

import CustomCardHeading from '@/components/custom/custom-card-heading';
import CustomLegendSwatch from '@/components/custom/custom-legend-swatch';
import { Card, CardContent } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { cn } from '@/lib/utils';

import CustomChartPanel from './custom-chart-panel';
import CustomChartTable from './custom-chart-table';
import CustomWaterMeters from './custom-water-meters';
import { chartViewSchema } from '../types/assistant';

import type { AssistantChart, ChartPanel, ChartView } from '../types/assistant';

type CustomChartCardProps = {
  chart: AssistantChart;
};

const toLegend = (panels: ChartPanel[]) => {
  const lines = panels.flatMap(({ series }) => series);
  const names = [...new Set(lines.map(({ name }) => name))];
  return lines.some(({ style }) => style === 'dashed')
    ? names.flatMap((name) => lines.find((line) => line.name === name) ?? [])
    : [];
};

const CustomChartCard = ({ chart }: CustomChartCardProps) => {
  const [view, setView] = useState<ChartView>(chart.view);
  const panels = chart.kind === 'series' ? chart.panels : [];
  const legend = toLegend(panels);

  const handleViewChange = (value: string) => {
    const parsed = chartViewSchema.safeParse(value);
    if (parsed.success) setView(parsed.data);
  };

  return (
    <Card className="w-full max-w-3xl gap-4 rounded-xl py-4 shadow-none sm:py-5">
      <CustomCardHeading
        title={chart.title}
        className="sm:items-center sm:px-5"
        actions={
          <ToggleGroup
            type="single"
            variant="outline"
            value={view}
            onValueChange={handleViewChange}
            aria-label={`Show ${chart.title} as`}
            className="h-11 w-full bg-card sm:w-auto md:h-9"
          >
            <ToggleGroupItem value="chart" className="h-11 flex-1 px-3 sm:flex-none md:h-9">
              <ChartLine aria-hidden />
              Chart
            </ToggleGroupItem>
            <ToggleGroupItem value="table" className="h-11 flex-1 px-3 sm:flex-none md:h-9">
              <Rows3 aria-hidden />
              Table
            </ToggleGroupItem>
          </ToggleGroup>
        }
      />
      <CardContent className="flex min-w-0 flex-col gap-4 px-4 sm:px-5">
        {view === 'table' && <CustomChartTable table={chart.table} title={chart.title} />}
        {view === 'chart' && chart.kind === 'meters' && <CustomWaterMeters meters={chart.meters} />}
        {view === 'chart' && chart.kind === 'series' && (
          <div className="grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2">
            {panels.map((panel) => (
              <CustomChartPanel
                key={panel.title}
                panel={panel}
                className={cn('min-w-0', panels.length === 1 && 'sm:col-span-2')}
              />
            ))}
          </div>
        )}
        {view === 'chart' && legend.length > 0 && (
          <ul className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-muted-foreground">
            {legend.map(({ name, style }) => (
              <li key={name} className="flex items-center gap-2">
                <CustomLegendSwatch isDashed={style === 'dashed'} />
                {name}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
};

export default CustomChartCard;
