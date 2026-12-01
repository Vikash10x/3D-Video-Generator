import { apiRequest, clearStoredToken, setStoredToken } from './client';
import type { AuthResponse, AuthUser } from '../types';

export async function register(
  name: string,
  email: string,
  password: string
): Promise<AuthResponse> {
  const data = await apiRequest<AuthResponse>('/auth/register', {
    method: 'POST',
    body: { name, email, password },
  });
  setStoredToken(data.token);
  return data;
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  const data = await apiRequest<AuthResponse>('/auth/login', {
    method: 'POST',
    body: { email, password },
  });
  setStoredToken(data.token);
  return data;
}

export async function getCurrentUser(signal?: AbortSignal): Promise<AuthUser> {
  const data = await apiRequest<{ user: AuthUser }>('/auth/me', {
    method: 'GET',
    auth: true,
    signal,
  });
  return data.user;
}

export function logout(): void {
  clearStoredToken();
}
