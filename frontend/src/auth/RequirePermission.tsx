import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import type { Permission } from '../api/types';
import { useAuth } from './AuthContext';

export interface RequirePermissionProps {
  allOf?: readonly Permission[];
  anyOf?: readonly Permission[];
  children?: ReactNode;
}

export function RequirePermission({ allOf, anyOf, children }: RequirePermissionProps) {
  const { isAuthenticated, hasAllPermissions, hasAnyPermission } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  const passesAll = !allOf || allOf.length === 0 || hasAllPermissions(allOf);
  const passesAny = !anyOf || anyOf.length === 0 || hasAnyPermission(anyOf);

  if (!passesAll || !passesAny) {
    return <Navigate to="/403" replace state={{ deniedPath: location.pathname }} />;
  }

  return <>{children ?? <Outlet />}</>;
}
