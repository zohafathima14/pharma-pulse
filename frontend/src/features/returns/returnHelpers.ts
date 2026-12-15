import type {
  ReturnApprovalStatus,
  ReturnCondition,
  ReturnInspectionClassification,
  ReturnLineStatus,
} from '../../api/types';
import type { BadgeTone } from '../../components/ui';
import { getTodayIsoDate } from '../../utils/date';

export const RETURN_APPROVAL_META: Record<
  ReturnApprovalStatus,
  { label: string; tone: BadgeTone }
> = {
  PENDING_INSPECTION: { label: 'Pending Inspection (Quarantine)', tone: 'warning' },
  PARTIALLY_APPROVED: { label: 'Partially Inspected', tone: 'teal' },
  APPROVED_RESTOCK: { label: 'Approved / Restocked', tone: 'success' },
  APPROVED_DISPOSAL: { label: 'Damaged / Disposed', tone: 'error' },
  REJECTED: { label: 'Rejected', tone: 'neutral' },
};

export const RETURN_LINE_STATUS_META: Record<
  ReturnLineStatus,
  { label: string; tone: BadgeTone }
> = {
  PENDING_INSPECTION: { label: 'In Quarantine', tone: 'warning' },
  PARTIALLY_INSPECTED: { label: 'Partially Inspected', tone: 'teal' },
  APPROVED_RESTOCK: { label: 'Released to Sellable', tone: 'success' },
  APPROVED_DAMAGED: { label: 'Marked Damaged', tone: 'warning' },
  APPROVED_DISPOSAL: { label: 'Disposed', tone: 'error' },
  MIXED_INSPECTION: { label: 'Mixed Outcome', tone: 'teal' },
};

export const RETURN_CONDITION_OPTIONS: Array<{
  value: ReturnCondition;
  label: string;
}> = [
  { value: 'SEALED_GOOD', label: 'Sealed / Good' },
  { value: 'UNOPENED_INTACT', label: 'Unopened Intact' },
  { value: 'OPENED', label: 'Opened' },
  { value: 'DAMAGED', label: 'Damaged' },
  { value: 'EXPIRED', label: 'Expired' },
  { value: 'UNKNOWN', label: 'Unknown' },
  { value: 'OTHER', label: 'Other' },
];

export const INSPECTION_CLASSIFICATION_META: Record<
  ReturnInspectionClassification,
  { label: string; tone: BadgeTone }
> = {
  APPROVED_FOR_RESALE: {
    label: 'Approve for Resale (Move to Sellable)',
    tone: 'success',
  },
  DAMAGED: {
    label: 'Mark Damaged (Move to Blocked)',
    tone: 'warning',
  },
  DISPOSED: {
    label: 'Dispose / Write-off',
    tone: 'error',
  },
  QUARANTINED: {
    label: 'Keep in Quarantine',
    tone: 'neutral',
  },
};

export function getTodayReturnDate(): string {
  return getTodayIsoDate();
}

export function buildSuggestedReturnReference(prefix: 'RET-C' | 'RET-S'): string {
  const stamp = getTodayIsoDate().replace(/-/g, '');
  const suffix = Math.random().toString(36).slice(2, 6).toUpperCase();
  return `${prefix}-${stamp}-${suffix}`;
}
