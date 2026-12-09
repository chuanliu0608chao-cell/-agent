import { useCallback, useEffect, useState } from 'react'
import { FileUp, Pause, Play, Printer, RefreshCw, RotateCcw, Send, Star, XCircle } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, SectionHead, Select, Spinner } from '../../components/ui'

export function PrintTab() {
  const [printers, setPrinters] = useState<api.PrinterItem[]>([])
  const [selected, setSelected] = useState('')
  const [jobs, setJobs] = useState<NonNullable<Awaited<ReturnType<typeof api.printJobs>>['jobs']>>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.studioPrinters()
      if (res.ok) {
        setPrinters(res.items || [])
        setSelected((prev) => prev || res.items?.[0]?.name || '')
      } else {
        setError(res.error || '读取打印机失败')
      }
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadJobs = useCallback(async (name: string) => {
    if (!name) {
      setJobs([])
      return
    }
    const res = await api.printJobs(name).catch(() => null)
    setJobs(res?.ok ? res.jobs || [] : [])
  }, [])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    loadJobs(selected)
  }, [selected, loadJobs])

  async function testPage(name: string) {
    const res = await api.studioTestPage(name).catch(() => null)
    flash(res?.ok ? `已发送测试页到「${name}」` : res?.error || '测试页发送失败')
  }

  async function setDefault(name: string) {
    const res = await api.setDefaultPrinter(name).catch(() => null)
    flash(res?.ok ? `已设为默认：${name}` : res?.error || '设置失败')
  }

  async function control(jobId: number, action: 'suspend' | 'resume' | 'cancel' | 'reprint') {
    setBusy(`${action}-${jobId}`)
    const res = await api.printJobAction(selected, jobId, action).catch(() => null)
    flash(res?.ok ? res.message || '操作完成' : res?.error || '操作失败')
    await loadJobs(selected)
    setBusy('')
  }

  async function batchPrint() {
    const picked = await api.choosePrintFiles().catch(() => null)
    if (!picked?.ok || !picked.paths?.length) return
    setBusy('print')
    const res = await api.studioBatchPrint(picked.paths, selected, { copies: 1 }).catch(() => null)
    flash(res?.ok ? `已发送 ${res.ok_count}/${res.total} 个文件` : res?.error || '打印失败')
    setBusy('')
  }

  function flash(text: string) {
    setToast(text)
    setTimeout(() => setToast(''), 3200)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="打印管理" desc="打印机、队列、测试页与批量打印。" />
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" onClick={load}>
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
          </Button>
          <Button size="sm" variant="primary" onClick={batchPrint} disabled={busy === 'print'}>
            {busy === 'print' ? <Spinner className="h-3 w-3" /> : <FileUp size={14} />} 批量打印
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
        <Card className="p-4">
          <div className="mb-3 flex items-center gap-2">
            <Printer size={15} className="text-accent" />
            <span className="text-sm font-semibold text-ink">本机打印机</span>
            <Chip tone="muted" className="ml-auto">{printers.length}</Chip>
          </div>
          <div className="space-y-2">
            {printers.map((printer) => (
              <button
                key={printer.name}
                onClick={() => setSelected(printer.name)}
                className={cn(
                  'w-full rounded-xl border p-3 text-left transition-colors',
                  selected === printer.name ? 'border-accent/50 bg-accent-soft/60' : 'border-line bg-bg/50 hover:border-accent/30',
                )}
              >
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink">{printer.name}</span>
                  {printer.shared ? <Chip tone="ok">共享</Chip> : null}
                </div>
                <p className="mt-1 truncate text-[10px] text-muted">{printer.driver || '未知驱动'}</p>
                <p className="truncate text-[10px] text-muted">{printer.port || '未知端口'}</p>
              </button>
            ))}
            {!printers.length && !loading ? (
              <p className="rounded-xl border border-dashed border-line py-8 text-center text-[11px] text-muted">未检测到打印机</p>
            ) : null}
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-5">
            <SectionHead
              title={selected || '选择打印机'}
              desc="测试页用于实际输出验证。"
              extra={
                <div className="flex gap-1">
                  <Button size="sm" variant="secondary" onClick={() => selected && testPage(selected)} disabled={!selected}>
                    <Send size={13} /> 测试页
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => selected && setDefault(selected)} disabled={!selected}>
                    <Star size={13} /> 设为默认
                  </Button>
                </div>
              }
            />
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <SectionHead title="打印队列" desc="暂停、继续、取消或重打。" />
              <Button size="sm" variant="ghost" onClick={() => loadJobs(selected)}>
                <RefreshCw size={13} /> 刷新
              </Button>
            </div>
            <div className="mt-3 space-y-2">
              {jobs.map((job) => (
                <div key={`${job.PrinterName}-${job.Id}`} className="rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-xs font-medium text-ink">{job.DocumentName || '未命名文档'}</span>
                    <Chip tone={job.JobStatus === 'Normal' || job.JobStatus === 'Printing' ? 'accent' : 'warn'}>{job.JobStatus || '未知'}</Chip>
                  </div>
                  <div className="mt-1 flex items-center gap-2 text-[10px] text-muted">
                    <span>#{job.Id}</span>
                    <span>{job.Size ? `${Math.round(job.Size / 1024)} KB` : ''}</span>
                    <div className="ml-auto flex gap-1">
                      <button className="rounded p-1 hover:bg-line/60 hover:text-ink" onClick={() => control(job.Id ?? 0, 'suspend')} title="暂停">
                        {busy === `suspend-${job.Id}` ? <Spinner className="h-3 w-3" /> : <Pause size={12} />}
                      </button>
                      <button className="rounded p-1 hover:bg-line/60 hover:text-ink" onClick={() => control(job.Id ?? 0, 'resume')} title="继续">
                        {busy === `resume-${job.Id}` ? <Spinner className="h-3 w-3" /> : <Play size={12} />}
                      </button>
                      <button className="rounded p-1 hover:bg-line/60 hover:text-ink" onClick={() => control(job.Id ?? 0, 'reprint')} title="重打">
                        {busy === `reprint-${job.Id}` ? <Spinner className="h-3 w-3" /> : <RotateCcw size={12} />}
                      </button>
                      <button className="rounded p-1 hover:bg-line/60 hover:text-bad" onClick={() => control(job.Id ?? 0, 'cancel')} title="取消">
                        {busy === `cancel-${job.Id}` ? <Spinner className="h-3 w-3" /> : <XCircle size={12} />}
                      </button>
                    </div>
                  </div>
                </div>
              ))}
              {!jobs.length ? (
                <p className="rounded-xl border border-dashed border-line py-8 text-center text-[11px] text-muted">队列为空</p>
              ) : null}
            </div>
          </Card>

          <Card className="p-5">
            <SectionHead title="批量打印" desc="选择多个 PDF / 图片 / Office 文件，发送到当前打印机。" />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Select value={selected} onChange={(event) => setSelected(event.target.value)} className="w-64">
                {printers.map((printer) => (
                  <option key={printer.name} value={printer.name}>{printer.name}</option>
                ))}
              </Select>
              <Button size="sm" variant="primary" onClick={batchPrint} disabled={busy === 'print'}>
                <FileUp size={14} /> 选择文件并打印
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
