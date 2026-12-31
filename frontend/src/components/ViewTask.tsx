import { TaskId } from './TaskId'
import { useBuyerCategories } from '../context/BuyerCategories'
import { TaskComment, taskComments } from './TaskComments'
import { useExecution } from './OfficerReview'
import { TaskFields, useTaskSave } from './TaskReview'
import { getOfficerTask, getOpenTask } from '../services/buyer'
import type { OpenTask } from '../types/buyer'
import { useEffect, useRef, useState, type ReactNode } from 'react'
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
          {older && event.changed_fields.filter(field =>
            field !== 'markdown_percentage' || !event.changed_fields.includes('action_type')
          ).map(field =>
            <p key={field}>{describeChange(field, event, older)}</p>)}
        </li>
      })}
    </ol>
  </section>
}

function Details({ task, children }: { children?: ReactNode; task: TaskDetails | OpenTask }) {
  const officerView = !!children
  const { product, freshness_timeline: dates, location_and_vendor: location } = task
  const header = 'item' in task
    ? { alert_type: task.item.alert, status: task.item.status, due_date: task.item.due_date }
    : task.header
  const outcome = 'item' in task
    ? { cost_at_risk: task.item.cost, action_type: task.item.action, markdown_percentage: task.item.markdown_percentage }
    : task.financial_outcome
  return <div className={styles.content + ('item' in task && task.item.status === 'Pending' ? ' ' + styles.pending : '')}>
    <div className={styles.left}>
      <div className={styles.summary}>
        <span>Alert: <Alert value={header.alert_type} /></span>
        <span>Status: <strong>{header.status}</strong></span>
        <span>Due date: <b>{dateLabel(header.due_date)}</b></span>
         {'item' in task ? <span>Assigned officer: <b>{task.officer ?? '—'}</b></span>
          : <span>Completed: <b>{timestamp(task.header.completed_at)}</b></span>}
      </div>
      <section>
        <h3>Product</h3>
        <dl>
          <div><dt>Task ID</dt><dd><b><TaskId id={product.task_id} /></b></dd></div>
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
        <h3>{'item' in task && !officerView ? 'Financial exposure' : 'Financial outcome'}</h3>
        <dl>
          <div><dt>Cost at risk</dt><dd><b>{money(outcome.cost_at_risk)}</b></dd></div>
          <div><dt>Action</dt><dd data-action={outcome.action_type}>
            <b>{actionLabel(outcome.action_type, outcome.markdown_percentage)}</b>
          </dd></div>
          {'item' in task ? <>
            {officerView && <><div><dt>Value recovered</dt><dd>&mdash;</dd></div>
              <div><dt>Shrink</dt><dd>&mdash;</dd></div></>}
            {!officerView && <div><dt>Recommended action</dt><dd>{task.recommended ?? '—'}</dd></div>}
            <div><dt>Vendor ID</dt><dd>{task.item.vendor_id}</dd></div>
          </> : <>
            <div><dt>Value recovered</dt><dd><b>{money(task.financial_outcome.value_recovered)}</b></dd></div>
            <div><dt>Shrink</dt><dd><b>{money(task.financial_outcome.shrink)}</b></dd></div>
          </>}
        </dl>
      </section>
      {!officerView && 'item' in task && task.item.status !== 'Pending' && <TaskFields task={task} />}

      {children}
    </div>
    <ActionHistory events={task.action_history} />
  </div>
}

export function ViewTask({ taskId, onClose, openTask = false, refresh }: { refresh?: () => void; taskId: string; openTask?: boolean; onClose: () => void }) {
  const { saving: buyerSaving, message, submit } = useTaskSave()
  const execution = useExecution()
  const saving = buyerSaving || execution.saving
  const [complete, setComplete] = useState(false)
  const { selected, officer } = useBuyerCategories()
  const dialog = useRef<HTMLDialogElement>(null)
  const [task, setTask] = useState<TaskDetails | OpenTask>()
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
    setTask(undefined)
    const request = openTask && officer ? getOfficerTask(taskId, controller.signal)
      : openTask ? getOpenTask(taskId, selected, controller.signal) : getTask(taskId, controller.signal, selected)
    request.then(details => {
      if (!controller.signal.aborted) setTask(details)
    }).catch(reason => {
      if (!controller.signal.aborted) {
        setError(reason instanceof TypeError ? 'Unable to load task.' : reason.message)
      }
    })
    return () => controller.abort()
  }, [taskId, attempt, selected, openTask, officer])

  const assigned = officer && task && 'item' in task ? task : null
  const start = assigned?.item.status === 'Assigned'
  const eligible = assigned?.item.action && assigned.available[assigned.item.action]
  const edit = !officer && task && 'item' in task && task.item.status !== 'Pending' ? task : null
  return <dialog onCancel={event => { if (saving) event.preventDefault() }} className={styles.dialog} ref={dialog} onClose={onClose} aria-labelledby="task-title">
    <header>
      <h2 id="task-title">{assigned ? 'Open Task' : edit ? 'View / Edit Task' : 'View Task'}</h2>
      <button disabled={saving} aria-label="Close View Task" onClick={() => dialog.current?.close()}>×</button>
    </header>
    {error ? <p role="alert">{error} <button onClick={() => setAttempt(attempt + 1)}>Retry</button></p>
      : assigned ? <form onSubmit={event => {
          event.preventDefault()
          const comment = String(new FormData(event.currentTarget).get('comment') ?? '').trim()
          execution.save({
            task_id: taskId, status: assigned.item.status, updated_at: assigned.updated_at,
            target: complete ? 'Completed' : 'In Progress', comment,
          }, () => {
            refresh?.()
            if (complete) onClose()
            else setAttempt(value => value + 1)
          })
        }}>
          <Details task={assigned}>
            <fieldset className={styles.fields} disabled={saving}>
              {!eligible && <strong>Action unavailable. Ask the Buyer to revise it.</strong>}
              <div>Update status
                <div className={styles.targets}>
                  <button type="button" className={styles.choice} disabled={start && !eligible}
                    aria-pressed={!complete} onClick={() => setComplete(false)}>In Progress</button>
                  <button type="button" className={styles.choice} disabled={start || !eligible}
                    aria-pressed={complete} onClick={() => setComplete(true)}>Completed</button>
                </div>
              </div>
              <label>Add comment (optional)
                <TaskComment name="comment" rows={3}
                  defaultComment={start ? taskComments.start : complete ? taskComments.complete : taskComments.progress} />
              </label>
            </fieldset>
          </Details>
          <footer className={styles.actions}>
            <span role="alert">{execution.error}</span>
            <button type="button" disabled={saving} onClick={onClose}>Close</button>
            <button disabled={saving || ((start || complete) && !eligible)}>Save changes</button>
          </footer>
        </form>
      : edit ? <form onSubmit={event => submit(event, [edit], () => {
          refresh?.()
          setAttempt(value => value + 1)
        })}>
          <Details task={edit} />
          <footer className={styles.actions}>
            <span role="status">{message}</span>
            <button type="button" disabled={saving} onClick={onClose}>Close</button>
            <button disabled={saving || !edit.officer_id || (!edit.revision_required && (!edit.item.action || !edit.available[edit.item.action]))}>
              Save changes
            </button>
          </footer>
        </form>
      : task ? <Details task={task} /> : <p role="status">Loading task…</p>}
  </dialog>
}
