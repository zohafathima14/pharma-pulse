import { apiRequest } from '../client';
import type {
  PaginatedResponse,
  SaleAllocationRead,
  SaleCreate,
  SaleInvoiceRead,
  SaleLineCreate,
  SaleLineUpdate,
  SalePreviewResponse,
  SaleRead,
  SaleSortField,
  SaleStatus,
  SaleUpdate,
} from '../types';

export interface ListSalesParams {
  page?: number;
  page_size?: number;
  status?: SaleStatus;
  date_from?: string;
  date_to?: string;
  created_by?: string;
  search?: string;
  sort_by?: SaleSortField;
  sort_dir?: 'asc' | 'desc';
}

export const salesApi = {
  list(
    params: ListSalesParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<SaleRead>> {
    return apiRequest<PaginatedResponse<SaleRead>>('/sales', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(saleId: string, signal?: AbortSignal): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}`, {
      method: 'GET',
      signal,
    });
  },

  createDraft(payload: SaleCreate, idempotencyKey: string): Promise<SaleRead> {
    return apiRequest<SaleRead>('/sales', {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },

  updateDraft(saleId: string, payload: SaleUpdate): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  addLine(saleId: string, payload: SaleLineCreate): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}/lines`, {
      method: 'POST',
      body: payload,
    });
  },

  updateLine(
    saleId: string,
    lineId: string,
    payload: SaleLineUpdate,
  ): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}/lines/${lineId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  preview(saleId: string): Promise<SalePreviewResponse> {
    return apiRequest<SalePreviewResponse>(`/sales/${saleId}/preview`, {
      method: 'POST',
    });
  },

  postSale(saleId: string, idempotencyKey: string): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}/post`, {
      method: 'POST',
      idempotencyKey,
    });
  },

  cancel(saleId: string, reason: string, idempotencyKey: string): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}/cancel`, {
      method: 'POST',
      body: { reason },
      idempotencyKey,
    });
  },

  reverse(saleId: string, reason: string, idempotencyKey: string): Promise<SaleRead> {
    return apiRequest<SaleRead>(`/sales/${saleId}/reverse`, {
      method: 'POST',
      body: { reason },
      idempotencyKey,
    });
  },

  getAllocations(saleId: string, signal?: AbortSignal): Promise<SaleAllocationRead[]> {
    return apiRequest<SaleAllocationRead[]>(`/sales/${saleId}/allocations`, {
      method: 'GET',
      signal,
    });
  },

  getInvoice(saleId: string, signal?: AbortSignal): Promise<SaleInvoiceRead> {
    return apiRequest<SaleInvoiceRead>(`/sales/${saleId}/invoice`, {
      method: 'GET',
      signal,
    });
  },
};
