import CustomBarPlot from './custom-bar-plot';
import CustomLinePlot from './custom-line-plot';

import type { ChartPanel } from '../types/assistant';

type CustomChartPanelProps = {
  panel: ChartPanel;
  className?: string;
};

const CustomChartPanel = ({ panel, className }: CustomChartPanelProps) => (
  <figure className={className}>
    <figcaption className="mb-3 flex flex-col gap-1">
      <span className="text-sm font-semibold">{panel.title}</span>
      <span className="text-sm text-muted-foreground tabular-nums">{panel.summary}</span>
    </figcaption>
    {panel.mark === 'bar' ? <CustomBarPlot panel={panel} /> : <CustomLinePlot panel={panel} />}
  </figure>
);

export default CustomChartPanel;
