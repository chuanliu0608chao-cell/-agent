import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { MessageSquarePlus, Moon, Settings2, Sparkles, Sun } from 'lucide-react'
import * as api from '../lib/api'
import { pageMeta } from '../lib/nav'
import { cn } from '../lib/utils'
import { useAppStore } from '../store/app'

/**
 * 灵动岛：悬浮在顶部中央的胶囊。
 * 收起时显示当前页面 / 智能体状态；点开展示模型与快捷操作。
 */
export function DynamicIsland() {
  const location = useLocation()
  const navigate = useNavigate()
  const meta = pageMeta(location.pathname)
  const theme = useAppStore((s) => s.theme)
  const toggleTheme = useAppStore((s) => s.toggleTheme)
  const requestNewChat = useAppStore((s) => s.requestNewChat)
  const [status, setStatus] = useState<api.AgentStatusResult | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let alive = true
    const tick = () => {
      api
        .agentStatus()
        .then((res) => alive && setStatus(res))
        .catch(() => {})
    }
    tick()
    const timer = setInterval(tick, 6000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])

  const running = Boolean(status?.running)
  const model = status?.ok
    ? `${status.mode === 'cloud' ? '云端' : '本地'}${status.model ? ' · ' + status.model : ''}`
    : 'AI 未就绪'
  const tools = status?.tools || 0

  function newChat() {
    requestNewChat()
    navigate('/chat')
    setOpen(false)
  }

  return (
    <div className="pointer-events-none fixed left-1/2 top-2 z-50 hidden -translate-x-1/2 md:block">
      <motion.div
        layout
        transition={{ type: 'spring', stiffness: 380, damping: 32 }}
        onClick={() => setOpen((v) => !v)}
        className="island-shadow pointer-events-auto cursor-pointer overflow-hidden rounded-[20px] border border-line/70 bg-panel/85 backdrop-blur-xl"
      >
        <motion.div layout className="flex items-center gap-2 px-3.5 py-1.5">
          <span
            className={cn(
              'h-2 w-2 rounded-full',
              running ? 'animate-pulse bg-accent' : status?.ok ? 'bg-ok' : 'bg-bad',
            )}
          />
          <span className="max-w-[180px] truncate text-[12px] font-medium text-ink">
            {running ? '智能体工作中' : meta.title}
          </span>
          <Sparkles size={12} className="text-accent" />
        </motion.div>

        <AnimatePresence initial={false}>
          {open ? (
            <motion.div
              key="body"
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.2 }}
              className="border-t border-line/60 px-3.5 pb-2.5 pt-2"
            >
              <div className="text-[11px] text-muted">
                {model}
                {tools ? ` · ${tools} 个工具在线` : ''}
              </div>
              <div className="mt-2 flex items-center gap-1.5">
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    newChat()
                  }}
                  className="flex items-center gap-1 rounded-lg bg-accent-soft px-2 py-1 text-[11px] font-medium text-accent transition-colors hover:bg-accent/15"
                >
                  <MessageSquarePlus size={12} /> 新对话
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    navigate('/settings')
                    setOpen(false)
                  }}
                  className="flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] text-muted transition-colors hover:bg-line/50 hover:text-ink"
                >
                  <Settings2 size={12} /> 设置
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    toggleTheme()
                  }}
                  className="ml-auto grid h-6 w-6 place-items-center rounded-lg text-muted transition-colors hover:bg-line/50 hover:text-ink"
                  aria-label="切换主题"
                >
                  {theme === 'dark' ? <Sun size={12} /> : <Moon size={12} />}
                </button>
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>
      </motion.div>
    </div>
  )
}
