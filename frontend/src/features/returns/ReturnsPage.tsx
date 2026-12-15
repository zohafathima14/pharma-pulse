import { useCallback, useEffect, useMemo, useState } from 'react';
import { batchesApi } from '../../api/endpoints/batches';
import { inventoryApi } from '../../api/endpoints/inventory';
import { medicinesApi } from '../../api/endpoints/medicines';
import { purchasesApi } from '../../api/endpoints/purchases';
import { returnsApi } from '../../api/endpoints/returns';
import { salesApi } from '../../api/endpoints/sales';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { isApiError } from '../../api/errors';
import type {
  AdjustmentType,
  BatchRead,
  InventoryBucket,
  MedicineRead,
  PurchaseRead,
  ReturnApprovalStatus,
  SaleRead,
  SaleReturnRead,
  StockAdjustmentRead,
  SupplierRead,
  SupplierReturnRead,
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
import { StockAdjustmentModal } from '../inventory/StockAdjustmentModal';
import { ADJUSTMENT_TYPE_META, BUCKET_LABELS } from '../inventory/inventoryHelpers';
import { CustomerReturnFormModal } from './CustomerReturnFormModal';
import { SaleReturnDetailDrawer } from './SaleReturnDetailDrawer';
import { SupplierReturnDetailDrawer } from './SupplierReturnDetailDrawer';
import { SupplierReturnFormModal } from './SupplierReturnFormModal';
import { RETURN_APPROVAL_META } from './returnHelpers';

type ReturnsTab = 'customer' | 'supplier' | 'adjustments';

export function ReturnsPage() {
  const { hasPermission, isInitializing } = useAuth();
  const canReadReturns = hasPermission(PERMISSIONS.RETURNS_READ);
  const canReadPurchases = hasPermission(PERMISSIONS.PURCHASES_READ);
  const canReadSales = hasPermission(PERMISSIONS.SALES_READ);
  const canReadStock = hasPermission(PERMISSIONS.STOCK_READ);
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadSuppliers = hasPermission(PERMISSIONS.SUPPLIERS_READ);
  const canReadBatches = hasPermission(PERMISSIONS.BATCHES_READ);

  const [activeTab, setActiveTab] = useState<ReturnsTab>('customer');

  useEffect(() => {
    if (isInitializing) return;
    if (!canReadReturns) {
      if (canReadPurchases) setActiveTab('supplier');
      else if (canReadStock) setActiveTab('adjustments');
    }
  }, [isInitializing, canReadReturns, canReadPurchases, canReadStock]);

  // Shared lookup caches
  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierRead[]>([]);
  const [batches, setBatches] = useState<BatchRead[]>([]);
  const [postedSales, setPostedSales] = useState<SaleRead[]>([]);
  const [receivedPurchases, setReceivedPurchases] = useState<PurchaseRead[]>([]);
  const [refreshVersion, setRefreshVersion] = useState(0);

  // Customer Returns tab state (scoped by selected POSTED sale per backend API)
  const [selectedSaleId, setSelectedSaleId] = useState('');
  const [saleReturns, setSaleReturns] = useState<SaleReturnRead[]>([]);
  const [saleRetTotal, setSaleRetTotal] = useState(0);
  const [saleRetTotalPages, setSaleRetTotalPages] = useState(0);
  const [saleRetPage, setSaleRetPage] = useState(1);
  const [saleRetPageSize, setSaleRetPageSize] = useState(10);
  const [approvalFilter, setApprovalFilter] = useState<ReturnApprovalStatus | ''>('');
  const [saleRetLoading, setSaleRetLoading] = useState(false);
  const [saleRetError, setSaleRetError] = useState<string | null>(null);

  // Supplier Returns tab state (scoped by selected RECEIVED purchase per backend API)
  const [selectedPurchaseId, setSelectedPurchaseId] = useState('');
  const [supplierReturns, setSupplierReturns] = useState<SupplierReturnRead[]>([]);
  const [supRetTotal, setSupRetTotal] = useState(0);
  const [supRetTotalPages, setSupRetTotalPages] = useState(0);
  const [supRetPage, setSupRetPage] = useState(1);
  const [supRetPageSize, setSupRetPageSize] = useState(10);
  const [supRetLoading, setSupRetLoading] = useState(false);
  const [supRetError, setSupRetError] = useState<string | null>(null);

  // Stock Adjustments tab state (reuses inventoryApi.listAdjustments + StockAdjustmentModal)
  const [adjustments, setAdjustments] = useState<StockAdjustmentRead[]>([]);
  const [adjTotal, setAdjTotal] = useState(0);
  const [adjTotalPages, setAdjTotalPages] = useState(0);
  const [adjPage, setAdjPage] = useState(1);
  const [adjPageSize, setAdjPageSize] = useState(10);
  const [adjTypeFilter, setAdjTypeFilter] = useState<AdjustmentType | ''>('');
  const [adjBucketFilter, setAdjBucketFilter] = useState<InventoryBucket | ''>('');
  const [adjLoading, setAdjLoading] = useState(false);
  const [adjError, setAdjError] = useState<string | null>(null);

  // Modals & Drawers
  const [custModalOpen, setCustModalOpen] = useState(false);
  const [supModalOpen, setSupModalOpen] = useState(false);
  const [adjModalOpen, setAdjModalOpen] = useState(false);
  const [selectedSaleReturn, setSelectedSaleReturn] = useState<SaleReturnRead | null>(null);
  const [selectedSupplierReturn, setSelectedSupplierReturn] =
    useState<SupplierReturnRead | null>(null);

  // Load lookup collections
  useEffect(() => {
    const controller = new AbortController();

    async function loadLookups() {
      if (canReadMedicines) {
        try {
          const res = await medicinesApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          if (!controller.signal.aborted) setMedicines(res.items);
        } catch {
          // Non-fatal
        }
      }
      if (canReadSuppliers) {
        try {
          const res = await suppliersApi.list(
            { page: 1, page_size: 100, sort_by: 'name', sort_dir: 'asc' },
            controller.signal,
          );
          if (!controller.signal.aborted) setSuppliers(res.items);
        } catch {
          // Non-fatal
        }
      }
      if (canReadBatches) {
        try {
          const res = await batchesApi.list(
            { page: 1, page_size: 100, sort_by: 'expiry_date', sort_dir: 'asc' },
            controller.signal,
          );
          if (!controller.signal.aborted) setBatches(res.items);
        } catch {
          // Non-fatal
        }
      }
      if (canReadSales) {
        try {
          const res = await salesApi.list(
            { page: 1, page_size: 50, status: 'POSTED', sort_by: 'sale_date', sort_dir: 'desc' },
            controller.signal,
          );
          if (!controller.signal.aborted) {
            setPostedSales(res.items);
            setSelectedSaleId((prev) =>
              prev && res.items.some((s) => s.id === prev) ? prev : (res.items[0]?.id ?? ''),
            );
          }
        } catch {
          // Non-fatal
        }
      }
      if (canReadPurchases) {
        try {
          const res = await purchasesApi.list(
            {
              page: 1,
              page_size: 50,
              status: 'RECEIVED',
              sort_by: 'purchase_date',
              sort_dir: 'desc',
            },
            controller.signal,
          );
          if (!controller.signal.aborted) {
            setReceivedPurchases(res.items);
            setSelectedPurchaseId((prev) =>
              prev && res.items.some((p) => p.id === prev) ? prev : (res.items[0]?.id ?? ''),
            );
          }
        } catch {
          // Non-fatal
        }
      }
    }

    void loadLookups();
    return () => controller.abort();
  }, [
    canReadMedicines,
    canReadSuppliers,
    canReadBatches,
    canReadSales,
    canReadPurchases,
    refreshVersion,
  ]);

  const loadSaleReturns = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadReturns || !selectedSaleId) {
        setSaleReturns([]);
        setSaleRetTotal(0);
        setSaleRetTotalPages(0);
        return;
      }
      setSaleRetLoading(true);
      setSaleRetError(null);
      try {
        const res = await returnsApi.listForSale(
          selectedSaleId,
          {
            page: saleRetPage,
            page_size: saleRetPageSize,
            approval_status: approvalFilter || undefined,
            sort_by: 'created_at',
            sort_dir: 'desc',
          },
          signal,
        );
        if (signal?.aborted) return;
        setSaleReturns(res.items);
        setSaleRetTotal(res.total);
        setSaleRetTotalPages(res.total_pages);
        setSelectedSaleReturn((cur) =>
          cur ? (res.items.find((r) => r.id === cur.id) ?? cur) : null,
        );
      } catch (err) {
        if (signal?.aborted) return;
        setSaleRetError(
          isApiError(err) ? err.message : 'Unable to load customer returns for sale.',
        );
      } finally {
        if (!signal?.aborted) setSaleRetLoading(false);
      }
    },
    [
      canReadReturns,
      selectedSaleId,
      saleRetPage,
      saleRetPageSize,
      approvalFilter,
      refreshVersion,
    ],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSaleReturns(controller.signal);
    return () => controller.abort();
  }, [loadSaleReturns]);

  const loadSupplierReturns = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadPurchases || !selectedPurchaseId) {
        setSupplierReturns([]);
        setSupRetTotal(0);
        setSupRetTotalPages(0);
        return;
      }
      setSupRetLoading(true);
      setSupRetError(null);
      try {
        const res = await returnsApi.listForPurchase(
          selectedPurchaseId,
          {
            page: supRetPage,
            page_size: supRetPageSize,
            sort_by: 'created_at',
            sort_dir: 'desc',
          },
          signal,
        );
        if (signal?.aborted) return;
        setSupplierReturns(res.items);
        setSupRetTotal(res.total);
        setSupRetTotalPages(res.total_pages);
      } catch (err) {
        if (signal?.aborted) return;
        setSupRetError(
          isApiError(err) ? err.message : 'Unable to load supplier returns for purchase.',
        );
      } finally {
        if (!signal?.aborted) setSupRetLoading(false);
      }
    },
    [canReadPurchases, selectedPurchaseId, supRetPage, supRetPageSize, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSupplierReturns(controller.signal);
    return () => controller.abort();
  }, [loadSupplierReturns]);

  const loadAdjustments = useCallback(
    async (signal?: AbortSignal) => {
      if (!canReadStock) return;
      setAdjLoading(true);
      setAdjError(null);
      try {
        const res = await inventoryApi.listAdjustments(
          {
            page: adjPage,
            page_size: adjPageSize,
            adjustment_type: adjTypeFilter || undefined,
            inventory_bucket: adjBucketFilter || undefined,
            sort_by: 'created_at',
            sort_dir: 'desc',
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
          isApiError(err) ? err.message : 'Unable to load stock adjustments.',
        );
      } finally {
        if (!signal?.aborted) setAdjLoading(false);
      }
    },
    [canReadStock, adjPage, adjPageSize, adjTypeFilter, adjBucketFilter, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadAdjustments(controller.signal);
    return () => controller.abort();
  }, [loadAdjustments]);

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

  const batchMap = useMemo(() => {
    const map: Record<string, BatchRead> = {};
    for (const b of batches) map[b.id] = b;
    return map;
  }, [batches]);

  const saleMap = useMemo(() => {
    const map: Record<string, SaleRead> = {};
    for (const s of postedSales) map[s.id] = s;
    return map;
  }, [postedSales]);

  const purchaseMap = useMemo(() => {
    const map: Record<string, PurchaseRead> = {};
    for (const p of receivedPurchases) map[p.id] = p;
    return map;
  }, [receivedPurchases]);

  const pendingQuarantineCount = useMemo(
    () =>
      saleReturns.filter(
        (r) =>
          r.approval_status === 'PENDING_INSPECTION' ||
          r.approval_status === 'PARTIALLY_APPROVED',
      ).length,
    [saleReturns],
  );

  const saleReturnColumns = useMemo<DataTableColumn<SaleReturnRead>[]>(
    () => [
      {
        key: 'return_reference',
        header: 'Return Ref',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {row.return_reference}
          </span>
        ),
      },
      {
        key: 'batches',
        header: 'Batch / Reason',
        render: (row) => {
          const batchNums = row.lines
            .map((l) => batchMap[l.batch_id]?.batch_number ?? l.batch_id.slice(0, 8))
            .join(', ');
          return (
            <div className="min-w-[160px]">
              <span className="font-mono text-mono-md text-light-on-surface block">
                {batchNums}
              </span>
              <span className="font-body text-body-sm text-light-on-surface-variant line-clamp-1">
                {row.return_reason}
              </span>
            </div>
          );
        },
      },
      {
        key: 'quantities',
        header: 'Returned / Quarantined',
        align: 'right',
        render: (row) => {
          const ret = row.lines.reduce((s, l) => s + Number(l.returned_quantity), 0);
          const quar = row.lines.reduce((s, l) => s + Number(l.quarantined_quantity), 0);
          return (
            <div className="tabular-nums whitespace-nowrap">
              <span className="font-label text-label-sm text-light-on-surface block">
                {formatQuantity(ret)} returned
              </span>
              <span
                className={`font-body text-body-sm ${
                  quar > 0 ? 'text-warning font-semibold' : 'text-light-on-surface-variant'
                }`}
              >
                {formatQuantity(quar)} in quarantine
              </span>
            </div>
          );
        },
      },
      {
        key: 'refund_total',
        header: 'Refund Total',
        align: 'right',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {formatInr(row.refund_total)}
          </span>
        ),
      },
      {
        key: 'return_date',
        header: 'Date',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatCalendarDate(row.return_date)}
          </span>
        ),
      },
      {
        key: 'approval_status',
        header: 'Status',
        render: (row) => {
          const meta = RETURN_APPROVAL_META[row.approval_status];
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
              setSelectedSaleReturn(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm"
          >
            Inspect / View
          </button>
        ),
      },
    ],
    [batchMap],
  );

  const supplierReturnColumns = useMemo<DataTableColumn<SupplierReturnRead>[]>(() => {
    const cols: DataTableColumn<SupplierReturnRead>[] = [
      {
        key: 'return_reference',
        header: 'Return Ref',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {row.return_reference}
          </span>
        ),
      },
      {
        key: 'supplier',
        header: 'Supplier & Reason',
        render: (row) => (
          <div>
            <span className="font-title text-title-md text-light-on-surface block">
              {supplierMap[row.supplier_id]?.name ?? 'Supplier'}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant line-clamp-1">
              {row.return_reason}
            </span>
          </div>
        ),
      },
      {
        key: 'qty',
        header: 'Returned Qty',
        align: 'right',
        render: (row) => {
          const qty = row.lines.reduce((s, l) => s + Number(l.returned_quantity), 0);
          return (
            <span className="font-label text-label-sm text-light-on-surface tabular-nums">
              {formatQuantity(qty)} ({row.lines.length} line{row.lines.length === 1 ? '' : 's'})
            </span>
          );
        },
      },
      {
        key: 'return_date',
        header: 'Date',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatCalendarDate(row.return_date)}
          </span>
        ),
      },
    ];

    if (canReadCosts) {
      cols.push({
        key: 'total_return_value',
        header: 'Return Value',
        align: 'right',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {row.total_return_value !== undefined
              ? formatInr(row.total_return_value)
              : '—'}
          </span>
        ),
      });
    }

    cols.push(
      {
        key: 'status',
        header: 'Status',
        render: (row) => (
          <StatusBadge tone="primary" withDot>
            {row.status}
          </StatusBadge>
        ),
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
              setSelectedSupplierReturn(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm"
          >
            View
          </button>
        ),
      },
    );

    return cols;
  }, [canReadCosts, supplierMap]);

  const adjustmentColumns = useMemo<DataTableColumn<StockAdjustmentRead>[]>(
    () => [
      {
        key: 'adjustment_reference',
        header: 'Reference',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
            {row.adjustment_reference}
          </span>
        ),
      },
      {
        key: 'medicine',
        header: 'Medicine & Batch',
        render: (row) => (
          <div>
            <span className="font-title text-title-md text-light-on-surface block">
              {medicineMap[row.medicine_id]?.name ?? 'Medicine'}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              {batchMap[row.batch_id]?.batch_number ?? row.batch_id.slice(0, 8)}
            </span>
          </div>
        ),
      },
      {
        key: 'adjustment_type',
        header: 'Type',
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
        key: 'change',
        header: 'Change',
        align: 'right',
        render: (row) => {
          const isPositive = Number(row.quantity_change) > 0 && !row.target_bucket;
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
              {row.target_bucket
                ? formatQuantity(row.quantity)
                : `${isPositive ? '+' : '-'}${formatQuantity(row.quantity)}`}
            </span>
          );
        },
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
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
            {formatDateTime(row.created_at)}
          </span>
        ),
      },
    ],
    [medicineMap, batchMap],
  );

  return (
    <PageContainer
      title="Returns & Stock Adjustments"
      subtitle="Process customer returns into quarantine, authorize inspections, record supplier returns, and audit stock adjustments."
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          <div
            role="tablist"
            aria-label="Returns and adjustment views"
            className="inline-flex flex-wrap items-center rounded-md bg-light-surface-container-low border border-light-outline-variant p-0.5"
          >
            {canReadReturns && (
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'customer'}
                onClick={() => setActiveTab('customer')}
                className={`px-3 py-1.5 rounded font-label text-label-md transition-colors duration-state-change ${
                  activeTab === 'customer'
                    ? 'bg-light-primary text-light-on-primary'
                    : 'text-light-on-surface-variant hover:text-light-on-surface'
                }`}
              >
                Customer Returns
              </button>
            )}
            {canReadPurchases && (
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'supplier'}
                onClick={() => setActiveTab('supplier')}
                className={`px-3 py-1.5 rounded font-label text-label-md transition-colors duration-state-change ${
                  activeTab === 'supplier'
                    ? 'bg-light-primary text-light-on-primary'
                    : 'text-light-on-surface-variant hover:text-light-on-surface'
                }`}
              >
                Supplier Returns
              </button>
            )}
            {canReadStock && (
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
            )}
          </div>

          {activeTab === 'customer' && (
            <RoleGuard allOf={[PERMISSIONS.RETURNS_CREATE]}>
              <button
                type="button"
                onClick={() => setCustModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg shadow-sm"
              >
                <MaterialIcon name="add" size={18} />
                <span>New Customer Return</span>
              </button>
            </RoleGuard>
          )}

          {activeTab === 'supplier' && (
            <RoleGuard allOf={[PERMISSIONS.PURCHASES_WRITE]}>
              <button
                type="button"
                onClick={() => setSupModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg shadow-sm"
              >
                <MaterialIcon name="add" size={18} />
                <span>New Supplier Return</span>
              </button>
            </RoleGuard>
          )}

          {activeTab === 'adjustments' && (
            <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]}>
              <button
                type="button"
                onClick={() => setAdjModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg shadow-sm"
              >
                <MaterialIcon name="tune" size={18} />
                <span>New Stock Adjustment</span>
              </button>
            </RoleGuard>
          )}
        </div>
      }
    >
      {/* 4 Summary KPI Cards */}
      <section
        aria-label="Returns Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <KpiCard
          title="Returns (Selected Sale)"
          value={String(saleRetTotal)}
          icon="assignment_return"
          tone="teal"
          footerLeft="Linked to posted sale"
          footerRight={`${postedSales.length} posted sales`}
        />
        <KpiCard
          title="Awaiting Inspection"
          value={String(pendingQuarantineCount)}
          icon="science"
          tone="warning"
          footerLeft={<span className="text-warning">In quarantine</span>}
          footerRight="Selected sale"
        />
        <KpiCard
          title="Supplier Returns (PO)"
          value={String(supRetTotal)}
          icon="local_shipping"
          tone="neutral"
          footerLeft="Linked to received PO"
          footerRight={`${receivedPurchases.length} received POs`}
        />
        <KpiCard
          title="Stock Adjustments"
          value={String(adjTotal)}
          icon="tune"
          tone="success"
          footerLeft="Immutable ledger log"
          footerRight="All records"
        />
      </section>

      {/* TAB 1: Customer Returns */}
      {activeTab === 'customer' && canReadReturns && (
        <DataTable<SaleReturnRead>
          columns={saleReturnColumns}
          rows={saleReturns}
          rowKey={(row) => row.id}
          isLoading={saleRetLoading}
          error={saleRetError}
          onRetry={() => void loadSaleReturns()}
          onRowClick={(row) => setSelectedSaleReturn(row)}
          emptyIcon="assignment_return"
          emptyTitle={
            postedSales.length === 0
              ? 'No posted sales available'
              : 'No customer returns for this sale'
          }
          emptyDescription={
            postedSales.length === 0
              ? 'Post a sale first before recording customer returns.'
              : 'Returned stock from this posted sale will enter quarantine and appear here.'
          }
          toolbar={
            <FilterBar
              showClear={Boolean(approvalFilter)}
              onClear={() => {
                setApprovalFilter('');
                setSaleRetPage(1);
              }}
              filters={
                <>
                  <select
                    aria-label="Select posted sale"
                    value={selectedSaleId}
                    onChange={(e) => {
                      setSelectedSaleId(e.target.value);
                      setSaleRetPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    {postedSales.length === 0 ? (
                      <option value="">No posted sales</option>
                    ) : (
                      postedSales.map((s) => (
                        <option key={s.id} value={s.id}>
                          Sale {s.sale_reference} ({formatCalendarDate(s.sale_date)})
                        </option>
                      ))
                    )}
                  </select>

                  <select
                    aria-label="Filter by approval status"
                    value={approvalFilter}
                    onChange={(e) => {
                      setApprovalFilter(e.target.value as ReturnApprovalStatus | '');
                      setSaleRetPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Approval Statuses</option>
                    <option value="PENDING_INSPECTION">Pending Inspection</option>
                    <option value="PARTIALLY_APPROVED">Partially Approved</option>
                    <option value="APPROVED_RESTOCK">Approved / Restocked</option>
                    <option value="APPROVED_DISPOSAL">Damaged / Disposed</option>
                    <option value="REJECTED">Rejected</option>
                  </select>
                </>
              }
            />
          }
          pagination={{
            page: saleRetPage,
            pageSize: saleRetPageSize,
            total: saleRetTotal,
            totalPages: saleRetTotalPages,
            onPageChange: setSaleRetPage,
            onPageSizeChange: (next) => {
              setSaleRetPageSize(next);
              setSaleRetPage(1);
            },
            pageSizeOptions: [10, 25, 50],
          }}
        />
      )}

      {/* TAB 2: Supplier Returns */}
      {activeTab === 'supplier' && canReadPurchases && (
        <DataTable<SupplierReturnRead>
          columns={supplierReturnColumns}
          rows={supplierReturns}
          rowKey={(row) => row.id}
          isLoading={supRetLoading}
          error={supRetError}
          onRetry={() => void loadSupplierReturns()}
          onRowClick={(row) => setSelectedSupplierReturn(row)}
          emptyIcon="local_shipping"
          emptyTitle={
            receivedPurchases.length === 0
              ? 'No received purchases available'
              : 'No supplier returns for this purchase'
          }
          emptyDescription={
            receivedPurchases.length === 0
              ? 'Receive a supplier purchase first before recording supplier returns.'
              : 'Returns of unconsumed stock to the supplier will appear here.'
          }
          toolbar={
            <FilterBar
              filters={
                <select
                  aria-label="Select received purchase"
                  value={selectedPurchaseId}
                  onChange={(e) => {
                    setSelectedPurchaseId(e.target.value);
                    setSupRetPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                >
                  {receivedPurchases.length === 0 ? (
                    <option value="">No received purchases</option>
                  ) : (
                    receivedPurchases.map((p) => (
                      <option key={p.id} value={p.id}>
                        PO {p.purchase_reference} ({formatCalendarDate(p.purchase_date)})
                      </option>
                    ))
                  )}
                </select>
              }
              actions={
                !hasPermission(PERMISSIONS.PURCHASES_WRITE) ? (
                  <StatusBadge tone="warning">Read-only access</StatusBadge>
                ) : undefined
              }
            />
          }
          pagination={{
            page: supRetPage,
            pageSize: supRetPageSize,
            total: supRetTotal,
            totalPages: supRetTotalPages,
            onPageChange: setSupRetPage,
            onPageSizeChange: (next) => {
              setSupRetPageSize(next);
              setSupRetPage(1);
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
          emptyIcon="tune"
          emptyTitle="No stock adjustments recorded yet"
          emptyDescription="Authorized deductions, surplus additions, and bucket transfers appear here."
          toolbar={
            <FilterBar
              showClear={Boolean(adjTypeFilter || adjBucketFilter)}
              onClear={() => {
                setAdjTypeFilter('');
                setAdjBucketFilter('');
                setAdjPage(1);
              }}
              filters={
                <>
                  <select
                    aria-label="Filter by adjustment type"
                    value={adjTypeFilter}
                    onChange={(e) => {
                      setAdjTypeFilter(e.target.value as AdjustmentType | '');
                      setAdjPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Adjustment Types</option>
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

      {/* Drawers & Modals */}
      <SaleReturnDetailDrawer
        saleReturn={selectedSaleReturn}
        saleMap={saleMap}
        medicineMap={medicineMap}
        batchMap={batchMap}
        onClose={() => setSelectedSaleReturn(null)}
        onInspected={(updated) => {
          setSelectedSaleReturn(updated);
          setRefreshVersion((v) => v + 1);
        }}
      />

      <SupplierReturnDetailDrawer
        supplierReturn={selectedSupplierReturn}
        purchaseMap={purchaseMap}
        supplierMap={supplierMap}
        medicineMap={medicineMap}
        batchMap={batchMap}
        onClose={() => setSelectedSupplierReturn(null)}
      />

      <RoleGuard allOf={[PERMISSIONS.RETURNS_CREATE]}>
        <CustomerReturnFormModal
          open={custModalOpen}
          postedSales={postedSales}
          defaultSaleId={selectedSaleId}
          medicineMap={medicineMap}
          batchMap={batchMap}
          onClose={() => setCustModalOpen(false)}
          onCreated={(created) => {
            if (created.original_sale_id) {
              setSelectedSaleId(created.original_sale_id);
            }
            setSelectedSaleReturn(created);
            setRefreshVersion((v) => v + 1);
          }}
        />
      </RoleGuard>

      <RoleGuard allOf={[PERMISSIONS.PURCHASES_WRITE]}>
        <SupplierReturnFormModal
          open={supModalOpen}
          receivedPurchases={receivedPurchases}
          defaultPurchaseId={selectedPurchaseId}
          medicineMap={medicineMap}
          supplierMap={supplierMap}
          onClose={() => setSupModalOpen(false)}
          onCreated={(created) => {
            setSelectedPurchaseId(created.purchase_id);
            setSelectedSupplierReturn(created);
            setRefreshVersion((v) => v + 1);
          }}
        />
      </RoleGuard>

      <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]}>
        <StockAdjustmentModal
          open={adjModalOpen}
          onClose={() => setAdjModalOpen(false)}
          onCreated={() => {
            setRefreshVersion((v) => v + 1);
          }}
          medicines={medicines}
          cachedBatches={batches}
        />
      </RoleGuard>
    </PageContainer>
  );
}
