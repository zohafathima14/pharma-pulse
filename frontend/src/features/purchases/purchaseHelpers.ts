import type { PurchaseStatus } from '../../api/types';
import type { BadgeTone } from '../../components/ui';
import { getTodayIsoDate, isValidExactDate } from '../../utils/date';

export { getTodayIsoDate, isValidExactDate };

export const PURCHASE_STATUS_META: Record<
  PurchaseStatus,
  { label: string; tone: BadgeTone }
> = {
  DRAFT: { label: 'Draft', tone: 'warning' },
  RECEIVED: { label: 'Received', tone: 'success' },
  CANCELLED: { label: 'Cancelled', tone: 'neutral' },
  REVERSED: { label: 'Reversed', tone: 'error' },
};

export function buildSuggestedPurchaseReference(): string {
  const stamp = getTodayIsoDate().replace(/-/g, '');
  const suffix = Math.random().toString(36).slice(2, 6).toUpperCase();
  return `PO-${stamp}-${suffix}`;
}
