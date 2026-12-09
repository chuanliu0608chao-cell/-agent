import { useEffect, useState, type CSSProperties } from 'react'
import { useLocation } from 'react-router-dom'
import {
  Command,
  Menu,
  Minus,
  Moon,
  PanelRight,
  PanelRightClose,
  Sparkles,
  Square,
  Sun,
  X,
} from 'lucide-react'
import * as api from '../lib/api'
import { pageMeta } from '../lib/nav'
import { cn, useBridgeReady } from '../lib/utils'
import { useAppStore } from '../store/app'
import { Chip, IconButton } from '../components/ui'

const DRAG: CSSProperties = { WebkitAppRegion: 'drag' } as CSSProperties
const NO_DRAG: CSSProperties = { WebkitAppRegion: 'no-drag' } as CSSProperties

export function TopBar() {
  const location = useLocation()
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

  const modelLabel = ai?.ok
    ? `${ai.mode === 'cloud' ? '云端' : '本地'} · ${ai.model || '未配置模型'}`
    : 'AI 未就绪'

  return (
    <header
      style={isElectron ? DRAG : undefined}
      className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-panel/70 px-4 backdrop-blur-xl sm:px-5"
    >
      <IconButton
        className="lg:hidden"
        style={isElectron ? NO_DRAG : undefined}
        aria-label="打开导航"
        onClick={() => setSidebarOpen(true)}
      >
        <Menu size={18} />
      </IconButton>

      <div className="min-w-0 flex-1">
        <h1 className="truncate text-[15px] font-semibold tracking-tight text-ink">{meta.title}</h1>
        <p className="truncate text-[11px] text-muted">{meta.desc}</p>
      </div>

      <div style={isElectron ? NO_DRAG : undefined} className="flex items-center gap-2">
        <div className="hidden items-center gap-2 sm:flex">
          <Chip tone={ai?.ok ? (ai.mode === 'cloud' && !ai.has_key ? 'warn' : 'accent') : 'bad'}>
            <Sparkles size={11} />
            {modelLabel}
          </Chip>
        </div>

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

      {isElectron ? (
        <div style={NO_DRAG} className="flex items-center gap-0.5 pl-1">
          <IconButton aria-label="最小化" onClick={() => window.desktop?.minimize()} className="h-8 w-8 rounded-md hover:bg-line/60">
            <Minus size={16} />
          </IconButton>
          <IconButton aria-label="最大化" onClick={() => window.desktop?.toggleMaximize()} className="h-8 w-8 rounded-md hover:bg-line/60">
            <Square size={13} />
          </IconButton>
          <IconButton
            aria-label="关闭"
            onClick={() => window.desktop?.close()}
            className="h-8 w-8 rounded-md hover:bg-bad hover:text-white"
          >
            <X size={16} />
          </IconButton>
        </div>
      ) : null}
    </header>
  )
}
