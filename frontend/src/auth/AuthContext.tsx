import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { registerAuthLifecycleHandlers } from '../api/client';
import { authApi } from '../api/endpoints/auth';
import {
  clearSessionTokens,
  getAccessToken,
  getCsrfToken,
  setAccessToken,
  setCsrfToken,
} from '../api/tokenStore';
import type {
  ChangePasswordRequest,
  LoginRequest,
  MessageResponse,
  Permission,
  UserRead,
} from '../api/types';
import { hasAllPermissions, hasAnyPermission, hasPermission } from './permissions';

export interface AuthContextValue {
  user: UserRead | null;
  permissions: Permission[];
  accessToken: string | null;
  csrfToken: string | null;
  isAuthenticated: boolean;
  isInitializing: boolean;
  login: (payload: LoginRequest) => Promise<void>;
  logout: () => Promise<void>;
  restoreSession: () => Promise<boolean>;
  changePassword: (payload: ChangePasswordRequest) => Promise<MessageResponse>;
  hasPermission: (permission: Permission) => boolean;
  hasAllPermissions: (permissions: readonly Permission[]) => boolean;
  hasAnyPermission: (permissions: readonly Permission[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export interface AuthProviderProps {
  children: ReactNode;
  skipInitialRestore?: boolean;
}

export function AuthProvider({ children, skipInitialRestore = false }: AuthProviderProps) {
  const [user, setUser] = useState<UserRead | null>(null);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [accessToken, setAccessTokenState] = useState<string | null>(() => getAccessToken());
  const [csrfToken, setCsrfTokenState] = useState<string | null>(() => getCsrfToken());
  const [isInitializing, setIsInitializing] = useState<boolean>(() => !skipInitialRestore);
  const bootPromiseRef = useRef<Promise<boolean> | null>(null);

  const syncTokenSnapshots = useCallback(() => {
    setAccessTokenState(getAccessToken());
    setCsrfTokenState(getCsrfToken());
  }, []);

  const clearAuthState = useCallback(() => {
    clearSessionTokens();
    setUser(null);
    setPermissions([]);
    syncTokenSnapshots();
  }, [syncTokenSnapshots]);

  const restoreSession = useCallback(async (): Promise<boolean> => {
    if (!getCsrfToken()) {
      clearAuthState();
      return false;
    }
    try {
      const session = await authApi.refresh();
      setAccessToken(session.access_token);
      setCsrfToken(session.csrf_token);
      syncTokenSnapshots();

      const me = await authApi.getMe();
      setUser(me.user);
      setPermissions(me.permissions);
      return true;
    } catch {
      clearAuthState();
      return false;
    }
  }, [clearAuthState, syncTokenSnapshots]);

  useEffect(() => {
    return registerAuthLifecycleHandlers({
      onRefreshed: (session) => {
        setUser(session.user);
        syncTokenSnapshots();
      },
      onRefreshFailed: () => {
        clearAuthState();
      },
    });
  }, [clearAuthState, syncTokenSnapshots]);

  useEffect(() => {
    if (skipInitialRestore) {
      return;
    }
    let active = true;

    if (!bootPromiseRef.current) {
      bootPromiseRef.current = restoreSession();
    }

    bootPromiseRef.current.finally(() => {
      if (active) {
        setIsInitializing(false);
      }
    });

    return () => {
      active = false;
    };
  }, [restoreSession, skipInitialRestore]);

  const login = useCallback(
    async (payload: LoginRequest): Promise<void> => {
      const tokenRes = await authApi.login(payload);
      setAccessToken(tokenRes.access_token);
      setCsrfToken(tokenRes.csrf_token);
      syncTokenSnapshots();

      try {
        const me = await authApi.getMe();
        setUser(me.user);
        setPermissions(me.permissions);
        setIsInitializing(false);
      } catch (error) {
        clearAuthState();
        throw error;
      }
    },
    [clearAuthState, syncTokenSnapshots],
  );

  const logout = useCallback(async (): Promise<void> => {
    try {
      await authApi.logout();
    } finally {
      clearAuthState();
    }
  }, [clearAuthState]);

  const changePassword = useCallback(
    async (payload: ChangePasswordRequest): Promise<MessageResponse> => {
      const result = await authApi.changePassword(payload);
      clearAuthState();
      return result;
    },
    [clearAuthState],
  );

  const checkPermission = useCallback(
    (perm: Permission) => hasPermission(permissions, perm),
    [permissions],
  );

  const checkAllPermissions = useCallback(
    (required: readonly Permission[]) => hasAllPermissions(permissions, required),
    [permissions],
  );

  const checkAnyPermission = useCallback(
    (candidates: readonly Permission[]) => hasAnyPermission(permissions, candidates),
    [permissions],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      permissions,
      accessToken,
      csrfToken,
      isAuthenticated: Boolean(user),
      isInitializing,
      login,
      logout,
      restoreSession,
      changePassword,
      hasPermission: checkPermission,
      hasAllPermissions: checkAllPermissions,
      hasAnyPermission: checkAnyPermission,
    }),
    [
      user,
      permissions,
      accessToken,
      csrfToken,
      isInitializing,
      login,
      logout,
      restoreSession,
      changePassword,
      checkPermission,
      checkAllPermissions,
      checkAnyPermission,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider.');
  }
  return ctx;
}
