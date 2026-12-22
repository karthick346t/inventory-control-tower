import { useEffect, useState } from 'react'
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

function defaultScope(today: string, options: FilterOptions): Scope {
  const [year, month] = today.split('-').map(Number)
  const previousYear = month === 1 ? year - 1 : year
  const previousMonth = month === 1 ? 12 : month - 1
  if (options.periods[previousYear]?.includes(previousMonth)) {
    return { ...defaults, year: previousYear, month: previousMonth }
  }
  const latestYear = Object.keys(options.periods).map(Number).sort((a, b) => b - a)[0]
  if (!latestYear) return defaults
  return { ...defaults, year: latestYear, month: options.periods[latestYear].at(-1) }
}

function availableRSCs(options: FilterOptions, selected: string[]) {
  if (!selected.length) return options.rscs
  return [...new Set(selected.flatMap(region => options.regions[region] ?? []))].sort()
}

function RankingControls({ label, order, change, limit }: {
  label: string; order: Ranking; change: (order: Ranking) => void; limit: number
}) {
  return <div className={styles.controls}>
    <div>No. of {label}
      <span>
        <button aria-label={'Decrease ' + label} disabled={order.count <= 1}
          onClick={() => change({ ...order, count: order.count - 1 })}>−</button>
        <output>{order.count}</output>
        <button aria-label={'Increase ' + label} disabled={order.count >= limit}
          onClick={() => change({ ...order, count: order.count + 1 })}>+</button>
      </span>
    </div>
    {(['top', 'bottom'] as const).map(value =>
      <button key={value} aria-pressed={value === order.ranking}
        onClick={() => change({ ...order, ranking: value })}>{value}</button>)}
  </div>
}

function VendorChart({ scope, options, order, change }: {
  scope: Scope; options: FilterOptions; order: Ranking; change: (order: Ranking) => void
}) {
  const [page, setPage] = useState<VendorPage>()
  const [error, setError] = useState('')
  useEffect(() => {
    if (!scope.month) return
    const controller = new AbortController()
    setPage(undefined)
    setError('')
    getVendors({
      year: scope.year, month: scope.month, search: '', page: 1,
      rscs: scope.rscs.length || !scope.regions.length ? scope.rscs : availableRSCs(options, scope.regions),
      sortOrder: order.ranking === 'top' ? 'desc' : 'asc',
    }, controller.signal, 'leadership').then(({ data }) => {
      if (!controller.signal.aborted) setPage(data)
    }).catch(() => {
      if (!controller.signal.aborted) setError('Vendor scores are temporarily unavailable.')
    })
    return () => controller.abort()
  }, [scope, options, order.ranking])

  return <section>
    <Heading tip="Performance score from the monthly Vendor Performance report. Category breakdowns are unavailable.">
      Vendor Performance
    </Heading>
    {!scope.month ? <p>Select one month to view vendor scores.</p>
      : error ? <p role="status">{error}</p>
      : !page ? <p>Loading vendors…</p>
      : !page.records.length ? <p>No matching vendors.</p> : <>
        <div className={styles.vendorOrder}>Performance score · All categories
          <RankingControls label="vendors" order={order} change={change} limit={Math.min(page.total, page.page_size)} />
        </div>
        {page.records.slice(0, order.count).map(row =>
          <div className={styles.vendorRow} key={row.vendor_id}>
            <span>{row.vendor_name}</span><meter min="0" max="100" value={row.performance_score} />
            <b>{row.performance_score.toFixed(1)}%</b>
          </div>)}
      </>}
  </section>
}

export function Leadership({ ranking }: { ranking: boolean }) {
  const [options, setOptions] = useState<FilterOptions>()
  const [insightScope, setInsightScope] = useState(defaults)
  const [rscScope, setRSCScope] = useState(defaults)
  const [vendorOrder, setVendorOrder] = useState(vendorDefaults)
  const scope = ranking ? rscScope : insightScope
  const setScope = ranking ? setRSCScope : setInsightScope
  const [order, setOrder] = useState(initialOrder)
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
      setInsightScope(defaultScope(today, data))
      setRSCScope(defaultScope(today, data))
      setOptions(data)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message)
    })
    return () => controller.abort()
  }, [options, retry])

  useEffect(() => {
    if (!options) return
    const controller = new AbortController()
    setReport(undefined)
    setError('')
    const request = ranking ? getPerformance(scope, controller.signal, order) : getInsights(scope, controller.signal)
    request.then(({ data, today }) => {
      if (controller.signal.aborted) return
      setToday(today)
      setReport(data)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof TypeError ? 'Could not connect to the server.' : reason.message)
    })
    return () => controller.abort()
  }, [options, scope, ranking, order, retry])

  const periods: Record<string, number[]> = options?.periods ?? {}
  const categoryIds: Record<string, string> = options?.categories ?? {}
  const regions = Object.keys(options?.regions ?? {})
  const rscs = options ? availableRSCs(options, scope.regions) : []
  const year = scope.year ?? Number(today.slice(0, 4))
  const years = Object.keys(periods).map(Number).sort((a, b) => b - a)

  function filter(changes: Partial<Scope>) {
    if (!options) return
    const next = { ...scope, ...changes }
    const available = availableRSCs(options, next.regions)
    next.rscs = next.rscs.filter(value => available.includes(value))
    if (next.month && !periods[next.year ?? year]?.includes(next.month)) next.month = undefined
    const limit = next.rscs.length || available.length
    if (ranking && limit && order.count > limit) setOrder({ ...order, count: limit })
    setReport(undefined)
    setScope(next)
  }

  const selectedCategories = Object.keys(categoryIds).filter(name => scope.categories.includes(categoryIds[name]))
  const assistant = !ranking && <ControlTowerAssistant
    scope={insightScope} categories={selectedCategories} error={error}
    report={report && 'totals' in report ? report : undefined}
  />

  return <Workspace today={today} leadership panel={assistant}>
    <h1 className={shared.title}>Network Inventory Performance</h1>
    <nav className={styles.tabs} aria-label="Leadership">
      <a href="#leadership" aria-current={!ranking ? 'page' : undefined}>Insights</a>
      <a href="#rsc-performance" aria-current={ranking ? 'page' : undefined}>RSC Performance</a>
    </nav>
    {options && <div className={shared.filters + ' ' + styles.filters}>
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
      <button onClick={() => {
        setReport(undefined)
        setScope(defaultScope(today, options))
        if (ranking) setOrder(initialOrder)
        else setVendorOrder(vendorDefaults)
      }}>Reset filters</button>
    </div>}
    <div className={styles.content}>
      {error ? <p role="alert">{error} <button onClick={() => setRetry(retry + 1)}>Retry</button></p>
        : !options || !report ? <p role="status">Loading report…</p>
        : 'records' in report ? <section>
          <div className={styles.rscHeader}>
            <Heading tip="Value recovered ÷ (value recovered + shrink) × 100. RSCs with a zero denominator are excluded.">
              Value Recovery %
            </Heading>
            <RankingControls label="RSCs" order={order} change={setOrder} limit={scope.rscs.length || rscs.length} />
          </div>
          <RSCBars records={report.records} />
        </section> : <>
          {!report.totals && <p role="status">No inventory snapshots for this selection.</p>}
          <Cards totals={report.totals} />
          <div className={styles.upper}><Severity severity={report.severity} /><Trend {...report} /></div>
          <div className={styles.lower}><VendorChart scope={scope} options={options} order={vendorOrder} change={setVendorOrder} /><Actions actions={report.actions} /></div>
        </>}
    </div>
  </Workspace>
}
