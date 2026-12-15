import type { ReactNode } from 'react';
import { MaterialIcon } from './MaterialIcon';

export interface FilterBarProps {
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchAriaLabel?: string;
  filters?: ReactNode;
  actions?: ReactNode;
  onClear?: () => void;
  showClear?: boolean;
}

export function FilterBar({
  searchValue,
  onSearchChange,
  searchPlaceholder = 'Search...',
  searchAriaLabel = 'Search table',
  filters,
  actions,
  onClear,
  showClear = false,
}: FilterBarProps) {
  return (
    <div className="p-4 sm:p-5 border-b border-light-outline-variant space-y-3 bg-light-surface-container-lowest">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        {onSearchChange !== undefined && (
          <div className="relative flex-1 max-w-md">
            <MaterialIcon
              name="search"
              size={18}
              className="text-turquoise absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            />
            <input
              type="search"
              value={searchValue ?? ''}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              aria-label={searchAriaLabel}
              className="w-full pl-9 pr-3 py-2 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:bg-light-surface-container-lowest focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
            />
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2.5">
          {filters}
          {showClear && onClear && (
            <button
              type="button"
              onClick={onClear}
              className="px-3 py-1.5 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface-variant hover:bg-teal-tint hover:text-on-teal-tint font-label text-label-sm transition-colors duration-state-change"
            >
              Clear Filters
            </button>
          )}
          {actions}
        </div>
      </div>
    </div>
  );
}
