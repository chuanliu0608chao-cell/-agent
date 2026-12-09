import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Disc3,
  Gauge,
  HardDrive,
  MemoryStick,
  Printer,
  RefreshCw,
  Server,
  Stethoscope,
  Wifi,
  X,
} from 'lucide-react'
import * as api from '../lib/api'
import { cn, msg, useBridgeReady } from '../lib/utils'
import { useAppStore } from '../store/app'
import { Button, Chip, IconButton, Spinner } from '../components/ui'

type Tab = 'overview' | 'printers' | 'quick'

export function ContextPanel() {
  const navigate = useNavigate()
  const open = useAppStore((s) => s.contextOpen)
  const setOpen = useAppStore((s) => s.setContextOpen)
  const [tab, setTab] = useState<Tab>('overview')
  const [overview, setOverview] = useState<api.MachineOverview | null>(null)
  const [metrics, setMetrics] = useState<api.MachineMetrics | null>(null)
  const [printers, setPrinters] = useState<api.PrinterItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const ready = useBridgeReady()

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    setError('')
    try {
      const [ov, mt, pr] = await Promise.all([
        api.machineOverview(!silent),
        api.machineMetrics(),
        api.studioPrinters(),
      ])
      if (ov?.ok) setOverview(ov)
      if (mt?.ok) setMetrics(mt)
      if (pr?.ok) setPrinters(pr.items || [])
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!open || !ready) return
    load()
    const timer = setInterval(() => load(true), 25000)
    return () => clearInterval(timer)
  }, [open, ready, load])

  async function testPage(name: string) {
    setToast('')
    try {
      const res = await api.studioTestPage(name)
      setToast(res.ok ? `已发送测试页到「${name}」` : res.error || '测试页发送失败')
    } catch (err) {
      setToast(msg(err))
    }
    setTimeout(() => setToast(''), 3200)
  }

  if (!open) return null

  const hw = overview?.hardware
  const cpu = hw?.cpu?.[0]
  const memory = metrics?.memory
  const spooler = metrics?.print?.spooler
  const volumes = metrics?.volumes || []
  const net = overview?.network
  const allAdapters = net?.adapters || []
  const hasRealIp = (item: api.MachineAdapter) =>
    (item.ipv4 || []).some((ip) => Boolean(ip) && !ip.startsWith('169.254'))
  const adapterScore = (item: api.MachineAdapter) => {
    let score = 0
    if ((item.gateway || []).length) score += 100
    if (!item.virtual) score += 50
    if (hasRealIp(item)) score += 30
    if (/up/i.test(item.status || '')) score += 10
    return score
  }
  const netAdapters = [...allAdapters].sort((a, b) => adapterScore(b) - adapterScore(a))
  const primaryAdapter = netAdapters[0]
  const otherAdapters = netAdapters
    .slice(1)
    .filter((item) => /up/i.test(item.status || '') || item.virtual || hasRealIp(item))
    .slice(0, 3)

  return (
    <>
      <div
        className="absolute inset-0 z-20 bg-slate-950/30 backdrop-blur-[1px] lg:hidden"
        onClick={() => setOpen(false)}
      />
      <aside className="absolute inset-y-0 right-0 z-30 flex w-[332px] max-w-[88vw] shrink-0 flex-col border-l border-line bg-panel shadow-2xl xl:static xl:z-auto xl:w-[340px] xl:bg-panel/60 xl:shadow-none">
      <div className="flex h-12 items-center gap-2 border-b border-line px-4">
        <Gauge size={15} className="text-accent" />
        <span className="flex-1 text-xs font-semibold text-ink">运行环境</span>
        <IconButton aria-label="刷新" onClick={() => load()} className="h-7 w-7">
          <RefreshCw size={14} className={cn(loading && 'animate-spin')} />
        </IconButton>
        <IconButton aria-label="收起" onClick={() => setOpen(false)} className="h-7 w-7">
          <X size={14} />
        </IconButton>
      </div>

      <div className="flex items-center gap-1 border-b border-line px-2 py-2">
        {(
          [
            ['overview', '概览'],
            ['printers', `打印机 ${printers.length || ''}`],
            ['quick', '快捷'],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cn(
              'rounded-lg px-2.5 py-1.5 text-[11px] font-medium transition-colors',
              tab === key ? 'bg-accent-soft text-accent' : 'text-muted hover:text-ink',
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-3">
        {error ? <p className="rounded-lg bg-bad/10 px-3 py-2 text-[11px] text-bad">{error}</p> : null}
        {toast ? <p className="rounded-lg bg-accent-soft px-3 py-2 text-[11px] text-accent">{toast}</p> : null}

        {tab === 'overview' ? (
          <>
            <div className="rounded-xl border border-line bg-card p-3">
              <div className="mb-2 flex items-center gap-2">
                <Server size={13} className="text-accent" />
                <span className="text-xs font-semibold text-ink">{hw?.computer?.hostname || '本机'}</span>
                <Chip tone={spooler?.status === 'Running' ? 'ok' : 'warn'} className="ml-auto">
                  Spooler {spooler?.status || '未知'}
                </Chip>
              </div>
              <p className="text-[11px] leading-relaxed text-muted">
                {hw?.os?.caption || 'Windows'} {hw?.os?.arch ? `· ${hw.os.arch}` : ''}
              </p>
              {cpu ? (
                <p className="mt-1 truncate text-[11px] text-muted" title={cpu.name}>
                  {cpu.name} · {cpu.cores} 核
                </p>
              ) : null}
            </div>

            <Meter
              icon={<MemoryStick size={13} className="text-violet-500" />}
              label="内存"
              value={memory ? `${memory.percent}%` : '—'}
              percent={memory?.percent}
              hint={memory ? `${((memory.total - memory.free) / 1024 ** 3).toFixed(1)} / ${(memory.total / 1024 ** 3).toFixed(1)} GB` : undefined}
            />
            <Meter
              icon={<Gauge size={13} className="text-sky-500" />}
              label="CPU 负载"
              value={metrics?.cpu_load != null ? `${metrics.cpu_load}%` : '—'}
              percent={metrics?.cpu_load ?? undefined}
            />

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink">
                <HardDrive size={13} className="text-amber-500" />
                磁盘
              </div>
              <div className="space-y-2">
                {volumes.length ? (
                  volumes.slice(0, 4).map((vol) => (
                    <div key={vol.drive}>
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-medium text-ink">{vol.drive}</span>
                        <span className="text-muted">剩 {100 - vol.percent}%</span>
                      </div>
                      <div className="mt-1 flex h-1.5 overflow-hidden rounded-full bg-white ring-1 ring-line/60">
                        <div
                          className={cn(
                            'h-full rounded-full',
                            vol.percent >= 85 ? 'bg-bad' : vol.percent >= 70 ? 'bg-warn' : 'bg-ok',
                          )}
                          style={{ width: `${Math.max(4, 100 - vol.percent)}%` }}
                        />
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="text-[11px] text-muted">读取中…</p>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink">
                <Wifi size={13} className="text-sky-500" />
                网络
                <span className="ml-auto text-[10px] font-normal text-muted">
                  {net?.counts?.up ?? 0}/{net?.counts?.total ?? 0} 在线
                </span>
              </div>
              {primaryAdapter ? (
                <div className="rounded-lg border border-line/70 bg-bg/40 p-2.5">
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-[11px] font-semibold text-ink" title={primaryAdapter.description}>
                      {primaryAdapter.name}
                    </span>
                    {primaryAdapter.virtual ? <Chip tone="muted">虚拟</Chip> : null}
                    <Chip tone={/up/i.test(primaryAdapter.status) ? 'ok' : 'muted'}>{primaryAdapter.status || '未知'}</Chip>
                  </div>
                  <p className="mt-1 truncate text-[11px] text-muted" title={primaryAdapter.description}>
                    {primaryAdapter.description}
                  </p>
                  <div className="mt-1.5 space-y-0.5 text-[11px] text-muted">
                    <p className="truncate">IP {primaryAdapter.ipv4?.join(', ') || '—'}</p>
                    <p className="truncate">网关 {primaryAdapter.gateway?.join(', ') || '—'}</p>
                    <p className="truncate">DNS {primaryAdapter.dns?.join(', ') || '—'}</p>
                    <p className="truncate">DHCP {primaryAdapter.dhcp ? '开' : '关'} · {primaryAdapter.speed || '—'}</p>
                  </div>
                </div>
              ) : (
                <p className="rounded-lg border border-dashed border-line px-2.5 py-3 text-center text-[11px] text-muted">
                  未检测到已连接的网络适配器
                </p>
              )}
              {otherAdapters.length ? (
                <div className="mt-2 space-y-1">
                  {otherAdapters.map((adapter) => (
                    <div key={adapter.name} className="flex items-center gap-1.5 text-[10px] text-muted/90">
                      <span className="min-w-0 flex-1 truncate" title={adapter.description}>{adapter.name}</span>
                      {adapter.virtual ? <span className="shrink-0 rounded bg-line/60 px-1">虚拟</span> : null}
                      <span className="max-w-[110px] shrink-0 truncate">{adapter.ipv4?.[0] || adapter.status || '—'}</span>
                    </div>
                  ))}
                </div>
              ) : null}
              {net?.wifi?.ssid ? (
                <p className="mt-1 truncate text-[11px] text-muted">WiFi {net.wifi.ssid}</p>
              ) : null}
              <p className="mt-1.5 text-[11px] text-muted">
                打印队列 {metrics?.print?.job_count ?? 0} 项
              </p>
            </div>
          </>
        ) : null}

        {tab === 'printers' ? (
          printers.length ? (
            <div className="space-y-2">
              {printers.map((printer) => (
                <div key={printer.name} className="rounded-xl border border-line bg-card p-3">
                  <div className="flex items-center gap-2">
                    <Printer size={14} className="text-accent" />
                    <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink" title={printer.name}>
                      {printer.name}
                    </span>
                    {printer.shared ? <Chip tone="ok">共享</Chip> : null}
                  </div>
                  <p className="mt-1 truncate text-[11px] text-muted">{printer.driver || '未知驱动'}</p>
                  <p className="truncate text-[11px] text-muted">{printer.port || '未知端口'}</p>
                  <Button size="sm" variant="ghost" className="mt-1 px-0 text-accent" onClick={() => testPage(printer.name)}>
                    发送测试页 <ArrowRight size={12} />
                  </Button>
                </div>
              ))}
            </div>
          ) : (
            <p className="rounded-xl border border-dashed border-line px-3 py-8 text-center text-[11px] text-muted">
              正在读取本机打印机…
            </p>
          )
        ) : null}

        {tab === 'quick' ? (
          <div className="grid grid-cols-2 gap-2">
            {[
              { label: '快速诊断', icon: Stethoscope, to: '/capabilities/diagnose', color: 'text-violet-500' },
              { label: '智能修复', icon: RefreshCw, to: '/capabilities/repair', color: 'text-rose-500' },
              { label: '打印管理', icon: Printer, to: '/capabilities/print', color: 'text-cyan-500' },
              { label: '驱动库', icon: Disc3, to: '/capabilities/drivers', color: 'text-emerald-500' },
            ].map((item) => {
              const Icon = item.icon
              return (
                <button
                  key={item.to}
                  onClick={() => navigate(item.to)}
                  className="flex flex-col items-start gap-2 rounded-xl border border-line bg-card p-3 text-left transition-colors hover:border-accent/40"
                >
                  <Icon size={16} className={item.color} />
                  <span className="text-[11px] font-medium text-ink">{item.label}</span>
                </button>
              )
            })}
          </div>
        ) : null}
      </div>

      <div className="border-t border-line px-4 py-2 text-[10px] text-muted">
        {loading ? (
          <span className="inline-flex items-center gap-2">
            <Spinner className="h-3 w-3" /> 正在采集本机信息…
          </span>
        ) : (
          `数据来自本机 · ${new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}`
        )}
      </div>
      </aside>
    </>
  )
}

function Meter({
  icon,
  label,
  value,
  percent,
  hint,
}: {
  icon: ReactNode
  label: string
  value: string
  percent?: number
  hint?: string
}) {
  return (
    <div className="rounded-xl border border-line bg-card p-3">
      <div className="flex items-center gap-2">
        {icon}
        <span className="text-xs font-semibold text-ink">{label}</span>
        <span className="ml-auto text-xs font-semibold text-ink">{value}</span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line/60">
        <div
          className={cn(
            'h-full rounded-full transition-all',
            (percent ?? 0) >= 85 ? 'bg-bad' : (percent ?? 0) >= 65 ? 'bg-warn' : 'bg-ok',
          )}
          style={{ width: `${Math.min(100, Math.max(2, percent ?? 0))}%` }}
        />
      </div>
      {hint ? <p className="mt-1 text-[10px] text-muted">{hint}</p> : null}
    </div>
  )
}
