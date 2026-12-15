import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { batchesApi } from '../../api/endpoints/batches';
import { isApiError } from '../../api/errors';
import type { BatchRead, LowStockMedicineItemRead } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import { Drawer, MaterialIcon, StatusBadge } from '../../components/ui';
import { formatQuantity } from '../../utils/currency';
import { formatCalendarDate } from '../../utils/date';
import { BATCH_STATUS_META, getExpiryIndicator } from '../inventory/inventoryHelpers';
import { STOCK_HEALTH_META } from './monitoringHelpers';

export interface LowStockDetailDrawerProps {
  item: LowStockMedicineItemRead | null;
  businessDate: string;
  onClose: () => void;
}

export function LowStockDetailDrawer({
  item,
  businessDate,
  onClose,
}: LowStockDetailDrawerProps) {
  const { hasPermission } = useAuth();
  const canReadBatches = hasPermission(PERMISSIONS.BATCHES_READ);

  const [batches, setBatches] = useState<BatchRead[]>([]);
  const [loadingBatches, setLoadingBatches] = useState(false);
  const [batchesError, setBatchesError] = useState<string | null>(null);

  useEffect(() => {
    if (!item || !canReadBatches) {
      setBatches([]);
      setBatchesError(null);
      return;
    }

    const controller = new AbortController();
    setLoadingBatches(true);
    setBatchesError(null);
    batchesApi
      .listForMedicine(
        item.medicine_id,
        { page: 1, page_size: 50, sort_by: 'expiry_date', sort_dir: 'asc' },
        controller.signal,
      )
      .then((res) => {
        if (!controller.signal.aborted) {
          setBatches(res.items);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setBatchesError(isApiError(err) ? err.message : 'Unable to load batches.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingBatches(false);
        }
      });

    return () => controller.abort();
  }, [item, canReadBatches]);

  if (!item) {
    return null;
  }

  const healthMeta = STOCK_HEALTH_META[item.stock_status];
  const unitSuffix = item.unit_of_measurement ? ` ${item.unit_of_measurement}` : '';

  return (
    <Drawer
      open={Boolean(item)}
      onClose={onClose}
      eyebrow={item.medicine_code}
      title={item.medicine_name}
      subtitle={[item.category || 'Uncategorized', item.unit_of_measurement]
        .filter(Boolean)
        .join(' • ')}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2 w-full">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md transition-colors duration-state-change"
          >
            Close
          </button>
          <div className="flex flex-wrap items-center gap-2">
            <RoleGuard allOf={[PERMISSIONS.MEDICINES_READ]}>
              <Link
                to="/medicines"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-md transition-colors duration-state-change"
              >
                <MaterialIcon name="medication" size={16} />
                <span>Medicines</span>
              </Link>
            </RoleGuard>
            <RoleGuard anyOf={[PERMISSIONS.BATCHES_READ, PERMISSIONS.STOCK_READ]}>
              <Link
                to="/inventory"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md transition-colors duration-state-change"
              >
                <MaterialIcon name="inventory_2" size={16} />
                <span>Open Inventory</span>
              </Link>
            </RoleGuard>
          </div>
        </div>
      }
    >
      {/* Stock Health Summary */}
      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
            Replenishment Metrics
          </h3>
          <StatusBadge tone={healthMeta.tone} withDot>
            {healthMeta.label}
          </StatusBadge>
        </div>

        <dl className="grid grid-cols-2 gap-3 p-3.5 rounded-md bg-light-surface-container-low border border-light-outline-variant">
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Available Sellable
            </dt>
            <dd className={`font-headline text-headline-md tabular-nums mt-0.5 ${healthMeta.valueClass}`}>
              {formatQuantity(item.available_sellable_quantity)}
              {unitSuffix}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Reorder Level
            </dt>
            <dd className="font-headline text-headline-md text-light-on-surface tabular-nums mt-0.5">
              {formatQuantity(item.reorder_level)}
              {unitSuffix}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">Shortage</dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {formatQuantity(item.shortage_quantity)}
              {unitSuffix}
            </dd>
          </div>
          <div>
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Target Stock
            </dt>
            <dd className="font-body text-body-md text-light-on-surface tabular-nums mt-0.5">
              {item.target_stock !== null ? `${formatQuantity(item.target_stock)}${unitSuffix}` : '—'}
            </dd>
          </div>
          <div className="col-span-2 pt-2 border-t border-light-outline-variant flex items-center justify-between gap-2">
            <dt className="font-label text-label-sm text-light-on-surface-variant">
              Suggested Replenishment Qty
            </dt>
            <dd className="font-label text-label-lg text-turquoise tabular-nums">
              {item.suggested_reorder_quantity !== null
                ? `${formatQuantity(item.suggested_reorder_quantity)}${unitSuffix}`
                : 'Target not set'}
            </dd>
          </div>
        </dl>
      </section>

      {/* Non-eligible Stock Buckets */}
      <section className="space-y-2">
        <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
          Excluded Non-Sellable Stock
        </h3>
        <div className="grid grid-cols-3 gap-3">
          <div className="p-3 rounded-md bg-warning-container text-on-warning-container text-center">
            <span className="font-label text-label-sm block">Quarantined</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(item.quarantined_quantity)}
            </span>
          </div>
          <div className="p-3 rounded-md bg-error-container text-on-error-container text-center">
            <span className="font-label text-label-sm block">Blocked</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(item.blocked_quantity)}
            </span>
          </div>
          <div className="p-3 rounded-md bg-light-surface-container text-light-on-surface text-center">
            <span className="font-label text-label-sm block">Expired Sellable</span>
            <span className="font-headline text-headline-md tabular-nums block mt-0.5">
              {formatQuantity(item.expired_sellable_quantity)}
            </span>
          </div>
        </div>
      </section>

      {/* Related Batches Breakdown */}
      {canReadBatches && (
        <section className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-label text-label-md text-light-on-surface-variant uppercase tracking-wider">
              Medicine Batches
            </h3>
            <span className="font-body text-body-sm text-light-on-surface-variant tabular-nums">
              {item.active_sellable_batch_count} active sellable
            </span>
          </div>

          {loadingBatches ? (
            <p className="font-body text-body-sm text-light-on-surface-variant p-3 rounded-md bg-light-surface-container-low">
              Loading batches...
            </p>
          ) : batchesError ? (
            <p className="font-body text-body-sm text-error p-3 rounded-md bg-error-container">
              {batchesError}
            </p>
          ) : batches.length === 0 ? (
            <p className="font-body text-body-sm text-light-on-surface-variant p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              No batches have been received for this medicine yet.
            </p>
          ) : (
            <div className="space-y-2">
              {batches.map((batch) => {
                const exp = getExpiryIndicator(batch.expiry_date, businessDate);
                const statusMeta = BATCH_STATUS_META[batch.status];
                return (
                  <div
                    key={batch.id}
                    className="p-3 rounded-md bg-light-surface-container-low border border-light-outline-variant flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <p className="font-mono text-mono-md text-light-on-surface truncate">
                        {batch.batch_number}
                      </p>
                      <p className={`font-body text-body-sm tabular-nums ${exp.dateClass}`}>
                        Exp: {formatCalendarDate(batch.expiry_date)}
                        {exp.label ? ` • ${exp.label}` : ''}
                      </p>
                    </div>
                    <div className="text-right shrink-0 space-y-1">
                      <StatusBadge tone={statusMeta.tone}>{statusMeta.label}</StatusBadge>
                      <p className="font-label text-label-sm text-light-on-surface tabular-nums">
                        Sellable: {formatQuantity(batch.sellable_quantity)}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}
    </Drawer>
  );
}
