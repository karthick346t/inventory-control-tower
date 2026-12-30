import { TaskId } from './TaskId'
import { useBuyerCategories } from '../context/BuyerCategories'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, Pagination } from './TaskControls'
import { OfficerReview } from './OfficerReview'
import { TaskReview } from './TaskReview'
import { ViewTask } from './ViewTask'
import type { OfficerPage, WorkItem, Worklist } from '../types/buyer'
import { actionLabel, dateLabel, money } from '../utils/format'
import shared from '../pages/CompletedTasks.module.css'
import styles from './InventoryTable.module.css'

const buyerColumns: { label: string; width: number; render: (row: WorkItem) => ReactNode }[] = [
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
const officerWidths: Record<string, number> = {
  Alert: 69, 'Article ID': 86, 'Article Name': 143, Status: 96, 'Cost at Risk': 102,
  'Stop Sell Date': 106, Freshness: 95, Quantity: 70, 'Due Date': 112,
}
const officerColumns: typeof buyerColumns = buyerColumns.flatMap(column => {
  const compact = { ...column, width: officerWidths[column.label] ?? column.width }
  if (column.label === 'Article Name') return [compact, { label: 'Task ID', width: 134, render: row => <TaskId id={row.task_id} /> }]
  if (column.label === 'Recommended Action') return [{ ...column, label: 'Action', width: 118 }]
  if (column.label === 'Quantity') return [{ ...compact, label: 'Qty', render: row => row.quantity + ' cs' }]
  return [compact]
})

interface TableProps {
  highlight?: { id: string }
  data: Worklist | OfficerPage
  busy: boolean
  selected: string[]
  change: (ids: string[]) => void
  refresh: () => void
  onPage: (page: number) => void
}

export function InventoryTable({ highlight, data, busy, selected, change, onPage, refresh }: TableProps) {
  const officer = 'eligible' in data
  const columns = officer ? officerColumns : buyerColumns
  const width = columns.reduce((sum, column) => sum + column.width, selectionWidth)
  const viewport = useRef<HTMLDivElement>(null)
  const highlighted = useRef<HTMLTableRowElement>(null)
  const lastHighlight = useRef<TableProps['highlight']>(undefined)
  useEffect(() => {
    const row = highlighted.current
    if (!row || busy || !highlight || lastHighlight.current === highlight) return
    lastHighlight.current = highlight
    row.scrollIntoView({ block: 'center', inline: 'nearest' })
    const cells = Array.from(row.cells)
    for (const cell of cells) {
      cell.animate([{ backgroundColor: 'var(--selected)' }, { backgroundColor: 'var(--selected)', offset: 0.8 },
        { backgroundColor: 'transparent' }], 3500)
    }
  }, [highlight, busy, data])
  const [availableWidth, setAvailableWidth] = useState(0)
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setAvailableWidth(entry.contentRect.width))
    observer.observe(viewport.current!)
    return () => observer.disconnect()
  }, [])
  const [review, setReview] = useState<string[]>([])
  const [task, setTask] = useState('')
  const { selected: categoryScope } = useBuyerCategories()
  useEffect(() => {
    if (!officer) {
      setReview([])
      setTask('')
    }
  }, [categoryScope, officer])
  const [pins, setPins] = useState(['Alert', 'Article ID', 'Article Name'])
  const pinned = columns.filter(column => pins.includes(column.label))
  const ordered = [...pinned, ...columns.filter(column => !pins.includes(column.label))]
  const lock = officer ? data.eligible[selected[0]] : 'Pending'
  const mixed = !lock && new Set(data.records.map(row => row.status)).size > 1
  const eligible = data.records.filter(row => !lock || row.status === lock).map(row => row.task_id)
  const all = eligible.length > 0 && eligible.every(id => selected.includes(id))
  const some = eligible.some(id => selected.includes(id))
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
        <table className={officer ? styles.officer : undefined} style={{ width }} aria-label="Inventory Action">
          <colgroup><col style={{ width: selectionWidth }} />
            {ordered.map(column => <col key={column.label} style={{ width: column.width }} />)}
          </colgroup>
          <thead><tr>
            <th className={styles.check}><input type="checkbox" aria-label={officer ? 'Select all eligible tasks on this page' : 'Select all pending tasks on this page'}
              disabled={busy || mixed || !eligible.length} checked={all}
              ref={box => { if (box) box.indeterminate = !all && some }}
              onChange={event => toggle(eligible, event.target.checked)} /></th>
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
          <tbody>{data.records.map(row => <tr key={row.task_id} ref={row.task_id === highlight?.id ? highlighted : undefined}>
            <td className={styles.check}><input type="checkbox" aria-label={'Select ' + row.task_id}
              disabled={busy || (!!lock && row.status !== lock)} checked={selected.includes(row.task_id)}
              onChange={event => toggle([row.task_id], event.target.checked)} /></td>
            {ordered.map(({ label, render }, index) => <td key={label} style={positions[index]}
              className={positions[index] ? styles.pinned : undefined}>
              {label === 'Article Name'
                ? <button disabled={busy} className={shared.article} onClick={() => setTask(row.task_id)}>
                    {row.article_name}
                  </button> : officer && label === 'Due Date' && data.deadlines[row.task_id]
                    ? <span className={data.deadlines[row.task_id] === 'today' ? styles.today : styles.overdue}>
                        {render(row)}<br />{data.deadlines[row.task_id] === 'today' ? 'Due today' : 'Overdue'}
                      </span> : render(row)}
            </td>)}
          </tr>)}</tbody>
        </table>
        {!data.total && <p role="status">No open tasks match your filters.</p>}
      </div>
      <div className={styles.footer}>
        {data.total > 0 ? <Pagination data={data} onPage={onPage}>
          <button className={styles.take} disabled={busy || !selected.length} onClick={() => setReview(selected)}>
            Take Action
          </button>
        </Pagination> : <button className={styles.take} disabled>Take Action</button>}
      </div>
    </section>
    {!!review.length && officer && <OfficerReview ids={review} status={lock}
      remove={change} close={() => setReview([])}
      saved={() => { setReview([]); change([]); refresh() }} />}
    {!!review.length && !officer && <TaskReview ids={review} remove={id => change(selected.filter(key => key !== id))} close={() => setReview([])} refresh={refresh} />}
    {task && <ViewTask openTask refresh={refresh} taskId={task} onClose={() => setTask('')} />}
  </>
}
