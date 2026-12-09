import { useCallback, useEffect, useState } from 'react'
import { History, RefreshCw, RotateCcw, ShieldCheck } from 'lucide-react'
import * as api from '../../lib/api'
import { msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, SectionHead, Spinner } from '../../components/ui'

export function SnapshotsTab() {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.listSnapshots>> | null>(null)
  const [caps, setCaps] = useState<Awaited<ReturnType<typeof api.snapshotCapabilities>> | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [list, capabilities] = await Promise.all([api.listSnapshots(), api.snapshotCapabilities()])
      if (list.ok) setData(list)
      else setError(list.error || '读取快照失败')
      if (capabilities.ok) setCaps(capabilities)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="快照与回滚" desc="修复前保存注册表、服务、网络配置；需要时可一键回滚。" />
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="primary"
            onClick={async () => {
              const res = await api.createSnapshot('手动创建').catch(() => null)
              setToast(res?.ok ? `快照已创建：${res.snapshot_id || ''}` : res?.error || '创建失败')
              load()
            }}
          >
            <ShieldCheck size={14} /> 新建快照
          </Button>
          <Button size="sm" variant="secondary" onClick={load}>
            <RefreshCw size={14} /> 刷新
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <Card className="p-5">
          <SectionHead title="快照列表" desc="按时间倒序排列。" />
          {loading ? (
            <div className="mt-4 flex items-center gap-2 text-xs text-muted"><Spinner /> 读取中…</div>
          ) : (
            <div className="mt-4 space-y-2">
              {data?.items?.map((item) => (
                <div key={item.snapshot_id} className="rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <History size={13} className="text-accent" />
                    <span className="font-mono text-[11px] font-medium text-ink">{item.snapshot_id}</span>
                    <Chip tone="muted">{item.created_at}</Chip>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="ml-auto text-accent"
                      onClick={async () => {
                        const res = await api.restoreSnapshot(item.snapshot_id).catch(() => null)
                        setToast(res?.ok ? res.message || '已回滚' : res?.error || '回滚失败')
                      }}
                    >
                      <RotateCcw size={12} /> 回滚
                    </Button>
                  </div>
                  <p className="mt-1 text-[11px] text-muted">{item.reason || '—'}</p>
                  {item.services_state ? (
                    <p className="mt-1 text-[10px] text-muted/80">
                      服务 {Object.keys(item.services_state).length} 项 · 网络配置已记录
                    </p>
                  ) : null}
                </div>
              ))}
              {!data?.items?.length ? (
                <p className="rounded-xl border border-dashed border-line py-10 text-center text-xs text-muted">还没有快照</p>
              ) : null}
            </div>
          )}
        </Card>

        <Card className="h-fit p-5">
          <SectionHead title="快照范围" desc="不同版本包含的内容可能不同。" />
          <div className="mt-3 space-y-3 text-[11px] leading-relaxed text-muted">
            <div>
              <div className="mb-1 font-semibold text-ink">包含</div>
              <p>{caps?.included?.join('、') || '注册表关键项、服务状态、网络配置'}</p>
            </div>
            <div>
              <div className="mb-1 font-semibold text-ink">不包含</div>
              <p>{caps?.excluded?.join('、') || '用户文件、驱动二进制'}</p>
            </div>
            <div>
              <div className="mb-1 font-semibold text-ink">保存位置</div>
              <p className="break-all font-mono text-[10px]">{caps?.dir || '—'}</p>
            </div>
          </div>
        </Card>
      </div>
    </div>
  )
}
