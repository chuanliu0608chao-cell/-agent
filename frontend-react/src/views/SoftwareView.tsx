import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Archive,
  FileText,
  FolderOpen,
  Package,
  Pin,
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
  Chip,
  Empty,
  ErrorNote,
  IconButton,
  Input,
  Modal,
  Spinner,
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

function categoryText(name: string, label?: string): string {
  if (label && label.trim()) return label.trim()
  return name.replace(/^\d{2}[-_]/, '') || name
}

function placeLine(item: sys.ShelfItem): string {
  const cat = categoryText(item.category, item.category_label)
  const sub = item.subcategory ? item.subcategory.replace(/^\d{2}[-_]/, '') : ''
  return [cat, sub].filter(Boolean).join(' · ')
}

export function SoftwareView() {
  const [params] = useSearchParams()
  const paramQ = params.get('q') || ''
  const [overview, setOverview] = useState<sys.ShelfOverview | null>(null)
  const [result, setResult] = useState<sys.ShelfSearchResult | null>(null)
  const [query, setQuery] = useState(paramQ)
  const [category, setCategory] = useState('')
  const [kind, setKind] = useState<KindKey>('')
  const [coreOnly, setCoreOnly] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [pending, setPending] = useState<sys.ShelfItem | null>(null)
  const [detail, setDetail] = useState<sys.ShelfItem | null>(null)
  const [detailNote, setDetailNote] = useState('')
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
        const scope = !coreOnly || query.trim() || category ? 'all' : 'core'
        const res = await sys.shelfSearch(query, category, kind, 200, force, scope)
        setResult(res)
      } catch (err) {
        setError(msg(err))
      } finally {
        setLoading(false)
      }
    },
    [query, category, kind, coreOnly],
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
  const coreCategories = useMemo(
    () => categories.filter((item) => (item.role || 'keep') === 'keep'),
    [categories],
  )
  const moreCategories = useMemo(
    () => categories.filter((item) => (item.role || 'keep') !== 'keep'),
    [categories],
  )
  const items = useMemo(() => {
    const rank: Record<string, number> = { installer: 0, archive: 1, doc: 2, other: 3 }
    return [...(result?.items || [])].sort((a, b) => {
      const pin = Number(Boolean(b.pinned)) - Number(Boolean(a.pinned))
      if (pin !== 0) return pin
      const uses = (b.use_count || 0) - (a.use_count || 0)
      if (uses !== 0) return uses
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
        if (res?.ok) {
          showToast(`已用默认程序打开「${pending.name}」`)
          await sys.shelfNoteUse(pending.path)
        } else setError(res?.error || '打开失败')
      }
      setPending(null)
      if (pending) await search(true)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLaunching(false)
    }
  }

  async function togglePin(item: sys.ShelfItem) {
    try {
      const res = await sys.shelfPin(item.path, !item.pinned)
      if (res?.ok) {
        showToast(item.pinned ? '已取消置顶' : '已置顶')
        await search(true)
      } else setError(res?.error || '置顶失败')
    } catch (err) {
      setError(msg(err))
    }
  }

  function installEssential(item: sys.ShelfEssential) {
    if (item.local && item.path) {
      setPending({
        name: item.name,
        file: item.name,
        path: item.path,
        rel: item.path,
        category: '',
        subcategory: '',
        ext: 'exe',
        kind: 'installer',
        size: 0,
        modified: 0,
      })
      return
    }
    if (!item.url) return
    sys.openWebPage(item.url).then((res) => {
      if (res?.ok) showToast(`已打开「${item.name}」官网`)
      else setError(res?.error || '打不开官网')
    }).catch((err) => setError(msg(err)))
  }

  async function copyPath(item: sys.ShelfItem) {
    try {
      await navigator.clipboard.writeText(item.path)
      showToast('路径已复制')
    } catch {
      showToast(item.path)
    }
  }

  async function openShelf(path: string) {
    try {
      const res = await sys.shelfReveal(path)
      if (res?.ok) showToast(res.kind === 'dir' ? '已打开软件库文件夹' : '已在资源管理器中定位')
      else setError(res?.error || '打不开这个位置')
    } catch (err) {
      setError(msg(err))
    }
  }

  async function openDetail(item: sys.ShelfItem) {
    setDetail(item)
    setDetailNote('')
    try {
      const res = await sys.shelfDetail(item.path)
      if (res?.ok) setDetailNote(res.note || '')
    } catch {
      setDetailNote('')
    }
  }

  function renderCategory(item: { name: string; label?: string; count: number; role?: string }) {
    const active = category === item.name
    return (
      <button
        key={item.name}
        type="button"
        title={item.name}
        onClick={() => setCategory(item.name === category ? '' : item.name)}
        className={cn(
          'flex shrink-0 items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors md:w-full',
          active ? 'bg-accent font-medium text-white' : 'hover:bg-line/60',
          !active && item.role && item.role !== 'keep' ? 'text-muted' : !active && 'text-ink',
        )}
      >
        <span className="truncate">{categoryText(item.name, item.label)}</span>
        <span className={cn('shrink-0 text-[10px] tabular-nums', active ? 'text-white/75' : 'text-muted')}>{item.count}</span>
      </button>
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-card/80 px-4 py-3">
        <div className="min-w-[140px]">
          <h2 className="text-lg font-semibold tracking-tight text-ink">软件管家</h2>
          <p className="text-[11px] leading-relaxed text-muted">点名称看说明，确认后再安装。</p>
        </div>
        {overview?.exists && overview.root ? (
          <button
            type="button"
            className="flex min-w-0 max-w-full items-center gap-1.5 text-left text-[11px] text-muted underline-offset-2 hover:text-accent hover:underline"
            title="在资源管理器中打开这个文件夹"
            onClick={() => openShelf(overview.root)}
          >
            <FolderOpen size={13} className="shrink-0" />
            <span className="truncate">{overview.root}</span>
          </button>
        ) : (
          <p className="text-[11px] text-muted">当前没有本地软件库</p>
        )}
        <div className="ml-auto flex items-center gap-2">
          <span className="hidden text-[11px] text-muted sm:inline">
            {overview?.total ?? 0} 个文件 · 安装包 {kinds.installer ?? 0}
          </span>
          <Button size="sm" variant="secondary" onClick={refreshAll}>
            <RefreshCw size={14} /> 刷新
          </Button>
          <Button size="sm" variant="secondary" onClick={chooseRoot}>
            <Settings2 size={14} /> 更换目录
          </Button>
        </div>
      </header>

      {error ? <div className="px-4 pt-3"><ErrorNote>{error}</ErrorNote></div> : null}
      {toast ? (
        <div className="mx-4 mt-3 rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div>
      ) : null}

      {overview?.essentials?.length ? (
        <div className="shrink-0 border-b border-line">
          <div className="flex items-baseline justify-between px-4 pt-3">
            <h3 className="text-[13px] font-semibold text-ink">常用软件</h3>
            <p className="text-[11px] text-muted">库里有就安装，没有就打开官网</p>
          </div>
          <div className="flex gap-2 overflow-x-auto px-4 py-3">
            {overview.essentials.map((item) => (
              <div key={item.id} className="flex w-40 shrink-0 flex-col rounded-xl border border-line bg-card px-3 py-2.5">
                <div className="truncate text-sm font-medium text-ink">{item.name}</div>
                <div className="mt-0.5 truncate text-[11px] text-muted">{item.local ? '库里有安装包' : item.why}</div>
                <Button
                  size="sm"
                  variant={item.local ? 'soft' : 'secondary'}
                  className="mt-2 h-7 w-full px-2 text-[11px]"
                  onClick={() => installEssential(item)}
                >
                  {item.local ? '安装' : '官网'}
                </Button>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {!overview ? (
        <div className="flex items-center gap-2 px-4 py-8 text-xs text-muted">
          <Spinner /> 正在读取软件库…
        </div>
      ) : null}

      {overview && !overview.exists ? (
        <div className="px-4 py-4">
          <Empty
            title="这台电脑没有本地软件库"
            desc="从上面的官网安装常用软件。上门用的 U 盘会自动扫描程序旁边的软件库。"
            action={
              <Button size="sm" variant="primary" onClick={chooseRoot}>
                <FolderOpen size={14} /> 选择目录
              </Button>
            }
          />
        </div>
      ) : null}

      {overview?.exists ? (
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          <aside className="flex shrink-0 flex-col border-b border-line bg-card/40 md:w-48 md:border-b-0 md:border-r">
            <div className="flex gap-1 overflow-x-auto px-2 py-2 md:min-h-0 md:flex-1 md:flex-col md:overflow-y-auto md:overflow-x-hidden md:py-3">
              <button
                type="button"
                onClick={() => setCategory('')}
                className={cn(
                  'flex shrink-0 items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs md:w-full',
                  category === '' ? 'bg-accent font-medium text-white' : 'text-ink hover:bg-line/60',
                )}
              >
                <span>全部</span>
                <span className={cn('text-[10px] tabular-nums', category === '' ? 'text-white/75' : 'text-muted')}>{overview.total}</span>
              </button>
              {coreCategories.map((item) => renderCategory(item))}
              {moreCategories.length ? (
                <div className="hidden px-2.5 pb-1 pt-3 text-[10px] font-medium tracking-wide text-muted md:block">更多</div>
              ) : null}
              {moreCategories.map((item) => renderCategory(item))}
            </div>
            <button
              type="button"
              onClick={() => setCoreOnly((value) => !value)}
              className={cn(
                'mx-2 mb-2 shrink-0 rounded-lg px-2.5 py-1.5 text-left text-[11px]',
                coreOnly ? 'bg-accent-soft font-medium text-accent' : 'text-muted hover:bg-line/60 hover:text-ink',
              )}
            >
              {coreOnly ? '只看常用分类' : '正在看全部分类'}
            </button>
          </aside>

          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-line px-4 py-3">
              <div className="relative min-w-[200px] flex-1">
                <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
                <Input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="搜索软件名或文件名，例如：解压 / 驱动 / WPS_Setup"
                  className="pl-9"
                />
              </div>
              <Tabs value={kind} items={KINDS} onChange={(value) => setKind(value)} />
              <IconButton aria-label="刷新" onClick={() => search(true)} disabled={loading}>
                <RefreshCw size={15} className={cn(loading && 'animate-spin')} />
              </IconButton>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
              <div className="mb-3 flex items-baseline justify-between gap-3">
                <h3 className="text-[15px] font-semibold text-ink">
                  {category ? categoryText(category, categories.find((item) => item.name === category)?.label) : '软件目录'}
                </h3>
                <p className="text-[11px] text-muted">
                  {result
                    ? `${result.total} 项${result.total >= 200 ? '，只显示前 200 项' : ''}`
                    : '正在读取软件库…'}
                </p>
              </div>

              {loading && !items.length ? (
                <div className="flex items-center gap-2 py-12 text-xs text-muted">
                  <Spinner /> 正在扫描目录…
                </div>
              ) : null}

              {!loading && !items.length ? (
                <Empty
                  title="没有匹配的软件"
                  desc="换个关键词，或在左侧切换分类。也可以直接搜安装包原来的文件名。"
                />
              ) : null}

              <div className="grid gap-3 sm:grid-cols-2">
                {items.map((item) => (
                  <div
                    key={item.path}
                    className="flex flex-col rounded-2xl border border-line bg-card p-4 transition-colors hover:border-accent/40"
                  >
                    <div className="flex items-start gap-3">
                      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                        {item.kind === 'installer' ? (
                          <Package size={18} />
                        ) : item.kind === 'archive' ? (
                          <Archive size={18} />
                        ) : (
                          <FileText size={18} />
                        )}
                      </span>
                      <div className="min-w-0 flex-1">
                        <button
                          type="button"
                          className="line-clamp-2 w-full text-left text-[15px] font-semibold leading-snug text-ink hover:text-accent"
                          title="查看说明"
                          onClick={() => openDetail(item)}
                        >
                          {item.name}
                        </button>
                        <p className="mt-1 truncate text-[11px] text-muted">{placeLine(item)}</p>
                      </div>
                    </div>

                    {item.ability ? (
                      <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-muted">{item.ability}</p>
                    ) : null}

                    <div className="mt-3 flex flex-wrap items-center gap-1.5">
                      <Chip tone={KIND_TONE[item.kind] || 'muted'}>{KIND_LABEL[item.kind] || item.kind}</Chip>
                      {item.pinned ? <Chip tone="accent">置顶</Chip> : null}
                      {item.absorbed ? <Chip tone="muted">已内置</Chip> : null}
                      <span className="text-[11px] text-muted">{fmtBytes(item.size)}</span>
                      {item.use_count ? <span className="text-[11px] text-muted">用过 {item.use_count} 次</span> : null}
                    </div>

                    <div className="mt-3 flex gap-1.5">
                      <Button
                        size="sm"
                        variant={item.kind === 'installer' ? 'soft' : 'secondary'}
                        className="h-8 flex-1"
                        onClick={() => setPending(item)}
                      >
                        <Play size={13} /> {item.kind === 'installer' ? '安装' : '打开'}
                      </Button>
                      <Button
                        size="sm"
                        variant={item.pinned ? 'soft' : 'ghost'}
                        className="h-8 px-2"
                        onClick={() => togglePin(item)}
                      >
                        <Pin size={13} /> {item.pinned ? '已置顶' : '置顶'}
                      </Button>
                      <Button size="sm" variant="ghost" className="h-8 px-2" onClick={() => openShelf(item.path)}>
                        位置
                      </Button>
                    </div>
                  </div>
                ))}
              </div>

              <p className="mt-4 text-[11px] leading-relaxed text-muted">
                安装前会再确认一次，并且只打开软件库里的程序。没有删除硬盘上的文件。
              </p>
            </div>
          </div>
        </div>
      ) : null}

      <Modal
        open={Boolean(detail)}
        title={detail?.name || '软件说明'}
        desc={detail ? placeLine(detail) : ''}
        onClose={() => setDetail(null)}
        footer={
          detail ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => openShelf(detail.path)}>
                <FolderOpen size={14} /> 打开位置
              </Button>
              <Button size="sm" variant="ghost" onClick={() => copyPath(detail)}>
                复制路径
              </Button>
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  const item = detail
                  setDetail(null)
                  setPending(item)
                }}
              >
                <Play size={14} /> {detail.kind === 'installer' ? '安装' : '打开'}
              </Button>
            </>
          ) : null
        }
      >
        {detail ? (
          <div className="space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <Chip tone={KIND_TONE[detail.kind] || 'muted'}>{KIND_LABEL[detail.kind] || detail.kind}</Chip>
              {detail.absorbed ? <Chip tone="muted">智能体已能处理</Chip> : null}
              <span className="text-[11px] text-muted">{fmtBytes(detail.size)}</span>
              <span className="text-[11px] text-muted">{formatTime(detail.modified)}</span>
            </div>
            {detail.file && detail.file !== detail.name ? (
              <p className="font-mono text-[11px] text-muted">{detail.file}</p>
            ) : null}
            {detail.ability ? <p className="leading-relaxed text-ink">{detail.ability}</p> : null}
            {detail.native_tool ? (
              <p className="text-muted">对话里可以直接调用 {detail.native_tool}，不必先打开这个安装包。</p>
            ) : null}
            {detailNote ? (
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-bg px-3 py-2 text-[11px] leading-relaxed text-muted">{detailNote}</pre>
            ) : (
              <p className="text-muted">这个目录旁边没有说明.txt。</p>
            )}
            <button
              type="button"
              className="break-all text-left font-mono text-[11px] text-accent underline-offset-2 hover:underline"
              onClick={() => openShelf(detail.path)}
            >
              {detail.path}
            </button>
          </div>
        ) : null}
      </Modal>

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
            {pending.file && pending.file !== pending.name ? (
              <p className="font-mono text-[11px] text-muted">{pending.file}</p>
            ) : null}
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
