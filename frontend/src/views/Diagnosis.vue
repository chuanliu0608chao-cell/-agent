<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import { store } from '../store'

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

interface Result {
  ok: boolean
  error?: string
  timestamp: string
  role: string
  overall: string
  counts: Record<string, number>
  layers: Layer[]
  summary: { printers: number; drivers: number; ports: number; jobs: number }
  elapsed_ms: number
}

const role = ref('unknown')
const target = ref('')
const router = useRouter()
const busy = ref(false)
const elapsed = ref(0)
const result = ref<Result | null>(null)
const error = ref('')
const previewMode = ref(false)
let timer: number | undefined

const roles = [
  { value: 'printer_host', label: '打印主机' },
  { value: 'client', label: '客户机' },
  { value: 'local', label: '本地打印' },
  { value: 'unknown', label: '不确定' },
]

const verdictMeta: Record<string, { label: string; cls: string }> = {
  PASS: { label: '通过', cls: 'pass' },
  WARN: { label: '警告', cls: 'warn' },
  FAIL: { label: '异常', cls: 'fail' },
  UNKNOWN: { label: '未知', cls: 'muted' },
}

const overallMeta = computed(() => verdictMeta[result.value?.overall || 'UNKNOWN'] || verdictMeta.UNKNOWN)

function stopTimer() {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
}

function startTimer() {
  elapsed.value = 0
  stopTimer()
  timer = window.setInterval(() => {
    elapsed.value += 1
  }, 1000)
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
    const boot = await call<{ app: { role: string } }>('get_bootstrap')
    if (boot?.app?.role) role.value = boot.app.role
  } catch {
    /* 保持默认角色 */
  }
}

async function start() {
  if (busy.value) return
  if (previewMode.value) {
    error.value = '浏览器预览模式没有后端，请在应用窗口中运行。'
    return
  }
  busy.value = true
  error.value = ''
  result.value = null
  startTimer()
  try {
    const res = await call<Result>('run_diagnosis', role.value, target.value.trim())
    if (!res.ok) throw new Error(res.error || '诊断失败')
    result.value = res
    store.diagnosis = res
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
    stopTimer()
  }
}

function goRepair() {
  router.push({ name: 'repair' })
}

function goToolbox() {
  router.push({ name: 'toolbox' })
}

onBeforeUnmount(stopTimer)
onMounted(boot)
</script>

<template>
  <div class="dx">
    <section class="card block">
      <div class="block-head">
        <div>
          <h3>诊断参数</h3>
          <p>角色只影响建议文案，不影响 8 层判定。</p>
        </div>
        <div class="head-actions">
          <button class="btn ghost" @click="router.push({ name: 'evidence' })">
            <AppIcon name="file" :size="15" />
            查看证据
          </button>
          <button class="btn ghost" @click="router.push({ name: 'ai_analysis' })">
            <AppIcon name="pulse" :size="15" />
            AI 分析
          </button>

          <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        </div>
      </div>

      <div class="row">
        <span class="label">本机角色</span>
        <button
          v-for="r in roles"
          :key="r.value"
          class="seg"
          :class="{ on: role === r.value }"
          @click="role = r.value"
        >
          {{ r.label }}
        </button>
      </div>

      <div class="row">
        <span class="label">目标打印机</span>
        <input
          v-model="target"
          class="input"
          placeholder="\\主机名\打印机名；留空则只做本机检查"
        />
      </div>

      <div class="actions">
        <button class="btn primary" :disabled="busy" @click="start">
          <AppIcon name="pulse" :size="15" />
          {{ busy ? '诊断中…' : result ? '重新诊断' : '开始诊断' }}
        </button>
        <span v-if="busy" class="chip muted">已用 {{ elapsed }}s · 界面保持可交互</span>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>专项体检</h3>
          <p>诊断负责八层判定；下面三项用于继续深入打印链路、系统底座与打印机参数。</p>
        </div>
      </div>
      <div class="special-grid">
        <button class="special" @click="router.push({ name: 'checkup' })">
          <strong>打印体检</strong>
          <span>打印机、端口、驱动与依赖服务闭环</span>
        </button>
        <button class="special" @click="router.push({ name: 'system_checkup' })">
          <strong>系统体检</strong>
          <span>端口矩阵、服务失败事件、蓝屏与磁盘/硬件日志</span>
        </button>
        <button class="special" @click="router.push({ name: 'printer_advanced' })">
          <strong>打印机高级配置</strong>
          <span>端口与监视器、Point and Print、队列参数、ACL</span>
        </button>
      </div>
    </section>

    <section v-if="busy" class="card block progress">
      <span class="spinner" />
      <div class="progress-text">
        <strong>正在采集并判定</strong>
        <p>只读采集，不改动服务、注册表、网络或防火墙。</p>
      </div>
      <span class="elapsed">{{ elapsed }}s</span>
    </section>

    <p v-if="error" class="notice fail">
      {{ error }}
      <span class="notice-actions">
        <button class="btn ghost small" @click="goToolbox">去工具箱</button>
        <button class="btn ghost small" @click="goRepair">去修复</button>
      </span>
    </p>

    <section v-if="result" class="result">
      <div class="result-head">
        <div>
          <h3>分层结果</h3>
          <p>{{ result.timestamp }} · 共 {{ result.layers.length }} 层 · 耗时 {{ result.elapsed_ms }}ms</p>
        </div>
        <div class="chips">
          <span class="chip" :class="overallMeta.cls">{{ overallMeta.label }} · {{ result.overall }}</span>
          <span class="chip pass">PASS {{ result.counts.PASS }}</span>
          <span class="chip warn">WARN {{ result.counts.WARN }}</span>
          <span class="chip fail">FAIL {{ result.counts.FAIL }}</span>
        </div>
      </div>

      <article
        v-for="layer in result.layers"
        :key="layer.name"
        class="layer card"
        :class="'v-' + layer.verdict.toLowerCase()"
      >
        <span class="bar" />
        <div class="layer-body">
          <div class="layer-top">
            <strong>{{ layer.name }}</strong>
            <span class="chip" :class="verdictMeta[layer.verdict]?.cls || 'muted'">
              {{ verdictMeta[layer.verdict]?.label || layer.verdict }}
            </span>
          </div>
          <p>{{ layer.detail }}</p>
          <div v-if="layer.suggestion" class="layer-foot">
            <span>{{ layer.suggestion.step }}</span>
            <button
              v-if="layer.suggestion.action_id"
              class="btn ghost small"
              @click="goRepair"
            >
              去修复：{{ layer.suggestion.action_name || layer.suggestion.action_id }}
            </button>
          </div>
        </div>
      </article>

      <div class="summary card">
        <span>打印机 {{ result.summary.printers }}</span>
        <span>驱动 {{ result.summary.drivers }}</span>
        <span>端口 {{ result.summary.ports }}</span>
        <span>队列作业 {{ result.summary.jobs }}</span>
      </div>
    </section>

    <section v-else-if="!busy && !error" class="empty card">
      <p>尚未执行诊断</p>
      <span>诊断只读取系统状态；不会修改服务、注册表、网络或防火墙。</span>
    </section>
  </div>
</template>

<style scoped>
.dx {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.block {
  padding: 20px 22px;
}
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.block h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.block-head p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.label {
  width: 82px;
  flex: 0 0 82px;
  font-size: 12px;
  color: var(--text-secondary);
}
.seg {
  height: 30px;
  padding: 0 14px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}
.seg:hover {
  background: var(--card-hover);
  color: var(--text);
}
.seg.on {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--text);
}
.input {
  flex: 1;
  min-width: 220px;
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
.actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 18px;
}
.progress {
  display: flex;
  align-items: center;
  gap: 16px;
}
.spinner {
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border: 2px solid var(--primary-soft);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.progress-text strong {
  font-size: 13px;
  font-weight: 600;
}
.progress-text p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.elapsed {
  margin-left: auto;
  font-size: 18px;
  font-weight: 600;
  color: var(--primary);
}
.result {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.result-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 4px;
}
.result-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.result-head p {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.layer {
  display: flex;
  overflow: hidden;
}
.bar {
  width: 3px;
  flex: 0 0 3px;
  background: var(--text-muted);
}
.v-pass .bar {
  background: var(--pass);
}
.v-warn .bar {
  background: var(--warn);
}
.v-fail .bar {
  background: var(--fail);
}
.layer-body {
  padding: 14px 18px;
  min-width: 0;
}
.layer-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.layer-top strong {
  font-size: 13px;
  font-weight: 600;
}
.layer-body p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.layer-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--border);
  font-size: 11px;
  color: var(--text-muted);
}
.layer-foot .btn {
  margin-left: auto;
}
.notice-actions {
  display: inline-flex;
  gap: 8px;
  margin-left: 12px;
}
.special-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.special {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--text);
  text-align: left;
  cursor: pointer;
}
.special:hover {
  border-color: var(--primary);
}
.special strong {
  font-size: 13px;
}
.special span {
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.summary {
  display: flex;
  gap: 24px;
  padding: 14px 18px;
  font-size: 12px;
  color: var(--text-secondary);
}
.empty {
  padding: 40px 22px;
  text-align: center;
}
.empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.empty span {
  display: block;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-muted);
}
.notice {
  margin: 0;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
  word-break: break-all;
}
.notice.fail {
  background: var(--fail-soft);
  color: var(--fail);
}
</style>