import { useSyncExternalStore } from 'react'
import { Leadership } from './pages/Leadership'
import { VendorPerformance } from './pages/VendorPerformance'
import { createRoot } from 'react-dom/client'
import './styles/global.css'
import { CompletedTasks } from './pages/CompletedTasks'

const root = document.getElementById('root')
if (!root) throw new Error('Missing application root')
function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

function App() {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash)
  if (hash === '#leadership' || hash === '#rsc-performance') {
    return <Leadership ranking={hash === '#rsc-performance'} />
  }
  return hash === '#vendor-performance' ? <VendorPerformance /> : <CompletedTasks />
}

createRoot(root).render(<App />)
