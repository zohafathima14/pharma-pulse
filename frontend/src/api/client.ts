import { ApiError, isErrorResponsePayload } from './errors';
import {
  clearSessionTokens,
  getAccessToken,
  getCsrfToken,
  setAccessToken,
  setCsrfToken,
} from './tokenStore';
import type { TokenResponse } from './types';

export function resolveApiBase(rawBase = import.meta.env.VITE_API_BASE_URL): string {
  const trimmed = rawBase?.trim();
  if (!trimmed) {
    return '/api/v1';
  }
  const withoutTrailingSlash = trimmed.replace(/\/+$/, '');
  return withoutTrailingSlash.endsWith('/api/v1')
    ? withoutTrailingSlash
    : `${withoutTrailingSlash}/api/v1`;
}

const API_BASE = resolveApiBase();
const REFRESH_PATH = '/auth/refresh';
const NO_REFRESH_PATHS = new Set(['/auth/login', '/auth/refresh', '/auth/logout']);

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  headers?: Record<string, string>;
  query?: Record<string, string | number | boolean | null | undefined>;
  requireCsrf?: boolean;
  skipAuth?: boolean;
  skipAuthRefresh?: boolean;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

interface AuthLifecycleHandlers {
  onRefreshed?: (session: TokenResponse) => void;
  onRefreshFailed?: () => void;
}

let lifecycleHandlers: AuthLifecycleHandlers = {};
let inflightRefreshPromise: Promise<TokenResponse> | null = null;

export function registerAuthLifecycleHandlers(handlers: AuthLifecycleHandlers): () => void {
  lifecycleHandlers = handlers;
  return () => {
    lifecycleHandlers = {};
  };
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
}

function normalizePath(path: string): string {
  return path.startsWith('/') ? path : `/${path}`;
}

function buildUrl(
  path: string,
  query?: Record<string, string | number | boolean | null | undefined>,
): string {
  const normalized = normalizePath(path);
  const fullPath = `${API_BASE}${normalized}`;
  if (!query) {
    return fullPath;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return qs ? `${fullPath}?${qs}` : fullPath;
}

async function parseJsonSafe(response: Response): Promise<unknown> {
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.includes('application/json')) {
    return null;
  }
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const headerReqId = response.headers.get('X-Request-Id') ?? undefined;
  const payload = await parseJsonSafe(response);

  if (isErrorResponsePayload(payload)) {
    return new ApiError({
      status: response.status,
      code: payload.code,
      message: payload.message,
      fieldErrors: payload.field_errors,
      requestId: payload.request_id || headerReqId,
    });
  }

  return new ApiError({
    status: response.status,
    code: `HTTP_${response.status}`,
    message: response.statusText || 'Request failed.',
    fieldErrors: [],
    requestId: headerReqId,
  });
}

async function executeRefreshRequest(): Promise<TokenResponse> {
  const headers = new Headers();
  headers.set('Accept', 'application/json');
  const csrf = getCsrfToken();
  if (csrf) {
    headers.set('X-CSRF-Token', csrf);
  }

  const response = await fetch(`${API_BASE}${REFRESH_PATH}`, {
    method: 'POST',
    credentials: 'include',
    headers,
  });

  if (!response.ok) {
    throw await toApiError(response);
  }

  const data = (await response.json()) as TokenResponse;
  setAccessToken(data.access_token);
  setCsrfToken(data.csrf_token);
  lifecycleHandlers.onRefreshed?.(data);
  return data;
}

/**
 * Ensures concurrent callers receiving 401 share one single-flight refresh request.
 */
export async function refreshSessionSingleFlight(): Promise<TokenResponse> {
  if (!inflightRefreshPromise) {
    inflightRefreshPromise = executeRefreshRequest()
      .catch((error) => {
        clearSessionTokens();
        lifecycleHandlers.onRefreshFailed?.();
        throw error;
      })
      .finally(() => {
        inflightRefreshPromise = null;
      });
  }
  return inflightRefreshPromise;
}

async function performFetch<T>(
  path: string,
  options: ApiRequestOptions,
  hasRetriedAfterRefresh: boolean,
): Promise<T> {
  const normalizedPath = normalizePath(path);
  const headers = new Headers();
  headers.set('Accept', 'application/json');

  if (options.headers) {
    for (const [key, value] of Object.entries(options.headers)) {
      headers.set(key, value);
    }
  }

  if (options.body !== undefined) {
    headers.set('Content-Type', 'application/json');
  }

  if (!options.skipAuth) {
    const token = getAccessToken();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
  }

  if (options.requireCsrf) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set('X-CSRF-Token', csrf);
    }
  }

  if (options.idempotencyKey) {
    headers.set('Idempotency-Key', options.idempotencyKey);
  }

  const response = await fetch(buildUrl(normalizedPath, options.query), {
    method: options.method ?? 'GET',
    credentials: 'include',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (response.ok) {
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  const error = await toApiError(response);

  const canAttemptRefresh =
    response.status === 401 &&
    !hasRetriedAfterRefresh &&
    !options.skipAuth &&
    !options.skipAuthRefresh &&
    !NO_REFRESH_PATHS.has(normalizedPath) &&
    error.code !== 'INVALID_CURRENT_PASSWORD';

  if (canAttemptRefresh) {
    await refreshSessionSingleFlight();
    return performFetch<T>(path, options, true);
  }

  throw error;
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  return performFetch<T>(path, options, false);
}
