import { useCallback, useEffect, useState } from 'react'
import { Check, Hammer, History, Play, RefreshCw, ShieldCheck } from 'lucide-react'
import * as api from '../../lib/api'
import { msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Modal, RiskChip, SectionHead, Spinner } from '../../components/ui'

export function RepairTab() {
  const [groups, setGroups] = useState<api.ActionGroup[]>([])
  const [running, setRunning] = useState('')
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [confirm, setConfirm] = useState<api.ActionInfo | null>(null)
  const [snapshots, setSnapshots] = useState<Awaited<ReturnType<typeof api.listSnapshots>> | null>(null)

  const load = useCallback(async () => {
    setError('')
    try {
      const [res, snaps] = await Promise.all([api.getActions(), api.listSnapshots()])
      if (res.ok) setGroups(res.groups || [])
      else setError(res.error || '读取动作失败')
      if (snaps.ok) setSnapshots(snaps)
    } catch (err) {
      setError(msg(err))
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function execute(action: api.ActionInfo) {
    setConfirm(null)
    setRunning(action.id)
    setToast('')
    try {
      const res = await api.runAction(action.id)
      setToast(res.ok ? `${action.name}：${res.title || res.detail || '完成'}` : `${action.name} 失败：${res.detail || res.reason_label || '未知原因'}`)
      if (res.ok) load()
    } catch (err) {
      setToast(`${action.name} 失败：${msg(err)}`)
    } finally {
      setRunning('')
    }
  }

  async function createSnapshot() {
    const res = await api.createSnapshot('修复前手动快照').catch(() => null)
    if (res?.ok) {
      setToast(`快照已创建：${res.snapshot_id || res.path || ''}`)
      load()
    } else {
      setToast(res?.error || '创建快照失败')
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="智能修复" desc="所有动作都在白名单内，逐条确认；执行前可先创建快照。" />
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" onClick={createSnapshot}>
            <ShieldCheck size={14} /> 创建快照
          </Button>
          <Button size="sm" variant="secondary" onClick={load}>
            <RefreshCw size={14} /> 刷新
          </Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}
      {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-4">
          {groups.map((group) => (
            <Card key={group.key} className="p-5">
              <div className="flex items-center gap-2">
                <Hammer size={15} className="text-accent" />
                <h3 className="text-sm font-semibold text-ink">{group.title}</h3>
                <Chip tone={group.key === 'high' ? 'bad' : group.key === 'medium' ? 'warn' : 'ok'}>{group.items.length} 个动作</Chip>
              </div>
              <p className="mt-1 text-[11px] text-muted">{group.note}</p>
              <div className="mt-3 space-y-2">
                {group.items.map((item) => (
                  <div key={item.id} className="rounded-xl border border-line bg-bg/50 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold text-ink">{item.name}</span>
                      <RiskChip risk={item.risk} />
                      {item.reversible ? <Chip tone="ok">可回滚</Chip> : <Chip tone="warn">不可自动回滚</Chip>}
                      {item.requires_elevation ? <Chip tone="muted">需提权</Chip> : null}
                      <Button
                        size="sm"
                        variant="secondary"
                        className="ml-auto"
                        disabled={running === item.id}
                        onClick={() => (item.risk === 'low' ? execute(item) : setConfirm(item))}
                      >
                        {running === item.id ? <Spinner className="h-3 w-3" /> : <Play size={12} />} 执行
                      </Button>
                    </div>
                    <p className="mt-1.5 text-[11px] leading-relaxed text-muted">{item.description}</p>
                    <p className="mt-1 text-[10px] leading-relaxed text-muted/80">验证：{item.verify_hint}</p>
                  </div>
                ))}
              </div>
            </Card>
          ))}
          {!groups.length ? <p className="py-10 text-center text-xs text-muted">没有可执行动作</p> : null}
        </div>

        <Card className="h-fit p-5">
          <SectionHead title="最近快照" desc="注册表、服务与网络配置的回滚点。" />
          <div className="mt-3 space-y-2">
            {snapshots?.items?.slice(0, 8).map((item) => (
              <div key={item.snapshot_id} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex items-center gap-2">
                  <History size={13} className="text-accent" />
                  <span className="truncate font-mono text-[11px] text-ink">{item.snapshot_id}</span>
                </div>
                <p className="mt-1 text-[10px] text-muted">{item.created_at}</p>
                <p className="truncate text-[10px] text-muted">{item.reason || '—'}</p>
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-1 px-0 text-accent"
                  onClick={async () => {
                    const res = await api.restoreSnapshot(item.snapshot_id).catch(() => null)
                    setToast(res?.ok ? res.message || '已回滚' : res?.error || '回滚失败')
                  }}
                >
                  回滚到此快照
                </Button>
              </div>
            ))}
            {!snapshots?.items?.length ? (
              <p className="rounded-xl border border-dashed border-line py-8 text-center text-[11px] text-muted">
                还没有快照
              </p>
            ) : null}
          </div>
        </Card>
      </div>

      <Modal
        open={Boolean(confirm)}
        title="确认执行修复动作"
        desc={confirm?.description}
        onClose={() => setConfirm(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirm(null)}>取消</Button>
            <Button variant="danger" onClick={() => confirm && execute(confirm)}>
              <Check size={14} /> 执行
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-xs text-muted">
          <div className="flex items-center gap-2">
            <span className="font-mono text-ink">{confirm?.id}</span>
            <RiskChip risk={confirm?.risk} />
          </div>
          <p>安全影响：{confirm?.security_impact || '—'}</p>
          <p>验证方式：{confirm?.verify_hint || '—'}</p>
        </div>
      </Modal>
    </div>
  )
}
