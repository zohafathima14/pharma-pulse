import type { ReactNode } from 'react';

export interface FormFieldProps {
  id: string;
  label: string;
  required?: boolean;
  hint?: string;
  error?: string;
  children: ReactNode;
  className?: string;
}

export function FormField({
  id,
  label,
  required = false,
  hint,
  error,
  children,
  className = '',
}: FormFieldProps) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <label htmlFor={id} className="block font-label text-label-md text-light-on-surface">
        <span>{label}</span>
        {required && (
          <span className="text-error ml-0.5" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} role="alert" className="font-body text-body-sm text-error">
          {error}
        </p>
      ) : hint ? (
        <p id={`${id}-hint`} className="font-body text-body-sm text-light-on-surface-variant">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export const inputBaseClasses =
  'w-full rounded-md border border-light-outline-variant bg-light-surface-container-low text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:bg-light-surface-container-lowest focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none transition-colors duration-state-change';

export const inputErrorClasses =
  'w-full rounded-md border border-error bg-light-surface-container-lowest text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-error focus:ring-1 focus:ring-error outline-none transition-colors duration-state-change';
