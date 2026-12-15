import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { UserRole } from '../../api/types';
import { setCsrfToken } from '../../api/tokenStore';
import { AppRoutes } from '../../app/routes';
import { ToastProvider } from '../../components/ui';
import { jsonResponse, makeTokenResponse, makeUser, ROLE_PERMISSION_FIXTURES } from '../../test/fixtures';
import { AuthProvider } from '../AuthContext';
import { hasAllPermissions, hasAnyPermission, hasPermission, PERMISSIONS } from '../permissions';
import { RoleGuard } from '../RoleGuard';

function mockAuthenticatedRole(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input);
    if (url === '/api/v1/auth/refresh') {
      return jsonResponse(makeTokenResponse(role, `jwt-${role}`, `csrf-${role}`), 200);
    }
    if (url === '/api/v1/auth/me') {
      return jsonResponse(
        {
          user: makeUser(role),
          permissions: ROLE_PERMISSION_FIXTURES[role],
        },
        200,
      );
    }
    return jsonResponse({}, 404);
  });
}

function renderRoleRoute(role: UserRole, path: string) {
  mockAuthenticatedRole(role);
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('RBAC permissions, forbidden route protection, and sidebar visibility', () => {
  it('evaluates permission helpers and RoleGuard accurately', () => {
    const staffPerms = ROLE_PERMISSION_FIXTURES.STAFF;
    const auditorPerms = ROLE_PERMISSION_FIXTURES.AUDITOR;

    expect(hasPermission(staffPerms, PERMISSIONS.SALES_CREATE)).toBe(true);
    expect(hasPermission(staffPerms, PERMISSIONS.COSTS_READ)).toBe(false);
    expect(hasPermission(staffPerms, PERMISSIONS.SALES_OVERRIDE_FEFO)).toBe(false);
    expect(hasAllPermissions(auditorPerms, [PERMISSIONS.AUDIT_READ_FULL, PERMISSIONS.COSTS_READ])).toBe(
      true,
    );
    expect(hasPermission(auditorPerms, PERMISSIONS.SALES_CREATE)).toBe(false);
    expect(
      hasAnyPermission(ROLE_PERMISSION_FIXTURES.MANAGER, [
        PERMISSIONS.AUDIT_READ_FULL,
        PERMISSIONS.AUDIT_READ_OPERATIONAL,
      ]),
    ).toBe(true);
  });

  it('redirects STAFF away from /users, /audit-logs, and /settings to /403', async () => {
    for (const restrictedPath of ['/users', '/audit-logs', '/settings']) {
      const { unmount } = renderRoleRoute('STAFF', restrictedPath);
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: 'Access Restricted' })).toBeInTheDocument();
      });
      unmount();
    }
  });

  it('redirects MANAGER and AUDITOR away from /users and /settings while allowing /audit-logs', async () => {
    for (const role of ['MANAGER', 'AUDITOR'] as const) {
      const usersRender = renderRoleRoute(role, '/users');
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: 'Access Restricted' })).toBeInTheDocument();
      });
      usersRender.unmount();

      const settingsRender = renderRoleRoute(role, '/settings');
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: 'Access Restricted' })).toBeInTheDocument();
      });
      settingsRender.unmount();

      const auditRender = renderRoleRoute(role, '/audit-logs');
      await waitFor(() => {
        expect(screen.getByRole('heading', { name: 'Audit Logs' })).toBeInTheDocument();
      });
      auditRender.unmount();
    }
  });

  it('shows role-appropriate sidebar navigation links and profile menu items', async () => {
    const user = userEvent.setup();

    // STAFF: no Users & Access, no Audit Logs, no Settings
    const staffView = renderRoleRoute('STAFF', '/dashboard');
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Pharmacy Operations Overview' })).toBeInTheDocument();
    });
    expect(screen.queryByRole('link', { name: 'Users & Access' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Audit Logs' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /STAFF Operator/i }));
    expect(screen.queryByRole('menuitem', { name: /dispensary settings/i })).not.toBeInTheDocument();
    staffView.unmount();

    // MANAGER: sees Audit Logs, hides Users & Access and Settings
    const managerView = renderRoleRoute('MANAGER', '/dashboard');
    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'Audit Logs' })).toBeInTheDocument();
    });
    expect(screen.queryByRole('link', { name: 'Users & Access' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
    managerView.unmount();

    // ADMIN: sees Users & Access, Audit Logs, Settings, and Dispensary Settings in profile menu
    const adminView = renderRoleRoute('ADMIN', '/dashboard');
    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'Users & Access' })).toBeInTheDocument();
    });
    expect(screen.getByRole('link', { name: 'Audit Logs' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Settings' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /ADMIN Operator/i }));
    expect(screen.getByRole('menuitem', { name: /dispensary settings/i })).toBeInTheDocument();
    adminView.unmount();
  });

  it('renders RoleGuard children only when permissions match', async () => {
    mockAuthenticatedRole('AUDITOR');
    render(
      <MemoryRouter>
        <AuthProvider>
          <RoleGuard allOf={[PERMISSIONS.COSTS_READ]}>
            <span>Internal Cost Visible</span>
          </RoleGuard>
          <RoleGuard allOf={[PERMISSIONS.STOCK_ADJUST]} fallback={<span>Read-Only Auditor</span>}>
            <button type="button">Create Adjustment</button>
          </RoleGuard>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Internal Cost Visible')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: 'Create Adjustment' })).not.toBeInTheDocument();
    expect(screen.getByText('Read-Only Auditor')).toBeInTheDocument();
  });
});
