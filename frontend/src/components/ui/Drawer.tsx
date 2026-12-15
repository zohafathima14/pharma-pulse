import { useEffect, useId, type ReactNode } from 'react';
import { MaterialIcon } from './MaterialIcon';

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  eyebrow?: string;
  title: string;
  subtitle?: string;
  maxWidthClass?: string;
  footer?: ReactNode;
  children: ReactNode;
}

export function Drawer({
  open,
  onClose,
  eyebrow,
  title,
  subtitle,
  maxWidthClass = 'max-w-lg',
  footer,
  children,
}: DrawerProps) {
  const headingId = useId();
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby={headingId}
      className="fixed inset-0 !mt-0 z-50 flex justify-end"
    >
      <div
        aria-hidden="true"
        onClick={onClose}
        className="fixed inset-0 !mt-0 bg-light-on-surface/40 transition-opacity duration-surface-enter"
      />
      <aside
        className={`relative z-10 w-full ${maxWidthClass} h-full bg-light-surface-container-lowest border-l border-light-outline-variant shadow-xl flex flex-col justify-between overflow-hidden`}
      >
        <div className="p-6 border-b border-light-outline-variant flex items-start justify-between gap-3 shrink-0">
          <div className="min-w-0">
            {eyebrow && (
              <span className="font-label text-label-sm text-turquoise block">{eyebrow}</span>
            )}
            <h2
              id={headingId}
              className="font-headline text-headline-md text-light-on-surface mt-0.5 truncate"
            >
              {title}
            </h2>
            {subtitle && (
              <p className="font-body text-body-sm text-light-on-surface-variant mt-0.5 truncate">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            aria-label="Close drawer"
            onClick={onClose}
            className="w-8 h-8 rounded-full flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container transition-colors duration-state-change shrink-0"
          >
            <MaterialIcon name="close" size={20} />
          </button>
        </div>

        <div className="p-6 overflow-y-auto flex-1 space-y-5">{children}</div>

        {footer && (
          <div className="px-6 py-4 border-t border-light-outline-variant bg-light-surface-container-low/50 flex items-center justify-end gap-3 shrink-0">
            {footer}
          </div>
        )}
      </aside>
    </div>
  );
}
