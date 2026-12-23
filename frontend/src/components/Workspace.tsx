import { useBuyerCategories } from '../context/BuyerCategories'
import { MultiSelect } from './TaskControls'
import type { ReactNode } from 'react'
import { useState } from 'react'
import logo from '../assets/sobeys.png'
import { dateLabel } from '../utils/format'
import styles from './Workspace.module.css'

const paths = {
  chat: 'M22 11.5a10 10 0 0 1-10 10 11 11 0 0 1-4.5-1L2 22l1.5-5.5A10 10 0 1 1 22 11.5 M7 10h10M7 14h6',
  menu: 'M3 5h18M3 12h18M3 19h18',
  calendar: 'M3 5h18v16H3z M3 10h18M8 3v4M16 3v4',
  bell: 'M3 17h18l-2-4V9a7 7 0 0 0-14 0v4z M10 21h4M12 1v1',
  tasks: 'M5 3h14v18H5z M8 8h8M8 12h8M8 16h8',
  chart: 'M3 21V10h4v11M10 21V3h4v18M17 21v-8h4v8',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l5 3',
  profile: 'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21a8 8 0 0 1 16 0',
  sort: 'M8 4v16m-4-4 4 4 4-4M16 20V4m-4 4 4-4 4 4',
  asc: 'M12 20V4m-6 6 6-6 6 6',
  desc: 'M12 4v16m-6-6 6 6 6-6',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v6M12 7v.5',
}

export function Icon({ name, size = 16 }: { name: keyof typeof paths; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"
    fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>
}

function Sidebar({ vendor, leadership, aged }: { vendor: boolean; leadership: boolean; aged: boolean }) {
  const { buyer } = useBuyerCategories()
  return <aside className={styles.side} id="sidebar">
    <strong>Workspace</strong>
    <nav aria-label="Workspace">
      {(!buyer || leadership) && <a href="#leadership" aria-current={leadership ? 'page' : undefined}>
        <Icon name="chart" />Insights
      </a>}
      <a href="#aged-inventory" aria-current={aged ? 'page' : undefined}>
        <Icon name="tasks" />Aged Inventory Tasks
      </a>
      <a href="#vendor-performance" aria-current={vendor ? 'page' : undefined}>
        <Icon name="chart" />Vendor Performance
      </a>
      <a href="#completed-tasks" aria-current={!vendor && !leadership && !aged ? 'page' : undefined}>
        <Icon name="clock" />Completed Tasks
      </a>
    </nav>
    <div className={styles.profile}>
      <span><Icon name="profile" size={21} /></span>
      <div><b>Profile</b><small>User unavailable</small></div>
    </div>
  </aside>
}

interface WorkspaceProps {
  today: string
  children: ReactNode
  aged?: boolean
  vendor?: boolean
  leadership?: boolean
  panel?: ReactNode
}

export function Workspace({ today, children, aged = false, vendor = false, leadership = false, panel }: WorkspaceProps) {
  const [open, setOpen] = useState(() => window.innerWidth >= 1000)
  const { buyer, options, selected, change } = useBuyerCategories()
  const names = Object.values(options)
  return <div className={styles.workspace}>
    <header className={styles.header}>
      <button aria-label="Toggle sidebar" aria-expanded={open} aria-controls="sidebar"
        onClick={() => setOpen(!open)}><Icon name="menu" size={21} /></button>
      <img src={logo} alt="Sobeys" />
      <b>Inventory Control Tower</b>
      {buyer && !leadership && !vendor && <div className={styles.category}>
        <MultiSelect label="Category" disabled={names.length <= 1}
          allLabel={names.length ? 'All Categories' : 'No access'} options={names}
          selected={names.length === 1 ? names : selected.map(id => options[id])}
          onChange={values => change(Object.keys(options).filter(id => values.includes(options[id])))} />
      </div>}
      <time dateTime={today}>{dateLabel(today)}</time>
      <button disabled aria-label="Notifications unavailable"><Icon name="bell" size={22} /></button>
    </header>
    <div className={styles.body}>
      {open && <Sidebar aged={aged} vendor={vendor} leadership={leadership} />}
      <main className={panel ? styles.resizable : undefined}>{children}</main>
      {panel}
    </div>
  </div>
}
