import { useState } from 'react'
import { Activity, MonitorSmartphone, Play, Server } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Input, SectionHead, Spinner } from '../../components/ui'

export function RemoteTab() {
  const [hostsText, setHostsText] = useState('')
  const [user, setUser] = useState('')
  const [password, setPassword] = useState('')
  const [port, setPort] = useState('5985')
  const [result, setResult] = useState<api.RemoteBatchDiagResult | null>(null)
  const [asset, setAsset] = useState<Awaited<ReturnType<typeof api.remoteBatchAsset>> | null>(null)
  const [loading, setLoading] = useState('')
  const [error, setError] = useState('')

  function parseHosts(): api.RemoteHostInfo[] {
    return hostsText
      .split(/[\n,;]+/)
      .map((item) => item.trim())
      .filter(Boolean)
      .map((host) => ({ host, user: user.trim(), password, port: Number(port) || 5985 }))
  }

  async function run(kind: 'diag' | 'asset') {
    const hosts = parseHosts()
    if (!hosts.length) {
      setError('请先填写至少一个主机地址')
      return
    }
    setLoading(kind)
    setError('')
    try {
      if (kind === 'diag') {
        const res = await api.remoteBatchDiagnosis(hosts, 5)
        setResult(res)
        if (!res.ok) setError(res.errors?.join('；') || '批量诊断失败')
      } else {
        const res = await api.remoteBatchAsset(hosts, 5)
        setAsset(res)
      }
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading('')
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="远程运维" desc="通过 WinRM 对多台电脑做只读诊断和资产盘点。目标机需要已经开启 WinRM。" />
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" onClick={() => run('asset')} disabled={Boolean(loading)}>
            {loading === 'asset' ? <Spinner className="h-3 w-3" /> : <Server size={14} />} 资产盘点
          </Button>
          <Button size="sm" variant="primary" onClick={() => run('diag')} disabled={Boolean(loading)}>
            {loading === 'diag' ? <Spinner className="h-3 w-3" /> : <Play size={14} />} 批量诊断
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}

      <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
        <Card className="p-5">
          <SectionHead title="目标主机" desc="每行一个 IP 或主机名，也支持逗号分隔。" />
          <textarea
            value={hostsText}
            onChange={(event) => setHostsText(event.target.value)}
            rows={7}
            placeholder={'192.168.1.20\n192.168.1.21\nPC-FINANCE'}
            className="mt-3 w-full resize-y rounded-xl border border-line bg-bg px-3 py-2 font-mono text-xs text-ink outline-none focus:border-accent/60"
          />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Input value={user} onChange={(event) => setUser(event.target.value)} placeholder="域\\用户（可选）" />
            <Input value={password} onChange={(event) => setPassword(event.target.value)} type="password" placeholder="密码（可选）" />
            <Input value={port} onChange={(event) => setPort(event.target.value)} placeholder="WinRM 端口" className="col-span-2" />
          </div>
          <p className="mt-2 text-[10px] leading-relaxed text-muted">
            凭据只用于本次 WinRM 连接，不会写入日志。内网机器需已启用 WinRM 与网络发现。
          </p>
        </Card>

        <Card className="p-5">
          <SectionHead title="诊断结果" desc={result ? `${result.reachable}/${result.total} 台可达 · ${result.elapsed_s}s` : '等待执行'} />
          <div className="mt-3 space-y-2">
            {result?.results?.map((item) => (
              <div key={item.host} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <MonitorSmartphone size={13} className="text-accent" />
                  <span className="font-mono text-[11px] font-semibold text-ink">{item.host}</span>
                  <Chip tone={item.reachable ? 'ok' : 'bad'}>{item.reachable ? '可达' : '不可达'}</Chip>
                  {item.score != null ? <Chip tone={item.score >= 80 ? 'ok' : item.score >= 50 ? 'warn' : 'bad'}>{item.score} 分</Chip> : null}
                  {item.diagnosis_ok ? <Chip tone="accent">已诊断</Chip> : null}
                </div>
                <ul className="mt-1.5 space-y-0.5">
                  {(item.details || []).slice(0, 5).map((detail, index) => (
                    <li key={index} className="text-[10px] leading-relaxed text-muted">· {detail}</li>
                  ))}
                </ul>
                {item.diagnosis_error ? <p className="mt-1 text-[10px] text-bad">{item.diagnosis_error}</p> : null}
              </div>
            ))}
            {!result?.results?.length ? (
              <p className="rounded-xl border border-dashed border-line py-10 text-center text-xs text-muted">
                填写主机后点击「批量诊断」
              </p>
            ) : null}
          </div>

          {asset ? (
            <div className="mt-4 border-t border-line pt-3">
              <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink">
                <Activity size={13} className="text-accent" /> 资产结果
              </div>
              <pre className="max-h-56 overflow-auto rounded-xl border border-line bg-bg p-3 font-mono text-[10px] leading-relaxed text-muted">
                {JSON.stringify(asset, null, 2)}
              </pre>
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  )
}
