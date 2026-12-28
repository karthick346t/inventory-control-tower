import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { apiFetch, login, watchSession } from '../services/session'
import type { Profile } from '../types/reallocation'
import { Login } from '../pages/Entry'

interface Identity {
  user: Profile & { screens: string[]; role_id: number; permanent_category_id: string | null }
  today: string
}

const AuthContext = createContext<Identity | null>(null)

export function useAuth() {
  const identity = useContext(AuthContext)
  if (!identity) throw new Error('Missing authenticated user')
  return identity
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [identity, setIdentity] = useState<Identity>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    function clear() {
      setIdentity(undefined)
      setLoading(false)
      setError('')
    }
    function synchronize(event: StorageEvent) {
      if (event.key === 'ict.sessionEnd') location.reload()
    }
    function failed() { setError('Session closed locally. Unable to reach the logout service.') }
    window.addEventListener('ict:logout', clear)
    window.addEventListener('ict:logout-error', failed)
    window.addEventListener('storage', synchronize)
    return () => {
      window.removeEventListener('ict:logout', clear)
      window.removeEventListener('ict:logout-error', failed)
      window.removeEventListener('storage', synchronize)
    }
  }, [])

  async function load(signal?: AbortSignal) {
    try {
      const response = await apiFetch('/api/v1/auth/me', { signal })
      if (response.status === 401) return
      if (response.status === 403) {
        setIdentity(undefined)
        setError('Workspace access denied. Contact your administrator.')
        return
      }
      if (!response.ok) throw new Error()
      const user = await response.json()
      const today = response.headers.get('X-Business-Date') ?? ''
      if (!signal?.aborted) {
        setIdentity(previous => JSON.stringify(previous) === JSON.stringify({ user, today }) ? previous : { user, today })
        setError('')
      }
    } catch {
      if (!signal?.aborted) {
        setIdentity(undefined)
        setError(localStorage.getItem('ict.sessionEnd') === '0' ? '' : 'Unable to verify workspace access. Please sign in again.')
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [])

  const active = !!identity
  useEffect(() => {
    if (!active) return
    const stop = watchSession()
    let pending: AbortController | undefined
    function refresh() {
      if (pending) return
      pending = new AbortController()
      void load(pending.signal).finally(() => { pending = undefined })
    }
    const events = ['focus', 'hashchange', 'ict:permissions']
    events.forEach(name => window.addEventListener(name, refresh))
    const timer = window.setInterval(refresh, 60000)
    return () => {
      pending?.abort()
      stop()
      clearInterval(timer)
      events.forEach(name => window.removeEventListener(name, refresh))
    }
  }, [active])

  if (loading) return <p role="status">Checking session...</p>
  if (!identity) return <Login message={error} signIn={async (email, password) => {
    await login(email, password)
    await load()
  }} />
  const { user, today } = identity
  // A different response order alone must not remount the workspace and restart polling.
  const scope = JSON.stringify([
    user.user_id, user.role_id, [...user.screens].sort(), Object.entries(user.categories).sort(),
    [...user.rscs].sort(), today,
  ])
  return <AuthContext.Provider key={scope} value={identity}>{children}</AuthContext.Provider>
}
