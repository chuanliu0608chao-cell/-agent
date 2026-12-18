import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { AgentView } from '../views/AgentView'
import { WorkspaceView } from '../views/WorkspaceView'
import { SystemView } from '../views/SystemView'
import { SoftwareView } from '../views/SoftwareView'
import { DirectoryView } from '../views/DirectoryView'
import { ToolboxView } from '../views/ToolboxView'
import { CapabilitiesView } from '../views/CapabilitiesView'
import { SettingsView } from '../views/SettingsView'

/**
 * 路由保活：页面首次进入后保持挂载，切换时只隐藏不卸载。
 * 这样输入框、滚动位置、页面内 state 都会保留，切回不重建。
 */
const VIEWS: Record<string, () => ReactNode> = {
  '/chat': () => <AgentView />,
  '/workspace': () => <WorkspaceView />,
  '/system': () => <SystemView />,
  '/software': () => <SoftwareView />,
  '/directory': () => <DirectoryView />,
  '/toolbox': () => <ToolboxView />,
  '/capabilities': () => <CapabilitiesView />,
  '/settings': () => <SettingsView />,
}

function resolveKey(pathname: string): string | null {
  if (pathname.startsWith('/capabilities')) return '/capabilities'
  // 设置页有二级路由（/settings/ai 等），都归到 /settings 这个保活视图
  if (pathname.startsWith('/settings')) return '/settings'
  return VIEWS[pathname] ? pathname : null
}

export function KeepAliveRoutes() {
  const { pathname } = useLocation()
  const key = resolveKey(pathname)
  const [mounted, setMounted] = useState<string[]>(key ? [key] : [])

  useEffect(() => {
    if (!key) return
    setMounted((prev) => (prev.includes(key) ? prev : [...prev, key]))
  }, [key])

  if (pathname === '/' || pathname === '/capabilities') {
    return <Navigate to={pathname === '/' ? '/chat' : '/capabilities/diagnose'} replace />
  }
  if (!key) return <Navigate to="/chat" replace />

  // 首次渲染时若 effect 还没跑，也要保证当前页被挂载
  const keys = mounted.includes(key) ? mounted : [...mounted, key]

  return (
    <>
      {keys.map((k) => (
        <div key={k} className={k === key ? 'h-full' : 'hidden'}>
          {VIEWS[k]()}
        </div>
      ))}
    </>
  )
}
