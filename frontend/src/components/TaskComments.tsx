import { useState } from 'react'
import styles from './ViewTask.module.css'

export const taskComments = {
  assign: 'Task assigned for execution.',
  edit: 'Task details updated.',
  start: 'Task execution initiated.',
  progress: 'Task progress updated.',
  complete: 'Task execution completed.',
}

interface CommentProps {
  name: string
  defaultComment: string
  bulk?: boolean
  rows?: number
}

export function TaskComment({ name, defaultComment, bulk = false, rows = 1 }: CommentProps) {
  // Only an untouched or explicitly reset row follows the common comment.
  const [override, setOverride] = useState<string | null>(null)
  return <textarea name={name} rows={rows} maxLength={500} value={override ?? defaultComment}
    onChange={event => {
      const text = event.target.value
      setOverride(bulk && !text ? null : text)
    }} />
}

export function CommonComment({ value, change }: { value: string; change: (value: string) => void }) {
  return <div className={styles.fields + ' ' + styles.commonComment}>
    <label>Common comment (optional)
      <textarea rows={1} maxLength={500} value={value} onChange={event => change(event.target.value)} />
    </label>
  </div>
}
