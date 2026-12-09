import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AppWindow,
  Check,
  Clock3,
  ExternalLink,
  FolderSearch,
  Play,
  Plus,
  QrCode,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Wrench,
} from 'lucide-react'
import * as api from '../lib/api'
import { invalidateAll } from '../lib/bridge'
import { cn, msg } from '../lib/utils'
import {
  Button,
  Card,
  Chip,
  ErrorNote,
  Input,
  Modal,
  RiskChip,
  SectionHead,
  Select,
  Spinner,
  Tabs,
} from '../components/ui'

type Tab = 'actions' | 'external' | 'builtin'

interface ToolAction {
  id: string
  name: string
  risk: string
  description: string
  reversible: boolean
  security_impact?: string
}

interface ExternalTool {
  id: string
  name: string
  path: string
  args?: string
  note?: string
  requires_elevation?: boolean
}

export function ToolboxView() {
  const navigate = useNavigate()
  const [tab, setTab] = useState<Tab>('actions')
  const [query, setQuery] = useState('')
  const [actions, setActions] = useState<ToolAction[]>([])
  const [external, setExternal] = useState<ExternalTool[]>([])
  const [recommended, setRecommended] = useState<api.RecommendedTool[]>([])
  const [bundled, setBundled] = useState<api.BundledTools | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [running, setRunning] = useState('')
  const [confirmAction, setConfirmAction] = useState<ToolAction | null>(null)
  const [addOpen, setAddOpen] = useState(false)
  const [newPath, setNewPath] = useState('')
  const [newName, setNewName] = useState('')

  // 小工具状态
  const [qrText, setQrText] = useState('')
  const [qrImage, setQrImage] = useState('')
  const [shutdownMin, setShutdownMin] = useState('30')
  const [classicMode, setClassicMode] = useState('')
  const [everythingRunning, setEverythingRunning] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [act, ext, rec, bun] = await Promise.all([
        api.toolboxActions(),
        api.externalTools(),
        api.externalRecommended(),
        api.bundledToolsStatus(),
      ])
      if (act?.ok) setActions(act.items || [])
      if (ext?.ok) setExternal(ext.items || [])
      if (rec?.ok) setRecommended(rec.items || [])
      if (bun?.ok) setBundled(bun.tools || null)
      const ev = await api.bundledEverythingStatus().catch(() => null)
      if (ev?.ok) setEverythingRunning(Boolean(ev.running))
      const cm = await api.toolboxClassicMenuState().catch(() => null)
      if (cm?.ok) setClassicMode(cm.mode || '')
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
    setTimeout(() => setToast(''), 3600)
  }

  async function runAction(action: ToolAction) {
    if (action.risk !== 'low') {
      setConfirmAction(action)
      return
    }
    await executeAction(action)
  }

  async function executeAction(action: ToolAction) {
    setConfirmAction(null)
    setRunning(action.id)
    try {
      const res = await api.toolboxRun(action.id)
      flash(res.ok ? `${action.name}：${res.title || res.detail || '已完成'}` : `${action.name} 失败：${res.error || res.detail || '未知原因'}`)
    } catch (err) {
      flash(`${action.name} 失败：${msg(err)}`)
    } finally {
      setRunning('')
    }
  }

  async function pickExternal() {
    const res = await api.chooseExternalPath().catch(() => null)
    if (res?.ok && res.path) {
      setNewPath(res.path)
      const base = res.path.split(/[\\/]/).pop() || ''
      setNewName(base.replace(/\.[^.]+$/, ''))
    }
  }

  async function saveExternal() {
    if (!newPath || !newName.trim()) return
    try {
      const res = await api.externalAdd({ name: newName.trim(), path: newPath })
      if (!res.ok) throw new Error(res.error || '添加失败')
      setAddOpen(false)
      setNewPath('')
      setNewName('')
      flash('外部工具已添加')
      load()
    } catch (err) {
      setError(msg(err))
    }
  }

  async function launchExternal(tool: ExternalTool) {
    const res = await api.externalLaunch(tool.id).catch(() => null)
    flash(res?.ok ? `已启动「${tool.name}」` : res?.error || '启动失败')
  }

  async function removeExternal(tool: ExternalTool) {
    const res = await api.externalRemove(tool.id).catch(() => null)
    if (res?.ok) {
      flash('已移除')
      load()
    }
  }

  async function genQr() {
    if (!qrText.trim()) return
    const res = await api.toolboxQrGenerate(qrText.trim()).catch(() => null)
    if (res?.ok && res.data_url) setQrImage(res.data_url)
    else flash(res?.error || '二维码生成失败')
  }

  async function scheduleShutdown() {
    const minutes = Number(shutdownMin)
    if (!minutes || minutes <= 0) return
    const res = await api.toolboxScheduleShutdown(minutes).catch(() => null)
    flash(res?.ok ? `已计划 ${minutes} 分钟后关机` : res?.error || '设置失败')
  }

  async function cancelShutdown() {
    const res = await api.toolboxCancelShutdown().catch(() => null)
    flash(res?.ok ? '已取消关机计划' : res?.error || '取消失败')
  }

  async function setClassic(mode: 'classic' | 'modern') {
    const res = await api.toolboxSetClassicMenu(mode).catch(() => null)
    if (res?.ok) {
      setClassicMode(mode)
      flash(mode === 'classic' ? '已切换到经典右键菜单' : '已恢复现代右键菜单')
    } else {
      flash('切换失败')
    }
  }

  async function toggleEverything() {
    const res = everythingRunning ? await api.bundledEverythingStop() : await api.bundledEverythingStart()
    if (res?.ok) {
      setEverythingRunning(!everythingRunning)
      flash(everythingRunning ? 'Everything 已停止' : 'Everything 已启动')
    } else {
      flash(res?.error || '操作失败')
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return actions
    return actions.filter((item) => `${item.name} ${item.id} ${item.description}`.toLowerCase().includes(q))
  }, [actions, query])

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-4 px-5 py-6">
        <div className="flex flex-wrap items-center justify-end gap-2">
          <div className="relative">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索工具"
              className="h-9 w-56 pl-8"
            />
          </div>
          <Button size="sm" variant="secondary" onClick={() => { invalidateAll(); load() }}>
            <RefreshCw size={14} className={cn(loading && 'animate-spin')} /> 刷新
          </Button>
        </div>

        <div className="rounded-xl border border-amber-500/25 bg-amber-500/5 px-4 py-3 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300">
          这里的工具只做检测与指引；变更类操作（驱动卸载、凭据写入等）均为单条确认后执行。不批量、不把端口暴露到公网、不自动连接打印机。
        </div>

        {error ? <ErrorNote>{error}</ErrorNote> : null}
        {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            { value: 'actions', label: '维护动作', hint: String(actions.length) },
            { value: 'external', label: '外部工具', hint: String(external.length) },
            { value: 'builtin', label: '内置与快捷' },
          ]}
        />

        {tab === 'actions' ? (
          loading ? (
            <div className="flex items-center gap-2 py-10 text-xs text-muted">
              <Spinner /> 正在读取工具清单…
            </div>
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {filtered.map((action) => (
                <Card key={action.id} className="flex flex-col p-4 transition-shadow hover:shadow-lift">
                  <div className="flex items-start gap-2">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
                      <Wrench size={15} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="line-clamp-2 text-[13px] font-semibold leading-snug text-ink">{action.name}</div>
                      <div className="mt-0.5 truncate font-mono text-[10px] text-muted">{action.id}</div>
                    </div>
                    <RiskChip risk={action.risk} />
                  </div>
                  <p className="mt-2 line-clamp-2 min-h-[32px] text-[11px] leading-relaxed text-muted">{action.description}</p>
                  <div className="mt-auto flex items-center gap-2 pt-3">
                    <Chip tone={action.reversible ? 'ok' : 'warn'}>{action.reversible ? '可回滚' : '需谨慎'}</Chip>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="ml-auto"
                      disabled={running === action.id}
                      onClick={() => runAction(action)}
                    >
                      {running === action.id ? <Spinner className="h-3 w-3" /> : <Play size={12} />}
                      执行
                    </Button>
                  </div>
                </Card>
              ))}
              {!filtered.length ? (
                <p className="col-span-full rounded-xl border border-dashed border-line py-10 text-center text-xs text-muted">
                  没有匹配的工具
                </p>
              ) : null}
            </div>
          )
        ) : null}

        {tab === 'external' ? (
          <div className="space-y-4">
            <Card className="p-5">
              <SectionHead
                title="已登记的外部程序"
                desc="把常用 exe 登记进来，在智能体之外也能一键启动。"
                extra={
                  <Button size="sm" variant="primary" onClick={() => setAddOpen(true)}>
                    <Plus size={14} /> 添加工具
                  </Button>
                }
              />
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {external.map((tool) => (
                  <div key={tool.id} className="flex items-center gap-3 rounded-xl border border-line bg-bg/50 p-3">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
                      <AppWindow size={16} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-semibold text-ink">{tool.name}</div>
                      <div className="truncate font-mono text-[10px] text-muted" title={tool.path}>{tool.path}</div>
                    </div>
                    {tool.requires_elevation ? <Chip tone="warn">管理员</Chip> : null}
                    <Button size="sm" variant="ghost" onClick={() => launchExternal(tool)}>
                      <Play size={12} />
                    </Button>
                    <Button size="sm" variant="ghost" className="text-muted hover:text-bad" onClick={() => removeExternal(tool)}>
                      <Trash2 size={12} />
                    </Button>
                  </div>
                ))}
                {!external.length ? (
                  <p className="col-span-full rounded-xl border border-dashed border-line py-8 text-center text-xs text-muted">
                    还没有登记外部程序
                  </p>
                ) : null}
              </div>
            </Card>

            <Card className="p-5">
              <SectionHead title="推荐工具" desc="现场常用的开源或免费工具，已安装的会标记出来。" />
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {recommended.map((item) => (
                  <div key={item.key} className="rounded-xl border border-line bg-bg/50 p-3">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-ink">{item.name}</span>
                      {item.installed ? <Chip tone="ok">已安装</Chip> : <Chip tone="muted">未安装</Chip>}
                      <button
                        className="ml-auto text-muted hover:text-accent"
                        onClick={() => api.openDriverUrl(item.homepage)}
                        aria-label="主页"
                      >
                        <ExternalLink size={13} />
                      </button>
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-muted">{item.purpose}</p>
                    <p className="mt-1 font-mono text-[10px] text-muted/80">{item.license}</p>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        ) : null}

        {tab === 'builtin' ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="p-5">
              <SectionHead title="内置工具" desc="随程序附带的小工具，优先用于本机排查。" />
              <div className="mt-4 space-y-2">
                <BuiltinRow
                  name="Everything 文件搜索"
                  desc={bundled?.everything?.installed ? '已就绪，可用于快速定位驱动与日志。' : '未检测到内置 Everything。'}
                  action={
                    <Button size="sm" variant={everythingRunning ? 'secondary' : 'primary'} onClick={toggleEverything}>
                      {everythingRunning ? '停止' : '启动'}
                    </Button>
                  }
                />
                <BuiltinRow
                  name="硬件检测"
                  desc="CPU-Z / CrystalDiskInfo / DisplayX 快速拉起。"
                  action={
                    <div className="flex gap-1">
                      <Button size="sm" variant="secondary" onClick={() => api.bundledHwcheckLaunch('cpuz')}>
                        CPU-Z
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => api.bundledHwcheckLaunch('crystaldiskinfo')}>
                        磁盘
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => api.bundledHwcheckLaunch('displayx')}>
                        屏幕
                      </Button>
                    </div>
                  }
                />
                <BuiltinRow
                  name="InternetTest 网络测试"
                  desc={bundled?.internettest?.installed ? '综合网络连通性 / DNS / 端口测试（图形界面），一键拉起。' : '未检测到内置 InternetTest。'}
                  action={
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        api
                          .bundledInternettestLaunch()
                          .then((r) => flash(r?.ok ? 'InternetTest 已启动' : r?.error || '启动失败'))
                          .catch(() => flash('启动失败'))
                      }
                    >
                      启动
                    </Button>
                  }
                />
                <div className="rounded-xl border border-line bg-bg/50 p-3">
                  <div className="flex items-start gap-2">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
                      <Sparkles size={15} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-semibold text-ink">外部运维工具</div>
                      <div className="mt-0.5 text-[11px] leading-relaxed text-muted">
                        打印后台修复 / Speedtest 测速 / ChipGenius 芯片 / DiskGenius 分区 / UsbTreeView USB树 / MangoDisk 磁盘，一键拉起。
                      </div>
                    </div>
                  </div>
                  <div className="mt-2.5 grid grid-cols-3 gap-1.5">
                    {[
                      ['spooler_repair', '后台修复'],
                      ['speedtest', '测速'],
                      ['chipgenius', '芯片'],
                      ['diskgenius', '分区'],
                      ['usbtreeview', 'USB树'],
                      ['mangodisk', '磁盘管理'],
                    ].map(([key, label]) => (
                      <Button
                        key={key}
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          api
                            .bundledExtToolLaunch(key)
                            .then((r) => flash(r?.ok ? `已启动 ${label}` : r?.error || '启动失败'))
                            .catch(() => flash('启动失败'))
                        }
                      >
                        {label}
                      </Button>
                    ))}
                  </div>
                </div>
                <BuiltinRow
                  name="OCR / 识别"
                  desc="内置 UMIO OCR 与截图识别（需要选择图片）。"
                  action={
                    <Button size="sm" variant="secondary" onClick={() => navigate('/capabilities/knowledge')}>
                      前往
                    </Button>
                  }
                />
              </div>
            </Card>

            <Card className="p-5">
              <SectionHead title="快捷工具" desc="定时关机、右键菜单、二维码等常用动作。" />
              <div className="mt-4 space-y-4">
                <div>
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-ink">
                    <Clock3 size={13} className="text-accent" /> 定时关机
                  </div>
                  <div className="flex items-center gap-2">
                    <Select value={shutdownMin} onChange={(event) => setShutdownMin(event.target.value)} className="w-28">
                      {['10', '30', '60', '120'].map((value) => (
                        <option key={value} value={value}>{value} 分钟</option>
                      ))}
                    </Select>
                    <Button size="sm" variant="primary" onClick={scheduleShutdown}>设置</Button>
                    <Button size="sm" variant="ghost" onClick={cancelShutdown}>取消关机</Button>
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-ink">
                    <Wrench size={13} className="text-accent" /> 右键菜单
                  </div>
                  <div className="flex items-center gap-2">
                    <Chip tone="muted">当前：{classicMode === 'classic' ? '经典' : classicMode === 'modern' ? '现代' : '未知'}</Chip>
                    <Button size="sm" variant="secondary" onClick={() => setClassic('classic')}>经典</Button>
                    <Button size="sm" variant="secondary" onClick={() => setClassic('modern')}>现代</Button>
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-ink">
                    <QrCode size={13} className="text-accent" /> 二维码
                  </div>
                  <div className="flex items-center gap-2">
                    <Input value={qrText} onChange={(event) => setQrText(event.target.value)} placeholder="输入文本或网址" />
                    <Button size="sm" variant="secondary" onClick={genQr}>生成</Button>
                  </div>
                  {qrImage ? <img src={qrImage} alt="二维码" className="mt-2 h-28 w-28 rounded-lg border border-line bg-white p-1" /> : null}
                </div>
              </div>
            </Card>
          </div>
        ) : null}
      </div>

      <Modal
        open={Boolean(confirmAction)}
        title="确认执行该动作"
        desc={confirmAction?.description}
        onClose={() => setConfirmAction(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmAction(null)}>取消</Button>
            <Button variant="danger" onClick={() => confirmAction && executeAction(confirmAction)}>
              <Check size={14} /> 执行
            </Button>
          </>
        }
      >
        <div className="flex items-center gap-2 text-xs text-muted">
          <span className="font-mono text-ink">{confirmAction?.id}</span>
          <RiskChip risk={confirmAction?.risk} />
          {confirmAction?.reversible ? <Chip tone="ok">可回滚</Chip> : <Chip tone="warn">不可自动回滚</Chip>}
        </div>
      </Modal>

      <Modal
        open={addOpen}
        title="添加外部工具"
        onClose={() => setAddOpen(false)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setAddOpen(false)}>取消</Button>
            <Button variant="primary" disabled={!newPath || !newName.trim()} onClick={saveExternal}>保存</Button>
          </>
        }
      >
        <div className="space-y-3">
          <Button variant="secondary" size="sm" onClick={pickExternal}>
            <FolderSearch size={14} /> 选择 exe
          </Button>
          <Input value={newPath} onChange={(event) => setNewPath(event.target.value)} placeholder="程序路径" className="font-mono text-[11px]" />
          <Input value={newName} onChange={(event) => setNewName(event.target.value)} placeholder="显示名称" />
        </div>
      </Modal>
    </div>
  )
}

function BuiltinRow({ name, desc, action }: { name: string; desc: string; action: ReactNode }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-bg/50 p-3">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
        <Sparkles size={15} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="text-xs font-semibold text-ink">{name}</div>
        <div className="mt-0.5 text-[11px] leading-relaxed text-muted">{desc}</div>
      </div>
      {action}
    </div>
  )
}
