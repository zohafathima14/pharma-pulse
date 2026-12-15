import { apiRequest } from '../client';
import type {
  PaginatedResponse,
  SessionRevocationResponse,
  UserCreate,
  UserRead,
  UserUpdate,
} from '../types';

export interface ListUsersParams {
  page?: number;
  page_size?: number;
}

export const usersApi = {
  list(
    params: ListUsersParams = {},
    signal?: AbortSignal,
  ): Promise<PaginatedResponse<UserRead>> {
    return apiRequest<PaginatedResponse<UserRead>>('/users', {
      method: 'GET',
      query: { ...params },
      signal,
    });
  },

  getById(userId: string, signal?: AbortSignal): Promise<UserRead> {
    return apiRequest<UserRead>(`/users/${userId}`, {
      method: 'GET',
      signal,
    });
  },

  create(payload: UserCreate): Promise<UserRead> {
    return apiRequest<UserRead>('/users', {
      method: 'POST',
      body: payload,
    });
  },

  update(userId: string, payload: UserUpdate): Promise<UserRead> {
    return apiRequest<UserRead>(`/users/${userId}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  revokeSessions(userId: string): Promise<SessionRevocationResponse> {
    return apiRequest<SessionRevocationResponse>(`/users/${userId}/revoke-sessions`, {
      method: 'POST',
    });
  },
};
