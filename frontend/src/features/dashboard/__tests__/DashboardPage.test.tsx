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
import { DashboardPage } from '../DashboardPage';

const SAMPLE_DASHBOARD = {
  business_date: '2026-12-14',
  thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
  total_active_medicines: 42,
  total_active_batches: 18,
  total_sellable_units: '1250.000',
  total_quarantined_units: '15.000',
  total_blocked_units: '5.000',
  expired_sellable_units: '24.000',
  expired_batch_count: 1,
  expiring_soon_batch_count: 4,
  low_stock_medicine_count: 2,
  out_of_stock_medicine_count: 1,
};

const SAMPLE_EXPIRY = {
  business_date: '2026-12-14',
  thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
  counts: {
    expired_with_stock_count: 1,
    urgent_count: 1,
    warning_count: 2,
    upcoming_count: 1,
    safe_count: 3,
    zero_stock_expired_count: 0,
  },
  expired_stock: [],
  items: [
    {
      batch_id: 'batch-1',
      batch_number: 'LOT-AMX-2041',
      medicine_id: 'med-1',
      medicine_code: 'MED-0104',
      medicine_name: 'Amoxicillin 500mg',
      unit_of_measurement: 'Capsules',
      batch_status: 'ACTIVE',
      expiry_date: '2026-12-19',
      days_remaining: 5,
      expiry_category: 'URGENT',
      is_expired: false,
      sellable_quantity: '420.000',
      quarantined_quantity: '0.000',
      blocked_quantity: '0.000',
      total_physical_quantity: '420.000',
      available_sellable_quantity: '420.000',
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
  total_pages: 1,
};

const SAMPLE_LOW_STOCK = {
  business_date: '2026-12-14',
  out_of_stock_count: 1,
  low_stock_count: 2,
  adequate_count: 39,
  items: [
    {
      medicine_id: 'med-2',
      medicine_code: 'MED-0612',
      medicine_name: 'Metformin ER 500mg',
      category: 'Antidiabetic',
      unit_of_measurement: 'Tablets',
      is_active: true,
      reorder_level: '150.000',
      target_stock: '500.000',
      available_sellable_quantity: '65.000',
      quarantined_quantity: '0.000',
      blocked_quantity: '0.000',
      expired_sellable_quantity: '0.000',
      active_sellable_batch_count: 1,
      stock_status: 'LOW_STOCK',
      shortage_quantity: '85.000',
      suggested_reorder_quantity: '435.000',
    },
  ],
  total: 1,
  page: 1,
  page_size: 5,
  total_pages: 1,
};

const SAMPLE_VALUATION = {
  generated_at: '2026-12-14T08:00:00Z',
  business_date: '2026-12-14',
  valuation_basis: 'FIFO PurchaseLine remaining_quantity × unit_cost',
  valuation_disclaimer: 'Operational receipt valuation.',
  limitations: [],
  totals: {
    sellable_valued_quantity: '1250.000',
    sellable_receipt_value: '12450.5000',
    unvalued_sellable_quantity: '0.000',
    quarantined_valued_quantity: '15.000',
    quarantined_provenance_value: '150.0000',
    unvalued_quarantined_quantity: '0.000',
    blocked_valued_quantity: '5.000',
    blocked_provenance_value: '50.0000',
    unvalued_blocked_quantity: '0.000',
    total_valued_quantity: '1270.000',
    total_provenance_value: '12650.5000',
    total_unvalued_quantity: '0.000',
  },
  total: 1,
  page: 1,
  page_size: 1,
  total_pages: 1,
};

function renderDashboard(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('DashboardPage integration & RBAC', () => {
  it('renders KPIs, INR valuation, FEFO table, low stock watchlist, and drawer for MANAGER', async () => {
    const user = userEvent.setup();
    const expiryUrls: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('MANAGER'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('MANAGER'), permissions: ROLE_PERMISSION_FIXTURES.MANAGER },
          200,
        );
      }
      if (url === '/api/v1/reports/dashboard') return jsonResponse(SAMPLE_DASHBOARD, 200);
      if (url.startsWith('/api/v1/reports/expiry')) {
        expiryUrls.push(url);
        return jsonResponse(SAMPLE_EXPIRY, 200);
      }
      if (url.startsWith('/api/v1/reports/low-stock')) return jsonResponse(SAMPLE_LOW_STOCK, 200);
      if (url.startsWith('/api/v1/reports/inventory-valuation')) {
        return jsonResponse(SAMPLE_VALUATION, 200);
      }
      return jsonResponse({}, 404);
    });

    renderDashboard('MANAGER');

    await waitFor(() => {
      expect(screen.getByText('Amoxicillin 500mg')).toBeInTheDocument();
    });

    expect(screen.getByText('42')).toBeInTheDocument();
    expect(screen.getByText('₹12,450.50')).toBeInTheDocument();
    expect(screen.getByText('Metformin ER 500mg')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /export report/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /quarantine/i })).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText('Filter by expiry category'), 'CRITICAL');
    await waitFor(() => {
      expect(expiryUrls.some((u) => u.includes('category=CRITICAL'))).toBe(true);
    });

    await user.click(screen.getByRole('button', { name: 'Inspect' }));
    expect(screen.getByRole('heading', { name: 'Batch LOT-AMX-2041' })).toBeInTheDocument();
  });

  it('does not fetch inventory valuation for STAFF and shows physical bucket summary instead', async () => {
    let valuationCalled = false;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('STAFF'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('STAFF'), permissions: ROLE_PERMISSION_FIXTURES.STAFF },
          200,
        );
      }
      if (url === '/api/v1/reports/dashboard') return jsonResponse(SAMPLE_DASHBOARD, 200);
      if (url.startsWith('/api/v1/reports/expiry')) return jsonResponse(SAMPLE_EXPIRY, 200);
      if (url.startsWith('/api/v1/reports/low-stock')) return jsonResponse(SAMPLE_LOW_STOCK, 200);
      if (url.startsWith('/api/v1/reports/inventory-valuation')) {
        valuationCalled = true;
        return jsonResponse(SAMPLE_VALUATION, 200);
      }
      return jsonResponse({}, 404);
    });

    renderDashboard('STAFF');

    await waitFor(() => {
      expect(screen.getByText('Physical Stock Buckets')).toBeInTheDocument();
    });
    expect(valuationCalled).toBe(false);
    expect(screen.queryByText(/₹/)).not.toBeInTheDocument();
  });

  it('handles API errors with retry recovery and empty states cleanly', async () => {
    const user = userEvent.setup();
    let failDashboard = true;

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
        if (failDashboard) {
          return jsonResponse(
            { code: 'INTERNAL_ERROR', message: 'Backend timeout', field_errors: [], request_id: 'r1' },
            500,
          );
        }
        return jsonResponse({ ...SAMPLE_DASHBOARD, expired_batch_count: 0 }, 200);
      }
      if (url.startsWith('/api/v1/reports/expiry')) {
        return jsonResponse({
          ...SAMPLE_EXPIRY,
          counts: { ...SAMPLE_EXPIRY.counts, urgent_count: 0 },
          items: [],
          total: 0,
          total_pages: 0,
        });
      }
      if (url.startsWith('/api/v1/reports/low-stock')) {
        return jsonResponse({
          ...SAMPLE_LOW_STOCK,
          items: [],
          total: 0,
          total_pages: 0,
        });
      }
      if (url.startsWith('/api/v1/reports/inventory-valuation')) {
        return jsonResponse(SAMPLE_VALUATION, 200);
      }
      return jsonResponse({}, 404);
    });

    renderDashboard('AUDITOR');

    await waitFor(() => {
      expect(screen.getByText('Backend timeout')).toBeInTheDocument();
    });

    failDashboard = false;
    await user.click(screen.getByRole('button', { name: 'Retry Request' }));

    await waitFor(() => {
      expect(screen.getByText('No Matching Batches in Expiry Queue')).toBeInTheDocument();
    });
    expect(screen.getByText('Stock Levels Healthy')).toBeInTheDocument();
  });
});
