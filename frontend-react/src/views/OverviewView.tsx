import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Boxes,
  CheckCircle2,
  ChevronRight,
  Cpu,
  FolderOpen,
  HardDrive,
  HeartPulse,
  KeyRound,
  Laptop,
  MemoryStick,
  Monitor,
  Printer,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Usb,
  Wrench,
  XCircle,
} from 'lucide-react'
import * as api from '../lib/api'
import { cn, msg, useBridgeReady } from '../lib/utils'
import { Button, Card, Chip, IconButton, SectionHead, Spinner } from '../components/ui'

const QUICK = [
  { to: '/capabilities/diagnose', label: '快速诊断', desc: '八层判定 · 证据链', icon: HeartPulse, tone: 'from-violet-500 to-purple-600' },
  { to: '/capabilities/repair', label: '智能修复', desc: '白名单动作 · 快照回滚', icon: Wrench, tone: 'from-orange-500 to-amber-600' },
  { to: '/toolbox', label: '工具库', desc: '常用维护与外部工具', icon: Stethoscope, tone: 'from-sky-500 to-blue-600' },
  { to: '/software', label: '软件库', desc: '离线安装包与驱动', icon: Boxes, tone: 'from-emerald-500 to-green-600' },
  { to: '/system', label: '系统信息', desc: '硬件 · 网络 · 错误', icon: Monitor, tone: 'from-cyan-500 to-teal-600' },
  { to: '/settings', label: '设置', desc: 'AI 引擎与运行信息', icon: Settings2, tone: 'from-zinc-500 to-zinc-700' },
]

const SUGGESTIONS = [
  '打印不了，队列一直卡住',
  '共享打印机报 0x11b',
  '电脑很卡，做一次体检',
  '电脑蓝屏，帮我看看',
]

function statusTone(status?: string) {
  if (status === 'ok') return 'ok'
  if (status === 'warn') return 'warn'
  return 'bad'
}

function StatusIcon({ status, size = 13 }: { status?: string; size?: number }) {
  if (status === 'ok') return <CheckCircle2 size={size} className="text-ok" />
  if (status === 'warn') return <AlertTriangle size={size} className="text-warn" />
  return <XCircle size={size} className="text-bad" />
}

export function OverviewView() {
  const navigate = useNavigate()
  const ready = useBridgeReady()
  const [env, setEnv] = useState<api.EnvCheckResult | null>(null)
  const [metrics, setMetrics] = useState<api.MachineMetrics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [prompt, setPrompt] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)

  const load = useCallback(async (force = false) => {
    setLoading(true)
    setError('')
    try {
      const [e, m] = await Promise.all([
        api.envCheck(force),
        api.machineMetrics().catch(() => null),
      ])
      if (!e.ok) throw new Error(e.error || '环境体检失败')
      setEnv(e)
      if (m?.ok) setMetrics(m)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!ready) return
    load()
  }, [ready, load])

  const greeting = useMemo(() => {
    const hour = new Date().getHours()
    if (hour < 6) return '夜深了'
    if (hour < 11) return '早上好'
    if (hour < 14) return '中午好'
    if (hour < 18) return '下午好'
    return '晚上好'
  }, [])

  const host = env?.machine?.hostname || ''
  const user = env?.machine?.user || ''
  const data = env?.data
  const ai = env?.ai
  const print = env?.print
  const wv = env?.webview2
  const memory = metrics?.memory as { percent?: number; used_gb?: number; total_gb?: number } | undefined
  const volumes = (metrics?.volumes || []) as { free_gb?: number; total_gb?: number; mount?: string }[]
  const systemVolume = volumes.find((v) => /^[A-Z]:/i.test(String(v.mount || ''))) || volumes[0]
  const checks = env?.checks || []
  const aiBlocked = Boolean(env?.blocking?.includes('ai'))
  const printBlocked = Boolean(env?.blocking?.includes('spooler'))
  const wvBlocked = Boolean(env?.blocking?.includes('webview2'))

  const goChat = useCallback((text?: string) => {
    const value = (text ?? prompt).trim()
    navigate('/chat', { state: value ? { prompt: value } : null })
  }, [navigate, prompt])

  // 上手检查：换电脑 / 首次使用最容易卡的三件事，一次性摆出来并给可点入口。
  const onboard: { key: string; ok: boolean; title: string; hint: string; icon: typeof Usb; to: string; action: string }[] = [
    {
      key: 'data',
      ok: Boolean(data?.writable),
      title: '数据与配置落在程序旁边',
      hint: data?.mode === 'portable'
        ? `便携模式，换电脑后配置与记录会跟着走（${data?.root || ''}）`
        : '当前是本机模式；拷到 U 盘 / 非系统盘会自动切便携',
      icon: Usb,
      to: '/settings',
      action: '查看数据目录',
    },
    {
      key: 'webview2',
      ok: Boolean(wv?.available),
      title: 'WebView2 运行时就绪',
      hint: wv?.available
        ? '系统已自带运行时，界面可正常渲染'
        : '缺少 WebView2：Win10/11 装一次运行时即可；Win7 需放 109 固定版',
      icon: Monitor,
      to: '/settings',
      action: '查看说明',
    },
    {
      key: 'ai',
      ok: Boolean(ai?.ready),
      title: 'AI 引擎可对话',
      hint: ai?.ready
        ? ai?.message || '已配置，可直接对话'
        : ai?.message || '对话会改用本机单机，直接查这台电脑',
      icon: KeyRound,
      to: '/settings',
      action: ai?.ready ? '调整配置' : '去配置',
    },
  ]
  const onboardPending = onboard.filter((item) => !item.ok)

  // 换机首启：U 盘里记着用过的主机，第一次在这台电脑打开时给一句准话
  const hosts = data?.hosts
  const onNewHost = Boolean(hosts?.tracked && hosts?.new_host)
  const onFreshVolume = Boolean(hosts?.tracked && hosts?.fresh_volume && data?.mode === 'portable')
  const hostNote = onNewHost
    ? `这台电脑是第一次用这个 U 盘（之前已在 ${Math.max((hosts?.known_hosts || 1) - 1, 1)} 台电脑上用过）。配置和历史都在 U 盘里，不会在别的电脑上丢；下面三项若都打勾就能直接对话。`
    : onFreshVolume
      ? '便携模式已启用：配置、会话与排查记录都会写在这个 U 盘里，换电脑自动跟着走。'
      : ''

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-5 px-5 py-6">
        {/* 问候 + 主操作 */}
        <section className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-[30px] font-semibold leading-tight tracking-tight text-ink">
              {greeting}{user ? `，${user}` : ''}
            </h2>
            <p className="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-muted">
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-line/50 px-2 py-1">
                <Laptop size={12} />
                {host || '本机'}
              </span>
              {env?.machine?.os_release ? (
                <span className="rounded-lg bg-line/50 px-2 py-1">Windows {env.machine.os_release}</span>
              ) : null}
              {env?.app?.version ? (
                <span className="rounded-lg bg-line/50 px-2 py-1">v{env.app.version}</span>
              ) : null}
              {env?.machine?.admin ? (
                <Chip tone="ok">管理员</Chip>
              ) : (
                <Chip tone="muted">标准权限</Chip>
              )}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="md" onClick={() => load(true)} disabled={loading}>
              {loading ? <Spinner className="h-3.5 w-3.5" /> : <RefreshCw size={14} />}
              刷新环境
            </Button>
            <Button variant="primary" size="md" onClick={() => goChat()}>
              <Sparkles size={14} />
              开始对话
            </Button>
          </div>
        </section>

        {/* 状态药丸行（对应参考应用的统计条） */}
        <section className="flex flex-wrap items-center gap-2">
          <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-card px-3 text-[11.5px] text-muted">
            <Sparkles size={12} className="text-accent" />
            {data?.mode === 'portable' ? '便携模式 · 数据随 U 盘' : '本机模式 · 数据在本机'}
          </span>
          <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-card px-3 text-[11.5px] text-muted">
            <HardDrive size={12} className="text-sky-500" />
            {data?.root ? data.root : '数据目录未知'}
          </span>
          <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-card px-3 text-[11.5px] text-muted">
            <Monitor size={12} className={wv?.available ? 'text-ok' : 'text-bad'} />
            WebView2 {wv?.available ? '就绪' : '缺失'}
          </span>
          <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-card px-3 text-[11.5px] text-muted">
            <Sparkles size={12} className={ai?.ready ? 'text-ok' : 'text-bad'} />
            AI {ai?.ready ? '可用' : '未就绪'}
          </span>
          {loading && !env ? <Chip tone="muted">正在体检…</Chip> : null}
        </section>

        {error ? (
          <div className="rounded-xl border border-bad/30 bg-bad/5 px-4 py-3 text-xs text-bad">
            环境体检失败：{error}（可点右上角「刷新环境」重试）
          </div>
        ) : null}

        {/* 换机首启提示：先说清楚"东西在哪、还差什么" */}
        {hostNote ? (
          <div className="flex items-start gap-2.5 rounded-2xl border border-accent/25 bg-accent-soft/60 px-4 py-3">
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent">
              <Usb size={15} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-[12.5px] font-medium text-ink">
                {onNewHost ? '已换到新电脑，数据仍在这个 U 盘里' : '便携模式已就绪'}
              </div>
              <div className="mt-1 text-[11.5px] leading-relaxed text-muted">{hostNote}</div>
            </div>
            <button
              onClick={() => void load(true)}
              className="shrink-0 rounded-lg border border-line bg-card px-2 py-1 text-[11px] text-muted transition-colors hover:text-ink"
            >
              重新检测
            </button>
          </div>
        ) : null}

        {/* 上手检查：换电脑 / 首次使用先过这三关，全部通过后卡片自动收起 */}
        {onboardPending.length ? (
          <Card className="overflow-hidden p-0 ring-1 ring-warn/20">
            <div className="flex flex-wrap items-center gap-2 border-b border-line bg-warn/5 px-4 py-3">
              <ShieldCheck size={15} className="text-warn" />
              <span className="text-[13px] font-medium text-ink">上手检查</span>
              <span className="text-[11.5px] text-muted">
                换电脑或首次使用，先把这 {onboardPending.length} 项处理掉，对话与功能才不会中途失败
              </span>
              <Button size="sm" variant="secondary" className="ml-auto" onClick={() => load(true)} disabled={loading}>
                <RefreshCw size={13} className={cn(loading && 'animate-spin')} />
                重新检查
              </Button>
            </div>
            <div className="divide-y divide-line">
              {onboard.map((item) => {
                const Icon = item.icon
                return (
                  <div key={item.key} className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <span
                      className={cn(
                        'grid h-8 w-8 shrink-0 place-items-center rounded-xl',
                        item.ok ? 'bg-emerald-500/10 text-emerald-600' : 'bg-warn/10 text-warn',
                      )}
                    >
                      <Icon size={15} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
                        {item.title}
                        {item.ok ? (
                          <CheckCircle2 size={12} className="text-ok" />
                        ) : (
                          <AlertTriangle size={12} className="text-warn" />
                        )}
                      </span>
                      <span className="mt-0.5 block text-[11.5px] leading-relaxed text-muted">{item.hint}</span>
                    </span>
                    <Button size="sm" variant={item.ok ? 'ghost' : 'secondary'} onClick={() => navigate(item.to)}>
                      {item.action}
                      <ChevronRight size={13} />
                    </Button>
                  </div>
                )
              })}
            </div>
          </Card>
        ) : null}

        {/* 关键提示：AI 未配置时直接给出可点路径，而不是让对话静默失败 */}
        {aiBlocked ? (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-warn/30 bg-warn/10 px-4 py-3 text-[12px] text-warn">
            <AlertTriangle size={15} />
            <span className="min-w-0 flex-1">
              {ai?.message || 'AI 引擎这次没通过检查'}。对话会改用本机单机继续查这台电脑。
            </span>
            <Button size="sm" variant="secondary" onClick={() => navigate('/settings')}>
              去配置
              <ArrowRight size={13} />
            </Button>
          </div>
        ) : null}

        {/* 四张状态卡 */}
        <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {/* 运行环境 */}
          <Card className="flex flex-col gap-3 p-4">
            <div className="flex items-center gap-2">
              <span className="grid h-8 w-8 place-items-center rounded-xl bg-accent-soft text-accent">
                <Laptop size={15} />
              </span>
              <span className="flex-1 whitespace-nowrap text-[12.5px] font-medium text-ink">运行环境</span>
              <Chip tone={data?.mode === 'portable' ? 'accent' : 'muted'}>
                {data?.mode === 'portable' ? '便携' : '本机'}
              </Chip>
            </div>
            <div>
              <div className="text-[22px] font-semibold leading-none text-ink">
                {data?.mode === 'portable' ? '随 U 盘' : '本机'}
              </div>
              <div className="mt-1.5 truncate text-[11px] text-muted" title={data?.root}>
                {data?.root || '—'}
              </div>
            </div>
            <div className="mt-auto flex flex-wrap items-center gap-1.5">
              <Chip tone={data?.writable ? 'ok' : 'bad'}>{data?.writable ? '目录可写' : '目录只读'}</Chip>
              <Chip tone={data?.config_exists ? 'ok' : 'warn'}>
                {data?.config_exists ? '配置已生成' : '配置待生成'}
              </Chip>
            </div>
            <div className="flex items-center gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => api.openDataFolder().catch(() => undefined)}>
                <FolderOpen size={13} />
                打开数据目录
              </Button>
            </div>
          </Card>

          {/* AI 引擎 */}
          <Card className={cn('flex flex-col gap-3 p-4', aiBlocked && 'ring-1 ring-warn/30')}>
            <div className="flex items-center gap-2">
              <span className="grid h-8 w-8 place-items-center rounded-xl bg-violet-500/10 text-violet-500">
                <Sparkles size={15} />
              </span>
              <span className="flex-1 whitespace-nowrap text-[12.5px] font-medium text-ink">AI 引擎</span>
              <Chip tone={ai?.ready ? 'ok' : 'bad'}>{ai?.ready ? '可用' : '未就绪'}</Chip>
            </div>
            <div>
              <div className="flex items-baseline gap-1">
                <span className={cn('text-[22px] font-semibold leading-none', ai?.ready ? 'text-ink' : 'text-bad')}>
                  {ai?.ready ? '100%' : '0%'}
                </span>
                <span className="text-[11px] text-muted">可用度</span>
              </div>
              <div className="mt-1.5 truncate text-[11px] text-muted">
                {ai?.effective === 'desk'
                  ? '本机单机 · 不需要 Key'
                  : `${ai?.mode === 'cloud' ? '云端 API' : '本地 Ollama'} · ${ai?.model || '未配置模型'}`}
              </div>
            </div>
            <p className="line-clamp-2 text-[11px] leading-relaxed text-muted">
              {ai?.message || '正在检测…'}
            </p>
            <div className="mt-auto flex items-center gap-1.5">
              <Button size="sm" variant={ai?.ready ? 'ghost' : 'primary'} onClick={() => navigate('/settings')}>
                <Settings2 size={13} />
                {ai?.ready ? '调整配置' : '去配置'}
              </Button>
            </div>
          </Card>

          {/* 打印服务 */}
          <Card className={cn('flex flex-col gap-3 p-4', printBlocked && 'ring-1 ring-bad/25')}>
            <div className="flex items-center gap-2">
              <span className="grid h-8 w-8 place-items-center rounded-xl bg-sky-500/10 text-sky-500">
                <Printer size={15} />
              </span>
              <span className="flex-1 whitespace-nowrap text-[12.5px] font-medium text-ink">打印服务</span>
              <Chip tone={print?.ok ? 'ok' : 'bad'}>
                {print?.ok ? 'Spooler 运行中' : 'Spooler 异常'}
              </Chip>
            </div>
            <div>
              <div className="text-[22px] font-semibold leading-none text-ink">
                {print?.printers ?? 0}
                <span className="ml-1 text-[12px] font-normal text-muted">台打印机</span>
              </div>
              <div className="mt-1.5 text-[11px] text-muted">
                待处理作业 {print?.jobs ?? 0} 个
              </div>
            </div>
            <div className="mt-auto flex flex-wrap items-center gap-1.5">
              <Button size="sm" variant="ghost" onClick={() => navigate('/capabilities/diagnose')}>
                <HeartPulse size={13} />
                去诊断
              </Button>
              <Button size="sm" variant="ghost" onClick={() => navigate('/capabilities/repair')}>
                <Wrench size={13} />
                去修复
              </Button>
            </div>
          </Card>

          {/* 本机健康 */}
          <Card className="flex flex-col gap-3 p-4">
            <div className="flex items-center gap-2">
              <span className="grid h-8 w-8 place-items-center rounded-xl bg-emerald-500/10 text-emerald-500">
                <Activity size={15} />
              </span>
              <span className="flex-1 whitespace-nowrap text-[12.5px] font-medium text-ink">本机健康</span>
              <Chip tone={checks.every((c) => c.status === 'ok') ? 'ok' : 'warn'}>
                {checks.filter((c) => c.status === 'ok').length}/{checks.length || 4} 项正常
              </Chip>
            </div>
            <div className="space-y-2">
              <div>
                <div className="mb-1 flex items-center justify-between text-[11px] text-muted">
                  <span className="inline-flex items-center gap-1"><MemoryStick size={11} /> 内存</span>
                  <span className="text-ink">{memory?.percent != null ? `${memory.percent}%` : '—'}</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-line/70">
                  <div
                    className={cn('h-full rounded-full', (memory?.percent ?? 0) > 85 ? 'bg-bad' : 'bg-emerald-500')}
                    style={{ width: `${Math.min(100, memory?.percent ?? 0)}%` }}
                  />
                </div>
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between text-[11px] text-muted">
                  <span className="inline-flex items-center gap-1"><HardDrive size={11} /> 系统盘</span>
                  <span className="text-ink">
                    {systemVolume?.free_gb != null ? `${systemVolume.free_gb} GB 可用` : '—'}
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-line/70">
                  <div
                    className="h-full rounded-full bg-sky-500"
                    style={{
                      width: `${
                        systemVolume?.total_gb
                          ? Math.min(100, 100 - (Number(systemVolume.free_gb) / Number(systemVolume.total_gb)) * 100)
                          : 0
                      }%`,
                    }}
                  />
                </div>
              </div>
            </div>
            <div className="mt-auto flex items-center gap-1.5">
              <Chip tone="muted"><Cpu size={11} /> 只读采集</Chip>
              <Button size="sm" variant="ghost" onClick={() => navigate('/system')}>
                系统信息
              </Button>
            </div>
          </Card>
        </section>

        {/* 对话入口 */}
        <Card className="overflow-hidden p-0">
          <div className="flex items-center gap-2 border-b border-line px-4 py-3">
            <Sparkles size={14} className="text-accent" />
            <span className="text-[12.5px] font-medium text-ink">今天要处理什么？</span>
            <span className="ml-auto text-[11px] text-muted">先说现象，智能体读证据后再动手</span>
          </div>
          <div className="px-4 py-3">
            <textarea
              ref={inputRef}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  goChat()
                }
              }}
              rows={2}
              placeholder="描述现象，例如：打印机报 0x11b，队列卡住不动"
              className="w-full resize-none rounded-xl border border-line bg-bg px-3 py-2.5 text-[13px] leading-relaxed text-ink outline-none placeholder:text-muted/60 focus:border-accent/70 focus:ring-2 focus:ring-accent/15"
            />
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              {SUGGESTIONS.map((item) => (
                <button
                  key={item}
                  onClick={() => goChat(item)}
                  className="rounded-full border border-line bg-card px-3 py-1.5 text-[11.5px] text-muted transition-colors hover:border-accent/40 hover:text-ink"
                >
                  {item}
                </button>
              ))}
              <Button size="sm" variant="primary" className="ml-auto" onClick={() => goChat()}>
                <ArrowRight size={13} />
                发送
              </Button>
            </div>
          </div>
        </Card>

        {/* 快捷入口 */}
        <section>
          <SectionHead title="快捷入口" desc="常用能力直接进入" />
          <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {QUICK.map((item) => {
              const Icon = item.icon
              return (
                <button
                  key={item.to}
                  onClick={() => navigate(item.to)}
                  className="group flex items-center gap-3 rounded-2xl border border-line bg-card px-4 py-3 text-left transition-all hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-lg"
                >
                  <span className={cn('grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white', item.tone)}>
                    <Icon size={16} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium text-ink">{item.label}</span>
                    <span className="block truncate text-[11px] text-muted">{item.desc}</span>
                  </span>
                  <ArrowRight size={14} className="shrink-0 text-muted/50 transition-transform group-hover:translate-x-0.5 group-hover:text-accent" />
                </button>
              )
            })}
          </div>
        </section>

        {/* 体检明细 */}
        {checks.length ? (
          <section className="pb-2">
            <SectionHead
              title="体检明细"
              desc="换机/首次使用先看这里"
              extra={
                <IconButton aria-label="刷新" onClick={() => load(true)} className="h-7 w-7">
                  <RefreshCw size={13} className={cn(loading && 'animate-spin')} />
                </IconButton>
              }
            />
            <div className="mt-3 space-y-1.5">
              {checks.map((item) => (
                <div
                  key={item.key}
                  className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-card px-3.5 py-2.5"
                >
                  <StatusIcon status={item.status} />
                  <span className="w-28 shrink-0 text-[12px] font-medium text-ink">{item.label}</span>
                  <span className="min-w-0 flex-1 truncate text-[11.5px] text-muted" title={item.detail}>
                    {item.detail}
                  </span>
                  {item.status !== 'ok' && item.fix_hint ? (
                    <span className="text-[11px] text-warn">{item.fix_hint}</span>
                  ) : null}
                  {item.route && item.status !== 'ok' ? (
                    <Button size="sm" variant="ghost" onClick={() => navigate(item.route as string)}>
                      去处理
                    </Button>
                  ) : null}
                </div>
              ))}
            </div>
          </section>
        ) : null}
      </div>
    </div>
  )
}