import { MaterialIcon } from './MaterialIcon';

export interface ErrorStateProps {
  title?: string;
  message?: string;
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title = 'Unable to Load Data',
  message = 'The PharmaPulse service did not respond as expected. Please retry or verify backend connectivity.',
  onRetry,
  retryLabel = 'Retry Request',
}: ErrorStateProps) {
  return (
    <div role="alert" className="p-10 sm:p-12 text-center space-y-3">
      <div className="w-12 h-12 rounded-full bg-error-container text-on-error-container flex items-center justify-center mx-auto">
        <MaterialIcon name="cloud_off" size={24} />
      </div>
      <h3 className="font-title text-title-lg text-light-on-surface">{title}</h3>
      <p className="font-body text-body-md text-light-on-surface-variant max-w-md mx-auto">
        {message}
      </p>
      {onRetry && (
        <div className="pt-1">
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-md transition-colors duration-state-change"
          >
            <MaterialIcon name="refresh" size={18} />
            <span>{retryLabel}</span>
          </button>
        </div>
      )}
    </div>
  );
}
