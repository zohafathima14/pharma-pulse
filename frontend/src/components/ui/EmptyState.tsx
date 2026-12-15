import type { ReactNode } from 'react';
import { MaterialIcon } from './MaterialIcon';

export interface EmptyStateProps {
  icon?: string;
  title: string;
  description: string;
  action?: ReactNode;
}

export function EmptyState({
  icon = 'inventory_2',
  title,
  description,
  action,
}: EmptyStateProps) {
  return (
    <div className="p-10 sm:p-12 text-center space-y-3">
      <div className="w-12 h-12 rounded-full bg-light-surface-container text-turquoise flex items-center justify-center mx-auto">
        <MaterialIcon name={icon} size={24} />
      </div>
      <h3 className="font-title text-title-lg text-light-on-surface">{title}</h3>
      <p className="font-body text-body-md text-light-on-surface-variant max-w-md mx-auto">
        {description}
      </p>
      {action && <div className="pt-1 flex justify-center">{action}</div>}
    </div>
  );
}
