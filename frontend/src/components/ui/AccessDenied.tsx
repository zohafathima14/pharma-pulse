import { Link } from 'react-router-dom';
import { MaterialIcon } from './MaterialIcon';

export interface AccessDeniedProps {
  title?: string;
  message?: string;
  badgeText?: string;
  backTo?: string;
  backLabel?: string;
}

export function AccessDenied({
  title = 'Access Restricted',
  message = 'Your current role does not have backend permission to access this resource. Contact your dispensary administrator if you require elevated privileges.',
  badgeText = 'HTTP 403 · Backend RBAC Enforced',
  backTo = '/dashboard',
  backLabel = 'Return to Dashboard',
}: AccessDeniedProps) {
  return (
    <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-8 sm:p-10 text-center space-y-3 shadow-card">
      <div className="w-12 h-12 rounded-full bg-warning-container text-on-warning-container flex items-center justify-center mx-auto">
        <MaterialIcon name="gpp_maybe" size={24} />
      </div>
      <h2 className="font-headline text-headline-md text-light-on-surface">{title}</h2>
      <p className="font-body text-body-md text-light-on-surface-variant max-w-lg mx-auto">
        {message}
      </p>
      <div className="pt-1 flex flex-col items-center gap-3">
        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-light-surface-container text-light-on-surface-variant font-label text-label-sm">
          <MaterialIcon name="lock" size={14} />
          <span>{badgeText}</span>
        </span>
        {backTo && (
          <Link
            to={backTo}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-teal-tint hover:text-on-teal-tint font-label text-label-md transition-colors duration-state-change"
          >
            <MaterialIcon name="arrow_back" size={16} />
            <span>{backLabel}</span>
          </Link>
        )}
      </div>
    </section>
  );
}
