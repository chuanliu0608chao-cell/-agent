import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  Globe2,
  HardDrive,
  HeartPulse,
  MonitorCheck,
  Network,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Usb,
  Wrench,
} from 'lucide-react'
import * as sys from '../lib/api-system'
import type { MachineNetwork } from '../lib/api'
import { cn, fmtBytes, msg } from '../lib/utils'
import {
  Button,
  Card,
  Chip,
  Empty,
  ErrorNote,
  IconButton,
  SectionHead,
  Spinner,
  Stat,
  Tabs,
} from '../components/ui'

type TabKey = 'overview' | 'devices' | 'network' | 'errors' | 'advice'

const TABS: { value: TabKey; label: string }[] = [
  { value: 'overview', label: '系统信息' },
  { value: 'devices', label: '设备' },
  { value: 'network', label: '网络' },
  { value: 'errors', label: '错误报告' },
  { value: 'advice', label: '优化建议' },
]

const RISK_TONE: Record<string, 'ok' | 'warn' | 'bad'> = {
  low: 'ok',
  medium: 'warn',
  high: 'bad',
}

const RISK_LABEL: Record<string, string> = {
  low: '低风险',
  medium: '中风险',
  high: '高风险',
}

const TOOL_LABELS: Record<string, string> = {
  startup: '启动项设置',
  power: '电源与睡眠',
  windows_update: 'Windows 更新',
  disk_cleanup: '磁盘清理',
  device_manager: '设备管理器',
  services: '服务',
  task_manager: '任务管理器',
  event_viewer: '事件查看器',
  system_info: '系统信息',
  temp_folder: '临时文件夹',
}

function StateChip({ status }: { status: string }) {
  const ok = /up|ok|running|已启用/i.test(status)
  return <Chip tone={ok ? 'ok' : 'muted'}>{status || '未知'}</Chip>
}

export function SystemView() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const raw = params.get('tab') || 'overview'
  const tab = (TABS.some((item) => item.value === raw) ? raw : 'overview') as TabKey

  const [inventory, setInventory] = useState<sys.SystemInventory | null>(null)
  const [devices, setDevices] = useState<sys.DevicesResult | null>(null)
  const [network, setNetwork] = useState<MachineNetwork | null>(null)
  const [errors, setErrors] = useState<sys.ErrorReportsResult | null>(null)
  const [advice, setAdvice] = useState<sys.OptimizationAdvice | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(
    async (force = false) => {
      setLoading(true)
      setError('')
      try {
        if (tab === 'overview') {
          const res = await sys.systemInventory(force)
          if (!res?.ok) throw new Error(res?.error || '读取系统信息失败')
          setInventory(res)
        } else if (tab === 'devices') {
          const res = await sys.deviceProblems(force)
          if (!res?.ok) throw new Error(res?.error || '读取设备状态失败')
          setDevices(res)
        } else if (tab === 'network') {
          const res = await sys.networkDetail(force)
          if (!res?.ok) throw new Error(res?.error || '读取网络详情失败')
          setNetwork(res)
        } else if (tab === 'errors') {
          const res = await sys.errorReports(7, force)
          setErrors(res)
          if (!res?.ok && res?.error) setError(res.error)
        } else {
          const res = await sys.optimizationAdvice(force)
          if (!res?.ok) throw new Error(res?.error || '生成优化建议失败')
          setAdvice(res)
        }
      } catch (err) {
        setError(msg(err))
      } finally {
        setLoading(false)
      }
    },
    [tab],
  )

  useEffect(() => {
    load(false)
  }, [load])

  return (
    <div className="flex h-full flex-col">
      <div className="shrink-0 border-b border-line bg-panel/40 px-5 py-3">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3">
          <Tabs
            value={tab}
            items={TABS}
            onChange={(value) => setParams(value === 'overview' ? {} : { tab: value })}
          />
          <IconButton aria-label="刷新" onClick={() => load(true)} disabled={loading}>
            <RefreshCw size={15} className={cn(loading && 'animate-spin')} />
          </IconButton>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-6xl space-y-4 px-5 py-5">
          {error ? <ErrorNote>{error}</ErrorNote> : null}
          {loading && !inventory && !devices && !network && !errors && !advice ? (
            <div className="flex items-center gap-2 py-16 text-xs text-muted">
              <Spinner /> 正在采集本机信息…
            </div>
          ) : null}

          {tab === 'overview' && inventory ? (
            <OverviewTab data={inventory} onRefresh={() => load(true)} loading={loading} />
          ) : null}
          {tab === 'devices' && devices ? (
            <DevicesTab data={devices} onRefresh={() => load(true)} loading={loading} />
          ) : null}
          {tab === 'network' && network ? (
            <NetworkTab data={network} onRefresh={() => load(true)} loading={loading} />
          ) : null}
          {tab === 'errors' && errors ? (
            <ErrorsTab data={errors} onRefresh={() => load(true)} loading={loading} />
          ) : null}
          {tab === 'advice' && advice ? (
            <AdviceTab data={advice} navigate={navigate} onRefresh={() => load(true)} loading={loading} />
          ) : null}
        </div>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ 系统信息
function OverviewTab({
  data,
  onRefresh,
  loading,
}: {
  data: sys.SystemInventory
  onRefresh: () => void
  loading: boolean
}) {
  const hw = data.hardware || {}
  const cpu = hw.cpu?.[0]
  const memory = hw.memory
  const volumes = hw.volumes || []
  const disks = hw.disks || []
  const gpus = hw.gpus || []
  const physicalGpus = gpus.filter((gpu) => !gpu.virtual)
  const devCounts = data.devices?.counts || {}
  const errCounts = data.errors?.counts || {}

  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-slate-900 via-indigo-900 to-violet-900 p-6 text-white shadow-lift">
        <div className="absolute -right-16 -top-20 h-64 w-64 rounded-full bg-indigo-400/20 blur-3xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-6">
          <div>
            <div className="flex items-center gap-2 text-[11px] font-medium text-white/70">
              <MonitorCheck size={13} /> 本机硬件与系统
            </div>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight">
              {hw.computer?.hostname || data.network?.hostname || '本机'}
            </h2>
            <p className="mt-1 text-xs text-white/70">
              {hw.os?.caption || 'Windows'} · Build {hw.os?.build || '—'} · {hw.os?.arch || '—'}
            </p>
            <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-white/70">
              <span>开机 {fmtUptime(hw.os?.uptime_seconds)}</span>
              <span>·</span>
              <span>{hw.computer?.manufacturer || '—'} {hw.computer?.model || ''}</span>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              ['CPU', cpu ? `${cpu.cores}C/${cpu.threads}T` : '—'],
              ['内存', memory ? `${(memory.total / 1024 ** 3).toFixed(1)} GB` : '—'],
              ['磁盘', `${disks.length} 块`],
              ['显卡', `${physicalGpus.length || gpus.length} 个`],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-white/15 bg-white/10 px-4 py-3 backdrop-blur">
                <div className="text-lg font-semibold">{value}</div>
                <div className="mt-0.5 text-[10px] text-white/70">{label}</div>
              </div>
            ))}
          </div>
        </div>
        <div className="relative mt-5 flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 重新采集
          </Button>
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="p-5">
          <SectionHead title="处理器" desc={cpu?.name || '未读取到 CPU'} />
          {cpu ? (
            <div className="mt-4 grid grid-cols-3 gap-2">
              <Stat label="物理核心" value={cpu.cores} />
              <Stat label="逻辑线程" value={cpu.threads} />
              <Stat label="最高频率" value={cpu.max_mhz ? `${cpu.max_mhz} MHz` : '—'} />
            </div>
          ) : (
            <Empty title="未读取到处理器信息" />
          )}
        </Card>

        <Card className="p-5">
          <SectionHead
            title="内存"
            desc={memory ? `已用 ${(memory.used / 1024 ** 3).toFixed(1)} / ${(memory.total / 1024 ** 3).toFixed(1)} GB` : ''}
          />
          {memory ? (
            <>
              <div className="mt-4 h-2 overflow-hidden rounded-full bg-line">
                <div
                  className={cn(
                    'h-full rounded-full',
                    memory.percent >= 85 ? 'bg-bad' : memory.percent >= 65 ? 'bg-warn' : 'bg-ok',
                  )}
                  style={{ width: `${Math.min(100, memory.percent)}%` }}
                />
              </div>
              <div className="mt-4 space-y-1.5">
                {(memory.modules || []).map((item, index) => (
                  <div
                    key={`${item.slot}-${index}`}
                    className="rounded-lg border border-line bg-bg/50 px-2.5 py-2 text-[11px] text-muted"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-ink" title={item.slot}>
                        {item.slot || `插槽 ${index + 1}`}
                      </span>
                      <span className="shrink-0">
                        {item.size ? `${(item.size / 1024 ** 3).toFixed(0)} GB` : '—'} · {item.speed || '—'} MHz
                      </span>
                    </div>
                    {item.manufacturer ? (
                      <div className="mt-0.5 truncate text-[10px] text-muted/80">{item.manufacturer}</div>
                    ) : null}
                  </div>
                ))}
                {!memory.modules?.length ? <p className="text-[11px] text-muted">未读取到内存条明细</p> : null}
              </div>
            </>
          ) : (
            <Empty title="未读取到内存信息" />
          )}
        </Card>

        <Card className="p-5">
          <SectionHead title="磁盘" desc="物理磁盘型号、介质与健康状态。" />
          <div className="mt-4 space-y-2">
            {disks.length ? (
              disks.map((disk, index) => (
                <div key={`${disk.model}-${index}`} className="flex items-center gap-3 rounded-xl border border-line bg-bg/50 px-3 py-2.5">
                  <HardDrive size={16} className="shrink-0 text-accent" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-xs font-medium text-ink" title={disk.model}>
                      {disk.model || '未知磁盘'}
                    </div>
                    <div className="mt-0.5 text-[11px] text-muted">
                      {fmtBytes(disk.size)} · {disk.media || '—'} · {disk.interface || '—'}
                    </div>
                  </div>
                  <Chip tone={disk.status === 'OK' ? 'ok' : 'warn'}>{disk.status || '—'}</Chip>
                </div>
              ))
            ) : (
              <Empty title="未读取到磁盘信息" />
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHead title="分区" desc="白色是已用，彩色是空闲；使用率超过 85% 标红，70% 以上标黄。" />
          <div className="mt-4 space-y-3">
            {volumes.length ? (
              volumes.map((volume) => (
                <div key={volume.drive}>
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-medium text-ink">
                      {volume.drive} {volume.label ? `· ${volume.label}` : ''}
                    </span>
                    <span className="text-muted">
                      {fmtBytes(volume.free)} 可用 / {fmtBytes(volume.total)} · 已用 {volume.percent}%
                    </span>
                  </div>
                  <div className="mt-1 flex h-1.5 overflow-hidden rounded-full bg-white ring-1 ring-line/60">
                    <div
                      className={cn(
                        'h-full rounded-full',
                        volume.percent >= 85 ? 'bg-bad' : volume.percent >= 70 ? 'bg-warn' : 'bg-ok',
                      )}
                      style={{ width: `${Math.max(2, 100 - volume.percent)}%` }}
                    />
                  </div>
                </div>
              ))
            ) : (
              <Empty title="未读取到分区信息" />
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHead title="显卡" />
          <div className="mt-4 space-y-2">
            {gpus.length ? (
              gpus.map((gpu, index) => (
                <div key={`${gpu.name}-${index}`} className="rounded-xl border border-line bg-bg/50 px-3 py-2.5">
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink" title={gpu.name}>
                      {gpu.name}
                    </span>
                    {gpu.virtual ? <Chip tone="muted">虚拟显示</Chip> : null}
                  </div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    {gpu.memory ? `显存 ${fmtBytes(gpu.memory)}` : '显存未读取'} · 驱动 {gpu.driver || '—'}
                  </div>
                </div>
              ))
            ) : (
              <Empty title="未读取到显卡信息" />
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHead title="健康摘要" desc="设备与错误报告的高层计数，详情见对应标签。" />
          <div className="mt-4 grid grid-cols-2 gap-2">
            <Stat label="异常设备" value={devCounts.problems ?? 0} tone={(devCounts.problems ?? 0) > 0 ? 'text-warn' : ''} />
            <Stat
              label="缺驱动"
              value={devCounts.missing_drivers ?? 0}
              tone={(devCounts.missing_drivers ?? 0) > 0 ? 'text-bad' : ''}
            />
            <Stat label="7 天错误事件" value={errCounts.errors ?? 0} />
            <Stat
              label="异常关机"
              value={errCounts.unexpected_shutdowns ?? 0}
              tone={(errCounts.unexpected_shutdowns ?? 0) > 0 ? 'text-warn' : ''}
            />
          </div>
          <div className="mt-3 flex items-center gap-2 text-[11px] text-muted">
            <ShieldCheck size={13} className="text-ok" /> 只读采集，不上传任何数据
          </div>
        </Card>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ 设备
function DevicesTab({
  data,
  onRefresh,
  loading,
}: {
  data: sys.DevicesResult
  onRefresh: () => void
  loading: boolean
}) {
  const counts = data.counts || ({} as sys.DeviceCounts)
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="问题设备" value={counts.problems ?? 0} tone={(counts.problems ?? 0) > 0 ? 'text-warn' : ''} />
        <Stat label="缺驱动" value={counts.missing_drivers ?? 0} tone={(counts.missing_drivers ?? 0) > 0 ? 'text-bad' : ''} />
        <Stat label="已禁用" value={counts.disabled ?? 0} />
        <Stat label="其他问题" value={counts.other ?? 0} />
      </div>

      <Card className="p-5">
        <SectionHead
          title="设备管理器异常"
          desc="来自 Win32_PnPEntity；问题代码 28/1/18/39 通常表示缺驱动。"
          extra={
            <Button size="sm" variant="secondary" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
            </Button>
          }
        />
        {data.items.length ? (
          <div className="mt-4 space-y-2">
            {data.items.map((item, index) => (
              <div
                key={`${item.device_id}-${index}`}
                className="rounded-xl border border-line bg-bg/50 px-3 py-3"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Usb size={15} className={item.missing_driver ? 'text-bad' : 'text-warn'} />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink" title={item.name}>
                    {item.name}
                  </span>
                  {item.missing_driver ? <Chip tone="bad">缺驱动</Chip> : null}
                  {item.disabled ? <Chip tone="muted">已禁用</Chip> : null}
                  <Chip tone="warn">代码 {item.code}</Chip>
                </div>
                <p className="mt-1.5 text-[11px] text-muted">
                  {item.problem} · {item.class || '未分类'} · {item.manufacturer || '未知厂商'}
                </p>
                <p className="mt-0.5 truncate text-[10px] text-muted/70" title={item.device_id}>
                  {item.device_id}
                </p>
              </div>
            ))}
          </div>
        ) : (
          <div className="mt-4">
            <Empty
              title="没有发现异常设备"
              desc="设备管理器里没有黄色感叹号，驱动层目前正常。"
              action={
                <Button size="sm" variant="secondary" onClick={onRefresh} disabled={loading}>
                  <RefreshCw size={14} /> 重新检查
                </Button>
              }
            />
          </div>
        )}
      </Card>
    </div>
  )
}

// ------------------------------------------------------------------ 网络
function NetworkTab({
  data,
  onRefresh,
  loading,
}: {
  data: MachineNetwork
  onRefresh: () => void
  loading: boolean
}) {
  const adapters = data.adapters || []
  const up = data.counts?.up ?? adapters.filter((item) => /up/i.test(item.status)).length
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="网卡" value={data.counts?.total ?? adapters.length} />
        <Stat label="已连接" value={up} tone={up > 0 ? 'text-ok' : 'text-warn'} />
        <Stat label="WiFi" value={wifiLabel(data.wifi)} />
        <Stat label="主机名" value={data.hostname || '—'} />
      </div>

      <Card className="p-5">
        <SectionHead
          title="网卡与地址"
          desc="IP、网关、DNS 与 DHCP 状态。虚拟网卡会单独标注。"
          extra={
            <Button size="sm" variant="secondary" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
            </Button>
          }
        />
        <div className="mt-4 space-y-3">
          {adapters.length ? (
            adapters.map((adapter, index) => (
              <div key={`${adapter.mac}-${index}`} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Network size={15} className="text-accent" />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink" title={adapter.description}>
                    {adapter.name}
                  </span>
                  <StateChip status={adapter.status} />
                  {adapter.virtual ? <Chip tone="muted">虚拟</Chip> : null}
                </div>
                <p className="mt-1 truncate text-[11px] text-muted" title={adapter.description}>
                  {adapter.description}
                </p>
                <div className="mt-2 grid gap-1 text-[11px] text-muted sm:grid-cols-2">
                  <span>IPv4：{adapter.ipv4?.join(', ') || '—'}</span>
                  <span>网关：{adapter.gateway?.join(', ') || '—'}</span>
                  <span>DNS：{adapter.dns?.join(', ') || '—'}</span>
                  <span>
                    MAC：{adapter.mac || '—'} · {adapter.speed || '—'} · DHCP {adapter.dhcp ? '开' : '关'}
                  </span>
                </div>
              </div>
            ))
          ) : (
            <Empty title="未读取到网卡信息" />
          )}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="p-5">
          <SectionHead title="网络配置" desc="系统里保存的网络配置文件。" />
          <div className="mt-3 space-y-2">
            {(data.profiles || []).length ? (
              data.profiles!.map((profile, index) => (
                <div key={`${profile.name}-${index}`} className="flex items-center justify-between rounded-lg border border-line bg-bg/50 px-3 py-2 text-[11px]">
                  <span className="min-w-0 truncate font-medium text-ink" title={profile.name}>
                    {profile.name}
                  </span>
                  <span className="ml-3 shrink-0 text-muted">{profile.category || '—'}</span>
                </div>
              ))
            ) : (
              <p className="text-[11px] text-muted">没有读取到网络配置</p>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHead title="局域网邻居" desc="ARP/邻居表前 40 条，可用于定位打印机和网关。" />
          <div className="mt-3 max-h-72 space-y-1 overflow-y-auto">
            {(data.neighbors || []).length ? (
              data.neighbors!.slice(0, 40).map((item, index) => (
                <div key={`${item.ip}-${index}`} className="flex items-center justify-between rounded-lg px-2 py-1.5 text-[11px] odd:bg-line/30">
                  <span className="font-mono text-ink">{item.ip}</span>
                  <span className="ml-3 truncate font-mono text-muted" title={item.mac}>
                    {item.mac}
                  </span>
                  <span className="ml-3 shrink-0 text-muted">{item.state || '—'}</span>
                </div>
              ))
            ) : (
              <p className="text-[11px] text-muted">没有邻居记录</p>
            )}
          </div>
        </Card>
      </div>

      <p className="flex items-center gap-2 text-[11px] text-muted">
        <Globe2 size={13} className="text-accent" /> 网络信息来自本机网卡、IP 配置和邻居表，不发起外网扫描。
      </p>
    </div>
  )
}

// ------------------------------------------------------------------ 错误报告
function ErrorsTab({
  data,
  onRefresh,
  loading,
}: {
  data: sys.ErrorReportsResult
  onRefresh: () => void
  loading: boolean
}) {
  const counts = data.counts || ({} as sys.ErrorCounts)
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="事件" value={counts.events ?? 0} />
        <Stat label="错误" value={counts.errors ?? 0} tone={(counts.errors ?? 0) > 0 ? 'text-warn' : ''} />
        <Stat label="严重" value={counts.critical ?? 0} tone={(counts.critical ?? 0) > 0 ? 'text-bad' : ''} />
        <Stat label="WER 报告" value={counts.wer ?? 0} />
        <Stat label="内存转储" value={counts.dumps ?? 0} tone={(counts.dumps ?? 0) > 0 ? 'text-warn' : ''} />
        <Stat
          label="异常关机"
          value={counts.unexpected_shutdowns ?? 0}
          tone={(counts.unexpected_shutdowns ?? 0) > 0 ? 'text-warn' : ''}
        />
      </div>

      <Card className="p-5">
        <SectionHead
          title="高频错误来源"
          desc="按 provider + 事件 ID 聚合，先处理反复出现的来源。"
          extra={
            <Button size="sm" variant="secondary" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
            </Button>
          }
        />
        <div className="mt-4 space-y-2">
          {data.top_sources.length ? (
            data.top_sources.map((item) => (
              <div key={`${item.provider}-${item.id}`} className="rounded-xl border border-line bg-bg/50 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <AlertTriangle size={14} className={item.level.includes('严重') ? 'text-bad' : 'text-warn'} />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink" title={item.provider}>
                    {item.provider || '未知来源'}
                  </span>
                  <Chip tone="muted">ID {item.id}</Chip>
                  <Chip tone={item.count >= 5 ? 'bad' : 'warn'}>{item.count} 次</Chip>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted" title={item.sample}>
                  {item.sample || '无摘要'}
                </p>
                <p className="mt-0.5 text-[10px] text-muted/70">最近：{item.last || '—'}</p>
              </div>
            ))
          ) : (
            <Empty title="没有聚合出错误来源" desc="最近 7 天系统/应用日志没有 Level 1/2 事件。" />
          )}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="p-5">
          <SectionHead title="内存转储" desc="minidump 文件，蓝屏分析的第一手资料。" />
          <div className="mt-3 space-y-2">
            {data.dumps.length ? (
              data.dumps.map((item) => (
                <div key={item.name} className="flex items-center justify-between rounded-lg border border-line bg-bg/50 px-3 py-2 text-[11px]">
                  <span className="min-w-0 truncate font-mono text-ink" title={item.name}>
                    {item.name}
                  </span>
                  <span className="ml-3 shrink-0 text-muted">
                    {fmtBytes(item.size)} · {item.time}
                  </span>
                </div>
              ))
            ) : (
              <p className="text-[11px] text-muted">没有 minidump</p>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHead title="异常关机" desc="事件 41 / 1001 / 6008，最近 30 天。" />
          <div className="mt-3 space-y-2">
            {data.unexpected_shutdowns.length ? (
              data.unexpected_shutdowns.map((item, index) => (
                <div key={`${item.time}-${index}`} className="rounded-lg border border-line bg-bg/50 px-3 py-2">
                  <div className="flex items-center justify-between text-[11px] text-muted">
                    <span className="font-mono">ID {item.id}</span>
                    <span>{item.time}</span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-muted" title={item.message}>
                    {item.message || '无描述'}
                  </p>
                </div>
              ))
            ) : (
              <p className="text-[11px] text-muted">没有异常关机记录</p>
            )}
          </div>
        </Card>
      </div>

      <Card className="p-5">
        <SectionHead title="WER 崩溃报告" desc="Windows 错误报告归档，按应用和签名聚合。" />
        <div className="mt-3 space-y-2">
          {data.wer.length ? (
            data.wer.map((item, index) => (
              <div key={`${item.folder}-${index}`} className="rounded-lg border border-line bg-bg/50 px-3 py-2">
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="font-medium text-ink">{item.app || '未知应用'}</span>
                  <Chip tone="muted">{item.type || '—'}</Chip>
                  <span className="ml-auto text-muted">{item.time}</span>
                </div>
                {item.signature ? (
                  <p className="mt-1 truncate font-mono text-[10px] text-muted/80" title={item.signature}>
                    {item.signature}
                  </p>
                ) : null}
              </div>
            ))
          ) : (
            <p className="text-[11px] text-muted">没有 WER 报告</p>
          )}
        </div>
      </Card>

      <Card className="p-5">
        <SectionHead title="最近错误事件" desc="System / Application 日志，最多 60 条。" />
        <div className="mt-3 max-h-96 space-y-1 overflow-y-auto">
          {data.events.length ? (
            data.events.slice(0, 60).map((item, index) => (
              <div key={`${item.time}-${index}`} className="rounded-lg px-2 py-1.5 text-[11px] odd:bg-line/30">
                <div className="flex items-center gap-2 text-muted">
                  <span className="font-mono">{item.time}</span>
                  <Chip tone={item.level.includes('严重') ? 'bad' : 'warn'}>{item.level || '—'}</Chip>
                  <span className="min-w-0 flex-1 truncate" title={item.provider}>
                    {item.provider}
                  </span>
                  <span className="shrink-0 font-mono">ID {item.id}</span>
                </div>
                <p className="mt-0.5 line-clamp-2 text-muted" title={item.message}>
                  {item.message || '无描述'}
                </p>
              </div>
            ))
          ) : (
            <p className="text-[11px] text-muted">没有错误事件</p>
          )}
        </div>
      </Card>
    </div>
  )
}

// ------------------------------------------------------------------ 优化建议
function AdviceTab({
  data,
  navigate,
  onRefresh,
  loading,
}: {
  data: sys.OptimizationAdvice
  navigate: (path: string) => void
  onRefresh: () => void
  loading: boolean
}) {
  const p = data.profile
  const [toast, setToast] = useState('')
  const [busy, setBusy] = useState('')

  async function openTool(item: sys.OptimizationRecommendation) {
    if (!item.tool) return
    setBusy(item.id)
    setToast('')
    try {
      const res = await sys.openSystemTool(item.tool)
      setToast(res?.ok ? `已打开${res.label || TOOL_LABELS[item.tool] || '系统工具'}` : res?.error || '打开失败')
    } catch (err) {
      setToast(msg(err))
    } finally {
      setBusy('')
      setTimeout(() => setToast(''), 3200)
    }
  }

  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-emerald-600 via-teal-700 to-cyan-800 p-6 text-white shadow-lift">
        <div className="absolute -right-10 -top-20 h-56 w-56 rounded-full bg-white/10 blur-3xl" />
        <div className="relative flex flex-wrap items-start justify-between gap-6">
          <div>
            <div className="flex items-center gap-2 text-[11px] font-medium text-white/70">
              <HeartPulse size={13} /> 电脑定位与开荒建议
            </div>
            <h2 className="mt-2 text-2xl font-semibold tracking-tight">{p.label}</h2>
            <p className="mt-1 text-xs text-white/75">
              {p.cpu.name || '未知 CPU'} · {p.memory_gb ? `${p.memory_gb} GB 内存` : '内存未知'} ·{' '}
              {p.ssd ? 'SSD' : '机械盘'} · {p.discrete_gpu ? '独显' : '核显/集显'}
            </p>
            <p className="mt-1 text-[11px] text-white/60">
              {p.os.caption} · Build {p.os.build} · {p.power_plan || '电源计划未知'} · 启动项 {p.startup_count}
            </p>
          </div>
          <div className="flex items-center gap-4">
            <div className="grid h-24 w-24 place-items-center rounded-full border-4 border-white/20 bg-white/10 backdrop-blur">
              <div className="text-center">
                <div className="text-2xl font-bold leading-none">{p.score}</div>
                <div className="mt-1 text-[10px] text-white/70">整机分</div>
              </div>
            </div>
            <Button
              size="sm"
              variant="secondary"
              className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
              onClick={onRefresh}
              disabled={loading}
            >
              <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 重新评估
            </Button>
          </div>
        </div>
      </section>

      {toast ? (
        <div className="rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div>
      ) : null}

      <Card className="p-5">
        <SectionHead title="优先建议" desc="只给建议，不自动改设置；按钮可打开系统工具、跳到对应页面，或在软件库查找可用程序。" />
        <div className="mt-4 space-y-2">
          {data.recommendations.map((item) => (
            <div key={item.id} className="rounded-xl border border-line bg-bg/50 px-3 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <Sparkles size={14} className="text-accent" />
                <span className="min-w-0 flex-1 text-xs font-semibold text-ink">{item.title}</span>
                <Chip tone={RISK_TONE[item.risk] || 'muted'}>{RISK_LABEL[item.risk] || item.risk}</Chip>
                {item.kind === 'tool' ? <Chip tone="accent">可执行</Chip> : <Chip tone="muted">人工</Chip>}
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-muted">{item.detail}</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {item.page ? (
                  <Button size="sm" variant="soft" className="h-7 px-2 text-[11px]" onClick={() => navigate(item.page!)}>
                    查看详情
                  </Button>
                ) : null}
                {item.tool ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => openTool(item)}
                    disabled={busy === item.id}
                  >
                    {busy === item.id ? <Spinner className="h-3 w-3" /> : <Wrench size={12} />}
                    打开{TOOL_LABELS[item.tool] || '系统工具'}
                  </Button>
                ) : null}
                {item.software_query ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => navigate(`/software?q=${encodeURIComponent(item.software_query!)}`)}
                  >
                    软件库查找「{item.software_query}」
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Card className="p-5">
        <SectionHead title="开荒清单" desc="交付或重装后的标准核对项。" />
        <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
          {data.checklist.map((item) => (
            <div key={item.id} className="rounded-xl border border-line bg-bg/50 px-3 py-2.5">
              <div className="flex items-center gap-2">
                <Wrench size={13} className="text-accent" />
                <span className="text-xs font-medium text-ink">{item.title}</span>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-muted">{item.detail}</p>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="异常设备" value={data.devices?.counts?.problems ?? 0} />
        <Stat label="缺驱动" value={data.devices?.counts?.missing_drivers ?? 0} />
        <Stat label="7 天错误" value={data.errors?.errors ?? 0} />
        <Stat label="异常关机" value={data.errors?.unexpected_shutdowns ?? 0} />
      </div>
    </div>
  )
}

function wifiLabel(wifi?: { ssid: string; state: string }): string {
  if (!wifi) return '未连接'
  if (wifi.ssid) return wifi.ssid
  const state = (wifi.state || '').toLowerCase()
  if (state.includes('connect') && !state.includes('disconnect')) return '已连接'
  if (state.includes('disconnect')) return '未连接'
  return wifi.state || '未连接'
}

function fmtUptime(seconds?: number): string {
  if (!seconds || seconds <= 0) return '—'
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  if (days > 0) return `${days} 天 ${hours} 小时`
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours} 小时 ${minutes} 分`
}
