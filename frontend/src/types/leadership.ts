export interface FilterOptions {
  default_year: number | null
  default_month: number | null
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
  recovery_medium_pct: number
  recovery_high_pct: number
  shrink_low_max_pct: number
  shrink_medium_max_pct: number
  records: (Outcome & {
    rsc_number: string
    as_of: string
    allocation?: { buyer: string | null; officer_role: string | null; officer: string | null } | null
    recovery_pct: string
    recovery_band: 'low' | 'medium' | 'high'
    shrink_pct: string
    shrink_band: 'low' | 'medium' | 'high'
  })[]
}

export interface AssistantIntent {
  dashboard?: Scope
  scope?: Scope
  topic: 'summary' | 'risk' | 'financial' | 'actions' | 'rsc' | 'category' | 'vendor' | 'trend'
  style?: 'direct' | 'summary' | 'simple' | 'explain' | 'recommend' | 'brief'
  bottom: boolean
  ids: string[]
  limit: number
}

export interface AssistantAnswer {
  scope_label?: string | null
  answer: string
  intent: AssistantIntent | null
}
