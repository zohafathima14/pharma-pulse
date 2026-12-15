import { useCallback, useEffect, useMemo, useState } from 'react';
import { usersApi } from '../../api/endpoints/users';
import { isApiError } from '../../api/errors';
import type { UserRead, UserRole } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import {
  DataTable,
  KpiCard,
  MaterialIcon,
  Modal,
  PageContainer,
  StatusBadge,
  StatusConfirmModal,
  useToast,
  type BadgeTone,
  type DataTableColumn,
} from '../../components/ui';
import { formatDateTime } from '../../utils/date';
import { UserFormModal } from './UserFormModal';

const ROLE_BADGE_TONE: Record<UserRole, BadgeTone> = {
  ADMIN: 'primary',
  MANAGER: 'teal',
  STAFF: 'neutral',
  AUDITOR: 'warning',
};

export function UsersPage() {
  const { user: currentUser } = useAuth();
  const { showToast } = useToast();

  const [users, setUsers] = useState<UserRead[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);

  const [formOpen, setFormOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserRead | null>(null);

  const [statusTarget, setStatusTarget] = useState<UserRead | null>(null);
  const [statusSubmitting, setStatusSubmitting] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [revokeTarget, setRevokeTarget] = useState<UserRead | null>(null);
  const [revokeSubmitting, setRevokeSubmitting] = useState(false);

  const loadUsers = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await usersApi.list({ page, page_size: pageSize }, signal);
        if (signal?.aborted) return;
        setUsers(res.items);
        setTotal(res.total);
        setTotalPages(res.total_pages);
      } catch (err) {
        if (signal?.aborted) return;
        setError(isApiError(err) ? err.message : 'Unable to load user accounts.');
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [page, pageSize, refreshVersion],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadUsers(controller.signal);
    return () => controller.abort();
  }, [loadUsers]);

  const activeCount = useMemo(
    () => users.filter((u) => u.is_active).length,
    [users],
  );
  const adminCount = useMemo(
    () => users.filter((u) => u.role === 'ADMIN' && u.is_active).length,
    [users],
  );

  async function handleConfirmStatusToggle() {
    if (!statusTarget) return;
    setStatusSubmitting(true);
    setStatusError(null);
    try {
      const updated = await usersApi.update(statusTarget.id, {
        is_active: !statusTarget.is_active,
      });
      showToast({
        title: `User ${updated.username} ${updated.is_active ? 'activated' : 'deactivated'}`,
        variant: 'success',
      });
      setStatusTarget(null);
      setRefreshVersion((v) => v + 1);
    } catch (err) {
      setStatusError(
        isApiError(err) ? err.message : 'Unable to update user account status.',
      );
    } finally {
      setStatusSubmitting(false);
    }
  }

  async function handleConfirmRevokeSessions() {
    if (!revokeTarget) return;
    setRevokeSubmitting(true);
    try {
      const res = await usersApi.revokeSessions(revokeTarget.id);
      showToast({
        title: `Revoked ${res.revoked_count} active session(s) for ${revokeTarget.username}`,
        variant: 'info',
      });
      setRevokeTarget(null);
    } catch (err) {
      showToast({
        title: isApiError(err) ? err.message : 'Failed to revoke user sessions.',
        variant: 'error',
      });
    } finally {
      setRevokeSubmitting(false);
    }
  }

  const columns = useMemo<DataTableColumn<UserRead>[]>(
    () => [
      {
        key: 'username',
        header: 'Operator',
        render: (row) => (
          <div>
            <div className="flex items-center gap-1.5">
              <span className="font-title text-title-md text-light-on-surface">
                {row.full_name}
              </span>
              {currentUser?.id === row.id && (
                <StatusBadge tone="teal">You</StatusBadge>
              )}
            </div>
            <span className="font-mono text-mono-md text-light-on-surface-variant">
              @{row.username}
            </span>
          </div>
        ),
      },
      {
        key: 'role',
        header: 'Role',
        render: (row) => (
          <StatusBadge tone={ROLE_BADGE_TONE[row.role]}>{row.role}</StatusBadge>
        ),
      },
      {
        key: 'is_active',
        header: 'Account Status',
        render: (row) => (
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge tone={row.is_active ? 'success' : 'neutral'} withDot>
              {row.is_active ? 'Active' : 'Inactive'}
            </StatusBadge>
            {row.locked_until && <StatusBadge tone="error">Locked</StatusBadge>}
          </div>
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
      {
        key: 'actions',
        header: 'Actions',
        align: 'right',
        render: (row) => (
          <div className="inline-flex flex-wrap items-center justify-end gap-2.5">
            <button
              type="button"
              onClick={() => {
                setEditingUser(row);
                setFormOpen(true);
              }}
              className="text-turquoise hover:underline font-label text-label-sm"
            >
              Edit
            </button>
            <button
              type="button"
              onClick={() => {
                setStatusError(null);
                setStatusTarget(row);
              }}
              className={`${
                row.is_active ? 'text-warning' : 'text-success'
              } hover:underline font-label text-label-sm`}
            >
              {row.is_active ? 'Deactivate' : 'Activate'}
            </button>
            <button
              type="button"
              onClick={() => setRevokeTarget(row)}
              className="text-error hover:underline font-label text-label-sm"
            >
              Revoke Sessions
            </button>
          </div>
        ),
      },
    ],
    [currentUser?.id],
  );

  return (
    <PageContainer
      title="Users & Access"
      subtitle="Administer operator accounts, RBAC roles, activation state, and active session revocation."
      actions={
        <button
          type="button"
          onClick={() => {
            setEditingUser(null);
            setFormOpen(true);
          }}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg shadow-sm"
        >
          <MaterialIcon name="person_add" size={18} />
          <span>Add User</span>
        </button>
      }
    >
      <section
        aria-label="User Summary Metrics"
        className="grid grid-cols-1 sm:grid-cols-3 gap-4"
      >
        <KpiCard
          title="Total Users"
          value={String(total)}
          icon="group"
          tone="teal"
          footerLeft="Configured accounts"
          footerRight="Users"
        />
        <KpiCard
          title="Active (On Page)"
          value={String(activeCount)}
          icon="verified_user"
          tone="success"
          footerLeft="Permitted to sign in"
          footerRight="Active"
        />
        <KpiCard
          title="Active ADMINs (On Page)"
          value={String(adminCount)}
          icon="admin_panel_settings"
          tone="neutral"
          footerLeft="Last-ADMIN protected"
          footerRight="ADMIN"
        />
      </section>

      <DataTable<UserRead>
        columns={columns}
        rows={users}
        rowKey={(row) => row.id}
        isLoading={isLoading}
        error={error}
        onRetry={() => void loadUsers()}
        emptyIcon="group"
        emptyTitle="No user accounts found"
        emptyDescription="Create an operator account to assign roles and permissions."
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

      <UserFormModal
        open={formOpen}
        editingUser={editingUser}
        onClose={() => setFormOpen(false)}
        onSaved={() => setRefreshVersion((v) => v + 1)}
      />

      <StatusConfirmModal
        open={Boolean(statusTarget)}
        onClose={() => setStatusTarget(null)}
        title={
          statusTarget?.is_active ? 'Deactivate User Account?' : 'Activate User Account?'
        }
        description={
          statusTarget?.is_active
            ? `Deactivating @${statusTarget.username} prevents sign-in and revokes active access. Backend guards prevent deactivating the last active ADMIN.`
            : `Re-activating @${statusTarget?.username} permits sign-in with their assigned role.`
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate User' : 'Activate User'}
        confirmTone={statusTarget?.is_active ? 'warning' : 'primary'}
        isSubmitting={statusSubmitting}
        error={statusError}
        onConfirm={handleConfirmStatusToggle}
      />

      <Modal
        open={Boolean(revokeTarget)}
        onClose={() => {
          if (!revokeSubmitting) setRevokeTarget(null);
        }}
        title="Revoke User Sessions?"
        subtitle={
          revokeTarget
            ? `Revoke all active refresh tokens for @${revokeTarget.username}.`
            : undefined
        }
        maxWidthClass="max-w-md"
        footer={
          <>
            <button
              type="button"
              disabled={revokeSubmitting}
              onClick={() => setRevokeTarget(null)}
              className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={revokeSubmitting}
              onClick={handleConfirmRevokeSessions}
              className="px-4 py-2 rounded-md bg-error text-on-error font-label text-label-md disabled:opacity-50"
            >
              {revokeSubmitting ? 'Revoking...' : 'Confirm Revoke'}
            </button>
          </>
        }
      >
        <p className="font-body text-body-md text-light-on-surface-variant">
          The target operator will be forced to re-authenticate on their next token refresh.
        </p>
      </Modal>
    </PageContainer>
  );
}
