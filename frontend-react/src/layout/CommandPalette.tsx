import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CornerDownLeft, MessageSquarePlus, Search } from 'lucide-react'
import { NAV } from '../lib/nav'
import { cn } from '../lib/utils'
import { useAppStore } from '../store/app'

export function CommandPalette() {
  const open = useAppStore((s) => s.paletteOpen)
  const setOpen = useAppStore((s) => s.setPaletteOpen)
  const requestNewChat = useAppStore((s) => s.requestNewChat)
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)

  useEffect(() => {
    if (open) {
      setQuery('')
      setIndex(0)
    }
  }, [open])

  const items = useMemo(() => {
    const q = query.trim().toLowerCase()
    const base = [
      { key: 'new', label: '新对话', desc: '开始一次新的排障对话', icon: MessageSquarePlus, to: '/chat' },
      ...NAV.filter((item) => item.primary).map((item) => ({ key: item.to, label: item.label, desc: item.desc, icon: item.icon, to: item.to })),
    ]
    if (!q) return base
    return base.filter((item) => `${item.label} ${item.desc}`.toLowerCase().includes(q))
  }, [query])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
      if (event.key === 'ArrowDown') {
        event.preventDefault()
        setIndex((i) => Math.min(items.length - 1, i + 1))
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault()
        setIndex((i) => Math.max(0, i - 1))
      }
      if (event.key === 'Enter') {
        event.preventDefault()
        const item = items[index]
        if (item) {
          if (item.key === 'new') requestNewChat()
          navigate(item.to)
          setOpen(false)
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, items, index, navigate, requestNewChat, setOpen])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-[100] flex items-start justify-center bg-black/35 px-4 pt-[14vh] backdrop-blur-sm fade-in" onClick={() => setOpen(false)}>
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-card shadow-lift"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Search size={16} className="text-muted" />
          <input
            autoFocus
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setIndex(0)
            }}
            placeholder="搜索页面或能力…"
            className="h-12 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-muted/60"
          />
          <span className="rounded border border-line px-1.5 py-0.5 text-[10px] text-muted">Esc</span>
        </div>
        <div className="max-h-[52vh] overflow-y-auto p-2">
          {items.map((item, i) => {
            const Icon = item.icon
            return (
              <button
                key={item.key}
                onMouseEnter={() => setIndex(i)}
                onClick={() => {
                  if (item.key === 'new') requestNewChat()
                  navigate(item.to)
                  setOpen(false)
                }}
                className={cn(
                  'flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors',
                  i === index ? 'bg-accent-soft text-accent' : 'text-ink hover:bg-line/40',
                )}
              >
                <Icon size={16} className={i === index ? 'text-accent' : 'text-muted'} />
                <span className="min-w-0 flex-1">
                  <span className="block text-xs font-medium">{item.label}</span>
                  <span className="block truncate text-[11px] text-muted">{item.desc}</span>
                </span>
                {i === index ? <CornerDownLeft size={13} className="text-accent" /> : null}
              </button>
            )
          })}
          {!items.length ? <p className="px-3 py-8 text-center text-xs text-muted">没有匹配的页面</p> : null}
        </div>
      </div>
    </div>
  )
}
