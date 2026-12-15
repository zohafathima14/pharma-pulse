import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  BatchRead,
  DashboardSummaryRead,
  MedicineRead,
  StockAdjustmentCreate,
  StockAdjustmentRead,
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
import { InventoryBatchesPage } from '../InventoryBatchesPage';

const SAMPLE_MEDICINE: MedicineRead = {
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
  reorder_level: '200.000',
  target_stock: '800.000',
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

const SAMPLE_DASHBOARD_SUMMARY: DashboardSummaryRead = {
  business_date: '2026-12-14',
  thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
  total_active_medicines: 1,
  total_active_batches: 2,
  total_sellable_units: '120.000',
  total_quarantined_units: '15.000',
  total_blocked_units: '5.000',
  expired_sellable_units: '0.000',
  expired_batch_count: 1,
  expiring_soon_batch_count: 1,
  low_stock_medicine_count: 0,
  out_of_stock_medicine_count: 0,
};

const SAMPLE_BATCH_URGENT: BatchRead = {
  id: 'batch-1',
  medicine_id: 'med-1',
  supplier_id: 'sup-1',
  batch_number: 'LOT-AMX-2041',
  manufacturing_date: '2025-01-10',
  expiry_date: '2026-12-19',
  received_date: '2026-12-01',
  sellable_quantity: '120.000',
  quarantined_quantity: '15.000',
  blocked_quantity: '0.000',
  purchase_cost_reference: '42.50',
  selling_price: '65.00',
  status: 'ACTIVE',
  block_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const SAMPLE_BATCH_EXPIRED: BatchRead = {
  id: 'batch-2',
  medicine_id: 'med-1',
  supplier_id: 'sup-1',
  batch_number: 'LOT-AMX-OLD',
  manufacturing_date: '2024-06-01',
  expiry_date: '2026-12-10',
  received_date: '2025-01-05',
  sellable_quantity: '0.000',
  quarantined_quantity: '0.000',
  blocked_quantity: '5.000',
  purchase_cost_reference: '38.00',
  selling_price: '60.00',
  status: 'BLOCKED',
  block_reason: 'Expired stock locked from sale',
  created_at: '2025-01-05T10:00:00Z',
  updated_at: '2026-12-11T10:00:00Z',
};

function renderInventory(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <InventoryBatchesPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('InventoryBatchesPage inventory view, batch drawer, adjustments, and RBAC', () => {
  it('loads batches with distinct buckets, filters, opens detail drawer, and submits confirmed adjustment with Idempotency-Key', async () => {
    const user = userEvent.setup();
    const batchUrls: string[] = [];
    let currentUrgentBatch = { ...SAMPLE_BATCH_URGENT };
    const recordedAdjustments: StockAdjustmentRead[] = [];
    let lastIdempotencyKey: string | null = null;
    let lastSubmittedPayload: StockAdjustmentCreate | null = null;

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
      if (url === '/api/v1/reports/dashboard') {
        return jsonResponse(SAMPLE_DASHBOARD_SUMMARY, 200);
      }
      if (url.startsWith('/api/v1/medicines/') && url.includes('/batches')) {
        return jsonResponse(
          {
            items: [currentUrgentBatch, SAMPLE_BATCH_EXPIRED],
            total: 2,
            page: 1,
            page_size: 100,
            total_pages: 1,
          },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          {
            items: [SAMPLE_MEDICINE],
            total: 1,
            page: 1,
            page_size: 100,
            total_pages: 1,
          },
          200,
        );
      }
      if (url.startsWith('/api/v1/suppliers')) {
        return jsonResponse(
          {
            items: [SAMPLE_SUPPLIER],
            total: 1,
            page: 1,
            page_size: 100,
            total_pages: 1,
          },
          200,
        );
      }
      if (url.startsWith('/api/v1/batches')) {
        batchUrls.push(url);
        const parsed = new URL(url, 'http://localhost');
        const expiredOnly = parsed.searchParams.get('expired_only');
        const all = [currentUrgentBatch, SAMPLE_BATCH_EXPIRED];
        const filtered =
          expiredOnly === 'true'
            ? [SAMPLE_BATCH_EXPIRED]
            : expiredOnly === 'false'
              ? [currentUrgentBatch]
              : all;
        return jsonResponse(
          {
            items: filtered,
            total: filtered.length,
            page: 1,
            page_size: 10,
            total_pages: 1,
          },
          200,
        );
      }
      if (url === '/api/v1/inventory/adjustments' && method === 'POST') {
        const headers = new Headers(init?.headers);
        lastIdempotencyKey = headers.get('Idempotency-Key');
        const body = JSON.parse(String(init?.body ?? '{}')) as StockAdjustmentCreate;
        lastSubmittedPayload = body;

        currentUrgentBatch = {
          ...currentUrgentBatch,
          sellable_quantity: '110.000',
          quarantined_quantity: '25.000',
        };
        const created: StockAdjustmentRead = {
          id: 'adj-1',
          adjustment_reference: body.adjustment_reference,
          medicine_id: body.medicine_id,
          batch_id: body.batch_id,
          purchase_line_id: null,
          adjustment_type: body.adjustment_type,
          source_classification: body.source_classification ?? null,
          inventory_bucket: body.inventory_bucket,
          target_bucket: body.target_bucket ?? null,
          quantity_change: body.quantity_change,
          quantity: '10.000',
          previous_quantity: '120.000',
          new_quantity: '110.000',
          target_previous_quantity: '15.000',
          target_new_quantity: '25.000',
          unlinked_lot_quantity_delta: '0.000',
          reason: body.reason,
          reference_note: body.reference_note ?? null,
          performed_by: 'user-manager',
          created_at: '2026-12-14T12:00:00Z',
        };
        recordedAdjustments.unshift(created);
        return jsonResponse(created, 201);
      }
      if (url.startsWith('/api/v1/inventory/adjustments') && method === 'GET') {
        return jsonResponse(
          {
            items: recordedAdjustments,
            total: recordedAdjustments.length,
            page: 1,
            page_size: 10,
            total_pages: recordedAdjustments.length > 0 ? 1 : 0,
          },
          200,
        );
      }

      return jsonResponse({ message: `Unexpected ${url}` }, 404);
    });

    renderInventory('MANAGER');

    // Verify KPI summary & table rows load with resolved names and buckets.
    expect(await screen.findByText('LOT-AMX-2041')).toBeInTheDocument();
    expect(screen.getAllByText('Amoxicillin 500mg').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Apex Pharma Distributors').length).toBeGreaterThan(0);
    expect(screen.getByText('Due 5d')).toBeInTheDocument();
    expect(screen.getByText('Expired')).toBeInTheDocument();
    expect(screen.getByText('₹42.50')).toBeInTheDocument();

    // Filter by Expired Only and confirm query parameter reaches backend API.
    await user.selectOptions(screen.getByLabelText('Filter by expiry state'), 'expired_only');
    await waitFor(() => {
      expect(batchUrls.some((u) => u.includes('expired_only=true'))).toBe(true);
    });
    expect(screen.queryByText('LOT-AMX-2041')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Clear Filters' }));
    expect(await screen.findByText('LOT-AMX-2041')).toBeInTheDocument();

    // Open Batch Detail Drawer for urgent batch.
    const batchRow = screen.getByText('LOT-AMX-2041').closest('tr')!;
    await user.click(within(batchRow).getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Stock Breakdown')).toBeInTheDocument();
    expect(within(drawer).getByText('₹42.50')).toBeInTheDocument();
    expect(within(drawer).getByText('₹65.00')).toBeInTheDocument();

    // Trigger adjustment directly from drawer.
    await user.click(within(drawer).getByRole('button', { name: 'Adjust Stock' }));
    const modal = await screen.findByRole('dialog');
    expect(within(modal).getByText('New Stock Adjustment')).toBeInTheDocument();

    // Switch to Increase mode to verify positive adjustment rules (no DAMAGED type, requires source classification).
    await user.click(within(modal).getByRole('button', { name: 'Add Surplus (+)' }));
    const typeSelect = within(modal).getByLabelText(/Adjustment Type/i) as HTMLSelectElement;
    expect(Array.from(typeSelect.options).map((o) => o.value)).not.toContain('DAMAGED');
    expect(
      within(modal).getByLabelText(/Source Classification/i),
    ).toBeInTheDocument();

    // Switch to Bucket Transfer (Move 10 SELLABLE -> QUARANTINED).
    await user.click(within(modal).getByRole('button', { name: 'Move Bucket (→)' }));
    await user.type(within(modal).getByLabelText(/^Quantity/i), '10');
    await user.type(
      within(modal).getByLabelText(/^Reason/i),
      'Hold suspected damp blister packs for inspection',
    );

    // Review -> Confirm step.
    await user.click(within(modal).getByRole('button', { name: 'Review Adjustment' }));
    expect(within(modal).getByText('Confirm Stock Adjustment')).toBeInTheDocument();
    expect(
      within(modal).getByText('Move 10 from Sellable to Quarantined'),
    ).toBeInTheDocument();

    await user.click(within(modal).getByRole('button', { name: 'Confirm Adjustment' }));

    await waitFor(() => {
      expect(lastSubmittedPayload).not.toBeNull();
    });
    expect(lastIdempotencyKey).toBeTruthy();
    expect(lastSubmittedPayload).toMatchObject({
      medicine_id: 'med-1',
      batch_id: 'batch-1',
      inventory_bucket: 'SELLABLE',
      target_bucket: 'QUARANTINED',
      quantity_change: '-10',
      reason: 'Hold suspected damp blister packs for inspection',
    });

    // Switch to Stock Adjustments History tab and verify recorded adjustment renders.
    await user.click(screen.getByRole('tab', { name: 'Stock Adjustments' }));
    expect(
      await screen.findByText('Hold suspected damp blister packs for inspection'),
    ).toBeInTheDocument();
    expect(screen.getByText('Sellable → Quarantined')).toBeInTheDocument();
  });

  it('redacts purchase cost reference and disables stock adjustment controls for STAFF and keeps AUDITOR read-only', async () => {
    const user = userEvent.setup();
    const staffBatch: BatchRead = {
      ...SAMPLE_BATCH_URGENT,
    };
    delete staffBatch.purchase_cost_reference;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('STAFF'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('STAFF'), permissions: ROLE_PERMISSION_FIXTURES.STAFF },
          200,
        );
      }
      if (url === '/api/v1/reports/dashboard') {
        return jsonResponse(SAMPLE_DASHBOARD_SUMMARY, 200);
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MEDICINE], total: 1, page: 1, page_size: 100, total_pages: 1 },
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
          { items: [staffBatch], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/inventory/adjustments')) {
        return jsonResponse(
          { items: [], total: 0, page: 1, page_size: 10, total_pages: 0 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderInventory('STAFF');

    expect(await screen.findByText('LOT-AMX-2041')).toBeInTheDocument();
    // STAFF lacks stock:adjust and costs:read
    expect(
      screen.queryByRole('button', { name: /New Stock Adjustment/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText('Unit Cost')).not.toBeInTheDocument();

    // Open Batch Detail Drawer and confirm purchase cost is restricted and Adjust button is absent
    await user.click(screen.getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByRole('dialog');
    expect(
      within(drawer).getByText('Purchase cost reference is restricted to authorized roles.'),
    ).toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Adjust Stock' })).not.toBeInTheDocument();
    await user.click(within(drawer).getByRole('button', { name: 'Close' }));

    // Stock Adjustments History shows read-only indicator
    await user.click(screen.getByRole('tab', { name: 'Stock Adjustments' }));
    expect(await screen.findByText('Read-only access')).toBeInTheDocument();
  });

  it('allows AUDITOR to inspect unit costs while keeping stock adjustment controls hidden', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('AUDITOR'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('AUDITOR'), permissions: ROLE_PERMISSION_FIXTURES.AUDITOR },
          200,
        );
      }
      if (url === '/api/v1/reports/dashboard') {
        return jsonResponse(SAMPLE_DASHBOARD_SUMMARY, 200);
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MEDICINE], total: 1, page: 1, page_size: 100, total_pages: 1 },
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
          { items: [SAMPLE_BATCH_URGENT], total: 1, page: 1, page_size: 10, total_pages: 1 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderInventory('AUDITOR');

    expect(await screen.findByText('LOT-AMX-2041')).toBeInTheDocument();
    expect(screen.getByText('Unit Cost')).toBeInTheDocument();
    expect(screen.getByText('₹42.50')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /New Stock Adjustment/i }),
    ).not.toBeInTheDocument();
  });
});
