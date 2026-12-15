import { useEffect, useId, type ReactNode } from 'react';
import { MaterialIcon } from './MaterialIcon';

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  maxWidthClass?: string;
  footer?: ReactNode;
  children: ReactNode;
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  maxWidthClass = 'max-w-lg',
  footer,
  children,
}: ModalProps) {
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
      className="fixed inset-0 !mt-0 z-50 flex items-center justify-center p-4"
    >
      <div
        aria-hidden="true"
        onClick={onClose}
        className="fixed inset-0 !mt-0 bg-light-on-surface/40 transition-opacity duration-surface-enter"
      />
      <div
        className={`relative z-10 w-full ${maxWidthClass} rounded-lg bg-light-surface-container-lowest border border-light-outline-variant shadow-xl overflow-hidden flex flex-col max-h-[90vh]`}
      >
        <div className="px-6 py-4 border-b border-light-outline-variant flex items-start justify-between gap-3 shrink-0">
          <div>
            <h2 id={headingId} className="font-headline text-headline-md text-light-on-surface">
              {title}
            </h2>
            {subtitle && (
              <p className="font-body text-body-sm text-light-on-surface-variant mt-0.5">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="w-8 h-8 rounded-full flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container transition-colors duration-state-change shrink-0"
          >
            <MaterialIcon name="close" size={20} />
          </button>
        </div>

        <div className="p-6 overflow-y-auto flex-1">{children}</div>

        {footer && (
          <div className="px-6 py-4 border-t border-light-outline-variant bg-light-surface-container-low/50 flex items-center justify-end gap-3 shrink-0">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
