import { useEffect, type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { X } from 'lucide-react'
import { cn } from '../lib/utils'

// ---------------------------------------------------------------- Button
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'soft'
type Size = 'sm' | 'md' | 'lg'

const VARIANTS: Record<Variant, string> = {
  primary:
    'bg-accent text-white shadow-[0_8px_20px_-10px_rgb(var(--accent))] hover:bg-accent-strong active:translate-y-px',
  secondary:
    'border border-line bg-card text-ink hover:border-accent/50 hover:text-accent active:translate-y-px',
  ghost: 'text-muted hover:bg-line/50 hover:text-ink active:translate-y-px',
  danger: 'bg-bad text-white hover:brightness-105 active:translate-y-px',
  soft: 'bg-accent-soft text-accent hover:bg-accent/15 active:translate-y-px',
}

const SIZES: Record<Size, string> = {
  sm: 'h-8 px-3 text-xs gap-1.5 rounded-lg',
  md: 'h-9 px-4 text-[13px] gap-2 rounded-lg',
  lg: 'h-11 px-5 text-sm gap-2 rounded-xl',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size }) {
  return (
    <button
      className={cn(
        // whitespace-nowrap：标题旁的按钮在窄窗口里不能被压成「测/试/连/接」竖排
        'inline-flex select-none items-center justify-center whitespace-nowrap font-medium transition-all disabled:pointer-events-none disabled:opacity-50',
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  )
}

export function IconButton({
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={cn(
        'inline-grid h-9 w-9 place-items-center rounded-lg text-muted transition-colors hover:bg-line/60 hover:text-ink',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  )
}

// ---------------------------------------------------------------- Card
export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn('rounded-2xl border border-line bg-card shadow-soft', className)} {...rest}>
      {children}
    </div>
  )
}

export function SectionHead({
  title,
  desc,
  extra,
}: {
  title: string
  desc?: string
  extra?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 sm:flex-nowrap">
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold tracking-tight text-ink">{title}</h2>
        {desc ? <p className="mt-1 text-xs leading-relaxed text-muted">{desc}</p> : null}
      </div>
      {/* extra 里通常是按钮组：必须 shrink-0，否则描述文字一长就把按钮压成竖排 */}
      {extra ? <div className="shrink-0">{extra}</div> : null}
    </div>
  )
}

// ---------------------------------------------------------------- Chip
type Tone = 'ok' | 'warn' | 'bad' | 'muted' | 'accent'

const TONES: Record<Tone, string> = {
  ok: 'bg-ok/10 text-ok',
  warn: 'bg-warn/10 text-warn',
  bad: 'bg-bad/10 text-bad',
  muted: 'bg-line/60 text-muted',
  accent: 'bg-accent-soft text-accent',
}

export function Chip({ tone = 'muted', children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cn('inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-[11px] font-medium', TONES[tone], className)}>
      {children}
    </span>
  )
}

export function RiskChip({ risk }: { risk?: string }) {
  const tone: Tone = risk === 'high' ? 'bad' : risk === 'medium' ? 'warn' : 'ok'
  const label = risk === 'high' ? '高风险' : risk === 'medium' ? '中风险' : '低风险'
  return <Chip tone={tone}>{label}</Chip>
}

// ---------------------------------------------------------------- Fields
export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
      {hint ? <span className="text-[11px] leading-relaxed text-muted/80">{hint}</span> : null}
    </label>
  )
}

const FIELD_CLASS =
  'w-full rounded-lg border border-line bg-bg px-3 text-[13px] text-ink outline-none transition-colors placeholder:text-muted/60 focus:border-accent/70 focus:ring-2 focus:ring-accent/15'

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(FIELD_CLASS, 'h-9', className)} {...rest} />
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(FIELD_CLASS, 'py-2 leading-relaxed', className)} {...rest} />
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(FIELD_CLASS, 'h-9', className)} {...rest}>
      {children}
    </select>
  )
}

// ---------------------------------------------------------------- Feedback
export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        'inline-block h-4 w-4 animate-spin rounded-full border-2 border-line border-t-accent',
        className,
      )}
    />
  )
}

export function Empty({ title, desc, action }: { title: string; desc?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-line px-6 py-10 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      {desc ? <p className="max-w-md text-xs leading-relaxed text-muted">{desc}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  )
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-lg border border-bad/30 bg-bad/5 px-3 py-2 text-xs leading-relaxed text-bad">
      {children}
    </div>
  )
}

export function Notice({ tone = 'ok', children }: { tone?: 'ok' | 'bad'; children: ReactNode }) {
  return (
    <div
      className={cn(
        'rounded-lg px-3 py-2 text-xs leading-relaxed',
        tone === 'ok' ? 'bg-ok/10 text-ok' : 'bg-bad/10 text-bad',
      )}
    >
      {children}
    </div>
  )
}

// ---------------------------------------------------------------- Modal
export function Modal({
  open,
  title,
  desc,
  onClose,
  children,
  footer,
  width = 'max-w-lg',
}: {
  open: boolean
  title: string
  desc?: string
  onClose: () => void
  children?: ReactNode
  footer?: ReactNode
  width?: string
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null
  return (
    <div className="fixed inset-0 z-[90] grid place-items-center bg-black/40 p-6 backdrop-blur-[2px] fade-in">
      <div className={cn('w-full overflow-hidden rounded-2xl border border-line bg-card shadow-lift', width)}>
        <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div>
            <h3 className="text-sm font-semibold text-ink">{title}</h3>
            {desc ? <p className="mt-1 text-xs leading-relaxed text-muted">{desc}</p> : null}
          </div>
          <IconButton aria-label="关闭" onClick={onClose}>
            <X size={16} />
          </IconButton>
        </div>
        <div className="max-h-[70vh] overflow-y-auto px-5 py-4">{children}</div>
        {footer ? <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div> : null}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- Tabs
export function Tabs<T extends string>({
  value,
  items,
  onChange,
}: {
  value: T
  items: { value: T; label: string; hint?: string }[]
  onChange: (value: T) => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-1 rounded-xl bg-line/40 p-1">
      {items.map((item) => (
        <button
          key={item.value}
          onClick={() => onChange(item.value)}
          className={cn(
            'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-all',
            value === item.value
              ? 'bg-card text-ink shadow-soft'
              : 'text-muted hover:text-ink',
          )}
        >
          {item.label}
          {item.hint ? <span className="text-[10px] text-muted/70">{item.hint}</span> : null}
        </button>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- Stat
export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: string }) {
  return (
    <div className="rounded-xl border border-line bg-bg/60 px-3 py-2.5">
      <div className={cn('text-lg font-semibold leading-tight text-ink', tone)}>{value}</div>
      <div className="mt-0.5 text-[11px] text-muted">{label}</div>
    </div>
  )
}

// ---------------------------------------------------------------- Toggle
export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label?: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative h-5 w-9 shrink-0 rounded-full transition-colors',
        checked ? 'bg-accent' : 'bg-line',
      )}
    >
      <span
        className={cn(
          'absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all',
          checked ? 'left-[18px]' : 'left-0.5',
        )}
      />
    </button>
  )
}
