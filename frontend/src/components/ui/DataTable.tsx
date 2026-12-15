import type { ReactNode } from 'react';
import { EmptyState } from './EmptyState';
import { ErrorState } from './ErrorState';
import { LoadingState } from './LoadingState';
import { MaterialIcon } from './MaterialIcon';
import { Pagination, type PaginationProps } from './Pagination';

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: 'left' | 'right' | 'center';
  sortKey?: string;
  headerClassName?: string;
  cellClassName?: string;
  render: (row: T) => ReactNode;
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  isLoading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyIcon?: string;
  emptyAction?: ReactNode;
  sortBy?: string;
  sortDir?: 'asc' | 'desc';
  onSortChange?: (sortKey: string) => void;
  onRowClick?: (row: T) => void;
  toolbar?: ReactNode;
  pagination?: PaginationProps;
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  isLoading = false,
  error = null,
  onRetry,
  emptyTitle = 'No Records Found',
  emptyDescription = 'Matching records will appear here once created or filtered.',
  emptyIcon = 'inventory_2',
  emptyAction,
  sortBy,
  sortDir = 'asc',
  onSortChange,
  onRowClick,
  toolbar,
  pagination,
}: DataTableProps<T>) {
  const alignClass = (align?: 'left' | 'right' | 'center') => {
    if (align === 'right') return 'text-right';
    if (align === 'center') return 'text-center';
    return 'text-left';
  };

  return (
    <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg shadow-card overflow-hidden">
      {toolbar}

      {isLoading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} onRetry={onRetry} />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={emptyIcon}
          title={emptyTitle}
          description={emptyDescription}
          action={emptyAction}
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-light-outline-variant bg-light-surface-container-low text-light-on-surface-variant">
                {columns.map((col) => {
                  const isSorted = col.sortKey && sortBy === col.sortKey;
                  return (
                    <th
                      key={col.key}
                      scope="col"
                      className={`py-3 px-3.5 font-label text-label-sm whitespace-nowrap ${alignClass(col.align)} ${col.headerClassName ?? ''}`}
                    >
                      {col.sortKey && onSortChange ? (
                        <button
                          type="button"
                          onClick={() => onSortChange(col.sortKey!)}
                          className="inline-flex items-center gap-1 hover:text-light-primary transition-colors duration-state-change"
                        >
                          <span>{col.header}</span>
                          {isSorted && (
                            <MaterialIcon
                              name={sortDir === 'asc' ? 'arrow_upward' : 'arrow_downward'}
                              size={14}
                              className="text-light-primary"
                            />
                          )}
                        </button>
                      ) : (
                        col.header
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-light-outline-variant">
              {rows.map((row) => (
                <tr
                  key={rowKey(row)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={`transition-colors duration-state-change ${
                    onRowClick
                      ? 'cursor-pointer hover:bg-light-surface-container-low/70'
                      : 'hover:bg-light-surface-container-low/40'
                  }`}
                >
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={`py-3 px-3.5 ${alignClass(col.align)} ${col.cellClassName ?? ''}`}
                    >
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!isLoading && !error && pagination && <Pagination {...pagination} />}
    </section>
  );
}
