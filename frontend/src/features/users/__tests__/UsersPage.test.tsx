import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type { UserRead, UserRole } from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import { AppRoutes } from '../../../app/routes';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { UsersPage } from '../UsersPage';

const OPERATOR_USERS: UserRead[] = [
  makeUser('ADMIN', { id: 'u-admin', username: 'admin.user', full_name: 'Admin Owner' }),
  makeUser('STAFF', {
    id: 'u-staff',
    username: 'staff.asha',
    full_name: 'Asha Staff',
    is_active: true,
  }),
];

function setupFetchMock(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  const permissions = ROLE_PERMISSION_FIXTURES[role];
  const requests: { method: string; path: string; body?: unknown }[] = [];
  let usersState = [...OPERATOR_USERS];

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = typeof input === 'string' ? input : input.toString();
    const url = new URL(rawUrl, 'http://localhost');
    const method = init?.method ?? 'GET';
    const parsedBody =
      typeof init?.body === 'string' && init.body.length > 0 ? JSON.parse(init.body) : undefined;
    requests.push({ method, path: url.pathname, body: parsedBody });

    if (url.pathname === '/api/v1/auth/refresh') {
      return jsonResponse(makeTokenResponse(role));
    }
    if (url.pathname === '/api/v1/auth/me') {
      return jsonResponse({ user: makeUser(role), permissions });
    }
    if (url.pathname === '/api/v1/users' && method === 'GET') {
      return jsonResponse({
        items: usersState,
        total: usersState.length,
        page: 1,
        page_size: 10,
        total_pages: 1,
      });
    }
    if (url.pathname === '/api/v1/users' && method === 'POST') {
      const created: UserRead = {
        id: 'u-new',
        username: parsedBody.username,
        full_name: parsedBody.full_name,
        role: parsedBody.role,
        is_active: parsedBody.is_active ?? true,
        locked_until: null,
        created_at: '2026-12-14T11:00:00Z',
        updated_at: '2026-12-14T11:00:00Z',
      };
      usersState = [...usersState, created];
      return jsonResponse(created, 201);
    }
    if (url.pathname.startsWith('/api/v1/users/') && method === 'PATCH') {
      const id = url.pathname.split('/')[4];
      usersState = usersState.map((u) => (u.id === id ? { ...u, ...parsedBody } : u));
      const updated = usersState.find((u) => u.id === id);
      return jsonResponse(updated);
    }
    if (url.pathname.endsWith('/revoke-sessions') && method === 'POST') {
      const id = url.pathname.split('/')[4];
      return jsonResponse({
        user_id: id,
        revoked_count: 2,
        message: 'Revoked 2 active refresh tokens.',
      });
    }
    return jsonResponse({ code: 'NOT_FOUND', message: 'Not found', field_errors: [], request_id: 'r1' }, 404);
  });

  vi.stubGlobal('fetch', fetchMock);
  return { requests };
}

describe('UsersPage', () => {
  it('supports creating, editing, deactivating, and revoking sessions for ADMIN without invented email fields', async () => {
    const user = userEvent.setup();
    const { requests } = setupFetchMock('ADMIN');

    render(
      <MemoryRouter>
        <ToastProvider>
          <AuthProvider>
            <UsersPage />
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Asha Staff')).toBeInTheDocument();
    });

    // No invented email or last-activity columns
    expect(screen.queryByText(/email/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/last activity/i)).not.toBeInTheDocument();

    // Create user
    await user.click(screen.getByRole('button', { name: /add user/i }));
    await user.type(screen.getByLabelText(/username/i), 'manager.rohan');
    await user.type(screen.getByLabelText(/full name/i), 'Rohan Mehta');
    await user.type(screen.getByLabelText(/initial password/i), 'StrongPass#2026!');
    await user.selectOptions(screen.getByLabelText(/rbac role/i), 'MANAGER');
    await user.click(screen.getByRole('button', { name: 'Create User' }));

    await waitFor(() => {
      expect(screen.getByText('Rohan Mehta')).toBeInTheDocument();
    });

    // Edit user
    const editButtons = screen.getAllByRole('button', { name: 'Edit' });
    await user.click(editButtons[1]);
    const fullNameInput = screen.getByLabelText(/full name/i);
    await user.clear(fullNameInput);
    await user.type(fullNameInput, 'Asha Nair');
    await user.click(screen.getByRole('button', { name: 'Save Changes' }));

    await waitFor(() => {
      expect(screen.getByText('Asha Nair')).toBeInTheDocument();
    });

    // Deactivate user via StatusConfirmModal
    const deactivateButtons = screen.getAllByRole('button', { name: 'Deactivate' });
    await user.click(deactivateButtons[1]);
    await user.click(screen.getByRole('button', { name: 'Deactivate User' }));

    await waitFor(() => {
      expect(
        requests.some(
          (r) =>
            r.method === 'PATCH' &&
            r.path === '/api/v1/users/u-staff' &&
            (r.body as { is_active?: boolean })?.is_active === false,
        ),
      ).toBe(true);
    });

    // Revoke sessions
    const revokeButtons = screen.getAllByRole('button', { name: 'Revoke Sessions' });
    await user.click(revokeButtons[1]);
    await user.click(screen.getByRole('button', { name: 'Confirm Revoke' }));

    await waitFor(() => {
      expect(
        requests.some(
          (r) => r.method === 'POST' && r.path === '/api/v1/users/u-staff/revoke-sessions',
        ),
      ).toBe(true);
    });
  });

  it('redirects non-ADMIN roles to /403 when navigating directly to /users', async () => {
    setupFetchMock('MANAGER');

    render(
      <MemoryRouter initialEntries={['/users']}>
        <ToastProvider>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Access Denied')).toBeInTheDocument();
    });
  });
});
