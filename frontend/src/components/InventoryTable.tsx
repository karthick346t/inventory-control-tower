import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, Pagination } from './TaskControls'
import { TaskReview } from './TaskReview'
import { ViewTask } from './ViewTask'
import type { WorkItem, Worklist } from '../types/buyer'
import { actionLabel, dateLabel, money } from '../utils/format'
import shared from '../pages/CompletedTasks.module.css'
import styles from './InventoryTable.module.css'

const columns: { label: string; width: number; render: (row: WorkItem) => ReactNode }[] = [
  { label: 'Alert', width: 96, render: row => <Alert value={row.alert} /> },
  { label: 'Article ID', width: 115, render: row => <strong>{row.article_id}</strong> },
  { label: 'Article Name', width: 204, render: row => row.article_name },
  { label: 'Status', width: 125, render: row => <span className={styles.status} data-status={row.status}>{row.status}</span> },
  { label: 'Recommended Action', width: 176, render: row => actionLabel(row.action, row.markdown_percentage) },
  { label: 'Cost at Risk', width: 145, render: row => <strong>{money(row.cost)}</strong> },
  { label: 'Stop Sell Date', width: 152, render: row => dateLabel(row.stop_sell) },
  { label: 'Freshness', width: 124, render: row => row.freshness + (row.freshness === 1 ? ' day' : ' days') },
  { label: 'Quantity', width: 120, render: row => row.quantity + ' cases' },
  { label: 'Due Date', width: 142, render: row => dateLabel(row.due_date) },
  { label: 'RSC', width: 94, render: row => row.rsc },
  { label: 'Vendor ID', width: 120, render: row => row.vendor_id },
  { label: 'Vendor Name', width: 190, render: row => row.vendor_name },
  { label: 'PO ID', width: 140, render: row => row.po_id },
  { label: 'Code Date', width: 145, render: row => dateLabel(row.code_date) },
]
const selectionWidth = 42
const width = columns.reduce((sum, column) => sum + column.width, selectionWidth)

interface TableProps {
  data: Worklist
  busy: boolean
  selected: string[]
  change: (ids: string[]) => void
  refresh: () => void
  onPage: (page: number) => void
}

export function InventoryTable({ data, busy, selected, change, onPage, refresh }: TableProps) {
  const viewport = useRef<HTMLDivElement>(null)
  const [availableWidth, setAvailableWidth] = useState(0)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setAvailableWidth(entry.contentRect.width))
    observer.observe(viewport.current!)
    return () => observer.disconnect()
  }, [])
  const [review, setReview] = useState<string[]>([])
  const [task, setTask] = useState('')
  const [pins, setPins] = useState(['Alert', 'Article ID', 'Article Name'])
  const pinned = columns.filter(column => pins.includes(column.label))
  const ordered = [...pinned, ...columns.filter(column => !pins.includes(column.label))]
  const pending = data.records.filter(row => row.status === 'Pending').map(row => row.task_id)
  const all = pending.length > 0 && pending.every(id => selected.includes(id))
  const some = pending.some(id => selected.includes(id))
  function toggle(ids: string[], checked: boolean) {
    change(checked ? [...new Set([...selected, ...ids])] : selected.filter(id => !ids.includes(id)))
  }
  // Leave room for horizontal scrolling when the viewport cannot fit every pin.
  let left = selectionWidth
  const positions = pinned.map(column => {
    const offset = left
    left += column.width
    return left + 100 <= availableWidth ? { left: offset } : undefined
  })
  return <>
    <section className={shared.results} aria-label="Inventory Action results" aria-busy={busy}>
      <div ref={viewport} className={styles.scroll} tabIndex={0}>
        <table style={{ width }} aria-label="Inventory Action">
          <colgroup><col style={{ width: selectionWidth }} />
            {ordered.map(column => <col key={column.label} style={{ width: column.width }} />)}
          </colgroup>
          <thead><tr>
            <th className={styles.check}><input type="checkbox" aria-label="Select all pending tasks on this page"
              disabled={busy || !pending.length} checked={all}
              ref={box => { if (box) box.indeterminate = !all && some }}
              onChange={event => toggle(pending, event.target.checked)} /></th>
            {ordered.map(({ label }, index) => <th key={label} style={positions[index]}
              className={positions[index] ? styles.pinned : undefined}>
              <div>{label}
                <button aria-label={(pins.includes(label) ? 'Unpin ' : 'Pin ') + label}
                  aria-pressed={pins.includes(label)}
                  onClick={() => setPins(pins.includes(label) ? pins.filter(pin => pin !== label) : [...pins, label])}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <path d="M6 3h12l-2 2v6l3 3v1H5v-1l3-3V5zM12 15v7" />
                  </svg>
                </button>
              </div>
            </th>)}
          </tr></thead>
          <tbody>{data.records.map(row => <tr key={row.task_id}>
            <td className={styles.check}><input type="checkbox" aria-label={'Select ' + row.task_id}
              disabled={busy || row.status !== 'Pending'} checked={selected.includes(row.task_id)}
              onChange={event => toggle([row.task_id], event.target.checked)} /></td>
            {ordered.map(({ label, render }, index) => <td key={label} style={positions[index]}
              className={positions[index] ? styles.pinned : undefined}>
              {label === 'Article Name'
                ? <button disabled={busy} className={shared.article} onClick={() => setTask(row.task_id)}>
                    {row.article_name}
                  </button> : render(row)}
            </td>)}
          </tr>)}</tbody>
        </table>
        {!data.total && <p role="status">No open tasks match your filters.</p>}
      </div>
      <div className={styles.footer}>
        <span>{selected.length} selected</span>
        <button disabled={busy || !selected.length} onClick={() => setReview(selected)}>Review Selected</button>
        {data.total > 0 && <Pagination data={data} onPage={onPage} />}
      </div>
    </section>
    {!!review.length && <TaskReview ids={review} close={() => setReview([])} refresh={refresh} />}
    {task && <ViewTask openTask refresh={refresh} taskId={task} onClose={() => setTask('')} />}
  </>
}
