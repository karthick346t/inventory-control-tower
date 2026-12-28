import { Workspace } from './components/Workspace'
import { AuthProvider, useAuth } from './context/AuthContext'
import { Landing } from './pages/Entry'
import { route } from './routes/screens'
import { NotificationNavigation } from './context/NotificationNavigation'
import { ToastProvider } from './components/Toast'
import { Admin } from './pages/Admin'
import { BuyerCategories, useBuyerCategories } from './context/BuyerCategories'
import { OfficerInventory } from './pages/OfficerInventory'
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
  const { user, today } = useAuth()
  const { officer } = useBuyerCategories()
  const screen = route(user.screens, hash)
  if (screen?.id === '5') return <Leadership ranking={hash === '#rsc-performance'} />
  if (screen?.id === '6') return <Admin />

  const landing = !screen && ['Buyer', 'QC Officer', 'IC Officer'].includes(user.role)
  return <Workspace today={today} landing={landing} vendor={screen?.id === '2'}>
    {!screen && <Landing hash={hash} />}
    {screen?.id === '1' && <BuyerInventory actionTab={hash === '#inventory-action'} />}
    {screen?.id === '2' && <VendorPerformance />}
    {screen?.id === '3' && <CompletedTasks />}
    {screen?.id === '4' && officer && <OfficerInventory scope={officer} />}
  </Workspace>
}

createRoot(root).render(
  <AuthProvider>
    <ToastProvider>
      <BuyerCategories>
        <NotificationNavigation><App /></NotificationNavigation>
      </BuyerCategories>
    </ToastProvider>
  </AuthProvider>
)
