const api = '/api/v1/auth/'
const activity = 'ict.lastActivity'
const expiry = 'ict.sessionEnd'
const idle = 30 * 60 * 1000
let refresh: Promise<void> | undefined
let generation = 0
let closed = false
let revision = 0
let logoutRequest: Promise<void> | undefined

function csrf() {
  return document.cookie.split('; ').find(item => item.startsWith('csrf_token='))?.slice(11)
}

function expired() {
  const now = Date.now()
  const last = Number(localStorage.getItem(activity))
  const end = Number(localStorage.getItem(expiry))
  return (last > 0 && now - last >= idle) || (end > 0 && now >= end)
}

function closeSession() {
  closed = true
  generation++
  localStorage.removeItem(activity)
  localStorage.setItem(expiry, '0')
  window.dispatchEvent(new Event('ict:logout'))
}

function post(path: string, body?: object) {
  return fetch(api + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json',
      'X-CSRF-Token': path === 'login' ? 'login' : csrf() ?? 'logout' },
    body: JSON.stringify(body),
  })
}

export async function login(email: string, password: string) {
  await logoutRequest
  const response = await post('login', { email, password })
  if (response.status === 401) throw new Error('Incorrect email or password. Please try again.')
  if (response.status === 429) throw new Error('Too many attempts. Please try again later.')
  if (!response.ok) throw new Error('Sign-in unavailable. Please try again.')
  const session = await response.json()
  generation++
  closed = false
  localStorage.setItem(activity, String(Date.now()))
  localStorage.setItem(expiry, String(session.session_expires_at * 1000))
}

export function logout() {
  if (closed) return
  history.replaceState(null, '', location.pathname + location.search)
  closeSession()
  logoutRequest = post('logout').then(response => {
    if (!response.ok) throw new Error()
  }).catch(() => {
    window.dispatchEvent(new Event('ict:logout-error'))
  })
}

export function watchSession() {
  if (!localStorage.getItem(activity)) localStorage.setItem(activity, String(Date.now()))
  function check() {
    if (expired()) logout()
  }
  function record() {
    check()
    if (!closed) localStorage.setItem(activity, String(Date.now()))
  }
  const events = ['pointerdown', 'keydown', 'wheel', 'pointermove', 'touchstart']
  function interact(event: Event) {
    if (event.isTrusted && (event.type !== 'pointermove' || Date.now() - Number(localStorage.getItem(activity)) > 1000)) record()
  }
  const timer = window.setInterval(check, 1000)
  window.addEventListener('focus', check)
  events.forEach(name => window.addEventListener(name, interact, { passive: true }))
  return () => {
    clearInterval(timer)
    window.removeEventListener('focus', check)
    events.forEach(name => window.removeEventListener(name, interact))
  }
}

async function renew(version: number) {
  const response = await post('refresh')
  if (closed || generation !== version) return
  if (response.status === 401 || response.status === 403) return
  if (!response.ok) throw new Error('Session service unavailable.')
  revision++
}

export async function apiFetch(url: string, init: RequestInit = {}) {
  if (expired()) logout()
  if (closed || localStorage.getItem(expiry) === '0') throw new Error('Signed out.')
  const version = generation
  if (refresh) await refresh
  if (closed || generation !== version) throw new Error('Session changed.')
  const before = revision
  const headers = new Headers(init.headers)
  if (init.method && init.method !== 'GET') headers.set('X-CSRF-Token', csrf() ?? '')
  const send = () => fetch(url, { ...init, headers })
  let response = await send()
  if (response.status === 401 && csrf() && !closed && version === generation && !expired()) {
    // A late 401 may belong to the access cookie that another request already renewed.
    if (before === revision) {
      refresh ??= renew(version).finally(() => { refresh = undefined })
      await refresh
    }
    if (revision !== before && !closed && version === generation && !expired()) response = await send()
  }
  if (closed || version !== generation) throw new Error('Session changed.')
  if (response.status === 401) closeSession()
  if (response.status === 403 && url !== api + 'me') window.dispatchEvent(new Event('ict:permissions'))
  return response
}
