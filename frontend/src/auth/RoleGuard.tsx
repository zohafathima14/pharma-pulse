import type { ReactNode } from 'react';
import type { Permission } from '../api/types';
import { useAuth } from './AuthContext';

export interface RoleGuardProps {
  allOf?: readonly Permission[];
  anyOf?: readonly Permission[];
  fallback?: ReactNode;
  children: ReactNode;
}

/**
 * Conditionally renders UI elements based on authoritative backend permissions.
 * Backend authorization remains authoritative for all endpoints.
 */
export function RoleGuard({ allOf, anyOf, fallback = null, children }: RoleGuardProps) {
  const { hasAllPermissions, hasAnyPermission } = useAuth();

  const passesAll = !allOf || allOf.length === 0 || hasAllPermissions(allOf);
  const passesAny = !anyOf || anyOf.length === 0 || hasAnyPermission(anyOf);

  if (!passesAll || !passesAny) {
    return <>{fallback}</>;
  }

  return <>{children}</>;
}
