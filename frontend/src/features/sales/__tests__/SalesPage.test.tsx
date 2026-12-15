import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  BatchRead,
  MedicineRead,
  SaleCreate,
  SaleInvoiceRead,
  SalePreviewResponse,
  SaleRead,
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
import { SalesPage } from '../SalesPage';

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

const SAMPLE_BATCH_FEFO: BatchRead = {
  id: 'batch-1',
  medicine_id: 'med-1',
  supplier_id: null,
  batch_number: 'LOT-AMX-EARLY',
  manufacturing_date: '2025-01-01',
  expiry_date: '2027-01-15',
  received_date: '2026-12-01',
  sellable_quantity: '40.000',
  quarantined_quantity: '0.000',
  blocked_quantity: '0.000',
  selling_price: '65.00',
  status: 'ACTIVE',
  block_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const DRAFT_SALE_STAFF: SaleRead = {
  id: 'sale-1',
  sale_reference: 'SAL-2026-001',
  sale_date: '2026-12-14',
  status: 'DRAFT',
  customer_name: 'Aarav Sharma',
  customer_phone: '9876543210',
  customer_reference: null,
  gross_sales: '650.00',
  subtotal: '650.00',
  revenue_excl_tax: '650.00',
  tax_amount: '32.50',
  discount_type: 'NONE',
  discount_value: '0.0000',
  discount_amount: '0.00',
  grand_total: '682.50',
  notes: null,
  created_by: 'user-staff',
  posted_by: null,
  cancelled_by: null,
  reversed_by: null,
  cancel_reason: null,
  reversal_reason: null,
  created_at: '2026-12-14T10:00:00Z',
  updated_at: '2026-12-14T10:00:00Z',
  posted_at: null,
  cancelled_at: null,
  reversed_at: null,
  lines: [
    {
      id: 'sline-1',
      sale_id: 'sale-1',
      medicine_id: 'med-1',
      requested_quantity: '10.000',
      unit_price: '65.00',
      gst_rate: '5.00',
      tax_mode: 'EXCLUSIVE',
      is_tax_explicit: false,
      tax_amount: '32.50',
      discount_type: 'NONE',
      discount_value: '0.0000',
      discount_amount: '0.00',
      line_total: '682.50',
      override_batch_id: null,
      override_reason: null,
      created_at: '2026-12-14T10:00:00Z',
      allocations: [],
    },
  ],
};

const PREVIEW_STAFF: SalePreviewResponse = {
  sale_id: 'sale-1',
  sale_reference: 'SAL-2026-001',
  business_date: '2026-12-14',
  gross_sales: '650.00',
  revenue_excl_tax: '650.00',
  tax_amount: '32.50',
  discount_amount: '0.00',
  grand_total: '682.50',
  lines: [
    {
      sale_line_id: 'sline-1',
      medicine_id: 'med-1',
      requested_quantity: '10.000',
      allocations: [
        {
          batch_id: 'batch-1',
          batch_number: 'LOT-AMX-EARLY',
          expiry_date: '2027-01-15',
          allocated_quantity: '10.000',
          fefo_overridden: false,
          override_reason: null,
        },
      ],
    },
  ],
};

const POSTED_SALE_STAFF: SaleRead = {
  ...DRAFT_SALE_STAFF,
  status: 'POSTED',
  posted_by: 'user-staff',
  posted_at: '2026-12-14T10:05:00Z',
  lines: [
    {
      ...DRAFT_SALE_STAFF.lines[0],
      allocations: [
        {
          id: 'alloc-1',
          sale_line_id: 'sline-1',
          batch_id: 'batch-1',
          allocated_quantity: '10.000',
          fefo_overridden: false,
          override_reason: null,
          created_at: '2026-12-14T10:05:00Z',
        },
      ],
    },
  ],
};

const INVOICE_STAFF: SaleInvoiceRead = {
  sale_id: 'sale-1',
  sale_reference: 'SAL-2026-001',
  sale_date: '2026-12-14',
  status: 'POSTED',
  pharmacy_name: 'PharmaPulse Demo Pharmacy',
  customer_name: 'Aarav Sharma',
  customer_phone: '9876543210',
  customer_reference: null,
  gross_sales: '650.00',
  subtotal: '650.00',
  revenue_excl_tax: '650.00',
  tax_amount: '32.50',
  discount_amount: '0.00',
  grand_total: '682.50',
  posted_at: '2026-12-14T10:05:00Z',
  lines: [
    {
      sale_line_id: 'sline-1',
      medicine_id: 'med-1',
      medicine_code: 'MED-0104',
      medicine_name: 'Amoxicillin 500mg',
      unit_of_measurement: 'Capsules',
      quantity: '10.000',
      unit_price: '65.00',
      gst_rate: '5.00',
      tax_mode: 'EXCLUSIVE',
      tax_amount: '32.50',
      discount_amount: '0.00',
      line_total: '682.50',
      batches: ['LOT-AMX-EARLY'],
    },
  ],
};

function renderSales(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <SalesPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('SalesPage FEFO preview, posting, insufficient stock, and RBAC', () => {
  it('creates draft sale, surfaces backend insufficient-stock error on preview, and posts with FEFO allocations while redacting COGS for STAFF', async () => {
    const user = userEvent.setup();
    let salesList: SaleRead[] = [];
    let createdPayload: SaleCreate | null = null;
    let previewAttempt = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? 'GET';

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
      if (url.startsWith('/api/v1/batches')) {
        return jsonResponse(
          { items: [SAMPLE_BATCH_FEFO], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url === '/api/v1/sales' && method === 'POST') {
        createdPayload = JSON.parse(String(init?.body ?? '{}')) as SaleCreate;
        salesList = [DRAFT_SALE_STAFF];
        return jsonResponse(DRAFT_SALE_STAFF, 201);
      }
      if (url === '/api/v1/sales/sale-1/preview' && method === 'POST') {
        previewAttempt += 1;
        if (previewAttempt === 1) {
          return jsonResponse(
            {
              code: 'INSUFFICIENT_STOCK',
              message: 'Insufficient eligible sellable stock for Amoxicillin 500mg.',
              field_errors: [],
              request_id: 'req-short',
            },
            409,
          );
        }
        return jsonResponse(PREVIEW_STAFF, 200);
      }
      if (url === '/api/v1/sales/sale-1/post' && method === 'POST') {
        salesList = [POSTED_SALE_STAFF];
        return jsonResponse(POSTED_SALE_STAFF, 200);
      }
      if (url === '/api/v1/sales/sale-1/invoice' && method === 'GET') {
        return jsonResponse(INVOICE_STAFF, 200);
      }
      if (url.startsWith('/api/v1/sales') && method === 'GET') {
        const parsed = new URL(url, 'http://localhost');
        const statusParam = parsed.searchParams.get('status');
        const filtered = statusParam
          ? salesList.filter((s) => s.status === statusParam)
          : salesList;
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

    renderSales('STAFF');

    expect(await screen.findByText('No sales recorded yet')).toBeInTheDocument();

    // Open New Sale modal
    await user.click(screen.getByRole('button', { name: 'New Sale' }));
    const modal = await screen.findByRole('dialog');

    await user.type(within(modal).getByLabelText(/Customer Name/i), 'Aarav Sharma');
    await user.type(within(modal).getByLabelText(/^Quantity/i), '999');
    await user.type(within(modal).getByLabelText(/Unit Price/i), '65.00');
    await user.click(within(modal).getByRole('button', { name: 'Save & Preview FEFO' }));

    await waitFor(() => {
      expect(createdPayload).not.toBeNull();
    });
    expect(createdPayload!.items[0].requested_quantity).toBe('999');

    // Drawer opens with backend insufficient-stock alert
    const drawer = await screen.findByRole('dialog');
    expect(
      within(drawer).getByText('Insufficient eligible sellable stock for Amoxicillin 500mg.'),
    ).toBeInTheDocument();
    expect(
      within(drawer).getByText('COGS and gross profit figures are restricted for your role.'),
    ).toBeInTheDocument();

    // Run Preview FEFO again (succeeds) and Post Sale
    await user.click(within(drawer).getByRole('button', { name: 'Preview FEFO' }));
    expect(await within(drawer).findByText('Backend FEFO Allocation Preview')).toBeInTheDocument();
    expect(within(drawer).getByText(/LOT-AMX-EARLY/)).toBeInTheDocument();

    await user.click(within(drawer).getByRole('button', { name: 'Post Sale' }));
    await user.click(within(drawer).getByRole('button', { name: 'Confirm Post Sale' }));

    expect(await within(drawer).findByText('Posted')).toBeInTheDocument();
    expect(await within(drawer).findByText('PharmaPulse Demo Pharmacy')).toBeInTheDocument();
    expect(within(drawer).getByText(/LOT-AMX-EARLY/)).toBeInTheDocument();
    // STAFF cannot reverse posted sales
    expect(within(drawer).queryByRole('button', { name: 'Reverse Sale' })).not.toBeInTheDocument();
  });

  it('keeps AUDITOR read-only while displaying COGS and Gross Profit', async () => {
    const user = userEvent.setup();
    const auditorSale: SaleRead = {
      ...POSTED_SALE_STAFF,
      total_cogs: '450.00',
      gross_profit: '200.00',
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('AUDITOR'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('AUDITOR'), permissions: ROLE_PERMISSION_FIXTURES.AUDITOR },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MED], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/batches')) {
        return jsonResponse(
          { items: [SAMPLE_BATCH_FEFO], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url === '/api/v1/sales/sale-1/invoice') {
        return jsonResponse({ ...INVOICE_STAFF, total_cogs: '450.00', gross_profit: '200.00' }, 200);
      }
      if (url.startsWith('/api/v1/sales')) {
        return jsonResponse(
          { items: [auditorSale], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderSales('AUDITOR');

    expect(await screen.findByText('SAL-2026-001')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'New Sale' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'View' }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('₹450.00')).toBeInTheDocument();
    expect(within(drawer).getByText('₹200.00')).toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Reverse Sale' })).not.toBeInTheDocument();
  });
});
