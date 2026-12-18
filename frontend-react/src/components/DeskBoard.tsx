import type { ReactNode, Ref, RefObject } from 'react'
import { Check } from 'lucide-react'
import { DESK_GROUPS, type DeskItem } from '../deskCatalog'
import { cn } from '../lib/utils'
import { Button } from './ui'

/**
 * 本机单机的诊断台：左侧勾选问题，右侧看结果。
 * 交互按芒果盘的顺序：先选项目，再开始；扫描不改系统，清理另一步确认。
 */
export function DeskBoard({
  selectedId,
  onSelect,
  busy,
  thinking,
  hasResult,
  scrollerRef,
  onRun,
  onStop,
  children,
}: {
  selectedId: string
  onSelect: (id: string) => void
  busy: boolean
  thinking: string
  hasResult: boolean
  scrollerRef: RefObject<HTMLDivElement | null>
  onRun: (prompt: string) => void
  onStop: () => void
  children: ReactNode
}) {
  const selected = DESK_GROUPS.flatMap((group) => group.items).find((item) => item.id === selectedId) || DESK_GROUPS[0].items[0]

  return (
    <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
      <aside className="max-h-[46%] shrink-0 overflow-y-auto border-b border-line bg-panel lg:max-h-none lg:w-[340px] lg:border-b-0 lg:border-r">
        <div className="px-4 pb-2 pt-4">
          <div className="text-[13px] font-semibold text-ink">选择要诊断的问题</div>
          <p className="mt-1 text-[11px] leading-relaxed text-muted">先勾选一项，再开始。诊断只读取本机，不改系统。</p>
        </div>
        {DESK_GROUPS.map((group) => (
          <section key={group.id} className="px-3 pb-3">
            <div className="px-2 pb-1.5 pt-2 text-[11px] font-medium text-muted">{group.title}</div>
            <div className="space-y-1">
              {group.items.map((item) => (
                <ProblemRow key={item.id} item={item} active={item.id === selected.id} disabled={busy} onSelect={onSelect} />
              ))}
            </div>
          </section>
        ))}
      </aside>

      <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-bg">
        <div className="border-b border-line px-5 py-4">
          <div className="text-[15px] font-semibold text-ink">{selected.label}</div>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">{selected.hint}</p>
        </div>
        <div ref={scrollerRef as Ref<HTMLDivElement>} className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {hasResult || busy ? (
            <div className="space-y-4">
              {children}
              {busy ? (
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span className="flex items-center gap-1">
                    <span className="thinking-dot" />
                    <span className="thinking-dot" />
                    <span className="thinking-dot" />
                  </span>
                  {thinking || '正在诊断…'}
                </div>
              ) : null}
            </div>
          ) : (
            <div className="grid h-full place-items-center">
              <div className="max-w-sm text-center">
                <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-line bg-card text-[13px] font-semibold text-accent">
                  1
                </div>
                <div className="mt-4 text-sm font-medium text-ink">选好问题后点「开始诊断」</div>
                <p className="mt-1 text-[12px] leading-relaxed text-muted">结果会出现在这里。需要删临时文件时，先看占用，再点「开始清理」。</p>
              </div>
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 border-t border-line bg-panel px-4 py-3">
          <span className="mr-auto text-[11px] text-muted">已选 1 项 · {selected.label}</span>
          {busy ? (
            <Button variant="secondary" size="sm" onClick={onStop}>
              停止
            </Button>
          ) : null}
          {selected.next && hasResult && !busy ? (
            <Button variant="secondary" size="sm" onClick={() => onRun(selected.next?.prompt || '')}>
              {selected.next.label}
            </Button>
          ) : null}
          <Button variant="primary" size="sm" disabled={busy} onClick={() => onRun(selected.prompt)}>
            开始诊断
          </Button>
        </div>
      </section>
    </div>
  )
}

function ProblemRow({
  item,
  active,
  disabled,
  onSelect,
}: {
  item: DeskItem
  active: boolean
  disabled: boolean
  onSelect: (id: string) => void
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onSelect(item.id)}
      className={cn(
        'flex w-full items-start gap-2.5 rounded-xl border px-2.5 py-2 text-left transition-colors',
        active ? 'border-accent/50 bg-accent-soft' : 'border-transparent hover:bg-card',
        disabled && 'opacity-60',
      )}
    >
      <span
        className={cn(
          'mt-0.5 grid h-[18px] w-[18px] shrink-0 place-items-center rounded-full border',
          active ? 'border-accent bg-accent text-white' : 'border-line bg-card',
        )}
      >
        {active ? <Check size={11} strokeWidth={3} /> : null}
      </span>
      <span className="min-w-0">
        <span className="block text-[13px] font-medium text-ink">{item.label}</span>
        <span className="mt-0.5 block text-[11px] leading-relaxed text-muted">{item.hint}</span>
      </span>
    </button>
  )
}
