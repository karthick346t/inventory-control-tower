import { useNotificationTask } from '../context/NotificationNavigation'
import { useEffect, useState } from 'react'
import { InventoryTable } from '../components/InventoryTable'
import { Heading, Severity, useChartTooltip } from '../components/LeadershipCharts'
import { DeadlineButtons, FilterDropdown, MultiSelect } from '../components/TaskControls'
import { useBuyerCategories } from '../context/BuyerCategories'
import { getBuyerInsights, getWorklist } from '../services/buyer'
import { actions } from '../types/completedTasks'
import type { BuyerInsights, Scope, Status, WorkFilters, Worklist } from '../types/buyer'
import { money } from '../utils/format'
import shared from './CompletedTasks.module.css'
import leadership from './Leadership.module.css'
import charts from '../components/LeadershipCharts.module.css'
import styles from './BuyerInventory.module.css'

const defaults: WorkFilters = {
  categories: [], rscs: [], vendors: [], alerts: [], actions: [], statuses: [], search: '',
  minCost: '', maxCost: '', page: 1,
}
const statuses: Status[] = ['Pending', 'Assigned', 'In Progress']
type Drill = Pick<WorkFilters, 'rscs' | 'vendors'> & Partial<Pick<WorkFilters, 'alerts' | 'deadline'>>

export function Vendors({ options, selected, change }: {
  options: Record<string, string>; selected: string[]; change: (ids: string[]) => void
}) {
  const ids = Object.keys(options).sort((a, b) => options[a].localeCompare(options[b]))
  const label = (id: string) => options[id] + ' · ' + id
  return <MultiSelect label="Vendor" options={ids.map(label)}
    selected={selected.filter(id => options[id]).map(label)}
    onChange={names => change(ids.filter(id => names.includes(label(id))))} />
}

function Metric({ title, value, tip }: { title: string; value: string | number; tip: string }) {
  return <section><Heading kpi tip={tip}>{title}</Heading><strong>{value}</strong></section>
}

function Insights({ data, scope, change, drill }: {
  data: BuyerInsights; scope: Scope; change: (rscs: string[]) => void; drill: (filters: Drill) => void
}) {
  const peak = Math.max(1, ...data.distribution.map(group => Number(group.risk)))
  const { target, tooltip } = useChartTooltip()
  const vendors = scope.vendors
  return <div className={leadership.content + ' ' + styles.dashboard}>
    <div className={charts.cards + ' ' + styles.pair}>
      <Metric title="Total Cost at Risk" value={money(data.at_risk)} tip="Remaining Medium and High inventory cost in CAD." />
      <Metric title="Total Inventory Cost" value={money(data.inventory)} tip="Remaining Low, Medium and High inventory cost in CAD." />
    </div>
    <div className={styles.pair}>
      <section>
        <h2>Value at Risk by RSC</h2>
        <div className={styles.risk}>
          {data.distribution.map(group => <button key={group.rsc}
            {...target(group.rsc + ' · ' + money(group.risk))}
            onClick={() => drill({ rscs: [group.rsc], vendors })}>
            <span>{group.rsc}</span>
            <span><i style={{ width: Number(group.risk) / peak * 100 + '%' }} /></span>
            <b>{money(group.risk)}</b>
          </button>)}
          {tooltip}
        </div>
      </section>
      <Severity severity={data.severity} controls={<div className={styles.pieHeader}>
        <h2>Value by Alert</h2>
        <MultiSelect label="RSC" options={data.rscs} selected={scope.rscs} allLabel="All RSCs" onChange={change} />
      </div>} onSelect={alert => drill({ alerts: [alert], rscs: scope.rscs, vendors })} />
    </div>
    <section>
      <h2>RSC Task Deadlines</h2>
      <div className={styles.deadlines}>{data.distribution.map(group =>
        <div key={group.rsc}><h3>{group.rsc}</h3>
          {(['overdue', 'today'] as const).map(key => <button key={key}
            aria-label={group.rsc + (key === 'today' ? ' Due Today' : ' Overdue')}
            onClick={() => drill({ rscs: [group.rsc], vendors, deadline: key })}>
            {key === 'today' ? 'Due Today' : 'Overdue'}
            <b>{group[key].count} {group[key].count === 1 ? 'task' : 'tasks'}</b>
            <strong>{money(group[key].cost)}</strong>
          </button>)}
        </div>)}</div>
    </section>
  </div>
}

export function BuyerInventory({ actionTab }: { actionTab: boolean }) {
  const { ready, selected: categories } = useBuyerCategories()
  const [overview, setOverview] = useState<Scope>({ categories: [], vendors: [], rscs: [] })
  const [filters, setFilters] = useState(defaults)
  const [insights, setInsights] = useState<BuyerInsights>()
  const [list, setList] = useState<Worklist>()
  const [selection, setSelection] = useState<string[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const [search, setSearch] = useState('')
  const [cost, setCost] = useState({ minCost: '', maxCost: '' })
  const { minCost, maxCost } = cost
  const [badInput, setBadInput] = useState({ minCost: false, maxCost: false })
  function updateBound(key: 'minCost' | 'maxCost', input: HTMLInputElement) {
    setBadInput({ ...badInput, [key]: input.validity.badInput })
    setCost({ ...cost, [key]: input.value })
  }

  const invalid = badInput.minCost || badInput.maxCost || Number(minCost) < 0 || Number(maxCost) < 0 ||
    (minCost !== '' && maxCost !== '' && Number(minCost) > Number(maxCost))
  const range = minCost && maxCost ? '$' + minCost + ' - $' + maxCost
    : minCost ? 'From $' + minCost : maxCost ? 'Up to $' + maxCost : 'All'

  useEffect(() => {
    if (invalid || (minCost === filters.minCost && maxCost === filters.maxCost)) return
    const timer = window.setTimeout(() => filter(cost), 300)
    return () => window.clearTimeout(timer)
  }, [cost, invalid, filters.minCost, filters.maxCost])
  const active = actionTab ? filters : overview
  const data = actionTab ? list : insights

  const highlight = useNotificationTask(actionTab, filters, defaults, list?.records, next => {
    setCost({ minCost: next.minCost, maxCost: next.maxCost })
    setBadInput({ minCost: false, maxCost: false })
    setSearch(next.search)
    setFilters(next)
  })

  function filter(changes: Partial<WorkFilters>) {
    setFilters(current => ({ ...current, page: 1, ...changes }))
  }

  function reset(changes: Partial<WorkFilters> = {}) {
    setSearch('')
    setCost({ minCost: '', maxCost: '' })
    setBadInput({ minCost: false, maxCost: false })
    setFilters({ ...defaults, ...changes })
  }

  function drill(changes: Drill) {
    reset(changes)
    window.location.hash = 'inventory-action'
  }

  useEffect(() => {
    setFilters(current => ({ ...current, page: 1 }))
    setSelection([])
  }, [categories])

  useEffect(() => {
    if (search === filters.search) return
    const timer = window.setTimeout(() => filter({ search }), 300)
    return () => window.clearTimeout(timer)
  }, [search, filters.search])

  useEffect(() => {
    if (!ready) return
    setBusy(true)
    setError('')
    if (actionTab && search !== filters.search) return
    const controller = new AbortController()
    const { signal } = controller
    const request = actionTab ? getWorklist({ ...filters, categories }, signal)
      : getBuyerInsights({ ...overview, categories }, signal)
    request.then(({ data: result }) => {
      if (signal.aborted) return
      const vendors = active.vendors.filter(id => Object.hasOwn(result.vendors, id))
      if (vendors.length !== active.vendors.length) {
        if (actionTab) filter({ vendors })
        else setOverview(current => ({ ...current, vendors }))
        return
      }
      if ('records' in result) {
        if (!result.records.length && result.page > 1) {
          filter({})
          return
        }
        const valid = new Set(result.pending_ids)
        setSelection(previous => previous.filter(id => valid.has(id)))
        setList(result)
      } else setInsights(result)
      setBusy(false)
    }).catch(reason => {
      if (!signal.aborted) {
        setError(reason.message)
        setBusy(false)
      }
    })
    return () => controller.abort()
  }, [ready, active, actionTab, categories, attempt, actionTab && search])

  const vendorControl = <Vendors options={data?.vendors ?? {}} selected={active.vendors}
    change={vendors => actionTab ? filter({ vendors }) : setOverview({ ...overview, vendors })} />
  return <>
    <h1 className={shared.title}>Aged Inventory and Actions</h1>
    <nav className={leadership.tabs + ' ' + styles.tabs} aria-label="Aged Inventory">
      <a href="#aged-inventory" aria-current={!actionTab ? 'page' : undefined}>Insights</a>
      <a href="#inventory-action" aria-current={actionTab ? 'page' : undefined}>Inventory Action</a>
      {!actionTab && <div className={styles.vendor}>{vendorControl}</div>}
    </nav>
    {actionTab && <>
      <div className={shared.filters + ' ' + styles.filters}>
        <MultiSelect label="Alert" options={['High', 'Medium']} selected={filters.alerts}
          onChange={alerts => filter({ alerts })} />
        <MultiSelect label="Action" options={actions} selected={filters.actions}
          onChange={actions => filter({ actions })} />
        <FilterDropdown label="Cost at Risk" summary={invalid ? 'Invalid range' : range}>
          <div className={styles.range}>
            <label>Min ($)<input type="number" min="0" step="any" value={minCost} aria-invalid={invalid}
              onChange={event => updateBound('minCost', event.target)} /></label>
            <label>Max ($)<input type="number" min="0" step="any" value={maxCost} aria-invalid={invalid}
              onChange={event => updateBound('maxCost', event.target)} /></label>
            {invalid && <span role="alert">Use nonnegative values with minimum no greater than maximum.</span>}
          </div>
        </FilterDropdown>
        <MultiSelect label="Status" options={statuses} selected={filters.statuses}
          onChange={statuses => filter({ statuses })} />
        <MultiSelect label="RSC" options={data?.rscs ?? []} selected={filters.rscs}
          onChange={rscs => filter({ rscs })} />
        {vendorControl}
        <button onClick={() => reset()}>Clear All Filters</button>
      </div>
    </>}
    {error ? <p role="alert" className={shared.message}>{error} <button onClick={() => setAttempt(attempt + 1)}>Retry</button></p>
      : !data ? <p role="status" className={shared.message}>Loading inventory…</p>
      : !actionTab && insights ? <>
        {!Number(insights.inventory) && <p role="status">No remaining inventory for these filters.</p>}
        <Insights data={insights} scope={overview} drill={drill} change={rscs => setOverview({ ...overview, rscs })} />
      </> : list && <>
        <div className={leadership.content + ' ' + styles.metrics}>
          <div className={charts.cards}>
            <Metric title="Total Value at Risk" value={money(list.at_risk)} tip="Total cost across matching open tasks." />
            <Metric title="High-risk Alerts" value={list.critical} tip="High-alert PO lines in this worklist." />
            <Metric title="Pending Actions" value={list.pending} tip="Pending tasks awaiting dispatch." />
            <Metric title="Value at Risk within 7 Days" value={money(list.projected)}
              tip="Current Medium and High inventory cost with stop-sell dates from today through the next six days. Ignores Overdue and Due Today." />
          </div>
        </div>
        <div className={styles.quick}>
          <h2>Action Worklist</h2>
          <DeadlineButtons value={filters.deadline} change={deadline => filter({ deadline })} />
          <input aria-label="Search" type="search" value={filters.taskId ?? search} maxLength={500} placeholder="Search task or article"
            onChange={event => { if (filters.taskId) filter({ taskId: undefined }); setSearch(event.target.value) }} />
        </div>
        <InventoryTable highlight={highlight} data={list} busy={busy} selected={selection} change={setSelection}
          refresh={() => setAttempt(value => value + 1)} onPage={page => filter({ page })} />
      </>}
  </>
}
