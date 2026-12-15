import type { ReactNode } from 'react';
import { MaterialIcon } from './MaterialIcon';

export type KpiTone = 'teal' | 'success' | 'warning' | 'error' | 'neutral';

export interface KpiCardProps {
  title: string;
  value: string | number;
  icon: string;
  tone?: KpiTone;
  footerLeft?: ReactNode;
  footerRight?: ReactNode;
}

const ICON_WELL_CLASSES: Record<KpiTone, string> = {
  teal: 'bg-teal-tint text-turquoise',
  success: 'bg-success-container text-on-success-container',
  warning: 'bg-warning-container text-on-warning-container',
  error: 'bg-error-container text-on-error-container',
  neutral: 'bg-light-surface-container text-light-on-surface-variant',
};

export function KpiCard({
  title,
  value,
  icon,
  tone = 'teal',
  footerLeft,
  footerRight,
}: KpiCardProps) {
  return (
    <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-5 shadow-card flex flex-col justify-between gap-4">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-label text-label-md text-light-on-surface-variant">{title}</h2>
          <p className="font-headline text-display-lg-mobile sm:text-[22px] sm:leading-[28px] 2xl:text-display-lg text-light-on-surface tabular-nums mt-1 whitespace-nowrap truncate">
            {value}
          </p>
        </div>
        <div
          className={`w-11 h-11 rounded-md flex items-center justify-center shrink-0 ${ICON_WELL_CLASSES[tone]}`}
        >
          <MaterialIcon name={icon} size={22} />
        </div>
      </header>
      {(footerLeft || footerRight) && (
        <div className="flex items-center justify-between gap-2 pt-2.5 border-t border-light-outline-variant">
          <div className="font-label text-label-sm text-light-on-surface-variant min-w-0">
            {footerLeft}
          </div>
          <div className="font-body text-body-sm text-light-on-surface-variant tabular-nums shrink-0">
            {footerRight}
          </div>
        </div>
      )}
    </article>
  );
}
