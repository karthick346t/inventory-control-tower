import { TaskId } from './TaskId'
import { useToast } from './Toast'
import { useEffect, useRef, useState } from 'react'
import { reviewOfficerTasks, updateOfficerTasks } from '../services/buyer'
import type { ExecutionItem, OfficerChange, Status } from '../types/buyer'
import { actionLabel, dateLabel } from '../utils/format'
import { CommonComment, TaskComment, taskComments } from './TaskComments'
import { Alert } from './TaskControls'
import { RemoveTask } from './TaskReview'
import styles from './ViewTask.module.css'

export function useExecution() {
  const notify = useToast()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const submitting = useRef(false)

  async function save(changes: OfficerChange | OfficerChange[], success: () => void) {
    if (submitting.current) return
    submitting.current = true
    setSaving(true)
    setError('')
    try {
      await updateOfficerTasks(changes)
      success()
      notify('Saved successfully.')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to update tasks.')
    } finally {
      submitting.current = false
      setSaving(false)
    }
  }
  return { saving, error, save }
}

interface ReviewProps {
  ids: string[]
  status: Status
  remove: (ids: string[]) => void
  close: () => void
  saved: () => void
}

export function OfficerReview({ ids, status, remove, close, saved }: ReviewProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [rows, setRows] = useState<ExecutionItem[]>([])
  const [failure, setFailure] = useState('')
  const { saving, error, save } = useExecution()
  const start = status === 'Assigned'
  const bulk = ids.length > 1
  const [common, setCommon] = useState(start ? taskComments.start : taskComments.complete)
  const target = start ? 'In Progress' : 'Completed'
  const count = rows.length || ids.length

  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    const controller = new AbortController()
    reviewOfficerTasks(ids, controller.signal).then(result => {
      if (controller.signal.aborted) return
      if (result.some(row => row.item.status !== status)) setFailure('Status changed. Review the worklist again.')
      else setRows(result)
    }).catch(reason => {
      if (!controller.signal.aborted) setFailure(reason.message)
    })
    return () => {
      controller.abort()
      element.close()
    }
  }, [ids, status])

  function discard(id: string) {
    const remaining = rows.filter(row => row.item.task_id !== id)
    remove(remaining.map(row => row.item.task_id))
    if (remaining.length) setRows(remaining)
    else close()
  }

  return <dialog ref={dialog} className={styles.dialog + ' ' + styles.review} aria-labelledby="batch-title"
    onCancel={event => { if (saving) event.preventDefault() }} onClose={close}>
    <header>
      <h2 id="batch-title">{start ? 'Open' : 'Update'} tasks · {count} tasks</h2>
      <button disabled={saving} aria-label="Close" onClick={close}>×</button>
    </header>
    {failure ? <p role="alert">{failure}</p> : !rows.length ? <p>Loading tasks...</p> :
      <form onSubmit={event => {
        event.preventDefault()
        const notes = new FormData(event.currentTarget)
        save(rows.map(({ item, updated_at }) => ({
          task_id: item.task_id, updated_at, status: item.status, target,
          comment: String(notes.get(item.task_id) ?? '').trim(),
        })), saved)
      }}>
        <div className={styles.rows}><table>
          <thead><tr>{['Alert', 'Task ID', 'Article name', 'Status', 'Assigned action', 'Code date',
            'Due date', 'Qty', 'RSC / Zone', 'Vendor name', 'PO ID', 'Status update', ''].map(label =>
            <th key={label}>{label}</th>)}</tr></thead>
          {rows.map(({ item, location, eligible }) => <tbody key={item.task_id}>
            <tr>
              <td><Alert value={item.alert} /></td><td><TaskId id={item.task_id} /></td><td>{item.article_name}</td>
              <td>{item.status}</td><td>{actionLabel(item.action, item.markdown_percentage)}</td>
              <td>{dateLabel(item.code_date)}</td><td>{dateLabel(item.due_date)}</td><td>{item.quantity}</td>
              <td>{item.rsc} / {location}</td><td>{item.vendor_name}</td><td>{item.po_id}</td>
              <td><b>{target}</b></td>
              <td><RemoveTask id={item.task_id} busy={saving} remove={() => discard(item.task_id)} /></td>
            </tr>
            <tr><td colSpan={13}><div className={styles.fields}>
              {!eligible && <strong>Action unavailable. Remove this task and ask the Buyer to revise it.
                {!start && ' You can still comment individually.'}</strong>}
              <label>Note (optional)
                <TaskComment name={item.task_id} defaultComment={common} bulk={bulk} />
              </label>
            </div></td></tr>
          </tbody>)}
        </table></div>
        <footer className={styles.actions}>
          {bulk && <CommonComment value={common} change={setCommon} />}
          <span role="alert">{error}</span>
          <div className={styles.reviewButtons}>
            <button type="button" disabled={saving} onClick={close}>Cancel</button>
            <button disabled={saving || rows.some(row => !row.eligible)}>Update ({count})</button>
          </div>
        </footer>
      </form>}
  </dialog>
}
