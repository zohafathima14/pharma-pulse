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
import { SettingsPage } from '../SettingsPage';

function setupFetchMock(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  const permissions = ROLE_PERMISSION_FIXTURES[role];

  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const rawUrl = typeof input === 'string' ? input : input.toString();
    const url = new URL(rawUrl, 'http://localhost');

    if (url.pathname === '/api/v1/auth/refresh') {
      return jsonResponse(makeTokenResponse(role));
    }
    if (url.pathname === '/api/v1/auth/me') {
      return jsonResponse({ user: makeUser(role), permissions });
    }
    if (url.pathname === '/api/v1/reports/dashboard') {
      return jsonResponse({
        business_date: '2026-12-14',
        thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
        total_active_medicines: 5,
        total_active_batches: 6,
        total_sellable_units: '100.000',
        total_quarantined_units: '0.000',
        total_blocked_units: '0.000',
        expired_sellable_units: '0.000',
        expired_batch_count: 0,
        expiring_soon_batch_count: 0,
        low_stock_medicine_count: 0,
        out_of_stock_medicine_count: 0,
      });
    }
    return jsonResponse({ code: 'NOT_FOUND', message: 'Not found', field_errors: [], request_id: 'r1' }, 404);
  });

  vi.stubGlobal('fetch', fetchMock);
}

describe('SettingsPage', () => {
  it('renders honest backend limitation notice, live read-only expiry thresholds, and opens Change Password modal', async () => {
    const user = userEvent.setup();
    setupFetchMock('ADMIN');

    render(
      <MemoryRouter>
        <ToastProvider>
          <AuthProvider>
            <SettingsPage />
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(
        screen.getByText('Server-Managed Operational Settings'),
      ).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(screen.getByText('0–7 days')).toBeInTheDocument();
    });
    expect(screen.getByText('8–30 days')).toBeInTheDocument();
    expect(screen.getByText('31–90 days')).toBeInTheDocument();
    expect(screen.getByText('Read-Only')).toBeInTheDocument();

    // Verify password change dialog works cleanly
    await user.click(screen.getByRole('button', { name: /change password/i }));
    await waitFor(() => {
      expect(screen.getByLabelText(/current password/i)).toBeInTheDocument();
    });
  });

  it('restricts /settings to settings:manage permission (redirects AUDITOR to /403)', async () => {
    setupFetchMock('AUDITOR');

    render(
      <MemoryRouter initialEntries={['/settings']}>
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
