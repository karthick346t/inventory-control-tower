import { request } from './request'
import type { Allocation, Decision, Owner } from '../types/reallocation'

export const getOptions = (signal: AbortSignal) =>
  request<Record<string, string>>('reallocations/categories', signal)
export const getOwner = (category: string, signal: AbortSignal) =>
  request<Owner>('reallocations/categories/' + encodeURIComponent(category) + '/owner', signal)
export const submitRequest = (body: { category_id: string; from_date: string; till_date: string; reason: string }) =>
  request('reallocations', undefined, 'POST', body)
export const getRequests = (signal: AbortSignal) => request<Allocation[]>('admin/reallocations', signal)
export const review = (row: Allocation, decision: Decision) =>
  request('admin/reallocations/' + encodeURIComponent(row.request_id), undefined, 'PATCH',
    { decision, expected_status: row.action_status })
