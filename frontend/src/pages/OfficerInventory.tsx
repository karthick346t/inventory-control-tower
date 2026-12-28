import { useNotificationTask } from '../context/NotificationNavigation'
import { useEffect, useState } from 'react'
import { InventoryTable } from '../components/InventoryTable'
import { DeadlineButtons, MultiSelect } from '../components/TaskControls'
import { getOfficerPage } from '../services/buyer'
import { actions, alerts } from '../types/completedTasks'
import type { OfficerPage, OfficerScope, WorkFilters } from '../types/buyer'
import { Vendors } from './BuyerInventory'
import { DateField } from './CompletedTasks'
import shared from './CompletedTasks.module.css'
import styles from './BuyerInventory.module.css'

const defaults: WorkFilters & { due: string } = {
  categories: [], rscs: [], vendors: [], alerts: [], actions: [], statuses: [],
  minCost: '', maxCost: '', search: '', due: '', page: 1,
}

export function OfficerInventory({ scope }: { scope: OfficerScope }) {
  const [filters, setFilters] = useState(defaults)
  const [search, setSearch] = useState('')
  const [data, setData] = useState<OfficerPage>()
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [selection, setSelection] = useState<{ ids: string[]; status?: string }>({ ids: [] })
  const categories = scope.categories

  const highlight = useNotificationTask(true, filters, defaults, data?.records, next => {
    setSearch(next.search)
    setFilters(next)
  })

  function filter(values: Partial<typeof defaults>) {
    setFilters(previous => ({ ...previous, page: 1, ...values }))
  }

  useEffect(() => {
    if (search === filters.search) return
    const timer = window.setTimeout(() => filter({ search }), 300)
    return () => window.clearTimeout(timer)
  }, [search, filters.search])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setBusy(true)
    setError('')
    getOfficerPage(filters, filters.due, signal).then(({ data: result }) => {
      if (signal.aborted) return
      const vendors = filters.vendors.filter(id => Object.hasOwn(result.vendors, id))
      const categories = filters.categories.filter(id => Object.hasOwn(scope.categories, id))
      if (vendors.length !== filters.vendors.length || categories.length !== filters.categories.length) {
        filter({ vendors, categories })
        return
      }
      if (!result.records.length && filters.page > 1) {
        filter({})
        return
      }
      setData(result)
      setSelection(previous => ({
        ...previous, ids: previous.ids.filter(id => result.eligible[id] === previous.status),
      }))
      setBusy(false)
    }).catch(reason => {
      if (!signal.aborted) {
        setError(reason.message)
        setBusy(false)
      }
    })
    return () => controller.abort()
  }, [filters, scope])

  return <>
    <h1 className={shared.title}>Aged Inventory Tasks</h1>
    <div className={shared.filters + ' ' + styles.filters}>
      <Vendors options={data?.vendors ?? {}} selected={filters.vendors} change={vendors => filter({ vendors })} />
      <MultiSelect label="Category" options={Object.values(categories)}
        selected={filters.categories.map(id => categories[id]).filter(Boolean)}
        onChange={names => filter({ categories: Object.keys(categories).filter(id => names.includes(categories[id])) })} />
      <MultiSelect label="Status" options={['Assigned', 'In Progress'] as const} selected={filters.statuses}
        onChange={statuses => filter({ statuses })} />
      <MultiSelect label="Alert" options={alerts} selected={filters.alerts} onChange={alerts => filter({ alerts })} />
      <MultiSelect label="Action" options={actions} selected={filters.actions} onChange={actions => filter({ actions })} />
      <DateField label="Due Date" emptyLabel="All" value={filters.due} onChange={due => filter({ due })} />
      <button onClick={() => { setSearch(''); setFilters({ ...defaults }) }}>Clear All Filters</button>
    </div>
    <div className={styles.quick + ' ' + styles.officer}>
      <h2>Action Worklist</h2>
      <DeadlineButtons value={filters.deadline} change={deadline => filter({ deadline })} />
      <input aria-label="Search" type="search" value={filters.taskId ?? search} maxLength={500} placeholder="Search task or article"
        onChange={event => { if (filters.taskId) filter({ taskId: undefined }); setSearch(event.target.value) }} />
    </div>
    {error ? <p role="alert" className={shared.message}>{error} <button onClick={() => filter({})}>Retry</button></p>
      : !data ? <p role="status" className={shared.message}>Loading tasks...</p>
      : <InventoryTable highlight={highlight} data={data} busy={busy || search !== filters.search} selected={selection.ids}
          change={ids => setSelection({ ids, status: data.eligible[ids[0]] })}
          refresh={() => filter({ page: filters.page })} onPage={page => filter({ page })} />}
  </>
}
