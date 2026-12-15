import { useCallback, useEffect, useMemo, useState } from 'react';
import { medicinesApi } from '../../api/endpoints/medicines';
import { purchasesApi } from '../../api/endpoints/purchases';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { isApiError } from '../../api/errors';
import type {
  MedicineRead,
  PurchaseRead,
  PurchaseSortField,
  PurchaseStatus,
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
import { formatCalendarDate } from '../../utils/date';
import { PurchaseDetailDrawer } from './PurchaseDetailDrawer';
import { PurchaseFormModal } from './PurchaseFormModal';
import { PURCHASE_STATUS_META } from './purchaseHelpers';

interface PurchaseSummaryCounts {
  total: number;
  draft: number;
  received: number;
  cancelled: number;
}

export function PurchasesPage() {
  const { hasPermission } = useAuth();
  const canReadCosts = hasPermission(PERMISSIONS.COSTS_READ);
  const canWritePurchases = hasPermission(PERMISSIONS.PURCHASES_WRITE);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadSuppliers = hasPermission(PERMISSIONS.SUPPLIERS_READ);

  const [items, setItems] = useState<PurchaseRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [counts, setCounts] = useState<PurchaseSummaryCounts | null>(null);

  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierRead[]>([]);

  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState('');
  const [supplierFilter, setSupplierFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<PurchaseStatus | ''>('');
  const [sortBy, setSortBy] = useState<PurchaseSortField>('purchase_date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [selectedPurchase, setSelectedPurchase] = useState<PurchaseRead | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editingPurchase, setEditingPurchase] = useState<PurchaseRead | null>(null);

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
    }

    void loadLookups();
    return () => controller.abort();
  }, [canReadMedicines, canReadSuppliers]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      purchasesApi.list({ page: 1, page_size: 1 }, controller.signal),
      purchasesApi.list({ page: 1, page_size: 1, status: 'DRAFT' }, controller.signal),
      purchasesApi.list({ page: 1, page_size: 1, status: 'RECEIVED' }, controller.signal),
      purchasesApi.list({ page: 1, page_size: 1, status: 'CANCELLED' }, controller.signal),
    ])
      .then(([allRes, draftRes, recRes, cancelRes]) => {
        if (controller.signal.aborted) return;
        setCounts({
          total: allRes.total,
          draft: draftRes.total,
          received: recRes.total,
          cancelled: cancelRes.total,
        });
      })
      .catch(() => {
        // Non-fatal summary failure
      });
    return () => controller.abort();
  }, [refreshVersion]);

  const loadPurchases = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await purchasesApi.list(
          {
            page,
            page_size: pageSize,
            search: search.trim() || undefined,
            supplier_id: supplierFilter || undefined,
            status: statusFilter || undefined,
            sort_by: sortBy,
            sort_dir: sortDir,
          },
          signal,
        );
        if (signal?.aborted) return;
        setItems(res.items);
        setTotal(res.total);
        setTotalPages(res.total_pages);
        setSelectedPurchase((cur) =>
          cur ? (res.items.find((p) => p.id === cur.id) ?? cur) : null,
        );
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load purchases.');
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [page, pageSize, search, supplierFilter, statusFilter, sortBy, sortDir, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadPurchases(controller.signal);
    return () => controller.abort();
  }, [loadPurchases]);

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

  const hasActiveFilters = Boolean(search.trim() || supplierFilter || statusFilter);

  const clearFilters = () => {
    setSearch('');
    setSupplierFilter('');
    setStatusFilter('');
    setPage(1);
  };

  function handleSort(sortKey: string) {
    const field = sortKey as PurchaseSortField;
    if (sortBy === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir('desc');
    }
    setPage(1);
  }

  const columns = useMemo<DataTableColumn<PurchaseRead>[]>(() => {
    const cols: DataTableColumn<PurchaseRead>[] = [
      {
        key: 'purchase_reference',
        header: 'Purchase Ref',
        sortKey: 'purchase_reference',
        render: (row) => (
          <div>
            <span className="font-mono text-mono-md text-light-on-surface tabular-nums block">
              {row.purchase_reference}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              {row.invoice_reference}
            </span>
          </div>
        ),
      },
      {
        key: 'supplier',
        header: 'Supplier',
        render: (row) => {
          const name =
            (typeof row.supplier_snapshot?.name === 'string' &&
              row.supplier_snapshot.name) ||
            supplierMap[row.supplier_id]?.name ||
            'Supplier';
          return <span className="font-title text-title-md text-light-on-surface">{name}</span>;
        },
      },
      {
        key: 'purchase_date',
        header: 'Date',
        sortKey: 'purchase_date',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatCalendarDate(row.purchase_date)}
          </span>
        ),
      },
      {
        key: 'lines_count',
        header: 'Lines / Units',
        align: 'right',
        render: (row) => {
          const totalUnits = row.lines.reduce(
            (sum, line) => sum + Number(line.received_quantity || 0),
            0,
          );
          return (
            <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
              {row.lines.length} ({formatQuantity(totalUnits)})
            </span>
          );
        },
      },
    ];

    if (canReadCosts) {
      cols.push({
        key: 'total_amount',
        header: 'Total',
        align: 'right',
        sortKey: 'total_amount',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {row.total_amount !== undefined ? formatInr(row.total_amount) : '—'}
          </span>
        ),
      });
    }

    cols.push(
      {
        key: 'status',
        header: 'Status',
        sortKey: 'status',
        render: (row) => {
          const meta = PURCHASE_STATUS_META[row.status];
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
          <div className="inline-flex items-center gap-2.5">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setSelectedPurchase(row);
              }}
              className="text-turquoise hover:underline font-label text-label-sm"
            >
              View
            </button>
            {canWritePurchases && row.status === 'DRAFT' && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setEditingPurchase(row);
                  setFormOpen(true);
                }}
                className="text-light-on-surface hover:underline font-label text-label-sm"
              >
                Edit
              </button>
            )}
          </div>
        ),
      },
    );

    return cols;
  }, [canReadCosts, canWritePurchases, supplierMap]);

  return (
    <PageContainer
      title="Purchases"
      subtitle="Create supplier purchase drafts and post atomic stock receipts into sellable batches."
      actions={
        <RoleGuard allOf={[PERMISSIONS.PURCHASES_WRITE]}>
          <button
            type="button"
            onClick={() => {
              setEditingPurchase(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg transition-colors duration-state-change shadow-sm"
          >
            <MaterialIcon name="add" size={18} />
            <span>New Purchase</span>
          </button>
        </RoleGuard>
      }
    >
      {/* 4 Summary KPI Cards */}
      <section
        aria-label="Purchase Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <KpiCard
          title="Total Purchases"
          value={counts ? String(counts.total) : String(total)}
          icon="receipt_long"
          tone="teal"
          footerLeft="All purchase orders"
          footerRight="Records"
        />
        <KpiCard
          title="Draft Purchases"
          value={counts ? String(counts.draft) : '—'}
          icon="edit_document"
          tone="warning"
          footerLeft={<span className="text-warning">Pending stock receipt</span>}
          footerRight="Draft"
        />
        <KpiCard
          title="Received Purchases"
          value={counts ? String(counts.received) : '—'}
          icon="inventory"
          tone="success"
          footerLeft={<span className="text-success">Posted to inventory</span>}
          footerRight="Received"
        />
        <KpiCard
          title="Cancelled Drafts"
          value={counts ? String(counts.cancelled) : '—'}
          icon="cancel"
          tone="neutral"
          footerLeft="No stock posted"
          footerRight="Cancelled"
        />
      </section>

      <DataTable<PurchaseRead>
        columns={columns}
        rows={items}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadPurchases()}
        sortBy={sortBy}
        sortDir={sortDir}
        onSortChange={handleSort}
        onRowClick={(row) => setSelectedPurchase(row)}
        emptyIcon={hasActiveFilters ? 'search_off' : 'receipt_long'}
        emptyTitle={
          hasActiveFilters ? 'No matching purchases found' : 'No purchases recorded yet'
        }
        emptyDescription={
          hasActiveFilters
            ? 'Adjust search or status/supplier filters to view purchase orders.'
            : 'Create a purchase draft to record incoming supplier batches.'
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
            searchPlaceholder="Search purchase or invoice reference..."
            searchAriaLabel="Search purchases by reference"
            showClear={hasActiveFilters}
            onClear={clearFilters}
            filters={
              <>
                {suppliers.length > 0 && (
                  <select
                    aria-label="Filter by supplier"
                    value={supplierFilter}
                    onChange={(e) => {
                      setSupplierFilter(e.target.value);
                      setPage(1);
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
                )}

                <select
                  aria-label="Filter by purchase status"
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value as PurchaseStatus | '');
                    setPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                >
                  <option value="">All Statuses</option>
                  <option value="DRAFT">Draft</option>
                  <option value="RECEIVED">Received</option>
                  <option value="CANCELLED">Cancelled</option>
                  <option value="REVERSED">Reversed</option>
                </select>
              </>
            }
          />
        }
        pagination={{
          page,
          pageSize,
          total,
          totalPages,
          onPageChange: setPage,
          onPageSizeChange: (next) => {
            setPageSize(next);
            setPage(1);
          },
          pageSizeOptions: [10, 25, 50],
        }}
      />

      <PurchaseDetailDrawer
        purchase={selectedPurchase}
        medicineMap={medicineMap}
        supplierMap={supplierMap}
        onClose={() => setSelectedPurchase(null)}
        onEditDraft={(purchase) => {
          setSelectedPurchase(null);
          setEditingPurchase(purchase);
          setFormOpen(true);
        }}
        onUpdated={(updated) => {
          setSelectedPurchase(updated);
          setRefreshVersion((v) => v + 1);
        }}
      />

      <RoleGuard allOf={[PERMISSIONS.PURCHASES_WRITE]}>
        <PurchaseFormModal
          open={formOpen}
          editingPurchase={editingPurchase}
          medicines={medicines}
          suppliers={suppliers}
          onClose={() => setFormOpen(false)}
          onSaved={(saved) => {
            setSelectedPurchase(saved);
            setRefreshVersion((v) => v + 1);
          }}
        />
      </RoleGuard>
    </PageContainer>
  );
}
