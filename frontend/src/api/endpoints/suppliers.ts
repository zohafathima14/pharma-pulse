import { apiRequest } from '../client';
import type {
  PaginatedResponse,
  StatusUpdateRequest,
  SupplierCreate,
  SupplierRead,
  SupplierSortField,
  SupplierUpdate,
} from '../types';

export interface ListSuppliersParams {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean;
  sort_by?: SupplierSortField;
  sort_dir?: 'asc' | 'desc';
}

export const suppliersApi = {
  list(
    params: ListSuppliersParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<SupplierRead>> {
    return apiRequest<PaginatedResponse<SupplierRead>>('/suppliers', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(supplierId: string, signal?: AbortSignal): Promise<SupplierRead> {
    return apiRequest<SupplierRead>(`/suppliers/${supplierId}`, {
      method: 'GET',
      signal,
    });
  },

  create(payload: SupplierCreate): Promise<SupplierRead> {
    return apiRequest<SupplierRead>('/suppliers', {
      method: 'POST',
      body: payload,
    });
  },

  update(supplierId: string, payload: SupplierUpdate): Promise<SupplierRead> {
    return apiRequest<SupplierRead>(`/suppliers/${supplierId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  updateStatus(supplierId: string, payload: StatusUpdateRequest): Promise<SupplierRead> {
    return apiRequest<SupplierRead>(`/suppliers/${supplierId}/status`, {
      method: 'PATCH',
      body: payload,
    });
  },
};
