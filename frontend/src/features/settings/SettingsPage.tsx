import { useEffect, useState } from 'react';
import { reportsApi } from '../../api/endpoints/reports';
import { isApiError } from '../../api/errors';
import type { DashboardSummaryRead } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import {
  ErrorState,
  LoadingState,
  MaterialIcon,
  PageContainer,
  StatusBadge,
} from '../../components/ui';
import { formatCalendarDate } from '../../utils/date';
import { ChangePasswordModal } from '../auth/ChangePasswordModal';

export function SettingsPage() {
  const { user, hasPermission } = useAuth();
  const canReadDashboard = hasPermission(PERMISSIONS.DASHBOARD_READ);

  const [summary, setSummary] = useState<DashboardSummaryRead | null>(null);
  const [loading, setLoading] = useState(canReadDashboard);
  const [error, setError] = useState<string | null>(null);
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);

  useEffect(() => {
    if (!canReadDashboard) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    reportsApi
      .getDashboardSummary(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setSummary(res);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(
            isApiError(err) ? err.message : 'Unable to read active threshold policy.',
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [canReadDashboard]);

  return (
    <PageContainer
      title="Settings"
      subtitle="Inspect active operational expiry policy and manage your administrator account security."
    >
      <div
        role="status"
        className="p-4 rounded-lg bg-warning-container text-on-warning-container border border-light-outline-variant flex items-start gap-3"
      >
        <MaterialIcon name="info" size={22} className="shrink-0 mt-0.5" />
        <div className="space-y-1">
          <h2 className="font-title text-title-md">
            Server-Managed Operational Settings
          </h2>
          <p className="font-body text-body-sm">
            Pharmacy configuration and expiry thresholds are managed in server configuration for
            this release and cannot be edited from the web console. Active read-only thresholds and
            the current business date are shown below.
          </p>
        </div>
      </div>

      <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-headline text-title-lg text-light-on-surface">
              Active Expiry Alert Thresholds
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant">
              Server-resolved operational cutoffs applied dynamically across inventory and monitoring.
            </p>
          </div>
          <StatusBadge tone="neutral">Read-Only</StatusBadge>
        </div>

        {loading ? (
          <LoadingState />
        ) : error ? (
          <ErrorState message={error} />
        ) : summary ? (
          <dl className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <dt className="font-label text-label-sm text-light-on-surface-variant">
                Business Date
              </dt>
              <dd className="font-headline text-headline-md text-light-on-surface tabular-nums mt-1">
                {formatCalendarDate(summary.business_date)}
              </dd>
            </div>
            <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <dt className="font-label text-label-sm text-light-on-surface-variant">
                Urgent Window
              </dt>
              <dd className="font-headline text-headline-md text-warning tabular-nums mt-1">
                0–{summary.thresholds.urgent_days} days
              </dd>
            </div>
            <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <dt className="font-label text-label-sm text-light-on-surface-variant">
                Warning Window
              </dt>
              <dd className="font-headline text-headline-md text-light-on-surface tabular-nums mt-1">
                {summary.thresholds.urgent_days + 1}–{summary.thresholds.warning_days} days
              </dd>
            </div>
            <div className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <dt className="font-label text-label-sm text-light-on-surface-variant">
                Upcoming Window
              </dt>
              <dd className="font-headline text-headline-md text-turquoise tabular-nums mt-1">
                {summary.thresholds.warning_days + 1}–{summary.thresholds.upcoming_days} days
              </dd>
            </div>
          </dl>
        ) : null}
      </section>

      <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <h2 className="font-headline text-title-lg text-light-on-surface">
            Account Security
          </h2>
          <p className="font-body text-body-sm text-light-on-surface-variant">
            Signed in as <strong>{user?.full_name}</strong> (<code>@{user?.username}</code> •{' '}
            {user?.role}). Update your account password at any time.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setPasswordModalOpen(true)}
          className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg shrink-0"
        >
          <MaterialIcon name="lock_reset" size={18} />
          <span>Change Password</span>
        </button>
      </section>

      <ChangePasswordModal
        open={passwordModalOpen}
        onClose={() => setPasswordModalOpen(false)}
      />
    </PageContainer>
  );
}
