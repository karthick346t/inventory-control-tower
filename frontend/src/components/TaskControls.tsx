import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { AlertType, TaskPage } from '../types/completedTasks'
import styles from './TaskControls.module.css'

export function Alert({ value }: { value: AlertType }) {
  return <span className={value === 'High' ? styles.high : styles.medium}>{value}</span>
}

interface SelectProps<T> {
  label: string
  disabled?: boolean
  allLabel?: string
  options: readonly T[]
  selected: T[]
  onChange: (values: T[]) => void
}

export function FilterDropdown({ label, summary, disabled, children }: {
  label: string; summary: string; disabled?: boolean; children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open || disabled) return
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open, disabled])

  return <div className={styles.select} ref={root}
    onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false) }}
    onKeyDown={event => {
      if (event.key === 'Escape') {
        setOpen(false)
        trigger.current?.focus()
      }
    }}>
    <span>{label}</span>
    <button type="button" ref={trigger} disabled={disabled} aria-expanded={open} aria-label={label + ': ' + summary}
      onClick={() => setOpen(!open)} title={summary}>
      <span>{summary}</span>
    </button>
    {open && !disabled && <div className={styles.options} role="group" aria-label={label}
      onMouseDown={event => {
        // Keep the menu mounted until the native label click reaches its checkbox.
        if (!(event.target instanceof HTMLInputElement)) event.preventDefault()
      }}>
      {children}
    </div>}
  </div>
}

export function MultiSelect<T extends string>({ label, options, selected, onChange, disabled, allLabel = 'All' }: SelectProps<T>) {
  const summary = selected.length === 0 ? allLabel : selected.length === 1 ? selected[0] : selected.length + ' selected'
  return <FilterDropdown label={label} summary={summary} disabled={disabled}>
    <label><input type="checkbox" checked={!selected.length} onChange={() => onChange([])} />{allLabel}</label>
    {options.map(value => <label key={value}>
      <input type="checkbox" checked={selected.includes(value)}
        onChange={event => onChange(event.target.checked
          ? [...selected, value] : selected.filter(item => item !== value))} />
      {value}
    </label>)}
  </FilterDropdown>
}

interface VendorProps {
  options: Record<string, string>
  selected: string[]
  change: (ids: string[]) => void
}

export function Vendors(props: VendorProps) {
  const { selected, options } = props
  const ids = Object.keys(options).sort((a, b) => options[a].localeCompare(options[b]))
  const chosen = ids.filter(id => selected.includes(id))
  const summary = chosen.length === 0 ? 'All' : chosen.length === 1
    ? options[chosen[0]] + ' · ' + chosen[0] : chosen.length + ' selected'
  return <FilterDropdown label="Vendor" summary={summary}>
    <VendorOptions {...props} ids={ids} />
  </FilterDropdown>
}

function VendorOptions({ options, selected, change, ids }: VendorProps & { ids: string[] }) {
  const [search, setSearch] = useState('')
  const query = search.trim().toLowerCase()
  const literal = ids.filter(id => id.toLowerCase().includes(query) || options[id].toLowerCase().includes(query))
  const fuzzy = query.length < 4 ? [] : ids.filter(id =>
    !literal.includes(id) && (oneTypo(query, id.toLowerCase()) || partialTypo(query, options[id].toLowerCase())))
  const visible = [...literal, ...fuzzy]
  return <>
    <input className={styles.vendorSearch} type="search" aria-label="Search vendors by ID or name"
      placeholder="Search ID or name" value={search} onChange={event => setSearch(event.target.value)} />
    <label><input type="checkbox" checked={!selected.length} onChange={() => change([])} />All</label>
    {!visible.length && <p role="status">No matching vendors</p>}
    {visible.map(id => <label key={id}>
      <input type="checkbox" checked={selected.includes(id)}
        onChange={event => change(ids.filter(key => key === id ? event.target.checked : selected.includes(key)))} />
      {options[id]} · {id}
    </label>)}
  </>
}

// A partial query can be one edit away from part of a longer name, e.g. gren / Greenbank.
function partialTypo(query: string, name: string) {
  for (let start = 0; start <= name.length - query.length + 1; start++) {
    for (const length of [query.length, query.length + 1, query.length - 1]) {
      if (oneTypo(query, name.slice(start, start + length))) return true
    }
  }
  return false
}

// Match the server's single-edit fallback without treating nearby numeric IDs as typos.
function oneTypo(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1) return false
  if (a.length > b.length) return oneTypo(b, a)
  const digits = (value: string) => value.replace(/\D/g, '').split('').sort().join('')
  if (digits(a) !== digits(b)) return false
  let i = 0
  while (i < a.length && a[i] === b[i]) i++
  if (a.length < b.length) return a.slice(i) === b.slice(i + 1)
  return a.slice(i + 1) === b.slice(i + 1) ||
    (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2))
}

export function Pagination({ data, onPage, children }: { children?: ReactNode; data: Pick<TaskPage, 'total' | 'page' | 'page_size'>; onPage: (page: number) => void }) {
  const { page, page_size, total } = data
  const last = Math.ceil(total / page_size)
  const start = (page - 1) * page_size + 1
  return <nav aria-label="Table pagination" className={styles.pages}>
    <span>{start}–{Math.min(page * page_size, total)} of {total}</span>
    {children}
    <button disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">‹</button>
    Page {page} of {last}
    <button disabled={page >= last} onClick={() => onPage(page + 1)} aria-label="Next page">›</button>
  </nav>
}

export function DeadlineButtons({ value, change }: {
  value?: 'overdue' | 'today' | 'both'
  change: (value?: 'overdue' | 'today' | 'both') => void
}) {
  return (['overdue', 'today'] as const).map(key => {
    const other = key === 'today' ? 'overdue' : 'today'
    return <button key={key} aria-pressed={value === key || value === 'both'}
      onClick={() => change(value === 'both' ? other : value === key ? undefined : value ? 'both' : key)}>
      {key === 'today' ? 'Due Today' : 'Overdue'}
    </button>
  })
}
