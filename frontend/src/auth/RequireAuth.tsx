import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { MaterialIcon } from '../components/ui';
import { useAuth } from './AuthContext';

export function SessionLoadingScreen() {
  return (
    <div
      role="status"
      aria-label="Restoring session"
      className="min-h-screen bg-light-surface text-light-on-surface flex flex-col items-center justify-center px-4"
    >
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-6 shadow-card flex items-center gap-3.5">
        <div className="w-10 h-10 rounded-md bg-teal-tint text-turquoise flex items-center justify-center animate-pulse">
          <MaterialIcon name="local_pharmacy" size={22} />
        </div>
        <div>
          <p className="font-title text-title-md text-light-on-surface">PharmaPulse</p>
          <p className="font-body text-body-sm text-light-on-surface-variant">
            Verifying active dispensary session...
          </p>
        </div>
      </div>
    </div>
  );
}

export function RequireAuth({ children }: { children?: ReactNode }) {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return <SessionLoadingScreen />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <>{children ?? <Outlet />}</>;
}
