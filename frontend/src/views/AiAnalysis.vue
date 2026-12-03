<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface Layer {
  name: string
  verdict: string
  detail: string
}

interface PreviewRow {
  label: string
  value: any
}

const router = useRouter()
const layers = ref<Layer[]>([])
const rows = ref<PreviewRow[]>([])
const errorCode = ref('')
const output = ref('')
const busy = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const mode = ref('offline')
const baseUrl = ref('')
const model = ref('')
const confirmCloud = ref(false)
const aiState = ref<{ ready?: boolean; label?: string; target?: string } | null>(null)

async function loadAiStatus() {
  try {
    const res = await call<{ ok: boolean; ready?: boolean; label?: string; target?: string }>('ai_status')
    if (res.ok) aiState.value = res
  } catch {
    /* 引擎状态读取失败不影响分析入口 */
  }
}

const overall = computed(() => {
  if (!layers.value.length) return { label: '无数据', cls: 'muted' }
  const verdicts = layers.value.map((l) => l.verdict)
  if (verdicts.includes('FAIL')) return { label: '异常', cls: 'fail' }
  if (verdicts.includes('WARN')) return { label: '警告', cls: 'warn' }
  return { label: '通过', cls: 'pass' }
})
const abnormal = computed(() => layers.value.filter((l) => l.verdict !== 'PASS'))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function brief(value: any): string {
  if (Array.isArray(value)) return `${value.length} 项`
  if (value && typeof value === 'object') return `${Object.keys(value).length} 个字段`
  if (value === null || value === undefined) return '（空）'
  return String(value)
}

async function boot() {
  if (!bridgeAvailable()) {
    try {
      await waitBridge(4000)
    } catch {
      previewMode.value = true
      return
    }
  }
  try {
    const res = await call<{ ok: boolean; layers?: Layer[]; error?: string }>('evidence_data')
    if (res.ok) layers.value = res.layers || []
    const preview = await call<{ ok: boolean; rows?: PreviewRow[] }>('ai_preview')
    if (preview.ok) rows.value = preview.rows || []
    const cfg = await call<{ ok: boolean; config: { mode?: string; base_url?: string; model?: string } }>(
      'get_ai_config',
    )
    if (cfg.ok) {
      mode.value = cfg.config.mode || 'offline'
      baseUrl.value = cfg.config.base_url || ''
      model.value = cfg.config.model || ''
    }
  } catch (err) {
    error.value = msg(err)
  }
}

async function run() {
  if (busy.value) return
  if (!layers.value.length) {
    error.value = 'AI 分析必须基于真实诊断证据，请先执行诊断'
    return
  }
  if (mode.value === 'cloud') {
    confirmCloud.value = true
    return
  }
  await analyze()
}

async function analyze() {
  confirmCloud.value = false
  busy.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; text?: string; mode?: string; error?: string }>(
      'ai_analyze', errorCode.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || 'AI 分析失败')
    output.value = res.text || ''
    mode.value = res.mode || mode.value
    toast.value = '分析完成，结果仅供人工判断'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = false
  }
}

async function copyOutput() {
  if (!output.value) return
  try {
    await navigator.clipboard.writeText(output.value)
    toast.value = '已复制分析结果'
  } catch {
    toast.value = '复制失败，请手动选择文本'
  }
}

function clearOutput() {
  output.value = ''
}

onMounted(loadAiStatus)
onMounted(boot)
</script>

<template>
  <div class="ai">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>AI 是维修顾问：只输出根因假设与建议，不触碰系统。</strong>
        <p>所有修改仍要回到「智能修复」走白名单 + Helper + 逐项确认。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn secondary" @click="router.push({ name: 'settings' })">
          <AppIcon name="gear" :size="15" />
          AI 设置
        </button>
        <button class="btn primary" :disabled="busy" @click="run">
          <AppIcon name="pulse" :size="15" />
          {{ busy ? '分析中…' : '执行分析' }}
        </button>
      </div>
    </section>

    <section v-if="!layers.length && !busy" class="card empty">
      <p>没有诊断数据可用</p>
      <span>AI 分析必须基于真实诊断证据；请先执行一次诊断。</span>
      <button class="btn primary" @click="router.push({ name: 'diagnosis' })">去诊断</button>
    </section>

    <section v-else class="layout">
      <aside class="left">
        <section class="card block">
          <span class="label">诊断证据摘要</span>
          <div class="summary-head">
            <span class="chip" :class="overall.cls">{{ overall.label }}</span>
            <span class="muted">{{ layers.length }} 层</span>
          </div>
          <div v-if="abnormal.length" class="abnormal">
            <div v-for="layer in abnormal" :key="layer.name" class="abn-row">
              <span class="chip" :class="layer.verdict === 'FAIL' ? 'fail' : 'warn'">
                {{ layer.verdict }}
              </span>
              <strong>{{ layer.name }}</strong>
              <span class="detail">{{ layer.detail }}</span>
            </div>
          </div>
          <p v-else class="hint">所有层均为 PASS，没有异常项可供分析。</p>
        </section>

        <section class="card block">
          <span class="label">用户报告的错误码（可选）</span>
          <input v-model="errorCode" class="input" placeholder="例如 0x0000011b" />
        </section>

        <section class="card block">
          <span class="label">当前 AI 引擎</span>
          <div class="mode-row">
            <strong>{{ mode === 'cloud' ? '云端 API' : '本地 Ollama' }}</strong>
            <span class="muted">
              {{ mode === 'cloud' ? `${baseUrl} · ${model}` : '本机 11434' }}
            </span>
          </div>
          <div class="mode-row">
            <span class="chip" :class="aiState?.ready ? 'pass' : 'warn'">
              {{ aiState?.label || '状态读取中' }}
            </span>
            <span class="muted">{{ aiState?.target || '离线规则引擎不访问网络' }}</span>
          </div>
          <p class="hint">
            本地 Ollama ≠ 离线保证：它仍需访问本机 11434 端口。
          </p>
        </section>
      </aside>

      <section class="right card">
        <div class="right-head">
          <strong>AI 根因分析与维修建议</strong>
          <span class="muted">仅供人工判断</span>
          <button v-if="output" class="btn ghost small" @click="copyOutput">复制结果</button>
          <button v-if="output" class="btn ghost small" @click="clearOutput">清空</button>
        </div>
        <textarea
          class="output"
          :value="output || '点击右上角「执行分析」开始。\n\nAI 会读取本次诊断的证据摘要（系统信息、Spooler、网络、防火墙、注册表、SMB、八层结论），给出根因假设与建议步骤。\n\nAI 不会执行任何命令；所有系统修改都必须回到「智能修复」走白名单 + Helper。'"
          readonly
        />
        <p class="hint">
          AI 不提供 PowerShell 执行能力；高风险建议（RPC 降级、SMB 签名放宽等）必须由你在修复中心逐条确认。
        </p>
      </section>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmCloud"
      wide
      title="云端分析确认"
      confirm-text="发送并分析"
      danger
      @cancel="confirmCloud = false"
      @confirm="analyze"
    >
      <p>本次分析会把以下诊断证据发送到配置的 API 端点：</p>
      <ul>
        <li v-for="row in rows" :key="row.label">{{ row.label }}：{{ brief(row.value) }}</li>
      </ul>
      <p>端点：{{ baseUrl }}　模型：{{ model }}</p>
      <p class="danger-text">
        不含 API Key，也不含打印作业内容（仅作业数量与状态摘要）。如不希望外发，请切换到「本地 Ollama」。
      </p>
    </AppModal>
  </div>
</template>

<style scoped>
.ai {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--surface-alt);
  border-color: var(--border);
}
.banner strong {
  display: block;
  font-size: 13px;
  color: var(--text);
}
.banner p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.layout {
  display: grid;
  grid-template-columns: minmax(320px, 0.9fr) minmax(0, 1.4fr);
  gap: 14px;
  align-items: start;
}
.left {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.block {
  padding: 14px 18px;
}
.label {
  display: block;
  margin-bottom: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.summary-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.muted {
  font-size: 11px;
  color: var(--text-muted);
}
.abnormal {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.abn-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 11px;
  line-height: 1.5;
}
.abn-row strong {
  white-space: nowrap;
}
.abn-row .detail {
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
}
.input {
  width: 100%;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  outline: none;
}
.input:focus {
  border-color: var(--primary);
}
.mode-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.mode-row strong {
  font-size: 13px;
  color: var(--primary);
}
.hint {
  margin: 8px 0 0;
  font-size: 10px;
  color: var(--text-muted);
  line-height: 1.6;
}
.right {
  display: flex;
  flex-direction: column;
  padding: 14px 18px;
  min-height: 420px;
}
.right-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.right-head strong {
  font-size: 13px;
  font-weight: 600;
}
.right-head .btn {
  margin-left: 4px;
}
.output {
  flex: 1;
  min-height: 340px;
  margin-top: 10px;
  padding: 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  line-height: 1.7;
  resize: vertical;
  outline: none;
}
.empty {
  padding: 40px 24px;
  text-align: center;
}
.empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.empty span {
  display: block;
  margin: 6px auto 14px;
  max-width: 520px;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.btn.small {
  height: 26px;
  padding: 0 10px;
  font-size: 11px;
}
.notice {
  margin: 0;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}
.notice.fail {
  background: var(--fail-soft);
  color: var(--fail);
}
.notice.pass {
  background: var(--pass-soft);
  color: var(--pass);
}
.danger-text {
  color: var(--fail);
}
</style>