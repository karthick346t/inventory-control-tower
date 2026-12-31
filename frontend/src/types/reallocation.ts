export interface Profile {
  user_id: string
  name: string
  email: string
  role: string
  categories: Record<string, string>
  rscs: string[]
  regions: string[]
}

export interface Owner { user_id: string; name: string }
export type Decision = 'Approved' | 'Declined'
export interface Allocation {
  request_id: string
  requester_user_id: string
  responsible_user_id: string
  category: string
  category_id: string
  regions: string[]
  from_date: string
  till_date: string
  action_status: Decision | 'Pending'
  status_label: string
  can_review: boolean
  comment: string | null
}
