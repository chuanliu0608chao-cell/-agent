import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Disc3,
  Gauge,
  HeartPulse,
  MemoryStick,
  MonitorCheck,
  Printer,
  RefreshCw,
  ScanLine,
  Share2,
  Sparkles,
  Wrench,
} from 'lucide-react'
import * as api from '../lib/api'
import { invalidateAll } from '../lib/bridge'
import { cn, msg } from '../lib/utils'
import { Button, Card, Chip, IconButton, SectionHead, Stat } from '../components/ui'

const QUICK = [
  { to: '/capabilities/diagnose', label: '快速诊断', desc: '八层判定 · 证据链', icon: HeartPulse, tone: 'from-violet-500 to-purple-600' },
  { to: '/capabilities/repair', label: '智能修复', desc: '白名单动作 · 快照回滚', icon: Wrench, tone: 'from-orange-500 to-amber-600' },
  { to: '/capabilities/scan', label: '扫描', desc: 'WIA 设备 · 扫描到文件夹', icon: ScanLine, tone: 'from-sky-500 to-blue-600' },
  { to: '/capabilities/drivers', label: '驱动库', desc: '本地驱动 · 型号推荐', icon: Disc3, tone: 'from-emerald-500 to-green-600' },
]

export function WorkspaceView() {
  const navigate = useNavigate()
  const [printers, setPrinters] = useState<api.PrinterItem[]>([])
  const [overview, setOverview] = useState<api.PrinterOverview | null>(null)
  const [machine, setMachine] = useState<api.MachineOverview | null>(null)
  const [metrics, setMetrics] = useState<api.MachineMetrics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [pr, ov, mc, mt] = await Promise.all([
        api.studioPrinters(),
        api.printerOverview(),
        api.machineOverview(true),
        api.machineMetrics(),
      ])
      if (pr?.ok) setPrinters(pr.items || [])
      if (ov?.ok) setOverview(ov)
      if (mc?.ok) setMachine(mc)
      if (mt?.ok) setMetrics(mt)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function testPage(name: string) {
    setToast('')
    const res = await api.studioTestPage(name).catch(() => null)
    setToast(res?.ok ? `已发送测试页到「${name}」` : res?.error || '测试页发送失败')
    setTimeout(() => setToast(''), 3000)
  }

  const hw = machine?.hardware
  const cpu = hw?.cpu?.[0]
  const memory = metrics?.memory
  const shared = printers.filter((item) => item.shared).length
  const spooler = metrics?.print?.spooler

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-5 px-5 py-6">
        <section className="relative overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-indigo-500 via-violet-600 to-purple-700 p-6 text-white shadow-lift">
          <div className="absolute -right-10 -top-16 h-56 w-56 rounded-full bg-white/10 blur-2xl" />
          <div className="absolute -bottom-24 right-24 h-56 w-56 rounded-full bg-fuchsia-300/20 blur-3xl" />
          <div className="relative flex flex-wrap items-start justify-between gap-6">
            <div>
              <div className="flex items-center gap-2 text-[11px] font-medium text-white/70">
                <Sparkles size={13} /> 本机打印环境
              </div>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight">
                {hw?.computer?.hostname || '正在读取本机'}
              </h2>
              <p className="mt-1 text-xs text-white/70">
                {hw?.os?.caption || 'Windows'} {hw?.os?.arch ? `· ${hw.os.arch}` : ''} · 后端已连接
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button
                  size="sm"
                  className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
                  variant="secondary"
                  onClick={() => navigate('/capabilities/diagnose')}
                >
                  <HeartPulse size={14} /> 打印机快速体检
                </Button>
                <Button
                  size="sm"
                  className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
                  variant="secondary"
                  onClick={() => navigate('/capabilities/print')}
                >
                  <Printer size={14} /> 打印管理
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                ['已安装', printers.length],
                ['已共享', shared],
                ['端口', overview?.ports ?? '—'],
                ['驱动', overview?.drivers ?? '—'],
              ].map(([label, value]) => (
                <div key={String(label)} className="rounded-xl border border-white/15 bg-white/10 px-4 py-3 backdrop-blur">
                  <div className="text-xl font-semibold">{value}</div>
                  <div className="mt-0.5 text-[10px] text-white/70">{label}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {error ? <p className="rounded-xl border border-bad/30 bg-bad/5 px-3 py-2 text-xs text-bad">{error}</p> : null}
        {toast ? <p className="rounded-xl border border-accent/30 bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</p> : null}

        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {QUICK.map((item) => {
            const Icon = item.icon
            return (
              <button
                key={item.to}
                onClick={() => navigate(item.to)}
                className={cn(
                  'group relative overflow-hidden rounded-2xl bg-gradient-to-br p-4 text-left text-white shadow-lift transition-transform hover:-translate-y-0.5',
                  item.tone,
                )}
              >
                <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_50%_-20%,rgba(255,255,255,.35),transparent_60%)]" />
                <div className="relative">
                  <span className="grid h-10 w-10 place-items-center rounded-xl border border-white/20 bg-white/15">
                    <Icon size={19} />
                  </span>
                  <div className="mt-3 text-sm font-semibold">{item.label}</div>
                  <div className="mt-0.5 text-[11px] text-white/80">{item.desc}</div>
                </div>
              </button>
            )
          })}
        </section>

        <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
          <Card className="p-5">
            <SectionHead
              title="我的打印机"
              desc="测试页用于实际输出验证：系统状态正常不等于能打出纸。"
              extra={
                <IconButton aria-label="刷新" onClick={() => { invalidateAll(); load() }}>
                  <RefreshCw size={15} className={cn(loading && 'animate-spin')} />
                </IconButton>
              }
            />
            {printers.length ? (
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {printers.map((printer) => (
                  <div key={printer.name} className="rounded-xl border border-line bg-bg/50 p-3">
                    <div className="flex items-center gap-2">
                      <Printer size={15} className="text-accent" />
                      <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink" title={printer.name}>
                        {printer.name}
                      </span>
                      {printer.shared ? <Chip tone="ok">共享</Chip> : null}
                    </div>
                    <p className="mt-1.5 truncate text-[11px] text-muted">{printer.driver || '未知驱动'}</p>
                    <p className="truncate text-[11px] text-muted">{printer.port || '未知端口'}</p>
                    <Button size="sm" variant="ghost" className="mt-1 px-0 text-accent" onClick={() => testPage(printer.name)}>
                      发送测试页 <ArrowRight size={12} />
                    </Button>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mt-4 rounded-xl border border-dashed border-line py-10 text-center">
                <Printer size={34} className="mx-auto text-muted/50" />
                <p className="mt-3 text-xs text-muted">正在读取本机打印机…</p>
                <Button size="sm" variant="primary" className="mt-3" onClick={() => navigate('/capabilities/share')}>
                  添加 / 连接打印机
                </Button>
              </div>
            )}
          </Card>

          <div className="space-y-4">
            <Card className="p-5">
              <SectionHead title="本机状态" desc="系统、CPU、内存、磁盘与打印服务。" />
              <div className="mt-4 grid grid-cols-2 gap-2">
                <Stat label="CPU 负载" value={metrics?.cpu_load != null ? `${metrics.cpu_load}%` : '—'} />
                <Stat label="内存占用" value={memory ? `${memory.percent}%` : '—'} />
                <Stat label="打印队列" value={metrics?.print?.job_count ?? 0} />
                <Stat
                  label="Spooler"
                  value={<span className={spooler?.status === 'Running' ? 'text-ok' : 'text-warn'}>{spooler?.status || '—'}</span>}
                />
              </div>
              {cpu ? (
                <p className="mt-3 truncate text-[11px] text-muted" title={cpu.name}>
                  {cpu.name} · {cpu.cores} 核
                </p>
              ) : null}
              <div className="mt-3 flex items-center gap-2 text-[11px] text-muted">
                <MemoryStick size={13} className="text-violet-500" />
                {memory ? `${(memory.used / 1024 ** 3).toFixed(1)} / ${(memory.total / 1024 ** 3).toFixed(1)} GB` : '内存读取中'}
                <Gauge size={13} className="ml-3 text-sky-500" />
                {hw?.os?.build ? `Build ${hw.os.build}` : hw?.os?.version || ''}
              </div>
            </Card>

            <Card className="p-5">
              <SectionHead title="常用入口" />
              <div className="mt-3 grid grid-cols-2 gap-2">
                {[
                  { to: '/capabilities/share', label: '共享接入', icon: Share2 },
                  { to: '/capabilities/remote', label: '远程运维', icon: MonitorCheck },
                  { to: '/capabilities/snapshots', label: '快照回滚', icon: Sparkles },
                  { to: '/capabilities/knowledge', label: '错误码查询', icon: Disc3 },
                ].map((item) => {
                  const Icon = item.icon
                  return (
                    <button
                      key={item.to}
                      onClick={() => navigate(item.to)}
                      className="flex items-center gap-2 rounded-xl border border-line bg-bg/50 px-3 py-2.5 text-left text-[11px] font-medium text-muted transition-colors hover:border-accent/40 hover:text-ink"
                    >
                      <Icon size={14} className="text-accent" />
                      {item.label}
                    </button>
                  )
                })}
              </div>
            </Card>
          </div>
        </div>
      </div>
    </div>
  )
}
