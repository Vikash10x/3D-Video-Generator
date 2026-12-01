import { apiRequest } from './client';
import type { BackendHealthResponse } from '../types';

export async function fetchSystemHealth(signal?: AbortSignal): Promise<BackendHealthResponse> {
  return apiRequest<BackendHealthResponse>('/health', { signal });
}
