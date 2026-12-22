import type { Action } from '../types/completedTasks'

export function dateLabel(value: string) {
  if (!value) return '—'
  const date = new Date(value.slice(0, 10) + 'T00:00:00Z')
  const month = date.toLocaleString('en-US', { month: 'short', timeZone: 'UTC' })
  return value.slice(8, 10) + ' ' + month + ' ' + value.slice(0, 4)
}

// The API already converts timestamps to the business timezone.
export function timestamp(value: string) {
  return dateLabel(value) + ' · ' + value.slice(11, 16)
}

export function defaultStart(today: string) {
  if (!today) return ''
  const start = new Date(today)
  start.setUTCDate(start.getUTCDate() - 29)
  return start.toISOString().slice(0, 10)
}

export function money(value: string | null) {
  if (value === null) return '—'
  const [whole, cents] = value.split('.')
  return '$' + BigInt(whole).toLocaleString('en-CA') + '.' + (cents ?? '').padEnd(2, '0')
}

export function actionLabel(action: Action | null, percent: number | null) {
  return action === 'Markdown' && percent !== null ? 'Markdown ' + percent + '%' : action ?? '—'
}
