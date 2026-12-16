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


// Ordinary responses retain the original JSON contract. Never retry a streamed POST automatically.
export async function streamAnswer(path: string, options: RequestInit, update: (event: any) => void) {
  const response = await apiFetch('/api/v1/assistant' + path + '/stream', options);
  if (!response.ok || !response.body) {
    const data = await response.json().catch(()=>({}));
    throw new Error(data.error?.message || 'Не удалось отправить запрос. Проверьте настройки модели.');
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  let result;
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split('\n');
      pending = lines.pop() || '';
      for (const line of lines) {
        if (!line.startsWith('data:')) continue;
        const event = JSON.parse(line.slice(5));
        if (event.error) throw new Error(event.error);
        if (event.result) result = event.result;
        else update(event);
      }
    }
  } finally {
    reader.releaseLock();
  }
  if (!result) throw new Error('Связь прервалась. Обновите диалог перед повтором.');
  return result;
}
