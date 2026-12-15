import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  BatchRead,
  MedicineRead,
  PurchaseRead,
  ReturnInspectionCreate,
  ReturnInspectionSummaryRead,
  SaleRead,
  SaleReturnCreate,
  SaleReturnRead,
  StockAdjustmentRead,
  SupplierRead,
  SupplierReturnCreate,
  SupplierReturnRead,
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
import { ReturnsPage } from '../ReturnsPage';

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
  reorder_level: '20.000',
  target_stock: '100.000',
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

const SAMPLE_BATCH: BatchRead = {
  id: 'batch-1',
  medicine_id: 'med-1',
  supplier_id: 'sup-1',
  batch_number: 'LOT-AMX-01',
  manufacturing_date: '2026-01-01',
  expiry_date: '2027-08-30',
  received_date: '2026-12-01',
  sellable_quantity: '80.000',
  quarantined_quantity: '0.000',
  blocked_quantity: '0.000',
  purchase_cost_reference: '40.00',
  selling_price: '65.00',
  status: 'ACTIVE',
  block_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const POSTED_SALE: SaleRead = {
  id: 'sale-1',
  sale_reference: 'SAL-2026-100',
  sale_date: '2026-12-14',
  status: 'POSTED',
  customer_name: 'Riya Patel',
  customer_phone: '9876543210',
  customer_reference: null,
  gross_sales: '1300.00',
  subtotal: '1300.00',
  revenue_excl_tax: '1300.00',
  tax_amount: '65.00',
  discount_type: 'NONE',
  discount_value: '0.0000',
  discount_amount: '0.00',
  grand_total: '1365.00',
  total_cogs: '800.00',
  gross_profit: '500.00',
  notes: null,
  created_by: 'user-manager',
  posted_by: 'user-manager',
  cancelled_by: null,
  reversed_by: null,
  cancel_reason: null,
  reversal_reason: null,
  created_at: '2026-12-14T10:00:00Z',
  updated_at: '2026-12-14T10:00:00Z',
  posted_at: '2026-12-14T10:05:00Z',
  cancelled_at: null,
  reversed_at: null,
  lines: [
    {
      id: 'sline-1',
      sale_id: 'sale-1',
      medicine_id: 'med-1',
      requested_quantity: '20.000',
      unit_price: '65.00',
      gst_rate: '5.00',
      tax_mode: 'EXCLUSIVE',
      is_tax_explicit: false,
      tax_amount: '65.00',
      discount_type: 'NONE',
      discount_value: '0.0000',
      discount_amount: '0.00',
      line_total: '1365.00',
      override_batch_id: null,
      override_reason: null,
      created_at: '2026-12-14T10:00:00Z',
      allocations: [
        {
          id: 'alloc-1',
          sale_line_id: 'sline-1',
          batch_id: 'batch-1',
          allocated_quantity: '20.000',
          unit_cost_reference: '40.00',
          line_cogs: '800.00',
          fefo_overridden: false,
          override_reason: null,
          created_at: '2026-12-14T10:05:00Z',
        },
      ],
    },
  ],
};

const RECEIVED_PURCHASE: PurchaseRead = {
  id: 'pur-1',
  purchase_reference: 'PO-2026-100',
  supplier_id: 'sup-1',
  supplier_snapshot: { name: 'Apex Pharma Distributors' },
  purchase_date: '2026-12-10',
  invoice_reference: 'INV-100',
  invoice_date: null,
  status: 'RECEIVED',
  subtotal: '4000.00',
  tax_amount: '200.00',
  discount_type: 'NONE',
  discount_value: '0.0000',
  discount_amount: '0.00',
  total_amount: '4200.00',
  notes: null,
  created_by: 'user-manager',
  received_by: 'user-manager',
  cancelled_by: null,
  cancel_reason: null,
  created_at: '2026-12-10T09:00:00Z',
  updated_at: '2026-12-10T09:10:00Z',
  posted_at: '2026-12-10T09:10:00Z',
  received_at: '2026-12-10T09:10:00Z',
  cancelled_at: null,
  lines: [
    {
      id: 'pline-1',
      purchase_id: 'pur-1',
      medicine_id: 'med-1',
      batch_id: 'batch-1',
      batch_number: 'LOT-AMX-01',
      manufacturing_date: '2026-01-01',
      expiry_date: '2027-08-30',
      ordered_quantity: '100.000',
      received_quantity: '100.000',
      unit_cost: '40.00',
      gst_rate: '5.00',
      tax_amount: '200.00',
      discount_type: 'NONE',
      discount_value: '0.0000',
      discount_amount: '0.00',
      line_total: '4200.00',
      created_at: '2026-12-10T09:00:00Z',
    },
  ],
};

const QUARANTINED_RETURN: SaleReturnRead = {
  id: 'ret-1',
  return_reference: 'RET-C-001',
  original_sale_id: 'sale-1',
  return_reason: 'Patient returned extra unopened strip',
  approval_status: 'PENDING_INSPECTION',
  return_date: '2026-12-14',
  refund_subtotal: '325.00',
  refund_tax: '16.25',
  refund_total: '341.25',
  total_cogs_reversed: '200.00',
  processed_by: 'user-manager',
  approved_by: null,
  approved_at: null,
  created_at: '2026-12-14T11:00:00Z',
  updated_at: '2026-12-14T11:00:00Z',
  lines: [
    {
      id: 'retline-1',
      sale_return_id: 'ret-1',
      original_sale_line_id: 'sline-1',
      batch_id: 'batch-1',
      returned_quantity: '5.000',
      quarantined_quantity: '5.000',
      approved_quantity: '0.000',
      damaged_quantity: '0.000',
      disposed_quantity: '0.000',
      return_condition: 'SEALED_GOOD',
      inspection_status: 'PENDING_INSPECTION',
      decision_reason: null,
      refund_subtotal: '325.00',
      refund_tax: '16.25',
      refund_total: '341.25',
      cogs_reversed: '200.00',
      created_at: '2026-12-14T11:00:00Z',
      updated_at: '2026-12-14T11:00:00Z',
    },
  ],
};

const SAMPLE_ADJUSTMENT: StockAdjustmentRead = {
  id: 'adj-1',
  adjustment_reference: 'ADJ-2026-01',
  medicine_id: 'med-1',
  batch_id: 'batch-1',
  purchase_line_id: null,
  adjustment_type: 'DAMAGED',
  source_classification: 'DAMAGE_WRITE_OFF',
  inventory_bucket: 'SELLABLE',
  target_bucket: 'QUARANTINED',
  quantity_change: '-2.000',
  quantity: '2.000',
  previous_quantity: '80.000',
  new_quantity: '78.000',
  target_previous_quantity: '0.000',
  target_new_quantity: '2.000',
  unlinked_lot_quantity_delta: '0.000',
  reason: 'Outer foil torn on shelf check',
  reference_note: null,
  performed_by: 'user-manager',
  created_at: '2026-12-14T08:00:00Z',
};

function renderReturns(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <ReturnsPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('ReturnsPage customer returns, quarantine inspection, supplier returns, adjustments, and RBAC', () => {
  it('creates customer return into quarantine, approves inspection, creates supplier return, and shows adjustments', async () => {
    const user = userEvent.setup();
    let saleReturns: SaleReturnRead[] = [];
    let supplierReturns: SupplierReturnRead[] = [];
    let custRetPayload: SaleReturnCreate | null = null;
    let inspectPayload: ReturnInspectionCreate | null = null;
    let supRetPayload: SupplierReturnCreate | null = null;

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
      if (url.startsWith('/api/v1/batches')) {
        return jsonResponse(
          { items: [SAMPLE_BATCH], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/sales/sale-1/returns') && method === 'POST') {
        custRetPayload = JSON.parse(String(init?.body ?? '{}')) as SaleReturnCreate;
        saleReturns = [QUARANTINED_RETURN];
        return jsonResponse(QUARANTINED_RETURN, 201);
      }
      if (url.startsWith('/api/v1/sales/sale-1/returns') && method === 'GET') {
        return jsonResponse(
          {
            items: saleReturns,
            total: saleReturns.length,
            page: 1,
            page_size: 10,
            total_pages: saleReturns.length ? 1 : 0,
          },
          200,
        );
      }
      if (url.startsWith('/api/v1/sales')) {
        return jsonResponse(
          { items: [POSTED_SALE], total: 1, page: 1, page_size: 50, total_pages: 1 },
          200,
        );
      }
      if (url === '/api/v1/returns/ret-1/inspect' && method === 'POST') {
        inspectPayload = JSON.parse(String(init?.body ?? '{}')) as ReturnInspectionCreate;
        const inspected: SaleReturnRead = {
          ...QUARANTINED_RETURN,
          approval_status: 'APPROVED_RESTOCK',
          approved_at: '2026-12-14T11:15:00Z',
          lines: [
            {
              ...QUARANTINED_RETURN.lines[0],
              quarantined_quantity: '0.000',
              approved_quantity: '5.000',
              inspection_status: 'APPROVED_RESTOCK',
              decision_reason: inspectPayload.reason,
            },
          ],
        };
        saleReturns = [inspected];
        const summary: ReturnInspectionSummaryRead = {
          sale_return: inspected,
          inspections: [
            {
              id: 'insp-1',
              sale_return_id: 'ret-1',
              sale_return_line_id: 'retline-1',
              batch_id: 'batch-1',
              classification: 'APPROVED_FOR_RESALE',
              quantity: '5.000',
              reason: inspectPayload.reason,
              inspected_by: 'user-manager',
              inspected_at: '2026-12-14T11:15:00Z',
            },
          ],
        };
        return jsonResponse(summary, 200);
      }
      if (url === '/api/v1/returns/ret-1/inspection' && method === 'GET') {
        return jsonResponse(
          { sale_return: saleReturns[0] ?? QUARANTINED_RETURN, inspections: [] },
          200,
        );
      }
      if (url.startsWith('/api/v1/purchases/pur-1/returns') && method === 'POST') {
        supRetPayload = JSON.parse(String(init?.body ?? '{}')) as SupplierReturnCreate;
        const created: SupplierReturnRead = {
          id: 'sret-1',
          return_reference: supRetPayload.return_reference,
          purchase_id: 'pur-1',
          supplier_id: 'sup-1',
          return_date: '2026-12-14',
          return_reason: supRetPayload.return_reason,
          status: 'POSTED',
          subtotal_amount: '400.00',
          tax_amount: '20.00',
          discount_amount: '0.00',
          total_return_value: '420.00',
          created_by: 'user-manager',
          created_at: '2026-12-14T12:00:00Z',
          lines: [
            {
              id: 'srline-1',
              supplier_return_id: 'sret-1',
              purchase_line_id: 'pline-1',
              medicine_id: 'med-1',
              batch_id: 'batch-1',
              returned_quantity: supRetPayload.lines[0].returned_quantity,
              unit_cost: '40.00',
              tax_amount: '20.00',
              discount_amount: '0.00',
              line_total: '420.00',
              created_at: '2026-12-14T12:00:00Z',
            },
          ],
        };
        supplierReturns = [created];
        return jsonResponse(created, 201);
      }
      if (url.startsWith('/api/v1/purchases/pur-1/returns') && method === 'GET') {
        return jsonResponse(
          {
            items: supplierReturns,
            total: supplierReturns.length,
            page: 1,
            page_size: 10,
            total_pages: supplierReturns.length ? 1 : 0,
          },
          200,
        );
      }
      if (url.startsWith('/api/v1/purchases')) {
        return jsonResponse(
          { items: [RECEIVED_PURCHASE], total: 1, page: 1, page_size: 50, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/inventory/adjustments')) {
        return jsonResponse(
          { items: [SAMPLE_ADJUSTMENT], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderReturns('MANAGER');

    // Create Customer Return
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'New Customer Return' })).toBeInTheDocument();
    });
    await user.click(screen.getByRole('button', { name: 'New Customer Return' }));
    const custModal = await screen.findByRole('dialog');
    await user.type(
      within(custModal).getByLabelText(/Return Reason/i),
      'Patient returned extra unopened strip',
    );
    await user.type(within(custModal).getByLabelText(/Returned Qty/i), '5');
    await user.click(within(custModal).getByRole('button', { name: 'Submit to Quarantine' }));

    await waitFor(() => {
      expect(custRetPayload).not.toBeNull();
    });
    expect(custRetPayload!.lines[0].batch_id).toBe('batch-1');

    // Detail drawer opens showing quarantine state & Inspect button
    const retDrawer = await screen.findByRole('dialog');
    expect(within(retDrawer).getByText('Pending Inspection (Quarantine)')).toBeInTheDocument();
    expect(within(retDrawer).getByText('In Quarantine')).toBeInTheDocument();

    await user.click(within(retDrawer).getByRole('button', { name: 'Inspect Quarantined Stock' }));
    await user.type(
      within(retDrawer).getByLabelText(/Inspection Reason/i),
      'Sealed strips verified intact',
    );
    await user.click(within(retDrawer).getByRole('button', { name: 'Confirm Inspection Decision' }));

    await waitFor(() => {
      expect(inspectPayload).not.toBeNull();
    });
    expect(inspectPayload!.lines[0].classification).toBe('APPROVED_FOR_RESALE');
    expect(await within(retDrawer).findByText('Approved / Restocked')).toBeInTheDocument();
    await user.click(within(retDrawer).getByRole('button', { name: 'Close' }));

    // Switch to Supplier Returns tab & create one
    await user.click(screen.getByRole('tab', { name: 'Supplier Returns' }));
    await user.click(screen.getByRole('button', { name: 'New Supplier Return' }));
    const supModal = await screen.findByRole('dialog');
    await user.type(
      within(supModal).getByLabelText(/Return Reason/i),
      'Distributor batch recall',
    );
    await user.type(within(supModal).getByLabelText(/Returned Qty/i), '10');
    await user.click(within(supModal).getByRole('button', { name: 'Post Supplier Return' }));

    await waitFor(() => {
      expect(supRetPayload).not.toBeNull();
    });
    const supDrawer = await screen.findByRole('dialog');
    expect(within(supDrawer).getAllByText('₹420.00').length).toBeGreaterThanOrEqual(1);
    await user.click(within(supDrawer).getByRole('button', { name: 'Close' }));

    // Switch to Stock Adjustments tab & verify reused adjustment history displays
    await user.click(screen.getByRole('tab', { name: 'Stock Adjustments' }));
    expect(await screen.findByText('ADJ-2026-01')).toBeInTheDocument();
    expect(screen.getByText('Sellable → Quarantined')).toBeInTheDocument();
  });

  it('restricts STAFF from quarantine inspection, supplier return creation, cost reversal fields, and stock adjustments', async () => {
    const user = userEvent.setup();
    const redactedReturn: SaleReturnRead = { ...QUARANTINED_RETURN };
    delete redactedReturn.total_cogs_reversed;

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
      if (url.startsWith('/api/v1/batches')) {
        return jsonResponse(
          { items: [SAMPLE_BATCH], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/sales/sale-1/returns')) {
        return jsonResponse(
          { items: [redactedReturn], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/sales')) {
        return jsonResponse(
          { items: [POSTED_SALE], total: 1, page: 1, page_size: 50, total_pages: 1 },
          200,
        );
      }
      if (url === '/api/v1/returns/ret-1/inspection') {
        return jsonResponse({ sale_return: redactedReturn, inspections: [] }, 200);
      }
      if (url.startsWith('/api/v1/purchases/pur-1/returns')) {
        return jsonResponse({ items: [], total: 0, page: 1, page_size: 10, total_pages: 0 }, 200);
      }
      if (url.startsWith('/api/v1/purchases')) {
        return jsonResponse(
          { items: [RECEIVED_PURCHASE], total: 1, page: 1, page_size: 50, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/inventory/adjustments')) {
        return jsonResponse(
          { items: [SAMPLE_ADJUSTMENT], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderReturns('STAFF');

    expect(await screen.findByText('RET-C-001')).toBeInTheDocument();
    // STAFF can create customer returns
    expect(screen.getByRole('button', { name: 'New Customer Return' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Inspect / View' }));
    const drawer = await screen.findByRole('dialog');
    // STAFF cannot inspect quarantined stock and cannot view COGS reversal
    expect(
      within(drawer).queryByRole('button', { name: 'Inspect Quarantined Stock' }),
    ).not.toBeInTheDocument();
    expect(
      within(drawer).getByText('COGS reversal amounts are restricted for your role.'),
    ).toBeInTheDocument();
    await user.click(within(drawer).getByRole('button', { name: 'Close' }));

    await user.click(screen.getByRole('tab', { name: 'Supplier Returns' }));
    expect(screen.queryByRole('button', { name: 'New Supplier Return' })).not.toBeInTheDocument();
    expect(await screen.findByText('Read-only access')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Stock Adjustments' }));
    expect(screen.queryByRole('button', { name: 'New Stock Adjustment' })).not.toBeInTheDocument();
    expect(await screen.findByText('ADJ-2026-01')).toBeInTheDocument();
  });
});
