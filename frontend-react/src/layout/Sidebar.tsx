import { useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  ChevronRight,
  MessageSquarePlus,
  Moon,
  Printer,
  Sparkles,
  Sun,
  Trash2,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { NAV } from '../lib/nav'
import { cn, useBridgeReady } from '../lib/utils'
import { useAppStore } from '../store/app'
import { IconButton } from '../components/ui'

export function Sidebar() {
  const navigate = useNavigate()
  const location = useLocation()
  const ready = useBridgeReady()
  const theme = useAppStore((s) => s.theme)
  const toggleTheme = useAppStore((s) => s.toggleTheme)
  const sessions = useAppStore((s) => s.sessions)
  const removeSession = useAppStore((s) => s.removeSession)
  const requestNewChat = useAppStore((s) => s.requestNewChat)
  const sidebarOpen = useAppStore((s) => s.sidebarOpen)
  const setSidebarOpen = useAppStore((s) => s.setSidebarOpen)
  const [today] = useState(() => new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }))
  const dragRef = useRef<HTMLDivElement>(null)

  // 无边框窗口：侧栏顶部（logo 区）也可拖窗口；按钮区域必须阻断冒泡。
  useEffect(() => {
    const el = dragRef.current
    if (!el) return
    const stopOnInteractive = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null
      if (target?.closest('button, a, input, select, textarea, [data-nodrag]')) {
        event.stopPropagation()
      }
    }
    el.addEventListener('mousedown', stopOnInteractive)
    return () => el.removeEventListener('mousedown', stopOnInteractive)
  }, [])

  const core = useMemo(() => NAV.filter((item) => item.group === 'core' && item.to !== '/settings'), [])
  const settings = useMemo(() => NAV.find((item) => item.to === '/settings'), [])

  useEffect(() => {
    setSidebarOpen(false)
  }, [location.pathname, setSidebarOpen])

  function newChat() {
    if (location.pathname !== '/chat') navigate('/chat')
    requestNewChat()
  }

  return (
    <>
      {sidebarOpen ? (
        <button
          aria-label="关闭导航"
          className="fixed inset-0 z-30 bg-black/30 backdrop-blur-sm"
          onClick={() => setSidebarOpen(false)}
        />
      ) : null}

      <aside
        className={cn(
          'glass fixed inset-y-0 left-0 z-40 flex w-[236px] shrink-0 flex-col border-r border-line transition-transform',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div ref={dragRef} className="pywebview-drag-region flex items-center gap-3 px-4 pb-3 pt-4">
          <div className="grid h-10 w-10 place-items-center rounded-2xl bg-gradient-to-br from-accent via-accent to-accent-2 text-white shadow-[0_12px_26px_-10px_rgb(var(--accent))]">
            <Printer size={20} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[13px] font-semibold tracking-tight text-ink">Printer Agent</div>
            <div className="mt-0.5 flex items-center gap-1 text-[11px] text-muted">
              <Sparkles size={11} className="text-accent" />
              桌面运维智能体
            </div>
          </div>
          <IconButton onClick={() => setSidebarOpen(false)}>
            <ChevronRight size={16} />
          </IconButton>
        </div>

        <div className="px-3">
          <button
            onClick={newChat}
            className="group flex h-10 w-full items-center gap-2 rounded-xl border border-line bg-card px-3 text-[13px] font-medium text-ink shadow-soft transition-all hover:border-accent/40 hover:text-accent"
          >
            <MessageSquarePlus size={16} className="text-accent" />
            新对话
            <span className="ml-auto rounded-md border border-line px-1.5 py-0.5 text-[10px] text-muted">Ctrl N</span>
          </button>
        </div>

        <nav className="mt-4 flex-1 overflow-y-auto px-3 pb-3">
          <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted/70">工作区</div>
          <div className="space-y-0.5">
            {core.map((item) => (
              <SideLink key={item.to} item={item} />
            ))}
          </div>

          {sessions.length ? (
            <>
              <div className="mt-5 flex items-center justify-between px-2 pb-1">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-muted/70">最近对话</span>
                <span className="text-[10px] text-muted/60">{today}</span>
              </div>
              <div className="space-y-0.5">
                {sessions.slice(0, 8).map((session) => (
                  <div key={session.id} className="group flex items-center gap-1 rounded-lg px-2 hover:bg-line/40">
                    <button
                      className="min-w-0 flex-1 truncate py-2 text-left text-xs text-muted group-hover:text-ink"
                      onClick={() => navigate('/chat', { state: { sessionId: session.id } })}
                      title={session.title}
                    >
                      {session.title}
                    </button>
                    <button
                      aria-label="删除"
                      className="hidden shrink-0 rounded p-1 text-muted hover:text-bad group-hover:block"
                      onClick={() => removeSession(session.id)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </nav>

        {settings ? (
          <div className="px-3 pb-1">
            <SideLink item={settings} />
          </div>
        ) : null}

        <div className="flex items-center gap-2 border-t border-line px-4 py-3">
          <span className={cn('grid h-7 w-7 place-items-center rounded-lg', ready ? 'bg-ok/10 text-ok' : 'bg-bad/10 text-bad')}>
            {ready ? <Wifi size={14} /> : <WifiOff size={14} />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[11px] font-medium text-ink">{ready ? '后端已连接' : '后端未连接'}</div>
            <div className="text-[10px] text-muted">本机运行 · 文件不上传</div>
          </div>
          <IconButton aria-label="切换主题" onClick={toggleTheme}>
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
          </IconButton>
        </div>
      </aside>
    </>
  )
}

function SideLink({ item }: { item: (typeof NAV)[number] }) {
  const Icon = item.icon
  return (
    <NavLink
      to={item.to}
      end={item.to === '/'}
      className={({ isActive }) =>
        cn(
          'group flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[12.5px] transition-colors',
          isActive ? 'bg-accent-soft font-medium text-accent' : 'text-muted hover:bg-line/40 hover:text-ink',
        )
      }
    >
      {({ isActive }) => (
        <>
          <Icon size={16} className={isActive ? item.accent : 'text-muted/80 group-hover:text-ink'} />
          <span className="truncate">{item.label}</span>
        </>
      )}
    </NavLink>
  )
}
