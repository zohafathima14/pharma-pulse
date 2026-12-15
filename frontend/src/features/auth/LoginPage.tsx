import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import { useAuth } from '../../auth/AuthContext';
import { FormField, inputBaseClasses, inputErrorClasses, MaterialIcon } from '../../components/ui';

interface LocationState {
  from?: {
    pathname?: string;
    search?: string;
  };
}

export function LoginPage() {
  const { isAuthenticated, isInitializing, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const locationState = (location.state as LocationState | null) ?? null;

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ username?: string; password?: string }>({});
  const [serverError, setServerError] = useState<{ message: string; requestId?: string } | null>(
    null,
  );

  const rawFrom = locationState?.from;
  const isSafeRedirect =
    Boolean(rawFrom?.pathname) &&
    rawFrom?.pathname !== '/login' &&
    rawFrom?.pathname !== '/403';
  const redirectTarget = isSafeRedirect
    ? `${rawFrom!.pathname}${rawFrom?.search ?? ''}`
    : '/dashboard';

  if (!isInitializing && isAuthenticated) {
    return <Navigate to={redirectTarget} replace />;
  }

  const validateClientInput = (): { username?: string; password?: string } => {
    const next: { username?: string; password?: string } = {};
    const cleaned = username.trim();
    if (!cleaned) {
      next.username = 'Username is required.';
    } else if (cleaned.length > 64) {
      next.username = 'Username must be at most 64 characters.';
    }
    if (!password) {
      next.password = 'Password is required.';
    } else if (password.length > 128) {
      next.password = 'Password must be at most 128 characters.';
    }
    return next;
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setServerError(null);
    const clientErrors = validateClientInput();
    setFieldErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) {
      return;
    }

    setIsSubmitting(true);
    try {
      await login({
        username: username.trim().toLowerCase(),
        password,
      });
      navigate(redirectTarget, { replace: true });
    } catch (error) {
      if (isApiError(error)) {
        const mappedFields = extractFieldErrorMap(error);
        setFieldErrors({
          username: mappedFields.username,
          password: mappedFields.password,
        });
        setServerError({
          message: error.message,
          requestId: error.requestId,
        });
      } else {
        setServerError({
          message: 'Unable to reach PharmaPulse authentication service.',
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-light-surface text-light-on-surface flex flex-col justify-center items-center px-4 py-10">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-md bg-light-primary text-light-on-primary flex items-center justify-center mx-auto shadow-card">
            <MaterialIcon name="local_pharmacy" size={26} />
          </div>
          <h1 className="font-headline text-headline-lg text-light-on-surface">PharmaPulse</h1>
          <p className="font-body text-body-md text-light-on-surface-variant">
            Pharmacy Stock &amp; Expiry Monitor · Sign in to your dispensary workspace
          </p>
        </div>

        <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-lg p-6 sm:p-7 shadow-card space-y-5">
          {serverError && (
            <div
              role="alert"
              className="flex items-start gap-2.5 p-3.5 rounded-md bg-error-container text-on-error-container border border-error/20"
            >
              <MaterialIcon name="error" size={18} className="mt-0.5" />
              <div className="min-w-0 space-y-0.5">
                <p className="font-label text-label-md">{serverError.message}</p>
                {serverError.requestId && serverError.requestId !== 'unknown' && (
                  <p className="font-mono text-mono-md opacity-80">
                    Ref: {serverError.requestId}
                  </p>
                )}
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <FormField
              id="login-username"
              label="Username"
              required
              error={fieldErrors.username}
              hint="Case-insensitive operator username."
            >
              <input
                id="login-username"
                name="username"
                type="text"
                autoComplete="username"
                disabled={isSubmitting}
                value={username}
                onChange={(e) => {
                  setUsername(e.target.value);
                  if (fieldErrors.username) {
                    setFieldErrors((prev) => ({ ...prev, username: undefined }));
                  }
                }}
                placeholder="e.g., pharmacist.admin"
                aria-invalid={Boolean(fieldErrors.username)}
                className={fieldErrors.username ? inputErrorClasses : inputBaseClasses}
              />
            </FormField>

            <FormField id="login-password" label="Password" required error={fieldErrors.password}>
              <div className="relative">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  disabled={isSubmitting}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (fieldErrors.password) {
                      setFieldErrors((prev) => ({ ...prev, password: undefined }));
                    }
                  }}
                  placeholder="Enter your password"
                  aria-invalid={Boolean(fieldErrors.password)}
                  className={`${fieldErrors.password ? inputErrorClasses : inputBaseClasses} pr-10`}
                />
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded text-light-on-surface-variant hover:text-light-primary transition-colors duration-state-change disabled:opacity-50"
                >
                  <MaterialIcon name={showPassword ? 'visibility_off' : 'visibility'} size={18} />
                </button>
              </div>
            </FormField>

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg transition-colors duration-state-change shadow-sm disabled:opacity-60 disabled:cursor-not-allowed"
            >
              <MaterialIcon
                name={isSubmitting ? 'progress_activity' : 'login'}
                size={18}
                className={isSubmitting ? 'animate-spin' : ''}
              />
              <span>{isSubmitting ? 'Signing In...' : 'Sign In'}</span>
            </button>
          </form>
        </section>

        <p className="text-center font-body text-body-sm text-light-on-surface-variant">
          Deterministic FEFO stock allocation · Immutable stock &amp; audit ledgers
        </p>
      </div>
    </div>
  );
}
