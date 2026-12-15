import { apiRequest } from '../client';
import type {
  DashboardSummaryRead,
  ExpiryCategory,
  ExpiryReportResponse,
  InventoryValuationReportRead,
  LedgerReferenceType,
  LedgerTransactionType,
  LowStockReportResponse,
  StockHealthStatus,
  StockMovementReportResponse,
} from '../types';

export interface ExpiryReportParams {
  category?: ExpiryCategory;
  medicine_id?: string;
  include_safe?: boolean;
  include_zero_stock?: boolean;
  page?: number;
  page_size?: number;
}

export interface LowStockReportParams {
  status?: StockHealthStatus;
  category?: string;
  include_inactive?: boolean;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface ValuationReportParams {
  medicine_id?: string;
  batch_id?: string;
  page?: number;
  page_size?: number;
}

export interface StockMovementReportParams {
  date_from?: string;
  date_to?: string;
  medicine_id?: string;
  batch_id?: string;
  transaction_type?: LedgerTransactionType;
  reference_type?: LedgerReferenceType;
  inventory_bucket?: 'SELLABLE' | 'QUARANTINED' | 'BLOCKED';
  sort_dir?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export const reportsApi = {
  getDashboardSummary(signal?: AbortSignal): Promise<DashboardSummaryRead> {
    return apiRequest<DashboardSummaryRead>('/reports/dashboard', {
      method: 'GET',
      signal,
    });
  },

  getExpiryReport(
    params: ExpiryReportParams = {},
    signal?: AbortSignal,
  ): Promise<ExpiryReportResponse> {
    return apiRequest<ExpiryReportResponse>('/reports/expiry', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getLowStockReport(
    params: LowStockReportParams = {},
    signal?: AbortSignal,
  ): Promise<LowStockReportResponse> {
    return apiRequest<LowStockReportResponse>('/reports/low-stock', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getInventoryValuation(
    params: ValuationReportParams = {},
    signal?: AbortSignal,
  ): Promise<InventoryValuationReportRead> {
    return apiRequest<InventoryValuationReportRead>('/reports/inventory-valuation', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getStockMovements(
    params: StockMovementReportParams = {},
    signal?: AbortSignal,
  ): Promise<StockMovementReportResponse> {
    return apiRequest<StockMovementReportResponse>('/reports/stock-movements', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },
};
