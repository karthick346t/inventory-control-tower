import { useEffect, useState, type ReactNode } from 'react'
import { Actions, Cards, Heading, months, RSCBars, Severity, Trend } from '../components/LeadershipCharts'
import { ControlTowerAssistant } from '../components/ControlTowerAssistant'
import { MultiSelect } from '../components/TaskControls'
import { Icon, Workspace } from '../components/Workspace'
import { getInsights, getOptions, getPerformance } from '../services/leadership'
import { getVendors } from '../services/vendorPerformance'
import type { FilterOptions, Insights, Performance, Ranking, Scope } from '../types/leadership'
import type { VendorPage } from '../types/vendorPerformance'
import shared from './CompletedTasks.module.css'
import vendor from './VendorPerformance.module.css'
import styles from './Leadership.module.css'

const defaults: Scope = { regions: [], rscs: [], categories: [] }
const initialOrder: Ranking = { ranking: 'top', count: 5 }
const vendorDefaults: Ranking = { ranking: 'bottom', count: 5 }

function defaultScope(options: FilterOptions): Scope {
  return { ...defaults, year: options.default_year ?? undefined, month: options.default_month ?? undefined }
}

function availableRSCs(options: FilterOptions, selected: string[]) {
  if (!selected.length) return options.rscs
  return [...new Set(selected.flatMap(region => options.regions[region] ?? []))].sort()
}

function RankingControls({ label, order, change, limit, children }: {
  children?: ReactNode
  label: string; order: Ranking; change: (order: Ranking) => void; limit: number
}) {
  const [draft, setDraft] = useState<string>()
  const count = Math.min(order.count, limit)

  function commit() {
    if (draft) change({ ...order, count: Math.min(limit, Math.max(1, Number(draft))) })
    setDraft(undefined)
  }

  return <div className={styles.controls}>
    {children}
    <label>No. of {label}
      <input inputMode="numeric" role="spinbutton" aria-label={'Number of ' + label}
        aria-valuenow={count} aria-valuemin={1} aria-valuemax={limit}
        value={draft ?? count} disabled={!limit}
        onChange={event => {
          const text = event.target.value
          if (!/^[0-9]*$/.test(text)) return
          setDraft(text)
          const value = Number(text)
          if (value >= 1 && value <= limit) change({ ...order, count: value })
        }}
        onBlur={commit} onKeyDown={event => {
          if (event.key === 'Enter') event.currentTarget.blur()
          if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
            event.preventDefault()
            const value = count + (event.key === 'ArrowUp' ? 1 : -1)
            setDraft(undefined)
            if (value >= 1 && value <= limit) change({ ...order, count: value })
          }
        }} />
    </label>
    {(['top', 'bottom'] as const).map(value =>
      <button key={value} aria-pressed={value === order.ranking}
        onClick={() => change({ ...order, ranking: value })}>{value}</button>)}
  </div>
}

function VendorChart({ scope, options, order, change }: {
  scope: Scope; options: FilterOptions; order: Ranking; change: (order: Ranking) => void
}) {
  const [page, setPage] = useState<VendorPage>()
  const pages = Math.ceil(order.count / 100)
  const { year, month, rscs, regions } = scope
  const [error, setError] = useState('')
  useEffect(() => {
    if (!month) return
    const controller = new AbortController()
    setError('')
    const query = {
      year, month, search: '', pageSize: 100,
      rscs: rscs.length || !regions.length ? rscs : availableRSCs(options, regions),
      sortOrder: order.ranking === 'top' ? 'desc' : 'asc',
    } as const
    async function load() {
      const { data } = await getVendors({ ...query, page: 1 }, controller.signal, 'leadership')
      for (let number = 2; number <= pages && data.records.length < data.total; number++) {
        const next = await getVendors({ ...query, page: number }, controller.signal, 'leadership')
        data.records.push(...next.data.records)
      }
      if (!controller.signal.aborted) setPage(data)
    }
    load().catch(() => {
      if (!controller.signal.aborted) setError('Vendor scores are temporarily unavailable.')
    })
    return () => controller.abort()
  }, [year, month, rscs, regions, options, order.ranking, pages])

  return <section className={styles.vendorCard}>
    <Heading tip="Performance score from the monthly Vendor Performance report. Category breakdowns are unavailable.">
      Vendor Performance
    </Heading>
    {!scope.month ? <p>Select one month to view vendor scores.</p>
      : error ? <p role="status">{error}</p>
      : !page ? <p>Loading vendors…</p>
      : !page.records.length ? <p>No matching vendors.</p> : <>
        <div className={styles.vendorOrder}>Performance score · All categories
          <RankingControls label="vendors" order={order} change={change} limit={page.total} />
        </div>
        <div className={styles.vendorList} tabIndex={0} aria-label="Ranked vendors">
        {page.records.slice(0, order.count).map(row =>
          <div className={styles.vendorRow} key={row.vendor_id}>
            <span>{row.vendor_name}</span><meter min="0" max="100" value={row.performance_score} />
            <b>{row.performance_score.toFixed(1)}%</b>
          </div>)}
        </div>
      </>}
  </section>
}

export function Leadership({ ranking }: { ranking: boolean }) {
  const [options, setOptions] = useState<FilterOptions>()
  const [scope, setScope] = useState(defaults)
  const [vendorOrder, setVendorOrder] = useState(vendorDefaults)
  const [loadedScope, setLoadedScope] = useState<Scope>()
  const [order, setOrder] = useState(initialOrder)
  const [shrink, setShrink] = useState(false)
  const [report, setReport] = useState<Insights | Performance>()
  const [today, setToday] = useState('')
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (options) return
    const controller = new AbortController()
    setError('')
    getOptions(controller.signal).then(({ data, today }) => {
      if (controller.signal.aborted) return
      setToday(today)
      setScope(defaultScope(data))
      setOptions(data)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message)
    })
    return () => controller.abort()
  }, [options, retry])

  useEffect(() => {
    if (!options) return
    const controller = new AbortController()
    setError('')
    // Fetch the ranked network once so zero-denominator RSCs never inflate the count limit.
    const request = ranking
      ? getPerformance(scope, controller.signal, { ranking: order.ranking, count: options.rscs.length || 1 })
      : getInsights(scope, controller.signal)
    request.then(({ data, today }) => {
      if (controller.signal.aborted) return
      setToday(today)
      setLoadedScope(scope)
      setReport(data)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof TypeError ? 'Could not connect to the server.' : reason.message)
    })
    return () => controller.abort()
  }, [options, scope, ranking, order.ranking, retry])

  const periods: Record<string, number[]> = options?.periods ?? {}
  const categoryIds: Record<string, string> = options?.categories ?? {}
  const regions = Object.keys(options?.regions ?? {})
  const rscs = options ? availableRSCs(options, scope.regions) : []
  const year = scope.year ?? Number(today.slice(0, 4))
  const years = Object.keys(periods).map(Number).sort((a, b) => b - a)

  function filter(changes: Partial<Scope>) {
    if (!options) return
    const next = { ...scope, ...changes }
    if (changes.regions) {
      const available = availableRSCs(options, changes.regions)
      next.rscs = next.rscs.filter(value => available.includes(value))
    }
    if (next.month && !periods[next.year ?? year]?.includes(next.month)) next.month = undefined
    setScope(next)
  }

  const selectedCategories = Object.keys(categoryIds).filter(name => scope.categories.includes(categoryIds[name]))
  const assistant = !ranking && <ControlTowerAssistant
    scope={scope} categories={selectedCategories} error={error}
    report={scope === loadedScope && report && 'totals' in report ? report : undefined}
  />

  return <Workspace today={today} leadership panel={assistant}>
    <h1 className={shared.title}>Network Inventory Performance</h1>
    <div className={shared.filters + ' ' + styles.filters}>
      <label>Year<span className={vendor.period}>
        <select value={year || ''} onChange={event => filter({ year: Number(event.target.value) })}>
          {years.map(value => <option key={value}>{value}</option>)}
        </select><Icon name="calendar" />
      </span></label>
      <label>Month<span className={vendor.period}>
        <select value={scope.month ?? ''} onChange={event => filter({ month: Number(event.target.value) || undefined })}>
          <option value="">All months</option>
          {periods[year]?.map(number => <option key={number} value={number}>{months[number - 1]}</option>)}
        </select><Icon name="calendar" />
      </span></label>
      <MultiSelect label="Region" options={regions} selected={scope.regions} onChange={regions => filter({ regions })} />
      <MultiSelect label="RSC" options={rscs} selected={scope.rscs} onChange={rscs => filter({ rscs })} />
      <MultiSelect label="Category" options={Object.keys(categoryIds)}
        selected={selectedCategories}
        onChange={names => filter({ categories: names.map(name => categoryIds[name]) })} />
      <button disabled={!options} onClick={() => {
        if (!options) return
        setScope(defaultScope(options))
        setOrder(initialOrder)
        setVendorOrder(vendorDefaults)
      }}>Reset filters</button>
    </div>
    <nav className={styles.tabs} aria-label="Leadership">
      <a href="#leadership" aria-current={!ranking ? 'page' : undefined}>Insights</a>
      <a href="#rsc-performance" aria-current={ranking ? 'page' : undefined}>RSC Performance</a>
    </nav>
    <div className={styles.content}>
      {error ? <p role="alert">{error} <button onClick={() => setRetry(retry + 1)}>Retry</button></p>
        : !options || !report || ranking !== ('records' in report) ? <p role="status">Loading report…</p>
        : 'records' in report ? <section>
          <div className={styles.rscHeader}>
            <Heading tip={(shrink ? 'Value lost' : 'Value recovered') +
              ' ÷ (value recovered + shrink) × 100. RSCs with a zero denominator are excluded.'}>
              {shrink ? 'Shrink %' : 'Value Recovery %'}
            </Heading>
            <RankingControls label="RSCs" order={order} change={setOrder} limit={report.records.length}>
              <div className={styles.metric} role="group" aria-label="RSC metric">
                <button aria-pressed={!shrink} onClick={() => setShrink(false)}>Recovery %</button>
                <button aria-pressed={shrink} onClick={() => setShrink(true)}>Shrink %</button>
              </div>
            </RankingControls>
          </div>
          <RSCBars report={report} shrink={shrink} count={order.count} />
        </section> : <>
          {!report.totals && <p role="status">No inventory snapshots for this selection.</p>}
          <Cards totals={report.totals} />
          <div className={styles.upper}><Severity severity={report.severity} /><Trend {...report} /></div>
          <div className={styles.lower}><VendorChart scope={scope} options={options} order={vendorOrder} change={setVendorOrder} /><Actions actions={report.actions} /></div>
        </>}
    </div>
  </Workspace>
}
