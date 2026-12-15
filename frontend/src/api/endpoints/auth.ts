import { apiRequest, refreshSessionSingleFlight } from '../client';
import type {
  ChangePasswordRequest,
  CurrentUserResponse,
  LoginRequest,
  MessageResponse,
  TokenResponse,
} from '../types';

export const authApi = {
  login(payload: LoginRequest): Promise<TokenResponse> {
    return apiRequest<TokenResponse>('/auth/login', {
      method: 'POST',
      body: payload,
      skipAuth: true,
      skipAuthRefresh: true,
    });
  },

  refresh(): Promise<TokenResponse> {
    return refreshSessionSingleFlight();
  },

  logout(): Promise<MessageResponse> {
    return apiRequest<MessageResponse>('/auth/logout', {
      method: 'POST',
      requireCsrf: true,
      skipAuthRefresh: true,
    });
  },

  getMe(): Promise<CurrentUserResponse> {
    return apiRequest<CurrentUserResponse>('/auth/me', {
      method: 'GET',
    });
  },

  changePassword(payload: ChangePasswordRequest): Promise<MessageResponse> {
    return apiRequest<MessageResponse>('/auth/change-password', {
      method: 'POST',
      body: payload,
    });
  },
};
