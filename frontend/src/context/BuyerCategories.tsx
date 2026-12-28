import { createContext, useContext, useState, type ReactNode } from 'react'
import { useAuth } from './AuthContext'
import type { OfficerScope } from '../types/buyer'

interface CategoryState {
  today: string
  officer?: OfficerScope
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
  const { user, today } = useAuth()
  const [selected, change] = useState<string[]>([])
  const buyer = user.role === 'Buyer'
  const officer = user.screens.includes('4') ? user : undefined
  return <BuyerContext.Provider value={{ today, options: user.categories, selected, change, buyer, officer, ready: true }}>
    {children}
  </BuyerContext.Provider>
}
