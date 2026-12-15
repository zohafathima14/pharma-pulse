import { apiRequest } from '../client';
import type { AuditEventRead, PaginatedResponse } from '../types';

export interface ListAuditEventsParams {
  page?: number;
  page_size?: number;
  action?: string;
  entity_type?: string;
  actor_user_id?: string;
}

export const auditApi = {
  list(
    params: ListAuditEventsParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<AuditEventRead>> {
    return apiRequest<PaginatedResponse<AuditEventRead>>('/audit-events', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },
};
