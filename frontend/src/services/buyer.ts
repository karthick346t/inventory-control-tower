import { apiFetch } from './session'
import type { BuyerInsights, BuyerReasoning, ExecutionItem, OfficerChange, OfficerPage, OpenTask, ReviewItem, Scope, TaskChange, WorkFilters, Worklist } from '../types/buyer'

async function request<T>(path: string, signal: AbortSignal, params = new URLSearchParams(), area = 'buyer') {
  const response = await apiFetch('/api/v1/' + area + '/' + path + '?' + params, { signal })
  if (response.status === 403) throw new Error('Inventory access unavailable.')
  if (response.status === 404) throw new Error('This task is no longer available.')
  if (!response.ok) throw new Error('Unable to load aged inventory.')
  return { data: await response.json() as T, today: response.headers.get('X-Business-Date') ?? '' }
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

function workParams(filters: WorkFilters) {
  const params = scopeParams(filters)
  if (filters.taskId) params.set('task_id', filters.taskId)
  for (const field of ['alerts', 'actions', 'statuses'] as const) {
    filters[field].forEach(value => params.append(field, value))
  }
  if (filters.deadline) params.set('deadline', filters.deadline)
  if (filters.minCost) params.set('min_cost', filters.minCost)
  if (filters.maxCost) params.set('max_cost', filters.maxCost)
  if (filters.search.trim()) params.set('search', filters.search.trim())
  params.set('page', String(filters.page))
  return params
}

export function getWorklist(filters: WorkFilters, signal: AbortSignal) {
  return request<Worklist>('inventory-action', signal, workParams(filters))
}

export function getOfficerPage(filters: WorkFilters, due: string, signal: AbortSignal) {
  const params = workParams(filters)
  if (due) params.set('due_date', due)
  return request<OfficerPage>('worklist', signal, params, 'officer')
}

export async function getOfficerTask(id: string, signal: AbortSignal) {
  return (await request<OpenTask>('tasks/' + encodeURIComponent(id), signal, undefined, 'officer')).data
}

export async function getOpenTask(id: string, categories: string[], signal: AbortSignal) {
  const params = new URLSearchParams()
  categories.forEach(category => params.append('categories', category))
  return (await request<OpenTask>('tasks/' + encodeURIComponent(id), signal, params)).data
}

export async function reviewTasks(task_ids: string[], categories: string[], signal: AbortSignal) {
  const response = await apiFetch('/api/v1/buyer/review', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_ids, categories }),
  })
  if (!response.ok) throw new Error('Review unavailable.')
  return await response.json() as { items: ReviewItem[]; total: string }
}

export class TaskConflict extends Error {}

export async function getReasoning(task: ReviewItem, signal: AbortSignal): Promise<BuyerReasoning | null> {
  const response = await apiFetch('/api/v1/buyer/reasoning', {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_id: task.item.task_id, updated_at: task.updated_at }),
  })
  if (!response.ok) return null
  const result: BuyerReasoning = await response.json()
  return result.recommended === task.recommended ? result : null
}

export async function submitFeedback(receipt: string, feedback: string) {
  const response = await apiFetch('/api/v1/buyer/feedback', {
    method: 'POST', signal: AbortSignal.timeout(10000), headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ receipt, feedback }),
  })
  if (!response.ok) throw new Error('Feedback could not be saved.')
}

export async function saveTasks(changes: TaskChange[]) {
  const response = await apiFetch('/api/v1/buyer/task-changes', {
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

async function officerPost(path: string, body: unknown, signal?: AbortSignal) {
  const response = await apiFetch('/api/v1/officer/' + path, {
    method: 'POST', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.ok) {
    const { detail } = await response.json()
    throw new Error(typeof detail === 'string' ? detail : 'Check the selected tasks and notes.')
  }
  return response
}

export async function reviewOfficerTasks(ids: string[], signal: AbortSignal): Promise<ExecutionItem[]> {
  return (await officerPost('review', ids, signal)).json()
}

export async function updateOfficerTasks(change: OfficerChange | OfficerChange[]) {
  if (Array.isArray(change)) await officerPost('bulk-update', { changes: change })
  else await officerPost('update', change)
}
