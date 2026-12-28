import { useToast } from '../components/Toast'
import { useEffect, useState } from 'react'
import { Icon, Workspace } from '../components/Workspace'
import { MultiSelect, Pagination } from '../components/TaskControls'
import { useBuyerCategories } from '../context/BuyerCategories'
import { getRequests, review } from '../services/reallocation'
import type { Allocation, Decision } from '../types/reallocation'
import { dateLabel } from '../utils/format'
import table from './CompletedTasks.module.css'
import styles from './Admin.module.css'

const defaults = { Category: [] as string[], Status: [] as string[], Region: [] as string[] }
const size = 25

export function Admin() {
  const notify = useToast()
  const { today } = useBuyerCategories()
  const [rows, setRows] = useState<Allocation[]>([])
  const [filters, setFilters] = useState(defaults)
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState('')
  const [revision, refresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setLoading(true)
    getRequests(signal).then(({ data }) => {
      if (!signal.aborted) setRows(data)
    }).catch(() => {
      if (!signal.aborted) setError('Unable to load requests.')
    }).finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [revision, today])

  async function decide(row: Allocation, decision: Decision) {
    if (saving || loading) return
    setSaving(true)
    setError('')
    try {
      await review(row, decision)
      notify(decision === 'Approved' ? 'Request approved.' : 'Request declined.')
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Decision failed.', 'error')
    } finally {
      setEditing('')
      setSaving(false)
      refresh(value => value + 1)
    }
  }

  const options = {
    Category: [...new Set(rows.map(row => row.category))].sort(),
    Status: ['Pending', 'Approved', 'Rejected'],
    Region: [...new Set(rows.flatMap(row => row.regions))].sort(),
  }
  const matches = rows.filter(row =>
    (!filters.Category.length || filters.Category.includes(row.category)) &&
    (!filters.Status.length || filters.Status.includes(row.status_label)) &&
    (!filters.Region.length || row.regions.some(region => filters.Region.includes(region))))
  const current = Math.min(page, Math.ceil(matches.length / size) || 1)

  return <Workspace today={today}>
    <h1 className={table.title}>Reallocation Approval</h1>
    <div className={table.filters + ' ' + styles.filters}>
      {(['Category', 'Status', 'Region'] as const).map(key =>
        <MultiSelect key={key} label={key} options={options[key]} selected={filters[key]}
          onChange={values => { setFilters({ ...filters, [key]: values }); setPage(1); setEditing('') }} />)}
      <button onClick={() => { setFilters(defaults); setPage(1); setEditing('') }}>Clear filters</button>
    </div>
    {error && <p role="alert">{error} <button onClick={() => { setError(''); refresh(value => value + 1) }}>Retry</button></p>}
    <div className={table.scroll + ' ' + styles.grid} aria-busy={loading || saving}>
      <table>
        <thead><tr>{['Requester ID','Responsible ID','Category','Region','From','Till','Action','Comment']
          .map(label => <th key={label}>{label}</th>)}</tr></thead>
        <tbody>
          {!matches.length && <tr><td colSpan={8}>{loading ? 'Loading requests...' : error || 'No matching requests'}</td></tr>}
          {matches.slice((current - 1) * size, current * size).map(row => {
            const pending = row.action_status === 'Pending'
            const edit = editing === row.request_id
            return <tr key={row.request_id}>
              <td>{row.requester_user_id}</td><td>{row.responsible_user_id}</td>
              <td>{row.category}</td><td>{row.regions.join(', ') || '—'}</td>
              <td>{dateLabel(row.from_date)}</td><td>{dateLabel(row.till_date)}</td>
              <td><div className={styles.actions}>
                {row.can_review && (pending || edit) ? <>
                  {row.action_status !== 'Approved' && <button disabled={saving || loading}
                    className={styles.approve} onClick={() => decide(row, 'Approved')}>Approve</button>}
                  {row.action_status !== 'Declined' && <button disabled={saving || loading}
                    onClick={() => decide(row, 'Declined')}>Decline</button>}
                  {edit && <button disabled={saving} onClick={() => setEditing('')}>Cancel</button>}
                </> : <button disabled={!row.can_review || saving || loading}
                  onClick={() => setEditing(row.request_id)}>{row.status_label}{row.can_review && ' · Edit'}</button>}
              </div></td>
              <td>{row.comment ? <button className={styles.comment} aria-label={row.comment}
                onClick={event => event.currentTarget.focus()}><Icon name="chat" />
                <span>{row.comment}</span></button> : '—'}</td>
            </tr>
          })}
        </tbody>
      </table>
    </div>
    {!!matches.length && <Pagination data={{ page: current, page_size: size, total: matches.length }}
      onPage={value => { setPage(value); setEditing('') }} />}
  </Workspace>
}
