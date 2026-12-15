import { apiRequest } from '../client';
import type {
  PaginatedResponse,
  ReturnApprovalStatus,
  ReturnInspectionCreate,
  ReturnInspectionSummaryRead,
  SaleReturnCreate,
  SaleReturnRead,
  SaleReturnSortField,
  SupplierReturnCreate,
  SupplierReturnRead,
  SupplierReturnSortField,
} from '../types';

export interface ListSaleReturnsParams {
  page?: number;
  page_size?: number;
  approval_status?: ReturnApprovalStatus;
  sort_by?: SaleReturnSortField;
  sort_dir?: 'asc' | 'desc';
}

export interface ListSupplierReturnsParams {
  page?: number;
  page_size?: number;
  date_from?: string;
  date_to?: string;
  sort_by?: SupplierReturnSortField;
  sort_dir?: 'asc' | 'desc';
}

export const returnsApi = {
  listForSale(
    saleId: string,
    params: ListSaleReturnsParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<SaleReturnRead>> {
    return apiRequest<PaginatedResponse<SaleReturnRead>>(`/sales/${saleId}/returns`, {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  createForSale(
    saleId: string,
    payload: SaleReturnCreate,
    idempotencyKey: string,
  ): Promise<SaleReturnRead> {
    return apiRequest<SaleReturnRead>(`/sales/${saleId}/returns`, {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },

  getById(returnId: string, signal?: AbortSignal): Promise<SaleReturnRead> {
    return apiRequest<SaleReturnRead>(`/returns/${returnId}`, {
      method: 'GET',
      signal,
    });
  },

  getInspection(
    returnId: string,
    signal?: AbortSignal,
  ): Promise<ReturnInspectionSummaryRead> {
    return apiRequest<ReturnInspectionSummaryRead>(`/returns/${returnId}/inspection`, {
      method: 'GET',
      signal,
    });
  },

  inspect(
    returnId: string,
    payload: ReturnInspectionCreate,
    idempotencyKey: string,
  ): Promise<ReturnInspectionSummaryRead> {
    return apiRequest<ReturnInspectionSummaryRead>(`/returns/${returnId}/inspect`, {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },

  listForPurchase(
    purchaseId: string,
    params: ListSupplierReturnsParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<SupplierReturnRead>> {
    return apiRequest<PaginatedResponse<SupplierReturnRead>>(
      `/purchases/${purchaseId}/returns`,
      {
        method: 'GET',
        query: { ...params },
        signal,
      },
    );
  },

  createForPurchase(
    purchaseId: string,
    payload: SupplierReturnCreate,
    idempotencyKey: string,
  ): Promise<SupplierReturnRead> {
    return apiRequest<SupplierReturnRead>(`/purchases/${purchaseId}/returns`, {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },
};
