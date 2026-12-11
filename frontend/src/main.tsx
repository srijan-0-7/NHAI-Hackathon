import {lazy, Suspense, useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Sentinel} from './Sentinel'

const Workspace = lazy(() => import('./Workspace'))  // older multi-project workspace, loaded only when opened
const isEngine = () => !location.hash || location.hash === '#' || location.hash === '#/' || location.hash.startsWith('#/engine')

function Root() {
  const [engine, setEngine] = useState(isEngine)
  useEffect(() => {const f = () => setEngine(isEngine()); addEventListener('hashchange', f); return () => removeEventListener('hashchange', f)}, [])
  return engine ? <Sentinel /> : <Suspense fallback={null}><Workspace /></Suspense>
}
createRoot(document.getElementById('root')!).render(<Root />)
