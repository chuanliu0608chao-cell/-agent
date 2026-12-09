import { useCallback, useEffect, useState } from 'react'
import { Link2, Network, RefreshCw, Share2, Wifi } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Input, SectionHead, Spinner } from '../../components/ui'

export function ShareTab() {
  const [devices, setDevices] = useState<api.DiscoveredDevice[]>([])
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [results, setResults] = useState<api.ConnectResult[]>([])
  const [ips, setIps] = useState<string[]>([])
  const [manualHost, setManualHost] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  const discover = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.discoverPrinters()
      if (res.ok) {
        setDevices(res.devices || [])
        setSelected(new Set((res.devices || []).map((item) => item.ip)))
      } else {
        setError(res.error || '发现打印机失败')
      }
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    discover()
    api.localPrinterIps().then((res) => res.ok && setIps(res.ips || [])).catch(() => undefined)
  }, [discover])

  function flash(text: string) {
    setToast(text)
    setTimeout(() => setToast(''), 3600)
  }

  async function connectSelected() {
    if (!selected.size) return
    setLoading(true)
    try {
      const res = await api.connectBatch(devices, Array.from(selected))
      if (res.ok) {
        setResults(res.results || [])
        flash(`批量接入完成：成功 ${res.success ?? 0}/${res.total ?? 0}`)
      } else {
        setError(res.error || '连接失败')
      }
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }

  async function enumerate(host: string) {
    const res = await api.probeShares(host).catch(() => null)
    if (res?.ok) {
      setDevices((prev) =>
        prev.map((item) => (item.ip === host ? { ...item, print_shares: res.shares || [] } : item)),
      )
      flash(`\\${host} 共享：${(res.shares || []).join('、') || '无'}`)
    } else {
      flash(res?.error || '枚举共享失败')
    }
  }

  function toggle(ip: string) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(ip)) next.delete(ip)
      else next.add(ip)
      return next
    })
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="共享接入" desc="发现局域网共享打印机，按设备批量连接；连接前需确认。" />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={discover} disabled={loading}>
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 重新发现
          </Button>
          <Button size="sm" variant="primary" onClick={connectSelected} disabled={loading || !selected.size}>
            <Link2 size={14} /> 连接选中（{selected.size}）
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <Card className="p-5">
          <SectionHead title="发现结果" desc="SSDP / ARP / 端口探测与共享枚举。" />
          <div className="mt-3 space-y-2">
            {devices.map((device) => (
              <div
                key={device.ip}
                className={cn(
                  'rounded-xl border p-3 transition-colors',
                  selected.has(device.ip) ? 'border-accent/50 bg-accent-soft/40' : 'border-line bg-bg/50',
                )}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => toggle(device.ip)}
                    className={cn(
                      'grid h-5 w-5 place-items-center rounded border text-[10px]',
                      selected.has(device.ip) ? 'border-accent bg-accent text-white' : 'border-line text-transparent',
                    )}
                  >
                    ✓
                  </button>
                  <Wifi size={14} className="text-accent" />
                  <span className="font-mono text-xs font-semibold text-ink">{device.ip}</span>
                  {device.confidence_label ? <Chip tone="muted">{device.confidence_label}</Chip> : null}
                  {device.needs_credentials ? <Chip tone="warn">需要凭据</Chip> : null}
                  <Button size="sm" variant="ghost" className="ml-auto" onClick={() => enumerate(device.ip)}>
                    枚举共享
                  </Button>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {(device.print_shares || []).map((share) => (
                    <Chip key={share} tone="ok">
                      \\{device.ip}\{share}
                    </Chip>
                  ))}
                  {!device.print_shares?.length ? (
                    <span className="text-[10px] text-muted">{device.share_error || '未发现共享打印机'}</span>
                  ) : null}
                </div>
                {device.sources?.length ? (
                  <p className="mt-1 text-[10px] text-muted">来源：{device.sources.join(' / ')}</p>
                ) : null}
              </div>
            ))}
            {!devices.length && !loading ? (
              <p className="rounded-xl border border-dashed border-line py-8 text-center text-xs text-muted">
                没有发现共享打印机
              </p>
            ) : null}
            {loading ? (
              <div className="flex items-center gap-2 text-xs text-muted"><Spinner /> 探测中…</div>
            ) : null}
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-5">
            <SectionHead title="手动连接" desc="已知共享路径时直接输入主机地址。" />
            <div className="mt-3 flex gap-2">
              <Input value={manualHost} onChange={(event) => setManualHost(event.target.value)} placeholder="192.168.1.20" />
              <Button size="sm" variant="secondary" onClick={() => manualHost && enumerate(manualHost.trim())}>
                探测
              </Button>
            </div>
            <p className="mt-2 text-[10px] leading-relaxed text-muted">
              若共享需要账号密码，请先在 Windows 凭据管理器写入，或使用远程运维页处理。
            </p>
          </Card>

          <Card className="p-5">
            <SectionHead title="本机网段" desc="用于快速判断打印机连接在哪个网段。" />
            <div className="mt-3 flex flex-wrap gap-1">
              {ips.length ? ips.map((ip) => <Chip key={ip} tone="muted">{ip}</Chip>) : <span className="text-[11px] text-muted">读取中…</span>}
            </div>
          </Card>

          {results.length ? (
            <Card className="p-5">
              <SectionHead title="连接结果" desc="逐台设备的状态与建议。" />
              <div className="mt-3 space-y-2">
                {results.map((item, index) => (
                  <div key={`${item.ip}-${index}`} className="rounded-xl border border-line bg-bg/50 p-3">
                    <div className="flex items-center gap-2">
                      <Network size={13} className="text-accent" />
                      <span className="font-mono text-[11px] text-ink">{item.label || item.ip}</span>
                      <Chip tone={item.status === 'ok' || item.status === 'connected' ? 'ok' : 'bad'}>{item.status_label || item.status}</Chip>
                    </div>
                    {item.advice ? <p className="mt-1 text-[10px] leading-relaxed text-muted">{item.advice}</p> : null}
                  </div>
                ))}
              </div>
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  )
}
