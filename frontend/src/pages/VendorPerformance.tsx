import { useEffect, useState } from 'react'
import { MultiSelect, Pagination } from '../components/TaskControls'
import { Icon, Workspace } from '../components/Workspace'
import { getVendors } from '../services/vendorPerformance'
import type { VendorPage, VendorQuery } from '../types/vendorPerformance'
import shared from './CompletedTasks.module.css'
import styles from './VendorPerformance.module.css'

const defaults: VendorQuery = { search: '', rscs: [], sortOrder: 'desc', page: 1 }
const months = Array.from({ length: 12 }, (_, index) =>
  new Date(2000, index, 1).toLocaleString('en-US', { month: 'long' }))

function Metric({ label, description }: { label: string; description: string }) {
  return <th>{label} <span className={shared.info} tabIndex={0} aria-label={description}>
    <Icon name="info" />
  </span><span role="tooltip" className={shared.tooltip}>{description}</span></th>
}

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
      <label>Vendor
        <input type="search" placeholder="Search vendor name or ID" value={search} maxLength={200}
          onChange={event => setSearch(event.target.value)} />
      </label>
      <MultiSelect label="RSC" options={data?.rsc_options ?? []} selected={query.rscs}
        onChange={rscs => filter({ rscs })} />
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
      <button onClick={() => { setSearch(''); setQuery({ ...defaults }) }}>Clear all filters</button>
    </div>
    {error ? <p role="alert" className={shared.message}>{error} <button onClick={() => filter({})}>Retry</button></p>
      : loading || !data ? <p role="status" className={shared.message}>Loading vendor performance…</p>
      : !data.records.length ? <p role="status" className={shared.message}>No vendors match your filters.</p>
      : <section className={shared.results} aria-label="Vendor results">
        <div className={shared.scroll + ' ' + styles.table} tabIndex={0}>
          <table aria-label="Vendor performance for the selected RSCs and period">
            <thead><tr>
              <th>Vendor ID</th><th>Vendor name</th>
              <Metric label="Total POs" description="Sum of PO counts across matching snapshots." />
              <Metric label="On-time delivery %" description="Average on-time delivery percentage across matching snapshots." />
              <Metric label="Dump %" description="Average reported percentage of cases dumped." />
              <Metric label="Donate %" description="Average reported percentage of cases donated." />
              <Metric label="Vendor return %" description="Average reported percentage of cases returned to the vendor." />
              <th aria-sort={ascending ? 'ascending' : 'descending'}>
                <div className={shared.sort}>
                  Performance score
                  <span className={shared.info} tabIndex={0} aria-describedby="score-help">
                    <Icon name="info" />
                  </span>
                  <span id="score-help" role="tooltip" className={shared.tooltip}>
                    Average of on-time delivery and the complements of the return, dump and donation rates.
                  </span>
                  <button aria-label={'Sort Performance Score ' + (ascending ? 'descending' : 'ascending')}
                    onClick={() => filter({ sortOrder: ascending ? 'desc' : 'asc' })}>
                    <Icon name={query.sortOrder} />
                  </button>
                </div>
              </th>
            </tr></thead>
            <tbody>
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
        <Pagination data={data} onPage={page => filter({ page })} />
      </section>}
  </Workspace>
}
