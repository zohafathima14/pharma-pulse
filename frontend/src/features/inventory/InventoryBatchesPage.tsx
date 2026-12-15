import { useCallback, useEffect, useMemo, useState } from 'react';
import { batchesApi } from '../../api/endpoints/batches';
import { inventoryApi } from '../../api/endpoints/inventory';
import { medicinesApi } from '../../api/endpoints/medicines';
import { reportsApi } from '../../api/endpoints/reports';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { isApiError } from '../../api/errors';
import type {
  AdjustmentSortField,
  AdjustmentType,
  BatchRead,
  BatchSortField,
  BatchStatus,
  DashboardSummaryRead,
  InventoryBucket,
  MedicineRead,
  StockAdjustmentRead,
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
  type DataTableColumn,
} from '../../components/ui';
import { formatInr, formatQuantity } from '../../utils/currency';
import { formatCalendarDate, formatDateTime } from '../../utils/date';
import { BatchDetailDrawer } from './BatchDetailDrawer';
import {
  ADJUSTMENT_TYPE_META,
  BATCH_STATUS_META,
  BUCKET_LABELS,
  getExpiryIndicator,
  getTodayUtcDateString,
} from './inventoryHelpers';
import { StockAdjustmentModal } from './StockAdjustmentModal';

type InventoryTab = 'batches' | 'adjustments';

export function InventoryBatchesPage() {
  const { hasPermission, isInitializing } = useAuth();
  const canReadBatches = hasPermission(PERMISSIONS.BATCHES_READ);
  const canReadStock = hasPermission(PERMISSIONS.STOCK_READ);
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);
  const canReadDashboard = hasPermission(PERMISSIONS.DASHBOARD_READ);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadSuppliers = hasPermission(PERMISSIONS.SUPPLIERS_READ);

  const [activeTab, setActiveTab] = useState<InventoryTab>('batches');

  useEffect(() => {
    if (!isInitializing && !canReadBatches && canReadStock) {
      setActiveTab('adjustments');
    }
  }, [isInitializing, canReadBatches, canReadStock]);

  // Shared lookup caches to resolve medicine and supplier names without N+1 requests.
  const [summary, setSummary] = useState<DashboardSummaryRead | null>(null);
  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierRead[]>([]);
  const [knownBatches, setKnownBatches] = useState<Record<string, BatchRead>>({});
  const [refreshVersion, setRefreshVersion] = useState(0);

  // Batch Inventory tab state
  const [batches, setBatches] = useState<BatchRead[]>([]);
  const [batchTotal, setBatchTotal] = useState(0);
  const [batchTotalPages, setBatchTotalPages] = useState(0);
  const [batchPage, setBatchPage] = useState(1);
  const [batchPageSize, setBatchPageSize] = useState(10);
  const [batchSearch, setBatchSearch] = useState('');
  const [batchMedicineId, setBatchMedicineId] = useState('');
  const [batchSupplierId, setBatchSupplierId] = useState('');
  const [batchStatusFilter, setBatchStatusFilter] = useState<BatchStatus | ''>('');
  const [expiredFilter, setExpiredFilter] = useState<'all' | 'active_only' | 'expired_only'>(
    'all',
  );
  const [batchSortBy, setBatchSortBy] = useState<BatchSortField>('expiry_date');
  const [batchSortDir, setBatchSortDir] = useState<'asc' | 'desc'>('asc');
  const [batchesLoading, setBatchesLoading] = useState(true);
  const [batchesError, setBatchesError] = useState<string | null>(null);

  // Stock Adjustments tab state
  const [adjustments, setAdjustments] = useState<StockAdjustmentRead[]>([]);
  const [adjTotal, setAdjTotal] = useState(0);
  const [adjTotalPages, setAdjTotalPages] = useState(0);
  const [adjPage, setAdjPage] = useState(1);
  const [adjPageSize, setAdjPageSize] = useState(10);
  const [adjMedicineId, setAdjMedicineId] = useState('');
  const [adjTypeFilter, setAdjTypeFilter] = useState<AdjustmentType | ''>('');
  const [adjBucketFilter, setAdjBucketFilter] = useState<InventoryBucket | ''>('');
  const [adjSortBy, setAdjSortBy] = useState<AdjustmentSortField>('created_at');
  const [adjSortDir, setAdjSortDir] = useState<'asc' | 'desc'>('desc');
  const [adjLoading, setAdjLoading] = useState(false);
  const [adjError, setAdjError] = useState<string | null>(null);

  // Drawer & Modal state
  const [selectedBatch, setSelectedBatch] = useState<BatchRead | null>(null);
  const [adjustmentModalOpen, setAdjustmentModalOpen] = useState(false);
  const [adjustmentInitialBatch, setAdjustmentInitialBatch] = useState<BatchRead | null>(null);

  const businessDate = summary?.business_date ?? getTodayUtcDateString();
  const urgentDays = summary?.thresholds.urgent_days ?? 7;
  const warningDays = summary?.thresholds.warning_days ?? 30;

  // Load summary KPIs when refreshVersion changes.
  useEffect(() => {
    if (!canReadDashboard) return;
    const controller = new AbortController();
    reportsApi
      .getDashboardSummary(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setSummary(res);
        }
      })
      .catch(() => {
        // Non-fatal: batch inventory table remains usable even if KPI summary fails.
      });
    return () => controller.abort();
  }, [canReadDashboard, refreshVersion]);

  // Load medicine & supplier lookup maps once.
  useEffect(() => {
    const controller = new AbortController();

    async function loadLookups() {
      if (canReadMedicines) {
        try {
          const first = await medicinesApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          let allMeds = first.items;
          if (first.total_pages > 1) {
            const extraPages = Array.from(
              { length: Math.min(first.total_pages, 5) - 1 },
              (_, idx) =>
                medicinesApi.list(
                  { page: idx + 2, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
                  controller.signal,
                ),
            );
            const rest = await Promise.all(extraPages);
            allMeds = [allMeds, ...rest.map((r) => r.items)].flat();
          }
          if (!controller.signal.aborted) {
            setMedicines(allMeds);
          }
        } catch {
          // Non-fatal lookup failure; UI falls back to ID labels.
        }
      }

      if (canReadSuppliers) {
        try {
          const first = await suppliersApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          let allSuppliers = first.items;
          if (first.total_pages > 1) {
            const extraPages = Array.from(
              { length: Math.min(first.total_pages, 5) - 1 },
              (_, idx) =>
                suppliersApi.list(
                  { page: idx + 2, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
                  controller.signal,
                ),
            );
            const rest = await Promise.all(extraPages);
            allSuppliers = [allSuppliers, ...rest.map((r) => r.items)].flat();
          }
          if (!controller.signal.aborted) {
            setSuppliers(allSuppliers);
          }
        } catch {
          // Non-fatal lookup failure.
        }
      }
    }

    void loadLookups();
    return () => controller.abort();
  }, [canReadMedicines, canReadSuppliers]);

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

  // Load paginated batch inventory.
  const loadBatches = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadBatches) return;
      setBatchesLoading(true);
      setBatchesError(null);
      try {
        const res = await batchesApi.list(
          {
            page: batchPage,
            page_size: batchPageSize,
            batch_number: batchSearch.trim() || undefined,
            medicine_id: batchMedicineId || undefined,
            supplier_id: batchSupplierId || undefined,
            status: batchStatusFilter || undefined,
            expired_only:
              expiredFilter === 'all' ? undefined : expiredFilter === 'expired_only',
            sort_by: batchSortBy,
            sort_dir: batchSortDir,
          },
          signal,
        );
        if (signal?.aborted) return;
        setBatches(res.items);
        setBatchTotal(res.total);
        setBatchTotalPages(res.total_pages);
        setKnownBatches((prev) => {
          const next = { ...prev };
          for (const b of res.items) next[b.id] = b;
          return next;
        });
        setSelectedBatch((current) =>
          current ? (res.items.find((b) => b.id === current.id) ?? current) : null,
        );
      } catch (err) {
        if (signal?.aborted) return;
        setBatchesError(
          isApiError(err) ? err.message : 'Unable to load batch inventory.',
        );
      } finally {
        if (!signal?.aborted) {
          setBatchesLoading(false);
        }
      }
    },
    [
      canReadBatches,
      batchPage,
      batchPageSize,
      batchSearch,
      batchMedicineId,
      batchSupplierId,
      batchStatusFilter,
      expiredFilter,
      batchSortBy,
      batchSortDir,
      refreshVersion,
    ],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadBatches(controller.signal);
    return () => controller.abort();
  }, [loadBatches]);

  // Load paginated stock adjustment history when adjustments tab is active.
  const loadAdjustments = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadStock || activeTab !== 'adjustments') return;
      setAdjLoading(true);
      setAdjError(null);
      try {
        const res = await inventoryApi.listAdjustments(
          {
            page: adjPage,
            page_size: adjPageSize,
            medicine_id: adjMedicineId || undefined,
            adjustment_type: adjTypeFilter || undefined,
            inventory_bucket: adjBucketFilter || undefined,
            sort_by: adjSortBy,
            sort_dir: adjSortDir,
          },
          signal,
        );
        if (signal?.aborted) return;
        setAdjustments(res.items);
        setAdjTotal(res.total);
        setAdjTotalPages(res.total_pages);
      } catch (err) {
        if (signal?.aborted) return;
        setAdjError(
          isApiError(err) ? err.message : 'Unable to load stock adjustments history.',
        );
      } finally {
        if (!signal?.aborted) {
          setAdjLoading(false);
        }
      }
    },
    [
      canReadStock,
      activeTab,
      adjPage,
      adjPageSize,
      adjMedicineId,
      adjTypeFilter,
      adjBucketFilter,
      adjSortBy,
      adjSortDir,
      refreshVersion,
    ],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadAdjustments(controller.signal);
    return () => controller.abort();
  }, [loadAdjustments]);

  const hasActiveBatchFilters = Boolean(
    batchSearch.trim() ||
      batchMedicineId ||
      batchSupplierId ||
      batchStatusFilter ||
      expiredFilter !== 'all',
  );

  const hasActiveAdjFilters = Boolean(
    adjMedicineId || adjTypeFilter || adjBucketFilter,
  );

  function handleBatchSort(sortKey: string) {
    const field = sortKey as BatchSortField;
    if (batchSortBy === field) {
      setBatchSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setBatchSortBy(field);
      setBatchSortDir('asc');
    }
    setBatchPage(1);
  }

  function handleAdjSort(sortKey: string) {
    const field = sortKey as AdjustmentSortField;
    if (adjSortBy === field) {
      setAdjSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setAdjSortBy(field);
      setAdjSortDir('desc');
    }
    setAdjPage(1);
  }

  function openAdjustmentModal(batch: BatchRead | null = null) {
    setSelectedBatch(null);
    setAdjustmentInitialBatch(batch);
    setAdjustmentModalOpen(true);
  }

  const batchColumns = useMemo<DataTableColumn<BatchRead>[]>(() => {
    const cols: DataTableColumn<BatchRead>[] = [
      {
        key: 'medicine',
        header: 'Medicine',
        render: (row) => {
          const med = medicineMap[row.medicine_id];
          return (
            <div className="min-w-[150px]">
              <p className="font-title text-title-md text-light-on-surface">
                {med?.name ?? 'Medicine'}
              </p>
              <p className="font-mono text-mono-md text-light-on-surface-variant">
                {med?.medicine_code ?? row.medicine_id.slice(0, 8)}
              </p>
            </div>
          );
        },
      },
      {
        key: 'batch_number',
        header: 'Batch #',
        sortKey: 'batch_number',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {row.batch_number}
          </span>
        ),
      },
      {
        key: 'supplier',
        header: 'Supplier',
        render: (row) => {
          const sup = row.supplier_id ? supplierMap[row.supplier_id] : undefined;
          return (
            <span className="font-body text-body-sm text-light-on-surface-variant">
              {sup?.name ?? (row.supplier_id ? 'Unknown' : '—')}
            </span>
          );
        },
      },
      {
        key: 'expiry_date',
        header: 'Expiry Date',
        sortKey: 'expiry_date',
        render: (row) => {
          const exp = getExpiryIndicator(
            row.expiry_date,
            businessDate,
            urgentDays,
            warningDays,
          );
          return (
            <div className="space-y-0.5 whitespace-nowrap">
              <span className={`font-body text-body-sm tabular-nums block ${exp.dateClass}`}>
                {formatCalendarDate(row.expiry_date)}
              </span>
              {exp.label && <StatusBadge tone={exp.tone}>{exp.label}</StatusBadge>}
            </div>
          );
        },
      },
      {
        key: 'sellable_quantity',
        header: 'Sellable',
        align: 'right',
        sortKey: 'sellable_quantity',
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
        render: (row) => {
          const hasQty = Number(row.quarantined_quantity) > 0;
          return (
            <span
              className={
                hasQty
                  ? 'inline-flex items-center px-2 py-0.5 rounded bg-warning-container/80 text-on-warning-container font-label text-label-sm tabular-nums'
                  : 'font-body text-body-sm text-light-on-surface-variant tabular-nums'
              }
            >
              {formatQuantity(row.quarantined_quantity)}
            </span>
          );
        },
      },
      {
        key: 'blocked_quantity',
        header: 'Blocked',
        align: 'right',
        render: (row) => {
          const hasQty = Number(row.blocked_quantity) > 0;
          return (
            <span
              className={
                hasQty
                  ? 'inline-flex items-center px-2 py-0.5 rounded bg-error-container/80 text-on-error-container font-label text-label-sm tabular-nums'
                  : 'font-body text-body-sm text-light-on-surface-variant tabular-nums'
              }
            >
              {formatQuantity(row.blocked_quantity)}
            </span>
          );
        },
      },
    ];

    if (canReadCosts) {
      cols.push({
        key: 'purchase_cost_reference',
        header: 'Unit Cost',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums">
            {row.purchase_cost_reference ? formatInr(row.purchase_cost_reference) : '—'}
          </span>
        ),
      });
    }

    cols.push(
      {
        key: 'status',
        header: 'Batch Status',
        render: (row) => {
          const meta = BATCH_STATUS_META[row.status];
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
              setSelectedBatch(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm"
          >
            Details
          </button>
        ),
      },
    );

    return cols;
  }, [
    medicineMap,
    supplierMap,
    businessDate,
    urgentDays,
    warningDays,
    canReadCosts,
  ]);

  const adjustmentColumns = useMemo<DataTableColumn<StockAdjustmentRead>[]>(
    () => [
      {
        key: 'adjustment_reference',
        header: 'Reference',
        sortKey: 'adjustment_reference',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {row.adjustment_reference}
          </span>
        ),
      },
      {
        key: 'medicine',
        header: 'Medicine',
        render: (row) => {
          const med = medicineMap[row.medicine_id];
          return (
            <div>
              <p className="font-title text-title-md text-light-on-surface">
                {med?.name ?? 'Medicine'}
              </p>
              <p className="font-mono text-mono-md text-light-on-surface-variant">
                {med?.medicine_code ?? row.medicine_id.slice(0, 8)}
              </p>
            </div>
          );
        },
      },
      {
        key: 'batch',
        header: 'Batch',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {knownBatches[row.batch_id]?.batch_number ?? row.batch_id.slice(0, 8)}
          </span>
        ),
      },
      {
        key: 'adjustment_type',
        header: 'Type',
        sortKey: 'adjustment_type',
        render: (row) => {
          const meta = ADJUSTMENT_TYPE_META[row.adjustment_type];
          return <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>;
        },
      },
      {
        key: 'bucket',
        header: 'Bucket Flow',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface whitespace-nowrap">
            {row.target_bucket
              ? `${BUCKET_LABELS[row.inventory_bucket]} → ${BUCKET_LABELS[row.target_bucket]}`
              : BUCKET_LABELS[row.inventory_bucket]}
          </span>
        ),
      },
      {
        key: 'quantity',
        header: 'Change',
        align: 'right',
        sortKey: 'quantity',
        render: (row) => {
          const isPositive = Number(row.quantity_change) > 0 && !row.target_bucket;
          const display = row.target_bucket
            ? formatQuantity(row.quantity)
            : `${isPositive ? '+' : '-'}${formatQuantity(row.quantity)}`;
          return (
            <span
              className={`font-label text-label-sm tabular-nums ${
                row.target_bucket
                  ? 'text-turquoise'
                  : isPositive
                    ? 'text-success'
                    : 'text-error'
              }`}
            >
              {display}
            </span>
          );
        },
      },
      {
        key: 'balances',
        header: 'Prev → New',
        align: 'right',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
            {formatQuantity(row.previous_quantity)} &rarr; {formatQuantity(row.new_quantity)}
          </span>
        ),
      },
      {
        key: 'reason',
        header: 'Reason',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant line-clamp-2 max-w-xs">
            {row.reason}
          </span>
        ),
      },
      {
        key: 'created_at',
        header: 'Created At',
        sortKey: 'created_at',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
            {formatDateTime(row.created_at)}
          </span>
        ),
      },
    ],
    [medicineMap, knownBatches],
  );

  return (
    <PageContainer
      title="Inventory & Batches"
      subtitle="Monitor medicine batches across sellable, quarantined, and blocked stock buckets."
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          {canReadBatches && canReadStock && (
            <div
              role="tablist"
              aria-label="Inventory views"
              className="inline-flex items-center rounded-md bg-light-surface-container-low border border-light-outline-variant p-0.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'batches'}
                onClick={() => setActiveTab('batches')}
                className={`px-3 py-1.5 rounded font-label text-label-md transition-colors duration-state-change ${
                  activeTab === 'batches'
                    ? 'bg-light-primary text-light-on-primary'
                    : 'text-light-on-surface-variant hover:text-light-on-surface'
                }`}
              >
                Batch Inventory
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'adjustments'}
                onClick={() => setActiveTab('adjustments')}
                className={`px-3 py-1.5 rounded font-label text-label-md transition-colors duration-state-change ${
                  activeTab === 'adjustments'
                    ? 'bg-light-primary text-light-on-primary'
                    : 'text-light-on-surface-variant hover:text-light-on-surface'
                }`}
              >
                Stock Adjustments
              </button>
            </div>
          )}

          <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]}>
            <button
              type="button"
              onClick={() => openAdjustmentModal(null)}
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg transition-colors duration-state-change shadow-sm"
            >
              <MaterialIcon name="tune" size={18} />
              <span>New Stock Adjustment</span>
            </button>
          </RoleGuard>
        </div>
      }
    >
      {/* 4 Summary KPI Cards */}
      <section
        aria-label="Inventory Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <KpiCard
          title="Active Batches"
          value={summary ? String(summary.total_active_batches) : String(batchTotal)}
          icon="inventory_2"
          tone="teal"
          footerLeft={<span className="text-turquoise">Batch lot count</span>}
          footerRight={
            summary
              ? `${summary.total_active_medicines} active medicines`
              : `${medicines.length} medicines`
          }
        />
        <KpiCard
          title="Sellable Stock"
          value={summary ? formatQuantity(summary.total_sellable_units) : '—'}
          icon="check_circle"
          tone="success"
          footerLeft={<span className="text-success">Dispensing units</span>}
          footerRight="FEFO eligible units"
        />
        <KpiCard
          title="Quarantined Stock"
          value={summary ? formatQuantity(summary.total_quarantined_units) : '—'}
          icon="hourglass_top"
          tone="warning"
          footerLeft={<span className="text-warning">Held units</span>}
          footerRight="Excluded from sales"
        />
        <KpiCard
          title="Blocked Stock"
          value={summary ? formatQuantity(summary.total_blocked_units) : '—'}
          icon="block"
          tone="error"
          footerLeft={<span className="text-error">Locked stock</span>}
          footerRight={
            summary
              ? `${summary.expired_batch_count} expired batch(es)`
              : 'Locked units'
          }
        />
      </section>

      {activeTab === 'batches' && canReadBatches && (
        <DataTable<BatchRead>
          columns={batchColumns}
          rows={batches}
          rowKey={(row) => row.id}
          isLoading={batchesLoading}
          error={batchesError}
          onRetry={() => void loadBatches()}
          sortBy={batchSortBy}
          sortDir={batchSortDir}
          onSortChange={handleBatchSort}
          onRowClick={(row) => setSelectedBatch(row)}
          emptyIcon={hasActiveBatchFilters ? 'search_off' : 'inventory_2'}
          emptyTitle={
            hasActiveBatchFilters ? 'No matching batches found' : 'No batches in inventory yet'
          }
          emptyDescription={
            hasActiveBatchFilters
              ? 'No batch lots match your current batch number, medicine, supplier, status, or expiry filters.'
              : 'Batches are created automatically when supplier purchase receipts are received.'
          }
          emptyAction={
            hasActiveBatchFilters ? (
              <button
                type="button"
                onClick={() => {
                  setBatchSearch('');
                  setBatchMedicineId('');
                  setBatchSupplierId('');
                  setBatchStatusFilter('');
                  setExpiredFilter('all');
                  setBatchPage(1);
                }}
                className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
              >
                Clear Filters
              </button>
            ) : undefined
          }
          toolbar={
            <FilterBar
              searchValue={batchSearch}
              onSearchChange={(val) => {
                setBatchSearch(val);
                setBatchPage(1);
              }}
              searchPlaceholder="Search by batch #..."
              searchAriaLabel="Search by batch number"
              showClear={hasActiveBatchFilters}
              onClear={() => {
                setBatchSearch('');
                setBatchMedicineId('');
                setBatchSupplierId('');
                setBatchStatusFilter('');
                setExpiredFilter('all');
                setBatchPage(1);
              }}
              filters={
                <>
                  <select
                    aria-label="Filter by medicine"
                    value={batchMedicineId}
                    onChange={(e) => {
                      setBatchMedicineId(e.target.value);
                      setBatchPage(1);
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

                  <select
                    aria-label="Filter by supplier"
                    value={batchSupplierId}
                    onChange={(e) => {
                      setBatchSupplierId(e.target.value);
                      setBatchPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Suppliers</option>
                    {suppliers.map((sup) => (
                      <option key={sup.id} value={sup.id}>
                        {sup.name}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Filter by batch status"
                    value={batchStatusFilter}
                    onChange={(e) => {
                      setBatchStatusFilter(e.target.value as BatchStatus | '');
                      setBatchPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Statuses</option>
                    <option value="ACTIVE">Active</option>
                    <option value="BLOCKED">Blocked</option>
                    <option value="CLOSED">Closed</option>
                  </select>

                  <select
                    aria-label="Filter by expiry state"
                    value={expiredFilter}
                    onChange={(e) => {
                      setExpiredFilter(
                        e.target.value as 'all' | 'active_only' | 'expired_only',
                      );
                      setBatchPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="all">All Expiry States</option>
                    <option value="active_only">Not Expired</option>
                    <option value="expired_only">Expired Only</option>
                  </select>
                </>
              }
            />
          }
          pagination={{
            page: batchPage,
            pageSize: batchPageSize,
            total: batchTotal,
            totalPages: batchTotalPages,
            onPageChange: setBatchPage,
            onPageSizeChange: (next) => {
              setBatchPageSize(next);
              setBatchPage(1);
            },
            pageSizeOptions: [10, 25, 50],
          }}
        />
      )}

      {activeTab === 'adjustments' && canReadStock && (
        <DataTable<StockAdjustmentRead>
          columns={adjustmentColumns}
          rows={adjustments}
          rowKey={(row) => row.id}
          isLoading={adjLoading}
          error={adjError}
          onRetry={() => void loadAdjustments()}
          sortBy={adjSortBy}
          sortDir={adjSortDir}
          onSortChange={handleAdjSort}
          emptyIcon="tune"
          emptyTitle={
            hasActiveAdjFilters
              ? 'No matching adjustments found'
              : 'No stock adjustments recorded yet'
          }
          emptyDescription={
            hasActiveAdjFilters
              ? 'No adjustment entries match the selected filters.'
              : 'Manual deductions, surplus additions, and bucket transfers appear here.'
          }
          toolbar={
            <FilterBar
              showClear={hasActiveAdjFilters}
              onClear={() => {
                setAdjMedicineId('');
                setAdjTypeFilter('');
                setAdjBucketFilter('');
                setAdjPage(1);
              }}
              filters={
                <>
                  <select
                    aria-label="Filter adjustments by medicine"
                    value={adjMedicineId}
                    onChange={(e) => {
                      setAdjMedicineId(e.target.value);
                      setAdjPage(1);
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

                  <select
                    aria-label="Filter by adjustment type"
                    value={adjTypeFilter}
                    onChange={(e) => {
                      setAdjTypeFilter(e.target.value as AdjustmentType | '');
                      setAdjPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Types</option>
                    {(Object.keys(ADJUSTMENT_TYPE_META) as AdjustmentType[]).map((type) => (
                      <option key={type} value={type}>
                        {ADJUSTMENT_TYPE_META[type].label}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Filter by inventory bucket"
                    value={adjBucketFilter}
                    onChange={(e) => {
                      setAdjBucketFilter(e.target.value as InventoryBucket | '');
                      setAdjPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Buckets</option>
                    <option value="SELLABLE">Sellable</option>
                    <option value="QUARANTINED">Quarantined</option>
                    <option value="BLOCKED">Blocked</option>
                  </select>
                </>
              }
              actions={
                !hasPermission(PERMISSIONS.STOCK_ADJUST) ? (
                  <StatusBadge tone="warning">Read-only access</StatusBadge>
                ) : undefined
              }
            />
          }
          pagination={{
            page: adjPage,
            pageSize: adjPageSize,
            total: adjTotal,
            totalPages: adjTotalPages,
            onPageChange: setAdjPage,
            onPageSizeChange: (next) => {
              setAdjPageSize(next);
              setAdjPage(1);
            },
            pageSizeOptions: [10, 25, 50],
          }}
        />
      )}

      <BatchDetailDrawer
        batch={selectedBatch}
        medicine={selectedBatch ? (medicineMap[selectedBatch.medicine_id] ?? null) : null}
        supplier={
          selectedBatch?.supplier_id
            ? (supplierMap[selectedBatch.supplier_id] ?? null)
            : null
        }
        businessDate={businessDate}
        urgentDays={urgentDays}
        warningDays={warningDays}
        onClose={() => setSelectedBatch(null)}
        onAdjustBatch={(batch) => openAdjustmentModal(batch)}
      />

      <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]}>
        <StockAdjustmentModal
          open={adjustmentModalOpen}
          onClose={() => setAdjustmentModalOpen(false)}
          onCreated={() => {
            setRefreshVersion((v) => v + 1);
          }}
          medicines={medicines}
          cachedBatches={Object.values(knownBatches)}
          initialBatch={adjustmentInitialBatch}
        />
      </RoleGuard>
    </PageContainer>
  );
}
