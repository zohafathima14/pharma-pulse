import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthContext';
import { PERMISSIONS } from '../../auth/permissions';
import { RoleGuard } from '../../auth/RoleGuard';
import { ChangePasswordModal } from '../../features/auth/ChangePasswordModal';
import { MaterialIcon } from '../ui/MaterialIcon';
import { StatusBadge } from '../ui/StatusBadge';
import { useToast } from '../ui/ToastProvider';

export interface TopbarProps {
  onOpenMobileSidebar: () => void;
  onGlobalSearch?: (query: string) => void;
}

export function Topbar({ onOpenMobileSidebar, onGlobalSearch }: TopbarProps) {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [searchTerm, setSearchTerm] = useState('');
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const notifRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      const target = event.target as Node;
      if (notifRef.current && !notifRef.current.contains(target)) {
        setNotifOpen(false);
      }
      if (profileRef.current && !profileRef.current.contains(target)) {
        setProfileOpen(false);
      }
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setNotifOpen(false);
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    window.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      window.removeEventListener('keydown', handleEscape);
    };
  }, []);

  const handleSearchSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (onGlobalSearch) {
      onGlobalSearch(searchTerm.trim());
    }
  };

  const handleLogout = async () => {
    if (isLoggingOut) return;
    setIsLoggingOut(true);
    setProfileOpen(false);
    try {
      await logout();
      showToast({
        title: 'Signed Out',
        description: 'Your session has been revoked.',
        variant: 'info',
      });
      navigate('/login', { replace: true });
    } finally {
      setIsLoggingOut(false);
    }
  };

  const displayName = user?.full_name ?? 'Operator';
  const username = user?.username ?? '';
  const roleLabel = user?.role ?? 'UNKNOWN';

  const initials = displayName
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('');

  return (
    <>
      <header className="sticky top-0 z-20 h-16 bg-light-surface-container-lowest border-b border-light-outline-variant px-4 sm:px-6 flex items-center justify-between gap-3 sm:gap-4 shrink-0">
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <button
            type="button"
            onClick={onOpenMobileSidebar}
            aria-label="Open navigation menu"
            className="lg:hidden w-9 h-9 rounded-md border border-light-outline-variant flex items-center justify-center text-light-on-surface hover:bg-light-surface-container-low shrink-0"
          >
            <MaterialIcon name="menu" size={20} />
          </button>

          <form
            role="search"
            onSubmit={handleSearchSubmit}
            className="relative flex items-center w-full max-w-md min-w-0"
          >
            <MaterialIcon
              name="search"
              size={18}
              className="text-turquoise absolute left-3.5 pointer-events-none"
            />
            <input
              type="search"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              aria-label="Search medicines by name or generic name"
              placeholder="Search medicines by name or generic name..."
              className="w-full pl-10 pr-4 py-2 rounded-md bg-light-surface-container-low border border-light-outline-variant text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:bg-light-surface-container-lowest focus:border-turquoise focus:ring-1 focus:ring-turquoise outline-none"
            />
          </form>
        </div>

        <div className="flex items-center gap-2.5 sm:gap-3 shrink-0">
          <RoleGuard allOf={[PERMISSIONS.ALERTS_READ]}>
            <div ref={notifRef} className="relative">
              <button
                type="button"
                aria-label="Notifications"
                aria-expanded={notifOpen}
                aria-controls="topbar-notifications-popover"
                onClick={() => {
                  setNotifOpen((prev) => !prev);
                  setProfileOpen(false);
                }}
                className="relative w-10 h-10 rounded-full bg-light-surface-container-low border border-light-outline-variant flex items-center justify-center text-light-on-surface hover:bg-teal-tint hover:text-on-teal-tint transition-colors duration-state-change"
              >
                <MaterialIcon name="notifications" size={20} />
              </button>

              {notifOpen && (
                <div
                  id="topbar-notifications-popover"
                  className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-2rem)] bg-light-surface-container-lowest border border-light-outline-variant rounded-lg shadow-lg p-4 z-30 space-y-3"
                >
                  <div className="flex items-center justify-between pb-2.5 border-b border-light-outline-variant">
                    <span className="font-title text-title-md text-light-on-surface">
                      Expiry &amp; Stock Alerts
                    </span>
                    <span className="font-label text-label-sm text-light-on-surface-variant">
                      Quick Links
                    </span>
                  </div>
                  <p className="font-body text-body-sm text-light-on-surface-variant">
                    Open live backend queues for expiring batches and below-reorder medicines.
                  </p>
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        setNotifOpen(false);
                        navigate('/expiry');
                      }}
                      className="flex-1 px-3 py-1.5 rounded-md bg-teal-tint text-on-teal-tint font-label text-label-sm hover:bg-light-secondary-container transition-colors duration-state-change"
                    >
                      Expiry Queue
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setNotifOpen(false);
                        navigate('/low-stock');
                      }}
                      className="flex-1 px-3 py-1.5 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface font-label text-label-sm hover:bg-light-surface-container-low transition-colors duration-state-change"
                    >
                      Low Stock
                    </button>
                  </div>
                </div>
              )}
            </div>
          </RoleGuard>

          <div className="h-6 w-px bg-light-outline-variant hidden sm:block" />

          <div ref={profileRef} className="relative">
            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={profileOpen}
              aria-controls="topbar-profile-menu"
              onClick={() => {
                setProfileOpen((prev) => !prev);
                setNotifOpen(false);
              }}
              className="flex items-center gap-2.5 p-1 pr-2.5 rounded-full hover:bg-light-surface-container-low transition-colors duration-state-change"
            >
              <div className="w-9 h-9 rounded-full bg-teal-tint text-on-teal-tint border border-light-outline-variant flex items-center justify-center font-label text-label-md shrink-0">
                {initials || 'PP'}
              </div>
              <div className="hidden sm:block text-left">
                <span className="font-title text-title-md text-light-on-surface block leading-tight">
                  {displayName}
                </span>
                <span className="font-body text-body-sm text-light-on-surface-variant block leading-tight">
                  {roleLabel}
                </span>
              </div>
              <MaterialIcon
                name="expand_more"
                size={18}
                className="text-light-on-surface-variant hidden sm:inline-block"
              />
            </button>

            {profileOpen && (
              <div
                id="topbar-profile-menu"
                role="menu"
                className="absolute right-0 mt-2 w-64 py-2 bg-light-surface-container-lowest border border-light-outline-variant rounded-md shadow-lg z-30"
              >
                <div className="px-3.5 py-2 border-b border-light-outline-variant space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-title text-title-md text-light-on-surface truncate">
                      {displayName}
                    </span>
                    <StatusBadge tone="teal">{roleLabel}</StatusBadge>
                  </div>
                  {username && (
                    <p className="font-mono text-mono-md text-light-on-surface-variant truncate">
                      @{username}
                    </p>
                  )}
                </div>

                <div className="py-1">
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      setPasswordModalOpen(true);
                    }}
                    className="w-full flex items-center gap-2.5 px-3.5 py-2 text-left text-light-on-surface hover:bg-teal-tint transition-colors duration-state-change"
                  >
                    <MaterialIcon name="key" size={18} className="text-turquoise" />
                    <span className="font-body text-body-md">Change Password</span>
                  </button>

                  <RoleGuard allOf={[PERMISSIONS.SETTINGS_MANAGE]}>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        navigate('/settings');
                      }}
                      className="w-full flex items-center gap-2.5 px-3.5 py-2 text-left text-light-on-surface hover:bg-teal-tint transition-colors duration-state-change"
                    >
                      <MaterialIcon name="tune" size={18} className="text-turquoise" />
                      <span className="font-body text-body-md">Dispensary Settings</span>
                    </button>
                  </RoleGuard>
                </div>

                <div className="my-1 border-t border-light-outline-variant" />

                <button
                  type="button"
                  role="menuitem"
                  disabled={isLoggingOut}
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3.5 py-2 text-left text-error hover:bg-error-container transition-colors duration-state-change disabled:opacity-50"
                >
                  <MaterialIcon name="logout" size={18} />
                  <span className="font-body text-body-md">
                    {isLoggingOut ? 'Signing Out...' : 'Sign Out'}
                  </span>
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <ChangePasswordModal
        open={passwordModalOpen}
        onClose={() => setPasswordModalOpen(false)}
      />
    </>
  );
}
