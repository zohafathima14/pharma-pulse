import { useCallback, useEffect, useMemo, useState } from 'react';
import { auditApi } from '../../api/endpoints/audit';
import { usersApi } from '../../api/endpoints/users';
import { isApiError } from '../../api/errors';
import type { AuditEventRead, UserRead } from '../../api/types';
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
import { formatDateTime } from '../../utils/date';
import { AuditDetailDrawer } from './AuditDetailDrawer';

export function AuditLogsPage() {
  const { hasPermission } = useAuth();
  const hasFullAudit = hasPermission(PERMISSIONS.AUDIT_READ_FULL);
  const canManageUsers = hasPermission(PERMISSIONS.USERS_MANAGE);

  const [events, setEvents] = useState<AuditEventRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  // Strictly backend-supported filters on GET /api/v1/audit-events
  const [actionFilter, setActionFilter] = useState('');
  const [entityTypeFilter, setEntityTypeFilter] = useState('');
  const [actorUserIdFilter, setActorUserIdFilter] = useState('');

  const [users, setUsers] = useState<UserRead[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [selectedEvent, setSelectedEvent] = useState<AuditEventRead | null>(null);

  useEffect(() => {
    if (!canManageUsers) return;
    const controller = new AbortController();
    usersApi
      .list({ page: 1, page_size: 100 }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setUsers(res.items);
      })
      .catch(() => {
        // Non-fatal
      });
    return () => controller.abort();
  }, [canManageUsers]);

  const loadEvents = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await auditApi.list(
          {
            page,
            page_size: pageSize,
            action: actionFilter.trim() || undefined,
            entity_type: entityTypeFilter.trim() || undefined,
            actor_user_id: actorUserIdFilter.trim() || undefined,
          },
          signal,
        );
        if (signal?.aborted) return;
        setEvents(res.items);
        setTotal(res.total);
        setTotalPages(res.total_pages);
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load audit events.');
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [page, pageSize, actionFilter, entityTypeFilter, actorUserIdFilter, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadEvents(controller.signal);
    return () => controller.abort();
  }, [loadEvents]);

  const userMap = useMemo(() => {
    const map: Record<string, UserRead> = {};
    for (const u of users) map[u.id] = u;
    return map;
  }, [users]);

  const hasActiveFilters = Boolean(
    actionFilter.trim() || entityTypeFilter.trim() || actorUserIdFilter.trim(),
  );

  const clearFilters = () => {
    setActionFilter('');
    setEntityTypeFilter('');
    setActorUserIdFilter('');
    setPage(1);
  };

  const columns = useMemo<DataTableColumn<AuditEventRead>[]>(
    () => [
      {
        key: 'created_at',
        header: 'Timestamp',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums whitespace-nowrap">
            {formatDateTime(row.created_at)}
          </span>
        ),
      },
      {
        key: 'action',
        header: 'Action',
        render: (row) => (
          <span className="font-mono text-mono-md text-light-on-surface">{row.action}</span>
        ),
      },
      {
        key: 'entity',
        header: 'Entity',
        render: (row) => (
          <div>
            <span className="font-label text-label-sm text-light-on-surface block">
              {row.entity_type}
            </span>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              {row.entity_id ? row.entity_id.slice(0, 12) : '—'}
            </span>
          </div>
        ),
      },
      {
        key: 'actor',
        header: 'Actor',
        render: (row) => {
          const usr = row.actor_user_id ? userMap[row.actor_user_id] : undefined;
          return (
            <div className="flex flex-wrap items-center gap-1.5">
              {row.actor_role && <StatusBadge tone="neutral">{row.actor_role}</StatusBadge>}
              <span className="font-body text-body-sm text-light-on-surface-variant">
                {usr ? `@${usr.username}` : row.actor_user_id?.slice(0, 8) ?? 'System'}
              </span>
            </div>
          );
        },
      },
      {
        key: 'reason',
        header: 'Reason',
        render: (row) => (
          <span className="font-body text-body-sm text-light-on-surface-variant line-clamp-1 max-w-xs">
            {row.reason || '—'}
          </span>
        ),
      },
      {
        key: 'actions',
        header: 'Details',
        align: 'right',
        render: (row) => (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setSelectedEvent(row);
            }}
            className="text-turquoise hover:underline font-label text-label-sm"
          >
            Inspect
          </button>
        ),
      },
    ],
    [userMap],
  );

  return (
    <PageContainer
      title="Audit Logs"
      subtitle="Read-only immutable trail of security and operational events scoped by backend RBAC."
      actions={
        <button
          type="button"
          onClick={() => setRefreshVersion((v) => v + 1)}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container-low font-label text-label-lg"
        >
          <MaterialIcon name="refresh" size={18} className="text-turquoise" />
          <span>Refresh</span>
        </button>
      }
    >
      <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <KpiCard
          title="Matching Audit Events"
          value={String(total)}
          icon="history"
          tone="teal"
          footerLeft="Append-only immutable log"
          footerRight="Read-only"
        />
        <KpiCard
          title="Visibility Scope"
          value={hasFullAudit ? 'Full Trail' : 'Operational'}
          icon={hasFullAudit ? 'verified_user' : 'visibility'}
          tone={hasFullAudit ? 'teal' : 'warning'}
          footerLeft={
            hasFullAudit
              ? 'Includes authentication & user events'
              : 'Excludes security/auth events'
          }
          footerRight={hasFullAudit ? 'ADMIN / AUDITOR' : 'MANAGER'}
        />
      </section>

      <DataTable<AuditEventRead>
        columns={columns}
        rows={events}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadEvents()}
        onRowClick={(row) => setSelectedEvent(row)}
        emptyIcon="history"
        emptyTitle="No matching audit events"
        emptyDescription="Immutable security and operational events appear here."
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
                <input
                  type="text"
                  aria-label="Filter by exact action"
                  placeholder="Exact action (e.g., SALE_POSTED)"
                  value={actionFilter}
                  onChange={(e) => {
                    setActionFilter(e.target.value);
                    setPage(1);
                  }}
                  className="py-1.5 px-3 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface font-mono"
                />

                <input
                  type="text"
                  aria-label="Filter by entity type"
                  placeholder="Entity type (e.g., sale, batch)"
                  value={entityTypeFilter}
                  onChange={(e) => {
                    setEntityTypeFilter(e.target.value);
                    setPage(1);
                  }}
                  className="py-1.5 px-3 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface font-mono"
                />

                {users.length > 0 && (
                  <select
                    aria-label="Filter by actor user"
                    value={actorUserIdFilter}
                    onChange={(e) => {
                      setActorUserIdFilter(e.target.value);
                      setPage(1);
                    }}
                    className="py-1.5 pl-3 pr-8 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-sm text-light-on-surface"
                  >
                    <option value="">All Actors</option>
                    {users.map((u) => (
                      <option key={u.id} value={u.id}>
                        @{u.username} ({u.role})
                      </option>
                    ))}
                  </select>
                )}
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

      <AuditDetailDrawer
        event={selectedEvent}
        onClose={() => setSelectedEvent(null)}
      />
    </PageContainer>
  );
}
