import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './styles/argusReview.css'
import './styles/themeGraph.css'
import './styles/workbench.css'
import './styles/appShell.css'
import './styles/argusScreens.css'
import './styles/reviewScreen.css'
import './styles/standardReports.css'
import './styles/pageBar.css'
import './styles/scroll.css'
import './styles/type.css'
import './styles/loading.css'
import './styles/shapes.css'
import './styles/targets.css'
import './styles/lists.css'
import './styles/keyFigures.css'
import './styles/motion.css'
import './styles/evidence.css'
import App from './App.tsx'
import { ErrorBoundary } from './components/ErrorBoundary.tsx'
import { fetchPagesAhead } from './lib/pagesAhead.ts'
import { watchPresses } from './lib/pressedButton.ts'

// A tab left open across a deploy still points at old hashed page chunks, which
// 404 and would blank the app. Reload to pick up the new build (at most once per 10s, so a truly missing chunk cannot loop).
window.addEventListener('vite:preloadError', (e) => {
  try {
    const last = Number(sessionStorage.getItem('chunk-reload'))
    if (Date.now() - last < 10_000) return
    sessionStorage.setItem('chunk-reload', String(Date.now()))
  } catch {
    return
  }
  e.preventDefault()
  location.reload()
})

watchPresses()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary root>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)

if (import.meta.env.PROD) { // the first screen goes first; without the files each page loads when it is opened
  window.addEventListener('load', () => setTimeout(() => void fetchPagesAhead().catch(() => {}), 1_000))
}
