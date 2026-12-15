import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type { UserRole } from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import { AppRoutes } from '../../../app/routes';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { AuditLogsPage } from '../AuditLogsPage';

const SAMPLE_EVENTS = [
  {
    id: 'evt-1',
    actor_user_id: 'user-admin',
    actor_role: 'ADMIN',
    action: 'USER_CREATED',
    entity_type: 'user',
    entity_id: 'u-staff',
    before_json: null,
    after_json: { username: 'staff.asha', role: 'STAFF' },
    reason: 'New counter operator',
    request_id: 'req-audit-101',
    ip_address: '127.0.0.1',
    created_at: '2026-12-14T10:20:00Z',
  },
];

function setupFetchMock(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  const permissions = ROLE_PERMISSION_FIXTURES[role];
  const auditQueries: string[] = [];

  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const rawUrl = typeof input === 'string' ? input : input.toString();
    const url = new URL(rawUrl, 'http://localhost');

    if (url.pathname === '/api/v1/auth/refresh') {
      return jsonResponse(makeTokenResponse(role));
    }
    if (url.pathname === '/api/v1/auth/me') {
      return jsonResponse({ user: makeUser(role), permissions });
    }
    if (url.pathname === '/api/v1/audit-events') {
      auditQueries.push(url.search);
      return jsonResponse({
        items: SAMPLE_EVENTS,
        total: SAMPLE_EVENTS.length,
        page: 1,
        page_size: 25,
        total_pages: 1,
      });
    }
    if (url.pathname === '/api/v1/users') {
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 100, total_pages: 0 });
    }
    return jsonResponse({ code: 'NOT_FOUND', message: 'Not found', field_errors: [], request_id: 'r1' }, 404);
  });

  vi.stubGlobal('fetch', fetchMock);
  return { auditQueries };
}

describe('AuditLogsPage', () => {
  it('shows Full Trail for AUDITOR, filters by exact action and entity type, and opens detail drawer', async () => {
    const user = userEvent.setup();
    const { auditQueries } = setupFetchMock('AUDITOR');

    render(
      <MemoryRouter>
        <ToastProvider>
          <AuthProvider>
            <AuditLogsPage />
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Full Trail')).toBeInTheDocument();
    });
    expect(screen.getByText('USER_CREATED')).toBeInTheDocument();

    // Filter by action and entity type (and confirm no unsupported search/date inputs exist)
    expect(screen.queryByPlaceholderText(/search/i)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Filter by exact action'), 'SALE_POSTED');
    await user.type(screen.getByLabelText('Filter by entity type'), 'sale');

    await waitFor(() => {
      expect(
        auditQueries.some(
          (q) => q.includes('action=SALE_POSTED') && q.includes('entity_type=sale'),
        ),
      ).toBe(true);
    });

    // Open AuditDetailDrawer
    await user.click(screen.getByRole('button', { name: 'Inspect' }));
    await waitFor(() => {
      expect(screen.getByText('req-audit-101')).toBeInTheDocument();
    });
    expect(screen.getByText('After State')).toBeInTheDocument();
  });

  it('shows Operational visibility badge for MANAGER', async () => {
    setupFetchMock('MANAGER');

    render(
      <MemoryRouter>
        <ToastProvider>
          <AuthProvider>
            <AuditLogsPage />
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('Operational')).toBeInTheDocument();
    });
  });

  it('blocks STAFF from direct navigation to /audit-logs', async () => {
    setupFetchMock('STAFF');

    render(
      <MemoryRouter initialEntries={['/audit-logs']}>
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
