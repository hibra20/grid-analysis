import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { syncCriteria } from './config/criteria'

// The criteria profile of the results database decides the limits before any module reads them.
syncCriteria().finally(async () => {
  const { default: App } = await import('./App')
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
})
