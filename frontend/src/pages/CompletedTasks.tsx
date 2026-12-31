import { TaskId } from '../components/TaskId'
import { buyerHistoryTitle } from '../routes/screens'
import { useBuyerCategories } from '../context/BuyerCategories'
import { useEffect, useRef, useState } from 'react'
import { Icon } from '../components/Workspace'
import { Alert, MultiSelect, Pagination } from '../components/TaskControls'
import { ViewTask } from '../components/ViewTask'
import { getTasks } from '../services/completedTasks'
import { alerts, actions, type TaskPage, type TaskQuery } from '../types/completedTasks'
import { actionLabel, dateLabel, money } from '../utils/format'
import styles from './CompletedTasks.module.css'

const defaults: TaskQuery = {
  from: '', to: '', rscs: [], alerts: [], actions: [], search: '', sort: null, page: 1,
}

export function DateField({ label, value, min, max, onChange, emptyLabel }: {
  label: string; value: string; emptyLabel?: string; min?: string; max?: string; onChange: (date: string) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  function openCalendar() {
    const field = input.current
    if (!field) return
    field.focus()
    if (field.showPicker) field.showPicker()
    else field.click()
  }
  return <div>
    <label htmlFor={label}>{label}</label>
    <div className={styles.date}>
      <span aria-hidden="true">{!value && emptyLabel ? emptyLabel : dateLabel(value)}</span>
      <input ref={input} id={label} type="date" value={value} min={min} max={max}
        onChange={event => onChange(event.target.value)} />
      <button aria-label={'Open ' + label + ' calendar'} onClick={openCalendar}>
        <Icon name="calendar" />
      </button>
    </div>
  </div>
}

export function CompletedTasks() {
  const { selected, ready, buyer } = useBuyerCategories()
  const title = buyer ? buyerHistoryTitle : 'Completed Tasks'
  const [query, setQuery] = useState<TaskQuery>(defaults)
  const [search, setSearch] = useState('')
  const [rscOptions, setRscOptions] = useState<string[]>([])
  const [data, setData] = useState<TaskPage>()
  const [error, setError] = useState('')
  const [taskId, setTaskId] = useState('')
  const invalid = Boolean(query.from && query.to && query.from > query.to)
  const pendingSearch = search !== query.search

  useEffect(() => {
    setQuery(current => current.page === 1 ? current : { ...current, page: 1 })
    setTaskId('')
  }, [selected])

  useEffect(() => {
    if (!pendingSearch) return
    const timer = window.setTimeout(() => {
      setQuery(current => ({ ...current, search, page: 1 }))
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search, pendingSearch])

  useEffect(() => {
    setError('')
    if (!ready || invalid || pendingSearch) return
    const controller = new AbortController()
    getTasks({ ...query, categories: selected }, controller.signal).then(result => {
      if (controller.signal.aborted) return
      setRscOptions(result.data.rsc_options)
      setData(result.data)
    }).catch(reason => {
      if (!controller.signal.aborted) {
        setError(reason instanceof TypeError ? 'Could not connect to the server.' : reason.message)
      }
    })
    return () => controller.abort()
  }, [query, invalid, pendingSearch, selected, ready])

  // Leave both dates out of the first request so FastAPI chooses the business day.
  const from = query.from || data?.default_from_date || ''
  const to = query.to || data?.default_to_date || ''
  function filter(changes: Partial<TaskQuery>) {
    setQuery(current => ({ ...current, page: 1, ...changes }))
  }
  function clear() {
    setSearch('')
    setQuery({ ...defaults, sort: query.sort })
  }
  const nextSort = query.sort === null ? 'asc' : query.sort === 'asc' ? 'desc' : null
  const direction = query.sort === 'asc' ? 'ascending' : query.sort === 'desc' ? 'descending' : 'none'
  return <>
    <h1 className={styles.title}>{title}</h1>
    <div className={styles.filters} role="group" aria-label={title + ' filters'}>
      <DateField label="From" value={from} max={to}
        onChange={value => { if (value) filter({ from: value, to }) }} />
      <DateField label="To" value={to} min={from}
        onChange={value => { if (value) filter({ from, to: value }) }} />
      <MultiSelect label="RSC" options={rscOptions} selected={query.rscs}
        onChange={values => filter({ rscs: values })} />
      <MultiSelect label="Alert" options={alerts} selected={query.alerts}
        onChange={values => filter({ alerts: values })} />
      <MultiSelect label="Action type" options={actions} selected={query.actions}
        onChange={values => filter({ actions: values })} />
      <label>Article
        <input type="search" placeholder="Search article" maxLength={500} value={search}
          onChange={event => setSearch(event.target.value)} />
      </label>
      <button onClick={clear}>Clear all filters</button>
    </div>
    {invalid ? <p role="alert">From date must be on or before To date.</p>
      : error ? <p role="alert" className={styles.message}>{error} <button onClick={() => filter({})}>Retry</button></p>
      : !data ? <p role="status" className={styles.message}>Loading completed tasks…</p>
      : <section className={styles.results} aria-label={title + ' results'}>
        <div className={styles.scroll} tabIndex={0}>
          <table aria-label={title}>
            <thead><tr>
              <th>Task ID</th><th>Alert</th><th>Action type</th><th>Article ID</th>
              <th>Article name</th><th>RSC</th><th>Completed date</th>
              <th aria-sort={direction} tabIndex={0} aria-describedby="recovery-help">
                <div className={styles.sort}>
                  Value recovered
                  <span role="tooltip" id="recovery-help" className={styles.tooltip}>
                    Vendor Return: Full inventory cost.<br />
                    Markdown: Inventory cost × (1 - Markdown % / 100).<br />
                    Donate and Dump: Zero recovery.<br />
                    Vendor Return and Markdown completed after the stop-sell date: Zero recovery.<br />
                    Eligible completions on the stop-sell date are included.
                  </span>
                  <button aria-label={nextSort === null ? 'Restore completion date descending'
                    : 'Sort Value Recovered ' + (nextSort === 'asc' ? 'ascending' : 'descending')}
                    onClick={() => filter({ sort: nextSort })}>
                    <Icon name={query.sort ?? 'sort'} />
                  </button>
                </div>
              </th>
            </tr></thead>
            <tbody>
              {!data.records.length && <tr><td colSpan={8} role="status">No completed tasks match your filters.</td></tr>}
              {data.records.map(row => <tr key={row.task_id}>
                <td><TaskId id={row.task_id} /></td>
                <td><Alert value={row.alert_type} /></td>
                <td>{actionLabel(row.action_type, row.markdown_percentage)}</td>
                <td><strong>{row.article_id}</strong></td>
                <td><button className={styles.article} onClick={() => setTaskId(row.task_id)}>
                  {row.article_name}
                </button></td>
                <td>{row.rsc}</td>
                <td>{dateLabel(row.completed_date)}</td>
                <td>{money(row.value_recovered)}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
        {data.records.length > 0 && <Pagination data={data} onPage={page => filter({ page })} />}
      </section>}
    {taskId && <ViewTask taskId={taskId} onClose={() => setTaskId('')} />}
  </>
}
