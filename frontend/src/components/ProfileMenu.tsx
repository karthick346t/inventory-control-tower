import { logout } from '../services/session'
import { useAuth } from '../context/AuthContext'
import { useToast } from './Toast'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useBuyerCategories } from '../context/BuyerCategories'
import { getOptions, getOwner, submitRequest } from '../services/reallocation'
import type { Owner, Profile } from '../types/reallocation'
import workspace from './Workspace.module.css'
import styles from './ProfileMenu.module.css'

export function ProfileMenu({ profile }: { profile: Profile }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [requesting, setRequesting] = useState(false)
  const [busy, setBusy] = useState(false)
  const notify = useToast()
  const { user } = useAuth()
  const director = profile.role === 'Leadership'
  const role = director ? 'Director' : profile.role
  const initials = profile.name.split(/\s+/).slice(0, 2).map(word => word[0]).join('')
  const title = requesting ? 'Request reallocation' : 'My Profile'
  return <>
    <button className={workspace.profile} aria-label="My Profile" onClick={() => dialog.current?.showModal()}>
      <span>{initials}</span><div><b>{profile.name}</b><small>{role}</small></div>
    </button>
    <dialog ref={dialog} className={styles.popup} aria-label={title}
      onCancel={event => { if (busy) event.preventDefault() }} onClose={() => setRequesting(false)}>
      <header><h2>{title}</h2><button aria-label="Close" disabled={busy}
        onClick={() => dialog.current?.close()}>×</button></header>
      {requesting ? <RequestForm profile={profile} busy={busy} setBusy={setBusy}
        cancel={() => dialog.current?.close()} done={() => { dialog.current?.close(); notify('Reallocation requested.') }} />
        : <>
          <section><strong>{initials}</strong><div><b>{profile.name}</b><small>{profile.user_id}</small></div></section>
          <dl>
            {!director && role !== 'Admin' && <>
              <dt>Email</dt><dd>{profile.email}</dd>
              <dt>Assigned RSC</dt><dd>{profile.rscs.join(', ') || '—'}</dd>
              <dt>Category</dt><dd>{Object.values(profile.categories).join(', ') || '—'}</dd>
            </>}
            <dt>Role</dt><dd>{role}</dd>
          </dl>
          {role === 'Buyer' && user.screens.includes('1') && <button onClick={() => setRequesting(true)}>Request reallocation</button>}
          <button onClick={logout}>Log out</button>
        </>}
    </dialog>
  </>
}

function RequestForm({ profile, busy, setBusy, cancel, done }: {
  profile: Profile; busy: boolean; setBusy: (busy: boolean) => void; cancel: () => void; done: () => void
}) {
  const { today } = useBuyerCategories()
  const [options, setOptions] = useState<Record<string, string>>()
  const [category, setCategory] = useState('')
  const [owner, setOwner] = useState<Owner>()
  const [error, setError] = useState('')
  const [start, setStart] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    const load = category
      ? getOwner(category, signal).then(({ data }) => { if (!signal.aborted) setOwner(data) })
      : getOptions(signal).then(({ data }) => { if (!signal.aborted) setOptions(data) })
    load.catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [category])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!owner || busy) return
    const form = new FormData(event.currentTarget)
    const reason = String(form.get('reason')).trim()
    if (!reason) return setError('Enter a reason for the request.')
    setBusy(true)
    setError('')
    try {
      await submitRequest({ category_id: category, from_date: start, till_date: String(form.get('end')), reason })
      done()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit request.')
    } finally {
      setBusy(false)
    }
  }

  return <form onSubmit={submit}>
    <fieldset disabled={busy}>
      <label>User ID<input readOnly value={profile.user_id} /></label>
      <label>Category<select required value={category} onChange={event => {
        setCategory(event.target.value); setOwner(undefined); setError('')
      }}>
        <option value="" disabled>{!options ? 'Loading...' : Object.keys(options).length ? 'Select category' : 'No categories available'}</option>
        {Object.entries(options ?? {}).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></label>
      {category && (owner ? <div>
        <label>Allocated Buyer ID<input readOnly value={owner.user_id} /></label>
        <label>Allocated Buyer Name<input readOnly value={owner.name} /></label>
      </div> : !error && <p role="status">Finding allocated Buyer...</p>)}
      <div>
        <label>From<input type="date" required value={start} onChange={event => setStart(event.target.value)} /></label>
        <label>Till<input type="date" required name="end" min={start > today ? start : today} /></label>
      </div>
      <label>Reason for request *<textarea required name="reason" maxLength={200} rows={4} /></label>
      {error && <p role="alert">{error}</p>}
      <div><button type="button" onClick={cancel}>Cancel</button>
        <button disabled={!owner}>{busy ? 'Submitting...' : 'Request'}</button></div>
    </fieldset>
  </form>
}
