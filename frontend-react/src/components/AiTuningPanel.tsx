/**
 * AiTuningPanel.tsx —— AI 能力参数面板
 *
 * 为什么单独做：这 5 个参数原先硬编码在 ai/engine.py 与 ai/agent.py 里，
 * 现在由 web_api/bridge.py 的 get_ai_tuning / save_ai_tuning 读写，
 * 保存后下一次对话即生效（不需要重启程序）。
 *
 * 设计沿用 Motrix「参数卡片」的克制风格：细边框、无阴影、分段控件选预设，
 * 滑块只给温度一项（其余用离散档位，避免用户填出 37 秒这种数字）。
 */
import { useEffect, useState, type CSSProperties } from 'react'
import { RotateCcw, Save } from 'lucide-react'
import * as api from '../lib/api'
import { cn, msg } from '../lib/utils'
import { Button, Select } from './ui'

type PresetKey = 'safe' | 'balanced' | 'fast'

const PRESETS: { key: PresetKey; label: string; desc: string; tuning: api.AiTuning }[] = [
  {
    key: 'safe',
    label: '稳健',
    desc: '低温度、长超时、失败可回退本机',
    tuning: { temperature: 0.2, context_messages: 24, request_timeout: 120, max_retries: 3, fallback: 'ollama' },
  },
  {
    key: 'balanced',
    label: '平衡',
    desc: '默认值，日常排障推荐',
    // 与 config.py 的缺省 tuning 完全一致：只有一致，三段控件才会默认落在「平衡」上
    tuning: { temperature: 0.3, context_messages: 24, request_timeout: 90, max_retries: 2, fallback: 'stop' },
  },
  {
    key: 'fast',
    label: '极速',
    desc: '短上下文、短超时，弱网少等',
    tuning: { temperature: 0.4, context_messages: 12, request_timeout: 45, max_retries: 1, fallback: 'stop' },
  },
]

const DEFAULT_TUNING: api.AiTuning = {
  temperature: 0.3,
  context_messages: 24,
  request_timeout: 90,
  max_retries: 2,
  fallback: 'stop',
}

const FALLBACK_OPTIONS: { value: api.AiTuning['fallback']; label: string; desc: string }[] = [
  {
    value: 'stop',
    label: '停下来提示',
    desc: '本轮直接结束，把错误原因告诉用户，不擅自换模型',
  },
  {
    value: 'ollama',
    label: '转本机 Ollama',
    desc: '自动改走本机模型继续这一轮，数据不再出机器',
  },
]

const CONTEXT_OPTIONS = [8, 12, 16, 24, 32, 48]
const TIMEOUT_OPTIONS = [30, 45, 60, 90, 120, 180, 240]
const RETRY_OPTIONS = [0, 1, 2, 3, 4, 5]

function same(a: api.AiTuning, b: api.AiTuning) {
  return (
    a.temperature === b.temperature &&
    a.context_messages === b.context_messages &&
    a.request_timeout === b.request_timeout &&
    a.max_retries === b.max_retries &&
    a.fallback === b.fallback
  )
}

export function AiTuningPanel({
  locked = false,
  mode = 'cloud',
}: {
  locked?: boolean
  /** 运行模式：断网降级只在云端模式下有意义，本机模式直接隐藏那一块 */
  mode?: string
}) {
  const [tuning, setTuning] = useState<api.AiTuning>(DEFAULT_TUNING)
  const [saved, setSaved] = useState<api.AiTuning>(DEFAULT_TUNING)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')

  useEffect(() => {
    let alive = true
    api
      .getAiTuning()
      .then((res) => {
        if (!alive || !res.ok || !res.tuning) return
        setTuning(res.tuning)
        setSaved(res.tuning)
      })
      .catch(() => null)
    return () => {
      alive = false
    }
  }, [])

  const dirty = !same(tuning, saved)
  const activePreset = PRESETS.find((item) => same(item.tuning, tuning))?.key || ''

  function patch(next: Partial<api.AiTuning>) {
    setTuning((prev) => ({ ...prev, ...next }))
    setNote('')
  }

  async function save() {
    setBusy(true)
    setError('')
    try {
      const res = await api.saveAiTuning(tuning)
      if (!res.ok) throw new Error(res.error || '保存失败')
      const next = res.tuning || tuning
      setTuning(next)
      setSaved(next)
      setNote('已保存，下一次对话生效')
      window.setTimeout(() => setNote(''), 4000)
    } catch (err) {
      setError(msg(err))
    } finally {
      setBusy(false)
    }
  }

  if (mode === 'desk') {
    return (
      <div className="mt-4 rounded-xl border border-line bg-bg/40 p-4 text-[11px] leading-relaxed text-muted">
        本机单机不调用模型。温度、超时和断网降级只对云端 API 和本机 Ollama 生效。
      </div>
    )
  }

  return (
    <div className="mt-4 rounded-xl border border-line bg-bg/40 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-ink">运行参数</span>
        <span className="text-[10px] text-muted">改动在保存后对下一次对话生效，不需要重启</span>
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto"
          disabled={locked || busy}
          onClick={() => {
            setTuning(DEFAULT_TUNING)
            setNote('已恢复默认值，别忘了保存')
          }}
        >
          <RotateCcw size={13} /> 默认值
        </Button>
      </div>

      {/* 预设：三段式分段控件 */}
      <div className="mt-3 grid grid-cols-3 gap-1 rounded-lg border border-line bg-card p-1">
        {PRESETS.map((item) => (
          <button
            key={item.key}
            type="button"
            disabled={locked}
            onClick={() => patch(item.tuning)}
            title={item.desc}
            className={cn(
              'rounded-md px-2 py-1.5 text-center text-[11px] transition-colors',
              activePreset === item.key ? 'bg-accent/12 font-semibold text-accent' : 'text-muted hover:text-ink',
            )}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p className="mt-1.5 text-[10px] leading-relaxed text-muted">
        {PRESETS.find((item) => item.key === activePreset)?.desc ||
          '自定义组合：以下参数与任一预设都不同'}
      </p>

      {/* 四档参数 */}
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div>
          <div className="flex items-baseline justify-between">
            <span className="text-[11px] text-muted">温度</span>
            <span className="font-mono text-[11px] text-ink">{tuning.temperature.toFixed(2)}</span>
          </div>
          <input
            type="range"
            min={0}
            max={1.5}
            step={0.05}
            value={tuning.temperature}
            disabled={locked}
            onChange={(event) => patch({ temperature: Number(event.target.value) })}
            className="range-accent mt-1.5 w-full"
            /* 轨道左半段填主色，让「当前值」在不用拖也能看出来 */
            style={{ '--fill': `${(tuning.temperature / 1.5) * 100}%` } as CSSProperties}
          />
          <p className="mt-1 text-[10px] leading-relaxed text-muted">
            越低越稳，排障建议 0.2–0.4；调高会让结论更发散
          </p>
        </div>

        <label className="block">
          <span className="text-[11px] text-muted">上下文窗口</span>
          <Select
            className="mt-1.5"
            disabled={locked}
            value={tuning.context_messages}
            onChange={(event) => patch({ context_messages: Number(event.target.value) })}
          >
            {CONTEXT_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value} 条消息
              </option>
            ))}
          </Select>
          <p className="mt-1 text-[10px] leading-relaxed text-muted">
            发给模型的历史上限（含工具结果）。越大越连贯，也越贵
          </p>
        </label>

        <label className="block">
          <span className="text-[11px] text-muted">请求超时</span>
          <Select
            className="mt-1.5"
            disabled={locked}
            value={tuning.request_timeout}
            onChange={(event) => patch({ request_timeout: Number(event.target.value) })}
          >
            {TIMEOUT_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value} 秒
              </option>
            ))}
          </Select>
          <p className="mt-1 text-[10px] leading-relaxed text-muted">
            单次模型请求的等待上限，不是整轮对话的总时长
          </p>
        </label>

        <label className="block">
          <span className="text-[11px] text-muted">失败重试</span>
          <Select
            className="mt-1.5"
            disabled={locked}
            value={tuning.max_retries}
            onChange={(event) => patch({ max_retries: Number(event.target.value) })}
          >
            {RETRY_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value === 0 ? '不重试' : `${value} 次`}
              </option>
            ))}
          </Select>
          <p className="mt-1 text-[10px] leading-relaxed text-muted">
            只对网络抖动与 429/5xx 重试；4xx（密钥错、地址错）不重试
          </p>
        </label>
      </div>

      {/* 降级策略：只在云端模式下出现，本机模式换一句说明 */}
      <div className="mt-3 border-t border-line pt-3">
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-muted">断网降级</span>
          <span className="text-[10px] text-muted">
            {mode === 'cloud' ? '云端调不通时怎么办' : '本机模式不涉及云端降级'}
          </span>
        </div>
        {mode === 'cloud' ? (
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {FALLBACK_OPTIONS.map((item) => (
              <button
                key={item.value}
                type="button"
                disabled={locked}
                onClick={() => patch({ fallback: item.value })}
                className={cn(
                  'rounded-lg border px-3 py-2 text-left transition-colors',
                  tuning.fallback === item.value ? 'border-accent bg-accent-soft' : 'border-line hover:border-accent/40',
                )}
              >
                <span
                  className={cn(
                    'block text-[11px] font-medium',
                    tuning.fallback === item.value ? 'text-accent' : 'text-ink',
                  )}
                >
                  {item.label}
                </span>
                <span className="mt-0.5 block text-[10px] leading-relaxed text-muted">{item.desc}</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="mt-2 rounded-lg border border-dashed border-line px-3 py-2 text-[10px] leading-relaxed text-muted">
            当前是本地 Ollama：推理不出网，失败只会按上面的「失败重试」在本机重试。这一项只在切回云端 API 后生效。
          </p>
        )}
      </div>

      {error ? <p className="mt-3 rounded-lg bg-bad/10 px-3 py-2 text-[11px] text-bad">{error}</p> : null}

      <div className="mt-3 flex items-center gap-2">
        <Button size="sm" variant="primary" disabled={locked || busy || !dirty} onClick={save}>
          <Save size={13} /> {busy ? '保存中…' : dirty ? '保存参数' : '已保存'}
        </Button>
        {note ? <span className="text-[10px] text-muted">{note}</span> : null}
        {locked ? <span className="text-[10px] text-muted">模型由超级管理员托管，参数不可改</span> : null}
      </div>
    </div>
  )
}