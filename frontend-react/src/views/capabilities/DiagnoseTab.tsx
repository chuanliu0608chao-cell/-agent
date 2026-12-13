import { useCallback, useEffect, useState } from 'react'
import { Activity, AlertTriangle, Check, Copy, HardDriveDownload, HeartPulse, Play, ShieldCheck } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, copyText, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, SectionHead, Spinner } from '../../components/ui'

type Running = '' | 'diagnosis' | 'checkup' | 'system' | 'bsod'

const VERDICT_LABEL: Record<string, string> = {
  pass: '通过', warn: '警告', fail: '失败', unknown: '未知', info: '信息',
}

/** 把诊断结果拼成纯文本，方便贴到微信/工单里。 */
function buildDiagnosisText(d: api.DiagnosisResult): string {
  const lines: string[] = []
  const layers = d.layers || []
  const cnt = { PASS: 0, WARN: 0, FAIL: 0, UNKNOWN: 0 } as Record<string, number>
  layers.forEach((l) => { const k = String(l.verdict || '').toUpperCase(); cnt[k] = (cnt[k] || 0) + 1 })
  lines.push('【PrinterAgent 诊断报告】')
  lines.push(`时间：${d.timestamp ? new Date(d.timestamp).toLocaleString('zh-CN') : new Date().toLocaleString('zh-CN')}`)
  lines.push(`总体：${d.overall}（通过 ${cnt.PASS} / 警告 ${cnt.WARN} / 失败 ${cnt.FAIL}${cnt.UNKNOWN ? ` / 未知 ${cnt.UNKNOWN}` : ''}）`)
  lines.push(`环境：打印机 ${d.summary?.printers ?? 0} · 驱动 ${d.summary?.drivers ?? 0} · 端口 ${d.summary?.ports ?? 0} · 队列 ${d.summary?.jobs ?? 0}`)
  lines.push(`耗时：${d.elapsed_ms} ms`)
  lines.push('')
  layers.forEach((layer, index) => {
    const label = VERDICT_LABEL[String(layer.verdict || '').toLowerCase()] || String(layer.verdict || '信息')
    lines.push(`${index + 1}. [${label}] ${layer.name}`)
    if (layer.detail) lines.push(`   现象：${layer.detail}`)
    if (layer.suggestion?.step) lines.push(`   建议：${layer.suggestion.step}`)
    if (layer.suggestion?.action_name) lines.push(`   处置动作：${layer.suggestion.action_name}`)
  })
  if (!layers.length) lines.push('（没有发现异常项）')
  lines.push('')
  lines.push('—— 由 PrinterAgent 生成，处置前请核对现场。')
  return lines.join('\n')
}

const VERDICT: Record<string, { tone: 'ok' | 'warn' | 'bad' | 'muted'; label: string }> = {
  pass: { tone: 'ok', label: '通过' },
  warn: { tone: 'warn', label: '警告' },
  fail: { tone: 'bad', label: '失败' },
  unknown: { tone: 'warn', label: '未知' },
  info: { tone: 'muted', label: '信息' },
}
const verdictOf = (v?: string) => VERDICT[String(v || '').toLowerCase()] || VERDICT.info

export function DiagnoseTab() {
  const [diagnosis, setDiagnosis] = useState<api.DiagnosisResult | null>(null)
  const [checkup, setCheckup] = useState<api.CheckupResult | null>(null)
  const [system, setSystem] = useState<api.SystemCheckupResult | null>(null)
  const [bsod, setBsod] = useState<Awaited<ReturnType<typeof api.bsodScan>> | null>(null)
  const [running, setRunning] = useState<Running>('')
  const [active, setActive] = useState<Running>('diagnosis')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  const copyReport = useCallback(async () => {
    if (!diagnosis) return
    const ok = await copyText(buildDiagnosisText(diagnosis))
    setCopied(ok)
    if (!ok) setError('复制失败：当前环境不允许访问剪贴板，请改用「导出报告」保存为文件。')
    window.setTimeout(() => setCopied(false), 2200)
  }, [diagnosis])

  const run = useCallback(async (kind: Running, fn: () => Promise<unknown>) => {
    setRunning(kind)
    setActive(kind)
    setError('')
    try {
      await fn()
    } catch (err) {
      setError(msg(err))
    } finally {
      setRunning('')
    }
  }, [])

  useEffect(() => {
    run('diagnosis', async () => {
      const res = await api.runDiagnosis('printer_host')
      if (res.ok) setDiagnosis(res)
      else setError(res.error || '诊断失败')
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="智能诊断" desc="八层判定：服务、端口、驱动、队列、网络、权限与策略，逐层给出证据。" />
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="primary"
            disabled={Boolean(running)}
            onClick={() =>
              run('diagnosis', async () => {
                const res = await api.runDiagnosis('printer_host')
                if (res.ok) setDiagnosis(res)
                else throw new Error(res.error || '诊断失败')
              })
            }
          >
            {running === 'diagnosis' ? <Spinner className="h-3 w-3" /> : <HeartPulse size={14} />} 重新诊断
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={Boolean(running)}
            onClick={() =>
              run('checkup', async () => {
                const res = await api.runCheckup()
                if (res.ok && res.result) setCheckup(res.result)
                else throw new Error(res.error || '打印体检失败')
              })
            }
          >
            {running === 'checkup' ? <Spinner className="h-3 w-3" /> : <ShieldCheck size={14} />} 打印体检
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={Boolean(running)}
            onClick={() =>
              run('system', async () => {
                const res = await api.systemCheckup(7)
                if (res.ok) setSystem(res)
                else throw new Error('系统体检失败')
              })
            }
          >
            {running === 'system' ? <Spinner className="h-3 w-3" /> : <Activity size={14} />} 系统体检
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={Boolean(running)}
            onClick={() =>
              run('bsod', async () => {
                const res = await api.bsodScan(4)
                setBsod(res)
                if (!res.ok) throw new Error(res.error || '蓝屏读取失败')
              })
            }
          >
            {running === 'bsod' ? <Spinner className="h-3 w-3" /> : <HardDriveDownload size={14} />} 蓝屏分析
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}

      {active === 'diagnosis' && diagnosis ? (
        <Card className="p-5">
          {(() => {
            const layers = diagnosis.layers || []
            const cnt: Record<string, number> = { PASS: 0, WARN: 0, FAIL: 0, UNKNOWN: 0 }
            layers.forEach((l) => { const k = String(l.verdict || '').toUpperCase(); cnt[k] = (cnt[k] || 0) + 1 })
            const ov = String(diagnosis.overall || '').toLowerCase()
            return (
              <div className="flex flex-wrap items-center gap-2">
                <Chip tone={ov === 'pass' ? 'ok' : ov === 'fail' ? 'bad' : 'warn'}>
                  总体：{diagnosis.overall}
                </Chip>
                <Chip tone="ok">通过 {cnt.PASS}</Chip>
                <Chip tone="warn">警告 {cnt.WARN}</Chip>
                <Chip tone="bad">失败 {cnt.FAIL}</Chip>
                {cnt.UNKNOWN ? <Chip tone="muted">未知 {cnt.UNKNOWN}</Chip> : null}
                <Chip tone="muted">打印机 {diagnosis.summary?.printers ?? 0}</Chip>
                <Chip tone="muted">驱动 {diagnosis.summary?.drivers ?? 0}</Chip>
                <Chip tone="muted">端口 {diagnosis.summary?.ports ?? 0}</Chip>
                <Chip tone="muted">队列 {diagnosis.summary?.jobs ?? 0}</Chip>
                <button
                  onClick={copyReport}
                  className="ml-auto inline-flex items-center gap-1 rounded-lg border border-line bg-card px-2 py-1 text-[11px] text-muted transition-colors hover:border-accent/40 hover:text-accent"
                  title="把本次诊断结果复制成纯文本，可直接粘贴到聊天或工单"
                >
                  {copied ? <Check size={12} /> : <Copy size={12} />}
                  {copied ? '已复制' : '复制报告'}
                </button>
                <span className="text-[11px] text-muted">{diagnosis.elapsed_ms} ms</span>
              </div>
            )
          })()}
          <div className="mt-4 space-y-2">
            {diagnosis.layers?.map((layer) => {
              const verdict = verdictOf(layer.verdict)
              const bar = verdict.tone === 'ok' ? 'border-l-[3px] border-l-emerald-500'
                : verdict.tone === 'warn' ? 'border-l-[3px] border-l-amber-500'
                  : verdict.tone === 'bad' ? 'border-l-[3px] border-l-rose-500'
                    : 'border-l-[3px] border-l-slate-400'
              return (
                <div key={`${layer.name}-${layer.id}`} className={cn('rounded-xl border border-line bg-bg/50 p-3 pl-4', bar)}>
                  <div className="flex items-center gap-2">
                    <Chip tone={verdict.tone}>{verdict.label}</Chip>
                    <span className="text-xs font-semibold text-ink">{layer.name}</span>
                    {layer.suggestion?.action_name ? (
                      <span className="ml-auto text-[11px] text-accent">{layer.suggestion.action_name}</span>
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-muted">{layer.detail}</p>
                  {layer.suggestion?.step ? (
                    <p className="mt-1 text-[11px] leading-relaxed text-muted/80">建议：{layer.suggestion.step}</p>
                  ) : null}
                </div>
              )
            })}
            {!diagnosis.layers?.length ? <p className="py-6 text-center text-xs text-muted">没有发现异常项</p> : null}
          </div>
        </Card>
      ) : null}

      {active === 'checkup' && checkup ? (
        <Card className="p-5">
          <SectionHead title="打印体检" desc="本地打印闭环：依赖服务、驱动与队列。" />
          {(() => {
            const groups = [['local', '本机打印'], ['deps', '依赖服务'], ['drivers', '驱动']] as const
            const all = groups.flatMap(([k]) => checkup[k] || [])
            const cnt: Record<string, number> = { PASS: 0, WARN: 0, FAIL: 0, UNKNOWN: 0 }
            all.forEach((it) => { const k = String(it.status || '').toUpperCase(); cnt[k] = (cnt[k] || 0) + 1 })
            return (
              <>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <Chip tone="ok">通过 {cnt.PASS}</Chip>
                  <Chip tone="warn">警告 {cnt.WARN}</Chip>
                  <Chip tone="bad">失败 {cnt.FAIL}</Chip>
                  {cnt.UNKNOWN ? <Chip tone="muted">未知 {cnt.UNKNOWN}</Chip> : null}
                </div>
                <div className="mt-3 grid gap-3 md:grid-cols-3">
                  {groups.map(([key, title]) => (
                    <div key={key} className="space-y-1.5">
                      <div className="text-[11px] font-semibold tracking-wide text-muted">{title}</div>
                      {(checkup[key] || []).map((item) => {
                        const v = verdictOf(item.status)
                        const bar = v.tone === 'ok' ? 'border-l-emerald-500'
                          : v.tone === 'warn' ? 'border-l-amber-500'
                            : v.tone === 'bad' ? 'border-l-rose-500'
                              : 'border-l-slate-400'
                        return (
                          <div key={item.name} className={cn('rounded-lg border border-line bg-bg/50 border-l-[3px] px-2.5 py-2', bar)}>
                            <div className="flex items-center gap-1.5">
                              <Chip tone={v.tone}>{v.label}</Chip>
                              <span className="text-[11px] font-medium text-ink">{item.name}</span>
                            </div>
                            <p className="mt-1 text-[10px] leading-relaxed text-muted">{item.detail}</p>
                          </div>
                        )
                      })}
                    </div>
                  ))}
                </div>
              </>
            )
          })()}
        </Card>
      ) : null}

      {active === 'system' && system ? (
        <Card className="p-5">
          <SectionHead title="系统体检" desc="端口、服务、时间同步、运行库、启动项与磁盘健康。" />
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {system.checks?.map((check) => (
              <div key={check.name} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex items-center gap-1.5">
                  <Chip tone={check.status === 'PASS' ? 'ok' : check.status === 'WARN' ? 'warn' : 'bad'}>{check.status}</Chip>
                  <span className="text-[11px] font-semibold text-ink">{check.name}</span>
                </div>
                <p className="mt-1 text-[10px] leading-relaxed text-muted">{check.detail}</p>
              </div>
            ))}
          </div>
        </Card>
      ) : null}

      {active === 'bsod' && bsod ? (
        <Card className="p-5">
          <SectionHead title="蓝屏分析" desc="读取本机 dump 并提取 BugCheck 与可疑驱动。" />
          <div className="mt-3 space-y-2">
            {bsod.analyzed?.length ? (
              bsod.analyzed.map((item) => (
                <div key={item.path} className="rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Chip tone="bad">{item.bugcheck}</Chip>
                    <span className="text-xs font-semibold text-ink">{item.bugcheck_name}</span>
                    <span className="text-[10px] text-muted">{item.name}</span>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-muted">{item.hint}</p>
                  {item.suspects?.length ? (
                    <p className="mt-1 font-mono text-[10px] text-muted/80">可疑：{item.suspects.join('、')}</p>
                  ) : null}
                </div>
              ))
            ) : (
              <p className="rounded-xl border border-dashed border-line py-6 text-center text-xs text-muted">
                {bsod.dumps?.length ? '找到 dump，但未能解析' : '没有找到蓝屏 dump'}
              </p>
            )}
          </div>
        </Card>
      ) : null}

      {active === 'diagnosis' && !diagnosis && running === 'diagnosis' ? (
        <div className="flex items-center gap-2 text-xs text-muted">
          <Spinner /> 正在执行八层诊断…
        </div>
      ) : null}

      {!running && ((active === 'checkup' && !checkup) || (active === 'system' && !system) || (active === 'bsod' && !bsod) || (active === 'diagnosis' && !diagnosis)) ? (
        <div className="rounded-xl border border-dashed border-line py-10 text-center text-xs text-muted">
          <AlertTriangle size={22} className="mx-auto mb-2 text-muted/50" />
          {active === 'checkup' ? '点击「打印体检」开始检查'
            : active === 'system' ? '点击「系统体检」开始检查'
              : active === 'bsod' ? '点击「蓝屏分析」开始读取'
                : '点击「重新诊断」开始一次完整检查'}
        </div>
      ) : null}
    </div>
  )
}
