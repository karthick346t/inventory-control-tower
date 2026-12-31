import { useEffect, useRef, useState } from 'react'
import type { AssistantIntent, Insights, Scope } from '../types/leadership'
import { askAssistant } from '../services/leadership'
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

export function ControlTowerAssistant({ scope, categories, report, error }: AssistantProps) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState('')
  const [messages, setMessages] = useState<Exchange[]>([])
  const [pending, setPending] = useState('')
  const controller = useRef<AbortController | null>(null)
  const history = useRef<AssistantIntent[]>([])
  const log = useRef<HTMLDivElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const disabled = !report || !scope.year || !!pending
  const context = [
    scope.month ? months[scope.month - 1] : 'All months', scope.year,
    scope.regions.join(', ') || 'All regions',
    scope.rscs.join(', ') || 'All RSCs',
    categories.join(', ') || 'All categories',
  ].filter(Boolean).join(' · ')

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages, pending, open])

  useEffect(() => {
    history.current = []
    setPending('')
    return () => {
      controller.current?.abort()
      controller.current = null
    }
  }, [scope])

  async function send(question: string) {
    if (!question || controller.current || disabled) return
    const request = new AbortController()
    controller.current = request
    setPending(question)
    input.current?.focus()
    let messageScope = context
    let answer: string
    try {
      const result = await askAssistant(question, scope, history.current, request.signal)
      if (request.signal.aborted) return
      answer = result.answer
      messageScope = result.scope_label ?? context
      if (result.intent) history.current = [...history.current, result.intent].slice(-4)
    } catch {
      if (request.signal.aborted) return
      answer = 'I could not retrieve this report. Please try again.'
    }
    controller.current = null
    setMessages(previous => [...previous, { question, answer, context: messageScope }].slice(-12))
    setPending('')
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
      <p>{error || (scope.year ? context : report ? 'No reporting periods available.' : 'Loading filters…')}</p>
    </div>
    <div className={styles.messages} role="log" aria-label="Conversation" ref={log}>
      <p>Ask about inventory risk, recovery, actions, RSCs, categories or vendors.</p>
      {messages.map(({ question, answer, context }, index) => <div key={index}>
        <p className={styles.question}>{question}</p>
        <p><small>{context}</small>{answer}</p>
      </div>)}
      {pending && <div>
        <p className={styles.question}>{pending}</p>
        <p role="status">Checking the selected view...</p>
      </div>}
    </div>
    <form onSubmit={event => {
      event.preventDefault()
      if (disabled) return
      send(draft.trim())
      setDraft('')
    }}>
      <button type="button" disabled={disabled} onClick={() => send(prompt)}>{prompt}</button>
      <div>
        <input autoFocus ref={input} aria-label="Message" placeholder="Ask about this view…"
          maxLength={500} value={draft} onChange={event => setDraft(event.target.value)} />
        <button disabled={!draft.trim() || disabled}>Send</button>
      </div>
    </form>
  </aside>
}
