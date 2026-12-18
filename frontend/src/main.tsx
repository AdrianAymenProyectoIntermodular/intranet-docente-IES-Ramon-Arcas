import '@fontsource-variable/figtree'
import '@fontsource-variable/roboto-slab'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import App from './App'
import { desactivarServiceWorkerDesarrollo, registrarServiceWorker, swHabilitado } from './lib/pwa'
import { AuthProvider } from './auth/AuthProvider'
import { ToastProvider } from './components/ui/ToastProvider'
import './styles/tokens.css'
import './styles/base.css'
import './styles/motion.css'
import './styles/layout.css'
import './styles/components.css'
import './styles/pages.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <App />
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
)

// El service worker solo funciona en el build de producción (F4-01 RF-1 y RF-1b).
window.addEventListener('load', () => {
  void (swHabilitado() ? registrarServiceWorker() : desactivarServiceWorkerDesarrollo())
})
