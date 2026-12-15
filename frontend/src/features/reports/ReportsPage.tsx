import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { inventoryApi } from '../../api/endpoints/inventory';
import { medicinesApi } from '../../api/endpoints/medicines';
import { reportsApi } from '../../api/endpoints/reports';
import { isApiError } from '../../api/errors';
import type {
  BatchReconciliationRead,
  BatchValuationItemRead,
  DashboardSummaryRead,
  InventoryBucket,
  InventoryReconciliationReportRead,
  InventoryValuationReportRead,
  LedgerReferenceType,
  LedgerTransactionType,
  MedicineRead,
  StockMovementItemRead,
  StockMovementReportResponse,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import {
  DataTable,
  ErrorState,
  FilterBar,
  KpiCard,
  LoadingState,
  MaterialIcon,
  PageContainer,
  StatusBadge,
  type DataTableColumn,
} from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate, formatDateTime } from '../../utils/date';
import { BUCKET_LABELS } from '../inventory/inventoryHelpers';

type ReportsTab = 'overview' | 'valuation' | 'movements' | 'reconciliation';

const MOVEMENT_TYPE_OPTIONS: LedgerTransactionType[] = [
  'PURCHASE_RECEIPT',
  'SALE',
  'SALE_REVERSAL',
  'RETURN_TO_QUARANTINE',
  'RETURN_RESTOCK',
  'RETURN_DISPOSAL',
  'SUPPLIER_RETURN',
  'ADJUSTMENT',
  'DAMAGE',
  'WRITE_OFF',
  'BATCH_BLOCK',
  'BATCH_UNBLOCK',
];

const REFERENCE_TYPE_OPTIONS: LedgerReferenceType[] = [
  'PURCHASE',
  'SALE',
  'SALE_RETURN',
  'SUPPLIER_RETURN',
  'ADJUSTMENT',
  'BATCH_ACTION',
];

export function ReportsPage() {
  const { hasPermission, hasAllPermissions, isInitializing } = useAuth();

  const canReadDashboard = hasPermission(PERMISSIONS.DASHBOARD_READ);
  const canReadValuation = hasAllPermissions([
    PERMISSIONS.COSTS_READ,
    PERMISSIONS.REPORTS_READ,
  ]);
  const canReadStock = hasPermission(PERMISSIONS.STOCK_READ);
  const canRunReconciliation = hasPermission(PERMISSIONS.RECONCILIATION_RUN);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadAlerts = hasPermission(PERMISSIONS.ALERTS_READ);

  const [activeTab, setActiveTab] = useState<ReportsTab>('overview');

  useEffect(() => {
    if (isInitializing) return;
    if (!canReadDashboard) {
      if (canReadValuation) setActiveTab('valuation');
      else if (canReadStock) setActiveTab('movements');
      else if (canRunReconciliation) setActiveTab('reconciliation');
    }
  }, [isInitializing, canReadDashboard, canReadValuation, canReadStock, canRunReconciliation]);

  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [refreshVersion, setRefreshVersion] = useState(0);

  // Overview state
  const [summary, setSummary] = useState<DashboardSummaryRead | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  // Valuation state
  const [valuation, setValuation] = useState<InventoryValuationReportRead | null>(null);
  const [valMedicineId, setValMedicineId] = useState('');
  const [valPage, setValPage] = useState(1);
  const [valPageSize, setValPageSize] = useState(10);
  const [valLoading, setValLoading] = useState(false);
  const [valError, setValError] = useState<string | null>(null);

  // Stock Movements state
  const [movements, setMovements] = useState<StockMovementReportResponse | null>(null);
  const [movMedicineId, setMovMedicineId] = useState('');
  const [movTxType, setMovTxType] = useState<LedgerTransactionType | ''>('');
  const [movRefType, setMovRefType] = useState<LedgerReferenceType | ''>('');
  const [movBucket, setMovBucket] = useState<InventoryBucket | ''>('');
  const [movDateFrom, setMovDateFrom] = useState('');
  const [movDateTo, setMovDateTo] = useState('');
  const [movSortDir, setMovSortDir] = useState<'asc' | 'desc'>('desc');
  const [movPage, setMovPage] = useState(1);
  const [movPageSize, setMovPageSize] = useState(10);
  const [movLoading, setMovLoading] = useState(false);
  const [movError, setMovError] = useState<string | null>(null);

  // Reconciliation state
  const [reconciliation, setReconciliation] =
    useState<InventoryReconciliationReportRead | null>(null);
  const [recLoading, setRecLoading] = useState(false);
  const [recError, setRecError] = useState<string | null>(null);

  useEffect(() => {
    if (!canReadMedicines) return;
    const controller = new AbortController();
    medicinesApi
      .list({ page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setMedicines(res.items);
      })
      .catch(() => {
        // Non-fatal
      });
    return () => controller.abort();
  }, [canReadMedicines]);

  const loadSummary = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadDashboard) return;
      setSummaryLoading(true);
      setSummaryError(null);
      try {
        const res = await reportsApi.getDashboardSummary(signal);
        if (!signal?.aborted) setSummary(res);
      } catch (err) {
        if (!signal?.aborted) {
          setSummaryError(isApiError(err) ? err.message : 'Unable to load dashboard summary.');
        }
      } finally {
        if (!signal?.aborted) setSummaryLoading(false);
      }
    },
    [canReadDashboard, refreshVersion],
  );

  useEffect(() => {
    if (activeTab !== 'overview') return;
    const controller = new AbortController();
    void loadSummary(controller.signal);
    return () => controller.abort();
  }, [activeTab, loadSummary]);

  const loadValuation = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadValuation) return;
      setValLoading(true);
      setValError(null);
      try {
        const res = await reportsApi.getInventoryValuation(
          {
            medicine_id: valMedicineId || undefined,
            page: valPage,
            page_size: valPageSize,
          },
          signal,
        );
        if (!signal?.aborted) setValuation(res);
      } catch (err) {
        if (!signal?.aborted) {
          setValError(isApiError(err) ? err.message : 'Unable to load inventory valuation.');
        }
      } finally {
        if (!signal?.aborted) setValLoading(false);
      }
    },
    [canReadValuation, valMedicineId, valPage, valPageSize, refreshVersion],
  );

  useEffect(() => {
    if (activeTab !== 'valuation') return;
    const controller = new AbortController();
    void loadValuation(controller.signal);
    return () => controller.abort();
  }, [activeTab, loadValuation]);

  const loadMovements = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadStock) return;
      setMovLoading(true);
      setMovError(null);
      try {
        const res = await reportsApi.getStockMovements(
          {
            date_from: movDateFrom || undefined,
            date_to: movDateTo || undefined,
            medicine_id: movMedicineId || undefined,
            transaction_type: movTxType || undefined,
            reference_type: movRefType || undefined,
            inventory_bucket: movBucket || undefined,
            sort_dir: movSortDir,
            page: movPage,
            page_size: movPageSize,
          },
          signal,
        );
        if (!signal?.aborted) setMovements(res);
      } catch (err) {
        if (!signal?.aborted) {
          setMovError(isApiError(err) ? err.message : 'Unable to load stock movements.');
        }
      } finally {
        if (!signal?.aborted) setMovLoading(false);
      }
    },
    [
      canReadStock,
      movDateFrom,
      movDateTo,
      movMedicineId,
      movTxType,
      movRefType,
      movBucket,
      movSortDir,
      movPage,
      movPageSize,
      refreshVersion,
    ],
  );

  useEffect(() => {
    if (activeTab !== 'movements') return;
    const controller = new AbortController();
    void loadMovements(controller.signal);
    return () => controller.abort();
  }, [activeTab, loadMovements]);

  const loadReconciliation = useCallback(
    async (signal?: AbortSignal) => {
      if (!canRunReconciliation) return;
      setRecLoading(true);
      setRecError(null);
      try {
        const res = await inventoryApi.getReconciliation(signal);
        if (!signal?.aborted) setReconciliation(res);
      } catch (err) {
        if (!signal?.aborted) {
          setRecError(
            isApiError(err) ? err.message : 'Unable to run inventory reconciliation.',
          );
        }
      } finally {
        if (!signal?.aborted) setRecLoading(false);
      }
    },
    [canRunReconciliation, refreshVersion],
  );

  useEffect(() => {
    if (activeTab !== 'reconciliation') return;
    const controller = new AbortController();
    void loadReconciliation(controller.signal);
    return () => controller.abort();
  }, [activeTab, loadReconciliation]);

  const medicineMap = useMemo(() => {
    const map: Record<string, MedicineRead> = {};
    for (const m of medicines) map[m.id] = m;
    return map;
  }, [medicines]);

  const valuationColumns = useMemo<DataTableColumn<BatchValuationItemRead>[]>(
    () => [
      {
        key: 'medicine',
        header: 'Medicine & Batch',
        render: (row) => (
          <div>
            <span className="font-title text-title-md text-light-on-surface block">
              {row.medicine_name}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              {row.medicine_code} • {row.batch_number}
            </span>
          </div>
        ),
      },
      {
        key: 'expiry_date',
        header: 'Expiry',
        render: (row) => (
          <div className="whitespace-nowrap">
            <span
              className={`font-body text-body-sm tabular-nums block ${
                row.is_expired ? 'text-error font-semibold' : 'text-light-on-surface'
              }`}
            >
              {formatCalendarDate(row.expiry_date)}
            </span>
            {row.is_expired && <StatusBadge tone="error">Expired</StatusBadge>}
          </div>
        ),
      },
      {
        key: 'sellable',
        header: 'Sellable Value',
        align: 'right',
        render: (row) => (
          <div className="tabular-nums whitespace-nowrap">
            <span className="font-label text-label-sm text-light-on-surface block">
              {formatInr(row.sellable_receipt_value)}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant">
              {formatQuantity(row.sellable_valued_quantity)} valued
            </span>
          </div>
        ),
      },
      {
        key: 'quarantined',
        header: 'Quarantined Value',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums">
            {formatInr(row.quarantined_provenance_value)}
          </span>
        ),
      },
      {
        key: 'blocked',
        header: 'Blocked Value',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums">
            {formatInr(row.blocked_provenance_value)}
          </span>
        ),
      },
      {
        key: 'unvalued',
        header: 'Unvalued Qty',
        align: 'right',
        render: (row) => {
          const totalUnvalued =
            Number(row.unvalued_sellable_quantity) +
            Number(row.unvalued_quarantined_quantity) +
            Number(row.unvalued_blocked_quantity);
          return (
            <span
              className={`font-body text-body-sm tabular-nums ${
                totalUnvalued > 0 ? 'text-warning font-semibold' : 'text-light-on-surface-variant'
              }`}
            >
              {formatQuantity(totalUnvalued)}
            </span>
          );
        },
      },
      {
        key: 'total',
        header: 'Total Provenance Value',
        align: 'right',
        render: (row) => (
          <span className="font-label text-label-sm text-light-primary tabular-nums">
            {formatInr(row.total_provenance_value)}
          </span>
        ),
      },
    ],
    [],
  );

  const movementColumns = useMemo<DataTableColumn<StockMovementItemRead>[]>(
    () => [
      {
        key: 'timestamp',
        header: 'Timestamp',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
            {formatDateTime(row.timestamp)}
          </span>
        ),
      },
      {
        key: 'medicine',
        header: 'Medicine & Batch',
        render: (row) => (
          <div className="min-w-0">
            <span className="font-title text-title-md text-light-on-surface block">
              {row.medicine_name}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant block">
              {row.medicine_code} • {row.batch_number}
            </span>
          </div>
        ),
      },
      {
        key: 'movement_type',
        header: 'Type',
        render: (row) => <StatusBadge tone="teal">{row.movement_type}</StatusBadge>,
      },
      {
        key: 'buckets',
        header: 'Bucket Flow',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface">
            {row.source_bucket && row.destination_bucket
              ? `${BUCKET_LABELS[row.source_bucket]} → ${BUCKET_LABELS[row.destination_bucket]}`
              : BUCKET_LABELS[row.inventory_bucket]}
          </span>
        ),
      },
      {
        key: 'quantity_change',
        header: 'Delta',
        align: 'right',
        render: (row) => {
          const val = Number(row.quantity_change);
          return (
            <span
              className={`font-label text-label-sm tabular-nums ${
                val > 0 ? 'text-success' : val < 0 ? 'text-error' : 'text-light-on-surface'
              }`}
            >
              {val > 0 ? `+${formatQuantity(row.quantity)}` : `-${formatQuantity(row.quantity)}`}
            </span>
          );
        },
      },
      {
        key: 'balance_after',
        header: 'Balance After',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums">
            {row.balance_after !== null ? formatQuantity(row.balance_after) : '—'}
          </span>
        ),
      },
      {
        key: 'reference_document',
        header: 'Reference Doc',
        render: (row) => (
          <div>
            <span className="font-mono text-mono-md text-light-on-surface block">
              {row.reference_document ?? row.reference_id.slice(0, 8)}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant">
              {row.reference_type}
            </span>
          </div>
        ),
      },
      {
        key: 'actor_username',
        header: 'Actor',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant">
            {row.actor_username ?? 'System'}
          </span>
        ),
      },
    ],
    [],
  );

  const reconciliationColumns = useMemo<DataTableColumn<BatchReconciliationRead>[]>(() => {
    const hasReceiptValue = reconciliation?.total_receipt_value_remaining !== undefined;
    const cols: DataTableColumn<BatchReconciliationRead>[] = [
      {
        key: 'batch_number',
        header: 'Medicine & Batch',
        render: (row) => (
          <div>
            <span className="font-title text-title-md text-light-on-surface block">
              {medicineMap[row.medicine_id]?.name ?? 'Medicine'}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              {row.batch_number}
            </span>
          </div>
        ),
      },
      {
        key: 'stored',
        header: 'Stored (S / Q / B)',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatQuantity(row.stored_sellable_quantity)} /{' '}
            {formatQuantity(row.stored_quarantined_quantity)} /{' '}
            {formatQuantity(row.stored_blocked_quantity)}
          </span>
        ),
      },
      {
        key: 'ledger',
        header: 'Ledger (S / Q / B)',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatQuantity(row.ledger_sellable_quantity)} /{' '}
            {formatQuantity(row.ledger_quarantined_quantity)} /{' '}
            {formatQuantity(row.ledger_blocked_quantity)}
          </span>
        ),
      },
      {
        key: 'receipt',
        header: 'Receipt Rem. / Unlinked',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatQuantity(row.receipt_remaining_quantity)} /{' '}
            {formatQuantity(row.unlinked_sellable_adjustments)}
          </span>
        ),
      },
    ];

    if (hasReceiptValue) {
      cols.push({
        key: 'receipt_value_remaining',
        header: 'Receipt Value',
        align: 'right',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {row.receipt_value_remaining !== undefined
              ? formatInr(row.receipt_value_remaining)
              : '—'}
          </span>
        ),
      });
    }

    cols.push({
      key: 'is_consistent',
      header: 'Status',
      render: (row) => (
        <StatusBadge tone={row.is_consistent ? 'success' : 'error'} withDot>
          {row.is_consistent ? 'Consistent' : `${row.discrepancies.length} Issue(s)`}
        </StatusBadge>
      ),
    });

    return cols;
  }, [reconciliation?.total_receipt_value_remaining, medicineMap]);

  const hasMovementFilters = Boolean(
    movDateFrom || movDateTo || movMedicineId || movTxType || movRefType || movBucket,
  );

  return (
    <PageContainer
      title="Reports & Reconciliation"
      subtitle="Review operational stock health, receipt-cost valuation, immutable ledger movements, and batch reconciliation."
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          {summary && (
            <div className="inline-flex items-center gap-2 px-3 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface">
              <MaterialIcon name="calendar_today" size={16} className="text-turquoise" />
              <span className="font-label text-label-sm text-light-on-surface-variant">
                Business Date:
              </span>
              <span className="font-label text-label-md tabular-nums">
                {formatCalendarDate(summary.business_date)}
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={() => setRefreshVersion((v) => v + 1)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container-low font-label text-label-lg"
          >
            <MaterialIcon name="refresh" size={18} className="text-turquoise" />
            <span>Refresh</span>
          </button>
        </div>
      }
    >
      {/* Report Section Tabs */}
      <div
        role="tablist"
        aria-label="Report sections"
        className="inline-flex flex-wrap items-center gap-1 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant p-1.5 shadow-sm"
      >
        {canReadDashboard && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'overview'}
            onClick={() => setActiveTab('overview')}
            className={`px-3.5 py-2 rounded-md font-label text-label-md transition-colors duration-state-change ${
              activeTab === 'overview'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:bg-teal-tint/40'
            }`}
          >
            Overview
          </button>
        )}
        {canReadValuation && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'valuation'}
            onClick={() => setActiveTab('valuation')}
            className={`px-3.5 py-2 rounded-md font-label text-label-md transition-colors duration-state-change ${
              activeTab === 'valuation'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:bg-teal-tint/40'
            }`}
          >
            Inventory Valuation
          </button>
        )}
        {canReadStock && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'movements'}
            onClick={() => setActiveTab('movements')}
            className={`px-3.5 py-2 rounded-md font-label text-label-md transition-colors duration-state-change ${
              activeTab === 'movements'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:bg-teal-tint/40'
            }`}
          >
            Stock Movements
          </button>
        )}
        {canRunReconciliation && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'reconciliation'}
            onClick={() => setActiveTab('reconciliation')}
            className={`px-3.5 py-2 rounded-md font-label text-label-md transition-colors duration-state-change ${
              activeTab === 'reconciliation'
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:bg-teal-tint/40'
            }`}
          >
            Inventory Reconciliation
          </button>
        )}
      </div>

      {/* TAB 1: Overview */}
      {activeTab === 'overview' && canReadDashboard && (
        <div className="space-y-5">
          {summaryLoading ? (
            <LoadingState />
          ) : summaryError ? (
            <ErrorState message={summaryError} onRetry={() => void loadSummary()} />
          ) : summary ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <KpiCard
                  title="Active Medicines"
                  value={String(summary.total_active_medicines)}
                  icon="medication"
                  tone="teal"
                  footerLeft="Catalogue SKUs"
                  footerRight={`${summary.total_active_batches} active batches`}
                />
                <KpiCard
                  title="Sellable Stock"
                  value={formatQuantity(summary.total_sellable_units)}
                  icon="check_circle"
                  tone="success"
                  footerLeft="Available units"
                  footerRight="FEFO eligible"
                />
                <KpiCard
                  title="Expired / Expiring Soon"
                  value={`${summary.expired_batch_count} / ${summary.expiring_soon_batch_count}`}
                  icon="event_busy"
                  tone="warning"
                  footerLeft="Expired vs soon"
                  footerRight="Batches"
                />
                <KpiCard
                  title="Low / Out of Stock"
                  value={`${summary.low_stock_medicine_count} / ${summary.out_of_stock_medicine_count}`}
                  icon="production_quantity_limits"
                  tone="error"
                  footerLeft="Below reorder"
                  footerRight="Medicines"
                />
              </div>

              <section className="p-5 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant shadow-card flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <h2 className="font-headline text-title-lg text-light-on-surface">
                    Dedicated Monitoring Screens
                  </h2>
                  <p className="font-body text-body-sm text-light-on-surface-variant mt-0.5">
                    Quarantined Units: {formatQuantity(summary.total_quarantined_units)} •
                    Blocked Units: {formatQuantity(summary.total_blocked_units)}
                  </p>
                </div>
                {canReadAlerts && (
                  <div className="flex flex-wrap gap-2.5">
                    <Link
                      to="/expiry"
                      className="px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-low text-light-on-surface hover:bg-teal-tint font-label text-label-md"
                    >
                      Open Expiry Report
                    </Link>
                    <Link
                      to="/low-stock"
                      className="px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-low text-light-on-surface hover:bg-teal-tint font-label text-label-md"
                    >
                      Open Low-Stock Report
                    </Link>
                  </div>
                )}
              </section>
            </>
          ) : null}
        </div>
      )}

      {/* TAB 2: Inventory Valuation (ADMIN / MANAGER / AUDITOR) */}
      {activeTab === 'valuation' && canReadValuation && (
        <div className="space-y-5">
          {valuation && (
            <>
              <div className="p-4 rounded-lg bg-teal-tint/60 border border-turquoise/40 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-title text-title-md text-light-on-surface">
                    Valuation Basis: {valuation.valuation_basis}
                  </span>
                  <span className="font-label text-label-sm text-light-on-surface-variant tabular-nums">
                    Business Date: {formatCalendarDate(valuation.business_date)}
                  </span>
                </div>
                <p className="font-body text-body-sm text-light-on-surface">
                  {valuation.valuation_disclaimer}
                </p>
                {valuation.limitations.length > 0 && (
                  <ul className="list-disc pl-5 text-body-sm text-light-on-surface-variant space-y-0.5">
                    {valuation.limitations.map((lim, i) => (
                      <li key={i}>{lim}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <KpiCard
                  title="Total Provenance Value"
                  value={formatInr(valuation.totals.total_provenance_value)}
                  icon="account_balance_wallet"
                  tone="teal"
                  footerLeft="Receipt-backed stock"
                  footerRight={`${formatQuantity(valuation.totals.total_valued_quantity)} units`}
                />
                <KpiCard
                  title="Sellable Stock Value"
                  value={formatInr(valuation.totals.sellable_receipt_value)}
                  icon="check_circle"
                  tone="success"
                  footerLeft="Sellable lots"
                  footerRight={`${formatQuantity(valuation.totals.sellable_valued_quantity)} units`}
                />
                <KpiCard
                  title="Quarantined & Blocked"
                  value={formatInr(
                    Number(valuation.totals.quarantined_provenance_value) +
                      Number(valuation.totals.blocked_provenance_value),
                  )}
                  icon="inventory_2"
                  tone="warning"
                  footerLeft="Non-sellable provenance"
                  footerRight={`${formatQuantity(
                    Number(valuation.totals.quarantined_valued_quantity) +
                      Number(valuation.totals.blocked_valued_quantity),
                  )} units`}
                />
                <KpiCard
                  title="Unvalued Surplus Qty"
                  value={formatQuantity(valuation.totals.total_unvalued_quantity)}
                  icon="help_outline"
                  tone="neutral"
                  footerLeft="Unlinked adjustments"
                  footerRight="No invented cost"
                />
              </div>
            </>
          )}

          <DataTable<BatchValuationItemRead>
            columns={valuationColumns}
            rows={valuation?.items ?? []}
            rowKey={(row) => row.batch_id}
            isLoading={valLoading}
            error={valError}
            onRetry={() => void loadValuation()}
            emptyIcon="account_balance_wallet"
            emptyTitle="No valued batches found"
            emptyDescription="Received batches with remaining receipt lots or physical stock appear here."
            toolbar={
              <FilterBar
                showClear={Boolean(valMedicineId)}
                onClear={() => {
                  setValMedicineId('');
                  setValPage(1);
                }}
                filters={
                  medicines.length > 0 ? (
                    <select
                      aria-label="Filter valuation by medicine"
                      value={valMedicineId}
                      onChange={(e) => {
                        setValMedicineId(e.target.value);
                        setValPage(1);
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
                  ) : undefined
                }
              />
            }
            pagination={
              valuation
                ? {
                    page: valuation.page,
                    pageSize: valuation.page_size,
                    total: valuation.total,
                    totalPages: valuation.total_pages,
                    onPageChange: setValPage,
                    onPageSizeChange: (next) => {
                      setValPageSize(next);
                      setValPage(1);
                    },
                    pageSizeOptions: [10, 25, 50],
                  }
                : undefined
            }
          />
        </div>
      )}

      {/* TAB 3: Stock Movements */}
      {activeTab === 'movements' && canReadStock && (
        <DataTable<StockMovementItemRead>
          columns={movementColumns}
          rows={movements?.items ?? []}
          rowKey={(row) => row.ledger_id}
          isLoading={movLoading}
          error={movError}
          onRetry={() => void loadMovements()}
          emptyIcon="swap_horiz"
          emptyTitle="No stock movements found"
          emptyDescription="Immutable stock ledger entries for purchases, sales, returns, and adjustments appear here."
          toolbar={
            <FilterBar
              showClear={hasMovementFilters}
              onClear={() => {
                setMovDateFrom('');
                setMovDateTo('');
                setMovMedicineId('');
                setMovTxType('');
                setMovRefType('');
                setMovBucket('');
                setMovPage(1);
              }}
              filters={
                <>
                  <input
                    type="date"
                    aria-label="Movement date from"
                    value={movDateFrom}
                    onChange={(e) => {
                      setMovDateFrom(e.target.value);
                      setMovPage(1);
                    }}
                    className="py-1.5 px-2.5 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  />
                  <input
                    type="date"
                    aria-label="Movement date to"
                    value={movDateTo}
                    onChange={(e) => {
                      setMovDateTo(e.target.value);
                      setMovPage(1);
                    }}
                    className="py-1.5 px-2.5 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  />
                  {medicines.length > 0 && (
                    <select
                      aria-label="Filter movements by medicine"
                      value={movMedicineId}
                      onChange={(e) => {
                        setMovMedicineId(e.target.value);
                        setMovPage(1);
                      }}
                      className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                    >
                      <option value="">All Medicines</option>
                      {medicines.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                  )}
                  <select
                    aria-label="Filter by movement type"
                    value={movTxType}
                    onChange={(e) => {
                      setMovTxType(e.target.value as LedgerTransactionType | '');
                      setMovPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Movement Types</option>
                    {MOVEMENT_TYPE_OPTIONS.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by reference type"
                    value={movRefType}
                    onChange={(e) => {
                      setMovRefType(e.target.value as LedgerReferenceType | '');
                      setMovPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All References</option>
                    {REFERENCE_TYPE_OPTIONS.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by bucket"
                    value={movBucket}
                    onChange={(e) => {
                      setMovBucket(e.target.value as InventoryBucket | '');
                      setMovPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Buckets</option>
                    <option value="SELLABLE">Sellable</option>
                    <option value="QUARANTINED">Quarantined</option>
                    <option value="BLOCKED">Blocked</option>
                  </select>
                  <select
                    aria-label="Sort movements order"
                    value={movSortDir}
                    onChange={(e) => {
                      setMovSortDir(e.target.value as 'asc' | 'desc');
                      setMovPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="desc">Newest First</option>
                    <option value="asc">Oldest First</option>
                  </select>
                </>
              }
            />
          }
          pagination={
            movements
              ? {
                  page: movements.page,
                  pageSize: movements.page_size,
                  total: movements.total,
                  totalPages: movements.total_pages,
                  onPageChange: setMovPage,
                  onPageSizeChange: (next) => {
                    setMovPageSize(next);
                    setMovPage(1);
                  },
                  pageSizeOptions: [10, 25, 50],
                }
              : undefined
          }
        />
      )}

      {/* TAB 4: Inventory Reconciliation (ADMIN / MANAGER / AUDITOR) */}
      {activeTab === 'reconciliation' && canRunReconciliation && (
        <div className="space-y-5">
          {reconciliation && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                <KpiCard
                  title="Reconciliation Status"
                  value={
                    reconciliation.status === 'CONSISTENT'
                      ? 'Consistent'
                      : 'Discrepancy'
                  }
                  icon={
                    reconciliation.status === 'CONSISTENT'
                      ? 'verified'
                      : 'warning'
                  }
                  tone={reconciliation.status === 'CONSISTENT' ? 'success' : 'error'}
                  footerLeft="Read-only audit check"
                  footerRight={formatCalendarDate(reconciliation.business_date)}
                />
                <KpiCard
                  title="Batches Checked"
                  value={String(reconciliation.total_batches_checked)}
                  icon="inventory_2"
                  tone="teal"
                  footerLeft="Bucket vs ledger"
                  footerRight="Batches"
                />
                <KpiCard
                  title="Discrepancies"
                  value={String(reconciliation.discrepancy_count)}
                  icon="rule"
                  tone={reconciliation.discrepancy_count > 0 ? 'error' : 'success'}
                  footerLeft="Detected mismatches"
                  footerRight="Count"
                />
                {reconciliation.total_receipt_value_remaining !== undefined ? (
                  <KpiCard
                    title="Receipt Value Remaining"
                    value={formatInr(reconciliation.total_receipt_value_remaining)}
                    icon="account_balance_wallet"
                    tone="teal"
                    footerLeft="FIFO lot balance"
                    footerRight="INR"
                  />
                ) : (
                  <KpiCard
                    title="Valuation Scope"
                    value="Operational"
                    icon="visibility"
                    tone="neutral"
                    footerLeft="Cost totals omitted"
                    footerRight="Manager view"
                  />
                )}
              </div>

              {reconciliation.discrepancies.length > 0 && (
                <section className="p-4 rounded-lg bg-error-container text-on-error-container border border-error space-y-2">
                  <h2 className="font-title text-title-md">Detected Discrepancies</h2>
                  <ul className="list-disc pl-5 text-body-sm space-y-1">
                    {reconciliation.discrepancies.map((d, i) => (
                      <li key={`${d.code}-${i}`}>
                        <strong>[{d.severity}]</strong> {d.batch_number ? `${d.batch_number}: ` : ''}
                        {d.message}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}

          <DataTable<BatchReconciliationRead>
            columns={reconciliationColumns}
            rows={reconciliation?.batches ?? []}
            rowKey={(row) => row.batch_id}
            isLoading={recLoading}
            error={recError}
            onRetry={() => void loadReconciliation()}
            emptyIcon="rule"
            emptyTitle="No batches to reconcile"
            emptyDescription="Received batches and ledger balances will be checked here."
          />
        </div>
      )}
    </PageContainer>
  );
}
