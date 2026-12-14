import { useEffect, useState } from 'react'
import { HashRouter, useNavigate } from 'react-router-dom'
import { Download, X } from 'lucide-react'
import { Sidebar } from './layout/Sidebar'
import { TopBar } from './layout/TopBar'
import { ContextPanel } from './layout/ContextPanel'
import { CommandPalette } from './layout/CommandPalette'
import { KeepAliveRoutes } from './layout/KeepAliveRoutes'
import { Backdrop } from './layout/Backdrop'
import * as api from './lib/api'
import { useAppStore } from './store/app'

function UpdateBanner() {
  const navigate = useNavigate()
  const [latest, setLatest] = useState('')
  const [pageUrl, setPageUrl] = useState('')
  const [dismissed, setDismissed] = useState(false)

  useEffect(() => {
    // 启动后静默检查一次。没填更新源时对照公开版本；网络失败不打扰。
    let alive = true
    const timer = setTimeout(() => {
      api.checkUpdate()
        .then((res) => {
          if (alive && res.ok && res.update_available && res.latest) {
            setLatest(res.latest)
            setPageUrl(res.page_url || '')
          }
        })
        .catch(() => {})
    }, 2500)
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [])

  if (!latest || dismissed) return null
  return (
    <div className="flex items-center gap-2 border-b border-amber-300/40 bg-amber-50 px-4 py-1.5 text-[12px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
      <Download size={13} />
      <span>发现新版本 {latest}</span>
      <button
        className="font-medium underline underline-offset-2"
        onClick={() => {
          if (pageUrl) api.openWebPage(pageUrl)
          else navigate('/settings')
        }}
      >
        {pageUrl ? '查看新版本' : '去更新'}
      </button>
      <button className="ml-auto rounded p-0.5 hover:bg-black/5" aria-label="关闭" onClick={() => setDismissed(true)}>
        <X size={13} />
      </button>
    </div>
  )
}

function Shell() {
  return (
    <div className="relative h-full overflow-hidden">
      <Backdrop />
      <div className="relative z-10 flex h-full">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <UpdateBanner />
          <TopBar />
          <div className="relative flex min-h-0 flex-1">
            <main className="min-w-0 flex-1 overflow-hidden">
              <KeepAliveRoutes />
            </main>
            <ContextPanel />
          </div>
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
        navigate('/chat')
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
