export interface VendorQuery {
  search: string
  rscs: string[]
  sortBy?: keyof VendorPage['records'][number]
  pageSize?: number
  sortOrder: 'asc' | 'desc'
  year?: number
  month?: number
  page: number
}

export interface VendorPage {
  rsc_options: string[]
  year_options: number[]
  year: number
  month: number
  total: number
  page: number
  page_size: number
  records: {
    vendor_id: string
    vendor_name: string
    total_po: number
    on_time_delivery_pct: number
    dump_pct: number
    donate_pct: number
    vendor_return_pct: number
    performance_score: number
  }[]
}
