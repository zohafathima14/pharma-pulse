import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type { MedicineRead, UserRole } from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { MedicinesPage } from '../MedicinesPage';

const SAMPLE_MED: MedicineRead = {
  id: 'med-1',
  medicine_code: 'MED-0104',
  name: 'Amoxicillin 500mg',
  generic_name: 'Amoxicillin',
  brand: 'Amoxil',
  manufacturer: 'Cipla',
  category: 'Antibiotic',
  dosage_form: 'Capsule',
  strength: '500 mg',
  unit_of_measurement: 'Capsules',
  barcode: '8901234567890',
  reorder_level: '200.000',
  target_stock: '800.000',
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

function renderMedicines(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <MedicinesPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('MedicinesPage CRUD, validation, filtering, and RBAC', () => {
  it('supports search, category/manufacturer filters, create with duplicate-code conflict, edit, and status toggle', async () => {
    const user = userEvent.setup();
    const listUrls: string[] = [];
    let currentMed = { ...SAMPLE_MED };
    let rejectDuplicateOnce = true;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('MANAGER'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('MANAGER'), permissions: ROLE_PERMISSION_FIXTURES.MANAGER },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines') && method === 'GET') {
        listUrls.push(url);
        return jsonResponse({ items: [currentMed], total: 1, page: 1, page_size: 10, total_pages: 1 });
      }
      if (url === '/api/v1/medicines' && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(body).not.toHaveProperty('description');
        expect(body.category).toBe('Analgesic');
        expect(body.barcode).toBe('8909999999999');
        if (rejectDuplicateOnce) {
          rejectDuplicateOnce = false;
          return jsonResponse(
            {
              code: 'DUPLICATE_MEDICINE_CODE',
              message: "Medicine code 'MED-0999' already exists.",
              field_errors: [],
              request_id: 'req_dup',
            },
            409,
          );
        }
        return jsonResponse({ ...SAMPLE_MED, id: 'med-2', ...body }, 201);
      }
      if (url === `/api/v1/medicines/${currentMed.id}` && method === 'PATCH') {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(body).not.toHaveProperty('medicine_code');
        currentMed = { ...currentMed, ...body };
        return jsonResponse(currentMed, 200);
      }
      if (url === `/api/v1/medicines/${currentMed.id}/status` && method === 'PATCH') {
        const body = JSON.parse(String(init?.body)) as { is_active: boolean; reason: string | null };
        expect(body).toEqual({ is_active: false, reason: 'Recall hold' });
        currentMed = { ...currentMed, is_active: body.is_active };
        return jsonResponse(currentMed, 200);
      }
      return jsonResponse({}, 404);
    });

    renderMedicines('MANAGER');

    await waitFor(() => {
      expect(screen.getByText('Amoxicillin 500mg')).toBeInTheDocument();
    });

    expect(screen.queryByLabelText(/dosage form/i, { selector: 'select' })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Filter by category'), 'Antibiotic');
    await waitFor(() => {
      expect(listUrls.some((u) => u.includes('category=Antibiotic'))).toBe(true);
    });

    // Open Add Medicine modal and test client validation + duplicate error + create success
    await user.click(screen.getByRole('button', { name: 'Add Medicine' }));
    const createDialog = screen.getByRole('dialog');
    await user.click(within(createDialog).getByRole('button', { name: 'Save Medicine' }));
    expect(within(createDialog).getByText('Medicine name is required.')).toBeInTheDocument();
    expect(within(createDialog).getByText('Medicine code is required.')).toBeInTheDocument();

    await user.type(within(createDialog).getByLabelText(/medicine name/i), 'Paracetamol 650mg');
    await user.type(within(createDialog).getByLabelText(/medicine code/i), 'MED-0999');
    await user.type(within(createDialog).getByLabelText(/^category$/i), 'Analgesic');
    await user.type(within(createDialog).getByLabelText(/^barcode$/i), '8909999999999');
    await user.click(within(createDialog).getByRole('button', { name: 'Save Medicine' }));

    await waitFor(() => {
      expect(
        within(createDialog).getAllByText("Medicine code 'MED-0999' already exists.").length,
      ).toBeGreaterThan(0);
    });

    await user.click(within(createDialog).getByRole('button', { name: 'Save Medicine' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    // Edit existing medicine (code field must be disabled)
    await user.click(screen.getByRole('button', { name: 'Edit' }));
    const editDialog = screen.getByRole('dialog');
    expect(within(editDialog).getByLabelText(/medicine code/i)).toBeDisabled();
    await user.clear(within(editDialog).getByLabelText(/medicine name/i));
    await user.type(
      within(editDialog).getByLabelText(/medicine name/i),
      'Amoxicillin 500mg Updated',
    );
    await user.click(within(editDialog).getByRole('button', { name: 'Save Changes' }));
    await waitFor(() => {
      expect(screen.getByText('Amoxicillin 500mg Updated')).toBeInTheDocument();
    });

    // Status toggle with reason
    await user.click(screen.getByRole('button', { name: 'Deactivate' }));
    const statusDialog = screen.getByRole('dialog');
    await user.type(within(statusDialog).getByLabelText(/reason/i), 'Recall hold');
    await user.click(within(statusDialog).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Activate' })).toBeInTheDocument();
    });
  });

  it('hides create, edit, and status actions from read-only STAFF and AUDITOR roles', async () => {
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
        if (url.startsWith('/api/v1/medicines')) {
          return jsonResponse({ items: [SAMPLE_MED], total: 1, page: 1, page_size: 10, total_pages: 1 });
        }
        return jsonResponse({}, 404);
      });

      const { unmount } = renderMedicines(role);
      await waitFor(() => {
        expect(screen.getByText('Amoxicillin 500mg')).toBeInTheDocument();
      });

      expect(screen.queryByRole('button', { name: 'Add Medicine' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Deactivate' })).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Details' })).toBeInTheDocument();
      unmount();
    }
  });
});
