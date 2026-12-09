import { useEffect } from 'react'
import { HashRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { Sidebar } from './layout/Sidebar'
import { TopBar } from './layout/TopBar'
import { ContextPanel } from './layout/ContextPanel'
import { CommandPalette } from './layout/CommandPalette'
import { AgentView } from './views/AgentView'
import { WorkspaceView } from './views/WorkspaceView'
import { SystemView } from './views/SystemView'
import { SoftwareView } from './views/SoftwareView'
import { ToolboxView } from './views/ToolboxView'
import { CapabilitiesView } from './views/CapabilitiesView'
import { SettingsView } from './views/SettingsView'
import { useAppStore } from './store/app'

function Shell() {
  return (
    <div className="flex h-full overflow-hidden bg-bg">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <div className="relative flex min-h-0 flex-1">
          <main className="min-w-0 flex-1 overflow-hidden">
            <Routes>
              <Route path="/" element={<AgentView />} />
              <Route path="/workspace" element={<WorkspaceView />} />
              <Route path="/system" element={<SystemView />} />
              <Route path="/software" element={<SoftwareView />} />
              <Route path="/toolbox" element={<ToolboxView />} />
              <Route path="/capabilities" element={<Navigate to="/capabilities/diagnose" replace />} />
              <Route path="/capabilities/:tab" element={<CapabilitiesView />} />
              <Route path="/settings" element={<SettingsView />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>
          <ContextPanel />
        </div>
      </div>
      <CommandPalette />
    </div>
  )
}

function Shortcuts() {
  const navigate = useNavigate()
  const requestNewChat = useAppStore((s) => s.requestNewChat)
  const setPaletteOpen = useAppStore((s) => s.setPaletteOpen)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey
      if (!mod) return
      const key = event.key.toLowerCase()
      if (key === 'k') {
        event.preventDefault()
        setPaletteOpen(true)
      }
      if (key === 'n') {
        event.preventDefault()
        requestNewChat()
        navigate('/')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [navigate, requestNewChat, setPaletteOpen])

  return null
}

export default function App() {
  const theme = useAppStore((s) => s.theme)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    document.documentElement.setAttribute('data-theme', theme)
  }, [theme])

  return (
    <HashRouter>
      <Shortcuts />
      <Shell />
    </HashRouter>
  )
}
