import type { BuyerInsights, OpenTask, ReviewItem, Scope, TaskChange, WorkFilters, Worklist } from '../types/buyer'

async function request<T>(path: string, signal: AbortSignal, params = new URLSearchParams()) {
  const response = await fetch('/api/v1/buyer/' + path + '?' + params, { signal })
  if (response.status === 403) throw new Error('Buyer access unavailable.')
  if (response.status === 404) throw new Error('This task is no longer available.')
  if (!response.ok) throw new Error('Unable to load aged inventory.')
  return { data: await response.json() as T, today: response.headers.get('X-Business-Date') ?? '' }
}

export function getCategories(signal: AbortSignal) {
  return request<Record<string, string>>('categories', signal)
}

function scopeParams(scope: Scope) {
  const params = new URLSearchParams()
  for (const field of ['categories', 'vendors', 'rscs'] as const) {
    scope[field].forEach(value => params.append(field, value))
  }
  return params
}

export function getBuyerInsights(scope: Scope, signal: AbortSignal) {
  return request<BuyerInsights>('insights', signal, scopeParams(scope))
}

export function getWorklist(filters: WorkFilters, signal: AbortSignal) {
  const params = scopeParams(filters)
  for (const field of ['alerts', 'actions', 'statuses'] as const) {
    filters[field].forEach(value => params.append(field, value))
  }
  if (filters.deadline) params.set('deadline', filters.deadline)
  if (filters.minCost) params.set('min_cost', filters.minCost)
  if (filters.maxCost) params.set('max_cost', filters.maxCost)
  if (filters.search.trim()) params.set('search', filters.search.trim())
  params.set('page', String(filters.page))
  return request<Worklist>('inventory-action', signal, params)
}

export async function getOpenTask(id: string, categories: string[], signal: AbortSignal) {
  const params = new URLSearchParams()
  categories.forEach(category => params.append('categories', category))
  return (await request<OpenTask>('tasks/' + encodeURIComponent(id), signal, params)).data
}

export async function reviewTasks(task_ids: string[], categories: string[], signal: AbortSignal) {
  const response = await fetch('/api/v1/buyer/review', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_ids, categories }),
  })
  if (!response.ok) throw new Error('Review unavailable.')
  return await response.json() as { items: ReviewItem[]; total: string }
}

export class TaskConflict extends Error {}

export async function saveTasks(changes: TaskChange[]) {
  const response = await fetch('/api/v1/buyer/task-changes', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ changes }),
  })
  if (response.ok) return
  if (response.status === 403) throw new TaskConflict('Task access changed. Check your worklist.')
  const { detail } = await response.json()
  if (response.status === 409) throw new TaskConflict(detail)
  throw new Error(response.status === 422 && typeof detail === 'string' ? detail : 'Unable to save. Check your entries.')
}
