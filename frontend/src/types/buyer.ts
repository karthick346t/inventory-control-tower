import type { Action, AlertType, TaskDetails } from './completedTasks'
import type { Insights } from './leadership'

export type Status = 'Pending' | 'Assigned' | 'In Progress'
export type Deadline = 'overdue' | 'today'
export interface Scope {
  categories: string[]
  vendors: string[]
  rscs: string[]
}
export interface WorkFilters extends Scope {
  taskId?: string
  alerts: AlertType[]
  actions: Action[]
  statuses: Status[]
  minCost: string
  maxCost: string
  deadline?: Deadline | 'both'
  search: string
  page: number
}
interface Options {
  vendors: Record<string, string>
  rscs: string[]
}
interface Exposure { count: number; cost: string }
export interface BuyerInsights extends Options {
  inventory: string
  at_risk: string
  severity: Insights['severity']
  distribution: { rsc: string; risk: string; overdue: Exposure; today: Exposure }[]
}

export interface WorkItem {
  task_id: string
  alert: AlertType
  article_id: string
  article_name: string
  status: Status
  action: Action | null
  markdown_percentage: number | null
  cost: string
  stop_sell: string
  freshness: number
  quantity: number
  due_date: string
  rsc: string
  vendor_id: string
  vendor_name: string
  po_id: string
  code_date: string
}

export interface Worklist extends Options {
  records: WorkItem[]
  total: number
  page: number
  page_size: number
  pending_ids: string[]
  at_risk: string
  critical: number
  pending: number
  projected: string
}

export interface BuyerReasoning {
  recommended: Action
  explanation: string
  status: 'generated' | 'unavailable' | 'timeout'
  receipt: string | null
}

export interface ReviewItem {
  item: WorkItem
  updated_at: string
  officer_id: string | null
  revision_required: boolean
  markdown_min: number
  markdown_max: number
  officer: string | null
  recommended: Action | null
  available: Partial<Record<Action, { earliest: string; suggested: string; latest: string }>>
}

export interface OpenTask extends ReviewItem, Pick<TaskDetails, 'product' | 'location_and_vendor' | 'freshness_timeline' | 'action_history'> {}

export interface TaskChange {
  task_id: string
  updated_at: string
  officer_id: string
  status: Status
  action: Action
  due_date: string
  markdown_percentage?: number | null
  comment: string
}

export interface OfficerScope {
  categories: Record<string, string>
  rscs: string[]
}

export interface OfficerPage extends Pick<Worklist, 'records' | 'vendors' | 'total' | 'page' | 'page_size'> {
  eligible: Record<string, Exclude<Status, 'Pending'>>
  deadlines: Record<string, Deadline | null>
}

export interface ExecutionItem {
  item: WorkItem
  updated_at: string
  location: string
  eligible: boolean
}

export interface OfficerChange {
  task_id: string
  updated_at: string
  status: Status
  target: 'In Progress' | 'Completed'
  comment: string
}
