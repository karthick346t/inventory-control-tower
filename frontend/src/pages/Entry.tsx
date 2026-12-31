import { useState, type FormEvent } from 'react'
import { Brand, Icon } from '../components/Workspace'
import { useAuth } from '../context/AuthContext'
import { navigation, route, screens, screenTitle } from '../routes/screens'
import { dateLabel } from '../utils/format'
import workspace from '../components/Workspace.module.css'
import styles from './Entry.module.css'

function DateStamp() {
  const day = new Date().toLocaleDateString('sv-SE')
  return <time dateTime={day}><Icon name="calendar" />{dateLabel(day)}</time>
}

export function Login({ signIn, message }: {
  signIn: (email: string, password: string) => Promise<void>; message: string
}) {
  const [visible, show] = useState(false)
  const [forgot, reset] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || forgot) return
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await signIn(String(form.get('email')).trim(), String(form.get('password')))
    } catch (reason) {
      setError(reason instanceof TypeError ? 'Unable to reach the server. Please try again.'
        : reason instanceof Error ? reason.message : 'Unable to sign in.')
    } finally {
      setBusy(false)
    }
  }

  return <>
    <header className={workspace.header}><Brand /><DateStamp /></header>
    <main className={styles.login}>
      <h1>{forgot ? 'Forgot password' : 'Login'}</h1>
      <form onSubmit={submit}>
        <h2>{forgot ? 'Reset your password' : 'Sign in to your workspace'}</h2>
        {forgot && <p role="status">Password reset is not yet available.</p>}
        <label>Email address<input name="email" type="email" autoComplete="username" required
          maxLength={200} disabled={busy || forgot} /></label>
        {forgot ? <>
          <button className={styles.submit} disabled>Send reset link</button>
          <button type="button" onClick={() => reset(false)}>Back to sign in</button>
        </> : <>
          <label htmlFor="password">Password</label>
          <div className={styles.password}>
            <input id="password" type={visible ? 'text' : 'password'} autoComplete="current-password"
              required name="password" maxLength={1024} disabled={busy} />
            <button type="button" aria-label={visible ? 'Hide password' : 'Show password'} onClick={() => show(!visible)}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
                <path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3"/>
                {visible && <path d="M3 3L21 21"/>}
              </svg>
            </button>
          </div>
          <button type="button" className={styles.forgot} disabled={busy}
            onClick={() => { reset(true); show(false); setError('') }}>Forgot password?</button>
          <button className={styles.submit} disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
          {(error || message) && <p role="alert">{error || message}</p>}
        </>}
      </form>
    </main>
  </>
}

function RouteWarning({ hash }: { hash: string }) {
  const [dismissed, dismiss] = useState(false)
  if (dismissed) return null
  const restricted = route(screens.map(item => item.id), hash)
  return <div className={styles.warning} role="alert">
    <svg width="22" height="22" viewBox="0 0 24 24" stroke="currentColor" fill="none" strokeWidth="2"
      strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3 2 21h20L12 3ZM12 9v5m0 2v2" />
    </svg>
    <div>
      <b>{restricted ? 'Access restricted' : 'Page not found'}</b>
      <p>{restricted ? 'You do not have permission to access this page. Please select an available workspace below.'
        : 'This page does not exist. Please select an available workspace below.'}</p>
    </div>
    <button aria-label="Dismiss warning" onClick={() => dismiss(true)}>&times;</button>
  </div>
}

export function Landing({ hash }: { hash: string }) {
  const { user } = useAuth()
  const cards = navigation(user.screens)
  const officer = user.role === 'QC Officer' || user.role === 'IC Officer'
  return <>
    <section className={styles.landing}>
      <strong>{officer ? 'QC / IC' : user.role} workspace</strong>
      <h1>Welcome back, {user.name.trim().split(/\s+/)[0]}</h1>
      <div className={styles.notice}>
        {hash && <RouteWarning key={hash} hash={hash} />}
      </div>
      {!cards.length && <p role="alert">No screens are available. Contact your administrator.</p>}
      <nav aria-label="Workspace cards">
        {cards.map(item => <a href={item.hash} key={item.id}>
          <span><Icon name={item.icon} size={21} /></span>
          <h2>{screenTitle(item, user.role)}</h2>
          <p>{item.id === '3' && officer ? 'Review completed assignments, action records and recovered value.' : item.description}</p>
          <b aria-hidden="true">→</b>
        </a>)}
      </nav>
    </section>
  </>
}
