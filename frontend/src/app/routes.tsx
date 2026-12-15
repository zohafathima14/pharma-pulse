import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { PERMISSIONS } from '../auth/permissions';
import { RequireAuth, SessionLoadingScreen } from '../auth/RequireAuth';
import { RequirePermission } from '../auth/RequirePermission';
import { AppShell } from '../components/layout/AppShell';
import { LoginPage } from '../features/auth/LoginPage';
import { AuditLogsPage } from '../features/audit/AuditLogsPage';
import { ForbiddenPage } from '../features/common/ForbiddenPage';
import { DashboardPage } from '../features/dashboard/DashboardPage';
import { InventoryBatchesPage } from '../features/inventory/InventoryBatchesPage';
import { MedicinesPage } from '../features/medicines/MedicinesPage';
import { ExpiryMonitoringPage } from '../features/monitoring/ExpiryMonitoringPage';
import { LowStockMonitoringPage } from '../features/monitoring/LowStockMonitoringPage';
import { PurchasesPage } from '../features/purchases/PurchasesPage';
import { ReportsPage } from '../features/reports/ReportsPage';
import { ReturnsPage } from '../features/returns/ReturnsPage';
import { SalesPage } from '../features/sales/SalesPage';
import { SettingsPage } from '../features/settings/SettingsPage';
import { SuppliersPage } from '../features/suppliers/SuppliersPage';
import { UsersPage } from '../features/users/UsersPage';

function RootRedirect() {
  const { isAuthenticated, isInitializing } = useAuth();
  if (isInitializing) {
    return <SessionLoadingScreen />;
  }
  return <Navigate to={isAuthenticated ? '/dashboard' : '/login'} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<RootRedirect />} />

      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route
            path="/dashboard"
            element={
              <RequirePermission allOf={[PERMISSIONS.DASHBOARD_READ]}>
                <DashboardPage />
              </RequirePermission>
            }
          />
          <Route
            path="/medicines"
            element={
              <RequirePermission allOf={[PERMISSIONS.MEDICINES_READ]}>
                <MedicinesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/inventory"
            element={
              <RequirePermission anyOf={[PERMISSIONS.BATCHES_READ, PERMISSIONS.STOCK_READ]}>
                <InventoryBatchesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/expiry"
            element={
              <RequirePermission allOf={[PERMISSIONS.ALERTS_READ]}>
                <ExpiryMonitoringPage />
              </RequirePermission>
            }
          />
          <Route
            path="/low-stock"
            element={
              <RequirePermission allOf={[PERMISSIONS.ALERTS_READ]}>
                <LowStockMonitoringPage />
              </RequirePermission>
            }
          />
          <Route
            path="/suppliers"
            element={
              <RequirePermission allOf={[PERMISSIONS.SUPPLIERS_READ]}>
                <SuppliersPage />
              </RequirePermission>
            }
          />
          <Route
            path="/purchases"
            element={
              <RequirePermission allOf={[PERMISSIONS.PURCHASES_READ]}>
                <PurchasesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/sales"
            element={
              <RequirePermission allOf={[PERMISSIONS.SALES_READ]}>
                <SalesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/returns"
            element={
              <RequirePermission
                anyOf={[
                  PERMISSIONS.RETURNS_READ,
                  PERMISSIONS.PURCHASES_READ,
                  PERMISSIONS.STOCK_READ,
                ]}
              >
                <ReturnsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/reports"
            element={
              <RequirePermission
                anyOf={[
                  PERMISSIONS.REPORTS_READ,
                  PERMISSIONS.ALERTS_READ,
                  PERMISSIONS.STOCK_READ,
                  PERMISSIONS.RECONCILIATION_RUN,
                ]}
              >
                <ReportsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/users"
            element={
              <RequirePermission allOf={[PERMISSIONS.USERS_MANAGE]}>
                <UsersPage />
              </RequirePermission>
            }
          />
          <Route
            path="/audit-logs"
            element={
              <RequirePermission
                anyOf={[PERMISSIONS.AUDIT_READ_FULL, PERMISSIONS.AUDIT_READ_OPERATIONAL]}
              >
                <AuditLogsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/settings"
            element={
              <RequirePermission allOf={[PERMISSIONS.SETTINGS_MANAGE]}>
                <SettingsPage />
              </RequirePermission>
            }
          />
          <Route path="/403" element={<ForbiddenPage />} />
        </Route>
      </Route>

      <Route path="*" element={<RootRedirect />} />
    </Routes>
  );
}
