import { useEffect, useState } from 'react'
import { MultiSelect, Pagination } from '../components/TaskControls'
import { Icon, Workspace } from '../components/Workspace'
import { getVendors } from '../services/vendorPerformance'
import type { VendorPage, VendorQuery } from '../types/vendorPerformance'
import shared from './CompletedTasks.module.css'
import styles from './VendorPerformance.module.css'

const defaults: VendorQuery = { search: '', rscs: [], sortBy: 'performance_score', sortOrder: 'desc', page: 1 }
const months = Array.from({ length: 12 }, (_, index) =>
  new Date(2000, index, 1).toLocaleString('en-US', { month: 'long' }))

const columns = [
  ['vendor_id', 'Vendor ID'],
  ['vendor_name', 'Vendor name'],
  ['total_po', 'Total POs', 'Sum of PO counts across matching snapshots.'],
  ['on_time_delivery_pct', 'On-time delivery %', 'Average on-time delivery percentage across matching snapshots.'],
  ['dump_pct', 'Dump %', 'Average reported percentage of cases dumped.'],
  ['donate_pct', 'Donate %', 'Average reported percentage of cases donated.'],
  ['vendor_return_pct', 'Vendor return %', 'Average reported percentage of cases returned to the vendor.'],
  ['performance_score', 'Performance score', 'Average of on-time delivery and the complements of the return, dump and donation rates.'],
] as const

export function VendorPerformance() {
  const [query, setQuery] = useState(defaults)
  const [search, setSearch] = useState('')
  const [data, setData] = useState<VendorPage>()
  const [today, setToday] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    if (search === query.search) return
    const timer = window.setTimeout(() => {
      setQuery(current => ({ ...current, search, page: 1 }))
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search, query.search])

  useEffect(() => {
    setLoading(true)
    setError('')
    if (search !== query.search) return
    const controller = new AbortController()
    getVendors(query, controller.signal).then(result => {
      if (controller.signal.aborted) return
      setData(result.data)
      setToday(result.today)
      setLoading(false)
    }).catch(reason => {
      if (controller.signal.aborted) return
      setError(reason instanceof TypeError ? 'Could not connect to the server.' : reason.message)
      setLoading(false)
    })
    return () => controller.abort()
  }, [query, search])

  function filter(changes: Partial<VendorQuery>) {
    setQuery(current => ({ ...current, page: 1, ...changes }))
  }

  const ascending = query.sortOrder === 'asc'
  const year = query.year ?? data?.year
  const month = query.month ?? data?.month
  const years = [...new Set([...(data?.year_options ?? []), ...(year ? [year] : [])])]
  return <Workspace vendor today={today}>
    <h1 className={shared.title}>Vendor Performance</h1>
    <div className={shared.filters + ' ' + styles.filters} role="group" aria-label="Vendor filters">
      <label>Year
        <span className={styles.period}>
          <select value={year ?? ''} onChange={e => filter({ year: Number(e.target.value) })}>
            {years.map(value => <option key={value}>{value}</option>)}
          </select>
          <Icon name="calendar" />
        </span>
      </label>
      <label>Month
        <span className={styles.period}>
          <select value={month ?? ''} onChange={e => filter({ month: Number(e.target.value) })}>
            {months.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
          </select>
          <Icon name="calendar" />
        </span>
      </label>
      <MultiSelect label="RSC" options={data?.rsc_options ?? []} selected={query.rscs}
        onChange={rscs => filter({ rscs })} />
      <label>Sort by
        <span className={styles.period + ' ' + styles.sortField}>
          <select aria-label="Sort vendors by" value={query.sortBy}
            onChange={event => filter({ sortBy: event.target.value as VendorQuery['sortBy'] })}>
            {columns.filter(([key]) => key !== 'vendor_id' && key !== 'vendor_name').map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>
        </span>
      </label>
      <button className={styles.direction} aria-label={'Sort ' + (ascending ? 'descending' : 'ascending')}
        onClick={() => filter({ sortOrder: ascending ? 'desc' : 'asc' })}>
        <Icon name={query.sortOrder} />
      </button>
      <label>Vendor Search
        <input type="search" placeholder="Search vendor name or ID" value={search} maxLength={200}
          onChange={event => setSearch(event.target.value)} />
      </label>
      <button onClick={() => { setSearch(''); setQuery({ ...defaults }) }}>Clear all filters</button>
    </div>
    {error ? <p role="alert" className={shared.message}>{error} <button onClick={() => filter({})}>Retry</button></p>
      : !data ? <p role="status" className={shared.message}>Loading vendor performance…</p>
      : <section aria-busy={loading} className={shared.results} aria-label="Vendor results">
        <div className={shared.scroll + ' ' + styles.table} tabIndex={0}>
          <table aria-label="Vendor performance for the selected RSCs and period">
            <thead><tr>
              {columns.map(([key, label, description]) =>
                <th key={key} tabIndex={description ? 0 : undefined}
                  aria-describedby={description ? key + '-help' : undefined}
                  aria-sort={query.sortBy === key ? (ascending ? 'ascending' : 'descending') : undefined}>
                  {label}
                  {description && <span id={key + '-help'} role="tooltip" className={shared.tooltip}>
                    {description}
                  </span>}
                </th>)}
            </tr></thead>
            <tbody>
              {!data.records.length && <tr><td colSpan={8} role="status">No vendors match your filters.</td></tr>}
              {data.records.map(row => <tr key={row.vendor_id}>
                <td>{row.vendor_id}</td>
                <td><b>{row.vendor_name}</b></td>
                <td>{row.total_po}</td>
                <td><b>{row.on_time_delivery_pct.toFixed(1)}%</b>
                  <span className={styles.track} aria-hidden="true">
                    <span style={{ width: row.on_time_delivery_pct + '%' }} />
                  </span>
                </td>
                <td>{row.dump_pct.toFixed(1)}%</td>
                <td>{row.donate_pct.toFixed(1)}%</td>
                <td>{row.vendor_return_pct.toFixed(1)}%</td>
                <td><span className={styles.score}>{row.performance_score.toFixed(1)}</span></td>
              </tr>)}
            </tbody>
          </table>
        </div>
        {data.records.length > 0 && <Pagination data={data} onPage={page => filter({ page })} />}
      </section>}
  </Workspace>
}
