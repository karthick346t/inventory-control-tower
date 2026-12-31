import { apiFetch } from './session'
import type { AssistantAnswer, AssistantIntent, FilterOptions, Insights, Performance, Ranking, Scope } from '../types/leadership'

async function report<T>(path: string, scope: Scope, signal: AbortSignal, order?: Ranking) {
  const params = new URLSearchParams()
  if (scope.year) params.set('year', String(scope.year))
  if (scope.month) params.set('month', String(scope.month))
  scope.categories.forEach(id => params.append('categories', id))
  scope.regions.forEach(region => params.append('regions', region))
  scope.rscs.forEach(rsc => params.append('rscs', rsc))
  if (order) {
    params.set('ranking', order.ranking)
    params.set('count', String(order.count))
  }
  const response = await apiFetch('/api/v1/leadership/' + path + '?' + params, { signal })
  if (response.status === 403) throw new Error('Leadership requires a director development account.')
  if (!response.ok) throw new Error('Leadership reporting is temporarily unavailable.')
  const data: T = await response.json()
  return { data, today: response.headers.get('X-Business-Date') ?? '' }
}

export function getOptions(signal: AbortSignal) {
  return report<FilterOptions>('options', { regions: [], rscs: [], categories: [] }, signal)
}

export function getInsights(scope: Scope, signal: AbortSignal) {
  return report<Insights>('insights', scope, signal)
}

export function getPerformance(scope: Scope, signal: AbortSignal, order: Ranking) {
  return report<Performance>('rsc-performance', scope, signal, order)
}

export async function askAssistant(question: string, filters: Scope, history: AssistantIntent[], signal: AbortSignal): Promise<AssistantAnswer> {
  const response = await apiFetch('/api/v1/leadership/assistant', {
    method: 'POST', signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, filters, history }),
  })
  if (!response.ok) throw new Error('Assistant unavailable')
  return response.json()
}
