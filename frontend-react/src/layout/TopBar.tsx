import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  Command,
  Menu,
  Minus,
  Moon,
  PanelRight,
  PanelRightClose,
  Printer,
  Sparkles,
  Square,
  Sun,
  X,
} from 'lucide-react'
import * as api from '../lib/api'
import { NAV, pageMeta } from '../lib/nav'
import { cn, useBridgeReady } from '../lib/utils'
import { useAppStore } from '../store/app'
import { Chip, IconButton } from '../components/ui'

const DRAG: CSSProperties = { WebkitAppRegion: 'drag' } as CSSProperties
const NO_DRAG: CSSProperties = { WebkitAppRegion: 'no-drag' } as CSSProperties

/**
 * 顶栏（Antigravity 风格）：
 * 左侧品牌 → 中央图标导航胶囊 → 右侧 AI 状态 / 搜索 / 主题 / 窗口按钮。
 * 整条作为无边框窗口的拖动区，交互元素单独 no-drag。
 */
export function TopBar() {
  const location = useLocation()
  const navigate = useNavigate()
  const meta = pageMeta(location.pathname)
  const contextOpen = useAppStore((s) => s.contextOpen)
  const setContextOpen = useAppStore((s) => s.setContextOpen)
  const setPaletteOpen = useAppStore((s) => s.setPaletteOpen)
  const setSidebarOpen = useAppStore((s) => s.setSidebarOpen)
  const theme = useAppStore((s) => s.theme)
  const toggleTheme = useAppStore((s) => s.toggleTheme)
  const [ai, setAi] = useState<api.AgentStatusResult | null>(null)
  const ready = useBridgeReady()
  const isElectron = typeof window !== 'undefined' && Boolean(window.desktop?.isElectron)
  const isWebview = typeof window !== 'undefined' && Boolean(window.pywebview?.api)
  const isDesktop = isElectron || isWebview
  const headerRef = useRef<HTMLElement>(null)

  useEffect(() => {
    const el = headerRef.current
    if (!el || !isWebview) return
    const stopOnInteractive = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null
      if (target?.closest('button, a, input, select, textarea, [data-nodrag]')) {
        event.stopPropagation()
      }
    }
    el.addEventListener('mousedown', stopOnInteractive)
    return () => el.removeEventListener('mousedown', stopOnInteractive)
  }, [isWebview])

  const handleMinimize = () => {
    if (isElectron) window.desktop?.minimize()
    else if (isWebview) void api.windowMinimize()
  }

  const handleToggleMaximize = () => {
    if (isElectron) window.desktop?.toggleMaximize()
    else if (isWebview) void api.windowToggleMaximize()
  }

  const handleClose = () => {
    if (isElectron) window.desktop?.close()
    else if (isWebview) void api.windowClose()
  }

  useEffect(() => {
    if (!ready) return
    let alive = true
    api
      .agentStatus()
      .then((res) => alive && setAi(res))
      .catch(() => alive && setAi({ ok: false }))
    return () => {
      alive = false
    }
  }, [ready, location.pathname])

  const aiReady = Boolean(ai?.ok && (ai.mode !== 'cloud' || ai.has_key))
  const modelLabel = ai?.ok
    ? `${ai.mode === 'cloud' ? '云端' : '本地'} · ${ai.model || '未配置'}`
    : 'AI 未就绪'

  const isActive = (to: string) =>
    to === '/' ? location.pathname === '/' : location.pathname.startsWith(to)

  return (
    <header
      ref={headerRef}
      style={isElectron ? DRAG : undefined}
      onDoubleClick={(event) => {
        const target = event.target as HTMLElement | null
        if (target?.closest('button, a, input, select, textarea, [data-nodrag]')) return
        handleToggleMaximize()
      }}
      className="pywebview-drag-region flex h-16 shrink-0 items-center gap-3 border-b border-line bg-panel px-4 sm:px-5"
    >
      <IconButton aria-label="打开导航（会话与快捷入口）" onClick={() => setSidebarOpen(true)}>
        <Menu size={18} />
      </IconButton>

      {/* 品牌区 */}
      <button
        onClick={() => navigate('/chat')}
        className="flex min-w-0 shrink-0 items-center gap-2.5 rounded-xl px-1 text-left"
        aria-label="回到对话"
      >
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-ink text-white shadow-sm">
          <Printer size={17} />
        </span>
        <span className="hidden min-w-0 sm:block">
          <span className="block truncate text-[14px] font-semibold leading-tight tracking-tight text-ink">
            打印机排障
          </span>
          <span className="block truncate text-[10.5px] text-muted">桌面运维智能体</span>
        </span>
      </button>

      {/* 中央图标导航胶囊 */}
      <nav
        data-nodrag
        style={isElectron ? NO_DRAG : undefined}
        className="mx-auto hidden items-center gap-0.5 rounded-2xl border border-line bg-bg/70 p-1 md:flex"
      >
        {NAV.filter((item) => item.primary).map((item) => {
          const Icon = item.icon
          const active = isActive(item.to)
          return (
            <NavLink
              key={item.to}
              to={item.to}
              title={item.label}
              className={cn(
                'group relative grid h-9 w-9 place-items-center rounded-xl transition-colors',
                active ? 'bg-panel text-accent shadow-sm' : 'text-muted hover:bg-panel/70 hover:text-ink',
              )}
            >
              <Icon size={17} />
              <span className="pointer-events-none absolute -bottom-9 left-1/2 z-10 -translate-x-1/2 whitespace-nowrap rounded-md bg-ink px-2 py-1 text-[10px] text-white opacity-0 transition-opacity group-hover:opacity-100">
                {item.label}
              </span>
            </NavLink>
          )
        })}
      </nav>

      {/* 右侧操作 */}
      <div style={isElectron ? NO_DRAG : undefined} className="ml-auto flex items-center gap-2 md:ml-0">
        <button
          onClick={() => navigate('/settings')}
          title={modelLabel}
          className="hidden items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-[11px] text-muted transition-colors hover:text-ink sm:flex"
        >
          <span className={cn('h-1.5 w-1.5 rounded-full', aiReady ? 'bg-ok' : 'bg-bad')} />
          {modelLabel}
        </button>

        <button
          onClick={() => setPaletteOpen(true)}
          className="hidden h-8 items-center gap-2 rounded-lg border border-line bg-card px-2.5 text-[11px] text-muted transition-colors hover:border-accent/40 hover:text-ink md:flex"
        >
          <Command size={13} />
          搜索 / 跳转
          <span className="rounded border border-line px-1 py-0.5 text-[10px]">Ctrl K</span>
        </button>

        <IconButton
          aria-label={contextOpen ? '收起侧栏' : '展开侧栏'}
          onClick={() => setContextOpen(!contextOpen)}
          className={cn(contextOpen && 'text-accent')}
        >
          {contextOpen ? <PanelRightClose size={17} /> : <PanelRight size={17} />}
        </IconButton>

        <IconButton aria-label="切换主题" onClick={toggleTheme}>
          {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
        </IconButton>
      </div>

      {isDesktop ? (
        <div style={isElectron ? NO_DRAG : undefined} data-nodrag className="flex items-center gap-0.5 pl-1">
          <IconButton aria-label="最小化" onClick={handleMinimize} className="h-8 w-8 rounded-md hover:bg-line/60">
            <Minus size={16} />
          </IconButton>
          <IconButton aria-label="最大化" onClick={handleToggleMaximize} className="h-8 w-8 rounded-md hover:bg-line/60">
            <Square size={13} />
          </IconButton>
          <IconButton
            aria-label="关闭"
            onClick={handleClose}
            className="h-8 w-8 rounded-md hover:bg-bad hover:text-white"
          >
            <X size={16} />
          </IconButton>
        </div>
      ) : null}

      <span className="sr-only">
        {meta.title} · {meta.desc}
      </span>
    </header>
  )
}