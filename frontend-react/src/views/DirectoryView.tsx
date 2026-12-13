import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileText,
  FolderOpen,
  Info,
  Play,
  Search,
  Sparkles,
  X,
} from 'lucide-react'
import * as api from '../lib/api'
import { cn, msg, useBridgeReady } from '../lib/utils'
import { Button, Card, Chip, ErrorNote, Field, Input, Modal, Select, SectionHead, Spinner } from '../components/ui'

/** 每个动作需要的参数（与 core/doc_tools.py 的签名一一对应）。 */
const FORMS: Record<
  string,
  {
    pick: 'pdf' | 'image' | 'office'
    multiple: boolean
    needOut: boolean
    fields: { key: string; label: string; type: 'text' | 'select'; placeholder?: string; options?: string[]; hint?: string; def?: string }[]
    note?: string
  }
> = {
  pdf_split: {
    pick: 'pdf',
    multiple: false,
    needOut: true,
    fields: [
      { key: 'ranges', label: '页码区间', type: 'text', placeholder: '例如 1-3,5,8-10', hint: '每段生成一个文件；留空请改用按页拆分' },
      { key: 'mode', label: '拆分方式', type: 'select', options: ['ranges', 'each'], def: 'ranges', hint: 'ranges=按区间，each=一页一个文件' },
    ],
  },
  pdf_merge: {
    pick: 'pdf',
    multiple: true,
    needOut: false,
    fields: [],
    note: '按选择顺序合并，结果会存到第一个文件所在目录。',
  },
  pdf_to_image: {
    pick: 'pdf',
    multiple: false,
    needOut: true,
    fields: [
      { key: 'dpi', label: '清晰度 DPI', type: 'select', options: ['96', '150', '200', '300'], def: '150' },
      { key: 'fmt', label: '图片格式', type: 'select', options: ['png', 'jpg'], def: 'png' },
      { key: 'pages', label: '页码', type: 'text', placeholder: '留空=全部，或 1-3,5' },
    ],
  },
  pdf_compress: {
    pick: 'pdf',
    multiple: false,
    needOut: true,
    fields: [
      { key: 'level', label: '压缩档位', type: 'select', options: ['standard', 'strong'], def: 'standard', hint: 'standard 保留文字层；strong 转图片、体积更小' },
    ],
    note: 'strong 档会丢失文字层（不能再选中文字），适合扫描件转发。',
  },
  pdf_rotate: {
    pick: 'pdf',
    multiple: false,
    needOut: true,
    fields: [
      { key: 'angle', label: '旋转角度', type: 'select', options: ['90', '180', '270'], def: '90' },
      { key: 'pages', label: '页码', type: 'text', placeholder: '留空=全部，或 1-3,5' },
    ],
  },
  image_to_pdf: {
    pick: 'image',
    multiple: true,
    needOut: false,
    fields: [
      { key: 'page', label: '页面尺寸', type: 'select', options: ['a4', 'fit'], def: 'a4', hint: 'a4=按 A4 排版居中；fit=按原图尺寸' },
      { key: 'margin_mm', label: '页边距(mm)', type: 'text', def: '10' },
    ],
    note: '按选择顺序排版，结果存到第一张图片所在目录。',
  },
  icon_pack: {
    pick: 'image',
    multiple: false,
    needOut: true,
    fields: [
      {
        key: 'sizes',
        label: 'PNG 尺寸',
        type: 'text',
        def: '16,24,32,48,64,128,256,512',
        placeholder: '留空=全套标准尺寸',
        hint: '逗号分隔，范围 8-1024；ICO 自动含 16-256 共 7 档',
      },
    ],
    note: '非正方形图会按中心裁成方图，不会拉变形；原图不动，结果另存。建议原图 1024×1024 以上。',
  },
  word_to_pdf: { pick: 'office', multiple: false, needOut: true, fields: [], note: '需要本机装有 Office；转换用本机 Office 引擎，排版最接近原文件。' },
  excel_to_pdf: { pick: 'office', multiple: false, needOut: true, fields: [], note: '需要本机装有 Office；按打印区域导出。' },
}

const AVAIL: Record<string, { label: string; tone: 'ok' | 'warn' | 'bad'; cls: string }> = {
  native: { label: '本机可用', tone: 'ok', cls: 'border-accent/30 bg-accent-soft text-accent' },
  external: { label: '需 ToolKnit', tone: 'warn', cls: 'border-amber-300/50 bg-amber-50 text-amber-700 dark:bg-amber-500/10 dark:text-amber-300' },
  blocked: { label: '需 Win10', tone: 'bad', cls: 'border-line bg-bg text-muted' },
}

export function DirectoryView() {
  const ready = useBridgeReady()
  const [dir, setDir] = useState<api.ToolDirectoryResult | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [keyword, setKeyword] = useState('')
  const [cat, setCat] = useState('all')
  const [onlyNative, setOnlyNative] = useState(false)
  const [active, setActive] = useState<api.ToolItem | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await api.toolDirectory()
      if (!res.ok) throw new Error(res.error || '读取工具目录失败')
      setDir(res)
      setError('')
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (!ready) return
    void load()
  }, [ready, load])

  const tools = dir?.tools || []
  const counts = dir?.counts

  const shown = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    return tools.filter((item) => {
      if (onlyNative && item.availability !== 'native') return false
      if (cat !== 'all' && item.cat !== cat) return false
      if (!kw) return true
      return (
        item.name.toLowerCase().includes(kw) ||
        item.desc.toLowerCase().includes(kw) ||
        item.id.toLowerCase().includes(kw)
      )
    })
  }, [tools, keyword, cat, onlyNative])

  const grouped = useMemo(() => {
    const cats = dir?.categories || []
    return cats
      .map((c) => ({ cat: c, items: shown.filter((t) => t.cat === c.id) }))
      .filter((g) => g.items.length > 0)
  }, [dir, shown])

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-4 px-5 py-6">
        <section className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-[26px] font-semibold leading-tight tracking-tight text-ink">工具目录</h2>
            <p className="mt-1.5 max-w-2xl text-[12.5px] leading-relaxed text-muted">
              92 项桌面工具的统一入口。标「本机可用」的由本程序自己实现，离线和 Win7 都能跑；
              其余由外挂 ToolKnit 提供，需要 Win10 1803 以上。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {counts ? (
              <>
                <Chip tone="accent">{counts.total} 项</Chip>
                <Chip tone="ok">本机 {counts.native}</Chip>
                {counts.external ? <Chip tone="warn">外挂 {counts.external}</Chip> : null}
                {counts.blocked ? <Chip tone="bad">不可用 {counts.blocked}</Chip> : null}
              </>
            ) : null}
            <Button size="sm" variant="secondary" onClick={() => void load()} disabled={loading}>
              刷新目录
            </Button>
          </div>
        </section>

        {error ? <ErrorNote>{error}</ErrorNote> : null}

        {/* 外挂状态条：已就绪 / 只有安装包 / 还没有 */}
        {dir && dir.plugin_state === 'installer' ? (
          <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-amber-300/50 bg-amber-50 px-4 py-3 dark:bg-amber-500/10">
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-amber-500/15 text-amber-600">
              <Info size={15} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-[12.5px] font-medium text-ink">发现 ToolKnit 安装包，但还没安装</div>
              <div className="mt-1 text-[11.5px] leading-relaxed text-muted">
                点右边「安装 ToolKnit」会拉起它的安装程序（未签名，Windows 可能提示未知发布者）。
                装完点「刷新目录」，84 项就能用了。
              </div>
            </div>
            <Button
              size="sm"
              variant="primary"
              onClick={() => {
                void api.toolLaunchPlugin().then((res) => {
                  if (!res.ok) setError(res.error || '安装程序启动失败')
                  else setTimeout(() => void load(), 1500)
                })
              }}
            >
              <ExternalLink size={13} /> 安装 ToolKnit
            </Button>
          </div>
        ) : null}

        {dir && dir.plugin_state !== 'ready' && (counts?.external || 0) > 0 && dir.plugin_state !== 'installer' ? (
          <div className="flex items-start gap-2.5 rounded-2xl border border-line bg-card px-4 py-3">
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-amber-500/10 text-amber-600">
              <Info size={15} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-[12.5px] font-medium text-ink">还没放 ToolKnit</div>
              <div className="mt-1 text-[11.5px] leading-relaxed text-muted">
                把 ToolKnit 的文件夹放到 <code className="rounded bg-line/50 px-1">PortableData/ToolKnit</code>，
                这里会自动识别并允许直接启动。它仅支持 Win10 1803+，Win7 上这些工具无法运行。
              </div>
            </div>
            <Button size="sm" variant="secondary" onClick={() => void api.openDataFolder()}>
              打开数据目录
            </Button>
          </div>
        ) : null}

        {dir?.has_plugin ? (
          <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-accent/25 bg-accent-soft/60 px-4 py-2.5">
            <CheckCircle2 size={14} className="text-accent" />
            <span className="min-w-0 flex-1 text-[12px] text-ink">已识别到外挂 ToolKnit</span>
            <Button size="sm" variant="primary" onClick={() => void api.toolLaunchPlugin()}>
              <ExternalLink size={13} /> 启动 ToolKnit
            </Button>
          </div>
        ) : null}

        {/* 筛选区 */}
        <Card className="p-4">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] flex-1">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
              <Input
                className="pl-8"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="搜索工具名或用途，例如 PDF、压缩、OCR"
              />
            </div>
            <button
              onClick={() => setOnlyNative((v) => !v)}
              className={cn(
                'flex h-9 items-center gap-1.5 rounded-lg border px-3 text-[12px] transition-colors',
                onlyNative
                  ? 'border-accent/40 bg-accent-soft text-accent'
                  : 'border-line bg-card text-muted hover:text-ink',
              )}
            >
              <CheckCircle2 size={13} />
              只看本机可用
            </button>
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <button
              onClick={() => setCat('all')}
              className={cn(
                'rounded-full border px-2.5 py-1 text-[11.5px] transition-colors',
                cat === 'all' ? 'border-accent/40 bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink',
              )}
            >
              全部 {shown.length}
            </button>
            {(dir?.categories || []).map((c) => (
              <button
                key={c.id}
                onClick={() => setCat(c.id)}
                className={cn(
                  'rounded-full border px-2.5 py-1 text-[11.5px] transition-colors',
                  cat === c.id
                    ? 'border-accent/40 bg-accent-soft text-accent'
                    : 'border-line text-muted hover:text-ink',
                )}
              >
                {c.name} {c.count}
                {c.native ? <span className="ml-1 text-accent">·{c.native}</span> : null}
              </button>
            ))}
          </div>
        </Card>

        {loading && !dir ? (
          <div className="flex items-center gap-2 py-10 text-[12px] text-muted">
            <Spinner /> 正在读取工具目录…
          </div>
        ) : null}

        {!loading && shown.length === 0 ? (
          <Card className="p-8 text-center">
            <div className="text-[13px] font-medium text-ink">没有匹配的工具</div>
            <div className="mt-1 text-[11.5px] text-muted">换个关键词，或点「全部」看完整目录</div>
          </Card>
        ) : null}

        {grouped.map(({ cat: c, items }) => (
          <section key={c.id} className="space-y-2.5">
            <div className="flex items-center gap-2">
              <span className="text-[13px] font-semibold text-ink">{c.name}</span>
              <span className="text-[11px] text-muted">{c.desc}</span>
              {c.native ? (
                <span className="rounded-full bg-accent-soft px-1.5 py-0.5 text-[10px] text-accent">
                  本机 {c.native}
                </span>
              ) : null}
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {items.map((item) => {
                const avail = AVAIL[item.availability] || AVAIL.blocked
                const clickable = item.availability !== 'blocked'
                return (
                  <button
                    key={item.id}
                    onClick={() => clickable && setActive(item)}
                    disabled={!clickable}
                    className={cn(
                      'group flex h-full flex-col items-start gap-1.5 rounded-xl border border-line bg-card p-3 text-left transition-all',
                      clickable ? 'hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-soft' : 'opacity-60',
                    )}
                  >
                    <div className="flex w-full items-start gap-2">
                      <span className="min-w-0 flex-1 text-[12.5px] font-medium text-ink">{item.name}</span>
                      <span className={cn('shrink-0 rounded-full border px-1.5 py-0.5 text-[10px]', avail.cls)}>
                        {avail.label}
                      </span>
                    </div>
                    <span className="text-[11px] leading-relaxed text-muted">{item.desc}</span>
                  </button>
                )
              })}
            </div>
          </section>
        ))}

        <section className="flex flex-wrap items-center gap-2 pt-2 text-[11px] text-muted">
          <Info size={12} />
          <span>{dir?.source || '92 项工具清单来自 ToolKnit Desktop v3.4 官方能力表'}</span>
          {dir?.platform === 'win7' ? <Chip tone="warn">当前系统：旧版 Windows，外挂工具不可用</Chip> : null}
        </section>
      </div>

      <ToolRunner tool={active} onClose={() => setActive(null)} />
    </div>
  )
}

// ---------------------------------------------------------------- 运行面板
function ToolRunner({ tool, onClose }: { tool: api.ToolItem | null; onClose: () => void }) {
  const action = tool?.native_action || ''
  const form = FORMS[action]
  const [files, setFiles] = useState<string[]>([])
  const [outDir, setOutDir] = useState('')
  const [params, setParams] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<api.DocRunResult | null>(null)
  const [pluginMsg, setPluginMsg] = useState('')

  useEffect(() => {
    if (!tool) return
    setFiles([])
    setOutDir('')
    setError('')
    setResult(null)
    setPluginMsg('')
    const init: Record<string, string> = {}
    for (const f of FORMS[tool.native_action]?.fields || []) init[f.key] = f.def || ''
    setParams(init)
  }, [tool])

  const item = tool
  if (!item) return null
  const isNative = item.availability === 'native'

  async function pick() {
    if (!form) return
    const res = await api.docPick(form.pick, form.multiple)
    if (!res.ok) {
      setError(res.error || '选择文件失败')
      return
    }
    setFiles(res.paths || [])
    setError('')
  }

  async function pickOut() {
    const res = await api.docPickDir()
    if (!res.ok) {
      setError(res.error || '选择目录失败')
      return
    }
    setOutDir((res.paths || [])[0] || '')
  }

  async function launchPlugin() {
    const res = await api.toolLaunchPlugin()
    setPluginMsg(res.ok ? '已启动 ToolKnit' : res.error || '启动失败')
  }

  async function run() {
    const t = tool
    if (!t || !form) return
    if (files.length === 0) {
      setError('请先选择文件')
      return
    }
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const payload: Record<string, unknown> = {}
      if (t.native_action === 'pdf_merge') {
        payload.sources = files
      } else if (t.native_action === 'image_to_pdf') {
        payload.images = files
        payload.page = params.page || 'a4'
        payload.margin_mm = Number(params.margin_mm || 10)
      } else {
        payload.src = files[0]
        payload.out_dir = outDir
      }
      if (form.needOut && !outDir && t.native_action !== 'pdf_merge' && t.native_action !== 'image_to_pdf') {
        payload.out_dir = ''
      }
      for (const f of form.fields) {
        const raw = params[f.key]
        if (f.type === 'select') {
          payload[f.key] = /^\d+$/.test(raw || '') ? Number(raw) : raw
        } else if (f.key === 'margin_mm') {
          payload[f.key] = Number(raw || 10)
        } else {
          payload[f.key] = raw || ''
        }
      }
      const res = await api.docToolRun(t.native_action, payload)
      setResult(res)
      if (!res.ok) setError(res.error || '执行失败')
    } catch (err) {
      setError(msg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open
      title={item.name}
      desc={item.desc}
      onClose={onClose}
      width="max-w-xl"
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <button onClick={onClose} className="text-[12px] text-muted hover:text-ink">
            关闭
          </button>
          {isNative ? (
            <Button variant="primary" onClick={() => void run()} disabled={busy || files.length === 0}>
              {busy ? <Spinner className="h-3.5 w-3.5" /> : <Play size={13} />} 开始处理
            </Button>
          ) : (
            <Button variant="primary" onClick={() => void launchPlugin()}>
              <ExternalLink size={13} /> 启动 ToolKnit
            </Button>
          )}
        </div>
      }
    >
      {!isNative ? (
        <div className="space-y-2.5">
          <div className="rounded-xl border border-line bg-bg/60 px-3 py-2.5 text-[12px] leading-relaxed text-muted">
            {item.hint}
          </div>
          <div className="text-[11.5px] leading-relaxed text-muted">
            这项由外挂 ToolKnit 提供，本程序不重复实现，避免两个引擎对同一份文件给出不一致的结果。
          </div>
          {pluginMsg ? <div className="text-[11.5px] text-accent">{pluginMsg}</div> : null}
        </div>
      ) : !form ? (
        <div className="text-[12px] text-muted">这项暂未提供图形界面。</div>
      ) : (
        <div className="space-y-3">
          <Field label={form.pick === 'pdf' ? '选择 PDF' : form.pick === 'image' ? '选择图片' : '选择 Office 文件'}>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="secondary" onClick={() => void pick()}>
                <FolderOpen size={13} /> 选择{form.multiple ? '（可多选）' : ''}
              </Button>
              <span className="min-w-0 flex-1 truncate text-[11.5px] text-muted">
                {files.length ? `已选 ${files.length} 个：${files.map((f) => f.split(/[\\/]/).pop()).join('、')}` : '还没选择文件'}
              </span>
            </div>
          </Field>

          {form.needOut ? (
            <Field label="输出目录" hint="留空则存到原文件旁边">
              <div className="flex items-center gap-2">
                <Button size="sm" variant="secondary" onClick={() => void pickOut()}>
                  选择目录
                </Button>
                <span className="min-w-0 flex-1 truncate text-[11.5px] text-muted">{outDir || '原文件所在目录'}</span>
              </div>
            </Field>
          ) : null}

          {form.fields.map((f) => (
            <Field key={f.key} label={f.label} hint={f.hint}>
              {f.type === 'select' ? (
                <Select
                  value={params[f.key] || f.def || ''}
                  onChange={(e) => setParams((p) => ({ ...p, [f.key]: e.target.value }))}
                >
                  {(f.options || []).map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  value={params[f.key] ?? ''}
                  placeholder={f.placeholder}
                  onChange={(e) => setParams((p) => ({ ...p, [f.key]: e.target.value }))}
                />
              )}
            </Field>
          ))}

          {form.note ? (
            <div className="flex items-start gap-1.5 rounded-lg bg-bg/60 px-2.5 py-2 text-[11px] leading-relaxed text-muted">
              <AlertTriangle size={12} className="mt-0.5 shrink-0 text-amber-500" />
              <span>{form.note}</span>
            </div>
          ) : null}

          {error ? <ErrorNote>{error}</ErrorNote> : null}

          {result?.ok ? (
            <div className="rounded-xl border border-accent/25 bg-accent-soft/50 px-3 py-2.5">
              <div className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
                <CheckCircle2 size={13} className="text-accent" />
                {result.message}
              </div>
              <div className="mt-1.5 space-y-1">
                {(result.outputs || []).slice(0, 6).map((path) => (
                  <div key={path} className="flex items-center gap-1.5">
                    <FileText size={11} className="shrink-0 text-muted" />
                    <span className="min-w-0 flex-1 truncate text-[11px] text-muted">{path}</span>
                    <button
                      onClick={() => void api.docOpenOutput(path)}
                      className="shrink-0 text-[11px] text-accent hover:underline"
                    >
                      打开位置
                    </button>
                  </div>
                ))}
                {(result.outputs || []).length > 6 ? (
                  <div className="text-[11px] text-muted">另有 {(result.outputs || []).length - 6} 个文件…</div>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      )}
      {!isNative && error ? <ErrorNote>{error}</ErrorNote> : null}
    </Modal>
  )
}