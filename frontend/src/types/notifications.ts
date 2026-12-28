export interface NotificationItem {
  notification_id: string
  notification_type: string | null
  article_id: string | null
  article_name: string | null
  message: string | null
  sender_name: string | null
  sender_user_id: string | null
  created_at: string
  is_read: boolean
  task_id: string | null
  task_status: string | null
  navigation_task_id: string | null
}

export interface NotificationPage {
  records: NotificationItem[]
  total: number
  page: number
  page_size: number
}
