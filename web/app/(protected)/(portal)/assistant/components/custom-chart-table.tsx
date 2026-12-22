import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

import type { ChartTable } from '../types/assistant';

type CustomChartTableProps = {
  table: ChartTable;
  title: string;
};

const CustomChartTable = ({ table, title }: CustomChartTableProps) => (
  <div className="flex min-w-0 flex-col gap-2">
    <div
      role="region"
      aria-label={`${title}, as a table`}
      tabIndex={0}
      className="max-h-96 overflow-y-auto rounded-lg border border-border outline-none [scrollbar-width:thin] focus-visible:ring-3 focus-visible:ring-ring/50"
    >
      <Table className="tabular-nums">
        <TableHeader className="bg-muted/60">
          <TableRow>
            {table.columns.map((column) => (
              <TableHead key={column} className="whitespace-nowrap">
                {column}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {table.rows.map((row, rowIndex) => (
            // Rows carry no id and never reorder, so their position is the only stable key
            <TableRow key={rowIndex}>
              {table.columns.map((column, columnIndex) => (
                <TableCell key={column} className="whitespace-nowrap">
                  {row[columnIndex] ?? '—'}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
    {table.note && <p className="text-xs text-muted-foreground">{table.note}</p>}
  </div>
);

export default CustomChartTable;
