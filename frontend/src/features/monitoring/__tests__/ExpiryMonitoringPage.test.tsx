import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  BatchRead,
  ExpiryReportResponse,
  MedicineRead,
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
import { ExpiryMonitoringPage } from '../ExpiryMonitoringPage';

const SAMPLE_MEDICINE: MedicineRead = {
  id: 'med-1',
  medicine_code: 'MED-0507',
  name: 'Ceftriaxone 1g',
  generic_name: 'Ceftriaxone Sodium',
  brand: 'Rocephin',
  manufacturer: 'Cipla',
  category: 'Antibiotic',
  dosage_form: 'Injection',
  strength: '1 g',
  unit_of_measurement: 'Vials',
  barcode: null,
  reorder_level: '20.000',
  target_stock: '80.000',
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

const SAMPLE_EXPIRY_REPORT: ExpiryReportResponse = {
  business_date: '2026-12-14',
  thresholds: { urgent_days: 7, warning_days: 30, upcoming_days: 90 },
  counts: {
    expired_with_stock_count: 1,
    urgent_count: 1,
    warning_count: 0,
    upcoming_count: 0,
    safe_count: 1,
    zero_stock_expired_count: 0,
  },
  expired_stock: [
    {
      batch_id: 'batch-exp',
      batch_number: 'LOT-CEF-OLD',
      medicine_id: 'med-1',
      medicine_code: 'MED-0507',
      medicine_name: 'Ceftriaxone 1g',
      unit_of_measurement: 'Vials',
      batch_status: 'BLOCKED',
      expiry_date: '2026-12-11',
      days_remaining: -3,
      expiry_category: 'CRITICAL',
      is_expired: true,
      sellable_quantity: '0.000',
      quarantined_quantity: '0.000',
      blocked_quantity: '24.000',
      total_physical_quantity: '24.000',
      available_sellable_quantity: '0.000',
    },
  ],
  items: [
    {
      batch_id: 'batch-urg',
      batch_number: 'LOT-CEF-URG',
      medicine_id: 'med-1',
      medicine_code: 'MED-0507',
      medicine_name: 'Ceftriaxone 1g',
      unit_of_measurement: 'Vials',
      batch_status: 'ACTIVE',
      expiry_date: '2026-12-19',
      days_remaining: 5,
      expiry_category: 'URGENT',
      is_expired: false,
      sellable_quantity: '40.000',
      quarantined_quantity: '5.000',
      blocked_quantity: '0.000',
      total_physical_quantity: '45.000',
      available_sellable_quantity: '40.000',
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
  total_pages: 1,
};

const SAMPLE_BATCH_DETAIL: BatchRead = {
  id: 'batch-urg',
  medicine_id: 'med-1',
  supplier_id: 'sup-1',
  batch_number: 'LOT-CEF-URG',
  manufacturing_date: '2025-02-01',
  expiry_date: '2026-12-19',
  received_date: '2026-12-01',
  sellable_quantity: '40.000',
  quarantined_quantity: '5.000',
  blocked_quantity: '0.000',
  purchase_cost_reference: '95.00',
  selling_price: '130.00',
  status: 'ACTIVE',
  block_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

function renderExpiry(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <ExpiryMonitoringPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('ExpiryMonitoringPage filters, expired warning section, drawer, and RBAC', () => {
  it('renders backend business date, expired warning table, applies filters, and opens BatchDetailDrawer', async () => {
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
      if (url.startsWith('/api/v1/reports/expiry')) {
        expiryUrls.push(url);
        const parsed = new URL(url, 'http://localhost');
        const category = parsed.searchParams.get('category');
        if (category === 'SAFE') {
          return jsonResponse(
            {
              ...SAMPLE_EXPIRY_REPORT,
              items: [],
              total: 0,
              total_pages: 0,
            },
            200,
          );
        }
        return jsonResponse(SAMPLE_EXPIRY_REPORT, 200);
      }
      if (url === '/api/v1/batches/batch-urg') {
        return jsonResponse(SAMPLE_BATCH_DETAIL, 200);
      }
      return jsonResponse({}, 404);
    });

    renderExpiry('MANAGER');

    expect(await screen.findByText('14 Dec 2026')).toBeInTheDocument();
    expect(
      screen.getByText('Expired Stock — Do Not Dispense or Sell'),
    ).toBeInTheDocument();
    expect(screen.getByText('LOT-CEF-OLD')).toBeInTheDocument();
    expect(screen.getByText('LOT-CEF-URG')).toBeInTheDocument();

    // Open BatchDetailDrawer from urgent row
    const urgRow = screen.getByText('LOT-CEF-URG').closest('tr')!;
    await user.click(within(urgRow).getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Apex Pharma Distributors')).toBeInTheDocument();
    expect(within(drawer).getByText('₹95.00')).toBeInTheDocument();
    await user.click(within(drawer).getByRole('button', { name: 'Close' }));

    // Toggle category & zero-stock filters and verify exact backend query params
    await user.selectOptions(screen.getByLabelText('Filter by expiry category'), 'SAFE');
    await user.click(screen.getByLabelText('Include zero-stock'));
    await waitFor(() => {
      expect(
        expiryUrls.some(
          (u) => u.includes('category=SAFE') && u.includes('include_zero_stock=true'),
        ),
      ).toBe(true);
    });
    expect(screen.getByText('No batches match your expiry filters')).toBeInTheDocument();
  });

  it('redacts purchase cost reference for STAFF when inspecting batch details and recovers on API error retry', async () => {
    const user = userEvent.setup();
    let failOnce = true;
    const redactedBatch: BatchRead = { ...SAMPLE_BATCH_DETAIL };
    delete redactedBatch.purchase_cost_reference;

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
      if (url.startsWith('/api/v1/reports/expiry')) {
        if (failOnce) {
          failOnce = false;
          return jsonResponse(
            {
              code: 'SERVICE_UNAVAILABLE',
              message: 'Report service unavailable',
              field_errors: [],
              request_id: 'req-1',
            },
            503,
          );
        }
        return jsonResponse(SAMPLE_EXPIRY_REPORT, 200);
      }
      if (url === '/api/v1/batches/batch-urg') {
        return jsonResponse(redactedBatch, 200);
      }
      return jsonResponse({}, 404);
    });

    renderExpiry('STAFF');

    expect(await screen.findByText('Report service unavailable')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry Request' }));
    expect(await screen.findByText('LOT-CEF-URG')).toBeInTheDocument();

    const urgRow = screen.getByText('LOT-CEF-URG').closest('tr')!;
    await user.click(within(urgRow).getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByRole('dialog');
    expect(
      within(drawer).getByText('Purchase cost reference is restricted to authorized roles.'),
    ).toBeInTheDocument();
  });
});
