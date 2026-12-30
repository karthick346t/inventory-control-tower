import { useEffect, useRef } from 'react'
import styles from './TaskId.module.css'

const uuidTask = /^TSK-([0-9a-f]{8})-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function TaskId({ id }: { id: string }) {
  const match = uuidTask.exec(id)
  if (!match) return <span className={styles.id}>{id}</span>
  return <ShortTaskId id={id} label={`TSK-${match[1]}...`} />
}

function ShortTaskId({ id, label }: { id: string; label: string }) {
  const tooltip = useRef<HTMLSpanElement>(null)

  function hide() {
    tooltip.current?.hidePopover()
  }

  function show(anchor: HTMLSpanElement) {
    const tip = tooltip.current
    if (!tip) return
    const bounds = anchor.getBoundingClientRect()
    tip.showPopover()
    const left = Math.min(bounds.left, document.documentElement.clientWidth - tip.offsetWidth - 8)
    tip.style.left = Math.max(8, left) + 'px'
    tip.style.top = (bounds.bottom + tip.offsetHeight + 8 <= window.innerHeight
      ? bounds.bottom + 4 : bounds.top - tip.offsetHeight - 4) + 'px'
  }

  useEffect(() => {
    window.addEventListener('scroll', hide, true)
    window.addEventListener('resize', hide)
    return () => {
      window.removeEventListener('scroll', hide, true)
      window.removeEventListener('resize', hide)
    }
  }, [])

  return <span className={styles.id} tabIndex={0} aria-label={id}
    onMouseEnter={event => show(event.currentTarget)} onMouseLeave={hide}
    onFocus={event => show(event.currentTarget)} onBlur={hide}
    onKeyDown={event => { if (event.key === 'Escape') hide() }}>
    {label}
    <span ref={tooltip} popover="manual" role="tooltip" className={styles.tooltip}>{id}</span>
  </span>
}
