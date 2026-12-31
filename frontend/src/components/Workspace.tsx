import { useAuth } from '../context/AuthContext'
import { navigation, route, screenTitle } from '../routes/screens'
import { NotificationBell } from './Notifications'
import { ProfileMenu } from './ProfileMenu'
import { useBuyerCategories } from '../context/BuyerCategories'
import { MultiSelect } from './TaskControls'
import type { ReactNode } from 'react'
import { useState } from 'react'
import logo from '../assets/sobeys-logo.png'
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

function Sidebar() {
  const { user } = useAuth()
  const active = route(user.screens, location.hash)
  return <aside className={styles.side} id="sidebar">
    <strong>Workspace</strong>
    <nav aria-label="Workspace">
      {navigation(user.screens).map(item => <a key={item.id} href={item.hash}
        aria-current={item === active ? 'page' : undefined}>
        <Icon name={item.icon} />{screenTitle(item, user.role)}
      </a>)}
    </nav>
    <ProfileMenu profile={user} />
  </aside>
}

export function Brand() {
  return <>
    <a href="#" aria-label="Sobeys home"><img src={logo} width="2310" height="578" alt="Sobeys" /></a>
    <b>Inventory Control Tower</b>
  </>
}

export function Bell() {
  const { user } = useAuth()
  if (!['Buyer', 'QC Officer', 'IC Officer'].includes(user.role)) return null
  return <NotificationBell><Icon name="bell" size={22} /></NotificationBell>
}

interface WorkspaceProps {
  today: string
  children: ReactNode
  landing?: boolean
  vendor?: boolean
  leadership?: boolean
  panel?: ReactNode
}

export function Workspace({ today, children, landing = false, vendor = false, leadership = false, panel }: WorkspaceProps) {
  const [open, setOpen] = useState(() => window.innerWidth >= 1000)
  const { buyer, officer, options, selected, change } = useBuyerCategories()
  const { user } = useAuth()
  const regions = user.regions?.join(', ')
  const names = Object.values(options)
  return <div className={styles.workspace}>
    <header className={styles.header}>
      {landing ? <div className={styles.menuSlot} aria-hidden="true" /> :
        <button className={styles.menuSlot} aria-label="Toggle sidebar" aria-expanded={open} aria-controls="sidebar"
          onClick={() => setOpen(!open)}><Icon name="menu" size={21} /></button>}
      <Brand />
      {officer && <span className={styles.officer}>{officer.rscs.join(', ')}</span>}
      {buyer && !leadership && !vendor && <div className={styles.category}>
        <MultiSelect label="Category" disabled={names.length <= 1}
          allLabel={names.length ? 'All' : 'No access'} options={names}
          selected={names.length === 1 ? names : selected.map(id => options[id])}
          onChange={values => change(Object.keys(options).filter(id => values.includes(options[id])))} />
      </div>}
      {(buyer || officer) && regions && <span className={styles.region} title={regions}>Region: {regions}</span>}
      <time dateTime={today}>{dateLabel(today)}</time>
      <Bell />
    </header>
    <div className={styles.body}>
      {!landing && open && <Sidebar />}
      <main className={panel ? styles.resizable : undefined}>{children}</main>
      {panel}
    </div>
  </div>
}
