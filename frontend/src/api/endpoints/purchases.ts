import { apiRequest } from '../client';
import type {
  PaginatedResponse,
  PurchaseCreate,
  PurchaseLineCreate,
  PurchaseLineRead,
  PurchaseLineUpdate,
  PurchaseRead,
  PurchaseSortField,
  PurchaseStatus,
  PurchaseUpdate,
} from '../types';

export interface ListPurchasesParams {
  page?: number;
  page_size?: number;
  supplier_id?: string;
  status?: PurchaseStatus;
  date_from?: string;
  date_to?: string;
  search?: string;
  sort_by?: PurchaseSortField;
  sort_dir?: 'asc' | 'desc';
}

export const purchasesApi = {
  list(
    params: ListPurchasesParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<PurchaseRead>> {
    return apiRequest<PaginatedResponse<PurchaseRead>>('/purchases', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(purchaseId: string, signal?: AbortSignal): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}`, {
      method: 'GET',
      signal,
    });
  },

  listLines(purchaseId: string, signal?: AbortSignal): Promise<PurchaseLineRead[]> {
    return apiRequest<PurchaseLineRead[]>(`/purchases/${purchaseId}/lines`, {
      method: 'GET',
      signal,
    });
  },

  createDraft(payload: PurchaseCreate, idempotencyKey: string): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>('/purchases', {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },

  updateDraft(purchaseId: string, payload: PurchaseUpdate): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  addLine(purchaseId: string, payload: PurchaseLineCreate): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}/lines`, {
      method: 'POST',
      body: payload,
    });
  },

  updateLine(
    purchaseId: string,
    lineId: string,
    payload: PurchaseLineUpdate,
  ): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}/lines/${lineId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  receive(purchaseId: string, idempotencyKey: string): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}/receive`, {
      method: 'POST',
      idempotencyKey,
    });
  },

  cancel(
    purchaseId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<PurchaseRead> {
    return apiRequest<PurchaseRead>(`/purchases/${purchaseId}/cancel`, {
      method: 'POST',
      body: { reason },
      idempotencyKey,
    });
  },
};
