import type { MedicineRead } from '../../api/types';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import { Drawer, MaterialIcon, StatusBadge } from '../../components/ui';
import { formatQuantity } from '../../utils/currency';
import { formatDateTime } from '../../utils/date';

export interface MedicineDetailDrawerProps {
  medicine: MedicineRead | null;
  onClose: () => void;
  onEdit: (medicine: MedicineRead) => void;
  onToggleStatus: (medicine: MedicineRead) => void;
}

export function MedicineDetailDrawer({
  medicine,
  onClose,
  onEdit,
  onToggleStatus,
}: MedicineDetailDrawerProps) {
  return (
    <Drawer
      open={medicine !== null}
      onClose={onClose}
      eyebrow="Medicine Catalogue Record"
      title={medicine?.name ?? ''}
      subtitle={medicine ? `Code: ${medicine.medicine_code}` : undefined}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low font-label text-label-md"
          >
            Close
          </button>
          {medicine && (
            <RoleGuard allOf={[PERMISSIONS.MEDICINES_WRITE]}>
              <button
                type="button"
                onClick={() => onToggleStatus(medicine)}
                className={`px-4 py-2 rounded-md border font-label text-label-md ${
                  medicine.is_active
                    ? 'border-warning/30 bg-warning-container text-on-warning-container hover:opacity-90'
                    : 'border-success/30 bg-success-container text-on-success-container hover:opacity-90'
                }`}
              >
                {medicine.is_active ? 'Deactivate' : 'Activate'}
              </button>
              <button
                type="button"
                onClick={() => onEdit(medicine)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md"
              >
                <MaterialIcon name="edit" size={16} />
                <span>Edit Medicine</span>
              </button>
            </RoleGuard>
          )}
        </>
      }
    >
      {medicine && (
        <div className="space-y-5">
          <div className="flex items-center justify-between gap-2 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
            <span className="font-label text-label-md text-light-on-surface">Status</span>
            <StatusBadge tone={medicine.is_active ? 'success' : 'neutral'} withDot>
              {medicine.is_active ? 'Active' : 'Inactive'}
            </StatusBadge>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {[
              { label: 'Medicine Code', value: medicine.medicine_code, mono: true },
              { label: 'Generic Name', value: medicine.generic_name ?? '—' },
              { label: 'Brand', value: medicine.brand ?? '—' },
              { label: 'Manufacturer', value: medicine.manufacturer ?? '—' },
              { label: 'Category', value: medicine.category ?? '—' },
              { label: 'Dosage Form', value: medicine.dosage_form ?? '—' },
              { label: 'Strength', value: medicine.strength ?? '—' },
              { label: 'Unit of Measurement', value: medicine.unit_of_measurement },
              { label: 'Barcode', value: medicine.barcode ?? '—', mono: true },
              {
                label: 'Reorder Level',
                value: `${formatQuantity(medicine.reorder_level)} ${medicine.unit_of_measurement}`,
              },
              {
                label: 'Target Stock',
                value:
                  medicine.target_stock !== null
                    ? `${formatQuantity(medicine.target_stock)} ${medicine.unit_of_measurement}`
                    : '—',
              },
              { label: 'Created', value: formatDateTime(medicine.created_at) },
              { label: 'Last Updated', value: formatDateTime(medicine.updated_at) },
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
          </dl>
        </div>
      )}
    </Drawer>
  );
}
