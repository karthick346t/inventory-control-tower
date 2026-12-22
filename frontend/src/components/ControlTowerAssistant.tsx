import { useEffect, useRef, useState } from 'react'
import type { Insights, Scope } from '../types/leadership'
import { dateLabel, money } from '../utils/format'
import { months } from './LeadershipCharts'
import { Icon } from './Workspace'
import styles from './ControlTowerAssistant.module.css'

interface AssistantProps {
  scope: Scope
  categories: string[]
  report?: Insights
  error: string
}

interface Exchange {
  question: string
  answer: string
  context: string
}

const prompt = 'Summarise this view'

function summary(report: Insights) {
  const totals = report.totals
  if (!totals) return 'No inventory snapshots match these filters.'
  return [
    'Total inventory: ' + money(totals.total_inventory),
    'Critical inventory: ' + money(totals.critical_inventory),
    'Shrink: ' + money(totals.lost),
    'Value recovered: ' + money(totals.recovered),
    'CAD · Latest snapshot ' + dateLabel(report.as_of ?? ''),
  ].join('\n')
}

export function ControlTowerAssistant({ scope, categories, report, error }: AssistantProps) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState('')
  const [messages, setMessages] = useState<Exchange[]>([])
  const log = useRef<HTMLDivElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const context = [
    scope.month ? months[scope.month - 1] : 'All months', scope.year,
    scope.regions.join(', ') || 'All regions',
    scope.rscs.join(', ') || 'All RSCs',
    categories.join(', ') || 'All categories',
  ].filter(Boolean).join(' · ')

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages, open])

  function send(question: string) {
    if (!question) return
    const summarise = /^summari[sz]e this view[.!?]?$/i.test(question)
    let answer = 'AI integration is pending. Use “Summarise this view” for the current KPIs.'
    if (summarise) {
      if (report) answer = summary(report)
      else answer = error || 'The report is loading. Please try again when the values appear.'
    }
    setMessages(previous => [...previous, { question, answer, context }])
    input.current?.focus()
  }

  function close() {
    setOpen(false)
    requestAnimationFrame(() => launcher.current?.focus())
  }

  if (!open) return <button ref={launcher} className={styles.launcher} aria-label="Open Control Tower Assistant"
    onClick={() => setOpen(true)}><Icon name="chat" size={23} /></button>

  return <aside className={styles.panel} aria-label="Control Tower Assistant"
    onKeyDown={event => { if (event.key === 'Escape') close() }}>
    <header>
      <Icon name="chat" size={21} />
      <h2>Control Tower Assistant</h2>
      <button aria-label="Close Control Tower Assistant" onClick={close}>×</button>
    </header>
    <div className={styles.context}>
      <strong>Current filters</strong>
      <p>{scope.year ? context : error || 'Loading filters…'}</p>
    </div>
    <div className={styles.messages} role="log" aria-label="Conversation" ref={log}>
      <p>I can summarise the inventory and recovery values in your current view.</p>
      {messages.map(({ question, answer, context }, index) => <div key={index}>
        <p className={styles.question}>{question}</p>
        <p><small>{context}</small>{answer}</p>
      </div>)}
    </div>
    <form onSubmit={event => {
      event.preventDefault()
      send(draft.trim())
      setDraft('')
    }}>
      <button type="button" disabled={!report} onClick={() => send(prompt)}>{prompt}</button>
      <div>
        <input autoFocus ref={input} aria-label="Message" placeholder="Ask about this view…"
          value={draft} onChange={event => setDraft(event.target.value)} />
        <button disabled={!draft.trim()}>Send</button>
      </div>
    </form>
  </aside>
}
