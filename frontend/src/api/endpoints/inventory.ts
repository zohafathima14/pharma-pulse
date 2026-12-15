import { apiRequest } from '../client';
import type {
  AdjustmentSortField,
  AdjustmentType,
  BatchReconciliationRead,
  InventoryBucket,
  InventoryReconciliationReportRead,
  PaginatedResponse,
  StockAdjustmentCreate,
  StockAdjustmentRead,
} from '../types';

export interface ListAdjustmentsParams {
  page?: number;
  page_size?: number;
  medicine_id?: string;
  batch_id?: string;
  adjustment_type?: AdjustmentType;
  inventory_bucket?: InventoryBucket;
  date_from?: string;
  date_to?: string;
  sort_by?: AdjustmentSortField;
  sort_dir?: 'asc' | 'desc';
}

export const inventoryApi = {
  listAdjustments(
    params: ListAdjustmentsParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<StockAdjustmentRead>> {
    return apiRequest<PaginatedResponse<StockAdjustmentRead>>('/inventory/adjustments', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getAdjustment(adjustmentId: string, signal?: AbortSignal): Promise<StockAdjustmentRead> {
    return apiRequest<StockAdjustmentRead>(`/inventory/adjustments/${adjustmentId}`, {
      method: 'GET',
      signal,
    });
  },

  createAdjustment(
    payload: StockAdjustmentCreate,
    idempotencyKey: string,
  ): Promise<StockAdjustmentRead> {
    return apiRequest<StockAdjustmentRead>('/inventory/adjustments', {
      method: 'POST',
      body: payload,
      idempotencyKey,
    });
  },

  getReconciliation(signal?: AbortSignal): Promise<InventoryReconciliationReportRead> {
    return apiRequest<InventoryReconciliationReportRead>('/inventory/reconciliation', {
      method: 'GET',
      signal,
    });
  },

  getBatchReconciliation(
    batchId: string,
    signal?: AbortSignal,
  ): Promise<BatchReconciliationRead> {
    return apiRequest<BatchReconciliationRead>(`/inventory/reconciliation/${batchId}`, {
      method: 'GET',
      signal,
    });
  },
};
