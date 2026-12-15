const CSRF_COOKIE_NAME = 'pharmacy_csrf_token';
const CSRF_STORAGE_KEY = 'pp_csrf_token';

/**
 * In-memory access token storage.
 * Never persisted to localStorage or sessionStorage.
 */
let accessTokenInMemory: string | null = null;
let csrfTokenInMemory: string | null = null;

function readCookie(name: string): string | null {
  if (typeof document === 'undefined' || !document.cookie) {
    return null;
  }
  const prefix = `${encodeURIComponent(name)}=`;
  const parts = document.cookie.split(';');
  for (const rawPart of parts) {
    const part = rawPart.trim();
    if (part.startsWith(prefix)) {
      return decodeURIComponent(part.slice(prefix.length));
    }
  }
  return null;
}

export function getAccessToken(): string | null {
  return accessTokenInMemory;
}

export function setAccessToken(token: string | null): void {
  accessTokenInMemory = token;
}

export function getCsrfToken(): string | null {
  if (csrfTokenInMemory) {
    return csrfTokenInMemory;
  }
  const fromCookie = readCookie(CSRF_COOKIE_NAME);
  if (fromCookie) {
    csrfTokenInMemory = fromCookie;
    return fromCookie;
  }
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      const fromSession = window.sessionStorage.getItem(CSRF_STORAGE_KEY);
      if (fromSession) {
        csrfTokenInMemory = fromSession;
        return fromSession;
      }
    }
  } catch {
    // Ignore storage access errors in restricted browser environments.
  }
  return null;
}

export function setCsrfToken(token: string | null): void {
  csrfTokenInMemory = token;
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      if (token) {
        window.sessionStorage.setItem(CSRF_STORAGE_KEY, token);
      } else {
        window.sessionStorage.removeItem(CSRF_STORAGE_KEY);
      }
    }
  } catch {
    // Ignore storage access errors in restricted browser environments.
  }
}

export function clearSessionTokens(): void {
  accessTokenInMemory = null;
  setCsrfToken(null);
}
