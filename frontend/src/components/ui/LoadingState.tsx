export interface LoadingStateProps {
  rows?: number;
  label?: string;
}

export function LoadingState({ rows = 4, label = 'Loading records...' }: LoadingStateProps) {
  return (
    <div role="status" aria-label={label} className="p-6 space-y-3">
      <div className="h-10 rounded-md bg-light-surface-container animate-pulse" />
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="h-12 rounded-md bg-light-surface-container-low animate-pulse" />
      ))}
      <span className="sr-only">{label}</span>
    </div>
  );
}
