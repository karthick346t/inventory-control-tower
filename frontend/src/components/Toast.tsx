import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import styles from './Workspace.module.css'

type Notify = (message: string, kind?: 'success' | 'error') => void
const ToastContext = createContext<Notify | null>(null)

export function useToast() {
  const notify = useContext(ToastContext)
  if (!notify) throw new Error('Missing toast provider')
  return notify
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ message: string; kind: 'success' | 'error' }>()
  const popup = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!toast) return
    const element = popup.current!
    const observer = new ResizeObserver(position)
    function position() {
      const header = document.querySelector('header')
      if (!header) return
      observer.observe(header)
      element.style.top = header.getBoundingClientRect().bottom + 8 + 'px'
    }
    position()
    element.showPopover()
    const timer = window.setTimeout(() => setToast(undefined), 4000)
    return () => {
      observer.disconnect()
      clearTimeout(timer)
      element.hidePopover()
    }
  }, [toast])

  return <ToastContext.Provider value={(message, kind = 'success') => setToast({ message, kind })}>
    {children}
    {toast && <div ref={popup} popover="manual" className={styles.toast}
      role={toast.kind === 'error' ? 'alert' : 'status'}>
      {toast.message}
      <button aria-label="Dismiss message" onClick={() => setToast(undefined)}>×</button>
    </div>}
  </ToastContext.Provider>
}
