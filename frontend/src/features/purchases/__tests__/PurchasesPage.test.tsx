import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  MedicineRead,
  PurchaseCreate,
  PurchaseRead,
  SupplierRead,
  UserRole,
} from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { PurchasesPage } from '../PurchasesPage';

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
  barcode: null,
  reorder_level: '50.000',
  target_stock: '200.000',
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const SAMPLE_SUPPLIER: SupplierRead = {
  id: 'sup-1',
  name: 'Apex Pharma Distributors',
  contact_person: 'Rohan Mehta',
  phone: '9876543210',
  email: 'orders@apexpharma.in',
  address: 'Mumbai',
  gstin: '27AAAAA0000A1Z5',
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const BASE_DRAFT: PurchaseRead = {
  id: 'pur-1',
  purchase_reference: 'PO-2026-0101',
  supplier_id: 'sup-1',
  supplier_snapshot: { name: 'Apex Pharma Distributors' },
  purchase_date: '2026-12-14',
  invoice_reference: 'INV-9001',
  invoice_date: null,
  status: 'DRAFT',
  subtotal: '4500.00',
  tax_amount: '225.00',
  discount_type: 'NONE',
  discount_value: '0.0000',
  discount_amount: '0.00',
  total_amount: '4725.00',
  notes: null,
  created_by: 'user-manager',
  received_by: null,
  cancelled_by: null,
  cancel_reason: null,
  created_at: '2026-12-14T09:00:00Z',
  updated_at: '2026-12-14T09:00:00Z',
  posted_at: null,
  received_at: null,
  cancelled_at: null,
  lines: [
    {
      id: 'pline-1',
      purchase_id: 'pur-1',
      medicine_id: 'med-1',
      batch_id: null,
      batch_number: 'LOT-AMX-01',
      manufacturing_date: null,
      expiry_date: '2027-06-30',
      ordered_quantity: '100.000',
      received_quantity: '100.000',
      unit_cost: '45.00',
      gst_rate: '5.00',
      tax_amount: '225.00',
      discount_type: 'NONE',
      discount_value: '0.0000',
      discount_amount: '0.00',
      line_total: '4725.00',
      created_at: '2026-12-14T09:00:00Z',
    },
  ],
};

function renderPurchases(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <PurchasesPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('PurchasesPage draft creation, receiving workflow, and RBAC', () => {
  it('creates a purchase draft and receives stock atomically with Idempotency-Key', async () => {
    const user = userEvent.setup();
    let purchasesList: PurchaseRead[] = [];
    let receiveKey: string | null = null;
    let createPayload: PurchaseCreate | null = null;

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
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MED], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/suppliers')) {
        return jsonResponse(
          { items: [SAMPLE_SUPPLIER], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url === '/api/v1/purchases' && method === 'POST') {
        createPayload = JSON.parse(String(init?.body ?? '{}')) as PurchaseCreate;
        const created: PurchaseRead = {
          ...BASE_DRAFT,
          purchase_reference: createPayload.purchase_reference,
          invoice_reference: createPayload.invoice_reference,
          lines: [
            {
              ...BASE_DRAFT.lines[0],
              batch_number: createPayload.lines[0].batch_number,
              expiry_date: createPayload.lines[0].expiry_date,
            },
          ],
        };
        purchasesList = [created];
        return jsonResponse(created, 201);
      }
      if (url === '/api/v1/purchases/pur-1/receive' && method === 'POST') {
        receiveKey = new Headers(init?.headers).get('Idempotency-Key');
        const received: PurchaseRead = {
          ...purchasesList[0],
          status: 'RECEIVED',
          received_at: '2026-12-14T11:00:00Z',
        };
        purchasesList = [received];
        return jsonResponse(received, 200);
      }
      if (url.startsWith('/api/v1/purchases') && method === 'GET') {
        const parsed = new URL(url, 'http://localhost');
        const statusParam = parsed.searchParams.get('status');
        const filtered = statusParam
          ? purchasesList.filter((p) => p.status === statusParam)
          : purchasesList;
        return jsonResponse(
          {
            items: filtered,
            total: filtered.length,
            page: 1,
            page_size: 10,
            total_pages: filtered.length ? 1 : 0,
          },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderPurchases('MANAGER');

    expect(await screen.findByText('No purchases recorded yet')).toBeInTheDocument();

    // Open New Purchase modal
    await user.click(screen.getByRole('button', { name: 'New Purchase' }));
    const modal = await screen.findByRole('dialog');

    await user.type(within(modal).getByLabelText(/Supplier Invoice Ref/i), 'INV-F6-100');
    await user.type(within(modal).getByLabelText(/Batch #/i), 'LOT-F6-01');
    await user.type(within(modal).getByLabelText(/Expiry Date/i), '2027-06-30');
    await user.type(within(modal).getByLabelText(/^Quantity/i), '100');
    await user.type(within(modal).getByLabelText(/Unit Cost/i), '45.00');

    await user.click(within(modal).getByRole('button', { name: 'Save Purchase Draft' }));

    await waitFor(() => {
      expect(createPayload).not.toBeNull();
    });
    expect(createPayload!.invoice_reference).toBe('INV-F6-100');
    expect(createPayload!.lines[0].batch_number).toBe('LOT-F6-01');

    // Detail drawer opens automatically for saved draft -> Receive Stock
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Draft')).toBeInTheDocument();
    expect(within(drawer).getAllByText('₹4,725.00').length).toBeGreaterThanOrEqual(2);

    await user.click(within(drawer).getByRole('button', { name: 'Receive Stock' }));
    await user.click(within(drawer).getByRole('button', { name: 'Confirm Receive' }));

    await waitFor(() => {
      expect(receiveKey).toBeTruthy();
    });
    expect(await within(drawer).findByText('Received')).toBeInTheDocument();
    // Ensure no unsupported reverse action is shown on received purchases
    expect(within(drawer).queryByRole('button', { name: /Reverse/i })).not.toBeInTheDocument();
  });

  it('redacts purchase costs and hides create/edit/receive buttons for STAFF', async () => {
    const user = userEvent.setup();
    const publicPurchase: PurchaseRead = {
      id: BASE_DRAFT.id,
      purchase_reference: BASE_DRAFT.purchase_reference,
      supplier_id: BASE_DRAFT.supplier_id,
      supplier_snapshot: BASE_DRAFT.supplier_snapshot,
      purchase_date: BASE_DRAFT.purchase_date,
      invoice_reference: BASE_DRAFT.invoice_reference,
      invoice_date: null,
      status: 'DRAFT',
      notes: null,
      created_by: BASE_DRAFT.created_by,
      received_by: null,
      cancelled_by: null,
      cancel_reason: null,
      created_at: BASE_DRAFT.created_at,
      updated_at: BASE_DRAFT.updated_at,
      posted_at: null,
      received_at: null,
      cancelled_at: null,
      lines: [
        {
          id: 'pline-1',
          purchase_id: 'pur-1',
          medicine_id: 'med-1',
          batch_id: null,
          batch_number: 'LOT-AMX-01',
          manufacturing_date: null,
          expiry_date: '2027-06-30',
          ordered_quantity: '100.000',
          received_quantity: '100.000',
          created_at: '2026-12-14T09:00:00Z',
        },
      ],
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('STAFF'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('STAFF'), permissions: ROLE_PERMISSION_FIXTURES.STAFF },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MED], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/suppliers')) {
        return jsonResponse(
          { items: [SAMPLE_SUPPLIER], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/purchases')) {
        return jsonResponse(
          { items: [publicPurchase], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderPurchases('STAFF');

    expect(await screen.findByText('PO-2026-0101')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New Purchase' })).not.toBeInTheDocument();
    expect(screen.queryByText('₹4,725.00')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'View' }));
    const drawer = await screen.findByRole('dialog');
    expect(
      within(drawer).getByText('Purchase costs and financial totals are restricted for your role.'),
    ).toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Receive Stock' })).not.toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Edit Draft' })).not.toBeInTheDocument();
  });
});
