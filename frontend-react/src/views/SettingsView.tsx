import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowLeft, Bot, Check, Eye, EyeOff, Info, Lock, ShieldCheck, Sun, Moon, RefreshCw } from 'lucide-react'
import * as api from '../lib/api'
import { invalidateAll } from '../lib/bridge'
import { cn, msg } from '../lib/utils'
import { useAppStore } from '../store/app'
import { Button, Card, Chip, ErrorNote, Field, Input, SectionHead, Select, Spinner } from '../components/ui'
import { SettingsHub, MX_ICONS, type SettingsHubItem } from '../components/SettingsHub'
import { AiTuningPanel } from '../components/AiTuningPanel'
import { AuditTimeline } from '../components/AuditTimeline'

const ROLES = [
  { value: 'printer_host', label: '打印主机' },
  { value: 'client', label: '客户机' },
  { value: 'local', label: '本地打印' },
  { value: 'unknown', label: '不确定' },
]

export function SettingsView() {
  const location = useLocation()
  const navigate = useNavigate()
  // /settings/:section —— Motrix 式的「总览 → 二级页」。空字符串表示总览。
  const section = location.pathname.replace(/^\/settings\/?/, '').split('/')[0]
  const show = (key: string) => !section || section === key
  const theme = useAppStore((s) => s.theme)
  const setTheme = useAppStore((s) => s.setTheme)
  const [ai, setAi] = useState<api.AiConfig>({
    mode: 'offline',
    base_url: '',
    api_key: '',
    model: '',
    ollama_url: '',
    ollama_model: '',
  })
  const [role, setRole] = useState('unknown')
  const [showKey, setShowKey] = useState(false)
  const [busy, setBusy] = useState('')
  const [testing, setTesting] = useState(false)
  const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [sys, setSys] = useState<Awaited<ReturnType<typeof api.systemInfo>> | null>(null)
  const [audit, setAudit] = useState<api.ElevationAuditItem[]>([])
  const [updateUrl, setUpdateUrl] = useState('')
  const [updateInfo, setUpdateInfo] = useState<api.UpdateCheckResult | null>(null)
  const [updating, setUpdating] = useState(false)
  // 分发版：模型配置由预置决定，未解锁时不渲染表单
  const [prov, setProv] = useState<api.ProvisionStatus | null>(null)
  const [passphrase, setPassphrase] = useState('')
  const [unlocking, setUnlocking] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  // 从概览/对话页的「去配置」跳进来时，直接落到 AI 引擎子页
  useEffect(() => {
    const wanted = (location.state as { section?: string } | null)?.section
    if (!wanted) return
    if (section) return
    // 旧调用方传的是 'cloud' / 'ollama'，二级路由上线后统一归到 /settings/ai
    navigate('/settings/ai', { replace: true, state: null })
  }, [location.state, section, navigate])

  // 进入子页：滚动容器归零（否则会沿用总览页滚过的位置，标题被顶出屏幕），
  // 再给卡片闪一下高亮。注意不能用 scrollIntoView —— 它会把卡片顶到容器顶部。
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
    if (!section) return
    const target = document.getElementById(section)
    if (!target) return
    const frame = requestAnimationFrame(() => {
      target.classList.remove('settings-flash')
      void target.offsetWidth
      target.classList.add('settings-flash')
      window.setTimeout(() => target.classList.remove('settings-flash'), 1200)
    })
    return () => cancelAnimationFrame(frame)
  }, [section])

  useEffect(() => {
    async function boot() {
      try {
        const [status, info, auditRes, boot, updateCfg] = await Promise.all([
          api.provisionStatus().catch(() => null),
          api.systemInfo(),
          api.elevationAudit(20),
          api.getBootstrap(),
          api.getUpdateConfig(),
        ])
        const locked = Boolean(status?.enabled && status?.admin && status?.locked)
        if (status) setProv(status)
        if (!locked) {
          const cfg = await api.getAiConfig().catch(() => null)
          if (cfg?.ok) setAi(cfg.config)
        }
        if (info.ok) setSys(info)
        if (auditRes.ok) setAudit(auditRes.items || [])
        if (boot.ok) setRole(boot.app?.role || 'unknown')
        if (updateCfg.ok) setUpdateUrl(updateCfg.manifest_url || '')
      } catch (err) {
        setError(msg(err))
      }
    }
    boot()
  }, [])

  function flash(text: string) {
    setToast(text)
    setTimeout(() => setToast(''), 3200)
  }

  async function unlock() {
    setUnlocking(true)
    setError('')
    try {
      const res = await api.adminUnlock(passphrase)
      if (!res.ok) throw new Error(res.error || '口令不正确')
      setPassphrase('')
      // 缓存里可能还留着锁定态的 get_ai_config
      invalidateAll()
      const [status, cfg] = await Promise.all([api.provisionStatus(), api.getAiConfig()])
      if (status.ok) setProv(status)
      if (cfg.ok) setAi(cfg.config)
      flash('已解锁，模型配置现在可见')
    } catch (err) {
      setError(msg(err))
    } finally {
      setUnlocking(false)
    }
  }

  async function relock() {
    await api.adminLock().catch(() => null)
    invalidateAll()
    setShowKey(false)
    const status = await api.provisionStatus().catch(() => null)
    if (status?.ok) setProv(status)
    flash('已重新锁定')
  }

  const aiLocked = Boolean(prov?.enabled && prov?.admin && prov?.locked)

  async function saveAi() {
    setBusy('ai')
    setError('')
    try {
      const res = await api.saveAiConfig({
        mode: ai.mode,
        base_url: ai.base_url,
        api_key: ai.api_key,
        model: ai.model,
        ollama_url: ai.ollama_url,
        ollama_model: ai.ollama_model,
      })
      if (!res.ok) throw new Error(res.error || '保存失败')
      flash('AI 配置已保存')
      const cfg = await api.getAiConfig()
      if (cfg.ok) setAi(cfg.config)
    } catch (err) {
      setError(msg(err))
    } finally {
      setBusy('')
    }
  }

  async function testAi() {
    setTesting(true)
    setTest(null)
    try {
      const res = await api.testAiConnection({
        mode: ai.mode,
        base_url: ai.base_url,
        api_key: ai.api_key,
        model: ai.model,
        ollama_url: ai.ollama_url,
        ollama_model: ai.ollama_model,
      })
      setTest(res)
    } catch (err) {
      setTest({ ok: false, message: msg(err) })
    } finally {
      setTesting(false)
    }
  }

  async function toggleKey() {
    if (showKey) {
      setShowKey(false)
      setAi((prev) => ({ ...prev, api_key: prev.has_key ? `••••${(prev.api_key || '').slice(-4)}` : '' }))
      return
    }
    try {
      const res = await api.revealAiKey()
      if (!res.ok) throw new Error(res.error || '读取失败')
      setAi((prev) => ({ ...prev, api_key: res.api_key || '' }))
      setShowKey(true)
    } catch (err) {
      setError(msg(err))
    }
  }

  async function pickRole(value: string) {
    const res = await api.setRole(value).catch(() => null)
    if (res?.ok) {
      setRole(res.role)
      flash('角色已保存')
    } else {
      setError(res?.error || '保存失败')
    }
  }

  const hubItems: SettingsHubItem[] = [
    {
      id: 'ai',
      title: 'AI 引擎',
      desc: '本机单机可直接对话；云端 Key 和 Ollama 都是可选的',
      iconSrc: MX_ICONS.integration,
      badge: {
        text: aiLocked
          ? '由管理员托管'
          : ai.mode === 'desk'
            ? '本机单机'
            : ai.has_key
              ? `${ai.model || '已配置'}`
              : ai.mode === 'offline'
                ? (ai.ollama_model || '本地 Ollama')
                : '未填密钥，走本机单机',
        state: aiLocked ? 'off' : 'on',
      },
    },
    { id: 'role', title: '本机角色', desc: '打印主机 / 客户机 / 本地打印，只影响建议文案', iconSrc: MX_ICONS.general },
    { id: 'appearance', title: '外观', desc: '跟随环境切换明暗主题', iconSrc: MX_ICONS.appearance },
    { id: 'runtime', title: '运行信息', desc: '配置位置、主机名、权限与最近提权记录', iconSrc: MX_ICONS.advanced },
    { id: 'about', title: '关于与更新', desc: '版本、联网更新与源码说明', iconSrc: MX_ICONS.about },
  ]

  return (
    <div className="h-full overflow-y-auto" ref={scrollRef}>
      <div className="mx-auto w-full max-w-4xl space-y-4 px-5 py-6">
        {section ? (
          <div>
            <button type="button" className="settings-back" onClick={() => navigate('/settings')}>
              <ArrowLeft size={13} /> 返回设置总览
            </button>
            <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <h1 className="text-xl font-semibold tracking-tight text-ink">
                {hubItems.find((item) => item.id === section)?.title || '设置'}
              </h1>
              <span className="text-[11px] text-muted">
                {hubItems.find((item) => item.id === section)?.desc || ''}
              </span>
            </div>
          </div>
        ) : (
          <div>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h1 className="text-[26px] font-bold leading-tight tracking-tight text-ink">设置</h1>
              <span className="text-[11px] text-muted">5 个模块 · 参数保存后对下一次对话生效</span>
            </div>
            {/* 网格自己带单元格间距，向左溢出抵掉容器内边距，让分隔线通到页边；
                背景用半透明卡面，否则顶部插画会透上来，把正文压成「花底白字」 */}
            <div className="mt-3 -mx-5 border-y border-line bg-card/80 backdrop-blur-sm">
              <SettingsHub items={hubItems} onOpen={(id) => navigate(`/settings/${id}`)} />
            </div>
          </div>
        )}
        {error ? <ErrorNote>{error}</ErrorNote> : null}
        {toast ? <div className="rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{toast}</div> : null}

        <div id="ai" className={cn('space-y-4 settings-anchor', !show('ai') && 'hidden')}>
        {aiLocked ? (
          <Card className="p-5" id="ai-config">
            <SectionHead
              title="AI 引擎"
              desc="模型已随程序配置好，无需填写。模型配置由超级管理员维护。"
              extra={<Lock size={16} className="text-muted" />}
            />
            <div className="mt-4 rounded-lg border border-dashed border-line px-4 py-5">
              <div className="flex items-center gap-2 text-xs text-ink">
                <Lock size={14} className="shrink-0 text-muted" />
                <span>模型配置已隐藏。{prov?.has_key ? 'AI 引擎可直接使用。' : ''}</span>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Input
                  className="max-w-[240px]"
                  type="password"
                  value={passphrase}
                  onChange={(event) => setPassphrase(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' && passphrase) unlock()
                  }}
                  placeholder="超级管理员口令"
                  autoComplete="off"
                />
                <Button size="sm" variant="secondary" onClick={unlock} disabled={unlocking || !passphrase}>
                  {unlocking ? <Spinner className="h-3 w-3" /> : null} 解锁
                </Button>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-muted">
                解锁仅在本次运行期间有效，关闭程序后需要重新解锁。
              </p>
            </div>
          </Card>
        ) : (
        <Card className="p-5" id="ai-config">
          <SectionHead
            title="AI 引擎"
            desc="没填 API Key、也没开 Ollama 时，对话走本机单机，只查这台电脑。云端 Key 用 Windows DPAPI 加密，换电脑后要重新填写，不填也能用。"
            extra={
              <div className="flex gap-2">
                {prov?.enabled && prov?.admin ? (
                  <Button size="sm" variant="ghost" onClick={relock}>
                    <Lock size={14} /> 锁定
                  </Button>
                ) : null}
                <Button size="sm" variant="secondary" onClick={testAi} disabled={testing}>
                  {testing ? <Spinner className="h-3 w-3" /> : <RefreshCw size={14} />} 测试连接
                </Button>
                <Button size="sm" variant="primary" onClick={saveAi} disabled={Boolean(busy)}>
                  <Check size={14} /> 保存
                </Button>
              </div>
            }
          />
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Field label="运行模式">
              <Select value={ai.mode} onChange={(event) => setAi((prev) => ({ ...prev, mode: event.target.value }))}>
                <option value="desk">本机单机</option>
                <option value="cloud">云端 API</option>
                <option value="offline">本地 Ollama</option>
              </Select>
            </Field>
            {/* 按运行模式只显示会生效的那几项：填了不用的字段最容易让人误以为配错了 */}
            {ai.mode === 'cloud' ? (
              <>
                <Field label="云端模型">
                  <Input value={ai.model} onChange={(event) => setAi((prev) => ({ ...prev, model: event.target.value }))} placeholder="agnes-2.5-flash" />
                </Field>
                <Field label="API 地址">
                  <Input value={ai.base_url} onChange={(event) => setAi((prev) => ({ ...prev, base_url: event.target.value }))} placeholder="https://…/v1" />
                </Field>
                <Field label="API Key">
                  <div className="flex gap-2">
                    <Input
                      type={showKey ? 'text' : 'password'}
                      value={ai.api_key}
                      onChange={(event) => setAi((prev) => ({ ...prev, api_key: event.target.value }))}
                      placeholder={ai.has_key ? '已保存，留空不覆盖' : 'sk-…'}
                      autoComplete="off"
                    />
                    <Button size="sm" variant="ghost" onClick={toggleKey}>
                      {showKey ? <EyeOff size={14} /> : <Eye size={14} />}
                    </Button>
                  </div>
                </Field>
              </>
            ) : ai.mode === 'offline' ? (
              <>
                <Field label="Ollama 地址">
                  <Input value={ai.ollama_url} onChange={(event) => setAi((prev) => ({ ...prev, ollama_url: event.target.value }))} placeholder="http://localhost:11434" />
                </Field>
                <Field label="Ollama 模型">
                  <Input value={ai.ollama_model} onChange={(event) => setAi((prev) => ({ ...prev, ollama_model: event.target.value }))} placeholder="llama3.2" />
                </Field>
                <p className="flex items-start gap-1.5 text-[10px] leading-relaxed text-muted sm:col-span-2">
                  <Info size={12} className="mt-0.5 shrink-0" />
                  Ollama 把模型放在本机，需要服务已启动。服务没开时，对话会改走本机单机。
                </p>
              </>
            ) : (
              <p className="flex items-start gap-1.5 text-[11px] leading-relaxed text-muted sm:col-span-2">
                <Info size={12} className="mt-0.5 shrink-0" />
                本机单机不调用模型，也不需要 API Key。直接说现象，程序查这台电脑上的打印机、磁盘和软件库。清理前先给你看结果，你同意后才删。
              </p>
            )}
          </div>
          <AiTuningPanel locked={aiLocked} mode={ai.mode} />
          {test ? (
            <div className={cn('mt-3 rounded-lg px-3 py-2 text-xs', test.ok ? 'bg-ok/10 text-ok' : 'bg-bad/10 text-bad')}>
              {test.message}
              {test.ok ? (
                <p className="mt-1 text-[11px] text-muted">测试用的是当前表单。要点右上角「保存」，对话和概览才会改用这套配置。</p>
              ) : null}
            </div>
          ) : null}
          <p className="mt-3 flex items-start gap-1.5 text-[11px] leading-relaxed text-muted">
            <Info size={13} className="mt-0.5 shrink-0" />
            换到别的电脑时，API Key 解不开也能用，对话自动改走本机单机。本地 Ollama 仍要本机服务在运行。
          </p>
        </Card>
        )}
        </div>

        {/* 总览时两张卡并排；进了子页只剩一张，就该占满宽度，否则旁边留个空位很难看 */}
        <div className={cn('grid gap-4', !section && 'md:grid-cols-2')}>
          <Card className={cn('p-5 settings-anchor', !show('role') && 'hidden')} id="role">
            <SectionHead title="本机角色" desc="只影响建议文案，不影响八层判定。" />
            <div className="mt-3 flex flex-wrap gap-2">
              {ROLES.map((item) => (
                <button
                  key={item.value}
                  onClick={() => pickRole(item.value)}
                  className={cn(
                    'rounded-lg border px-3 py-1.5 text-xs transition-colors',
                    role === item.value ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink',
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </Card>

          <Card className={cn('p-5 settings-anchor', !show('appearance') && 'hidden')} id="appearance">
            <SectionHead title="外观" desc="跟随你的环境切换明暗。" />
            <div className="mt-3 flex gap-2">
              <button
                onClick={() => setTheme('light')}
                className={cn(
                  'flex flex-1 items-center justify-center gap-2 rounded-xl border px-3 py-3 text-xs',
                  theme === 'light' ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted',
                )}
              >
                <Sun size={15} /> 浅色
              </button>
              <button
                onClick={() => setTheme('dark')}
                className={cn(
                  'flex flex-1 items-center justify-center gap-2 rounded-xl border px-3 py-3 text-xs',
                  theme === 'dark' ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted',
                )}
              >
                <Moon size={15} /> 深色
              </button>
            </div>
          </Card>
        </div>

        <Card className={cn('p-5 settings-anchor', !show('runtime') && 'hidden')} id="runtime">
          <SectionHead title="运行信息" desc="配置位置、主机名、权限与版本。" />
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {[
              ['配置文件', sys?.config_path],
              ['主机名', sys?.host_name],
              ['系统', sys?.os],
              ['版本', sys?.version ? `v${sys.version}` : '—'],
              ['权限', sys?.elevated ? '已提权' : '普通权限'],
              ['AI 模式', sys?.ai_mode],
              // Bridge 实现来源：正常情况下是 source。显示 bytecode 说明源码加载失败
              // 已回退，行为可能是旧的 —— 这行就是为了避免"看起来正常"。
              ['实现来源', sys?.bridge_impl === 'bytecode' ? 'bytecode（回退）' : 'source'],
            ].map(([label, value]) => (
              <div key={String(label)} className="flex items-start gap-3 rounded-lg border border-line bg-bg/50 px-3 py-2 text-[11px]">
                <span className="w-16 shrink-0 text-muted">{label}</span>
                <span className="min-w-0 flex-1 break-all font-mono text-[10px] text-ink">{value || '—'}</span>
              </div>
            ))}
          </div>

          <div className="mt-4 border-t border-line pt-3">
            <div className="flex items-center gap-2">
              <ShieldCheck size={14} className="text-accent" />
              <span className="text-xs font-semibold text-ink">最近提权记录</span>
              <span className="text-[10px] text-muted">
                最多 20 条，不含密码与完整命令{audit.length ? ` · 已载入 ${audit.length} 条` : ''}
              </span>
              <Button
                size="sm"
                variant="ghost"
                className="ml-auto"
                onClick={async () => {
                  const res = await api.elevationAudit(20).catch(() => null)
                  if (res?.ok) setAudit(res.items || [])
                }}
              >
                刷新记录
              </Button>
            </div>
            <div className="mt-2">
              <AuditTimeline items={audit} />
            </div>
          </div>
        </Card>

        <Card className={cn('p-5 settings-anchor', !show('about') && 'hidden')} id="about">
          <div className="flex items-center gap-2">
            <Bot size={15} className="text-accent" />
            <SectionHead title="关于" desc="Printer Agent · 桌面运维智能体" />
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-muted">
            前端已迁移到 React 18 + Vite + Tailwind CSS + Zustand + Framer Motion；桌面壳仍为 pywebview，兼容 Win7 / 32 位客户机的 WebView2 环境。
            所有诊断与变更动作仍由 Python 后端白名单执行，前端只负责呈现与确认。
          </p>

          <div className="mt-4 border-t border-line pt-4">
            <div className="flex items-center gap-2">
              <RefreshCw size={14} className="text-accent" />
              <SectionHead title="联网更新" desc="从自定义更新源下载新版运行时（重启生效）" />
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-muted">
              没填地址时，启动后对照 GitHub 上已发布的版本。有新版本只打开发布页，不自动下载。
              填了 HTTPS 清单地址后，仍只更新本机运行时，不替换 U 盘启动器。
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Input
                className="min-w-[260px] flex-1"
                value={updateUrl}
                onChange={(e) => setUpdateUrl(e.target.value)}
                placeholder="https://example.com/update/manifest.json"
              />
              <Button
                size="sm"
                variant="secondary"
                disabled={updating}
                onClick={async () => {
                  setBusy('updatecfg')
                  try {
                    const res = await api.setUpdateConfig(updateUrl)
                    if (res.ok) flash('已保存更新源')
                    else flash(msg(res.error || '保存失败'))
                  } catch (err) {
                    flash(msg(err))
                  } finally {
                    setBusy('')
                  }
                }}
              >
                保存地址
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={updating || !updateUrl}
                onClick={async () => {
                  setUpdating(true)
                  try {
                    const url = updateUrl.trim()
                    if (url) {
                      const saved = await api.setUpdateConfig(url)
                      if (!saved.ok) {
                        flash(msg(saved.error || '保存失败'))
                        return
                      }
                    }
                    const res = await api.checkUpdate()
                    setUpdateInfo(res)
                    if (!res.ok) flash(msg(res.error || '检查失败'))
                  } catch (err) {
                    flash(msg(err))
                  } finally {
                    setUpdating(false)
                  }
                }}
              >
                {updating ? <Spinner /> : null} 检查更新
              </Button>
              {updateInfo?.ok && updateInfo.update_available && updateInfo.page_url ? (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => api.openWebPage(updateInfo.page_url || '')}
                >
                  查看发布页
                </Button>
              ) : null}
              {updateInfo?.ok && updateInfo.update_available && updateInfo.manifest && !updateInfo.page_url ? (
                <Button
                  size="sm"
                  variant="primary"
                  disabled={updating}
                  onClick={async () => {
                    setUpdating(true)
                    try {
                      const res = await api.downloadUpdate(updateInfo.manifest || {})
                      if (res.ok) flash(`已下载 ${res.version || ''}，重启程序后生效`)
                      else flash(msg(res.error || '下载失败'))
                    } catch (err) {
                      flash(msg(err))
                    } finally {
                      setUpdating(false)
                    }
                  }}
                >
                  {updating ? <Spinner /> : null} 下载更新
                </Button>
              ) : null}
            </div>
            {updateInfo ? (
              <div className="mt-2 text-[11px] leading-relaxed">
                {updateInfo.ok ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Chip tone={updateInfo.update_available ? 'warn' : 'ok'}>
                      当前 {updateInfo.current || '?'} · 最新 {updateInfo.latest || '?'} · {updateInfo.update_available ? '有新版本' : '已是最新'}
                    </Chip>
                    {/* 通道：api = 接口，web = 网页兜底。现场一看就知道网络走的哪条路。 */}
                    {updateInfo.channel ? (
                      <span className="text-[10px] text-muted">
                        经{updateInfo.channel === 'api' ? '接口' : '网页'}通道
                      </span>
                    ) : null}
                  </div>
                ) : (
                  <ErrorNote>{updateInfo.error || '检查失败'}</ErrorNote>
                )}
                {updateInfo.ok && updateInfo.notes ? (
                  <p className="mt-1 text-muted">更新说明：{updateInfo.notes}</p>
                ) : null}
              </div>
            ) : null}
          </div>
        </Card>
      </div>
    </div>
  )
}
