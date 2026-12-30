export const alerts = ['High', 'Medium'] as const
export const actions = ['Vendor Return', 'Markdown', 'Donate', 'Dump'] as const
export type AlertType = typeof alerts[number]
export type Action = typeof actions[number]
type Money = string | null

export interface TaskQuery {
  categories?: string[]
  from: string
  to: string
  rscs: string[]
  alerts: AlertType[]
  actions: Action[]
  search: string
  sort: 'asc' | 'desc' | null
  page: number
}

interface CompletedTask {
  task_id: string
  alert_type: AlertType
  action_type: Action
  markdown_percentage: number | null
  article_id: string
  article_name: string
  rsc: string
  completed_date: string
  value_recovered: Money
}

export interface TaskPage {
  default_from_date: string
  default_to_date: string
  rsc_options: string[]
  records: CompletedTask[]
  total: number
  page: number
  page_size: number
}

export interface HistoryEvent {
  updated_at: string
  status: string
  user_name: string | null
  role_name: string | null
  attribution: 'missing' | 'invalid' | 'recorded'
  comment: string | null
  due_date: string
  action_type: Action | null
  markdown_percentage: number | null
  changed_fields: ('due_date' | 'action_type' | 'markdown_percentage')[]
}

export interface TaskDetails {
  header: {
    alert_type: AlertType
    status: 'Completed'
    due_date: string
    completed_at: string
  }
  product: {
    task_id: string
    article_id: string
    article_description: string
    quantity: number
  }
  freshness_timeline: {
    po_scheduled_date: string
    date_received: string
    stop_sell_date: string
    code_date: string
  }
  location_and_vendor: {
    po_id: string
    vendor_name: string
    rsc: string
    storage_location: string
  }
  financial_outcome: {
    cost_at_risk: Money
    action_type: Action
    markdown_percentage: number | null
    value_recovered: Money
    shrink: Money
  }
  action_history: HistoryEvent[]
}
