import { apiFetch } from '../api';

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

export class ApiError extends Error {
  constructor(public status: number, public code: string, message = 'Не удалось выполнить запрос') {
    super(message);
  }
}

export interface AuthClient { request(path: string): Promise<unknown> }
export const diagramAuth: AuthClient = {
  async request(path) {
    const response = await apiFetch(path);
    if (!response.ok) throw new ApiError(response.status, 'request_failed');
    return response.json();
  },
};

export async function request<T = unknown>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await apiFetch('/api/v1/assistant' + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, data.error?.code || 'request_failed',
    typeof data.detail === 'string' ? data.detail : data.error?.message || 'Проверьте запрос и попробуйте ещё раз');
  return data;
}
