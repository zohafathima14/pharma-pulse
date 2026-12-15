import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { setCsrfToken } from '../../../api/tokenStore';
import type {
  BatchRead,
  LowStockMedicineItemRead,
  LowStockReportResponse,
  MedicineRead,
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
import { LowStockMonitoringPage } from '../LowStockMonitoringPage';

const SAMPLE_MED: MedicineRead = {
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

const OUT_ITEM: LowStockMedicineItemRead = {
  medicine_id: 'med-1',
  medicine_code: 'MED-0507',
  medicine_name: 'Ceftriaxone 1g',
  category: 'Antibiotic',
  unit_of_measurement: 'Vials',
  is_active: true,
  reorder_level: '20.000',
  target_stock: '80.000',
  available_sellable_quantity: '0.000',
  quarantined_quantity: '4.000',
  blocked_quantity: '24.000',
  expired_sellable_quantity: '2.000',
  active_sellable_batch_count: 0,
  stock_status: 'OUT_OF_STOCK',
  shortage_quantity: '20.000',
  suggested_reorder_quantity: '80.000',
};

const LOW_ITEM: LowStockMedicineItemRead = {
  medicine_id: 'med-2',
  medicine_code: 'MED-0903',
  medicine_name: 'Salbutamol Inhaler',
  category: 'Respiratory',
  unit_of_measurement: 'Inhalers',
  is_active: true,
  reorder_level: '25.000',
  target_stock: null,
  available_sellable_quantity: '14.000',
  quarantined_quantity: '0.000',
  blocked_quantity: '0.000',
  expired_sellable_quantity: '0.000',
  active_sellable_batch_count: 1,
  stock_status: 'LOW_STOCK',
  shortage_quantity: '11.000',
  suggested_reorder_quantity: null,
};

const SAMPLE_REPORT: LowStockReportResponse = {
  business_date: '2026-12-14',
  out_of_stock_count: 1,
  low_stock_count: 1,
  adequate_count: 2,
  items: [OUT_ITEM, LOW_ITEM],
  total: 2,
  page: 1,
  page_size: 10,
  total_pages: 1,
};

const SAMPLE_BATCH: BatchRead = {
  id: 'batch-1',
  medicine_id: 'med-1',
  supplier_id: null,
  batch_number: 'LOT-CEF-1092',
  manufacturing_date: '2024-12-12',
  expiry_date: '2026-12-11',
  received_date: '2025-01-10',
  sellable_quantity: '0.000',
  quarantined_quantity: '4.000',
  blocked_quantity: '24.000',
  selling_price: '120.00',
  status: 'BLOCKED',
  block_reason: 'Expired',
  created_at: '2025-01-10T10:00:00Z',
  updated_at: '2026-12-12T10:00:00Z',
};

function renderLowStock(role: UserRole) {
  setCsrfToken(`csrf-${role}`);
  return render(
    <MemoryRouter>
      <ToastProvider>
        <AuthProvider>
          <LowStockMonitoringPage />
        </AuthProvider>
      </ToastProvider>
    </MemoryRouter>,
  );
}

describe('LowStockMonitoringPage metrics, filtering, drawer, and navigation', () => {
  it('renders stock health summary, searches and filters via backend params, and opens medicine batch drawer', async () => {
    const user = userEvent.setup();
    const lowStockUrls: string[] = [];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url === '/api/v1/auth/refresh') return jsonResponse(makeTokenResponse('STAFF'), 200);
      if (url === '/api/v1/auth/me') {
        return jsonResponse(
          { user: makeUser('STAFF'), permissions: ROLE_PERMISSION_FIXTURES.STAFF },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines/') && url.includes('/batches')) {
        return jsonResponse(
          { items: [SAMPLE_BATCH], total: 1, page: 1, page_size: 50, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/medicines')) {
        return jsonResponse(
          { items: [SAMPLE_MED], total: 1, page: 1, page_size: 100, total_pages: 1 },
          200,
        );
      }
      if (url.startsWith('/api/v1/reports/low-stock')) {
        lowStockUrls.push(url);
        const parsed = new URL(url, 'http://localhost');
        const status = parsed.searchParams.get('status');
        const search = parsed.searchParams.get('search');
        let items = SAMPLE_REPORT.items;
        if (status) items = items.filter((i) => i.stock_status === status);
        if (search) {
          items = items.filter((i) =>
            i.medicine_name.toLowerCase().includes(search.toLowerCase()),
          );
        }
        return jsonResponse(
          { ...SAMPLE_REPORT, items, total: items.length, total_pages: items.length ? 1 : 0 },
          200,
        );
      }
      return jsonResponse({}, 404);
    });

    renderLowStock('STAFF');

    expect(await screen.findByText('Ceftriaxone 1g')).toBeInTheDocument();
    expect(screen.getByText('Salbutamol Inhaler')).toBeInTheDocument();
    expect(screen.getByText('14 Dec 2026')).toBeInTheDocument();

    // Open detail drawer for Out of Stock item and verify excluded stock & batches load
    const outRow = screen.getByText('Ceftriaxone 1g').closest('tr')!;
    await user.click(within(outRow).getByRole('button', { name: 'Details' }));
    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Excluded Non-Sellable Stock')).toBeInTheDocument();
    expect(await within(drawer).findByText('LOT-CEF-1092')).toBeInTheDocument();
    expect(within(drawer).getByRole('link', { name: /Open Inventory/i })).toHaveAttribute(
      'href',
      '/inventory',
    );
    expect(within(drawer).getByRole('link', { name: /Medicines/i })).toHaveAttribute(
      'href',
      '/medicines',
    );
    // Ensure no invented reorder button exists
    expect(
      within(drawer).queryByRole('button', { name: /Create Reorder/i }),
    ).not.toBeInTheDocument();
    await user.click(within(drawer).getByRole('button', { name: 'Close' }));

    // Filter by status and search
    await user.selectOptions(
      screen.getByLabelText('Filter by stock health status'),
      'OUT_OF_STOCK',
    );
    await user.type(screen.getByLabelText('Search low-stock medicines'), 'Cef');
    await waitFor(() => {
      expect(
        lowStockUrls.some(
          (u) => u.includes('status=OUT_OF_STOCK') && u.includes('search=Cef'),
        ),
      ).toBe(true);
    });
    expect(screen.queryByText('Salbutamol Inhaler')).not.toBeInTheDocument();
  });
});
