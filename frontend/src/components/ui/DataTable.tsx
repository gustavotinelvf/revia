import type { ReactNode } from "react";

export type ColumnAlign = "left" | "right";

export interface DataTableColumn<TRow> {
  readonly id: string;
  readonly header: string;
  readonly align?: ColumnAlign;
  readonly monospace?: boolean;
  readonly muted?: boolean;
  readonly render: (row: TRow) => ReactNode;
}

export interface DataTableProps<TRow> {
  readonly columns: readonly DataTableColumn<TRow>[];
  readonly rows: readonly TRow[];
  readonly getRowKey: (row: TRow) => string;
  readonly emptyMessage: string;
  readonly isTotalRow?: (row: TRow) => boolean;
  readonly caption?: string;
}

export function DataTable<TRow>({
  columns,
  rows,
  getRowKey,
  emptyMessage,
  isTotalRow,
  caption,
}: DataTableProps<TRow>) {
  return (
    <div className="data-table-wrap">
      <table className="data-table">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((column) => {
              const align = column.align ?? "left";
              return (
                <th
                  key={column.id}
                  scope="col"
                  className={`data-table__cell--${align}`}
                >
                  {column.header}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="data-table__empty">
                {emptyMessage}
              </td>
            </tr>
          ) : (
            rows.map((row) => {
              const totalClass = isTotalRow?.(row)
                ? "data-table__row--total"
                : undefined;
              return (
                <tr key={getRowKey(row)} className={totalClass}>
                  {columns.map((column) => {
                    const align = column.align ?? "left";
                    const classes = [`data-table__cell--${align}`];
                    if (column.monospace) {
                      classes.push("data-table__cell--mono");
                    }
                    if (column.muted) {
                      classes.push("data-table__cell--muted");
                    }
                    return (
                      <td key={column.id} className={classes.join(" ")}>
                        {column.render(row)}
                      </td>
                    );
                  })}
                </tr>
              );
            })
          )}
        </tbody>
      </table>
    </div>
  );
}
