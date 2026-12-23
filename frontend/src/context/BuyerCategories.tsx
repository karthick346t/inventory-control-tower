import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { getCategories } from '../services/buyer'

interface CategoryState {
  options: Record<string, string>
  selected: string[]
  change: (ids: string[]) => void
  buyer: boolean
  ready: boolean
}

const BuyerContext = createContext<CategoryState | null>(null)

export function useBuyerCategories() {
  const context = useContext(BuyerContext)
  if (!context) throw new Error('Missing Buyer category provider')
  return context
}

export function BuyerCategories({ children }: { children: ReactNode }) {
  const [options, setOptions] = useState<Record<string, string>>({})
  const [selected, change] = useState<string[]>([])
  const [buyer, setBuyer] = useState(false)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    let controller: AbortController
    let lastScope = ''
    async function refresh() {
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      try {
        const { data, today } = await getCategories(signal)
        if (signal.aborted) return
        setBuyer(true)
        // A changed grant also changes the meaning of All, even with no explicit selection.
        const scope = JSON.stringify([today, data])
        if (scope !== lastScope) {
          lastScope = scope
          setOptions(data)
          change(previous => previous.filter(id => Object.hasOwn(data, id)))
        }
      } catch {
        if (!signal.aborted) setBuyer(false)
      } finally {
        if (!signal.aborted) setReady(true)
      }
    }
    refresh()
    window.addEventListener('focus', refresh)
    window.addEventListener('hashchange', refresh)
    const timer = window.setInterval(refresh, 60000)
    return () => {
      controller.abort()
      window.removeEventListener('focus', refresh)
      window.removeEventListener('hashchange', refresh)
      window.clearInterval(timer)
    }
  }, [])
  return <BuyerContext.Provider value={{ options, selected, change, buyer, ready }}>
    {children}
  </BuyerContext.Provider>
}
