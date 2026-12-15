import { MaterialIcon } from './MaterialIcon';

export interface PaginationProps {
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  onPageSizeChange?: (pageSize: number) => void;
  pageSizeOptions?: number[];
  itemLabel?: string;
}

export function Pagination({
  page,
  pageSize,
  total,
  totalPages,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 25, 50],
  itemLabel = 'records',
}: PaginationProps) {
  const safeTotalPages = Math.max(1, totalPages);
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(page * pageSize, total);

  const visiblePages: number[] = [];
  const windowStart = Math.max(1, page - 2);
  const windowEnd = Math.min(safeTotalPages, windowStart + 4);
  for (let p = Math.max(1, windowEnd - 4); p <= windowEnd; p += 1) {
    visiblePages.push(p);
  }

  return (
    <div className="px-4 py-3 border-t border-light-outline-variant flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-light-surface-container-low/40">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
          {total === 0
            ? `Showing 0 ${itemLabel}`
            : `Showing ${start}–${end} of ${total} ${itemLabel}`}
        </span>
        {onPageSizeChange && (
          <label className="inline-flex items-center gap-1.5 font-body text-body-sm text-light-on-surface-variant">
            <span>Rows per page:</span>
            <select
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              className="rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-body-sm text-light-on-surface py-1 pl-2 pr-7 focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
            >
              {pageSizeOptions.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        <button
          type="button"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className="w-8 h-8 rounded-md border border-light-outline-variant bg-light-surface-container-lowest flex items-center justify-center text-light-on-surface-variant hover:bg-teal-tint disabled:opacity-40 disabled:pointer-events-none transition-colors duration-state-change"
        >
          <MaterialIcon name="chevron_left" size={18} />
        </button>

        {visiblePages.map((p) => {
          const isCurrent = p === page;
          return (
            <button
              key={p}
              type="button"
              aria-current={isCurrent ? 'page' : undefined}
              onClick={() => onPageChange(p)}
              className={`w-8 h-8 rounded-md font-label text-label-sm tabular-nums transition-colors duration-state-change ${
                isCurrent
                  ? 'bg-light-primary text-light-on-primary'
                  : 'border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-teal-tint'
              }`}
            >
              {p}
            </button>
          );
        })}

        <button
          type="button"
          aria-label="Next page"
          disabled={page >= safeTotalPages}
          onClick={() => onPageChange(page + 1)}
          className="w-8 h-8 rounded-md border border-light-outline-variant bg-light-surface-container-lowest flex items-center justify-center text-light-on-surface-variant hover:bg-teal-tint disabled:opacity-40 disabled:pointer-events-none transition-colors duration-state-change"
        >
          <MaterialIcon name="chevron_right" size={18} />
        </button>
      </div>
    </div>
  );
}
