import { apiRequest } from '../client';
import type {
  MedicineCreate,
  MedicineRead,
  MedicineSortField,
  MedicineUpdate,
  PaginatedResponse,
  StatusUpdateRequest,
} from '../types';

export interface ListMedicinesParams {
  page?: number;
  page_size?: number;
  search?: string;
  category?: string;
  manufacturer?: string;
  is_active?: boolean;
  sort_by?: MedicineSortField;
  sort_dir?: 'asc' | 'desc';
}

export const medicinesApi = {
  list(
    params: ListMedicinesParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<MedicineRead>> {
    return apiRequest<PaginatedResponse<MedicineRead>>('/medicines', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(medicineId: string, signal?: AbortSignal): Promise<MedicineRead> {
    return apiRequest<MedicineRead>(`/medicines/${medicineId}`, {
      method: 'GET',
      signal,
    });
  },

  create(payload: MedicineCreate): Promise<MedicineRead> {
    return apiRequest<MedicineRead>('/medicines', {
      method: 'POST',
      body: payload,
    });
  },

  update(medicineId: string, payload: MedicineUpdate): Promise<MedicineRead> {
    return apiRequest<MedicineRead>(`/medicines/${medicineId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  updateStatus(medicineId: string, payload: StatusUpdateRequest): Promise<MedicineRead> {
    return apiRequest<MedicineRead>(`/medicines/${medicineId}/status`, {
      method: 'PATCH',
      body: payload,
    });
  },
};
