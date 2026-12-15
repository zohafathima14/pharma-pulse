import type {
  AdjustmentSourceClassification,
  AdjustmentType,
  BatchStatus,
  InventoryBucket,
} from '../../api/types';
import type { BadgeTone } from '../../components/ui';

import { getTodayIsoDate } from '../../utils/date';

const CALENDAR_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

function parseUtcCalendarMs(dateStr: string): number | null {
  const match = CALENDAR_DATE_RE.exec(dateStr.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]) - 1;
  const day = Number(match[3]);
  const ms = Date.UTC(year, month, day);
  return Number.isNaN(ms) ? null : ms;
}

export function getTodayUtcDateString(): string {
  return getTodayIsoDate();
}

/**
 * Compute whole days remaining until expiry relative to the pharmacy business date.
 * Matches backend rule: expired when expiry_date < business_date (daysRemaining < 0).
 */
export function calculateDaysRemaining(
  expiryDate: string,
  businessDate: string,
): number | null {
  const expMs = parseUtcCalendarMs(expiryDate);
  const bizMs = parseUtcCalendarMs(businessDate);
  if (expMs === null || bizMs === null) return null;
  return Math.round((expMs - bizMs) / 86_400_000);
}

export interface ExpiryIndicator {
  label: string | null;
  tone: BadgeTone;
  dateClass: string;
  isExpired: boolean;
  daysRemaining: number | null;
}

export function getExpiryIndicator(
  expiryDate: string,
  businessDate: string,
  urgentDays = 7,
  warningDays = 30,
): ExpiryIndicator {
  const daysRemaining = calculateDaysRemaining(expiryDate, businessDate);
  if (daysRemaining === null) {
    return {
      label: null,
      tone: 'neutral',
      dateClass: 'text-light-on-surface',
      isExpired: false,
      daysRemaining: null,
    };
  }
  if (daysRemaining < 0) {
    return {
      label: 'Expired',
      tone: 'error',
      dateClass: 'text-error font-semibold',
      isExpired: true,
      daysRemaining,
    };
  }
  if (daysRemaining === 0) {
    return {
      label: 'Expires today',
      tone: 'warning',
      dateClass: 'text-warning font-semibold',
      isExpired: false,
      daysRemaining,
    };
  }
  if (daysRemaining <= urgentDays) {
    return {
      label: `Due ${daysRemaining}d`,
      tone: 'warning',
      dateClass: 'text-warning font-semibold',
      isExpired: false,
      daysRemaining,
    };
  }
  if (daysRemaining <= warningDays) {
    return {
      label: `Due ${daysRemaining}d`,
      tone: 'warning',
      dateClass: 'text-warning',
      isExpired: false,
      daysRemaining,
    };
  }
  return {
    label: null,
    tone: 'success',
    dateClass: 'text-light-on-surface',
    isExpired: false,
    daysRemaining,
  };
}

export const BATCH_STATUS_META: Record<BatchStatus, { label: string; tone: BadgeTone }> = {
  ACTIVE: { label: 'Active', tone: 'success' },
  BLOCKED: { label: 'Blocked', tone: 'error' },
  CLOSED: { label: 'Closed', tone: 'neutral' },
};

export const BUCKET_LABELS: Record<InventoryBucket, string> = {
  SELLABLE: 'Sellable',
  QUARANTINED: 'Quarantined',
  BLOCKED: 'Blocked',
};

export const ADJUSTMENT_TYPE_META: Record<
  AdjustmentType,
  { label: string; tone: BadgeTone; allowedPositive: boolean }
> = {
  DAMAGED: { label: 'Damaged', tone: 'warning', allowedPositive: false },
  EXPIRED: { label: 'Expired', tone: 'error', allowedPositive: false },
  MISSING: { label: 'Missing / Loss', tone: 'error', allowedPositive: false },
  PHYSICAL_COUNT_DISCREPANCY: {
    label: 'Physical Count Discrepancy',
    tone: 'teal',
    allowedPositive: true,
  },
  INCORRECT_RECORD: {
    label: 'Incorrect Record',
    tone: 'primary',
    allowedPositive: true,
  },
  APPROVED_CORRECTION: {
    label: 'Approved Correction',
    tone: 'success',
    allowedPositive: true,
  },
};

export const SOURCE_CLASSIFICATION_OPTIONS: Array<{
  value: AdjustmentSourceClassification;
  label: string;
  allowedPositive: boolean;
}> = [
  {
    value: 'PHYSICAL_COUNT_SURPLUS',
    label: 'Physical Count Surplus',
    allowedPositive: true,
  },
  {
    value: 'DATA_ENTRY_CORRECTION',
    label: 'Data Entry Correction',
    allowedPositive: true,
  },
  {
    value: 'UNBILLED_BONUS',
    label: 'Unbilled Bonus Stock',
    allowedPositive: true,
  },
  {
    value: 'RECONCILIATION_REPAIR',
    label: 'Reconciliation Repair',
    allowedPositive: true,
  },
  {
    value: 'OTHER',
    label: 'Other Authorized Source',
    allowedPositive: true,
  },
  {
    value: 'DAMAGE_WRITE_OFF',
    label: 'Damage Write-Off',
    allowedPositive: false,
  },
  {
    value: 'EXPIRY_WRITE_OFF',
    label: 'Expiry Write-Off',
    allowedPositive: false,
  },
  {
    value: 'SHRINKAGE_LOSS',
    label: 'Shrinkage Loss',
    allowedPositive: false,
  },
];

export function buildSuggestedAdjustmentReference(): string {
  const stamp = getTodayUtcDateString().replace(/-/g, '');
  const suffix = Math.random().toString(36).slice(2, 6).toUpperCase();
  return `ADJ-${stamp}-${suffix}`;
}
