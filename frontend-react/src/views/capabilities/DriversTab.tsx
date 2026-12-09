import { useCallback, useEffect, useMemo, useState } from 'react'
import { Check, Disc3, FolderOpen, RefreshCw, Search, Sparkles, Wand2 } from 'lucide-react'
import * as api from '../../lib/api'
import { cn, fmtBytes, msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Input, Modal, SectionHead, Select, Spinner } from '../../components/ui'

export function DriversTab() {
  const [lib, setLib] = useState<Awaited<ReturnType<typeof api.getDriverLibrary>> | null>(null)
  const [recs, setRecs] = useState<api.RecommendItem[]>([])
  const [query, setQuery] = useState('')
  const [brand, setBrand] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [confirmPath, setConfirmPath] = useState<api.DriverLibraryItem | api.RecommendItem['item'] | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [res, rec] = await Promise.all([api.getDriverLibrary(), api.recommendDrivers()])
      if (res.ok) setLib(res)
      else setError(res.error || '读取驱动库失败')
      if (rec.ok) setRecs(rec.items || [])
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  function flash(text: string) {
    setToast(text)
    setTimeout(() => setToast(''), 3200)
  }

  async function open(path: string, select = false) {
    const res = await api.openDriver(path, select).catch(() => null)
    if (!res?.ok) flash(res?.error || '打开失败')
  }

  async function install(path: string) {
    setConfirmPath(null)
    const res = await api.installDriver(path).catch(() => null)
    flash(res?.ok ? res.message || '已启动安装' : res?.error || '安装失败')
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (lib?.items || []).filter((item) => {
      if (brand && item.brand !== brand) return false
      if (!q) return true
      return `${item.name} ${item.rel} ${item.brand} ${item.category}`.toLowerCase().includes(q)
    })
  }, [lib, query, brand])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="驱动库" desc="扫描本地驱动目录，按型号推荐；安装前会确认。" />
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted" />
            <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="型号 / 品牌 / 文件名" className="h-9 w-56 pl-8" />
          </div>
          <Select value={brand} onChange={(event) => setBrand(event.target.value)} className="w-36">
            <option value="">全部品牌</option>
            {(lib?.brands || []).map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </Select>
          <Button size="sm" variant="secondary" onClick={load}>
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-card px-3 py-2 text-[11px] text-muted">
        <FolderOpen size={13} className="text-accent" />
        <span className="truncate font-mono text-[10px]" title={lib?.root}>{lib?.root || '未设置驱动目录'}</span>
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto text-accent"
          onClick={async () => {
            const res = await api.chooseDriverRoot().catch(() => null)
            if (res?.ok) {
              flash(`驱动目录已切换到 ${res.root}`)
              load()
            }
          }}
        >
          更换目录
        </Button>
      </div>

      {recs.length ? (
        <Card className="p-5">
          <SectionHead title="型号推荐" desc="根据本机打印机 HWID 与本地驱动匹配。" />
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            {recs.slice(0, 6).map((rec) => (
              <div key={rec.item.path} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex items-center gap-2">
                  <Sparkles size={13} className="text-accent" />
                  <span className="min-w-0 flex-1 truncate text-xs font-semibold text-ink">{rec.item.name}</span>
                  <Chip tone={rec.level === 'high' ? 'ok' : rec.level === 'medium' ? 'warn' : 'muted'}>{rec.score} 分</Chip>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted">{rec.reason}</p>
                <p className="mt-1 font-mono text-[10px] text-muted/80">{rec.model || rec.hwid || '—'}</p>
                <div className="mt-2 flex gap-1">
                  <Button size="sm" variant="secondary" onClick={() => open(rec.item.path)}>打开</Button>
                  <Button size="sm" variant="primary" onClick={() => setConfirmPath(rec.item)}>安装</Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      ) : null}

      <Card className="p-5">
        <div className="flex items-center gap-2">
          <Disc3 size={15} className="text-accent" />
          <SectionHead title="本地驱动文件" desc={`共 ${lib?.total ?? filtered.length} 个，当前显示 ${Math.min(filtered.length, 80)} 个。`} />
        </div>
        {loading ? (
          <div className="mt-4 flex items-center gap-2 text-xs text-muted"><Spinner /> 扫描驱动目录…</div>
        ) : (
          <div className="mt-4 grid gap-2 md:grid-cols-2">
            {filtered.slice(0, 80).map((item) => (
              <div key={item.path} className="flex items-center gap-2 rounded-xl border border-line bg-bg/50 px-3 py-2.5">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
                  <Disc3 size={14} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[11px] font-medium text-ink" title={item.rel}>{item.name}</div>
                  <div className="truncate text-[10px] text-muted">
                    {item.brand || '未知品牌'} · {item.category || item.kind || '驱动'} · {fmtBytes(item.size)}
                  </div>
                </div>
                <Button size="sm" variant="ghost" onClick={() => open(item.path, true)}>打开</Button>
                <Button size="sm" variant="secondary" onClick={() => setConfirmPath(item)}>安装</Button>
              </div>
            ))}
            {!filtered.length ? (
              <p className="col-span-full rounded-xl border border-dashed border-line py-8 text-center text-xs text-muted">没有匹配的驱动</p>
            ) : null}
          </div>
        )}
      </Card>

      <Modal
        open={Boolean(confirmPath)}
        title="确认安装驱动"
        desc="将通过系统接口安装所选驱动包，可能需要管理员权限。"
        onClose={() => setConfirmPath(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmPath(null)}>取消</Button>
            <Button variant="primary" onClick={() => confirmPath && install(confirmPath.path)}>
              <Check size={14} /> 安装
            </Button>
          </>
        }
      >
        <p className="break-all font-mono text-[11px] text-ink">{confirmPath?.path}</p>
      </Modal>
    </div>
  )
}
