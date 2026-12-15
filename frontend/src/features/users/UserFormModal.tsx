import { useEffect, useState, type FormEvent } from 'react';
import { usersApi } from '../../api/endpoints/users';
import { extractFieldErrorMap, isApiError } from '../../api/errors';
import type { UserRead, UserRole } from '../../api/types';
import {
  FormField,
  inputBaseClasses,
  inputErrorClasses,
  MaterialIcon,
  Modal,
  useToast,
} from '../../components/ui';

const USER_ROLES: UserRole[] = ['ADMIN', 'MANAGER', 'STAFF', 'AUDITOR'];

export interface UserFormModalProps {
  open: boolean;
  editingUser: UserRead | null;
  onClose: () => void;
  onSaved: (user: UserRead) => void;
}

export function UserFormModal({
  open,
  editingUser,
  onClose,
  onSaved,
}: UserFormModalProps) {
  const { showToast } = useToast();
  const isEdit = Boolean(editingUser);

  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<UserRole>('STAFF');
  const [isActive, setIsActive] = useState(true);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    setFieldErrors({});
    setServerError(null);
    setSubmitting(false);

    if (editingUser) {
      setUsername(editingUser.username);
      setFullName(editingUser.full_name);
      setPassword('');
      setRole(editingUser.role);
      setIsActive(editingUser.is_active);
    } else {
      setUsername('');
      setFullName('');
      setPassword('');
      setRole('STAFF');
      setIsActive(true);
    }
  }, [open, editingUser]);

  function validate(): Record<string, string> {
    const errors: Record<string, string> = {};
    if (!isEdit) {
      if (username.trim().length < 3) {
        errors.username = 'Username must be at least 3 characters.';
      } else if (username.trim().length > 64) {
        errors.username = 'Username cannot exceed 64 characters.';
      }
      if (password.length < 12) {
        errors.password = 'Initial password must be at least 12 characters.';
      }
    }
    if (!fullName.trim()) {
      errors.full_name = 'Full name is required.';
    }
    return errors;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setServerError(null);
    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }
    setFieldErrors({});
    setSubmitting(true);

    try {
      if (editingUser) {
        const updated = await usersApi.update(editingUser.id, {
          full_name: fullName.trim(),
          role,
          is_active: isActive,
        });
        showToast({
          title: `User ${updated.username} updated`,
          variant: 'success',
        });
        onSaved(updated);
        onClose();
      } else {
        const created = await usersApi.create({
          username: username.trim().toLowerCase(),
          full_name: fullName.trim(),
          password,
          role,
          is_active: isActive,
        });
        showToast({
          title: `User ${created.username} created`,
          variant: 'success',
        });
        onSaved(created);
        onClose();
      }
    } catch (err) {
      if (isApiError(err)) {
        const mapped = extractFieldErrorMap(err);
        if (Object.keys(mapped).length > 0) setFieldErrors(mapped);
        setServerError(err.message);
      } else {
        setServerError('Unable to save user account.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!submitting) onClose();
      }}
      title={isEdit ? `Edit User: ${editingUser?.username}` : 'Create Operator Account'}
      subtitle={
        isEdit
          ? 'Update full name, assigned RBAC role, or active status.'
          : 'Create a new staff, manager, auditor, or administrator account.'
      }
      maxWidthClass="max-w-lg"
      footer={
        <>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            className="px-4 py-2 rounded-md border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container font-label text-label-lg"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="user-form"
            disabled={submitting}
            className="px-4 py-2 rounded-md bg-light-primary text-light-on-primary hover:bg-light-primary-container font-label text-label-lg disabled:opacity-50"
          >
            {submitting ? 'Saving...' : isEdit ? 'Save Changes' : 'Create User'}
          </button>
        </>
      }
    >
      {serverError && (
        <div
          role="alert"
          className="mb-4 p-3 rounded-md bg-error-container text-on-error-container font-body text-body-sm flex items-start gap-2"
        >
          <MaterialIcon name="error" size={18} className="shrink-0 mt-0.5" />
          <span>{serverError}</span>
        </div>
      )}

      <form id="user-form" onSubmit={handleSubmit} className="space-y-4">
        <FormField
          id="usr-username"
          label="Username"
          required={!isEdit}
          error={fieldErrors.username}
          hint={isEdit ? 'Usernames cannot be changed after creation.' : 'Lowercase identifier (3–64 characters).'}
        >
          <input
            id="usr-username"
            type="text"
            disabled={isEdit}
            placeholder="e.g., pharmacist.asha"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className={`${fieldErrors.username ? inputErrorClasses : inputBaseClasses} font-mono`}
          />
        </FormField>

        <FormField
          id="usr-fullname"
          label="Full Name"
          required
          error={fieldErrors.full_name}
        >
          <input
            id="usr-fullname"
            type="text"
            placeholder="e.g., Asha Nair"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className={fieldErrors.full_name ? inputErrorClasses : inputBaseClasses}
          />
        </FormField>

        {!isEdit && (
          <FormField
            id="usr-password"
            label="Initial Password"
            required
            error={fieldErrors.password}
            hint="Minimum 12 characters required by backend policy."
          >
            <input
              id="usr-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={fieldErrors.password ? inputErrorClasses : inputBaseClasses}
            />
          </FormField>
        )}

        <FormField id="usr-role" label="RBAC Role" required error={fieldErrors.role}>
          <select
            id="usr-role"
            value={role}
            onChange={(e) => setRole(e.target.value as UserRole)}
            className={fieldErrors.role ? inputErrorClasses : inputBaseClasses}
          >
            {USER_ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </FormField>

        <label className="inline-flex items-center gap-2.5 cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={isActive}
            onChange={(e) => setIsActive(e.target.checked)}
            className="rounded border-light-outline text-light-primary focus:ring-turquoise"
          />
          <span className="font-body text-body-md text-light-on-surface">
            Account active (permitted to sign in)
          </span>
        </label>
      </form>
    </Modal>
  );
}
