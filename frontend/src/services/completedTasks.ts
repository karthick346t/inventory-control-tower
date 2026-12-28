import { apiFetch } from './session'
import type { TaskDetails, TaskPage, TaskQuery } from '../types/completedTasks'

const endpoint = '/api/v1/completed-tasks'

async function request(path: string, signal: AbortSignal) {
  const response = await apiFetch(endpoint + path, { signal })
  if (response.status === 403) throw new Error('Completed Tasks access denied.')
  if (response.status === 404) throw new Error('This task is unavailable.')
  if (response.status === 422) throw new Error('Check the selected filters.')
  if (!response.ok) throw new Error('Completed Tasks is temporarily unavailable.')
  return response
}

export async function getTasks(query: TaskQuery, signal: AbortSignal) {
  const params = new URLSearchParams({ page: String(query.page), page_size: '25' })
  if (query.from) params.set('from_date', query.from)
  if (query.to) params.set('to_date', query.to)
  if (query.search.trim()) params.set('article_search', query.search.trim())
  for (const id of query.categories ?? []) params.append('categories', id)
  for (const rsc of query.rscs) params.append('rscs', rsc)
  for (const alert of query.alerts) params.append('alert_types', alert)
  for (const action of query.actions) params.append('action_types', action)
  if (query.sort) {
    params.set('sort_by', 'value_recovered')
    params.set('sort_order', query.sort)
  }
  const response = await request('?' + params, signal)
  const today = response.headers.get('X-Business-Date')
  if (!today) throw new Error('Business date unavailable. Restart the backend.')
  const data: TaskPage = await response.json()
  return { data, today }
}

export async function getTask(id: string, signal: AbortSignal, categories: string[] = []): Promise<TaskDetails> {
  const params = new URLSearchParams()
  categories.forEach(id => params.append('categories', id))
  const response = await request('/' + encodeURIComponent(id) + '?' + params, signal)
  return response.json()
}
