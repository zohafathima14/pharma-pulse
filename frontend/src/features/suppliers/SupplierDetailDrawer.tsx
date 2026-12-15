import { Link } from 'react-router-dom';
import type { SupplierRead } from '../../api/types';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import { Drawer, MaterialIcon, StatusBadge } from '../../components/ui';
import { formatDateTime } from '../../utils/date';

export interface SupplierDetailDrawerProps {
  supplier: SupplierRead | null;
  onClose: () => void;
  onEdit: (supplier: SupplierRead) => void;
  onToggleStatus: (supplier: SupplierRead) => void;
}

export function SupplierDetailDrawer({
  supplier,
  onClose,
  onEdit,
  onToggleStatus,
}: SupplierDetailDrawerProps) {
  return (
    <Drawer
      open={supplier !== null}
      onClose={onClose}
      eyebrow="Supplier Directory Record"
      title={supplier?.name ?? ''}
      subtitle={supplier?.gstin ? `GSTIN: ${supplier.gstin}` : 'No GSTIN recorded'}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md"
          >
            Close
          </button>
          {supplier && (
            <RoleGuard allOf={[PERMISSIONS.SUPPLIERS_WRITE]}>
              <button
                type="button"
                onClick={() => onToggleStatus(supplier)}
                className={`px-4 py-2 rounded-md border font-label text-label-md ${
                  supplier.is_active
                    ? 'border-warning/30 bg-warning-container text-on-warning-container hover:opacity-90'
                    : 'border-success/30 bg-success-container text-on-success-container hover:opacity-90'
                }`}
              >
                {supplier.is_active ? 'Deactivate' : 'Activate'}
              </button>
              <button
                type="button"
                onClick={() => onEdit(supplier)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md"
              >
                <MaterialIcon name="edit" size={16} />
                <span>Edit Supplier</span>
              </button>
            </RoleGuard>
          )}
        </>
      }
    >
      {supplier && (
        <div className="space-y-5">
          <div className="flex items-center justify-between gap-2 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
            <span className="font-label text-label-md text-light-on-surface">Status</span>
            <StatusBadge tone={supplier.is_active ? 'success' : 'neutral'} withDot>
              {supplier.is_active ? 'Active' : 'Inactive'}
            </StatusBadge>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {[
              { label: 'Supplier Name', value: supplier.name },
              { label: 'GSTIN', value: supplier.gstin ?? '—', mono: true },
              { label: 'Contact Person', value: supplier.contact_person ?? '—' },
              { label: 'Phone', value: supplier.phone ?? '—' },
              { label: 'Email', value: supplier.email ?? '—' },
              { label: 'Created', value: formatDateTime(supplier.created_at) },
              { label: 'Last Updated', value: formatDateTime(supplier.updated_at) },
            ].map((item) => (
              <div
                key={item.label}
                className="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant"
              >
                <dt className="font-label text-label-sm text-light-on-surface-variant">
                  {item.label}
                </dt>
                <dd
                  className={`mt-0.5 text-light-on-surface break-words ${
                    item.mono ? 'font-mono text-mono-md' : 'font-body text-body-md'
                  }`}
                >
                  {item.value}
                </dd>
              </div>
            ))}
            <div className="sm:col-span-2 p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <dt className="font-label text-label-sm text-light-on-surface-variant">Address</dt>
              <dd className="mt-0.5 font-body text-body-md text-light-on-surface whitespace-pre-wrap">
                {supplier.address ?? '—'}
              </dd>
            </div>
          </dl>

          <div className="p-3.5 rounded-md bg-teal-tint/60 border border-light-outline-variant flex items-center justify-between gap-3">
            <p className="font-body text-body-sm text-on-teal-tint">
              View procurement invoices and received batch history on the Purchases screen.
            </p>
            <Link
              to="/purchases"
              onClick={onClose}
              className="px-3 py-1.5 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface hover:bg-teal-tint font-label text-label-sm shrink-0"
            >
              Purchases
            </Link>
          </div>
        </div>
      )}
    </Drawer>
  );
}
