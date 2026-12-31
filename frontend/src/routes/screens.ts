export const buyerHistoryTitle = 'Task History and Outcomes'

export const screens = [
  { id: '1', hash: '#aged-inventory', title: 'Aged Inventory & Actions', icon: 'tasks',
    description: 'Review at-risk inventory, assign actions and track team progress.' },
  { id: '4', hash: '#aged-inventory', title: 'Aged Inventory Tasks', icon: 'tasks',
    description: 'View assigned inventory tasks, update progress and complete actions.' },
  { id: '2', hash: '#vendor-performance', title: 'Vendor Performance', icon: 'chart',
    description: 'Compare vendor delivery, action rates and performance scores.' },
  { id: '3', hash: '#completed-tasks', title: 'Completed Tasks', icon: 'clock',
    description: 'Review completed tasks, action history and recovered value.' },
  { id: '5', hash: '#leadership', title: 'Insights', icon: 'chart', description: '' },
  { id: '6', hash: '#reallocation', title: 'Reallocation Approval', icon: 'tasks', description: '' },
] as const

export function screenTitle(screen: typeof screens[number], role: string) {
  return screen.id === '3' && role === 'Buyer' ? buyerHistoryTitle : screen.title
}

export function navigation(grants: string[]) {
  return screens.filter(screen => grants.includes(screen.id))
}

export function route(grants: string[], hash: string) {
  const available = navigation(grants)
  if (!hash) return available.find(screen => !screen.description)
  return available.find(screen => screen.hash === hash ||
    (screen.id === '1' && hash === '#inventory-action') ||
    (screen.id === '5' && hash === '#rsc-performance'))
}
