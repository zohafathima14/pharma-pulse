import type { Permission } from '../../api/types';
import { PERMISSIONS } from '../../auth/permissions';

export interface NavItem {
  id: string;
  label: string;
  to: string;
  icon: string;
  section: 'operations' | 'admin';
  badgeKey?: 'expiry' | 'lowStock';
  requiredAll?: readonly Permission[];
  requiredAny?: readonly Permission[];
}

export const SIDEBAR_NAV_ITEMS: NavItem[] = [
  {
    id: 'dashboard',
    label: 'Dashboard',
    to: '/dashboard',
    icon: 'dashboard',
    section: 'operations',
    requiredAll: [PERMISSIONS.DASHBOARD_READ],
  },
  {
    id: 'medicines',
    label: 'Medicines',
    to: '/medicines',
    icon: 'medication',
    section: 'operations',
    requiredAll: [PERMISSIONS.MEDICINES_READ],
  },
  {
    id: 'inventory',
    label: 'Inventory & Batches',
    to: '/inventory',
    icon: 'inventory_2',
    section: 'operations',
    requiredAny: [PERMISSIONS.BATCHES_READ, PERMISSIONS.STOCK_READ],
  },
  {
    id: 'suppliers',
    label: 'Suppliers',
    to: '/suppliers',
    icon: 'local_shipping',
    section: 'operations',
    requiredAll: [PERMISSIONS.SUPPLIERS_READ],
  },
  {
    id: 'purchases',
    label: 'Purchases',
    to: '/purchases',
    icon: 'receipt_long',
    section: 'operations',
    requiredAll: [PERMISSIONS.PURCHASES_READ],
  },
  {
    id: 'sales',
    label: 'Sales',
    to: '/sales',
    icon: 'point_of_sale',
    section: 'operations',
    requiredAll: [PERMISSIONS.SALES_READ],
  },
  {
    id: 'returns',
    label: 'Returns',
    to: '/returns',
    icon: 'assignment_return',
    section: 'operations',
    requiredAny: [PERMISSIONS.RETURNS_READ, PERMISSIONS.PURCHASES_READ, PERMISSIONS.STOCK_READ],
  },
  {
    id: 'expiry',
    label: 'Expiry Monitoring',
    to: '/expiry',
    icon: 'event_busy',
    section: 'operations',
    badgeKey: 'expiry',
    requiredAll: [PERMISSIONS.ALERTS_READ],
  },
  {
    id: 'low-stock',
    label: 'Low Stock',
    to: '/low-stock',
    icon: 'production_quantity_limits',
    section: 'operations',
    badgeKey: 'lowStock',
    requiredAll: [PERMISSIONS.ALERTS_READ],
  },
  {
    id: 'reports',
    label: 'Reports',
    to: '/reports',
    icon: 'summarize',
    section: 'operations',
    requiredAny: [
      PERMISSIONS.REPORTS_READ,
      PERMISSIONS.ALERTS_READ,
      PERMISSIONS.STOCK_READ,
      PERMISSIONS.RECONCILIATION_RUN,
    ],
  },
  {
    id: 'users',
    label: 'Users & Access',
    to: '/users',
    icon: 'admin_panel_settings',
    section: 'admin',
    requiredAll: [PERMISSIONS.USERS_MANAGE],
  },
  {
    id: 'audit-logs',
    label: 'Audit Logs',
    to: '/audit-logs',
    icon: 'history',
    section: 'admin',
    requiredAny: [PERMISSIONS.AUDIT_READ_FULL, PERMISSIONS.AUDIT_READ_OPERATIONAL],
  },
  {
    id: 'settings',
    label: 'Settings',
    to: '/settings',
    icon: 'settings',
    section: 'admin',
    requiredAll: [PERMISSIONS.SETTINGS_MANAGE],
  },
];
