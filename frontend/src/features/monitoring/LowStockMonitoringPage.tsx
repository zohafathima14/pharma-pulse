import { useCallback, useEffect, useMemo, useState } from 'react';
import { medicinesApi } from '../../api/endpoints/medicines';
import { reportsApi } from '../../api/endpoints/reports';
import { isApiError } from '../../api/errors';
import type {
  LowStockMedicineItemRead,
  LowStockReportResponse,
  StockHealthStatus,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import {
  DataTable,
  FilterBar,
  KpiCard,
  MaterialIcon,
  PageContainer,
  StatusBadge,
  type DataTableColumn,
} from '../../components/ui';
import { formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';
import { LowStockDetailDrawer } from './LowStockDetailDrawer';
import { STOCK_HEALTH_META } from './monitoringHelpers';

export function LowStockMonitoringPage() {
  const { hasPermission } = useAuth();
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);

  const [report, setReport] = useState<LowStockReportResponse | null>(null);
  const [categories, setCategories] = useState<string[]>([]);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<StockHealthStatus | ''>('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [includeInactive, setIncludeInactive] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [selectedItem, setSelectedItem] = useState<LowStockMedicineItemRead | null>(null);

  // Load distinct medicine categories for the category filter dropdown when permitted.
  useEffect(() => {
    if (!canReadMedicines) return;
    const controller = new AbortController();
    medicinesApi
      .list({ page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        const distinct = Array.from(
          new Set(
            res.items
              .map((m) => m.category?.trim())
              .filter((c): c is string => Boolean(c)),
          ),
        ).sort((a, b) => a.localeCompare(b));
        setCategories(distinct);
      })
      .catch(() => {
        // Non-fatal lookup failure.
      });
    return () => controller.abort();
  }, [canReadMedicines]);

  const loadReport = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await reportsApi.getLowStockReport(
          {
            search: search.trim() || undefined,
            status: statusFilter || undefined,
            category: categoryFilter || undefined,
            include_inactive: includeInactive,
            page,
            page_size: pageSize,
          },
          signal,
        );
        if (signal?.aborted) return;
        setReport(res);
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load low-stock report.');
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false);
        }
      }
    },
    [search, statusFilter, categoryFilter, includeInactive, page, pageSize, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadReport(controller.signal);
    return () => controller.abort();
  }, [loadReport]);

  const outOfStockCount = report?.out_of_stock_count ?? 0;
  const lowStockCount = report?.low_stock_count ?? 0;
  const adequateCount = report?.adequate_count ?? 0;
  const totalMedicinesCount = outOfStockCount + lowStockCount + adequateCount;

  const hasActiveFilters = Boolean(
    search.trim() || statusFilter || categoryFilter || includeInactive,
  );

  const clearFilters = () => {
    setSearch('');
    setStatusFilter('');
    setCategoryFilter('');
    setIncludeInactive(false);
    setPage(1);
  };

  const healthSegments = useMemo(() => {
    if (!report || totalMedicinesCount <= 0) return [];
    const entries = [
      {
        key: 'OUT_OF_STOCK' as const,
        label: 'Out of Stock',
        count: outOfStockCount,
        barClass: STOCK_HEALTH_META.OUT_OF_STOCK.barClass,
        dotClass: 'bg-error',
      },
      {
        key: 'LOW_STOCK' as const,
        label: 'Low Stock',
        count: lowStockCount,
        barClass: STOCK_HEALTH_META.LOW_STOCK.barClass,
        dotClass: 'bg-warning',
      },
      {
        key: 'ADEQUATE' as const,
        label: 'Adequate Stock',
        count: adequateCount,
        barClass: STOCK_HEALTH_META.ADEQUATE.barClass,
        dotClass: 'bg-success',
      },
    ];
    return entries.map((seg) => ({
      ...seg,
      pct: Math.round((seg.count / totalMedicinesCount) * 1000) / 10,
    }));
  }, [report, totalMedicinesCount, outOfStockCount, lowStockCount, adequateCount]);

  const columns = useMemo<DataTableColumn<LowStockMedicineItemRead>[]>(
    () => [
      {
        key: 'medicine',
        header: 'Medicine',
        render: (row) => (
          <div className="min-w-[160px]">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-title text-title-md text-light-on-surface">
                {row.medicine_name}
              </span>
              {!row.is_active && <StatusBadge tone="neutral">Inactive</StatusBadge>}
            </div>
            <p className="font-mono text-mono-md text-light-on-surface-variant">
              {row.medicine_code}
            </p>
          </div>
        ),
      },
      {
        key: 'category',
        header: 'Category',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant">
            {row.category || 'Uncategorized'}
          </span>
        ),
      },
      {
        key: 'available_sellable_quantity',
        header: 'Available',
        align: 'right',
        render: (row) => {
          const meta = STOCK_HEALTH_META[row.stock_status];
          return (
            <div className="whitespace-nowrap">
              <span className={`font-label text-label-sm tabular-nums block ${meta.valueClass}`}>
                {formatQuantity(row.available_sellable_quantity)}
              </span>
              <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                {row.active_sellable_batch_count} batch
                {row.active_sellable_batch_count === 1 ? '' : 'es'}
              </span>
            </div>
          );
        },
      },
      {
        key: 'reorder_level',
        header: 'Reorder',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums">
            {formatQuantity(row.reorder_level)}
          </span>
        ),
      },
      {
        key: 'target_stock',
        header: 'Target',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
            {row.target_stock !== null ? formatQuantity(row.target_stock) : '—'}
          </span>
        ),
      },
      {
        key: 'shortage_quantity',
        header: 'Shortage',
        align: 'right',
        render: (row) => (
          <span
            className={`font-label text-label-sm tabular-nums ${
              Number(row.shortage_quantity) > 0
                ? 'text-error'
                : 'text-light-on-surface-variant'
            }`}
          >
            {formatQuantity(row.shortage_quantity)}
          </span>
        ),
      },
      {
        key: 'suggested_reorder_quantity',
        header: 'Suggested',
        align: 'right',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {row.suggested_reorder_quantity !== null
              ? formatQuantity(row.suggested_reorder_quantity)
              : '—'}
          </span>
        ),
      },
      {
        key: 'stock_status',
        header: 'Health',
        render: (row) => {
          const meta = STOCK_HEALTH_META[row.stock_status];
          return (
            <StatusBadge tone={meta.tone} withDot>
              {meta.label}
            </StatusBadge>
          );
        },
      },
      {
        key: 'actions',
        header: 'Actions',
        align: 'right',
        render: (row) => (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setSelectedItem(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm"
          >
            Details
          </button>
        ),
      },
    ],
    [],
  );

  return (
    <PageContainer
      title="Low Stock Monitoring"
      subtitle="Compare eligible non-expired sellable inventory against configured medicine reorder thresholds."
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          {report && (
            <div className="inline-flex items-center gap-2 px-3 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface">
              <MaterialIcon name="calendar_today" size={16} className="text-turquoise" />
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Business Date:
              </span>
              <span className="font-label text-label-md tabular-nums">
                {formatCalendarDate(report.business_date)}
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setRefreshVersion((v) => v + 1)}
            disabled={isLoading}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container-low font-label text-label-lg transition-colors duration-state-change disabled:opacity-50"
          >
            <MaterialIcon name="refresh" size={18} className="text-turquoise" />
            <span>Refresh</span>
          </button>
        </div>
      }
    >
      {/* 3 Summary KPI Cards */}
      <section
        aria-label="Stock Health Summary Metrics"
        className="grid grid-cols-1 md:grid-cols-3 gap-4"
      >
        <KpiCard
          title="Out of Stock"
          value={report ? String(outOfStockCount) : '—'}
          icon="remove_shopping_cart"
          tone="error"
          footerLeft={<span className="text-error">0 eligible sellable units</span>}
          footerRight="Medicines"
        />
        <KpiCard
          title="Low Stock"
          value={report ? String(lowStockCount) : '—'}
          icon="production_quantity_limits"
          tone="warning"
          footerLeft={<span className="text-warning">At or below reorder level</span>}
          footerRight="Medicines"
        />
        <KpiCard
          title="Adequate Stock"
          value={report ? String(adequateCount) : '—'}
          icon="check_circle"
          tone="success"
          footerLeft={<span className="text-success">Above reorder level</span>}
          footerRight="Medicines"
        />
      </section>

      {/* Stock Health Overview Distribution */}
      {report && totalMedicinesCount > 0 && (
        <section
          aria-label="Stock Health Overview"
          className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card space-y-3"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="font-headline text-title-lg text-light-on-surface">
                Stock Health Overview
              </h2>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                Distribution across medicines using eligible sellable stock (excluding expired,
                quarantined, and blocked units).
              </p>
            </div>
            <span className="font-label text-label-md text-light-on-surface tabular-nums">
              Total: {totalMedicinesCount} medicines
            </span>
          </div>

          <div
            className="w-full h-3.5 rounded-full overflow-hidden flex bg-light-surface-container"
            role="img"
            aria-label={`Stock health breakdown across ${totalMedicinesCount} medicines`}
          >
            {healthSegments
              .filter((s) => s.count > 0)
              .map((seg) => (
                <div
                  key={seg.key}
                  className={`${seg.barClass} h-full`}
                  style={{ width: `${seg.pct}%` }}
                  title={`${seg.label}: ${seg.count} medicines (${seg.pct}%)`}
                />
              ))}
          </div>

          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-1">
            {healthSegments.map((seg) => (
              <div key={seg.key} className="flex items-center gap-2">
                <span className={`w-3 h-3 rounded-full shrink-0 ${seg.dotClass}`} aria-hidden="true" />
                <span className="font-body text-body-sm text-light-on-surface tabular-nums">
                  {`${seg.label}: ${seg.count} (${seg.pct}%)`}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Low Stock Table */}
      <DataTable<LowStockMedicineItemRead>
        columns={columns}
        rows={report?.items ?? []}
        rowKey={(row) => row.medicine_id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadReport()}
        onRowClick={(row) => setSelectedItem(row)}
        emptyIcon={hasActiveFilters ? 'search_off' : 'inventory'}
        emptyTitle={
          hasActiveFilters
            ? 'No medicines match your stock health filters'
            : 'No medicines in stock report'
        }
        emptyDescription={
          hasActiveFilters
            ? 'Try clearing search or changing the stock status / category filter.'
            : 'Active medicines and their eligible stock levels appear here.'
        }
        emptyAction={
          hasActiveFilters ? (
            <button
              type="button"
              onClick={clearFilters}
              className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
            >
              Clear Filters
            </button>
          ) : undefined
        }
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={(val) => {
              setSearch(val);
              setPage(1);
            }}
            searchPlaceholder="Search medicine name, code, or generic name..."
            searchAriaLabel="Search low-stock medicines"
            showClear={hasActiveFilters}
            onClear={clearFilters}
            filters={
              <>
                <select
                  aria-label="Filter by stock health status"
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value as StockHealthStatus | '');
                    setPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                >
                  <option value="">All Stock Health</option>
                  <option value="OUT_OF_STOCK">Out of Stock</option>
                  <option value="LOW_STOCK">Low Stock</option>
                  <option value="ADEQUATE">Adequate</option>
                </select>

                {categories.length > 0 && (
                  <select
                    aria-label="Filter by medicine category"
                    value={categoryFilter}
                    onChange={(e) => {
                      setCategoryFilter(e.target.value);
                      setPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Categories</option>
                    {categories.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                )}

                <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-light-surface-container-low border border-light-outline-variant cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeInactive}
                    onChange={(e) => {
                      setIncludeInactive(e.target.checked);
                      setPage(1);
                    }}
                    className="rounded border-light-outline text-light-primary focus:ring-turquoise"
                  />
                  <span className="font-body text-body-sm text-light-on-surface">
                    Include inactive
                  </span>
                </label>
              </>
            }
          />
        }
        pagination={
          report
            ? {
                page: report.page,
                pageSize: report.page_size,
                total: report.total,
                totalPages: report.total_pages,
                onPageChange: setPage,
                onPageSizeChange: (next) => {
                  setPageSize(next);
                  setPage(1);
                },
                pageSizeOptions: [10, 25, 50],
              }
            : undefined
        }
      />

      <LowStockDetailDrawer
        item={selectedItem}
        businessDate={report?.business_date ?? ''}
        onClose={() => setSelectedItem(null)}
      />
    </PageContainer>
  );
}
