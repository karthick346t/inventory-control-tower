import type { NotificationPage } from '../types/notifications'
import { request } from './request'

export function unread(signal: AbortSignal) {
  return request<{ unread_count: number }>('notifications/unread-count', signal)
}

export function inbox(article: string, page: number, signal: AbortSignal) {
  const params = new URLSearchParams({ page: String(page), page_size: '9' })
  if (article) params.set('article', article)
  return request<NotificationPage>('notifications?' + params, signal)
}

export async function markRead(id?: string) {
  const path = id ? encodeURIComponent(id) + '/read' : 'read-all'
  await request('notifications/' + path, undefined, 'PATCH')
}
