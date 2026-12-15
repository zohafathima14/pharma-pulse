import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { medicinesApi } from '../../api/endpoints/medicines';
import { isApiError } from '../../api/errors';
import type { MedicineRead, MedicineSortField } from '../../api/types';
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
import { formatQuantity } from '../../utils/currency';
import { MedicineDetailDrawer } from './MedicineDetailDrawer';
import { MedicineFormModal } from './MedicineFormModal';

interface CatalogueCounts {
  total: number;
  active: number;
  inactive: number;
}

export function MedicinesPage() {
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const urlSearch = searchParams.get('search') ?? '';

  const [items, setItems] = useState<MedicineRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [counts, setCounts] = useState<CatalogueCounts | null>(null);

  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState(urlSearch);

  useEffect(() => {
    if (urlSearch) {
      setSearch(urlSearch);
      setPage(1);
    }
  }, [urlSearch]);
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [manufacturerFilter, setManufacturerFilter] = useState('');
  const [sortBy, setSortBy] = useState<MedicineSortField>('name');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [summaryVersion, setSummaryVersion] = useState(0);
  const [listVersion, setListVersion] = useState(0);

  const [formOpen, setFormOpen] = useState(false);
  const [editingMedicine, setEditingMedicine] = useState<MedicineRead | null>(null);
  const [detailMedicine, setDetailMedicine] = useState<MedicineRead | null>(null);
  const [statusTarget, setStatusTarget] = useState<MedicineRead | null>(null);
  const [statusSubmitting, setStatusSubmitting] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      medicinesApi.list({ page: 1, page_size: 1 }, controller.signal),
      medicinesApi.list({ page: 1, page_size: 1, is_active: true }, controller.signal),
      medicinesApi.list({ page: 1, page_size: 1, is_active: false }, controller.signal),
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

  const loadMedicines = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await medicinesApi.list(
          {
            page,
            page_size: pageSize,
            search: search.trim() || undefined,
            category: categoryFilter.trim() || undefined,
            manufacturer: manufacturerFilter.trim() || undefined,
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
        setError(isApiError(err) ? err.message : 'Unable to load medicines catalogue.');
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false);
        }
      }
    },
    [
      page,
      pageSize,
      search,
      categoryFilter,
      manufacturerFilter,
      statusFilter,
      sortBy,
      sortDir,
    ],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadMedicines(controller.signal);
    return () => controller.abort();
  }, [loadMedicines, listVersion]);

  const handleSortHeader = (key: string) => {
    const field = key as MedicineSortField;
    if (sortBy === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir('asc');
    }
    setPage(1);
  };

  const hasActiveFilters =
    Boolean(search.trim()) ||
    statusFilter !== 'all' ||
    Boolean(categoryFilter.trim()) ||
    Boolean(manufacturerFilter.trim());

  const clearFilters = () => {
    setSearch('');
    setStatusFilter('all');
    setCategoryFilter('');
    setManufacturerFilter('');
    setPage(1);
    if (searchParams.has('search')) {
      setSearchParams({}, { replace: true });
    }
  };

  const handleConfirmStatusChange = async (reason: string | null) => {
    if (!statusTarget) return;
    setStatusSubmitting(true);
    setStatusError(null);
    const nextActive = !statusTarget.is_active;

    try {
      const updated = await medicinesApi.updateStatus(statusTarget.id, {
        is_active: nextActive,
        reason,
      });
      showToast({
        title: updated.is_active ? 'Medicine Activated' : 'Medicine Deactivated',
        description: `${updated.name} (${updated.medicine_code}) is now ${updated.is_active ? 'active' : 'inactive'}.`,
        variant: 'success',
      });
      if (detailMedicine?.id === updated.id) {
        setDetailMedicine(updated);
      }
      setStatusTarget(null);
      setSummaryVersion((v) => v + 1);
      setListVersion((v) => v + 1);
    } catch (err) {
      setStatusError(
        isApiError(err) ? err.message : 'Unable to update medicine status.',
      );
    } finally {
      setStatusSubmitting(false);
    }
  };

  const columns: DataTableColumn<MedicineRead>[] = [
    {
      key: 'name',
      header: 'Medicine',
      sortKey: 'name',
      render: (row) => {
        const meta = [row.brand, row.dosage_form, row.strength].filter(Boolean).join(' · ');
        return (
          <div className="min-w-0">
            <span className="font-title text-title-md text-light-on-surface block truncate">
              {row.name}
            </span>
            {meta && (
              <span className="font-body text-body-sm text-light-on-surface-variant block truncate">
                {meta}
              </span>
            )}
          </div>
        );
      },
    },
    {
      key: 'medicine_code',
      header: 'Code',
      sortKey: 'medicine_code',
      render: (row) => (
        <span className="font-mono text-mono-md text-light-on-surface tabular-nums whitespace-nowrap">
          {row.medicine_code}
        </span>
      ),
    },
    {
      key: 'generic_name',
      header: 'Generic Name',
      sortKey: 'generic_name',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface">
          {row.generic_name ?? '—'}
        </span>
      ),
    },
    {
      key: 'category',
      header: 'Category / Manufacturer',
      sortKey: 'category',
      render: (row) => (
        <div className="min-w-0">
          <span className="font-body text-body-sm text-light-on-surface block">
            {row.category ?? '—'}
          </span>
          {row.manufacturer && (
            <span className="font-body text-body-sm text-light-on-surface-variant block">
              {row.manufacturer}
            </span>
          )}
        </div>
      ),
    },
    {
      key: 'reorder_level',
      header: 'Reorder Level',
      align: 'right',
      sortKey: 'reorder_level',
      render: (row) => (
        <span className="font-body text-body-sm text-light-on-surface tabular-nums whitespace-nowrap">
          {formatQuantity(row.reorder_level)} {row.unit_of_measurement}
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
              setDetailMedicine(row);
            }}
            className="font-label text-label-sm text-turquoise hover:underline"
          >
            Details
          </button>
          <RoleGuard allOf={[PERMISSIONS.MEDICINES_WRITE]}>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setEditingMedicine(row);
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
      title="Medicines"
      subtitle="Manage your pharmacy medicine catalogue, categories, barcodes, and reorder levels."
      breadcrumbs={[{ label: 'Home', to: '/dashboard', icon: 'home' }, { label: 'Medicines' }]}
      actions={
        <RoleGuard allOf={[PERMISSIONS.MEDICINES_WRITE]}>
          <button
            type="button"
            onClick={() => {
              setEditingMedicine(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container transition-colors duration-state-change shadow-sm"
          >
            <MaterialIcon name="add" size={18} />
            <span className="font-label text-label-lg">Add Medicine</span>
          </button>
        </RoleGuard>
      }
    >
      <section
        aria-label="Medicine Catalogue Summary"
        className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-stretch"
      >
        <KpiCard
          title="Total Medicines"
          value={counts ? counts.total : '—'}
          icon="medication"
          tone="teal"
          footerLeft={<span>Master catalogue</span>}
          footerRight={<span>{total} matching filter</span>}
        />
        <KpiCard
          title="Active Medicines"
          value={counts ? counts.active : '—'}
          icon="check_circle"
          tone="success"
          footerLeft={<span className="text-success">Available for ordering</span>}
          footerRight={<span>Active SKUs</span>}
        />
        <KpiCard
          title="Inactive Medicines"
          value={counts ? counts.inactive : '—'}
          icon="pause_circle"
          tone="neutral"
          footerLeft={<span>Paused from procurement</span>}
          footerRight={<span>Deactivated</span>}
        />
      </section>

      <DataTable<MedicineRead>
        columns={columns}
        rows={items}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => setListVersion((v) => v + 1)}
        onRowClick={(row) => setDetailMedicine(row)}
        sortBy={sortBy}
        sortDir={sortDir}
        onSortChange={handleSortHeader}
        emptyIcon="medication"
        emptyTitle={hasActiveFilters ? 'No Matching Medicines' : 'No Medicines Registered Yet'}
        emptyDescription={
          hasActiveFilters
            ? 'No medicines matched your current name, generic name, category, manufacturer, or status filters.'
            : 'Add your first medicine entry to populate the master catalogue.'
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
            <RoleGuard allOf={[PERMISSIONS.MEDICINES_WRITE]}>
              <button
                type="button"
                onClick={() => {
                  setEditingMedicine(null);
                  setFormOpen(true);
                }}
                className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md"
              >
                Add Medicine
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
            searchPlaceholder="Search by medicine name or generic name..."
            searchAriaLabel="Search by medicine name or generic name"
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

                <input
                  type="text"
                  aria-label="Filter by category"
                  value={categoryFilter}
                  onChange={(e) => {
                    setCategoryFilter(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Exact category..."
                  className="py-1.5 px-3 w-36 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface placeholder:text-light-on-surface-variant focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
                />

                <input
                  type="text"
                  aria-label="Filter by manufacturer"
                  value={manufacturerFilter}
                  onChange={(e) => {
                    setManufacturerFilter(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Exact manufacturer..."
                  className="py-1.5 px-3 w-40 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface placeholder:text-light-on-surface-variant focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
                />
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
          itemLabel: 'medicines',
        }}
      />

      <MedicineFormModal
        open={formOpen}
        medicine={editingMedicine}
        onClose={() => setFormOpen(false)}
        onSaved={(saved) => {
          if (detailMedicine?.id === saved.id) {
            setDetailMedicine(saved);
          }
          setSummaryVersion((v) => v + 1);
          setListVersion((v) => v + 1);
        }}
      />

      <MedicineDetailDrawer
        medicine={detailMedicine}
        onClose={() => setDetailMedicine(null)}
        onEdit={(med) => {
          setDetailMedicine(null);
          setEditingMedicine(med);
          setFormOpen(true);
        }}
        onToggleStatus={(med) => {
          setStatusError(null);
          setStatusTarget(med);
        }}
      />

      <StatusConfirmModal
        open={statusTarget !== null}
        onClose={() => setStatusTarget(null)}
        title={statusTarget?.is_active ? 'Deactivate Medicine?' : 'Activate Medicine?'}
        description={
          statusTarget?.is_active
            ? `Deactivating ${statusTarget.name} (${statusTarget.medicine_code}) preserves historical records while blocking new procurement lines.`
            : `Re-activating ${statusTarget?.name ?? ''} (${statusTarget?.medicine_code ?? ''}) allows new purchases and sales.`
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
