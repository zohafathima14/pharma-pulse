import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type { SupplierRead, UserRole } from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { SuppliersPage } from '../SuppliersPage';

const SAMPLE_SUPPLIER: SupplierRead = {
  id: 'sup-1',
  name: 'Apollo Healthcare Distributors',
  contact_person: 'Priya Nair',
  phone: '+91 98201 11223',
  email: 'orders@apollo-dist.example',
  address: 'Mumbai, MH',
  gstin: '27AABCU9603R1ZM',
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

function renderSuppliers(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <SuppliersPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('SuppliersPage CRUD, GSTIN validation, and RBAC', () => {
  it('validates GSTIN and email, creates, edits, and toggles supplier status without supplier_code', async () => {
    const user = userEvent.setup();
    let currentSupplier = { ...SAMPLE_SUPPLIER };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('ADMIN'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('ADMIN'), permissions: ROLE_PERMISSION_FIXTURES.ADMIN },
          200,
        );
      }
      if (url.startsWith('/api/v1/suppliers') && method === 'GET') {
        return jsonResponse({
          items: [currentSupplier],
          total: 1,
          page: 1,
          page_size: 10,
          total_pages: 1,
        });
      }
      if (url === '/api/v1/suppliers' && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(body).not.toHaveProperty('supplier_code');
        expect(body.gstin).toBe('27AABCU9603R1ZM');
        return jsonResponse({ ...SAMPLE_SUPPLIER, id: 'sup-2', ...body }, 201);
      }
      if (url === `/api/v1/suppliers/${currentSupplier.id}` && method === 'PATCH') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        currentSupplier = { ...currentSupplier, ...body };
        return jsonResponse(currentSupplier, 200);
      }
      if (url === `/api/v1/suppliers/${currentSupplier.id}/status` && method === 'PATCH') {
        const body = JSON.parse(String(init?.body)) as { is_active: boolean; reason: string | null };
        currentSupplier = { ...currentSupplier, is_active: body.is_active };
        return jsonResponse(currentSupplier, 200);
      }
      return jsonResponse({}, 404);
    });

    renderSuppliers('ADMIN');

    await waitFor(() => {
      expect(screen.getByText('Apollo Healthcare Distributors')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'Add Supplier' }));
    const createDialog = screen.getByRole('dialog');
    expect(within(createDialog).queryByLabelText(/supplier code/i)).not.toBeInTheDocument();

    await user.type(within(createDialog).getByLabelText(/supplier name/i), 'MedPlus Pharma');
    await user.type(within(createDialog).getByLabelText(/gstin/i), 'BADGSTIN');
    await user.type(within(createDialog).getByLabelText(/email/i), 'invalid-email');
    await user.click(within(createDialog).getByRole('button', { name: 'Save Supplier' }));

    expect(
      within(createDialog).getByText(
        'Invalid GSTIN format (expected 15-character alphanumeric GSTIN).',
      ),
    ).toBeInTheDocument();
    expect(within(createDialog).getByText('Invalid email address format.')).toBeInTheDocument();

    await user.clear(within(createDialog).getByLabelText(/gstin/i));
    await user.type(within(createDialog).getByLabelText(/gstin/i), '27aabcu9603r1zm');
    await user.clear(within(createDialog).getByLabelText(/email/i));
    await user.type(within(createDialog).getByLabelText(/email/i), 'orders@medplus.example');
    await user.click(within(createDialog).getByRole('button', { name: 'Save Supplier' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'Edit' }));
    const editDialog = screen.getByRole('dialog');
    await user.clear(within(editDialog).getByLabelText(/supplier name/i));
    await user.type(
      within(editDialog).getByLabelText(/supplier name/i),
      'Apollo Healthcare Updated',
    );
    await user.click(within(editDialog).getByRole('button', { name: 'Save Changes' }));
    await waitFor(() => {
      expect(screen.getByText('Apollo Healthcare Updated')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: 'Deactivate' }));
    const statusDialog = screen.getByRole('dialog');
    await user.click(within(statusDialog).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Activate' })).toBeInTheDocument();
    });
  });

  it('keeps Suppliers read-only for STAFF and AUDITOR', async () => {
    for (const role of ['STAFF', 'AUDITOR'] as const) {
      vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
        const url = String(input);
        if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse(role), 200);
        if (url === '/api/v1/auth/me') {
          return jsonResponse(
            { user: makeUser(role), permissions: ROLE_PERMISSION_FIXTURES[role] },
            200,
          );
        }
        if (url.startsWith('/api/v1/suppliers')) {
          return jsonResponse({
            items: [SAMPLE_SUPPLIER],
            total: 1,
            page: 1,
            page_size: 10,
            total_pages: 1,
          });
        }
        return jsonResponse({}, 404);
      });

      const { unmount } = renderSuppliers(role);
      await waitFor(() => {
        expect(screen.getByText('Apollo Healthcare Distributors')).toBeInTheDocument();
      });

      expect(screen.queryByRole('button', { name: 'Add Supplier' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Deactivate' })).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'View' })).toBeInTheDocument();
      unmount();
    }
  });
});
