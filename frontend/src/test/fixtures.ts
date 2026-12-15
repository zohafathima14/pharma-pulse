import type { Permission, TokenResponse, UserRead, UserRole } from '../api/types';

export const ROLE_PERMISSION_FIXTURES: Record<UserRole, Permission[]> = {
  ADMIN: [
    'dashboard:read',
    'medicines:read',
    'medicines:write',
    'suppliers:read',
    'suppliers:write',
    'purchases:read',
    'purchases:write',
    'batches:read',
    'batches:block',
    'costs:read',
    'stock:read',
    'stock:adjust',
    'sales:read',
    'sales:create',
    'sales:override_fefo',
    'sales:reverse',
    'returns:read',
    'returns:create',
    'returns:approve',
    'alerts:read',
    'reports:read',
    'reports:export',
    'imports:execute',
    'reconciliation:run',
    'audit:read_full',
    'audit:read_operational',
    'users:manage',
    'settings:manage',
  ],
  MANAGER: [
    'dashboard:read',
    'medicines:read',
    'medicines:write',
    'suppliers:read',
    'suppliers:write',
    'purchases:read',
    'purchases:write',
    'batches:read',
    'batches:block',
    'costs:read',
    'stock:read',
    'stock:adjust',
    'sales:read',
    'sales:create',
    'sales:override_fefo',
    'sales:reverse',
    'returns:read',
    'returns:create',
    'returns:approve',
    'alerts:read',
    'reports:read',
    'reports:export',
    'imports:execute',
    'reconciliation:run',
    'audit:read_operational',
  ],
  STAFF: [
    'dashboard:read',
    'medicines:read',
    'suppliers:read',
    'purchases:read',
    'batches:read',
    'stock:read',
    'sales:read',
    'sales:create',
    'returns:read',
    'returns:create',
    'alerts:read',
  ],
  AUDITOR: [
    'dashboard:read',
    'medicines:read',
    'suppliers:read',
    'purchases:read',
    'batches:read',
    'costs:read',
    'stock:read',
    'sales:read',
    'returns:read',
    'alerts:read',
    'reports:read',
    'reconciliation:run',
    'audit:read_full',
    'audit:read_operational',
  ],
};

export function makeUser(role: UserRole, overrides: Partial<UserRead> = {}): UserRead {
  return {
    id: `user-${role.toLowerCase()}`,
    username: `${role.toLowerCase()}.user`,
    full_name: `${role} Operator`,
    role,
    is_active: true,
    locked_until: null,
    created_at: '2026-12-14T00:00:00Z',
    updated_at: '2026-12-14T00:00:00Z',
    ...overrides,
  };
}

export function makeTokenResponse(
  role: UserRole,
  accessToken = 'jwt-token-1',
  csrfToken = 'csrf-token-1',
): TokenResponse {
  return {
    access_token: accessToken,
    token_type: 'bearer',
    expires_in: 900,
    csrf_token: csrfToken,
    user: makeUser(role),
  };
}

export function jsonResponse(
  body: unknown,
  status = 200,
  headers: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      ...headers,
    },
  });
}
