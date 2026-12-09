import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { FolderOpen, RefreshCw, ScanLine, Sparkles } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, SectionHead, Select, Spinner } from '../../components/ui'

export function ScanTab() {
  const [devices, setDevices] = useState<api.ScanDevice[]>([])
  const [checks, setChecks] = useState<api.ScanCheck[]>([])
  const [config, setConfig] = useState<api.ScanConfigResult['config'] | null>(null)
  const [deviceId, setDeviceId] = useState('')
  const [dpi, setDpi] = useState(300)
  const [color, setColor] = useState<'color' | 'gray' | 'bw'>('color')
  const [format, setFormat] = useState<'pdf' | 'png' | 'jpg'>('pdf')
  const [pages, setPages] = useState(1)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.scanRun>> | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [dev, diag, cfg] = await Promise.all([api.scanDevices(), api.scanDiagnostics(), api.scanConfig()])
      if (dev?.ok) {
        setDevices(dev.devices || [])
        const preferred = dev.devices?.find((item) => item.scannable)?.id || dev.devices?.[0]?.id || ''
        setDeviceId((prev) => prev || preferred)
      }
      if (diag?.ok) setChecks(diag.checks || [])
      if (cfg?.ok) setConfig(cfg.config || null)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function runScan() {
    if (!deviceId) {
      setToast('请选择扫描设备')
      return
    }
    setRunning(true)
    setToast('')
    setResult(null)
    try {
      const res = await api.scanRun({ device_id: deviceId, dpi, color, format, pages, duplex: false })
      setResult(res)
      setToast(res.ok ? `扫描完成：${res.files?.length || 0} 个文件` : res.error || '扫描失败')
    } catch (err) {
      setToast(msg(err))
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="扫描" desc="WIA 设备、诊断、扫描配置与扫描到文件夹。" />
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" onClick={load}>
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => api.scanOpenFolder().catch(() => null)}
          >
            <FolderOpen size={14} /> 打开输出目录
          </Button>
          <Button size="sm" variant="primary" onClick={runScan} disabled={running || !deviceId}>
            {running ? <Spinner className="h-3 w-3" /> : <ScanLine size={14} />} 开始扫描
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        <Card className="p-5">
          <SectionHead title="扫描设备" desc={config?.output_dir ? `输出目录：${config.output_dir}` : '选择一台 WIA 设备。'} />
          <div className="mt-3 space-y-2">
            {devices.map((device) => (
              <button
                key={device.id}
                onClick={() => setDeviceId(device.id)}
                className={cn(
                  'w-full rounded-xl border p-3 text-left transition-colors',
                  deviceId === device.id ? 'border-accent/50 bg-accent-soft/60' : 'border-line bg-bg/50 hover:border-accent/30',
                )}
              >
                <div className="flex items-center gap-2">
                  <ScanLine size={14} className="text-accent" />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink">{device.name}</span>
                  <Chip tone={device.scannable ? 'ok' : 'warn'}>{device.scannable ? '可扫描' : '不可用'}</Chip>
                </div>
                <p className="mt-1 truncate text-[10px] text-muted">
                  {device.kind} · {device.source} {device.port ? `· ${device.port}` : ''}
                </p>
              </button>
            ))}
            {!devices.length && !loading ? (
              <p className="rounded-xl border border-dashed border-line py-8 text-center text-xs text-muted">
                没有检测到扫描设备
              </p>
            ) : null}
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Labeled label="分辨率">
              <Select value={dpi} onChange={(event) => setDpi(Number(event.target.value))}>
                {[150, 200, 300, 600].map((value) => <option key={value} value={value}>{value} dpi</option>)}
              </Select>
            </Labeled>
            <Labeled label="色彩">
              <Select value={color} onChange={(event) => setColor(event.target.value as typeof color)}>
                <option value="color">彩色</option>
                <option value="gray">灰度</option>
                <option value="bw">黑白</option>
              </Select>
            </Labeled>
            <Labeled label="格式">
              <Select value={format} onChange={(event) => setFormat(event.target.value as typeof format)}>
                <option value="pdf">PDF</option>
                <option value="png">PNG</option>
                <option value="jpg">JPG</option>
              </Select>
            </Labeled>
            <Labeled label="页数">
              <Select value={pages} onChange={(event) => setPages(Number(event.target.value))}>
                {[1, 2, 3, 5, 10].map((value) => <option key={value} value={value}>{value} 页</option>)}
              </Select>
            </Labeled>
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-5">
            <SectionHead title="扫描诊断" desc="服务、设备与文件夹共享状态。" />
            <div className="mt-3 space-y-1.5">
              {checks.map((check) => (
                <div key={check.name} className="rounded-lg border border-line bg-bg/50 px-2.5 py-2">
                  <div className="flex items-center gap-1.5">
                    <Chip tone={check.status === 'PASS' ? 'ok' : check.status === 'WARN' ? 'warn' : 'bad'}>{check.status}</Chip>
                    <span className="text-[11px] font-medium text-ink">{check.name}</span>
                  </div>
                  <p className="mt-1 text-[10px] leading-relaxed text-muted">{check.detail}</p>
                </div>
              ))}
              {!checks.length ? <p className="py-4 text-center text-[11px] text-muted">尚未运行诊断</p> : null}
            </div>
          </Card>

          {result?.ok ? (
            <Card className="p-5">
              <SectionHead title="扫描结果" desc={`${result.pages || 0} 页 · ${result.format || ''}`} />
              <div className="mt-3 space-y-1">
                {(result.files || []).map((file) => (
                  <button
                    key={file}
                    onClick={() => api.openLocalFile(file).catch(() => null)}
                    className="flex w-full items-center gap-2 rounded-lg border border-line bg-bg/50 px-2.5 py-2 text-left hover:border-accent/40"
                  >
                    <Sparkles size={12} className="text-accent" />
                    <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ink">{file}</span>
                  </button>
                ))}
              </div>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  )
}

function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[10px] font-medium text-muted">{label}</span>
      {children}
    </label>
  )
}
