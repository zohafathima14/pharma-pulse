import { useCallback, useEffect, useState } from 'react';
import { suppliersApi } from '../../api/endpoints/suppliers';
import { isApiError } from '../../api/errors';
import type { SupplierRead, SupplierSortField } from '../../api/types';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import {
  DataTable,
  FilterBar,
  KpiCard,
  MaterialIcon,
  PageContainer,
  StatusBadge,
  StatusConfirmModal,
  useToast,
  type DataTableColumn,
} from '../../components/ui';
import { SupplierDetailDrawer } from './SupplierDetailDrawer';
import { SupplierFormModal } from './SupplierFormModal';

interface DirectoryCounts {
  total: number;
  active: number;
  inactive: number;
}

export function SuppliersPage() {
  const { showToast } = useToast();

  const [items, setItems] = useState<SupplierRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [counts, setCounts] = useState<DirectoryCounts | null>(null);

  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [sortBy, setSortBy] = useState<SupplierSortField>('name');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [summaryVersion, setSummaryVersion] = useState(0);
  const [listVersion, setListVersion] = useState(0);

  const [formOpen, setFormOpen] = useState(false);
  const [editingSupplier, setEditingSupplier] = useState<SupplierRead | null>(null);
  const [detailSupplier, setDetailSupplier] = useState<SupplierRead | null>(null);
  const [statusTarget, setStatusTarget] = useState<SupplierRead | null>(null);
  const [statusSubmitting, setStatusSubmitting] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      suppliersApi.list({ page: 1, page_size: 1 }, controller.signal),
      suppliersApi.list({ page: 1, page_size: 1, is_active: true }, controller.signal),
      suppliersApi.list({ page: 1, page_size: 1, is_active: false }, controller.signal),
    ])
      .then(([allRes, activeRes, inactiveRes]) => {
        if (controller.signal.aborted) return;
        setCounts({
          total: allRes.total,
          active: activeRes.total,
          inactive: inactiveRes.total,
        });
      })
      .catch(() => {
        // Non-fatal: table state handles primary error feedback.
      });
    return () => controller.abort();
  }, [summaryVersion]);

  const loadSuppliers = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await suppliersApi.list(
          {
            page,
            page_size: pageSize,
            search: search.trim() || undefined,
            is_active:
              statusFilter === 'all' ? undefined : statusFilter === 'active',
            sort_by: sortBy,
            sort_dir: sortDir,
          },
          signal,
        );
        if (signal?.aborted) return;
        setItems(res.items);
        setTotal(res.total);
        setTotalPages(res.total_pages);
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load supplier directory.');
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false);
        }
      }
    },
    [page, pageSize, search, statusFilter, sortBy, sortDir],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSuppliers(controller.signal);
    return () => controller.abort();
  }, [loadSuppliers, listVersion]);

  const handleSortHeader = (key: string) => {
    const field = key as SupplierSortField;
    if (sortBy === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir('asc');
    }
    setPage(1);
  };

  const hasActiveFilters = Boolean(search.trim()) || statusFilter !== 'all';

  const clearFilters = () => {
    setSearch('');
    setStatusFilter('all');
    setPage(1);
  };

  const handleConfirmStatusChange = async (reason: string | null) => {
    if (!statusTarget) return;
    setStatusSubmitting(true);
    setStatusError(null);
    const nextActive = !statusTarget.is_active;

    try {
      const updated = await suppliersApi.updateStatus(statusTarget.id, {
        is_active: nextActive,
        reason,
      });
      showToast({
        title: updated.is_active ? 'Supplier Activated' : 'Supplier Deactivated',
        description: `${updated.name} is now ${updated.is_active ? 'active' : 'inactive'}.`,
        variant: 'success',
      });
      if (detailSupplier?.id === updated.id) {
        setDetailSupplier(updated);
      }
      setStatusTarget(null);
      setSummaryVersion((v) => v + 1);
      setListVersion((v) => v + 1);
    } catch (err) {
      setStatusError(
        isApiError(err) ? err.message : 'Unable to update supplier status.',
      );
    } finally {
      setStatusSubmitting(false);
    }
  };

  const columns: DataTableColumn<SupplierRead>[] = [
    {
      key: 'name',
      header: 'Supplier Name',
      sortKey: 'name',
      render: (row) => (
        <span className="font-title text-title-md text-light-on-surface block truncate max-w-xs">
          {row.name}
        </span>
      ),
    },
    {
      key: 'gstin',
      header: 'GSTIN',
      render: (row) => (
        <span className="font-mono text-mono-md text-light-on-surface tabular-nums">
          {row.gstin ?? '—'}
        </span>
      ),
    },
    {
      key: 'contact_person',
      header: 'Contact Person',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface">
          {row.contact_person ?? '—'}
        </span>
      ),
    },
    {
      key: 'phone',
      header: 'Phone',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface tabular-nums">
          {row.phone ?? '—'}
        </span>
      ),
    },
    {
      key: 'email',
      header: 'Email',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface-variant">
          {row.email ?? '—'}
        </span>
      ),
    },
    {
      key: 'address',
      header: 'Address',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface-variant block truncate max-w-[200px]">
          {row.address ?? '—'}
        </span>
      ),
    },
    {
      key: 'is_active',
      header: 'Status',
      render: (row) => (
        <StatusBadge tone={row.is_active ? 'success' : 'neutral'} withDot>
          {row.is_active ? 'Active' : 'Inactive'}
        </StatusBadge>
      ),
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
              setDetailSupplier(row);
            }}
            className="font-label text-label-sm text-turquoise hover:underline"
          >
            View
          </button>
          <RoleGuard allOf={[PERMISSIONS.SUPPLIERS_WRITE]}>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setEditingSupplier(row);
                setFormOpen(true);
              }}
              className="font-label text-label-sm text-light-on-surface hover:underline"
            >
              Edit
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setStatusError(null);
                setStatusTarget(row);
              }}
              className={`font-label text-label-sm hover:underline ${
                row.is_active ? 'text-warning' : 'text-turquoise'
              }`}
            >
              {row.is_active ? 'Deactivate' : 'Activate'}
            </button>
          </RoleGuard>
        </div>
      ),
    },
  ];

  return (
    <PageContainer
      title="Suppliers"
      subtitle="Manage pharmaceutical distributor records, contact details, and GSTIN compliance."
      breadcrumbs={[{ label: 'Home', to: '/dashboard', icon: 'home' }, { label: 'Suppliers' }]}
      actions={
        <RoleGuard allOf={[PERMISSIONS.SUPPLIERS_WRITE]}>
          <button
            type="button"
            onClick={() => {
              setEditingSupplier(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change shadow-sm"
          >
            <MaterialIcon name="add" size={18} />
            <span className="font-label text-label-lg">Add Supplier</span>
          </button>
        </RoleGuard>
      }
    >
      <section
        aria-label="Supplier Summary Metrics"
        className="grid grid-cols-1 md:grid-cols-3 gap-4 items-stretch"
      >
        <KpiCard
          title="Total Suppliers"
          value={counts ? counts.total : '—'}
          icon="local_shipping"
          tone="teal"
          footerLeft={<span>Registered vendor records</span>}
          footerRight={<span>{total} matching filter</span>}
        />
        <KpiCard
          title="Active Suppliers"
          value={counts ? counts.active : '—'}
          icon="verified"
          tone="success"
          footerLeft={<span className="text-success">Approved for ordering</span>}
          footerRight={<span>Active</span>}
        />
        <KpiCard
          title="Inactive Suppliers"
          value={counts ? counts.inactive : '—'}
          icon="pause_circle"
          tone="neutral"
          footerLeft={<span>Paused from procurement</span>}
          footerRight={<span>Deactivated</span>}
        />
      </section>

      <DataTable<SupplierRead>
        columns={columns}
        rows={items}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => setListVersion((v) => v + 1)}
        onRowClick={(row) => setDetailSupplier(row)}
        sortBy={sortBy}
        sortDir={sortDir}
        onSortChange={handleSortHeader}
        emptyIcon="local_shipping"
        emptyTitle={hasActiveFilters ? 'No Matching Suppliers' : 'No Suppliers Registered Yet'}
        emptyDescription={
          hasActiveFilters
            ? 'Adjust your search query or status filter to view supplier records.'
            : 'Add your first pharmaceutical supplier to begin tracking procurement.'
        }
        emptyAction={
          hasActiveFilters ? (
            <button
              type="button"
              onClick={clearFilters}
              className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-teal-tint font-label text-label-md"
            >
              Clear Filters
            </button>
          ) : (
            <RoleGuard allOf={[PERMISSIONS.SUPPLIERS_WRITE]}>
              <button
                type="button"
                onClick={() => {
                  setEditingSupplier(null);
                  setFormOpen(true);
                }}
                className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md"
              >
                Add Supplier
              </button>
            </RoleGuard>
          )
        }
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={(val) => {
              setSearch(val);
              setPage(1);
            }}
            searchPlaceholder="Search name, contact person, phone, or email..."
            searchAriaLabel="Search suppliers by name, contact person, phone, or email"
            showClear={hasActiveFilters}
            onClear={clearFilters}
            filters={
              <>
                <select
                  aria-label="Filter by status"
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value as 'all' | 'active' | 'inactive');
                    setPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
                >
                  <option value="all">All Statuses</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>

                <select
                  aria-label="Sort suppliers"
                  value={`${sortBy}:${sortDir}`}
                  onChange={(e) => {
                    const [nextField, nextDir] = e.target.value.split(':') as [
                      SupplierSortField,
                      'asc' | 'desc',
                    ];
                    setSortBy(nextField);
                    setSortDir(nextDir);
                    setPage(1);
                  }}
                  className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
                >
                  <option value="name:asc">Sort: Supplier Name (A–Z)</option>
                  <option value="name:desc">Sort: Supplier Name (Z–A)</option>
                  <option value="created_at:desc">Sort: Newest Created</option>
                  <option value="updated_at:desc">Sort: Recently Updated</option>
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
          onPageSizeChange: (nextSize) => {
            setPageSize(nextSize);
            setPage(1);
          },
          itemLabel: 'suppliers',
        }}
      />

      <SupplierFormModal
        open={formOpen}
        supplier={editingSupplier}
        onClose={() => setFormOpen(false)}
        onSaved={(saved) => {
          if (detailSupplier?.id === saved.id) {
            setDetailSupplier(saved);
          }
          setSummaryVersion((v) => v + 1);
          setListVersion((v) => v + 1);
        }}
      />

      <SupplierDetailDrawer
        supplier={detailSupplier}
        onClose={() => setDetailSupplier(null)}
        onEdit={(sup) => {
          setDetailSupplier(null);
          setEditingSupplier(sup);
          setFormOpen(true);
        }}
        onToggleStatus={(sup) => {
          setStatusError(null);
          setStatusTarget(sup);
        }}
      />

      <StatusConfirmModal
        open={statusTarget !== null}
        onClose={() => setStatusTarget(null)}
        title={statusTarget?.is_active ? 'Deactivate Supplier?' : 'Activate Supplier?'}
        description={
          statusTarget?.is_active
            ? `Deactivating ${statusTarget.name} preserves existing purchase history while preventing new orders from this supplier.`
            : `Re-activating ${statusTarget?.name ?? ''} restores it as an approved supplier for procurement.`
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate' : 'Activate'}
        confirmTone={statusTarget?.is_active ? 'warning' : 'primary'}
        isSubmitting={statusSubmitting}
        error={statusError}
        onConfirm={handleConfirmStatusChange}
      />
    </PageContainer>
  );
}
