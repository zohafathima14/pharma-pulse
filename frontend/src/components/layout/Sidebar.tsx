import { NavLink } from 'react-router-dom';
import { useAuth } from '../../auth/AuthContext';
import { MaterialIcon } from '../ui/MaterialIcon';
import { SIDEBAR_NAV_ITEMS, type NavItem } from './navigation';

export interface SidebarProps {
  collapsed: boolean;
  mobileOpen: boolean;
  onToggleCollapse: () => void;
  onCloseMobile: () => void;
  dispensaryName?: string;
  expiryBadgeCount?: number;
  lowStockBadgeCount?: number;
}

export function Sidebar({
  collapsed,
  mobileOpen,
  onToggleCollapse,
  onCloseMobile,
  dispensaryName = 'PharmaPulse Dispensary',
  expiryBadgeCount,
  lowStockBadgeCount,
}: SidebarProps) {
  const { hasAllPermissions, hasAnyPermission } = useAuth();

  const canSeeItem = (item: NavItem): boolean => {
    const passesAll =
      !item.requiredAll || item.requiredAll.length === 0 || hasAllPermissions(item.requiredAll);
    const passesAny =
      !item.requiredAny || item.requiredAny.length === 0 || hasAnyPermission(item.requiredAny);
    return passesAll && passesAny;
  };

  const operationalItems = SIDEBAR_NAV_ITEMS.filter(
    (item) => item.section === 'operations' && canSeeItem(item),
  );
  const adminItems = SIDEBAR_NAV_ITEMS.filter(
    (item) => item.section === 'admin' && canSeeItem(item),
  );

  const getBadgeValue = (item: NavItem): number | undefined => {
    if (item.badgeKey === 'expiry') return expiryBadgeCount;
    if (item.badgeKey === 'lowStock') return lowStockBadgeCount;
    return undefined;
  };

  const renderNavLink = (item: NavItem) => {
    const badgeCount = getBadgeValue(item);
    return (
      <NavLink
        key={item.id}
        to={item.to}
        onClick={onCloseMobile}
        title={collapsed ? item.label : undefined}
        className={({ isActive }) =>
          `flex items-center ${
            collapsed ? 'lg:justify-center' : 'justify-between'
          } gap-2 px-3 py-2.5 rounded-md transition-colors duration-state-change ${
            isActive
              ? 'bg-light-primary text-light-on-primary'
              : 'text-light-on-surface-variant hover:bg-teal-tint hover:text-on-teal-tint'
          }`
        }
      >
        {({ isActive }) => (
          <>
            <span className="flex items-center gap-3 min-w-0">
              <MaterialIcon
                name={item.icon}
                size={20}
                className={isActive ? 'text-light-on-primary' : 'text-turquoise'}
              />
              <span
                className={`${collapsed ? 'lg:hidden' : ''} ${
                  isActive ? 'font-label text-label-lg' : 'font-body text-body-md'
                } truncate`}
              >
                {item.label}
              </span>
            </span>

            {!collapsed && badgeCount !== undefined && badgeCount > 0 && (
              <span
                role="status"
                className={`inline-flex items-center justify-center min-w-6 h-6 px-1.5 rounded-full tabular-nums shrink-0 font-label text-label-sm ${
                  item.badgeKey === 'expiry'
                    ? 'bg-error-container text-on-error-container'
                    : 'bg-warning-container text-on-warning-container'
                }`}
              >
                {badgeCount}
              </span>
            )}
          </>
        )}
      </NavLink>
    );
  };

  return (
    <>
      {mobileOpen && (
        <div
          aria-hidden="true"
          onClick={onCloseMobile}
          className="fixed inset-0 bg-light-on-surface/40 z-30 lg:hidden"
        />
      )}

      <aside
        aria-label="Primary Navigation"
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-[260px] ${
          collapsed ? 'lg:w-[76px]' : 'lg:w-[260px]'
        } bg-light-surface-container-lowest border-r border-light-outline-variant flex flex-col justify-between transition-all duration-surface-enter ease-surface-enter ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        } shrink-0`}
      >
        <div className="flex flex-col min-h-0 flex-1">
          <div className="h-16 px-4 flex items-center justify-between border-b border-light-outline-variant shrink-0">
            <NavLink
              to="/dashboard"
              onClick={onCloseMobile}
              className={`flex items-center gap-3 min-w-0 ${collapsed ? 'lg:mx-auto' : ''}`}
            >
              <div className="w-9 h-9 rounded-md bg-light-primary text-light-on-primary flex items-center justify-center shrink-0">
                <MaterialIcon name="local_pharmacy" size={20} />
              </div>
              <div className={`min-w-0 ${collapsed ? 'lg:hidden' : ''}`}>
                <span className="font-headline text-title-lg text-light-on-surface block leading-tight truncate">
                  PharmaPulse
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant block leading-tight truncate">
                  Stock &amp; Expiry
                </span>
              </div>
            </NavLink>

            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="lg:hidden w-8 h-8 rounded-full flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container"
            >
              <MaterialIcon name="close" size={20} />
            </button>
          </div>

          <nav className="p-3 space-y-1 overflow-y-auto flex-1">
            {operationalItems.map(renderNavLink)}
            {adminItems.length > 0 && (
              <>
                <div className="my-2 border-t border-light-outline-variant" />
                {adminItems.map(renderNavLink)}
              </>
            )}
          </nav>
        </div>

        <div className="p-3 border-t border-light-outline-variant space-y-2 shrink-0">
          {!collapsed && (
            <div className="px-3 py-2 rounded-md bg-light-surface-container-low border border-light-outline-variant">
              <span className="font-label text-label-sm text-light-on-surface-variant block">
                Active Dispensary
              </span>
              <span className="font-title text-title-md text-light-on-surface block truncate">
                {dispensaryName}
              </span>
            </div>
          )}

          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            className="hidden lg:flex w-full items-center justify-center gap-2 px-3 py-2 rounded-md text-light-on-surface-variant hover:bg-light-surface-container transition-colors duration-state-change"
          >
            <MaterialIcon
              name={collapsed ? 'dock_to_left' : 'dock_to_right'}
              size={18}
              className="text-turquoise"
            />
            {!collapsed && <span className="font-label text-label-md">Collapse Sidebar</span>}
          </button>
        </div>
      </aside>
    </>
  );
}
