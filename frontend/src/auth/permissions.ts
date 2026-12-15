import type { Permission } from '../api/types';

export const PERMISSIONS = {
  DASHBOARD_READ: 'dashboard:read',
  MEDICINES_READ: 'medicines:read',
  MEDICINES_WRITE: 'medicines:write',
  SUPPLIERS_READ: 'suppliers:read',
  SUPPLIERS_WRITE: 'suppliers:write',
  PURCHASES_READ: 'purchases:read',
  PURCHASES_WRITE: 'purchases:write',
  BATCHES_READ: 'batches:read',
  BATCHES_BLOCK: 'batches:block',
  COSTS_READ: 'costs:read',
  STOCK_READ: 'stock:read',
  STOCK_ADJUST: 'stock:adjust',
  SALES_READ: 'sales:read',
  SALES_CREATE: 'sales:create',
  SALES_OVERRIDE_FEFO: 'sales:override_fefo',
  SALES_REVERSE: 'sales:reverse',
  RETURNS_READ: 'returns:read',
  RETURNS_CREATE: 'returns:create',
  RETURNS_APPROVE: 'returns:approve',
  ALERTS_READ: 'alerts:read',
  REPORTS_READ: 'reports:read',
  REPORTS_EXPORT: 'reports:export',
  IMPORTS_EXECUTE: 'imports:execute',
  RECONCILIATION_RUN: 'reconciliation:run',
  AUDIT_READ_FULL: 'audit:read_full',
  AUDIT_READ_OPERATIONAL: 'audit:read_operational',
  USERS_MANAGE: 'users:manage',
  SETTINGS_MANAGE: 'settings:manage',
} as const satisfies Record<string, Permission>;

export function hasPermission(
  granted: readonly Permission[],
  required: Permission,
): boolean {
  return granted.includes(required);
}

export function hasAllPermissions(
  granted: readonly Permission[],
  required: readonly Permission[],
): boolean {
  return required.every((perm) => granted.includes(perm));
}

export function hasAnyPermission(
  granted: readonly Permission[],
  candidates: readonly Permission[],
): boolean {
  return candidates.some((perm) => granted.includes(perm));
}
