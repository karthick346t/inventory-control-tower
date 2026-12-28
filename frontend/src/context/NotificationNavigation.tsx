import { createContext, useContext, useEffect, useEffectEvent, useState, type ReactNode } from 'react'
import { getOfficerPage, getWorklist } from '../services/buyer'
import type { WorkFilters, WorkItem } from '../types/buyer'
import { useToast } from '../components/Toast'
import { useAuth } from './AuthContext'
import { useBuyerCategories } from './BuyerCategories'

interface Target { id: string; hash: string }
interface Navigation {
  target?: Target
  navigate: (id: string) => void
  finish: () => void
}

const Context = createContext<Navigation | null>(null)

export function useNotificationNavigation() {
  const context = useContext(Context)
  if (!context) throw new Error('Missing notification navigation')
  return context
}

export function NotificationNavigation({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const { officer } = useBuyerCategories()
  const [target, setTarget] = useState<Target>()
  const notify = useToast()

  function navigate(id: string) {
    if (!user.screens.includes('1') && !officer) return notify('No active worklist is available.', 'error')
    const hash = officer ? '#aged-inventory' : '#inventory-action'
    window.location.hash = hash
    setTarget({ id, hash })
  }

  useEffect(() => {
    function cancel() {
      if (target && window.location.hash !== target.hash) setTarget(undefined)
    }
    window.addEventListener('hashchange', cancel)
    return () => window.removeEventListener('hashchange', cancel)
  }, [target])

  return <Context.Provider value={{ target, navigate, finish: () => setTarget(undefined) }}>
    {children}
  </Context.Provider>
}

type Filters = WorkFilters & { due?: string }

export function useNotificationTask<T extends Filters>(
  active: boolean, filters: T, defaults: T, records: WorkItem[] | undefined, apply: (next: T) => void,
) {
  const { target, finish } = useNotificationNavigation()
  const { buyer, selected, change } = useBuyerCategories()
  const notify = useToast()
  const [highlight, setHighlight] = useState<Target>()
  const show = useEffectEvent((target: Target, next: T) => {
    if (!records?.some(row => row.task_id === target.id)) {
      if (buyer && selected.length && !next.categories.length) change([])
      apply(next)
    }
    setHighlight(target)
    finish()
  })

  useEffect(() => {
    if (!active || !target || target.hash !== window.location.hash) return
    const { id } = target
    const controller = new AbortController()
    const { signal } = controller

    async function matches(query: T) {
      const result = buyer ? await getWorklist(query, signal) : await getOfficerPage(query, query.due ?? '', signal)
      return result.data.records.some(row => row.task_id === id)
    }

    async function locate(target: Target) {
      const exact = { ...defaults, taskId: id }
      const current = { ...filters, categories: buyer ? selected : filters.categories, taskId: id, page: 1 }
      if (await matches(current)) {
        if (!signal.aborted) show(target, current)
        return
      }
      const filtersInUse = (Object.keys(current) as (keyof T)[]).filter(key => {
        const value = current[key]
        return key !== 'taskId' && key !== 'page' && (Array.isArray(value) ? value.length > 0 : !!value)
      })
      if (!filtersInUse.length || !await matches(exact)) {
        if (!signal.aborted) {
          notify('This task is completed or no longer accessible.', 'error')
          finish()
        }
        return
      }
      // Let the worklist API decide which active filters still match this task.
      const compatible = { ...exact }
      if (filtersInUse.length > 1) {
        for (const key of filtersInUse) {
          if (await matches({ ...exact, [key]: current[key] })) compatible[key] = current[key]
        }
      }
      if (!signal.aborted) show(target, compatible)
    }

    locate(target).catch(() => {
      if (!signal.aborted) {
        notify('Unable to locate this task. Please try again.', 'error')
        finish()
      }
    })
    return () => controller.abort()
  }, [active, target, buyer, selected, filters, defaults])

  return highlight
}
