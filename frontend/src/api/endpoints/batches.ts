import { apiRequest } from '../client';
import type {
  BatchRead,
  BatchSortField,
  BatchStatus,
  PaginatedResponse,
} from '../types';

export interface ListBatchesParams {
  page?: number;
  page_size?: number;
  medicine_id?: string;
  supplier_id?: string;
  status?: BatchStatus;
  batch_number?: string;
  expired_only?: boolean;
  sort_by?: BatchSortField;
  sort_dir?: 'asc' | 'desc';
}

export interface ListMedicineBatchesParams {
  page?: number;
  page_size?: number;
  status?: BatchStatus;
  expired_only?: boolean;
  sort_by?: BatchSortField;
  sort_dir?: 'asc' | 'desc';
}

export const batchesApi = {
  list(
    params: ListBatchesParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<BatchRead>> {
    return apiRequest<PaginatedResponse<BatchRead>>('/batches', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(batchId: string, signal?: AbortSignal): Promise<BatchRead> {
    return apiRequest<BatchRead>(`/batches/${batchId}`, {
      method: 'GET',
      signal,
    });
  },

  listForMedicine(
    medicineId: string,
    params: ListMedicineBatchesParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<BatchRead>> {
    return apiRequest<PaginatedResponse<BatchRead>>(`/medicines/${medicineId}/batches`, {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },
};
