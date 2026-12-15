import type { AuditEventRead } from '../../api/types';
import { Drawer, StatusBadge } from '../../components/ui';
import { formatDateTime } from '../../utils/date';

export interface AuditDetailDrawerProps {
  event: AuditEventRead | null;
  onClose: () => void;
}

export function AuditDetailDrawer({ event, onClose }: AuditDetailDrawerProps) {
  if (!event) {
    return null;
  }

  return (
    <Drawer
      open={Boolean(event)}
      onClose={onClose}
      eyebrow={event.entity_type}
      title={event.action}
      subtitle={formatDateTime(event.created_at)}
      maxWidthClass="max-w-xl"
      footer={
        <button
          type="button"
          onClick={onClose}
          className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md"
        >
          Close
        </button>
      }
    >
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Event Metadata
          </h3>
          <StatusBadge tone="teal">{event.actor_role ?? 'SYSTEM'}</StatusBadge>
        </div>

        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Entity Type</dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {event.entity_type}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Entity ID</dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5 break-all">
              {event.entity_id ?? '—'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Actor User ID
            </dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5 break-all">
              {event.actor_user_id ?? 'System / Anonymous'}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">IP Address</dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5">
              {event.ip_address ?? '—'}
            </dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="font-label text-label-sm text-light-on-surface-variant">Request ID</dt>
            <dd className="font-mono text-mono-md text-light-on-surface mt-0.5 break-all">
              {event.request_id}
            </dd>
          </div>
          {event.reason && (
            <div className="sm:col-span-2">
              <dt className="font-label text-label-sm text-light-on-surface-variant">Reason</dt>
              <dd className="font-body text-body-md text-light-on-surface mt-0.5">
                {event.reason}
              </dd>
            </div>
          )}
        </dl>
      </section>

      {event.before_json && (
        <section className="space-y-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Before State
          </h3>
          <pre className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-mono text-mono-md text-light-on-surface overflow-x-auto">
            {JSON.stringify(event.before_json, null, 2)}
          </pre>
        </section>
      )}

      {event.after_json && (
        <section className="space-y-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            After State
          </h3>
          <pre className="p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant font-mono text-mono-md text-light-on-surface overflow-x-auto">
            {JSON.stringify(event.after_json, null, 2)}
          </pre>
        </section>
      )}
    </Drawer>
  );
}
