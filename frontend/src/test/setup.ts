import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';
import { clearSessionTokens } from '../api/tokenStore';

afterEach(() => {
  cleanup();
  clearSessionTokens();
  window.localStorage.clear();
  window.sessionStorage.clear();
  vi.restoreAllMocks();
});
