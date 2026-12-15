import type { SaleStatus } from '../../api/types';
import type { BadgeTone } from '../../components/ui';
import { getTodayIsoDate, isValidExactDate } from '../../utils/date';

export const SALE_STATUS_META: Record<SaleStatus, { label: string; tone: BadgeTone }> = {
  DRAFT: { label: 'Draft', tone: 'warning' },
  POSTED: { label: 'Posted', tone: 'success' },
  CANCELLED: { label: 'Cancelled', tone: 'neutral' },
  REVERSED: { label: 'Reversed', tone: 'error' },
};

export function isValidSaleDate(value: string): boolean {
  return isValidExactDate(value);
}

export function getTodaySaleDate(): string {
  return getTodayIsoDate();
}

export function buildSuggestedSaleReference(): string {
  const stamp = getTodayIsoDate().replace(/-/g, '');
  const suffix = Math.random().toString(36).slice(2, 6).toUpperCase();
  return `SAL-${stamp}-${suffix}`;
}
