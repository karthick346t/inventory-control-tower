import { useEffect, useRef, useState } from 'react'
import { getTask } from '../services/completedTasks'
import type { HistoryEvent, TaskDetails } from '../types/completedTasks'
import { actionLabel, dateLabel, money, timestamp } from '../utils/format'
import { Alert } from './TaskControls'
import styles from './ViewTask.module.css'

function describeChange(field: HistoryEvent['changed_fields'][number], current: HistoryEvent, older: HistoryEvent) {
  if (field === 'due_date') return 'Due date: ' + dateLabel(older.due_date) + ' → ' + dateLabel(current.due_date)
  if (field === 'action_type') return 'Action: ' + (older.action_type ?? '—') + ' → ' + (current.action_type ?? '—')
  const percent = (value: number | null) => value === null ? '—' : value + '%'
  return 'Markdown: ' + percent(older.markdown_percentage) + ' → ' + percent(current.markdown_percentage)
}

function ActionHistory({ events }: { events: HistoryEvent[] }) {
  return <section className={styles.history} tabIndex={0} aria-label="Action history">
    <h3>Action history</h3>
    {!events.length && <p>No history available.</p>}
    <ol>
      {events.map((event, index) => {
        const older = events[index + 1]
        const name = event.attribution === 'recorded' && event.user_name
          ? [event.user_name, event.role_name].filter(Boolean).join(' · ') : 'User unavailable'
        return <li key={event.updated_at} data-status={event.status}>
          <div>
            <time dateTime={event.updated_at}>{timestamp(event.updated_at)}</time>
            <strong>{event.status}</strong>
          </div>
          <b>{name}</b>
          {event.comment && <p>{event.comment}</p>}
          {older && event.changed_fields.map(field =>
            <p key={field}>{describeChange(field, event, older)}</p>)}
        </li>
      })}
    </ol>
  </section>
}

function Details({ task }: { task: TaskDetails }) {
  const { header, product, freshness_timeline: dates, location_and_vendor: location,
    financial_outcome: outcome } = task
  return <div className={styles.content}>
    <div className={styles.left}>
      <div className={styles.summary}>
        <span>Alert: <Alert value={header.alert_type} /></span>
        <span>Status: <strong>{header.status}</strong></span>
        <span>Due date: <b>{dateLabel(header.due_date)}</b></span>
        <span>Completed: <b>{timestamp(header.completed_at)}</b></span>
      </div>
      <section>
        <h3>Product</h3>
        <dl>
          <div><dt>Task ID</dt><dd><b>{product.task_id}</b></dd></div>
          <div><dt>Article ID</dt><dd>{product.article_id}</dd></div>
          <div><dt>Article description</dt><dd><b>{product.article_description}</b></dd></div>
          <div><dt>Quantity</dt><dd>{product.quantity} cases</dd></div>
        </dl>
      </section>
      <section>
        <h3>Freshness timeline</h3>
        <dl>
          <div><dt>PO scheduled date</dt><dd>{dateLabel(dates.po_scheduled_date)}</dd></div>
          <div><dt>Date received</dt><dd>{dateLabel(dates.date_received)}</dd></div>
          <div><dt>Stop sell date</dt><dd>{dateLabel(dates.stop_sell_date)}</dd></div>
          <div><dt>Code date</dt><dd>{dateLabel(dates.code_date)}</dd></div>
        </dl>
      </section>
      <section>
        <h3>Location &amp; vendor</h3>
        <dl>
          <div><dt>PO ID</dt><dd><b>{location.po_id}</b></dd></div>
          <div><dt>Vendor</dt><dd><b>{location.vendor_name}</b></dd></div>
          <div><dt>RSC</dt><dd>{location.rsc}</dd></div>
          <div><dt>Storage</dt><dd>{location.storage_location}</dd></div>
        </dl>
      </section>
      <section>
        <h3>Financial outcome</h3>
        <dl>
          <div><dt>Cost at risk</dt><dd><b>{money(outcome.cost_at_risk)}</b></dd></div>
          <div><dt>Action</dt><dd data-action={outcome.action_type}>
            <b>{actionLabel(outcome.action_type, outcome.markdown_percentage)}</b>
          </dd></div>
          <div><dt>Value recovered</dt><dd><b>{money(outcome.value_recovered)}</b></dd></div>
          <div><dt>Shrink</dt><dd><b>{money(outcome.shrink)}</b></dd></div>
        </dl>
      </section>
    </div>
    <ActionHistory events={task.action_history} />
  </div>
}

export function ViewTask({ taskId, onClose }: { taskId: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [task, setTask] = useState<TaskDetails>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => element.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    getTask(taskId, controller.signal).then(details => {
      if (!controller.signal.aborted) setTask(details)
    }).catch(reason => {
      if (!controller.signal.aborted) {
        setError(reason instanceof TypeError ? 'Unable to load task.' : reason.message)
      }
    })
    return () => controller.abort()
  }, [taskId, attempt])

  return <dialog className={styles.dialog} ref={dialog} onClose={onClose} aria-labelledby="task-title">
    <header>
      <h2 id="task-title">View Task</h2>
      <button aria-label="Close View Task" onClick={() => dialog.current?.close()}>×</button>
    </header>
    {error ? <p role="alert">{error} <button onClick={() => setAttempt(attempt + 1)}>Retry</button></p>
      : task ? <Details task={task} /> : <p role="status">Loading task…</p>}
  </dialog>
}
