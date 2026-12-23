import { BuyerCategories, useBuyerCategories } from './context/BuyerCategories'
import { BuyerInventory } from './pages/BuyerInventory'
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
  const { ready, buyer } = useBuyerCategories()
  if (!hash && !ready) return null
  if (hash === '#aged-inventory' || hash === '#inventory-action' || (!hash && buyer)) {
    return <BuyerInventory actionTab={hash === '#inventory-action'} />
  }
  if (hash === '#leadership' || hash === '#rsc-performance') {
    return <Leadership ranking={hash === '#rsc-performance'} />
  }
  return hash === '#vendor-performance' ? <VendorPerformance /> : <CompletedTasks />
}

createRoot(root).render(<BuyerCategories><App /></BuyerCategories>)
