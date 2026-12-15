import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { reportsApi } from '../../api/endpoints/reports';
import { isApiError } from '../../api/errors';
import type {
  DashboardSummaryRead,
  ExpiryAlertItemRead,
  ExpiryCategory,
  ExpiryReportResponse,
  InventoryValuationReportRead,
  LowStockReportResponse,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import {
  DataTable,
  Drawer,
  EmptyState,
  ErrorState,
  KpiCard,
  LoadingState,
  MaterialIcon,
  PageContainer,
  StatusBadge,
  type BadgeTone,
  type DataTableColumn,
} from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';

const EXPIRY_CATEGORY_BADGE: Record<
  ExpiryCategory,
  { label: string; tone: BadgeTone; dateClass: string }
> = {
  CRITICAL: { label: 'Expired', tone: 'error', dateClass: 'text-error font-semibold' },
  URGENT: { label: 'Urgent', tone: 'error', dateClass: 'text-error' },
  WARNING: { label: 'Warning', tone: 'warning', dateClass: 'text-warning' },
  UPCOMING: { label: 'Upcoming', tone: 'teal', dateClass: 'text-light-on-surface' },
  SAFE: { label: 'Healthy', tone: 'success', dateClass: 'text-light-on-surface' },
};

function formatDaysRemaining(days: number): string {
  if (days < 0) return `Expired ${Math.abs(days)}d ago`;
  if (days === 0) return 'Expires today';
  return `Due in ${days}d`;
}

export function DashboardPage() {
  const { hasAllPermissions, hasPermission } = useAuth();
  const canReadAlerts = hasPermission(PERMISSIONS.ALERTS_READ);
  const canReadValuation = hasAllPermissions([
    PERMISSIONS.COSTS_READ,
    PERMISSIONS.REPORTS_READ,
  ]);

  const [summary, setSummary] = useState<DashboardSummaryRead | null>(null);
  const [valuation, setValuation] = useState<InventoryValuationReportRead | null>(null);
  const [lowStockReport, setLowStockReport] = useState<LowStockReportResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const [expiryReport, setExpiryReport] = useState<ExpiryReportResponse | null>(null);
  const [expiryLoading, setExpiryLoading] = useState(true);
  const [expiryError, setExpiryError] = useState<string | null>(null);
  const [expiryCategory, setExpiryCategory] = useState<ExpiryCategory | 'ALL'>('ALL');
  const [expiryPage, setExpiryPage] = useState(1);
  const [expiryPageSize, setExpiryPageSize] = useState(10);

  const [selectedBatch, setSelectedBatch] = useState<ExpiryAlertItemRead | null>(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  const loadSummaryAndSidebars = useCallback(
    async (signal?: AbortSignal) => {
      setSummaryLoading(true);
      setSummaryError(null);

      try {
        const [dashRes, lowRes, valRes] = await Promise.all([
          reportsApi.getDashboardSummary(signal),
          canReadAlerts
            ? reportsApi.getLowStockReport({ page: 1, page_size: 5 }, signal)
            : Promise.resolve(null),
          canReadValuation
            ? reportsApi.getInventoryValuation({ page: 1, page_size: 1 }, signal)
            : Promise.resolve(null),
        ]);
        if (signal?.aborted) return;
        setSummary(dashRes);
        setLowStockReport(lowRes);
        setValuation(valRes);
      } catch (err) {
        if (signal?.aborted) return;
        setSummaryError(
          isApiError(err) ? err.message : 'Unable to load dashboard summary metrics.',
        );
      } finally {
        if (!signal?.aborted) {
          setSummaryLoading(false);
        }
      }
    },
    [canReadAlerts, canReadValuation],
  );

  const loadExpiryQueue = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadAlerts) {
        setExpiryLoading(false);
        return;
      }
      setExpiryLoading(true);
      setExpiryError(null);

      try {
        const res = await reportsApi.getExpiryReport(
          {
            category: expiryCategory === 'ALL' ? undefined : expiryCategory,
            include_safe: true,
            include_zero_stock: false,
            page: expiryPage,
            page_size: expiryPageSize,
          },
          signal,
        );
        if (signal?.aborted) return;
        setExpiryReport(res);
      } catch (err) {
        if (signal?.aborted) return;
        setExpiryError(
          isApiError(err) ? err.message : 'Unable to load FEFO batch expiry queue.',
        );
      } finally {
        if (!signal?.aborted) {
          setExpiryLoading(false);
        }
      }
    },
    [canReadAlerts, expiryCategory, expiryPage, expiryPageSize],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSummaryAndSidebars(controller.signal);
    return () => controller.abort();
  }, [loadSummaryAndSidebars, refreshNonce]);

  useEffect(() => {
    const controller = new AbortController();
    void loadExpiryQueue(controller.signal);
    return () => controller.abort();
  }, [loadExpiryQueue, refreshNonce]);

  const expiryColumns: DataTableColumn<ExpiryAlertItemRead>[] = [
    {
      key: 'medicine',
      header: 'Medicine',
      render: (row) => (
        <div className="min-w-0">
          <span className="font-title text-title-md text-light-on-surface block truncate">
            {row.medicine_name}
          </span>
          <span className="font-mono text-mono-md text-light-on-surface-variant block">
            {row.medicine_code}
          </span>
        </div>
      ),
    },
    {
      key: 'batch_number',
      header: 'Batch #',
      render: (row) => (
        <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
          {row.batch_number}
        </span>
      ),
    },
    {
      key: 'expiry_date',
      header: 'Expiry Date',
      render: (row) => {
        const badge = EXPIRY_CATEGORY_BADGE[row.expiry_category];
        return (
          <div>
            <span className={`font-body text-body-md tabular-nums block ${badge.dateClass}`}>
              {formatCalendarDate(row.expiry_date)}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
              {formatDaysRemaining(row.days_remaining)}
            </span>
          </div>
        );
      },
    },
    {
      key: 'sellable_quantity',
      header: 'Sellable Qty',
      align: 'right',
      render: (row) => (
        <div className="text-right">
          <span className="font-body text-body-md text-light-on-surface tabular-nums block">
            {formatQuantity(row.available_sellable_quantity)} {row.unit_of_measurement}
          </span>
          {(Number(row.quarantined_quantity) > 0 || Number(row.blocked_quantity) > 0) && (
            <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
              Quar: {formatQuantity(row.quarantined_quantity)} · Blk:{' '}
              {formatQuantity(row.blocked_quantity)}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'expiry_category',
      header: 'Status',
      render: (row) => {
        const badge = EXPIRY_CATEGORY_BADGE[row.expiry_category];
        return (
          <StatusBadge tone={badge.tone} withDot>
            {badge.label}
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
            setSelectedBatch(row);
          }}
          className="font-label text-label-md text-turquoise hover:underline"
        >
          Inspect
        </button>
      ),
    },
  ];

  const watchlistItems =
    lowStockReport?.items.filter((item) => item.stock_status !== 'ADEQUATE') ?? [];

  const urgentCount = expiryReport?.counts.urgent_count ?? 0;
  const expiredWithStock = summary?.expired_batch_count ?? 0;
  const showWarningBanner = Boolean(summary && (expiredWithStock > 0 || urgentCount > 0));

  return (
    <PageContainer
      title="Pharmacy Operations Overview"
      subtitle="Real-time stock health, FEFO expiry monitoring, and daily dispensing readiness."
      breadcrumbs={[{ label: 'Home', to: '/dashboard', icon: 'home' }, { label: 'Dashboard' }]}
      actions={
        <>
          {summary && (
            <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface">
              <MaterialIcon name="calendar_today" size={18} className="text-turquoise" />
              <span className="font-body text-body-md tabular-nums">
                Business Date: {formatCalendarDate(summary.business_date)}
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setRefreshNonce((n) => n + 1)}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant hover:bg-light-surface-container-low transition-colors duration-state-change"
          >
            <MaterialIcon name="refresh" size={18} className="text-turquoise" />
            <span className="font-label text-label-lg">Refresh</span>
          </button>
        </>
      }
    >
      {summaryError ? (
        <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg shadow-card">
          <ErrorState
            title="Unable to Load Dashboard Summary"
            message={summaryError}
            onRetry={() => setRefreshNonce((n) => n + 1)}
          />
        </section>
      ) : summaryLoading && !summary ? (
        <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg shadow-card">
          <LoadingState rows={4} label="Loading dashboard metrics..." />
        </section>
      ) : summary ? (
        <>
          {showWarningBanner && (
            <div
              role="alert"
              className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-md bg-warning-container text-on-warning-container border border-warning/20"
            >
              <div className="flex items-start sm:items-center gap-3">
                <MaterialIcon name="warning" size={20} className="mt-0.5 sm:mt-0" />
                <span className="font-body text-body-md">
                  {urgentCount} active {urgentCount === 1 ? 'batch expires' : 'batches expire'}{' '}
                  within {summary.thresholds.urgent_days} days and {expiredWithStock}{' '}
                  {expiredWithStock === 1 ? 'batch is' : 'batches are'} currently expired with stock
                  on hand.
                </span>
              </div>
              <RoleGuard allOf={[PERMISSIONS.ALERTS_READ]}>
                <Link
                  to="/expiry"
                  className="font-label text-label-md underline shrink-0 hover:opacity-80"
                >
                  Review FEFO Queue
                </Link>
              </RoleGuard>
            </div>
          )}

          <section
            aria-label="Key Inventory Metrics"
            className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4 items-stretch"
          >
            <KpiCard
              title="Active Medicines"
              value={summary.total_active_medicines}
              icon="medication"
              tone="teal"
              footerLeft={
                <span className="text-success">{summary.total_active_batches} active batches</span>
              }
              footerRight={<span>{formatQuantity(summary.total_sellable_units)} sellable</span>}
            />

            <KpiCard
              title={`Expiring (≤${summary.thresholds.upcoming_days}d)`}
              value={summary.expiring_soon_batch_count}
              icon="event_busy"
              tone="warning"
              footerLeft={
                <span className="text-warning tabular-nums">
                  {urgentCount} urgent (≤{summary.thresholds.urgent_days}d)
                </span>
              }
              footerRight={<span>FEFO Active</span>}
            />

            <KpiCard
              title="Expired Lots"
              value={summary.expired_batch_count}
              icon="gpp_maybe"
              tone="error"
              footerLeft={
                <span className="text-error tabular-nums">
                  {formatQuantity(summary.expired_sellable_units)} expired sellable
                </span>
              }
              footerRight={<span>Quar: {formatQuantity(summary.total_quarantined_units)}</span>}
            />

            <KpiCard
              title="Low & Out-of-Stock"
              value={summary.low_stock_medicine_count + summary.out_of_stock_medicine_count}
              icon="production_quantity_limits"
              tone="teal"
              footerLeft={
                <span className="text-warning tabular-nums">
                  {summary.low_stock_medicine_count} low stock
                </span>
              }
              footerRight={<span>{summary.out_of_stock_medicine_count} out of stock</span>}
            />
          </section>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
            <div className="xl:col-span-8">
              <DataTable<ExpiryAlertItemRead>
                columns={expiryColumns}
                rows={expiryReport?.items ?? []}
                rowKey={(row) => row.batch_id}
                isLoading={expiryLoading}
                error={expiryError}
                onRetry={() => void loadExpiryQueue()}
                onRowClick={(row) => setSelectedBatch(row)}
                emptyIcon="event_available"
                emptyTitle="No Matching Batches in Expiry Queue"
                emptyDescription="No stocked batches match the selected expiry classification."
                toolbar={
                  <div className="p-5 border-b border-light-outline-variant flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div>
                      <h2 className="font-headline text-title-lg text-light-on-surface">
                        FEFO Expiry &amp; Batch Priority
                      </h2>
                      <p className="font-body text-body-sm text-light-on-surface-variant">
                        Sorted by earliest expiry date for First-Expired, First-Out dispensing.
                      </p>
                    </div>
                    <select
                      aria-label="Filter by expiry category"
                      value={expiryCategory}
                      onChange={(e) => {
                        setExpiryCategory(e.target.value as ExpiryCategory | 'ALL');
                        setExpiryPage(1);
                      }}
                      className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
                    >
                      <option value="ALL">All Categories</option>
                      <option value="CRITICAL">Expired (Critical)</option>
                      <option value="URGENT">Urgent (≤{summary.thresholds.urgent_days}d)</option>
                      <option value="WARNING">Warning (≤{summary.thresholds.warning_days}d)</option>
                      <option value="UPCOMING">
                        Upcoming (≤{summary.thresholds.upcoming_days}d)
                      </option>
                      <option value="SAFE">Healthy (&gt;{summary.thresholds.upcoming_days}d)</option>
                    </select>
                  </div>
                }
                pagination={
                  expiryReport
                    ? {
                        page: expiryReport.page,
                        pageSize: expiryReport.page_size,
                        total: expiryReport.total,
                        totalPages: expiryReport.total_pages,
                        onPageChange: setExpiryPage,
                        onPageSizeChange: (nextSize) => {
                          setExpiryPageSize(nextSize);
                          setExpiryPage(1);
                        },
                        itemLabel: 'batches',
                      }
                    : undefined
                }
              />
            </div>

            <aside aria-label="Operational Highlights" className="xl:col-span-4 space-y-6">
              <article className="bg-light-primary text-light-on-primary rounded-lg p-5 shadow-card flex flex-col justify-between gap-4">
                {canReadValuation && valuation ? (
                  <>
                    <header className="flex items-start justify-between gap-3">
                      <div>
                        <span className="font-label text-label-sm text-light-secondary-container uppercase tracking-wider block">
                          Receipt-Backed Valuation
                        </span>
                        <h2 className="font-headline text-headline-md text-light-on-primary tabular-nums mt-1">
                          {formatInr(valuation.totals.sellable_receipt_value)}
                        </h2>
                      </div>
                      <div className="w-10 h-10 rounded-md bg-light-primary-container text-light-on-primary flex items-center justify-center shrink-0">
                        <MaterialIcon name="currency_rupee" size={20} />
                      </div>
                    </header>
                    <p className="font-body text-body-sm text-light-secondary-container">
                      Total provenanced inventory value:{' '}
                      <span className="font-semibold text-light-on-primary tabular-nums">
                        {formatInr(valuation.totals.total_provenance_value)}
                      </span>{' '}
                      across sellable, quarantined, and blocked receipts.
                    </p>
                    <Link
                      to="/reports"
                      className="flex items-center justify-between pt-3 border-t border-light-primary-container hover:opacity-90"
                    >
                      <span className="font-label text-label-md text-light-on-primary">
                        View Valuation Report
                      </span>
                      <MaterialIcon name="arrow_forward" size={18} />
                    </Link>
                  </>
                ) : (
                  <>
                    <header className="flex items-start justify-between gap-3">
                      <div>
                        <span className="font-label text-label-sm text-light-secondary-container uppercase tracking-wider block">
                          Physical Stock Buckets
                        </span>
                        <h2 className="font-headline text-headline-md text-light-on-primary tabular-nums mt-1">
                          {formatQuantity(summary.total_sellable_units)} Sellable
                        </h2>
                      </div>
                      <div className="w-10 h-10 rounded-md bg-light-primary-container text-light-on-primary flex items-center justify-center shrink-0">
                        <MaterialIcon name="inventory_2" size={20} />
                      </div>
                    </header>
                    <p className="font-body text-body-sm text-light-secondary-container tabular-nums">
                      Quarantined: {formatQuantity(summary.total_quarantined_units)} · Blocked:{' '}
                      {formatQuantity(summary.total_blocked_units)}
                    </p>
                    <Link
                      to="/inventory"
                      className="flex items-center justify-between pt-3 border-t border-light-primary-container hover:opacity-90"
                    >
                      <span className="font-label text-label-md text-light-on-primary">
                        Inspect Inventory Batches
                      </span>
                      <MaterialIcon name="arrow_forward" size={18} />
                    </Link>
                  </>
                )}
              </article>

              <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-headline text-title-lg text-light-on-surface">Low Stock</h2>
                  <Link
                    to="/low-stock"
                    className="font-label text-label-md text-turquoise hover:underline shrink-0"
                  >
                    View All ({summary.low_stock_medicine_count + summary.out_of_stock_medicine_count})
                  </Link>
                </div>

                {watchlistItems.length === 0 ? (
                  <EmptyState
                    icon="check_circle"
                    title="Stock Levels Healthy"
                    description="All active medicines currently meet or exceed their reorder levels."
                  />
                ) : (
                  <div className="space-y-3">
                    {watchlistItems.map((item) => (
                      <div
                        key={item.medicine_id}
                        className="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <span className="font-title text-title-md text-light-on-surface block truncate">
                            {item.medicine_name}
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
                            {formatQuantity(item.available_sellable_quantity)}{' '}
                            {item.unit_of_measurement} · Reorder at{' '}
                            {formatQuantity(item.reorder_level)}
                          </span>
                        </div>
                        <StatusBadge
                          tone={item.stock_status === 'OUT_OF_STOCK' ? 'error' : 'warning'}
                        >
                          {item.stock_status === 'OUT_OF_STOCK' ? 'Out' : 'Low'}
                        </StatusBadge>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card space-y-3">
                <h2 className="font-headline text-title-lg text-light-on-surface">Quick Actions</h2>
                <div className="grid grid-cols-2 gap-3">
                  <RoleGuard allOf={[PERMISSIONS.MEDICINES_READ]}>
                    <Link
                      to="/medicines"
                      className="p-3.5 rounded-md bg-light-surface-container-low hover:bg-teal-tint border border-light-outline-variant flex flex-col items-center text-center gap-2 transition-colors duration-state-change"
                    >
                      <div className="w-10 h-10 rounded-full bg-light-surface-container-lowest text-turquoise flex items-center justify-center border border-light-outline-variant">
                        <MaterialIcon name="medication" size={20} />
                      </div>
                      <span className="font-label text-label-md text-light-on-surface">
                        Medicines
                      </span>
                    </Link>
                  </RoleGuard>

                  <RoleGuard allOf={[PERMISSIONS.SUPPLIERS_READ]}>
                    <Link
                      to="/suppliers"
                      className="p-3.5 rounded-md bg-light-surface-container-low hover:bg-teal-tint border border-light-outline-variant flex flex-col items-center text-center gap-2 transition-colors duration-state-change"
                    >
                      <div className="w-10 h-10 rounded-full bg-light-surface-container-lowest text-turquoise flex items-center justify-center border border-light-outline-variant">
                        <MaterialIcon name="local_shipping" size={20} />
                      </div>
                      <span className="font-label text-label-md text-light-on-surface">
                        Suppliers
                      </span>
                    </Link>
                  </RoleGuard>

                  <RoleGuard allOf={[PERMISSIONS.ALERTS_READ]}>
                    <Link
                      to="/expiry"
                      className="p-3.5 rounded-md bg-light-surface-container-low hover:bg-teal-tint border border-light-outline-variant flex flex-col items-center text-center gap-2 transition-colors duration-state-change"
                    >
                      <div className="w-10 h-10 rounded-full bg-light-surface-container-lowest text-turquoise flex items-center justify-center border border-light-outline-variant">
                        <MaterialIcon name="event_busy" size={20} />
                      </div>
                      <span className="font-label text-label-md text-light-on-surface">
                        Expiry Queue
                      </span>
                    </Link>
                  </RoleGuard>

                  <RoleGuard allOf={[PERMISSIONS.ALERTS_READ]}>
                    <Link
                      to="/low-stock"
                      className="p-3.5 rounded-md bg-light-surface-container-low hover:bg-teal-tint border border-light-outline-variant flex flex-col items-center text-center gap-2 transition-colors duration-state-change"
                    >
                      <div className="w-10 h-10 rounded-full bg-light-surface-container-lowest text-turquoise flex items-center justify-center border border-light-outline-variant">
                        <MaterialIcon name="production_quantity_limits" size={20} />
                      </div>
                      <span className="font-label text-label-md text-light-on-surface">
                        Low Stock
                      </span>
                    </Link>
                  </RoleGuard>
                </div>
              </section>
            </aside>
          </div>
        </>
      ) : null}

      <Drawer
        open={selectedBatch !== null}
        onClose={() => setSelectedBatch(null)}
        eyebrow="FEFO Batch Inspection"
        title={selectedBatch ? `Batch ${selectedBatch.batch_number}` : ''}
        subtitle={
          selectedBatch
            ? `${selectedBatch.medicine_name} (${selectedBatch.medicine_code})`
            : undefined
        }
        footer={
          <button
            type="button"
            onClick={() => setSelectedBatch(null)}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md"
          >
            Close
          </button>
        }
      >
        {selectedBatch && (
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-2 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <span className="font-label text-label-md text-light-on-surface">
                Expiry Classification
              </span>
              <StatusBadge tone={EXPIRY_CATEGORY_BADGE[selectedBatch.expiry_category].tone} withDot>
                {EXPIRY_CATEGORY_BADGE[selectedBatch.expiry_category].label}
              </StatusBadge>
            </div>

            <div className="grid grid-cols-2 gap-3 p-4 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Expiry Date
                </span>
                <span className="font-title text-title-md text-light-on-surface tabular-nums">
                  {formatCalendarDate(selectedBatch.expiry_date)}
                </span>
              </div>
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Days Remaining
                </span>
                <span className="font-title text-title-md text-light-on-surface tabular-nums">
                  {formatDaysRemaining(selectedBatch.days_remaining)}
                </span>
              </div>
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Batch Status
                </span>
                <span className="font-body text-body-md text-light-on-surface">
                  {selectedBatch.batch_status}
                </span>
              </div>
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Available Sellable
                </span>
                <span className="font-body text-body-md text-light-on-surface tabular-nums">
                  {formatQuantity(selectedBatch.available_sellable_quantity)}{' '}
                  {selectedBatch.unit_of_measurement}
                </span>
              </div>
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Quarantined Qty
                </span>
                <span className="font-body text-body-md text-light-on-surface tabular-nums">
                  {formatQuantity(selectedBatch.quarantined_quantity)}{' '}
                  {selectedBatch.unit_of_measurement}
                </span>
              </div>
              <div>
                <span className="font-label text-label-sm text-light-on-surface-variant block">
                  Blocked Qty
                </span>
                <span className="font-body text-body-md text-light-on-surface tabular-nums">
                  {formatQuantity(selectedBatch.blocked_quantity)}{' '}
                  {selectedBatch.unit_of_measurement}
                </span>
              </div>
            </div>
          </div>
        )}
      </Drawer>
    </PageContainer>
  );
}
