import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { batchesApi } from '../../api/endpoints/batches';
import { medicinesApi } from '../../api/endpoints/medicines';
import { reportsApi } from '../../api/endpoints/reports';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { isApiError } from '../../api/errors';
import type {
  BatchRead,
  ExpiryAlertItemRead,
  ExpiryCategory,
  ExpiryReportResponse,
  MedicineRead,
  SupplierRead,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import {
  DataTable,
  FilterBar,
  KpiCard,
  MaterialIcon,
  PageContainer,
  StatusBadge,
  useToast,
  type DataTableColumn,
} from '../../components/ui';
import { formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';
import { BatchDetailDrawer } from '../inventory/BatchDetailDrawer';
import { BATCH_STATUS_META } from '../inventory/inventoryHelpers';
import {
  EXPIRY_CATEGORY_META,
  formatDaysRemainingLabel,
  formatDaysRemainingSubtext,
} from './monitoringHelpers';

export function ExpiryMonitoringPage() {
  const { hasPermission } = useAuth();
  const { showToast } = useToast();

  const canReadBatches = hasPermission(PERMISSIONS.BATCHES_READ);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadSuppliers = hasPermission(PERMISSIONS.SUPPLIERS_READ);

  const [report, setReport] = useState<ExpiryReportResponse | null>(null);
  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierRead[]>([]);

  const [categoryFilter, setCategoryFilter] = useState<ExpiryCategory | ''>('');
  const [medicineFilter, setMedicineFilter] = useState('');
  const [includeSafe, setIncludeSafe] = useState(true);
  const [includeZeroStock, setIncludeZeroStock] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [drawerBatch, setDrawerBatch] = useState<BatchRead | null>(null);
  const [loadingBatchId, setLoadingBatchId] = useState<string | null>(null);

  // Load lookup tables for medicine filtering and drawer context.
  useEffect(() => {
    const controller = new AbortController();

    async function loadLookups() {
      if (canReadMedicines) {
        try {
          const first = await medicinesApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          if (!controller.signal.aborted) {
            setMedicines(first.items);
          }
        } catch {
          // Non-fatal lookup failure.
        }
      }
      if (canReadSuppliers) {
        try {
          const first = await suppliersApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          if (!controller.signal.aborted) {
            setSuppliers(first.items);
          }
        } catch {
          // Non-fatal lookup failure.
        }
      }
    }

    void loadLookups();
    return () => controller.abort();
  }, [canReadMedicines, canReadSuppliers]);

  const loadReport = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await reportsApi.getExpiryReport(
          {
            category: categoryFilter || undefined,
            medicine_id: medicineFilter || undefined,
            include_safe: includeSafe,
            include_zero_stock: includeZeroStock,
            page,
            page_size: pageSize,
          },
          signal,
        );
        if (signal?.aborted) return;
        setReport(res);
      } catch (err) {
        if (signal?.aborted) return;
        setError(
          isApiError(err) ? err.message : 'Unable to load expiry monitoring report.',
        );
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false);
        }
      }
    },
    [categoryFilter, medicineFilter, includeSafe, includeZeroStock, page, pageSize, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadReport(controller.signal);
    return () => controller.abort();
  }, [loadReport]);

  const medicineMap = useMemo(() => {
    const map: Record<string, MedicineRead> = {};
    for (const m of medicines) map[m.id] = m;
    return map;
  }, [medicines]);

  const supplierMap = useMemo(() => {
    const map: Record<string, SupplierRead> = {};
    for (const s of suppliers) map[s.id] = s;
    return map;
  }, [suppliers]);

  const openBatchDetails = useCallback(
    async (item: ExpiryAlertItemRead) => {
      if (!canReadBatches) return;
      setLoadingBatchId(item.batch_id);
      try {
        const batch = await batchesApi.getById(item.batch_id);
        setDrawerBatch(batch);
      } catch (err) {
        showToast({
          title: isApiError(err) ? err.message : 'Unable to load batch details.',
          variant: 'error',
        });
      } finally {
        setLoadingBatchId(null);
      }
    },
    [canReadBatches, showToast],
  );

  const urgentDays = report?.thresholds.urgent_days ?? 7;
  const warningDays = report?.thresholds.warning_days ?? 30;
  const upcomingDays = report?.thresholds.upcoming_days ?? 90;

  const counts = report?.counts;
  const totalTrackedBatches = counts
    ? counts.expired_with_stock_count +
      counts.urgent_count +
      counts.warning_count +
      counts.upcoming_count +
      counts.safe_count
    : 0;

  const hasActiveFilters = Boolean(
    categoryFilter || medicineFilter || !includeSafe || includeZeroStock,
  );

  const clearFilters = () => {
    setCategoryFilter('');
    setMedicineFilter('');
    setIncludeSafe(true);
    setIncludeZeroStock(false);
    setPage(1);
  };

  const columns = useMemo<DataTableColumn<ExpiryAlertItemRead>[]>(() => {
    const cols: DataTableColumn<ExpiryAlertItemRead>[] = [
      {
        key: 'medicine',
        header: 'Medicine',
        render: (row) => (
          <div className="min-w-[150px]">
            <p className="font-title text-title-md text-light-on-surface">{row.medicine_name}</p>
            <p className="font-mono text-mono-md text-light-on-surface-variant">
              {row.medicine_code}
            </p>
          </div>
        ),
      },
      {
        key: 'batch_number',
        header: 'Batch #',
        render: (row) => (
          <div className="space-y-0.5">
            <span className="font-mono text-mono-md text-light-on-surface tabular-nums block">
              {row.batch_number}
            </span>
            <StatusBadge tone={BATCH_STATUS_META[row.batch_status].tone}>
              {BATCH_STATUS_META[row.batch_status].label}
            </StatusBadge>
          </div>
        ),
      },
      {
        key: 'expiry_date',
        header: 'Expiry Date',
        render: (row) => {
          const meta = EXPIRY_CATEGORY_META[row.expiry_category];
          return (
            <div className="whitespace-nowrap">
              <span className={`font-body text-body-sm tabular-nums block ${meta.dateClass}`}>
                {formatCalendarDate(row.expiry_date)}
              </span>
              <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                {formatDaysRemainingSubtext(row.days_remaining)}
              </span>
            </div>
          );
        },
      },
      {
        key: 'days_remaining',
        header: 'Days',
        align: 'right',
        render: (row) => {
          const meta = EXPIRY_CATEGORY_META[row.expiry_category];
          return (
            <span className={`font-label text-label-sm tabular-nums ${meta.dateClass}`}>
              {formatDaysRemainingLabel(row.days_remaining)}
            </span>
          );
        },
      },
      {
        key: 'sellable_quantity',
        header: 'Sellable',
        align: 'right',
        render: (row) => (
          <span className="inline-flex items-center px-2 py-0.5 rounded bg-success-container/70 text-on-success-container font-label text-label-sm tabular-nums">
            {formatQuantity(row.sellable_quantity)}
          </span>
        ),
      },
      {
        key: 'quarantined_quantity',
        header: 'Quarantined',
        align: 'right',
        render: (row) => (
          <span
            className={
              Number(row.quarantined_quantity) > 0
                ? 'inline-flex items-center px-2 py-0.5 rounded bg-warning-container/80 text-on-warning-container font-label text-label-sm tabular-nums'
                : 'font-body text-body-sm text-light-on-surface-variant tabular-nums'
            }
          >
            {formatQuantity(row.quarantined_quantity)}
          </span>
        ),
      },
      {
        key: 'blocked_quantity',
        header: 'Blocked',
        align: 'right',
        render: (row) => (
          <span
            className={
              Number(row.blocked_quantity) > 0
                ? 'inline-flex items-center px-2 py-0.5 rounded bg-error-container/80 text-on-error-container font-label text-label-sm tabular-nums'
                : 'font-body text-body-sm text-light-on-surface-variant tabular-nums'
            }
          >
            {formatQuantity(row.blocked_quantity)}
          </span>
        ),
      },
      {
        key: 'expiry_category',
        header: 'Category',
        render: (row) => {
          const meta = EXPIRY_CATEGORY_META[row.expiry_category];
          return (
            <StatusBadge tone={meta.tone} withDot>
              {row.expiry_category === 'CRITICAL' ? 'Expired' : meta.label}
            </StatusBadge>
          );
        },
      },
    ];

    if (canReadBatches) {
      cols.push({
        key: 'actions',
        header: 'Actions',
        align: 'right',
        render: (row) => (
          <button
            type="button"
            disabled={loadingBatchId === row.batch_id}
            onClick={(e) => {
              e.stopPropagation();
              void openBatchDetails(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm disabled:opacity-50"
          >
            {loadingBatchId === row.batch_id ? 'Loading...' : 'Details'}
          </button>
        ),
      });
    }

    return cols;
  }, [canReadBatches, loadingBatchId, openBatchDetails]);

  const distributionSegments = useMemo(() => {
    if (!counts || totalTrackedBatches <= 0) return [];
    const items = [
      {
        key: 'CRITICAL' as const,
        label: 'Expired',
        count: counts.expired_with_stock_count,
        barClass: EXPIRY_CATEGORY_META.CRITICAL.barClass,
        dotClass: 'bg-error',
      },
      {
        key: 'URGENT' as const,
        label: `Urgent (0–${urgentDays}d)`,
        count: counts.urgent_count,
        barClass: EXPIRY_CATEGORY_META.URGENT.barClass,
        dotClass: 'bg-warning',
      },
      {
        key: 'WARNING' as const,
        label: `Warning (${urgentDays + 1}–${warningDays}d)`,
        count: counts.warning_count,
        barClass: EXPIRY_CATEGORY_META.WARNING.barClass,
        dotClass: 'bg-warning-container border border-warning',
      },
      {
        key: 'UPCOMING' as const,
        label: `Upcoming (${warningDays + 1}–${upcomingDays}d)`,
        count: counts.upcoming_count,
        barClass: EXPIRY_CATEGORY_META.UPCOMING.barClass,
        dotClass: 'bg-turquoise',
      },
      {
        key: 'SAFE' as const,
        label: `Safe (>${upcomingDays}d)`,
        count: counts.safe_count,
        barClass: EXPIRY_CATEGORY_META.SAFE.barClass,
        dotClass: 'bg-success',
      },
    ];
    return items.map((seg) => ({
      ...seg,
      pct: Math.round((seg.count / totalTrackedBatches) * 1000) / 10,
    }));
  }, [counts, totalTrackedBatches, urgentDays, warningDays, upcomingDays]);

  return (
    <PageContainer
      title="Expiry Monitoring"
      subtitle="Identify expired batches and monitor upcoming expiry windows using pharmacy business date."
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
      {/* 4 Summary KPI Cards */}
      <section
        aria-label="Expiry Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <KpiCard
          title="Expired Batches"
          value={counts ? String(counts.expired_with_stock_count) : '—'}
          icon="gpp_maybe"
          tone="error"
          footerLeft={<span className="text-error">Past business date</span>}
          footerRight={
            counts && counts.zero_stock_expired_count > 0
              ? `${counts.zero_stock_expired_count} zero-stock`
              : 'Batches with stock'
          }
        />
        <KpiCard
          title={`Urgent: 0–${urgentDays} Days`}
          value={counts ? String(counts.urgent_count) : '—'}
          icon="priority_high"
          tone="warning"
          footerLeft={<span className="text-warning">Includes due today</span>}
          footerRight="Batches"
        />
        <KpiCard
          title={`Warning: ${urgentDays + 1}–${warningDays} Days`}
          value={counts ? String(counts.warning_count) : '—'}
          icon="schedule"
          tone="warning"
          footerLeft={<span className="text-warning">FEFO priority</span>}
          footerRight="Batches"
        />
        <KpiCard
          title={`Upcoming: ${warningDays + 1}–${upcomingDays} Days`}
          value={counts ? String(counts.upcoming_count) : '—'}
          icon="event_upcoming"
          tone="teal"
          footerLeft={<span className="text-turquoise">Monitor window</span>}
          footerRight={counts ? `${counts.safe_count} safe batches` : 'Batches'}
        />
      </section>

      {/* Batch Expiry Distribution */}
      {totalTrackedBatches > 0 && (
        <section
          aria-label="Batch Expiry Distribution"
          className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card space-y-3"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h2 className="font-headline text-title-lg text-light-on-surface">
                Batch Expiry Distribution
              </h2>
              <p className="font-body text-body-sm text-light-on-surface-variant">
                Tracked non-zero stock batches across configured expiry windows.
              </p>
            </div>
            <span className="font-label text-label-md text-light-on-surface tabular-nums">
              Total: {totalTrackedBatches} batches
            </span>
          </div>

          <div
            className="w-full h-3.5 rounded-full overflow-hidden flex bg-light-surface-container"
            role="img"
            aria-label={`Batch expiry distribution across ${totalTrackedBatches} batches`}
          >
            {distributionSegments
              .filter((s) => s.count > 0)
              .map((seg) => (
                <div
                  key={seg.key}
                  className={`${seg.barClass} h-full`}
                  style={{ width: `${seg.pct}%` }}
                  title={`${seg.label}: ${seg.count} batches`}
                />
              ))}
          </div>

          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-1">
            {distributionSegments.map((seg) => (
              <div key={seg.key} className="flex items-center gap-2">
                <span className={`w-3 h-3 rounded-full shrink-0 ${seg.dotClass}`} aria-hidden="true" />
                <span className="font-body text-body-sm text-light-on-surface tabular-nums">
                  {seg.label}: {seg.count}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Dedicated Expired Stock Section */}
      {report && report.expired_stock.length > 0 && (
        <section
          aria-label="Expired Stock Warning Section"
          className="bg-light-surface-container-lowest border border-error rounded-lg shadow-card overflow-hidden"
        >
          <div className="p-4 sm:p-5 bg-error-container text-on-error-container flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-light-outline-variant">
            <div className="flex items-start sm:items-center gap-3">
              <MaterialIcon name="report" size={22} className="shrink-0 mt-0.5 sm:mt-0" />
              <div>
                <h2 className="font-headline text-title-md text-on-error-container">
                  Expired Stock — Do Not Dispense or Sell
                </h2>
                <p className="font-body text-body-sm text-on-error-container mt-0.5">
                  Expired batches are excluded from FEFO sales. Review or adjust stock in
                  Inventory &amp; Batches.
                </p>
              </div>
            </div>
            <RoleGuard anyOf={[PERMISSIONS.BATCHES_READ, PERMISSIONS.STOCK_READ]}>
              <Link
                to="/inventory"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-error text-on-error font-label text-label-md shrink-0 hover:opacity-90 transition-opacity"
              >
                <span>Open Inventory &amp; Adjustments</span>
                <MaterialIcon name="arrow_forward" size={16} />
              </Link>
            </RoleGuard>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-light-surface-container-low border-b border-light-outline-variant">
                  <th scope="col" className="py-2.5 px-4 font-label text-label-sm text-light-on-surface-variant">
                    Medicine
                  </th>
                  <th scope="col" className="py-2.5 px-3 font-label text-label-sm text-light-on-surface-variant">
                    Batch #
                  </th>
                  <th scope="col" className="py-2.5 px-3 font-label text-label-sm text-light-on-surface-variant">
                    Expiry Date
                  </th>
                  <th scope="col" className="py-2.5 px-3 text-right font-label text-label-sm text-light-on-surface-variant">
                    Sellable
                  </th>
                  <th scope="col" className="py-2.5 px-3 text-right font-label text-label-sm text-light-on-surface-variant">
                    Quarantined
                  </th>
                  <th scope="col" className="py-2.5 px-3 text-right font-label text-label-sm text-light-on-surface-variant">
                    Blocked
                  </th>
                  {canReadBatches && (
                    <th scope="col" className="py-2.5 px-4 text-right font-label text-label-sm text-light-on-surface-variant">
                      Actions
                    </th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {report.expired_stock.map((item) => (
                  <tr
                    key={item.batch_id}
                    onClick={canReadBatches ? () => void openBatchDetails(item) : undefined}
                    className={`hover:bg-light-surface-container-low ${canReadBatches ? 'cursor-pointer' : ''}`}
                  >
                    <td className="py-3 px-4">
                      <span className="font-title text-title-md text-light-on-surface block">
                        {item.medicine_name}
                      </span>
                      <span className="font-mono text-mono-md text-light-on-surface-variant">
                        {item.medicine_code}
                      </span>
                    </td>
                    <td className="py-3 px-3 font-mono text-mono-md text-light-on-surface tabular-nums">
                      {item.batch_number}
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      <span className="font-body text-body-sm text-error font-semibold tabular-nums block">
                        {formatCalendarDate(item.expiry_date)}
                      </span>
                      <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                        {formatDaysRemainingSubtext(item.days_remaining)}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-right font-body text-body-sm text-light-on-surface-variant tabular-nums">
                      {formatQuantity(item.sellable_quantity)}
                    </td>
                    <td className="py-3 px-3 text-right font-body text-body-sm text-warning tabular-nums">
                      {formatQuantity(item.quarantined_quantity)}
                    </td>
                    <td className="py-3 px-3 text-right font-label text-label-sm text-error tabular-nums">
                      {formatQuantity(item.blocked_quantity)}
                    </td>
                    {canReadBatches && (
                      <td className="py-3 px-4 text-right">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void openBatchDetails(item);
                          }}
                          className="text-turquoise hover:underline font-label text-label-sm"
                        >
                          Details
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Main Expiry Monitoring Table */}
      <DataTable<ExpiryAlertItemRead>
        columns={columns}
        rows={report?.items ?? []}
        rowKey={(row) => row.batch_id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadReport()}
        onRowClick={canReadBatches ? (row) => void openBatchDetails(row) : undefined}
        emptyIcon={hasActiveFilters ? 'search_off' : 'event_available'}
        emptyTitle={
          hasActiveFilters ? 'No batches match your expiry filters' : 'No non-expired batches found'
        }
        emptyDescription={
          hasActiveFilters
            ? 'Try switching expiry category or enabling zero-stock / safe batches.'
            : 'Batches approaching expiry or marked safe will appear here once stock is received.'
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
            showClear={hasActiveFilters}
            onClear={clearFilters}
            filters={
              <>
                <select
                  aria-label="Filter by expiry category"
                  value={categoryFilter}
                  onChange={(e) => {
                    setCategoryFilter(e.target.value as ExpiryCategory | '');
                    setPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                >
                  <option value="">All Upcoming &amp; Safe</option>
                  <option value="CRITICAL">Expired (Past Business Date)</option>
                  <option value="URGENT">{`Urgent (0–${urgentDays}d)`}</option>
                  <option value="WARNING">{`Warning (${urgentDays + 1}–${warningDays}d)`}</option>
                  <option value="UPCOMING">{`Upcoming (${warningDays + 1}–${upcomingDays}d)`}</option>
                  <option value="SAFE">{`Safe (>${upcomingDays}d)`}</option>
                </select>

                {medicines.length > 0 && (
                  <select
                    aria-label="Filter by medicine"
                    value={medicineFilter}
                    onChange={(e) => {
                      setMedicineFilter(e.target.value);
                      setPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Medicines</option>
                    {medicines.map((med) => (
                      <option key={med.id} value={med.id}>
                        {med.name}
                      </option>
                    ))}
                  </select>
                )}

                <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-light-surface-container-low border border-light-outline-variant cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeSafe}
                    onChange={(e) => {
                      setIncludeSafe(e.target.checked);
                      setPage(1);
                    }}
                    className="rounded border-light-outline text-light-primary focus:ring-turquoise"
                  />
                  <span className="font-body text-body-sm text-light-on-surface">
                    {`Include Safe (>${upcomingDays}d)`}
                  </span>
                </label>

                <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-light-surface-container-low border border-light-outline-variant cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeZeroStock}
                    onChange={(e) => {
                      setIncludeZeroStock(e.target.checked);
                      setPage(1);
                    }}
                    className="rounded border-light-outline text-light-primary focus:ring-turquoise"
                  />
                  <span className="font-body text-body-sm text-light-on-surface">
                    Include zero-stock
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

      {canReadBatches && (
        <BatchDetailDrawer
          batch={drawerBatch}
          medicine={drawerBatch ? (medicineMap[drawerBatch.medicine_id] ?? null) : null}
          supplier={
            drawerBatch?.supplier_id
              ? (supplierMap[drawerBatch.supplier_id] ?? null)
              : null
          }
          businessDate={report?.business_date ?? ''}
          urgentDays={urgentDays}
          warningDays={warningDays}
          onClose={() => setDrawerBatch(null)}
        />
      )}
    </PageContainer>
  );
}
