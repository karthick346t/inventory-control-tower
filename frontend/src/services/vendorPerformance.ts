import { apiFetch } from './session'
import type { VendorPage, VendorQuery } from '../types/vendorPerformance'

export async function getVendors(query: VendorQuery, signal: AbortSignal, context: 'buyer' | 'leadership' = 'buyer') {
  const params = new URLSearchParams({ page: String(query.page) })
  if (query.sortBy) params.set('sort_by', query.sortBy)
  if (query.pageSize) params.set('page_size', String(query.pageSize))
  if (query.year) params.set('year', String(query.year))
  if (query.month) params.set('month', String(query.month))
  if (query.search.trim()) params.set('vendor_search', query.search.trim())
  query.rscs.forEach(value => params.append('rscs', value))
  params.set('sort_order', query.sortOrder)

  const path = context === 'leadership' ? '/api/v1/leadership/vendor-performance' : '/api/v1/vendor-performance'
  const response = await apiFetch(path + '?' + params, { signal })
  if (response.status === 403) throw new Error('Vendor Performance access denied.')
  if (!response.ok) throw new Error('Vendor Performance is temporarily unavailable.')
  const data: VendorPage = await response.json()
  return { data, today: response.headers.get('X-Business-Date') ?? '' }
}
