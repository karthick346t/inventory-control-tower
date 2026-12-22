import { useEffect, useRef, useState } from 'react'
import type { AlertType, TaskPage } from '../types/completedTasks'
import styles from './TaskControls.module.css'

export function Alert({ value }: { value: AlertType }) {
  return <span className={value === 'High' ? styles.high : styles.medium}>{value}</span>
}

interface SelectProps<T> {
  label: string
  options: readonly T[]
  selected: T[]
  onChange: (values: T[]) => void
}

export function MultiSelect<T extends string>({ label, options, selected, onChange }: SelectProps<T>) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])

  const summary = selected.length === 0 ? 'All' : selected.join(', ')
  return <div className={styles.select} ref={root}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false) }}
    onKeyDown={event => {
      if (event.key === 'Escape') {
        setOpen(false)
        trigger.current?.focus()
      }
    }}>
    <span>{label}</span>
    <button type="button" ref={trigger} aria-expanded={open} aria-label={label + ': ' + summary}
      onClick={() => setOpen(!open)} title={summary}>
      <span>{summary}</span>
    </button>
    {open && <div className={styles.options} role="group" aria-label={label}
      onMouseDown={event => {
        // Keep the menu mounted until the native label click reaches its checkbox.
        if (!(event.target instanceof HTMLInputElement)) event.preventDefault()
      }}>
      <label><input type="checkbox" checked={!selected.length} onChange={() => onChange([])} />All</label>
      {options.map(value => <label key={value}>
        <input type="checkbox" checked={selected.includes(value)}
          onChange={event => onChange(event.target.checked
            ? [...selected, value] : selected.filter(item => item !== value))} />
        {value}
      </label>)}
    </div>}
  </div>
}

export function Pagination({ data, onPage }: { data: Pick<TaskPage, 'total' | 'page' | 'page_size'>; onPage: (page: number) => void }) {
  const { page, page_size, total } = data
  const last = Math.ceil(total / page_size)
  const start = (page - 1) * page_size + 1
  return <nav aria-label="Table pagination" className={styles.pages}>
    <span>{start}–{Math.min(page * page_size, total)} of {total}</span>
    <button disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">‹</button>
    Page {page} of {last}
    <button disabled={page >= last} onClick={() => onPage(page + 1)} aria-label="Next page">›</button>
  </nav>
}
