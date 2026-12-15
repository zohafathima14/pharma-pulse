import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type { UserRole } from '../../../api/types';
import { AuthProvider } from '../../../auth/AuthContext';
import { ToastProvider } from '../../../components/ui';
import {
  jsonResponse,
  makeTokenResponse,
  makeUser,
  ROLE_PERMISSION_FIXTURES,
} from '../../../test/fixtures';
import { ReportsPage } from '../ReportsPage';

const SAMPLE_SUMMARY = {
  business_date: '2026-12-14',
  thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
  total_active_medicines: 14,
  total_active_batches: 21,
  total_sellable_units: '920.000',
  total_quarantined_units: '12.000',
  total_blocked_units: '0.000',
  expired_sellable_units: '0.000',
  expired_batch_count: 0,
  expiring_soon_batch_count: 2,
  low_stock_medicine_count: 1,
  out_of_stock_medicine_count: 0,
};

const SAMPLE_VALUATION = {
  generated_at: '2026-12-14T10:00:00Z',
  business_date: '2026-12-14',
  valuation_basis: 'FIFO Receipt-Lot Historical Cost',
  valuation_disclaimer: 'Operational cost-lot provenance report; not an audited statutory financial statement.',
  limitations: ['Unlinked surplus adjustments remain separately listed without invented cost.'],
  totals: {
    sellable_valued_quantity: '100.000',
    sellable_receipt_value: '12500.00',
    unvalued_sellable_quantity: '2.000',
    quarantined_valued_quantity: '10.000',
    quarantined_provenance_value: '1250.00',
    unvalued_quarantined_quantity: '0.000',
    blocked_valued_quantity: '0.000',
    blocked_provenance_value: '0.00',
    unvalued_blocked_quantity: '0.000',
    total_valued_quantity: '110.000',
    total_provenance_value: '13750.00',
    total_unvalued_quantity: '2.000',
  },
  items: [
    {
      batch_id: 'b-1',
      batch_number: 'LOT-VAL-01',
      medicine_id: 'm-1',
      medicine_code: 'MED-101',
      medicine_name: 'Amoxicillin 500mg',
      expiry_date: '2027-08-31',
      is_expired: false,
      sellable_quantity: '102.000',
      sellable_valued_quantity: '100.000',
      sellable_receipt_value: '12500.00',
      unvalued_sellable_quantity: '2.000',
      quarantined_quantity: '10.000',
      quarantined_valued_quantity: '10.000',
      quarantined_provenance_value: '1250.00',
      unvalued_quarantined_quantity: '0.000',
      blocked_quantity: '0.000',
      blocked_valued_quantity: '0.000',
      blocked_provenance_value: '0.00',
      unvalued_blocked_quantity: '0.000',
      total_provenance_value: '13750.00',
      receipt_lots: [],
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
  total_pages: 1,
};

const SAMPLE_MOVEMENTS = {
  items: [
    {
      ledger_id: 'led-1',
      timestamp: '2026-12-14T09:30:00Z',
      medicine_id: 'm-1',
      medicine_code: 'MED-101',
      medicine_name: 'Amoxicillin 500mg',
      batch_id: 'b-1',
      batch_number: 'LOT-VAL-01',
      movement_type: 'PURCHASE_RECEIPT',
      inventory_bucket: 'SELLABLE',
      source_bucket: null,
      destination_bucket: 'SELLABLE',
      quantity_change: '100.000',
      quantity: '100.000',
      balance_after: '100.000',
      reference_type: 'PURCHASE',
      reference_id: 'pur-1',
      reference_document: 'PO-2026-009',
      actor_user_id: 'user-manager',
      actor_username: 'manager.user',
      reason: 'Initial supplier intake',
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
  total_pages: 1,
};

const BASE_RECONCILIATION_BATCH = {
  batch_id: 'b-1',
  medicine_id: 'm-1',
  batch_number: 'LOT-VAL-01',
  stored_sellable_quantity: '102.000',
  stored_quarantined_quantity: '10.000',
  stored_blocked_quantity: '0.000',
  ledger_sellable_quantity: '102.000',
  ledger_quarantined_quantity: '10.000',
  ledger_blocked_quantity: '0.000',
  receipt_remaining_quantity: '100.000',
  unlinked_sellable_adjustments: '2.000',
  expected_receipt_remaining_quantity: '100.000',
  ledger_entry_count: 3,
  is_consistent: true,
  discrepancies: [],
};

function setupFetchMock(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  const permissions = ROLE_PERMISSION_FIXTURES[role];
  const movementRequests: string[] = [];

  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const rawUrl = typeof input === 'string' ? input : input.toString();
    const url = new URL(rawUrl, 'http://localhost');

    if (url.pathname === '/api/v1/auth/refresh') {
      return jsonResponse(makeTokenResponse(role));
    }
    if (url.pathname === '/api/v1/auth/me') {
      return jsonResponse({ user: makeUser(role), permissions });
    }
    if (url.pathname === '/api/v1/medicines') {
      return jsonResponse({
        items: [
          {
            id: 'm-1',
            medicine_code: 'MED-101',
            name: 'Amoxicillin 500mg',
            generic_name: 'Amoxicillin',
            brand: 'Amoxil',
            manufacturer: 'Cipla',
            category: 'Antibiotic',
            dosage_form: 'Capsule',
            strength: '500mg',
            unit_of_measurement: 'Capsules',
            barcode: null,
            reorder_level: '50.000',
            is_active: true,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        ],
        total: 1,
        page: 1,
        page_size: 100,
        total_pages: 1,
      });
    }
    if (url.pathname === '/api/v1/reports/dashboard') {
      return jsonResponse(SAMPLE_SUMMARY);
    }
    if (url.pathname === '/api/v1/reports/inventory-valuation') {
      return jsonResponse(SAMPLE_VALUATION);
    }
    if (url.pathname === '/api/v1/reports/stock-movements') {
      movementRequests.push(url.search);
      return jsonResponse(SAMPLE_MOVEMENTS);
    }
    if (url.pathname === '/api/v1/inventory/reconciliation') {
      const includeCost = role === 'ADMIN' || role === 'AUDITOR';
      return jsonResponse({
        generated_at: '2026-12-14T10:05:00Z',
        business_date: '2026-12-14',
        status: 'CONSISTENT',
        total_batches_checked: 1,
        discrepancy_count: 0,
        ...(includeCost ? { total_receipt_value_remaining: '12500.00' } : {}),
        batches: [
          {
            ...BASE_RECONCILIATION_BATCH,
            ...(includeCost ? { receipt_value_remaining: '12500.00' } : {}),
          },
        ],
        discrepancies: [],
      });
    }
    return jsonResponse({ code: 'NOT_FOUND', message: 'Not found', field_errors: [], request_id: 'r1' }, 404);
  });

  vi.stubGlobal('fetch', fetchMock);
  return { movementRequests };
}

function renderReports() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <ReportsPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('ReportsPage', () => {
  it('renders all 4 report tabs for AUDITOR, shows valuation & reconciliation, filters stock movements, and has no export buttons', async () => {
    const user = userEvent.setup();
    const { movementRequests } = setupFetchMock('AUDITOR');
    renderReports();

    await waitFor(() => {
      expect(screen.getByText('Dedicated Monitoring Screens')).toBeInTheDocument();
    });

    expect(screen.getByRole('tab', { name: 'Overview' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Inventory Valuation' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Stock Movements' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Inventory Reconciliation' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /export/i })).not.toBeInTheDocument();

    // Switch to Valuation
    await user.click(screen.getByRole('tab', { name: 'Inventory Valuation' }));
    await waitFor(() => {
      expect(screen.getByText(/FIFO Receipt-Lot Historical Cost/)).toBeInTheDocument();
    });
    expect(screen.getByText(/LOT-VAL-01/)).toBeInTheDocument();
    expect(screen.getAllByText('₹12,500.00').length).toBeGreaterThanOrEqual(1);

    // Switch to Stock Movements and apply filter
    await user.click(screen.getByRole('tab', { name: 'Stock Movements' }));
    await waitFor(() => {
      expect(screen.getByText('PO-2026-009')).toBeInTheDocument();
    });
    await user.selectOptions(screen.getByLabelText('Filter by movement type'), 'SALE');
    await waitFor(() => {
      expect(movementRequests.some((q) => q.includes('transaction_type=SALE'))).toBe(true);
    });

    // Switch to Reconciliation (AUDITOR gets receipt value column)
    await user.click(screen.getByRole('tab', { name: 'Inventory Reconciliation' }));
    await waitFor(() => {
      expect(screen.getAllByText('Consistent').length).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getByText('Receipt Value Remaining')).toBeInTheDocument();
  });

  it('shows operational reconciliation scope without cost valuation for MANAGER', async () => {
    const user = userEvent.setup();
    setupFetchMock('MANAGER');
    renderReports();

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: 'Inventory Reconciliation' })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('tab', { name: 'Inventory Reconciliation' }));
    await waitFor(() => {
      expect(screen.getByText('Operational')).toBeInTheDocument();
    });
    expect(screen.getByText('Manager view')).toBeInTheDocument();
    expect(screen.queryByText('Receipt Value Remaining')).not.toBeInTheDocument();
  });

  it('hides Inventory Valuation and Inventory Reconciliation tabs from STAFF', async () => {
    setupFetchMock('STAFF');
    renderReports();

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: 'Overview' })).toBeInTheDocument();
    });

    expect(screen.getByRole('tab', { name: 'Stock Movements' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Inventory Valuation' })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('tab', { name: 'Inventory Reconciliation' }),
    ).not.toBeInTheDocument();
  });
});
