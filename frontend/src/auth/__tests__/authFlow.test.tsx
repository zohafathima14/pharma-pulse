import { StrictMode } from 'react';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../AuthContext';
import { getAccessToken, getCsrfToken, setCsrfToken } from '../../api/tokenStore';
import { AppRoutes } from '../../app/routes';
import { ToastProvider } from '../../components/ui';
import { jsonResponse, makeTokenResponse, makeUser, ROLE_PERMISSION_FIXTURES } from '../../test/fixtures';

function renderApp(initialEntries: string[]) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <ToastProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('Authentication session restoration, login, change password, and logout', () => {
  it('restores active session via /auth/refresh and /auth/me without flashing login', async () => {
    setCsrfToken('persisted-csrf');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Headers;

      if (url === '/api/v1/auth/refresh') {
        expect(headers.get('X-CSRF-Token')).toBe('persisted-csrf');
        return jsonResponse(makeTokenResponse('ADMIN', 'restored-jwt', 'rotated-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        expect(headers.get('Authorization')).toBe('Bearer restored-jwt');
        return jsonResponse(
          {
            user: makeUser('ADMIN', { full_name: 'Dr. Elena Vance' }),
            permissions: ROLE_PERMISSION_FIXTURES.ADMIN,
          },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/medicines']);

    expect(screen.getByRole('status', { name: 'Restoring session' })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Medicines' })).toBeInTheDocument();
    });
    expect(screen.getByText('Dr. Elena Vance')).toBeInTheDocument();
    expect(getAccessToken()).toBe('restored-jwt');
    expect(getCsrfToken()).toBe('rotated-csrf');
    expect(window.localStorage.length).toBe(0);
  });

  it('redirects to /login on failed boot refresh and redirects back to intended page after login', async () => {
    const user = userEvent.setup();

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(
          {
            code: 'INVALID_TOKEN',
            message: 'Refresh token is missing.',
            field_errors: [],
            request_id: 'req_boot_401',
          },
          401,
        );
      }
      if (url === '/api/v1/auth/login') {
        const parsedBody = JSON.parse(String(init?.body)) as { username: string; password: string };
        expect(parsedBody).toEqual({
          username: 'manager.user',
          password: 'SecurePassword123!',
        });
        return jsonResponse(makeTokenResponse('MANAGER', 'login-jwt', 'login-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          {
            user: makeUser('MANAGER', { full_name: 'M. Patel' }),
            permissions: ROLE_PERMISSION_FIXTURES.MANAGER,
          },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/suppliers']);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText(/username/i), '  MANAGER.USER ');
    await user.type(screen.getByLabelText(/^password/i), 'SecurePassword123!');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Suppliers' })).toBeInTheDocument();
    });
    expect(screen.getByText('M. Patel')).toBeInTheDocument();
    expect(getAccessToken()).toBe('login-jwt');
    expect(window.localStorage.length).toBe(0);
  });

  it('displays server invalid credentials error with request ID and handles loading state', async () => {
    const user = userEvent.setup();
    let resolveLogin!: (res: Response) => void;

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return Promise.resolve(
          jsonResponse(
            { code: 'INVALID_TOKEN', message: 'Missing', field_errors: [], request_id: 'req_0' },
            401,
          ),
        );
      }
      if (url === '/api/v1/auth/login') {
        return new Promise<Response>((resolve) => {
          resolveLogin = resolve;
        });
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    renderApp(['/login']);

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /sign in/i })).toBeEnabled();
    });

    await user.type(screen.getByLabelText(/username/i), 'unknown.user');
    await user.type(screen.getByLabelText(/^password/i), 'wrongpass');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    const submitWhileLoading = screen.getByRole('button', { name: /signing in/i });
    expect(submitWhileLoading).toBeDisabled();

    resolveLogin(
      jsonResponse(
        {
          code: 'INVALID_CREDENTIALS',
          message: 'Invalid username or password.',
          field_errors: [],
          request_id: 'req_bad_creds',
        },
        401,
      ),
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid username or password.');
      expect(screen.getByRole('alert')).toHaveTextContent('Ref: req_bad_creds');
    });
    expect(screen.getByRole('button', { name: /sign in/i })).toBeEnabled();
  });

  it('logs out via profile menu sending X-CSRF-Token and redirects to /login', async () => {
    const user = userEvent.setup();
    setCsrfToken('boot-csrf');
    let logoutHeader: string | null = null;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Headers;

      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(makeTokenResponse('STAFF', 'staff-jwt', 'staff-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          {
            user: makeUser('STAFF', { full_name: 'S. Lin' }),
            permissions: ROLE_PERMISSION_FIXTURES.STAFF,
          },
          200,
        );
      }
      if (url === '/api/v1/auth/logout') {
        logoutHeader = headers.get('X-CSRF-Token');
        return jsonResponse({ message: 'Logged out successfully.' }, 200);
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByText('S. Lin')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /S\. Lin/i }));
    await user.click(screen.getByRole('menuitem', { name: /sign out/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
    });
    expect(logoutHeader).toBe('staff-csrf');
    expect(getAccessToken()).toBeNull();
    expect(getCsrfToken()).toBeNull();
  });

  it('supports password change from profile menu and forces re-login on success', async () => {
    const user = userEvent.setup();
    setCsrfToken('boot-csrf');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(makeTokenResponse('AUDITOR', 'aud-jwt', 'aud-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          {
            user: makeUser('AUDITOR', { full_name: 'R. Kapoor' }),
            permissions: ROLE_PERMISSION_FIXTURES.AUDITOR,
          },
          200,
        );
      }
      if (url === '/api/v1/auth/change-password') {
        return jsonResponse(
          { message: 'Password changed successfully. Please sign in again.' },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByText('R. Kapoor')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /R\. Kapoor/i }));
    await user.click(screen.getByRole('menuitem', { name: /change password/i }));

    await user.type(screen.getByLabelText(/current password/i), 'OldPassword123!');
    await user.type(screen.getByLabelText(/^new password/i), 'NewStrongPassword456!');
    await user.type(screen.getByLabelText(/confirm new password/i), 'NewStrongPassword456!');
    await user.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
      expect(
        screen.getByText(/password changed successfully\. please sign in again\./i),
      ).toBeInTheDocument();
    });
    expect(getAccessToken()).toBeNull();
  });

  it('keeps active session and shows inline error when change password returns INVALID_CURRENT_PASSWORD', async () => {
    const user = userEvent.setup();
    setCsrfToken('boot-csrf');

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(makeTokenResponse('MANAGER', 'mgr-jwt', 'mgr-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          {
            user: makeUser('MANAGER', { full_name: 'M. Patel' }),
            permissions: ROLE_PERMISSION_FIXTURES.MANAGER,
          },
          200,
        );
      }
      if (url === '/api/v1/auth/change-password') {
        return jsonResponse(
          {
            code: 'INVALID_CURRENT_PASSWORD',
            message: 'Current password is incorrect.',
            field_errors: [],
            request_id: 'req_wrong_cp',
          },
          401,
        );
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/dashboard']);

    await waitFor(() => {
      expect(screen.getByText('M. Patel')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /M\. Patel/i }));
    await user.click(screen.getByRole('menuitem', { name: /change password/i }));

    await user.type(screen.getByLabelText(/current password/i), 'WrongPassword123!');
    await user.type(screen.getByLabelText(/^new password/i), 'NewStrongPassword456!');
    await user.type(screen.getByLabelText(/confirm new password/i), 'NewStrongPassword456!');
    await user.click(screen.getByRole('button', { name: /update password/i }));

    await waitFor(() => {
      expect(within(screen.getByRole('dialog')).getByRole('alert')).toHaveTextContent(
        'Current password is incorrect.',
      );
    });
    expect(getAccessToken()).toBe('mgr-jwt');
  });

  it('completes boot session restoration cleanly under React StrictMode double-invocation', async () => {
    setCsrfToken('strict-csrf');
    let refreshCalls = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        refreshCalls += 1;
        return jsonResponse(makeTokenResponse('ADMIN', 'strict-jwt', 'strict-csrf-2'), 200);
      }
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          {
            user: makeUser('ADMIN', { full_name: 'Strict Admin' }),
            permissions: ROLE_PERMISSION_FIXTURES.ADMIN,
          },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    render(
      <StrictMode>
        <MemoryRouter initialEntries={['/dashboard']}>
          <ToastProvider>
            <AuthProvider>
              <AppRoutes />
            </AuthProvider>
          </ToastProvider>
        </MemoryRouter>
      </StrictMode>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Pharmacy Operations Overview' })).toBeInTheDocument();
    });
    expect(screen.getByText('Strict Admin')).toBeInTheDocument();
    expect(refreshCalls).toBe(1);
  });

  it('does not redirect back to /403 after logging out from /403 and signing in again', async () => {
    const user = userEvent.setup();
    setCsrfToken('staff-csrf');
    let phase: 'staff' | 'logged_out' | 'admin' = 'staff';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(makeTokenResponse('STAFF', 'staff-jwt', 'staff-csrf'), 200);
      }
      if (url === '/api/v1/auth/login') {
        phase = 'admin';
        return jsonResponse(makeTokenResponse('ADMIN', 'admin-jwt', 'admin-csrf'), 200);
      }
      if (url === '/api/v1/auth/me') {
        if (phase === 'staff') {
          return jsonResponse(
            {
              user: makeUser('STAFF', { full_name: 'S. Lin' }),
              permissions: ROLE_PERMISSION_FIXTURES.STAFF,
            },
            200,
          );
        }
        return jsonResponse(
          {
            user: makeUser('ADMIN', { full_name: 'Dr. Elena Vance' }),
            permissions: ROLE_PERMISSION_FIXTURES.ADMIN,
          },
          200,
        );
      }
      if (url === '/api/v1/auth/logout') {
        phase = 'logged_out';
        return jsonResponse({ message: 'Logged out successfully.' }, 200);
      }
      if (url.startsWith('/api/v1/reports/dashboard')) {
        return jsonResponse(
          {
            business_date: '2026-12-14',
            thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
            total_active_medicines: 0,
            total_active_batches: 0,
            total_sellable_units: '0.000',
            total_quarantined_units: '0.000',
            total_blocked_units: '0.000',
            expired_sellable_units: '0.000',
            expired_batch_count: 0,
            expiring_soon_batch_count: 0,
            low_stock_medicine_count: 0,
            out_of_stock_medicine_count: 0,
          },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderApp(['/users']);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Access Restricted' })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /S\. Lin/i }));
    await user.click(screen.getByRole('menuitem', { name: /sign out/i }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText(/username/i), 'admin.user');
    await user.type(screen.getByLabelText(/^password/i), 'AdminPassword123!');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Pharmacy Operations Overview' })).toBeInTheDocument();
    });
    expect(screen.queryByRole('heading', { name: 'Access Restricted' })).not.toBeInTheDocument();
  });
});
