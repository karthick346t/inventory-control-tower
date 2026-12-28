import { apiFetch } from './session'
export async function request<T>(path: string, signal?: AbortSignal, method = 'GET', body?: object) {
  const response = await apiFetch('/api/v1/' + path, {
    method, signal, headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail
    throw new Error(typeof detail === 'string' ? detail : 'Request failed. Please try again.')
  }
  return { data: (response.status === 204 ? undefined : await response.json()) as T, today: response.headers.get('X-Business-Date') ?? '' }
}
