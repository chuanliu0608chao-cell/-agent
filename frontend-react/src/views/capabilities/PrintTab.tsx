import { useCallback, useEffect, useState } from 'react'
import { ExternalLink, FileUp, FolderOpen, Pause, Play, Printer, RefreshCw, RotateCcw, Search, Send, Star, XCircle } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Input, SectionHead, Select, Spinner } from '../../components/ui'

export function PrintTab() {
  const [printers, setPrinters] = useState<api.PrinterItem[]>([])
  const [selected, setSelected] = useState('')
  const [jobs, setJobs] = useState<NonNullable<Awaited<ReturnType<typeof api.printJobs>>['jobs']>>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [busy, setBusy] = useState('')
  const [guide, setGuide] = useState<api.NewPrinterGuideResult | null>(null)
  const [guideLoading, setGuideLoading] = useState(false)
  const [guideModel, setGuideModel] = useState('')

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

  async function runGuide(model = guideModel) {
    setGuideLoading(true)
    const res = await api.newPrinterGuide(model.trim()).catch(() => null)
    setGuide(res || { ok: false, error: '生成新机安装指引失败' })
    setGuideLoading(false)
  }

  async function openMatched(path: string) {
    // select=true：只在资源管理器里定位文件，不直接运行安装包
    const res = await api.openDriver(path, true).catch(() => null)
    if (res && !res.ok) flash(res.error || '打开失败')
  }

  async function installMatched(path: string) {
    const res = await api.installDriver(path).catch(() => null)
    flash(res?.ok ? res.message || '已启动安装程序' : res?.error || '启动安装失败')
  }

  async function openOfficial(url: string) {
    const res = await api.openDriverUrl(url).catch(() => null)
    if (res && !res.ok) flash(res.error || '打开失败')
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

      <Card className="p-5">
        <SectionHead
          title="新机安装"
          desc="识别本机/新接打印机，优先匹配本地驱动；没有就打开厂商官网下载。只读，不自动安装。"
          extra={
            <Button size="sm" variant="secondary" onClick={() => runGuide()} disabled={guideLoading}>
              <RefreshCw size={13} className={cn(guideLoading && 'animate-spin')} /> 重新识别
            </Button>
          }
        />

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Input
            value={guideModel}
            onChange={(event) => setGuideModel(event.target.value)}
            placeholder="可选：输入型号，如 HP LaserJet M1005"
            className="w-72"
          />
          <Button size="sm" variant="primary" onClick={() => runGuide(guideModel)} disabled={guideLoading}>
            {guideLoading ? <Spinner className="h-3 w-3" /> : <Search size={13} />} 识别 / 匹配驱动
          </Button>
        </div>

        {guide && !guide.ok ? (
          <div className="mt-3">
            <ErrorNote>{guide.error || '识别失败'}</ErrorNote>
          </div>
        ) : null}

        {guide?.ok ? (
          <div className="mt-4 grid gap-3 lg:grid-cols-2">
            <div className="rounded-xl border border-line bg-bg/50 p-4">
              <div className="text-xs font-semibold text-ink">识别结果</div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(guide.candidates || []).length ? (guide.candidates || []).map((item) => (
                  <Chip key={item} tone="accent">{item}</Chip>
                )) : (
                  <span className="text-[11px] text-muted">未识别到具体型号，可在上方手动输入型号再识别。</span>
                )}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                <span>已装打印机 {guide.installed?.length || 0} 台</span>
                {guide.devices?.length ? <span>设备 {guide.devices.length} 个</span> : null}
                {guide.brand ? <span>品牌：{guide.brand}</span> : null}
              </div>
              {guide.official_link ? (
                <Button size="sm" variant="secondary" className="mt-3" onClick={() => openOfficial(guide.official_link!)}>
                  <ExternalLink size={13} /> 打开{guide.brand || ''}官网驱动页
                </Button>
              ) : null}
            </div>

            <div className="rounded-xl border border-line bg-bg/50 p-4">
              <div className="flex items-center justify-between">
                <div className="text-xs font-semibold text-ink">本地驱动匹配</div>
                <Chip tone="muted">{guide.matches?.length || 0}</Chip>
              </div>
              <div className="mt-2 space-y-2">
                {(guide.matches || []).map((match) => (
                  <div key={match.path} className="rounded-lg border border-line bg-card px-3 py-2">
                    <div className="truncate text-[11px] font-medium text-ink" title={match.name}>{match.name}</div>
                    <div className="truncate text-[10px] text-muted" title={match.rel}>{match.rel}</div>
                    <div className="mt-1.5 flex gap-1.5">
                      <Button size="sm" variant="ghost" onClick={() => openMatched(match.path)}>
                        <FolderOpen size={12} /> 打开位置
                      </Button>
                      <Button size="sm" variant="soft" onClick={() => installMatched(match.path)}>安装</Button>
                    </div>
                  </div>
                ))}
                {!(guide.matches || []).length ? (
                  <p className="rounded-lg border border-dashed border-line py-5 text-center text-[11px] text-muted">
                    本地库没有匹配项{guide.official_link ? '，请用“官网驱动页”下载' : '，请到品牌官网按型号下载'}。
                  </p>
                ) : null}
              </div>
            </div>

            <div className="rounded-xl border border-line bg-bg/50 p-4 lg:col-span-2">
              <div className="text-xs font-semibold text-ink">安装步骤</div>
              <ol className="mt-2 space-y-1.5">
                {(guide.steps || []).map((step, index) => (
                  <li key={step.title} className="flex gap-2 text-[11px] text-muted">
                    <span className="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full bg-accent-soft text-[9px] font-semibold text-accent">
                      {index + 1}
                    </span>
                    <span><span className="font-medium text-ink">{step.title}</span>：{step.detail}</span>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        ) : null}
      </Card>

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
