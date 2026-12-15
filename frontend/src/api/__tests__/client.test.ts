import { describe, expect, it, vi } from 'vitest';
import { apiRequest, registerAuthLifecycleHandlers, resolveApiBase } from '../client';
import { authApi } from '../endpoints/auth';
import { ApiError, extractFieldErrorMap } from '../errors';
import { getAccessToken, getCsrfToken, setAccessToken, setCsrfToken } from '../tokenStore';
import { jsonResponse, makeTokenResponse } from '../../test/fixtures';

describe('apiClient authentication, CSRF, and single-flight refresh', () => {
  it('attaches Bearer token and credentials without touching localStorage', async () => {
    setAccessToken('in-memory-jwt');
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ status: 'ok' }, 200));

    const result = await apiRequest<{ status: string }>('/health');

    expect(result.status).toBe('ok');
    expect(window.localStorage.length).toBe(0);

    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(url).toBe('/api/v1/health');
    expect(init?.credentials).toBe('include');
    const headers = init?.headers as Headers;
    expect(headers.get('Authorization')).toBe('Bearer in-memory-jwt');
  });

  it('normalizes ErrorResponse and preserves request_id and field_errors', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse(
        {
          code: 'VALIDATION_ERROR',
          message: 'Request validation failed.',
          field_errors: [
            { field: 'body.username', code: 'STRING_TOO_SHORT', message: 'Too short.' },
          ],
          request_id: 'req_abc123',
        },
        422,
        { 'X-Request-Id': 'req_abc123' },
      ),
    );

    await expect(
      apiRequest('/medicines', { method: 'POST', body: {} }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      code: 'VALIDATION_ERROR',
      message: 'Request validation failed.',
      requestId: 'req_abc123',
    });

    try {
      vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
        jsonResponse(
          {
            code: 'VALIDATION_ERROR',
            message: 'Request validation failed.',
            field_errors: [{ field: 'body.username', code: 'ERR', message: 'Invalid username.' }],
            request_id: 'req_xyz',
          },
          422,
        ),
      );
      await apiRequest('/medicines', { method: 'POST', body: {} });
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(extractFieldErrorMap(err)).toEqual({ username: 'Invalid username.' });
    }
  });

  it('rotates tokens on 401 with X-CSRF-Token and queues concurrent 401 requests into one refresh', async () => {
    setAccessToken('expired-jwt');
    setCsrfToken('csrf-initial');

    let refreshCount = 0;
    const authHeadersSeen: Array<string | null> = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const headers = init?.headers as Headers;

      if (url === '/api/v1/auth/refresh') {
        refreshCount += 1;
        expect(init?.credentials).toBe('include');
        expect(headers.get('X-CSRF-Token')).toBe('csrf-initial');
        return jsonResponse(makeTokenResponse('MANAGER', 'rotated-jwt', 'csrf-rotated'), 200);
      }

      const authHeader = headers.get('Authorization');
      authHeadersSeen.push(authHeader);

      if (authHeader === 'Bearer expired-jwt') {
        return jsonResponse(
          {
            code: 'INVALID_TOKEN',
            message: 'Access token expired.',
            field_errors: [],
            request_id: 'req_401',
          },
          401,
        );
      }

      return jsonResponse({ endpoint: url, ok: true }, 200);
    });

    const [r1, r2, r3] = await Promise.all([
      apiRequest<{ endpoint: string }>('/reports/dashboard'),
      apiRequest<{ endpoint: string }>('/medicines'),
      apiRequest<{ endpoint: string }>('/suppliers'),
    ]);

    expect(refreshCount).toBe(1);
    expect(r1.endpoint).toBe('/api/v1/reports/dashboard');
    expect(r2.endpoint).toBe('/api/v1/medicines');
    expect(r3.endpoint).toBe('/api/v1/suppliers');
    expect(getAccessToken()).toBe('rotated-jwt');
    expect(getCsrfToken()).toBe('csrf-rotated');
    expect(authHeadersSeen.filter((h) => h === 'Bearer rotated-jwt')).toHaveLength(3);
  });

  it('clears tokens and triggers onRefreshFailed without infinite looping when refresh fails', async () => {
    setAccessToken('expired-jwt');
    setCsrfToken('stale-csrf');
    const onRefreshFailed = vi.fn();
    const unregister = registerAuthLifecycleHandlers({ onRefreshFailed });

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(
          {
            code: 'TOKEN_REUSE_DETECTED',
            message: 'Refresh token reuse detected.',
            field_errors: [],
            request_id: 'req_reuse',
          },
          401,
        );
      }
      return jsonResponse(
        {
          code: 'INVALID_TOKEN',
          message: 'Expired',
          field_errors: [],
          request_id: 'req_exp',
        },
        401,
      );
    });

    await expect(apiRequest('/auth/me')).rejects.toMatchObject({
      status: 401,
      code: 'TOKEN_REUSE_DETECTED',
    });

    expect(fetchSpy).toHaveBeenCalledTimes(2); // 1 original /auth/me + 1 /auth/refresh
    expect(getAccessToken()).toBeNull();
    expect(getCsrfToken()).toBeNull();
    expect(onRefreshFailed).toHaveBeenCalledTimes(1);
    unregister();
  });

  it('does not attempt refresh on login failures or INVALID_CURRENT_PASSWORD', async () => {
    setAccessToken('valid-jwt');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse(
        {
          code: 'INVALID_CURRENT_PASSWORD',
          message: 'Current password is incorrect.',
          field_errors: [],
          request_id: 'req_pwd',
        },
        401,
      ),
    );

    await expect(
      authApi.changePassword({
        current_password: 'wrong-password',
        new_password: 'new-strong-password-123',
      }),
    ).rejects.toMatchObject({
      status: 401,
      code: 'INVALID_CURRENT_PASSWORD',
    });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it('sends X-CSRF-Token and credentials on logout', async () => {
    setAccessToken('active-jwt');
    setCsrfToken('active-csrf');

    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ message: 'Logged out successfully.' }, 200));

    const res = await authApi.logout();
    expect(res.message).toBe('Logged out successfully.');

    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(url).toBe('/api/v1/auth/logout');
    expect(init?.credentials).toBe('include');
    const headers = init?.headers as Headers;
    expect(headers.get('X-CSRF-Token')).toBe('active-csrf');
  });

  it('resolves API base cleanly for local proxy and deployed Railway backend URLs', () => {
    expect(resolveApiBase(undefined)).toBe('/api/v1');
    expect(resolveApiBase('')).toBe('/api/v1');
    expect(resolveApiBase('https://api.example.up.railway.app')).toBe(
      'https://api.example.up.railway.app/api/v1',
    );
    expect(resolveApiBase('https://api.example.up.railway.app/')).toBe(
      'https://api.example.up.railway.app/api/v1',
    );
    expect(resolveApiBase('https://api.example.up.railway.app/api/v1/')).toBe(
      'https://api.example.up.railway.app/api/v1',
    );
  });
});
