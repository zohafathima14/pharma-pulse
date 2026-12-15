import { useCallback, useEffect, useMemo, useState } from 'react';
import { batchesApi } from '../../api/endpoints/batches';
import { medicinesApi } from '../../api/endpoints/medicines';
import { salesApi } from '../../api/endpoints/sales';
import { isApiError } from '../../api/errors';
import type {
  BatchRead,
  MedicineRead,
  SalePreviewResponse,
  SaleRead,
  SaleSortField,
  SaleStatus,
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
import { SaleDetailDrawer } from './SaleDetailDrawer';
import { SaleFormModal } from './SaleFormModal';
import { SALE_STATUS_META } from './saleHelpers';

interface SaleSummaryCounts {
  total: number;
  draft: number;
  posted: number;
  cancelledOrReversed: number;
}

export function SalesPage() {
  const { hasPermission } = useAuth();
  const canCreateSales = hasPermission(PERMISSIONS.SALES_CREATE);
  const canReadMedicines = hasPermission(PERMISSIONS.MEDICINES_READ);
  const canReadBatches = hasPermission(PERMISSIONS.BATCHES_READ);

  const [items, setItems] = useState<SaleRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [counts, setCounts] = useState<SaleSummaryCounts | null>(null);

  const [medicines, setMedicines] = useState<MedicineRead[]>([]);
  const [batches, setBatches] = useState<BatchRead[]>([]);

  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<SaleStatus | ''>('');
  const [sortBy, setSortBy] = useState<SaleSortField>('sale_date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [selectedSale, setSelectedSale] = useState<SaleRead | null>(null);
  const [drawerPreview, setDrawerPreview] = useState<SalePreviewResponse | null>(null);
  const [drawerPreviewError, setDrawerPreviewError] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editingSale, setEditingSale] = useState<SaleRead | null>(null);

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
    }

    void loadLookups();
    return () => controller.abort();
  }, [canReadMedicines, canReadBatches, refreshVersion]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      salesApi.list({ page: 1, page_size: 1 }, controller.signal),
      salesApi.list({ page: 1, page_size: 1, status: 'DRAFT' }, controller.signal),
      salesApi.list({ page: 1, page_size: 1, status: 'POSTED' }, controller.signal),
      salesApi.list({ page: 1, page_size: 1, status: 'CANCELLED' }, controller.signal),
      salesApi.list({ page: 1, page_size: 1, status: 'REVERSED' }, controller.signal),
    ])
      .then(([allRes, draftRes, postedRes, cancelRes, revRes]) => {
        if (controller.signal.aborted) return;
        setCounts({
          total: allRes.total,
          draft: draftRes.total,
          posted: postedRes.total,
          cancelledOrReversed: cancelRes.total + revRes.total,
        });
      })
      .catch(() => {
        // Non-fatal summary failure
      });
    return () => controller.abort();
  }, [refreshVersion]);

  const loadSales = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await salesApi.list(
          {
            page,
            page_size: pageSize,
            search: search.trim() || undefined,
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
        setSelectedSale((cur) =>
          cur ? (res.items.find((s) => s.id === cur.id) ?? cur) : null,
        );
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load sales.');
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [page, pageSize, search, statusFilter, sortBy, sortDir, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSales(controller.signal);
    return () => controller.abort();
  }, [loadSales]);

  const medicineMap = useMemo(() => {
    const map: Record<string, MedicineRead> = {};
    for (const m of medicines) map[m.id] = m;
    return map;
  }, [medicines]);

  const batchMap = useMemo(() => {
    const map: Record<string, BatchRead> = {};
    for (const b of batches) map[b.id] = b;
    return map;
  }, [batches]);

  const hasActiveFilters = Boolean(search.trim() || statusFilter);

  const clearFilters = () => {
    setSearch('');
    setStatusFilter('');
    setPage(1);
  };

  function handleSort(sortKey: string) {
    const field = sortKey as SaleSortField;
    if (sortBy === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir('desc');
    }
    setPage(1);
  }

  function openSaleDrawer(sale: SaleRead) {
    setDrawerPreview(null);
    setDrawerPreviewError(null);
    setSelectedSale(sale);
  }

  const columns = useMemo<DataTableColumn<SaleRead>[]>(
    () => [
      {
        key: 'sale_reference',
        header: 'Sale Ref',
        sortKey: 'sale_reference',
        render: (row) => (
          <div>
            <span className="font-mono text-mono-md text-light-on-surface tabular-nums block">
              {row.sale_reference}
            </span>
            <span className="font-body text-body-sm text-light-on-surface-variant">
              {row.customer_name || 'Walk-in Customer'}
            </span>
          </div>
        ),
      },
      {
        key: 'sale_date',
        header: 'Sale Date',
        sortKey: 'sale_date',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
            {formatCalendarDate(row.sale_date)}
          </span>
        ),
      },
      {
        key: 'lines_qty',
        header: 'Lines / Qty',
        align: 'right',
        render: (row) => {
          const qty = row.lines.reduce(
            (sum, line) => sum + Number(line.requested_quantity || 0),
            0,
          );
          return (
            <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
              {row.lines.length} ({formatQuantity(qty)})
            </span>
          );
        },
      },
      {
        key: 'grand_total',
        header: 'Grand Total',
        align: 'right',
        sortKey: 'grand_total',
        render: (row) => (
          <span className="font-label text-label-sm text-light-on-surface tabular-nums">
            {formatInr(row.grand_total)}
          </span>
        ),
      },
      {
        key: 'status',
        header: 'Status',
        sortKey: 'status',
        render: (row) => {
          const meta = SALE_STATUS_META[row.status];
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
                openSaleDrawer(row);
              }}
              className="text-turquoise hover:underline font-label text-label-sm"
            >
              View
            </button>
            {canCreateSales && row.status === 'DRAFT' && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setEditingSale(row);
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
    ],
    [canCreateSales],
  );

  return (
    <PageContainer
      title="Sales & Billing"
      subtitle="Dispense medicines with backend FEFO allocation, dry-run preview, and atomic posting."
      actions={
        <RoleGuard allOf={[PERMISSIONS.SALES_CREATE]}>
          <button
            type="button"
            onClick={() => {
              setEditingSale(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg transition-colors duration-state-change shadow-sm"
          >
            <MaterialIcon name="add" size={18} />
            <span>New Sale</span>
          </button>
        </RoleGuard>
      }
    >
      {/* 4 Summary KPI Cards */}
      <section
        aria-label="Sales Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <KpiCard
          title="Total Sales"
          value={counts ? String(counts.total) : String(total)}
          icon="point_of_sale"
          tone="teal"
          footerLeft="All records"
          footerRight="Sales"
        />
        <KpiCard
          title="Draft Sales"
          value={counts ? String(counts.draft) : '—'}
          icon="edit_note"
          tone="warning"
          footerLeft={<span className="text-warning">Awaiting post</span>}
          footerRight="Draft"
        />
        <KpiCard
          title="Posted Sales"
          value={counts ? String(counts.posted) : '—'}
          icon="task_alt"
          tone="success"
          footerLeft={<span className="text-success">Stock deducted</span>}
          footerRight="Posted"
        />
        <KpiCard
          title="Cancelled / Reversed"
          value={counts ? String(counts.cancelledOrReversed) : '—'}
          icon="undo"
          tone="neutral"
          footerLeft="Non-active records"
          footerRight="Closed"
        />
      </section>

      <DataTable<SaleRead>
        columns={columns}
        rows={items}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadSales()}
        sortBy={sortBy}
        sortDir={sortDir}
        onSortChange={handleSort}
        onRowClick={openSaleDrawer}
        emptyIcon={hasActiveFilters ? 'search_off' : 'point_of_sale'}
        emptyTitle={
          hasActiveFilters ? 'No matching sales found' : 'No sales recorded yet'
        }
        emptyDescription={
          hasActiveFilters
            ? 'Clear search or status filters to view recorded sales.'
            : 'Create a sale draft to preview FEFO allocations and post invoices.'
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
            searchPlaceholder="Search sale reference or customer..."
            searchAriaLabel="Search sales by reference or customer"
            showClear={hasActiveFilters}
            onClear={clearFilters}
            filters={
              <select
                aria-label="Filter by sale status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as SaleStatus | '');
                  setPage(1);
                }}
                className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
              >
                <option value="">All Statuses</option>
                <option value="DRAFT">Draft</option>
                <option value="POSTED">Posted</option>
                <option value="CANCELLED">Cancelled</option>
                <option value="REVERSED">Reversed</option>
              </select>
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

      <SaleDetailDrawer
        sale={selectedSale}
        medicineMap={medicineMap}
        batchMap={batchMap}
        initialPreview={drawerPreview}
        initialPreviewError={drawerPreviewError}
        onClose={() => setSelectedSale(null)}
        onEditDraft={(sale) => {
          setSelectedSale(null);
          setEditingSale(sale);
          setFormOpen(true);
        }}
        onUpdated={(updated) => {
          setDrawerPreview(null);
          setDrawerPreviewError(null);
          setSelectedSale(updated);
          setRefreshVersion((v) => v + 1);
        }}
      />

      <RoleGuard allOf={[PERMISSIONS.SALES_CREATE]}>
        <SaleFormModal
          open={formOpen}
          editingSale={editingSale}
          medicines={medicines}
          onClose={() => setFormOpen(false)}
          onSaved={(saved, preview, prevErr) => {
            setDrawerPreview(preview ?? null);
            setDrawerPreviewError(prevErr ?? null);
            setSelectedSale(saved);
            setRefreshVersion((v) => v + 1);
          }}
        />
      </RoleGuard>
    </PageContainer>
  );
}
