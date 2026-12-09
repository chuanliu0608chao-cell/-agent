import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Archive,
  Boxes,
  FileText,
  FolderOpen,
  Package,
  Play,
  RefreshCw,
  Search,
  Settings2,
} from 'lucide-react'
import * as sys from '../lib/api-system'
import { openLocalFile } from '../lib/api'
import { cn, fmtBytes, msg } from '../lib/utils'
import {
  Button,
  Card,
  Chip,
  Empty,
  ErrorNote,
  IconButton,
  Input,
  Modal,
  SectionHead,
  Spinner,
  Stat,
  Tabs,
} from '../components/ui'

type KindKey = '' | 'installer' | 'archive' | 'doc'

const KINDS: { value: KindKey; label: string }[] = [
  { value: '', label: '全部' },
  { value: 'installer', label: '安装包' },
  { value: 'archive', label: '压缩包' },
  { value: 'doc', label: '文档' },
]

const KIND_LABEL: Record<string, string> = {
  installer: '安装包',
  archive: '压缩包',
  doc: '文档',
  other: '其他',
}

const KIND_TONE: Record<string, 'accent' | 'warn' | 'muted'> = {
  installer: 'accent',
  archive: 'warn',
  doc: 'muted',
  other: 'muted',
}

function formatTime(seconds: number): string {
  if (!seconds) return '—'
  const d = new Date(seconds * 1000)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function SoftwareView() {
  const [params] = useSearchParams()
  const paramQ = params.get('q') || ''
  const [overview, setOverview] = useState<sys.ShelfOverview | null>(null)
  const [result, setResult] = useState<sys.ShelfSearchResult | null>(null)
  const [query, setQuery] = useState(paramQ)
  const [category, setCategory] = useState('')
  const [kind, setKind] = useState<KindKey>('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [pending, setPending] = useState<sys.ShelfItem | null>(null)
  const [launching, setLaunching] = useState(false)
  const [toast, setToast] = useState('')

  const loadOverview = useCallback(async (force = false) => {
    try {
      const res = await sys.shelfOverview(force)
      setOverview(res)
      if (!res.ok && res.error) setError(res.error)
      else setError('')
    } catch (err) {
      setError(msg(err))
    }
  }, [])

  const search = useCallback(
    async (force = false) => {
      setLoading(true)
      setError('')
      try {
        const res = await sys.shelfSearch(query, category, kind, 200, force)
        setResult(res)
      } catch (err) {
        setError(msg(err))
      } finally {
        setLoading(false)
      }
    },
    [query, category, kind],
  )

  useEffect(() => {
    if (paramQ) setQuery(paramQ)
  }, [paramQ])

  useEffect(() => {
    loadOverview(true)
  }, [loadOverview])

  useEffect(() => {
    const timer = setTimeout(() => search(false), query ? 260 : 0)
    return () => clearTimeout(timer)
  }, [search, query])

  const categories = useMemo(() => overview?.categories || [], [overview])
  const items = useMemo(() => {
    const rank: Record<string, number> = { installer: 0, archive: 1, doc: 2, other: 3 }
    return [...(result?.items || [])].sort((a, b) => {
      const diff = (rank[a.kind] ?? 3) - (rank[b.kind] ?? 3)
      if (diff !== 0) return diff
      return a.name.localeCompare(b.name, 'zh-CN')
    })
  }, [result])
  const kinds = overview?.kinds || {}

  const showToast = (text: string) => {
    setToast(text)
    setTimeout(() => setToast(''), 3200)
  }

  async function chooseRoot() {
    try {
      const res = await sys.chooseShelfRoot()
      if (res?.ok) {
        setCategory('')
        await loadOverview(true)
        await search(true)
        showToast('软件库目录已切换')
      } else if (res?.error) {
        setError(res.error)
      }
    } catch (err) {
      setError(msg(err))
    }
  }

  async function refreshAll() {
    await loadOverview(true)
    await search(true)
  }

  async function confirmOpen() {
    if (!pending) return
    setLaunching(true)
    try {
      if (pending.kind === 'installer') {
        const res = await sys.shelfLaunch(pending.path)
        if (res?.ok) showToast(`已启动「${pending.name}」`)
        else setError(res?.error || '启动失败')
      } else {
        const res = await openLocalFile(pending.path)
        if (res?.ok) showToast(`已用默认程序打开「${pending.name}」`)
        else setError(res?.error || '打开失败')
      }
      setPending(null)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLaunching(false)
    }
  }

  async function copyPath(item: sys.ShelfItem) {
    try {
      await navigator.clipboard.writeText(item.path)
      showToast('路径已复制')
    } catch {
      showToast(item.path)
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-6xl space-y-4 px-5 py-5">
          <section className="relative overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-amber-500 via-orange-600 to-rose-600 p-6 text-white shadow-lift">
            <div className="absolute -right-16 -top-16 h-56 w-56 rounded-full bg-white/15 blur-3xl" />
            <div className="relative flex flex-wrap items-start justify-between gap-5">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[11px] font-medium text-white/75">
                  <Boxes size={13} /> 离线软件库
                </div>
                <h2 className="mt-2 text-2xl font-semibold tracking-tight">一个界面装下所有装机工具</h2>
                <p className="mt-1 max-w-xl text-xs leading-relaxed text-white/80">
                  扫描本地软件库目录，按分类查找安装包、压缩包和文档。运行前会二次确认，只允许库内程序。
                </p>
                <p className="mt-2 truncate text-[11px] text-white/65" title={overview?.root}>
                  根目录：{overview?.root || '读取中…'}
                </p>
              </div>
              <div className="flex flex-col items-end gap-2">
                <div className="grid grid-cols-3 gap-2">
                  {[
                    ['条目', overview?.total ?? 0],
                    ['安装包', kinds.installer ?? 0],
                    ['文档', kinds.doc ?? 0],
                  ].map(([label, value]) => (
                    <div key={String(label)} className="rounded-xl border border-white/15 bg-white/10 px-4 py-2.5 text-center backdrop-blur">
                      <div className="text-lg font-semibold leading-tight">{value}</div>
                      <div className="mt-0.5 text-[10px] text-white/70">{label}</div>
                    </div>
                  ))}
                </div>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
                    onClick={refreshAll}
                  >
                    <RefreshCw size={14} /> 刷新
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    className="border-0 bg-white/15 text-white backdrop-blur hover:bg-white/25"
                    onClick={chooseRoot}
                  >
                    <Settings2 size={14} /> 更换目录
                  </Button>
                </div>
              </div>
            </div>
          </section>

          {error ? <ErrorNote>{error}</ErrorNote> : null}
          {toast ? (
            <div className="rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div>
          ) : null}

          {overview && !overview.exists ? (
            <Card className="p-5">
              <Empty
                title="软件库目录不存在"
                desc={overview.root ? `当前配置：${overview.root}` : '请选择软件库根目录。'}
                action={
                  <Button size="sm" variant="primary" onClick={chooseRoot}>
                    <FolderOpen size={14} /> 选择目录
                  </Button>
                }
              />
            </Card>
          ) : null}

          <Card className="p-4">
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative min-w-[220px] flex-1">
                <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
                <Input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="搜索软件名、路径或分类，例如：解压 / 驱动 / 远程"
                  className="pl-9"
                />
              </div>
              <Tabs value={kind} items={KINDS} onChange={(value) => setKind(value)} />
            </div>

            <div className="mt-3 flex gap-1.5 overflow-x-auto pb-1">
              <button
                onClick={() => setCategory('')}
                className={cn(
                  'shrink-0 rounded-full px-3 py-1.5 text-[11px] font-medium transition-colors',
                  category === '' ? 'bg-accent text-white' : 'bg-line/50 text-muted hover:text-ink',
                )}
              >
                全部分类
              </button>
              {categories.map((item) => (
                <button
                  key={item.name}
                  onClick={() => setCategory(item.name === category ? '' : item.name)}
                  className={cn(
                    'shrink-0 rounded-full px-3 py-1.5 text-[11px] font-medium transition-colors',
                    category === item.name ? 'bg-accent text-white' : 'bg-line/50 text-muted hover:text-ink',
                  )}
                >
                  {item.name}
                  <span className="ml-1 opacity-70">{item.count}</span>
                </button>
              ))}
            </div>
          </Card>

          <Card className="p-5">
            <SectionHead
              title="软件条目"
              desc={
                result
                  ? `匹配 ${result.total} 项${result.total >= 200 ? '（仅显示前 200 项，请用搜索缩小范围）' : ''}`
                  : '正在读取软件库…'
              }
              extra={
                <IconButton aria-label="刷新" onClick={() => search(true)} disabled={loading}>
                  <RefreshCw size={15} className={cn(loading && 'animate-spin')} />
                </IconButton>
              }
            />

            {loading && !items.length ? (
              <div className="flex items-center gap-2 py-12 text-xs text-muted">
                <Spinner /> 正在扫描目录…
              </div>
            ) : null}

            {!loading && !items.length && overview?.exists ? (
              <div className="mt-4">
                <Empty
                  title="没有匹配的软件"
                  desc="换个关键词，或切换到“全部分类”。软件库只索引 exe/msi/bat/cmd/lnk、压缩包和常见文档。"
                />
              </div>
            ) : null}

            <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {items.map((item) => (
                <div
                  key={item.path}
                  className="group flex flex-col rounded-xl border border-line bg-bg/50 p-3 transition-colors hover:border-accent/40"
                >
                  <div className="flex items-start gap-2">
                    <span className="mt-0.5 shrink-0 text-accent">
                      {item.kind === 'installer' ? (
                        <Package size={15} />
                      ) : item.kind === 'archive' ? (
                        <Archive size={15} />
                      ) : (
                        <FileText size={15} />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-semibold text-ink" title={item.name}>
                        {item.name}
                      </p>
                      <p className="mt-0.5 truncate text-[10px] text-muted" title={item.rel}>
                        {item.rel}
                      </p>
                    </div>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <Chip tone={KIND_TONE[item.kind] || 'muted'}>{KIND_LABEL[item.kind] || item.kind}</Chip>
                    <span className="text-[10px] uppercase text-muted">{item.ext}</span>
                    <span className="text-[10px] text-muted">{fmtBytes(item.size)}</span>
                    <span className="ml-auto text-[10px] text-muted">{formatTime(item.modified)}</span>
                  </div>

                  <div className="mt-2 flex gap-1.5">
                    <Button
                      size="sm"
                      variant={item.kind === 'installer' ? 'soft' : 'secondary'}
                      className="h-7 flex-1 px-2 text-[11px]"
                      onClick={() => setPending(item)}
                    >
                      <Play size={12} /> {item.kind === 'installer' ? '运行' : '打开'}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 px-2 text-[11px]"
                      onClick={() => copyPath(item)}
                    >
                      复制路径
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="安装包" value={kinds.installer ?? 0} />
            <Stat label="压缩包" value={kinds.archive ?? 0} />
            <Stat label="文档" value={kinds.doc ?? 0} />
            <Stat label="分类" value={categories.length} />
          </div>

          <p className="text-[11px] leading-relaxed text-muted">
            安全边界：只索引软件库目录；运行安装包会先弹出确认；不会自动安装、不写注册表、不修改系统设置。
          </p>
        </div>
      </div>

      <Modal
        open={Boolean(pending)}
        title={pending?.kind === 'installer' ? '确认运行安装包' : '用默认程序打开'}
        desc={pending?.kind === 'installer' ? '安装向导会以当前用户权限启动，请确认来源可信。' : '会用系统关联程序打开该文件。'}
        onClose={() => setPending(null)}
        footer={
          <>
            <Button size="sm" variant="ghost" onClick={() => setPending(null)} disabled={launching}>
              取消
            </Button>
            <Button size="sm" variant="primary" onClick={confirmOpen} disabled={launching}>
              {launching ? <Spinner className="h-3.5 w-3.5" /> : <Play size={14} />}
              确认
            </Button>
          </>
        }
      >
        {pending ? (
          <div className="space-y-2 text-xs">
            <p className="font-semibold text-ink">{pending.name}</p>
            <p className="break-all rounded-lg bg-bg px-3 py-2 font-mono text-[11px] text-muted">{pending.path}</p>
            <p className="text-muted">
              {KIND_LABEL[pending.kind] || pending.kind} · {fmtBytes(pending.size)} · {formatTime(pending.modified)}
            </p>
            {pending.kind !== 'installer' ? (
              <p className="text-muted">非安装包不会调用安装程序，只会交给系统默认程序打开。</p>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  )
}
