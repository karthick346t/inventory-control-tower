import { useToast } from './Toast'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { useBuyerCategories } from '../context/BuyerCategories'
import { reviewTasks, saveTasks, TaskConflict } from '../services/buyer'
import type { ReviewItem, TaskChange } from '../types/buyer'
import { createPortal } from 'react-dom'
import { actions, type Action } from '../types/completedTasks'
import { dateLabel, money } from '../utils/format'
import { Alert } from './TaskControls'
import styles from './ViewTask.module.css'

export function TaskFields({ task }: { task: ReviewItem }) {
  const { item, available, revision_required: revise } = task
  const [action, setAction] = useState<Action | ''>(revise ? '' : item.action ?? '')
  const dates = action ? available[action] : undefined
  const locked = !revise
  const overdue = locked && dates && item.due_date < dates.earliest
  return <fieldset className={styles.fields}>
    {!task.officer_id && <strong role="alert">Missing or conflicting officer mapping. Review required.</strong>}
    {revise && <strong>Action expired. Please change the action.</strong>}
    {!locked && <label>Action<select required name="action" value={action}
      onChange={event => setAction(event.target.value as Action)}>
      <option value="" disabled>Select action</option>
      {Object.keys(available).map(value => <option key={value}>{value}</option>)}
    </select></label>}
    {dates && <label>Due date
      <input key={action} type="date" name="due" min={dates.earliest} max={dates.latest}
        required={!overdue} defaultValue={locked ? overdue ? '' : item.due_date : dates.suggested} />
      {overdue && <small>Leave blank to keep overdue date.</small>}
    </label>}
    {locked && !dates && <strong role="alert">Confirmed action unavailable. Review required.</strong>}
    <label>Add comment{revise && ' (required)'}
      <textarea name="comment" maxLength={500} required={revise} rows={2} />
    </label>
  </fieldset>
}

function readChange(task: ReviewItem, fields: Element): TaskChange {
  const value = (name: string) => fields.querySelector<HTMLInputElement>('[name=' + name + ']')?.value ?? ''
  const { item } = task
  const action = (value('action') || item.action) as Action
  return {
    task_id: item.task_id, status: item.status, updated_at: task.updated_at, officer_id: task.officer_id!,
    action, due_date: value('due') || item.due_date, comment: value('comment').trim(),
    ...(action === 'Markdown' && {
      markdown_percentage: item.status === 'Pending' ? Number(value('percentage')) : item.markdown_percentage,
    }),
  }
}

export function useTaskSave() {
  const notify = useToast()
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>, tasks: ReviewItem[], finish: (success: boolean) => void) {
    event.preventDefault()
    if (saving) return
    const fields = event.currentTarget.querySelectorAll('fieldset, tbody[data-task]')
    setSaving(true)
    setMessage('')
    try {
      await saveTasks(tasks.map((task, index) => readChange(task, fields[index])))
      notify('Saved successfully.')
      finish(true)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Unable to save changes.')
      if (error instanceof TaskConflict) finish(false)
    } finally {
      setSaving(false)
    }
  }
  return { saving, message, submit }
}

export function TaskReview({ ids, close, refresh, remove }: { ids: string[]; remove: (id: string) => void; close: () => void; refresh: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const { selected } = useBuyerCategories()
  const [removing, setRemoving] = useState(false)
  const [total, setTotal] = useState('')
  const [tasks, setTasks] = useState<ReviewItem[]>([])
  const [error, setError] = useState('')
  const { saving, message, submit } = useTaskSave()
  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => element.close()
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    setTasks([])
    reviewTasks(ids, selected, controller.signal).then(result => {
      if (controller.signal.aborted) return
      setTotal(result.total)
      setTasks(result.items)
    }).catch(() => {
      if (!controller.signal.aborted) setError('Selection unavailable. Close and review the worklist again.')
    })
    return () => controller.abort()
  }, [ids, selected])

  async function removeTask(id: string) {
    const remaining = tasks.filter(task => task.item.task_id !== id)
    if (!remaining.length) {
      remove(id)
      close()
      return
    }
    setRemoving(true)
    try {
      const result = await reviewTasks(remaining.map(task => task.item.task_id), selected, new AbortController().signal)
      setTotal(result.total)
      setTasks(remaining)
      remove(id)
    } catch {
      setError('Selection unavailable. Close and review the worklist again.')
    } finally {
      setRemoving(false)
    }
  }

  return <dialog className={styles.dialog + ' ' + styles.review} ref={dialog} aria-label="Review selected items"
    onCancel={event => { if (saving || removing) event.preventDefault() }} onClose={close}>
    <header><h2>Review selected items</h2><button disabled={saving || removing} onClick={close} aria-label="Close">×</button></header>
    {error ? <p role="alert">{error}</p> : !tasks.length ? <p>Loading selected tasks…</p> :
      <form onSubmit={event => submit(event, tasks, success => {
        refresh()
        if (success) close()
        else setError('Selection changed. Close and review the worklist again.')
      })}>
        <div className={styles.rows}><table>
          <thead><tr>{['Alert', 'Article ID', 'Article Name', 'Cost at Risk', 'Stop sell', 'Code date',
            'Due date', 'Qty', 'RSC', 'Vendor name', 'PO ID', 'Officer & ID', 'Action', ''].map(label =>
            <th key={label}>{label}</th>)}</tr></thead>
          {tasks.map(task => <ReviewRow key={task.item.task_id} task={task} busy={saving || removing}
            remove={() => removeTask(task.item.task_id)} />)}
        </table></div>
        <footer className={styles.actions}>
          <strong>Value at risk {money(total)}</strong>
          <span role="status">{message}</span>
          <button type="button" disabled={saving || removing} onClick={close}>Cancel</button>
          <button disabled={saving || removing || tasks.some(task => !task.officer_id)}>Approve selected</button>
        </footer>
      </form>}
  </dialog>
}

function MarkdownInput({ task, value, change }: {
  task: ReviewItem; value: string; change: (value: string) => void
}) {
  const errorId = useId()
  const [touched, setTouched] = useState(false)
  const number = Number(value)
  const invalid = touched && (value === '' || !Number.isInteger(number)
    || number < task.markdown_min || number > task.markdown_max)
  return <label className={styles.percentage}>Markdown %
    <input type="number" name="percentage" required step="1" min={task.markdown_min} max={task.markdown_max}
      value={value} aria-invalid={invalid}
      onInput={() => setTouched(true)}
      onInvalid={event => {
        event.preventDefault()
        setTouched(true)
      }}
      onChange={event => change(event.target.value)}
      aria-describedby={invalid ? errorId : undefined} />
    {invalid && <small id={errorId}>Enter a whole number from {task.markdown_min} to {task.markdown_max}.</small>}
  </label>
}

function ReviewRow({ task, busy, remove }: { task: ReviewItem; busy: boolean; remove: () => void }) {
  const row = task.item
  const [action, setAction] = useState(task.recommended)
  const [percentage, setPercentage] = useState('')
  const [editing, setEditing] = useState(false)
  const due = useRef<HTMLInputElement>(null)
  const dates = action ? task.available[action] : undefined

  function apply(next: Action, value: string) {
    setPercentage(next === 'Markdown' ? value : '')
    setAction(next)
    if (due.current) due.current.value = task.available[next]!.suggested
    setEditing(false)
  }

  return <tbody data-task={row.task_id}>
    <tr>
      <td><Alert value={row.alert} /></td><td>{row.article_id}</td><td>{row.article_name}</td>
      <td>{money(row.cost)}</td><td>{dateLabel(row.stop_sell)}</td><td>{dateLabel(row.code_date)}</td>
      <td><input ref={due} name="due" aria-label={'Due date for ' + row.task_id} type="date" required
        min={dates?.earliest} max={dates?.latest} defaultValue={dates?.suggested} /></td>
      <td>{row.quantity}</td><td>{row.rsc}</td><td>{row.vendor_name}</td><td>{row.po_id}</td>
      <td>{task.officer ?? 'Check officer mapping'}<br />{task.officer_id}</td>
      <td>
        <input type="hidden" name="action" value={action ?? ''} />
        <button className={styles.choice} type="button" disabled={busy} onClick={() => setEditing(true)}>
          {action ?? 'Select action'}
        </button>
        {editing && <Recommendation task={task} current={action} percentage={percentage} save={apply} close={() => setEditing(false)} />}
      </td>
      <td><RemoveTask id={row.task_id} busy={busy} remove={remove} /></td>
    </tr>
    <tr><td colSpan={14}>
      <div className={styles.fields}>
        {action === 'Markdown' && <MarkdownInput task={task} value={percentage} change={setPercentage} />}
        <label>Instruction<textarea name="comment" maxLength={500} rows={1} /></label>
      </div>
    </td></tr>
  </tbody>
}

function Recommendation({ task, current, percentage, save, close }: {
  task: ReviewItem; current: Action | null; percentage: string; save: (action: Action, value: string) => void; close: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [choice, choose] = useState(current)
  const [draft, setDraft] = useState(percentage)
  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => element.close()
  }, [])

  return createPortal(<dialog ref={dialog} className={styles.dialog + ' ' + styles.recommendation}
    onClose={close} aria-label="Action Recommendation">
    <header><h2>Action Recommendation</h2><button type="button" aria-label="Close recommendation" onClick={close}>×</button></header>
    <form onSubmit={event => {
      event.preventDefault()
      event.stopPropagation()
      if (choice && task.available[choice]) save(choice, draft)
    }}>
      <div className={styles.body}>
        <section><h3>AI reasoning</h3></section>
        <div role="group" aria-label="Action">
          {actions.map(action => <button key={action} type="button" className={styles.choice}
            aria-pressed={choice === action} disabled={!task.available[action]} onClick={() => choose(action)}>
            {action}
          </button>)}
        </div>
        {choice === 'Markdown' && <MarkdownInput task={task} value={draft} change={setDraft} />}
        <label>Feedback (optional)<textarea rows={3} autoComplete="off" /></label>
      </div>
      <footer className={styles.actions}>
        <span />
        <button type="button" onClick={close}>Close</button>
        <button type="submit" disabled={!choice || !task.available[choice]}>
          Save changes
        </button>
      </footer>
    </form>
  </dialog>, document.body)
}


export function RemoveTask({ id, busy, remove }: { id: string; busy: boolean; remove: () => void }) {
  return <button type="button" className={styles.remove} disabled={busy}
    aria-label={'Remove ' + id} title={'Remove ' + id} onClick={remove}>
    <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7" />
    </svg>
  </button>
}
