import { useCallback, useEffect, useMemo, useState } from 'react'
import { BookOpen, Camera, History, Search, Sparkles } from 'lucide-react'
import * as api from '../../lib/api'
import { msg } from '../../lib/utils'
import { Button, Card, Chip, ErrorNote, Input, SectionHead, Spinner } from '../../components/ui'

export function KnowledgeTab() {
  const [items, setItems] = useState<Awaited<ReturnType<typeof api.knowledgeList>>['items']>([])
  const [scenes, setScenes] = useState<string[]>([])
  const [stats, setStats] = useState<{ total: number; executable: number; advisory: number } | null>(null)
  const [query, setQuery] = useState('')
  const [scene, setScene] = useState('')
  const [experiences, setExperiences] = useState<api.ExperienceCase[]>([])
  const [expStats, setExpStats] = useState<Awaited<ReturnType<typeof api.experienceStats>> | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [shotBusy, setShotBusy] = useState(false)
  const [shotResult, setShotResult] = useState<Awaited<ReturnType<typeof api.screenshotDiagnose>> | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [knowledge, exp, statsRes] = await Promise.all([api.knowledgeList(), api.experienceList('', '', 12, 0), api.experienceStats()])
      if (knowledge.ok) {
        setItems(knowledge.items || [])
        setScenes(knowledge.scenes || [])
        setStats(knowledge.stats || null)
      } else {
        setError(knowledge.error || '读取知识库失败')
      }
      if (exp.ok) setExperiences(exp.items || [])
      if (statsRes.ok) setExpStats(statsRes)
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function search() {
    if (!query.trim()) {
      load()
      return
    }
    setLoading(true)
    try {
      const res = await api.knowledgeSearch(query.trim())
      if (res.ok) setItems(res.items || [])
      else setError(res.error || '搜索失败')
    } catch (err) {
      setError(msg(err))
    } finally {
      setLoading(false)
    }
  }

  async function recognizeScreenshot() {
    setShotBusy(true)
    setError('')
    setShotResult(null)
    try {
      const res = await api.screenshotPickAndDiagnose()
      if (res.canceled) return
      if (!res.ok) {
        setError(res.error || '截图识别失败')
        return
      }
      setShotResult(res)
      if (res.matches?.length) setItems(res.matches.map((m) => ({
        code: m.code, aliases: [], scene: m.scene, root_cause: m.root_cause,
        checks: m.checks, action: m.action, risk: m.risk, action_id: m.action_id,
      })))
    } catch (err) {
      setError(msg(err))
    } finally {
      setShotBusy(false)
    }
  }

  const filtered = useMemo(() => (scene ? items.filter((item) => item.scene === scene) : items), [items, scene])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHead title="知识库" desc="错误码、故障场景与经验案例；可检索，也可交给智能体参考。" />
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => event.key === 'Enter' && search()}
              placeholder="0x11b / 队列卡住 / 驱动"
              className="h-9 w-64 pl-8"
            />
          </div>
          <Button size="sm" variant="primary" onClick={search}>检索</Button>
        </div>
      </div>

      {error ? <ErrorNote>{error}</ErrorNote> : null}

      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Camera size={16} className="text-accent" />
            <SectionHead title="截图识别" desc="选择报错截图，自动 OCR 识别错误码并匹配知识库（离线，不上传）。" />
          </div>
          <Button size="sm" variant="primary" onClick={recognizeScreenshot} disabled={shotBusy}>
            {shotBusy ? <Spinner /> : null}{shotBusy ? '识别中…' : '选择截图并识别'}
          </Button>
        </div>
        {shotResult ? (
          <div className="mt-3 space-y-2">
            <div className="rounded-xl border border-line bg-bg/50 p-3">
              <div className="text-[10px] font-semibold text-muted">识别文本</div>
              <p className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-ink">{shotResult.text || '（未识别到文字）'}</p>
              {shotResult.codes?.length ? (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <span className="text-[10px] text-muted">错误码：</span>
                  {shotResult.codes.map((code) => <Chip key={code} tone="accent">{code}</Chip>)}
                </div>
              ) : null}
            </div>
            {shotResult.matches?.length ? (
              <div className="space-y-2">
                {shotResult.matches.map((m) => (
                  <div key={m.code} className="rounded-xl border border-line bg-bg/50 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-accent">{m.code}</span>
                      <Chip tone="muted">{m.scene}</Chip>
                      <Chip tone={m.risk === 'high' ? 'bad' : m.risk === 'medium' ? 'warn' : 'ok'}>{m.risk}</Chip>
                      {m.action_executable ? <Chip tone="ok">可执行修复</Chip> : <Chip tone="muted">仅建议</Chip>}
                    </div>
                    <p className="mt-1.5 text-[11px] leading-relaxed text-ink">{m.root_cause}</p>
                    {m.checks?.length ? (
                      <ul className="mt-1.5 space-y-0.5">
                        {m.checks.slice(0, 5).map((check, index) => (
                          <li key={index} className="text-[10px] leading-relaxed text-muted">· {check}</li>
                        ))}
                      </ul>
                    ) : null}
                    <p className="mt-1 text-[10px] leading-relaxed text-muted/80">处理：{m.action}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="py-3 text-center text-xs text-muted">未匹配到已知错误码，可尝试手动输入现象检索</p>
            )}
          </div>
        ) : null}
      </Card>

      <div className="grid gap-2 sm:grid-cols-3">
        <Card className="px-4 py-3">
          <div className="text-lg font-semibold text-ink">{stats?.total ?? '—'}</div>
          <div className="text-[11px] text-muted">知识条目</div>
        </Card>
        <Card className="px-4 py-3">
          <div className="text-lg font-semibold text-ok">{stats?.executable ?? '—'}</div>
          <div className="text-[11px] text-muted">可执行动作</div>
        </Card>
        <Card className="px-4 py-3">
          <div className="text-lg font-semibold text-warn">{expStats?.total ?? '—'}</div>
          <div className="text-[11px] text-muted">经验案例</div>
        </Card>
      </div>

      <div className="flex flex-wrap gap-1.5">
        <button
          onClick={() => setScene('')}
          className={`rounded-full px-3 py-1 text-[11px] ${scene === '' ? 'bg-accent text-white' : 'bg-line/50 text-muted hover:text-ink'}`}
        >
          全部
        </button>
        {scenes.map((item) => (
          <button
            key={item}
            onClick={() => setScene(item)}
            className={`rounded-full px-3 py-1 text-[11px] ${scene === item ? 'bg-accent text-white' : 'bg-line/50 text-muted hover:text-ink'}`}
          >
            {item}
          </button>
        ))}
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center gap-2">
            <BookOpen size={15} className="text-accent" />
            <SectionHead title="错误码与场景" desc={`${filtered.length} 条`} />
          </div>
          {loading ? (
            <div className="mt-4 flex items-center gap-2 text-xs text-muted"><Spinner /> 读取中…</div>
          ) : (
            <div className="mt-3 space-y-2">
              {filtered.map((item) => (
                <div key={item.code} className="rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-accent">{item.code}</span>
                    <Chip tone="muted">{item.scene}</Chip>
                    <Chip tone={item.risk === 'high' ? 'bad' : item.risk === 'medium' ? 'warn' : 'ok'}>{item.risk}</Chip>
                    {item.action_id ? <Chip tone="accent">可执行</Chip> : null}
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-ink">{item.root_cause}</p>
                  {item.checks?.length ? (
                    <ul className="mt-1.5 space-y-0.5">
                      {item.checks.slice(0, 4).map((check, index) => (
                        <li key={index} className="text-[10px] leading-relaxed text-muted">· {check}</li>
                      ))}
                    </ul>
                  ) : null}
                  <p className="mt-1 text-[10px] leading-relaxed text-muted/80">处理：{item.action}</p>
                </div>
              ))}
              {!filtered.length ? <p className="py-8 text-center text-xs text-muted">没有匹配条目</p> : null}
            </div>
          )}
        </Card>

        <Card className="p-5">
          <div className="flex items-center gap-2">
            <History size={15} className="text-accent" />
            <SectionHead title="最近经验案例" desc="自动记录或手动沉淀的排障过程。" />
          </div>
          <div className="mt-3 space-y-2">
            {experiences.map((item) => (
              <div key={item.id} className="rounded-xl border border-line bg-bg/50 p-3">
                <div className="flex items-center gap-2">
                  <Sparkles size={12} className="text-accent" />
                  <span className="min-w-0 flex-1 truncate text-[11px] font-semibold text-ink">{item.symptom || item.error_code || '经验案例'}</span>
                  <Chip tone={item.verified ? 'ok' : 'muted'}>{item.status || 'open'}</Chip>
                </div>
                <p className="mt-1 line-clamp-2 text-[10px] leading-relaxed text-muted">{item.root_cause || item.resolution_note || '—'}</p>
                <p className="mt-1 text-[10px] text-muted/70">
                  {item.printer?.model || item.printer?.name || '未知机型'} · 命中 {item.hits ?? 0}
                </p>
              </div>
            ))}
            {!experiences.length ? (
              <p className="rounded-xl border border-dashed border-line py-8 text-center text-xs text-muted">还没有经验案例</p>
            ) : null}
          </div>
        </Card>
      </div>
    </div>
  )
}
