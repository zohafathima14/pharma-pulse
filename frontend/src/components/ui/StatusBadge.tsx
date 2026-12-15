import type { ReactNode } from 'react';

export type BadgeTone = 'success' | 'warning' | 'error' | 'primary' | 'teal' | 'neutral';

export interface StatusBadgeProps {
  children: ReactNode;
  tone?: BadgeTone;
  withDot?: boolean;
  mono?: boolean;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, { container: string; dot: string }> = {
  success: {
    container: 'bg-success-container text-on-success-container',
    dot: 'bg-success',
  },
  warning: {
    container: 'bg-warning-container text-on-warning-container',
    dot: 'bg-warning',
  },
  error: {
    container: 'bg-error-container text-on-error-container',
    dot: 'bg-error',
  },
  primary: {
    container: 'bg-light-primary/10 text-light-primary',
    dot: 'bg-light-primary',
  },
  teal: {
    container: 'bg-teal-tint text-on-teal-tint',
    dot: 'bg-turquoise',
  },
  neutral: {
    container: 'bg-light-surface-container text-light-on-surface-variant',
    dot: 'bg-light-outline',
  },
};

export function StatusBadge({
  children,
  tone = 'neutral',
  withDot = false,
  mono = false,
  className = '',
}: StatusBadgeProps) {
  const styles = TONE_CLASSES[tone];
  const typography = mono ? 'font-mono text-mono-md' : 'font-label text-label-sm';

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full whitespace-nowrap ${styles.container} ${typography} ${className}`}
    >
      {withDot && <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${styles.dot}`} />}
      <span>{children}</span>
    </span>
  );
}
