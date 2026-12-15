import type { ExpiryCategory, StockHealthStatus } from '../../api/types';
import type { BadgeTone } from '../../components/ui';

export const EXPIRY_CATEGORY_META: Record<
  ExpiryCategory,
  { label: string; tone: BadgeTone; barClass: string; dateClass: string }
> = {
  CRITICAL: {
    label: 'Expired',
    tone: 'error',
    barClass: 'bg-error',
    dateClass: 'text-error font-semibold',
  },
  URGENT: {
    label: 'Urgent',
    tone: 'warning',
    barClass: 'bg-warning',
    dateClass: 'text-warning font-semibold',
  },
  WARNING: {
    label: 'Warning',
    tone: 'warning',
    barClass: 'bg-warning-container border-x border-light-outline-variant',
    dateClass: 'text-warning',
  },
  UPCOMING: {
    label: 'Upcoming',
    tone: 'teal',
    barClass: 'bg-turquoise',
    dateClass: 'text-light-on-surface',
  },
  SAFE: {
    label: 'Safe',
    tone: 'success',
    barClass: 'bg-success',
    dateClass: 'text-light-on-surface',
  },
};

export const STOCK_HEALTH_META: Record<
  StockHealthStatus,
  { label: string; tone: BadgeTone; barClass: string; valueClass: string }
> = {
  OUT_OF_STOCK: {
    label: 'Out of Stock',
    tone: 'error',
    barClass: 'bg-error',
    valueClass: 'text-error font-semibold',
  },
  LOW_STOCK: {
    label: 'Low Stock',
    tone: 'warning',
    barClass: 'bg-warning',
    valueClass: 'text-warning font-semibold',
  },
  ADEQUATE: {
    label: 'Adequate',
    tone: 'success',
    barClass: 'bg-success',
    valueClass: 'text-light-on-surface',
  },
};

export function formatDaysRemainingLabel(days: number): string {
  if (days < 0) return `${days}d`;
  if (days === 0) return 'Today';
  return `${days}d`;
}

export function formatDaysRemainingSubtext(days: number): string {
  if (days < 0) return `Expired ${Math.abs(days)}d ago`;
  if (days === 0) return 'Expires today';
  return `In ${days} day${days === 1 ? '' : 's'}`;
}
