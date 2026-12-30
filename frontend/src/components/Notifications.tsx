import { TaskId } from './TaskId'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { inbox, markRead, unread } from '../services/notifications'
import type { NotificationItem, NotificationPage } from '../types/notifications'
import { useNotificationNavigation } from '../context/NotificationNavigation'
import { Pagination } from './TaskControls'
import styles from './Notifications.module.css'

export function NotificationBell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [count, setCount] = useState<number>()
  const pending = useRef<AbortController | null>(null)
  const refresh = useCallback(async (force = false) => {
    if (pending.current && !force) return
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    try {
      const { data } = await unread(controller.signal)
      if (!controller.signal.aborted) setCount(data.unread_count)
    } catch {
      if (!controller.signal.aborted) setCount(undefined)
    } finally {
      if (pending.current === controller) pending.current = null
    }
  }, [])

  useEffect(() => {
    const poll = () => { void refresh() }
    poll()
    const timer = window.setInterval(poll, 30000)
    window.addEventListener('focus', poll)
    return () => {
      clearInterval(timer)
      window.removeEventListener('focus', poll)
      pending.current?.abort()
      pending.current = null
    }
  }, [refresh])

  return <>
    <button className={styles.bell} aria-haspopup="dialog"
      aria-label={'Notifications, ' + (count === undefined ? 'count unavailable' : count + ' unread')}
      onClick={() => { void refresh(true); setOpen(true) }}>
      {children}
      {!!count && <span>{count}</span>}
    </button>
    {open && createPortal(<Notifications count={count} close={() => setOpen(false)} refresh={() => refresh(true)} />, document.body)}
  </>
}

function timeLabel(value: string) {
  const date = new Date(value)
  const minutes = Math.floor((Date.now() - date.getTime()) / 60000)
  if (minutes >= 0 && minutes < 60) return minutes ? minutes + ' min ago' : 'Just now'
  if (minutes >= 60 && minutes < 180) return Math.floor(minutes / 60) + ' hr ago'
  return date.toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function Notifications({ count, close, refresh }: { count: number | undefined; close: () => void; refresh: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const { navigate } = useNotificationNavigation()
  const [search, setSearch] = useState('')
  const [article, setArticle] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState<NotificationPage>()
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [loadFailed, setLoadFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => element.close()
  }, [])

  useEffect(() => {
    if (search.trim() === article) return
    const timer = setTimeout(() => { setPage(1); setArticle(search.trim()) }, 300)
    return () => clearTimeout(timer)
  }, [search, article])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setLoading(true)
    setLoadFailed(false)
    setError('')
    inbox(article, page, signal).then(result => {
      if (signal.aborted) return
      setData(result.data)
    }).catch(() => {
      if (!signal.aborted) {
        setData(undefined)
        setLoadFailed(true)
        setError('Unable to load notifications.')
      }
    }).finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [article, page, attempt])

  async function read(item?: NotificationItem) {
    if (saving || loading) return
    setSaving(true)
    setError('')
    try {
      if (!item?.is_read) await markRead(item?.notification_id)
      setData(previous => previous && ({ ...previous, records: previous.records.map(row =>
        !item || item.notification_id === row.notification_id ? { ...row, is_read: true } : row) }))
      if (!dialog.current) return
      refresh()
      if (item?.navigation_task_id && item.task_status !== 'Completed') {
        close()
        navigate(item.navigation_task_id)
      }
    } catch {
      setError('Unable to update read status. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  return <dialog ref={dialog} aria-labelledby="notifications-title" className={styles.dialog}
    onCancel={event => { event.preventDefault(); if (!saving) close() }}>
    <header><h2 id="notifications-title">Notifications</h2>
      <button aria-label="Close notifications" disabled={saving} onClick={close}>×</button></header>
    <div className={styles.search}>
      <input type="search" aria-label="Search article" placeholder="Search article" maxLength={500}
        disabled={saving} value={search} onChange={event => setSearch(event.target.value)} />
    </div>
    {error && <p role="alert">{error} {loadFailed && <button onClick={() => setAttempt(n => n + 1)}>Retry</button>}</p>}
    <div key={JSON.stringify([page, article])} className={styles.scroll} aria-busy={loading || saving}>
      <table>
        <thead><tr><th>Article</th><th>Notification</th><th>Time</th></tr></thead>
        <tbody>
          {loading ? <tr><td colSpan={3} role="status">Loading notifications…</td></tr>
            : !data?.records.length && !error ? <tr><td colSpan={3}>No matching notifications.</td></tr>
            : data?.records.map(row => <tr key={row.notification_id} data-unread={!row.is_read}
              onClick={() => read(row)}>
              <td><button disabled={saving} data-linked={!!row.navigation_task_id}
                aria-label={(row.is_read ? 'Read' : 'Unread') + ' notification for ' + (row.article_name ?? row.article_id ?? row.task_id)}>
                {row.article_name ?? row.article_id ?? '—'}</button></td>
              <td>{row.sender_name ?? row.sender_user_id ?? 'System'} · {row.task_id && <TaskId id={row.task_id} />} {row.message}</td>
              <td><time dateTime={row.created_at} title={new Date(row.created_at).toLocaleString()}>{timeLabel(row.created_at)}</time></td>
            </tr>)}
        </tbody>
      </table>
    </div>
    {data && data.total > data.page_size && <Pagination data={data} onPage={value => { if (!loading && !saving) setPage(value) }} />}
    <footer><button disabled={saving || loading || loadFailed || count === 0} onClick={() => read()}>Mark all read</button>
      <button disabled={saving} onClick={close}>Close</button></footer>
  </dialog>
}
