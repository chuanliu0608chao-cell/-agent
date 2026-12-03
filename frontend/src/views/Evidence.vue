<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface Suggestion {
  step: string
  verdict: string
  layer: string
  action_id?: string | null
  action_name?: string
}

interface Layer {
  name: string
  verdict: string
  detail: string
  evidence_ids: string[]
  suggestion?: Suggestion | null
}

const LAYER_FIELDS: Record<string, string[]> = {
  '1. Spooler 服务': ['spooler.status', 'spooler.start_mode', 'spooler.path'],
  '2. 依赖服务': ['spooler.dependencies'],
  '3. 打印机清单': ['printers'],
  '4. 驱动': ['drivers'],
  '5. 网络配置': ['network'],
  '6. 防火墙规则': ['firewall'],
  '7. 网络发现': ['discovery'],
  '8. 注册表策略': ['registry'],
}

const statusMeta: Record<string, { label: string; cls: string }> = {
  PASS: { label: '通过', cls: 'pass' },
  WARN: { label: '警告', cls: 'warn' },
  FAIL: { label: '异常', cls: 'fail' },
  UNKNOWN: { label: '未知', cls: 'muted' },
}

const router = useRouter()
const layers = ref<Layer[]>([])
const data = ref<Record<string, any>>({})
const timestamp = ref('')
const selected = ref(0)
const loading = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const showJson = ref(false)
const exporting = ref(false)

const current = computed(() => layers.value[selected.value] || null)
const fields = computed(() => {
  if (!current.value) return []
  return (LAYER_FIELDS[current.value.name] || []).map((path) => ({
    path,
    value: dig(data.value, path),
  }))
})

function dig(source: any, path: string): any {
  let cur = source
  for (const part of path.split('.')) {
    if (cur && typeof cur === 'object') cur = cur[part]
    else return null
  }
  return cur
}

function pretty(value: any): string {
  if (value === null || value === undefined) return '（空）'
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await call<{
      ok: boolean
      timestamp?: string
      layers?: Layer[]
      data?: Record<string, any>
      error?: string
    }>('evidence_data')
    if (!res.ok) throw new Error(res.error || '读取证据失败')
    layers.value = res.layers || []
    data.value = res.data || {}
    timestamp.value = res.timestamp || ''
    if (selected.value >= layers.value.length) selected.value = 0
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

async function copyJson() {
  try {
    await navigator.clipboard.writeText(JSON.stringify(data.value, null, 2))
    toast.value = '原始 JSON 已复制'
  } catch {
    toast.value = '复制失败，请手动选择文本'
  }
}

async function copyLayer() {
  if (!current.value) return
  try {
    await navigator.clipboard.writeText(JSON.stringify(current.value, null, 2))
    toast.value = '该层结论已复制'
  } catch {
    toast.value = '复制失败，请手动选择文本'
  }
}

async function exportReport() {
  if (exporting.value) return
  exporting.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('export_report')
    if (!res.ok) throw new Error(res.error || '导出失败')
    toast.value = `HTML 报告已导出：${res.path || ''}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    exporting.value = false
  }
}

onMounted(async () => {
  if (!bridgeAvailable()) {
    try {
      await waitBridge(4000)
    } catch {
      previewMode.value = true
      return
    }
  }
  await load()
})
</script>

<template>
  <div class="ev">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>证据只读，结论来自 core/analyzers.py，界面不改写判定。</strong>
        <p>左侧选择分层，右侧查看该层采集到的原始值与判定依据。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn ghost" @click="copyJson">复制原始 JSON</button>
        <button class="btn ghost" :disabled="exporting" @click="exportReport">
          {{ exporting ? '导出中…' : '导出 HTML 报告' }}
        </button>
        <button class="btn secondary" :disabled="loading" @click="load">
          <AppIcon name="refresh" :size="15" />
          刷新
        </button>
      </div>
    </section>

    <section v-if="!layers.length && !loading" class="card empty">
      <p>还没有可查看的证据</p>
      <span>诊断数据是唯一证据来源。请先在「智能诊断」执行一次本机诊断，这里不会展示示例或推测数据。</span>
      <button class="btn primary" @click="router.push({ name: 'diagnosis' })">去诊断</button>
    </section>

    <section v-else class="layout">
      <aside class="side card">
        <div class="side-head">
          <strong>分层结论</strong>
          <code>{{ timestamp.slice(5, 16) }}</code>
        </div>
        <button
          v-for="(layer, index) in layers"
          :key="layer.name"
          class="layer-item"
          :class="{ on: selected === index }"
          @click="selected = index"
        >
          <span class="layer-bar" :class="'v-' + layer.verdict.toLowerCase()" />
          <span class="layer-text">
            <span class="layer-top">
              <strong>{{ layer.name }}</strong>
              <span class="chip" :class="statusMeta[layer.verdict]?.cls || 'muted'">
                {{ layer.verdict }}
              </span>
            </span>
            <span class="layer-detail">{{ layer.detail }}</span>
          </span>
        </button>
        <div class="side-foot">
          判定逻辑来自 core/analyzers.py<br />
          界面只做呈现，不改写结论
        </div>
      </aside>

      <div v-if="current" class="detail">
        <div class="detail-head">
          <h3>{{ current.name }}</h3>
          <span class="chip" :class="statusMeta[current.verdict]?.cls || 'muted'">
            {{ statusMeta[current.verdict]?.label || '未知' }} · {{ current.verdict }}
          </span>
          <button class="btn ghost small" @click="copyLayer">复制本层</button>
        </div>

        <section class="card block">
          <span class="label">判定结论</span>
          <p class="conclusion">{{ current.detail }}</p>
        </section>

        <section v-if="current.suggestion" class="card block">
          <span class="label">修复建议</span>
          <p class="conclusion">{{ current.suggestion.step }}</p>
          <button
            v-if="current.suggestion.action_id"
            class="btn ghost small"
            @click="router.push({ name: 'repair' })"
          >
            前往修复：{{ current.suggestion.action_name || current.suggestion.action_id }}
          </button>
        </section>

        <section class="card block">
          <span class="label">该层原始值</span>
          <div v-for="field in fields" :key="field.path" class="field">
            <code class="field-path">{{ field.path }}</code>
            <pre class="field-value">{{ pretty(field.value) }}</pre>
          </div>
          <p v-if="!fields.length" class="hint">该层没有可映射的原始字段。</p>
        </section>

        <section class="card block">
          <div class="json-head">
            <span class="label">原始 JSON</span>
            <button class="btn ghost small" @click="showJson = !showJson">
              {{ showJson ? '收起' : '展开' }}
            </button>
          </div>
          <pre v-if="showJson" class="json">{{ JSON.stringify(data, null, 2) }}</pre>
          <p v-else class="hint">完整诊断数据结构，含八层结论与全部采集字段。</p>
        </section>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>
  </div>
</template>

<style scoped>
.ev {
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
  grid-template-columns: 320px minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}
.side {
  padding: 12px;
}
.side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 6px 10px;
  font-size: 12px;
}
.side-head code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
}
.layer-item {
  display: flex;
  width: 100%;
  gap: 8px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.layer-item:hover {
  background: var(--card-hover);
}
.layer-item.on {
  background: var(--primary-soft);
}
.layer-bar {
  width: 3px;
  flex: 0 0 3px;
  border-radius: 2px;
  background: var(--text-muted);
}
.layer-bar.v-pass {
  background: var(--pass);
}
.layer-bar.v-warn {
  background: var(--warn);
}
.layer-bar.v-fail {
  background: var(--fail);
}
.layer-text {
  flex: 1;
  min-width: 0;
  padding: 7px 6px;
}
.layer-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.layer-top strong {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.layer-detail {
  display: block;
  margin-top: 2px;
  font-size: 10px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.side-foot {
  padding: 10px 6px 4px;
  border-top: 1px solid var(--divider);
  margin-top: 8px;
  font-size: 10px;
  color: var(--text-muted);
  line-height: 1.6;
}
.detail {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.detail-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.detail-head .btn {
  margin-left: auto;
}
.block {
  padding: 14px 18px;
}
.label {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  color: var(--text-muted);
}
.conclusion {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.7;
}
.field {
  padding: 8px 0;
  border-top: 1px solid var(--divider);
}
.field:first-of-type {
  border-top: 0;
}
.field-path {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--primary);
}
.field-value {
  margin: 4px 0 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--input);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 260px;
  overflow-y: auto;
}
.hint {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.json-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.json-head .label {
  margin-bottom: 0;
}
.json {
  margin: 8px 0 0;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--input);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 360px;
  overflow-y: auto;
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
  max-width: 560px;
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
</style>