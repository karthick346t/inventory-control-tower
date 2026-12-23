import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useBuyerCategories } from '../context/BuyerCategories'
import { reviewTasks, saveTasks, TaskConflict } from '../services/buyer'
import type { ReviewItem, TaskChange } from '../types/buyer'
import type { Action } from '../types/completedTasks'
import { dateLabel, money } from '../utils/format'
import { Alert } from './TaskControls'
import styles from './ViewTask.module.css'

export function TaskFields({ task }: { task: ReviewItem }) {
  const { item, available, revision_required: revise } = task
  const pending = item.status === 'Pending'
  const [action, setAction] = useState<Action | ''>(revise ? '' : (pending ? task.recommended : item.action) ?? '')
  const dates = action ? available[action] : undefined
  const locked = !pending && !revise
  const overdue = locked && dates && item.due_date < dates.earliest
  return <fieldset className={styles.fields}>
    {!task.officer_id && <strong role="alert">Missing or conflicting officer mapping. Review required.</strong>}
    {revise && <strong>{item.action} expired under the current date rules. Replacing it restarts Assigned work with the same officer.</strong>}
    {!locked && <label>Action<select required name="action" value={action}
      onChange={event => setAction(event.target.value as Action)}>
      <option value="" disabled>Select action</option>
      {Object.keys(available).map(value => <option key={value}>{value}</option>)}
    </select></label>}
    {!locked && action === 'Markdown' && <label>Markdown %
      <input name="percentage" type="number" required min={task.markdown_min} max={task.markdown_max}
        defaultValue={item.markdown_percentage ?? ''} />
    </label>}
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

function readChange(task: ReviewItem, fields: HTMLFieldSetElement): TaskChange {
  const value = (name: string) => (fields.elements.namedItem(name) as HTMLInputElement | null)?.value ?? ''
  const { item } = task
  const action = (value('action') || item.action) as Action
  return {
    task_id: item.task_id, status: item.status, updated_at: task.updated_at, officer_id: task.officer_id!,
    action, due_date: value('due') || item.due_date, comment: value('comment').trim(),
    markdown_percentage: action !== 'Markdown' ? null
      : item.status === 'Pending' ? Number(value('percentage')) : item.markdown_percentage,
  }
}

export function useTaskSave() {
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>, tasks: ReviewItem[], finish: (success: boolean) => void) {
    event.preventDefault()
    if (saving) return
    const fields = event.currentTarget.querySelectorAll('fieldset')
    setSaving(true)
    setMessage('')
    try {
      await saveTasks(tasks.map((task, index) => readChange(task, fields[index])))
      setMessage('Saved successfully.')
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

export function TaskReview({ ids, close, refresh }: { ids: string[]; close: () => void; refresh: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const { selected } = useBuyerCategories()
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

  return <dialog className={styles.dialog + ' ' + styles.review} ref={dialog} aria-label="Review selected items"
    onCancel={event => { if (saving) event.preventDefault() }} onClose={close}>
    <header><h2>Review selected items</h2><button disabled={saving} onClick={close} aria-label="Close">×</button></header>
    {error ? <p role="alert">{error}</p> : !tasks.length ? <p>Loading selected tasks…</p> :
      <form onSubmit={event => submit(event, tasks, success => {
        refresh()
        if (success) close()
        else setError('Selection changed. Close and review the worklist again.')
      })}>
        <div className={styles.rows}><table>
          <thead><tr>{['Alert', 'Article ID', 'Article Name', 'Cost at Risk', 'Stop sell', 'Code date',
            'Qty', 'RSC', 'Vendor name', 'PO ID', 'Officer & ID', 'Action, due date and comment'].map(label =>
            <th key={label}>{label}</th>)}</tr></thead>
          <tbody>{tasks.map(task => {
            const row = task.item
            return <tr key={row.task_id}>
              <td><Alert value={row.alert} /></td><td>{row.article_id}</td><td>{row.article_name}</td>
              <td>{money(row.cost)}</td><td>{dateLabel(row.stop_sell)}</td><td>{dateLabel(row.code_date)}</td>
              <td>{row.quantity}</td><td>{row.rsc}</td><td>{row.vendor_name}</td><td>{row.po_id}</td>
              <td>{task.officer}<br />{task.officer_id}</td><td><TaskFields task={task} /></td>
            </tr>
          })}</tbody>
        </table></div>
        <footer className={styles.actions}>
          <strong>Value at risk {money(total)}</strong>
          <span role="status">{message}</span>
          <button type="button" disabled={saving} onClick={close}>Cancel</button>
          <button disabled={saving || tasks.some(task => !task.officer_id)}>Approve selected</button>
        </footer>
      </form>}
  </dialog>
}
