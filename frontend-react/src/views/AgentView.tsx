import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Plus,
  Sparkles,
  Square,
  Wrench,
} from 'lucide-react'
import * as api from '../lib/api'
import { DESK_QUICK } from '../deskCatalog'
import { cn, msg, nowTime, useBridgeReady } from '../lib/utils'
import { useAppStore } from '../store/app'
import { DeskBoard } from '../components/DeskBoard'
import { Markdown } from '../components/Markdown'
import { Button, Chip, IconButton, Input, Modal, RiskChip } from '../components/ui'

type RowKind = 'user' | 'assistant' | 'tool' | 'error'

interface ToolState {
  callId?: string
  tool: string
  args: Record<string, unknown>
  detail?: string
  readonly?: boolean
  risk?: string
  status: 'running' | 'done'
  result?: string
  summary?: string
  cancelled?: boolean
  failed?: boolean
  open: boolean
}

interface Row {
  id: number
  kind: RowKind
  content?: string
  tool?: ToolState
  time: string
}

/** 后端通过 evaluate_js 推过来的智能体事件（见 _bridge_impl.py 的 _agent_push） */
interface AgentPushMessage {
  run_id: string
  /** 事件在本次运行事件列表里的下标，用来与 agent_poll 的 cursor 对齐 */
  seq: number
  event: api.AgentEvent
}

const RISK_LABEL: Record<string, string> = { low: '低风险', medium: '中风险', high: '高风险' }

export function AgentView() {
  const location = useLocation()
  const navigate = useNavigate()
  const sessions = useAppStore((s) => s.sessions)
  const addSession = useAppStore((s) => s.addSession)
  const newChatTick = useAppStore((s) => s.newChatTick)

  const [rows, setRows] = useState<Row[]>(() => {
    try {
      const saved = localStorage.getItem('pa_chat_rows')
      return saved ? (JSON.parse(saved) as Row[]) : []
    } catch {
      return []
    }
  })
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [thinking, setThinking] = useState('')
  const [pending, setPending] = useState<api.AgentEvent | null>(null)
  const [typed, setTyped] = useState('')
  const [confirmError, setConfirmError] = useState('')
  const [historyMode, setHistoryMode] = useState(false)
  const [env, setEnv] = useState<api.EnvCheckResult | null>(null)
  const [desk, setDesk] = useState(false)
  const [modeError, setModeError] = useState('')
  const [switching, setSwitching] = useState(false)
  const [picked, setPicked] = useState('queue')
  const [resultFrom, setResultFrom] = useState(0)
  const ready = useBridgeReady()

  const seq = useRef(rows.reduce((max, row) => Math.max(max, row.id), 0))
  const cursor = useRef(0)
  const runId = useRef('')
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const inputRef = useRef<HTMLTextAreaElement | null>(null)
  const firstTick = useRef(true)
  const lastSession = useRef('')
  const deskSynced = useRef(false)
  const envTicket = useRef(0)

  const push = useCallback((row: Omit<Row, 'id' | 'time'>) => {
    seq.current += 1
    setRows((prev) => [...prev, { ...row, id: seq.current, time: nowTime() }])
  }, [])

  const scrollBottom = useCallback(() => {
    requestAnimationFrame(() => {
      const el = scrollRef.current
      if (el) el.scrollTop = el.scrollHeight
    })
  }, [])

  const scrollTop = useCallback(() => {
    requestAnimationFrame(() => {
      const el = scrollRef.current
      if (el) el.scrollTo({ top: 0, behavior: 'smooth' })
    })
  }, [])

  useEffect(() => {
    try {
      localStorage.setItem('pa_chat_rows', JSON.stringify(rows))
    } catch {
      /* ignore */
    }
  }, [rows])

  useEffect(() => {
    if (!ready) return
    const ticket = ++envTicket.current
    // AI 是否真的能用（云端有无 Key / Ollama 是否跑着）：配置不对时先把问题说清楚。
    api.envCheck(false)
      .then((res) => {
        if (ticket !== envTicket.current) return
        if (!res.ok) {
          setEnv(null)
          return
        }
        setEnv(res)
        const onDesk = res.ai?.mode === 'desk'
        setDesk(onDesk)
        if (onDesk && !deskSynced.current) setResultFrom(seq.current)
        deskSynced.current = true
      })
      .catch(() => {
        if (ticket === envTicket.current) setEnv(null)
      })
  }, [ready, location.pathname])

  // 归档 + 新对话
  const archive = useCallback(() => {
    setRows((current) => {
      if (!current.length) return current
      const messages = current
        .filter((row): row is Row & { content: string } => row.kind !== 'tool' && Boolean(row.content))
        .map((row) => ({ role: row.kind as 'user' | 'assistant' | 'error', content: row.content }))
      if (messages.length) {
        const title = messages.find((item) => item.role === 'user')?.content.slice(0, 28) || '排障对话'
        addSession({
          id: `s-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          title,
          at: Date.now(),
          messages,
        })
      }
      return current
    })
  }, [addSession])

  const newSession = useCallback(async () => {
    archive()
    try {
      await api.agentReset()
    } catch {
      /* 后端未就绪时也允许清空界面 */
    }
    setRows([])
    setHistoryMode(false)
    setBusy(false)
    setThinking('')
    setPending(null)
    runId.current = ''
    cursor.current = 0
    if (timer.current) clearTimeout(timer.current)
    inputRef.current?.focus()
  }, [archive])

  useEffect(() => {
    if (firstTick.current) {
      firstTick.current = false
      return
    }
    newSession()
  }, [newChatTick, newSession])

  // 从侧栏打开历史会话
  useEffect(() => {
    const state = location.state as { sessionId?: string } | null
    if (!state?.sessionId || state.sessionId === lastSession.current) return
    lastSession.current = state.sessionId
    const session = sessions.find((item) => item.id === state.sessionId)
    if (!session) return
    archive()
    if (timer.current) clearTimeout(timer.current)
    runId.current = ''
    setBusy(false)
    setThinking('')
    setPending(null)
    seq.current = session.messages.length
    setRows(
      session.messages.map((item, index) => ({
        id: index + 1,
        kind: item.role,
        content: item.content,
        time: nowTime(),
      })),
    )
    setHistoryMode(true)
    navigate('/chat', { replace: true, state: null })
  }, [location.state, sessions, archive, navigate])

  const handleEvent = useCallback(
    (ev: api.AgentEvent) => {
      if (ev.type === 'message') {
        const content = (ev.content || '').trim()
        if (!content || ev.role === 'user') return
        push({ kind: 'assistant', content })
        setThinking('')
        return
      }
      if (ev.type === 'thinking') {
        setThinking(ev.content || '正在分析')
        return
      }
      if (ev.type === 'tool_call') {
        setThinking('')
        push({
          kind: 'tool',
          tool: {
            callId: ev.id,
            tool: ev.tool || 'tool',
            args: ev.args || {},
            detail: ev.detail,
            readonly: Boolean(ev.readonly),
            risk: ev.risk || 'low',
            status: 'running',
            open: false,
          },
        })
        return
      }
      if (ev.type === 'tool_result') {
        setRows((prev) => {
          for (let i = prev.length - 1; i >= 0; i -= 1) {
            const row = prev[i]
            if (row.kind !== 'tool' || !row.tool || row.tool.status !== 'running') continue
            const sameCall = ev.id && row.tool.callId ? row.tool.callId === ev.id : row.tool.tool === ev.tool
            if (!sameCall) continue
            const next = prev.slice()
            next[i] = {
              ...row,
              tool: {
                ...row.tool,
                status: 'done',
                result: ev.result || '',
                summary: ev.summary || '',
                cancelled: Boolean(ev.cancelled),
                failed: Boolean(ev.failed),
              },
            }
            return next
          }
          return prev
        })
        return
      }
      if (ev.type === 'confirm_request') {
        setPending(ev)
        setTyped('')
        setConfirmError('')
        setThinking('')
        return
      }
      if (ev.type === 'confirm_result') {
        if (!ev.approved) setThinking('已取消该动作，继续分析')
        return
      }
      if (ev.type === 'error') {
        push({ kind: 'error', content: ev.content || '执行出错' })
        setThinking('')
        return
      }
      if (ev.type === 'done') setThinking('')
    },
    [push],
  )

  const finish = useCallback(() => {
    setBusy(false)
    setThinking('')
    if (timer.current) {
      clearTimeout(timer.current)
      timer.current = null
    }
    inputRef.current?.focus()
  }, [])

  /**
   * 兜底轮询间隔。
   *
   * 原来固定 400ms 拉一次：一次对话下来几十次跨进程 RPC，而且每次都全量
   * 重渲染所有消息。现在后端会把事件主动推过来（window.__paAgentOnEvent），
   * 轮询只负责「推送没到」时的兜底，所以间隔放大到 5 秒。
   *
   * 接收端逻辑：只要还在持续收到推送，就一直把兜底计时器往后推，实际上
   * 一条都不会拉；一旦推送链路断了（evaluate_js 失败、页面重载），最多
   * 5 秒后自动恢复成原来的轮询，不会卡死。
   */
  const POLL_FALLBACK_MS = 5000

  /** 拉一次；返回是否已结束。推送与兜底轮询共用，保证 cursor 只有一个推进者。 */
  const pollingRef = useRef(false)
  const pollOnce = useCallback(
    async (id: string): Promise<'done' | 'running'> => {
      // 防重入：多条超前推送会各自触发补齐，并发推进 cursor 会丢事件。
      // 已在拉的时候直接返回，让当前这次拉完成后再说。
      if (pollingRef.current) return 'running'
      pollingRef.current = true
      try {
        const res = await api.agentPoll(id, cursor.current)
        if (!res.ok) throw new Error(res.error || '读取智能体状态失败')
        cursor.current = res.cursor || cursor.current
        for (const event of res.events || []) handleEvent(event)
        scrollBottom()
        if (res.done) {
          setPending(null)
          finish()
          return 'done'
        }
        return 'running'
      } finally {
        pollingRef.current = false
      }
    },
    [handleEvent, finish, scrollBottom],
  )

  const pollLoop = useCallback(
    async (id: string) => {
      try {
        if ((await pollOnce(id)) === 'done') return
      } catch (err) {
        push({ kind: 'error', content: msg(err) })
        finish()
        return
      }
      timer.current = setTimeout(() => pollLoop(id), POLL_FALLBACK_MS)
    },
    [pollOnce, push, finish],
  )

  /** 有推送到达就把兜底计时器往后推，减少无谓的拉取 */
  const deferFallback = useCallback(
    (id: string) => {
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => pollLoop(id), POLL_FALLBACK_MS)
    },
    [pollLoop],
  )

  // 推送处理要读最新的 cursor / runId / handleEvent，用 ref 转发避免闭包过期。
  const pushRef = useRef<(message: AgentPushMessage) => void>(() => {})
  pushRef.current = (message: AgentPushMessage) => {
    if (!message || !message.run_id) return
    // 旧会话的推送：切会话后上一轮可能还在收尾，直接丢弃
    if (message.run_id !== runId.current) return
    if (message.seq < cursor.current) return
    if (message.seq > cursor.current) {
      // 漏了事件（比如页面刚重载）：立即拉一次把中间的补齐，不直接跳着处理
      void pollOnce(message.run_id).catch(() => {})
      return
    }
    cursor.current = message.seq + 1
    handleEvent(message.event)
    scrollBottom()
    // done 事件只是“跑完了”的通知，完成状态以 poll 的 done 字段为准：
    // 立即拉一次做确认，避免把后续收尾事件漏掉。
    if (message.event?.type === 'done') {
      void pollOnce(message.run_id).catch(() => {})
      return
    }
    deferFallback(message.run_id)
  }

  // 注册后端 evaluate_js 要调用的全局入口。
  // 用 ref 转发：注册只做一次，但每次渲染都能拿到最新的处理逻辑。
  useEffect(() => {
    const handler = (message: AgentPushMessage) => pushRef.current(message)
    const holder = window as unknown as { __paAgentOnEvent?: typeof handler }
    holder.__paAgentOnEvent = handler
    return () => {
      if (holder.__paAgentOnEvent === handler) delete holder.__paAgentOnEvent
    }
  }, [])

  const aiReady = env ? Boolean(env.ai?.ready) : true

  const send = useCallback(async (textArg?: string) => {
    const text = (textArg ?? input).trim()
    if (!text || busy) return
    // AI 没有可用后端时不要在聊天里刷一条失败气泡，先引导去配置
    if (!aiReady) {
      scrollTop()
      return
    }
    if (historyMode) {
      try {
        await api.agentReset()
      } catch {
        /* ignore */
      }
      setHistoryMode(false)
    }
    setInput('')
    push({ kind: 'user', content: text })
    setBusy(true)
    setThinking('正在建立排查计划')
    setPending(null)
    scrollBottom()
    try {
      const res = await api.agentStart(text)
      if (!res.ok || !res.run_id) throw new Error(res.error || '智能体未能启动')
      runId.current = res.run_id
      cursor.current = 0
      pollLoop(res.run_id)
    } catch (err) {
      push({ kind: 'error', content: msg(err) })
      finish()
    }
  }, [input, busy, aiReady, historyMode, push, scrollBottom, scrollTop, pollLoop, finish])

  // 从「概览」页带过来的问题：直接开跑，不让用户再点一次发送。
  useEffect(() => {
    const state = location.state as { prompt?: string } | null
    if (!state?.prompt || !ready) return
    const text = state.prompt
    navigate('/chat', { replace: true, state: null })
    void send(text)
  }, [location.state, ready, navigate, send])

  const answerConfirm = useCallback(
    async (approved: boolean) => {
      if (!pending || !runId.current) return
      setConfirmError('')
      if (approved && pending.requires_typed_confirm && typed.trim().toUpperCase() !== 'CONFIRM') {
        setConfirmError('高风险操作需要输入 CONFIRM 才能执行')
        return
      }
      try {
        const res = await api.agentConfirm(runId.current, pending.id || '', approved, typed)
        if (!res.ok) {
          setConfirmError(res.error || '确认失败')
          return
        }
        setPending(null)
        setTyped('')
      } catch (err) {
        setConfirmError(msg(err))
      }
    },
    [pending, typed],
  )

  const useDesk = useCallback(async (next: boolean) => {
    if (busy || switching) return
    setModeError('')
    setSwitching(true)
    envTicket.current += 1
    try {
      if (next) {
        const cfg = await api.getAiConfig().catch(() => null)
        const current = cfg?.ok ? cfg.config.mode : env?.ai?.mode || 'offline'
        if (current !== 'desk') localStorage.setItem('pa_mode_before_desk', current)
        const saved = await api.saveAiConfig({ mode: 'desk' })
        if (!saved.ok) throw new Error(saved.error || '切换失败')
        setResultFrom(seq.current)
        setDesk(true)
      } else {
        const back = localStorage.getItem('pa_mode_before_desk') || 'offline'
        const mode = back === 'cloud' || back === 'offline' ? back : 'offline'
        const saved = await api.saveAiConfig({ mode })
        if (!saved.ok) throw new Error(saved.error || '切换失败')
        setDesk(false)
      }
      const res = await api.envCheck(true).catch(() => null)
      if (res?.ok) setEnv(res)
    } catch (err) {
      setModeError(msg(err))
    } finally {
      setSwitching(false)
    }
  }, [busy, switching, env?.ai?.mode])

  const runDesk = useCallback((prompt: string) => {
    if (prompt !== '开始清理') setResultFrom(seq.current)
    void send(prompt)
  }, [send])

  const stop = useCallback(async () => {
    if (runId.current) await api.agentCancel(runId.current).catch(() => null)
    setPending(null)
    finish()
  }, [finish])

  useEffect(() => {
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
  }, [])

  const empty = rows.length === 0
  const boardRows = rows.filter((row) => row.id > resultFrom && row.kind !== 'user')

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-panel px-4">
        <div className="flex rounded-full border border-line bg-bg p-0.5">
          <button
            type="button"
            disabled={busy || switching}
            onClick={() => void useDesk(false)}
            className={cn('rounded-full px-3 py-1 text-[12px]', !desk ? 'bg-card font-medium text-ink shadow-soft' : 'text-muted')}
          >
            对话
          </button>
          <button
            type="button"
            disabled={busy || switching}
            onClick={() => void useDesk(true)}
            className={cn('rounded-full px-3 py-1 text-[12px]', desk ? 'bg-accent font-medium text-white' : 'text-muted')}
          >
            本机单机
          </button>
        </div>
        <span className="truncate text-[11px] text-muted">
          {desk ? '勾选问题后开始诊断。扫描不改系统。' : '直接说现象。要按问题勾选，切到本机单机。'}
        </span>
      </div>
      {modeError ? <p className="shrink-0 px-4 py-2 text-[12px] text-bad">{modeError}</p> : null}
      {desk ? (
        <DeskBoard
          selectedId={picked}
          onSelect={setPicked}
          busy={busy}
          thinking={thinking}
          hasResult={boardRows.length > 0}
          scrollerRef={scrollRef}
          onRun={runDesk}
          onStop={() => void stop()}
        >
          {boardRows.map((row) => (
            <div key={row.id}>
              {row.kind === 'assistant' ? (
                <div className="rounded-2xl border border-line bg-card px-4 py-3">
                  <Markdown text={row.content || ''} />
                </div>
              ) : null}
              {row.kind === 'error' ? (
                <div className="rounded-xl border border-bad/30 bg-bad/5 px-3 py-2 text-xs leading-relaxed text-bad">{row.content}</div>
              ) : null}
              {row.kind === 'tool' && row.tool ? <ToolCard row={row} setRows={setRows} /> : null}
            </div>
          ))}
        </DeskBoard>
      ) : (
      <>
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl px-5 py-8">
          {env?.ai && !env.ai.ready ? (
            <div className="mb-5 rounded-2xl border border-warn/30 bg-warn/[0.07] p-4">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-warn/15 text-warn">
                  <CircleAlert size={15} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-[13px] font-medium text-ink">这台电脑先用本机单机</div>
                  <div className="mt-1 text-[11.5px] leading-relaxed text-muted">
                    {env.ai.message || '没有可用的 API Key'}。直接说现象即可。云端 Key 和 Ollama 可以以后再配。
                  </div>
                </div>
              </div>
            </div>
          ) : env?.ai?.fallback ? (
            <div className="mb-5 rounded-2xl border border-line bg-card/70 px-4 py-3 text-[12px] leading-relaxed text-muted">
              {env.ai.message || '这台电脑没有可用的 API Key，对话走本机单机。'}
              云端和 Ollama 可以以后再配。
            </div>
          ) : null}
          {empty ? (
            <div className="fade-in">
              <div className="flex items-center gap-3">
                <div className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-[0_12px_26px_-12px_rgba(99,102,241,.9)]">
                  <Sparkles size={20} />
                </div>
                <div>
                  <div className="text-xs font-medium text-muted">桌面运维智能体</div>
                  <div className="text-sm font-semibold text-ink">直接说要办的事</div>
                </div>
              </div>

              <h2 className="mt-8 text-3xl font-semibold tracking-tight text-ink">今天要处理什么？</h2>
              <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted">
                本机单机按下面这些话查电脑，点一条就发出去。换个说法只要还带着同样的词，也能认出来。清理结果出来后，回复「开始清理」才会删。自由闲聊要另配云端或 Ollama。
              </p>
            </div>
          ) : (
            <div className="space-y-5">
              {historyMode ? (
                <div className="rounded-xl border border-warn/30 bg-warn/5 px-3 py-2 text-[11px] text-warn">
                  正在查看历史记录。继续提问会开启新的后端上下文，但会保留这段对话的显示。
                </div>
              ) : null}

              {rows.map((row) => (
                <div key={row.id}>
                  {row.kind === 'user' ? (
                    <div className="flex justify-end">
                      <div className="max-w-[82%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-[13px] leading-relaxed text-white shadow-soft">
                        {row.content}
                      </div>
                    </div>
                  ) : null}

                  {row.kind === 'assistant' ? (
                    <div className="flex gap-3">
                      <div className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white">
                        <Sparkles size={13} />
                      </div>
                      <div className="min-w-0 flex-1 pt-0.5">
                        <Markdown text={row.content || ''} />
                      </div>
                    </div>
                  ) : null}

                  {row.kind === 'error' ? (
                    <div className="rounded-xl border border-bad/30 bg-bad/5 px-3 py-2 text-xs leading-relaxed text-bad">
                      {row.content}
                    </div>
                  ) : null}

                  {row.kind === 'tool' && row.tool ? <ToolCard row={row} setRows={setRows} /> : null}
                </div>
              ))}

              {busy ? (
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span className="flex items-center gap-1">
                    <span className="thinking-dot" />
                    <span className="thinking-dot" />
                    <span className="thinking-dot" />
                  </span>
                  {thinking || '正在处理…'}
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>

      <div className="shrink-0 border-t border-line bg-panel/60 px-4 py-4 backdrop-blur-xl">
        <div className="mx-auto w-full max-w-3xl">
          <div className="mb-2 flex items-center gap-2 px-1">
            <span className="text-[11px] font-medium text-ink">快捷指令</span>
            <span className="truncate text-[10px] text-muted">
              {env?.ai?.effective === 'desk' || env?.ai?.mode === 'desk' || env?.ai?.fallback
                ? '本机单机会滚着这些话，点一条就查这台电脑'
                : '点一条就发送，也可以自己写'}
            </span>
          </div>
          <div className="quick-rail mb-2" aria-label="快捷指令">
            <div className="quick-rail-track">
              {[0, 1].flatMap((copy) =>
                DESK_QUICK.map((item) => (
                  <button
                    key={`${copy}-${item.label}`}
                    type="button"
                    disabled={busy}
                    aria-hidden={copy === 1 || undefined}
                    tabIndex={copy === 1 ? -1 : 0}
                    onClick={() => void send(item.prompt)}
                    className="shrink-0 rounded-full border border-line bg-card px-3 py-1 text-[12px] text-ink transition-colors hover:border-accent/40 hover:text-accent disabled:opacity-40"
                  >
                    {item.label}
                  </button>
                )),
              )}
            </div>
          </div>
          <div className="rounded-2xl border border-line bg-card p-2 shadow-lift transition-colors focus-within:border-accent/50">
            <textarea
              ref={inputRef}
              value={input}
              rows={2}
              disabled={busy}
              placeholder="描述现象，例如：打印机报 0x11b，队列卡住不动"
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  send()
                }
              }}
              className="max-h-40 min-h-[52px] w-full resize-none bg-transparent px-2 py-1.5 text-[13px] leading-relaxed text-ink outline-none placeholder:text-muted/60"
            />
            <div className="flex items-center gap-1 px-1">
              <IconButton aria-label="附件" className="h-8 w-8" disabled>
                <Plus size={16} />
              </IconButton>
              <span className="text-[11px] text-muted/70">Enter 发送 · Shift+Enter 换行 · 变更动作会先确认</span>
              <div className="ml-auto flex items-center gap-2">
                {busy ? (
                  <Button variant="secondary" size="sm" onClick={stop}>
                    <Square size={12} /> 停止
                  </Button>
                ) : null}
                <Button
                  variant="primary"
                  size="sm"
                  className="h-8 w-8 rounded-full p-0"
                  disabled={busy || !input.trim()}
                  onClick={() => void send()}
                  aria-label="发送"
                >
                  {busy ? <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" /> : <ArrowUp size={16} />}
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>
      </>
      )}

      <Modal
        open={Boolean(pending)}
        title="需要确认执行"
        desc={pending?.detail}
        onClose={() => setPending(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => answerConfirm(false)}>
              取消
            </Button>
            <Button variant="danger" onClick={() => answerConfirm(true)}>
              <Check size={14} /> 执行
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs text-accent">{pending?.tool}</span>
            <RiskChip risk={pending?.risk} />
          </div>
          {pending?.action_id ? (
            <div className="rounded-xl border border-line bg-bg px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] text-muted">实际执行的动作</span>
                <span className="font-mono text-xs text-ink">{pending.action_id}</span>
                {pending.reversible === true ? (
                  <span className="rounded bg-ok/10 px-1.5 py-0.5 text-[10px] text-ok">可回滚</span>
                ) : pending.reversible === false ? (
                  <span className="rounded bg-bad/10 px-1.5 py-0.5 text-[10px] text-bad">不可回滚</span>
                ) : null}
              </div>
              {pending.command_summary ? (
                <>
                  <p className="mt-2 text-[11px] text-muted">该动作实际运行的命令</p>
                  <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] leading-relaxed text-ink">
                    {pending.command_summary}
                  </pre>
                </>
              ) : null}
            </div>
          ) : null}
          <pre className="max-h-56 overflow-auto rounded-xl border border-line bg-bg p-3 font-mono text-[11px] leading-relaxed text-ink">
            {formatArgs(pending?.args)}
          </pre>
          {pending?.requires_typed_confirm ? (
            <div>
              <Input
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                placeholder="高风险操作，请输入 CONFIRM 继续"
                className="border-bad/60 font-mono"
                spellCheck={false}
              />
              <p className="mt-1 text-[11px] text-muted">此操作不可自动回滚或影响面较大，需要手动输入 CONFIRM。</p>
            </div>
          ) : null}
          {confirmError ? <p className="text-xs text-bad">{confirmError}</p> : null}
        </div>
      </Modal>
    </div>
  )
}

function ToolCard({ row, setRows }: { row: Row; setRows: Dispatch<SetStateAction<Row[]>> }) {
  const tool = row.tool as ToolState
  const risk = tool.risk || 'low'
  return (
    <div
      className={cn(
        'overflow-hidden rounded-xl border bg-card transition-colors',
        risk === 'high' ? 'border-bad/30' : risk === 'medium' ? 'border-warn/30' : 'border-line',
      )}
    >
      <button
        className="flex w-full items-center gap-2 px-3 py-2 text-left"
        onClick={() =>
          setRows((prev) => prev.map((item) => (item.id === row.id && item.tool ? { ...item, tool: { ...item.tool, open: !item.tool.open } } : item)))
        }
      >
        <span
          className={cn(
            'h-2 w-2 shrink-0 rounded-full',
            tool.failed ? 'bg-bad' : tool.cancelled ? 'bg-warn' : tool.status === 'running' ? 'animate-pulse bg-warn' : 'bg-ok',
          )}
        />
        <Wrench size={13} className="text-muted" />
        <span className="font-mono text-[12px] font-medium text-ink">{tool.tool}</span>
        {!tool.readonly ? <RiskChip risk={risk} /> : <Chip tone="muted">只读</Chip>}
        <span className="ml-auto text-[11px] text-muted">
          {tool.status === 'running' ? '执行中' : tool.cancelled ? '已取消' : tool.failed ? '失败' : '完成'}
        </span>
        {tool.open ? <ChevronDown size={13} className="text-muted" /> : <ChevronRight size={13} className="text-muted" />}
      </button>
      {tool.open ? (
        <div className="space-y-2 border-t border-line px-3 py-2.5">
          <div>
            <div className="mb-1 text-[10px] uppercase tracking-wide text-muted">参数</div>
            <pre className="max-h-48 overflow-auto rounded-lg bg-bg p-2 font-mono text-[11px] leading-relaxed text-ink">
              {formatArgs(tool.args)}
            </pre>
          </div>
          {tool.result ? (
            <div>
              <div className="mb-1 text-[10px] uppercase tracking-wide text-muted">结果</div>
              <pre className="max-h-56 overflow-auto rounded-lg bg-bg p-2 font-mono text-[11px] leading-relaxed text-ink">
                {tool.result}
              </pre>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function formatArgs(args?: Record<string, unknown>): string {
  if (!args || !Object.keys(args).length) return '无参数'
  try {
    return JSON.stringify(args, null, 2)
  } catch {
    return String(args)
  }
}
