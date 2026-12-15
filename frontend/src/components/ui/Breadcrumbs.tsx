import { Fragment } from 'react';
import { Link } from 'react-router-dom';
import { MaterialIcon } from './MaterialIcon';

export interface BreadcrumbItem {
  label: string;
  to?: string;
  icon?: string;
}

export interface BreadcrumbsProps {
  items: BreadcrumbItem[];
}

export function Breadcrumbs({ items }: BreadcrumbsProps) {
  if (items.length === 0) {
    return null;
  }

  return (
    <nav aria-label="Breadcrumb" className="flex items-center flex-wrap gap-1.5 text-light-on-surface-variant">
      {items.map((item, idx) => {
        const isLast = idx === items.length - 1;
        return (
          <Fragment key={`${item.label}-${idx}`}>
            {idx > 0 && <MaterialIcon name="chevron_right" size={16} />}
            {item.to && !isLast ? (
              <Link
                to={item.to}
                className="inline-flex items-center gap-1 font-body text-body-sm hover:text-turquoise transition-colors duration-state-change"
              >
                {item.icon && <MaterialIcon name={item.icon} size={16} />}
                <span>{item.label}</span>
              </Link>
            ) : (
              <span
                aria-current={isLast ? 'page' : undefined}
                className={`inline-flex items-center gap-1 ${
                  isLast ? 'font-label text-label-sm text-light-on-surface' : 'font-body text-body-sm'
                }`}
              >
                {item.icon && <MaterialIcon name={item.icon} size={16} />}
                <span>{item.label}</span>
              </span>
            )}
          </Fragment>
        );
      })}
    </nav>
  );
}
