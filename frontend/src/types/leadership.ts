export interface FilterOptions {
  periods: Record<string, number[]>
  categories: Record<string, string>
  regions: Record<string, string[]>
  rscs: string[]
}

export interface Scope {
  year?: number
  month?: number
  regions: string[]
  rscs: string[]
  categories: string[]
}

export interface Ranking {
  ranking: 'top' | 'bottom'
  count: number
}

interface Report {
  year: number
  month: number | null
  as_of: string | null
}

interface Outcome {
  recovered: string
  lost: string
}

export interface Insights extends Report {
  totals: (Outcome & { total_inventory: string; critical_inventory: string; at_risk: string }) | null
  severity: { severity: 'Low' | 'Medium' | 'High'; value: string; percentage: string | null }[]
  actions: { action: string; recovered: string; lost: string | null }[]
  trend: (Outcome & { month: number; as_of: string; at_risk: string })[]
}

export interface Performance extends Report {
  records: (Outcome & { rsc_number: string; as_of: string; recovery_pct: string })[]
}
