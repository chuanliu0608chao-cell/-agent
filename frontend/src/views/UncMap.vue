<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import * as api from '../api/bridge-api'

interface PrinterOption {
  name: string
  driver?: string
  port?: string
}

const router = useRouter()
const step = ref(1)
const host = ref('')
const share = ref('')
const driver = ref('')
const printerName = ref('')
const printers = ref<PrinterOption[]>([])
const drivers = ref<string[]>([])
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const confirmOpen = ref(false)
const result = ref<Record<string, any> | null>(null)
const fallbackInfo = ref<api.ElevationFailureFields | null>(null)

const uncPath = computed(() => (host.value.trim() && share.value.trim()
  ? `\\\\${host.value.trim()}\\${share.value.trim()}`
  : ''))
const canNextOne = computed(() => Boolean(host.value.trim() && share.value.trim()))
const canNextTwo = computed(() => Boolean(driver.value.trim() && printerName.value.trim()))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function validName(value: string): boolean {
  return /^[A-Za-z0-9.\-_ ]+$/.test(value.trim())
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
  await loadOptions()
}

async function loadOptions() {
  loading.value = true
  error.value = ''
  try {
    const res = await call<{
      ok: boolean
      printers?: PrinterOption[]
      drivers?: { name: string }[]
      error?: string
    }>('unc_options')
    if (!res.ok) throw new Error(res.error || '读取本机打印机/驱动失败')
    printers.value = res.printers || []
    drivers.value = (res.drivers || []).map((item) => item.name).filter(Boolean)
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

function usePrinter(item: PrinterOption) {
  driver.value = item.driver || ''
  const base = item.name.replace(/[\\/:;|=,+*?"<>[\]]/g, '').trim() || '共享打印机'
  printerName.value = `${base}-Local`
}

function next() {
  error.value = ''
  if (step.value === 1 && !canNextOne.value) {
    error.value = '请填写主机名与共享名'
    return
  }
  if (step.value === 2) {
    if (!canNextTwo.value) {
      error.value = '请选择驱动并填写新的打印机名称'
      return
    }
    if (!validName(printerName.value)) {
      error.value = '打印机名只允许字母、数字、点、减号、下划线与空格'
      return
    }
  }
  step.value = Math.min(3, step.value + 1)
}

function prev() {
  error.value = ''
  step.value = Math.max(1, step.value - 1)
}

function askCreate() {
  error.value = ''
  if (!host.value.trim() || !share.value.trim() || !driver.value.trim() || !printerName.value.trim()) {
    error.value = '主机、共享名、驱动、打印机名均不能为空'
    return
  }
  confirmOpen.value = true
}

async function createMap() {
  confirmOpen.value = false
  if (busy.value) return
  busy.value = true
  error.value = ''
  toast.value = ''
  result.value = null
  try {
    const res = await api.uncMap(
      host.value.trim(), share.value.trim(),
      driver.value.trim(), printerName.value.trim(),
    )
    result.value = res
    if (!res.ok) {
      fallbackInfo.value = {
        reason_code: res.reason_code,
        reason_label: res.reason_label,
        fallback: res.fallback,
        manual_command: res.manual_command,
      }
      throw new Error(String(res.error || (res as any).message || '映射失败'))
    }
    fallbackInfo.value = null
    toast.value = '映射已创建'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = false
  }
}

function reset() {
  step.value = 1
  result.value = null
  toast.value = ''
  error.value = ''
}

onMounted(boot)
</script>

<template>
  <div class="unc">
    <section class="banner card">
      <AppIcon name="share" :size="17" />
      <div>
        <strong>用 Local Port 绕过共享驱动下发失败：把 \\主机\共享名 建成本机端口。</strong>
        <p>写入前自动创建快照；需要管理员授权（UAC）。仅用于无法通过常规连接添加共享打印机时。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn ghost small" @click="router.push({ name: 'share_wizard' })">共享专项</button>
        <button class="btn ghost small" @click="router.push({ name: 'toolbox' })">返回工具箱</button>
      </div>
    </section>

    <section class="card steps">
      <div class="step" :class="{ on: step >= 1 }"><span>1</span>目标共享</div>
      <i />
      <div class="step" :class="{ on: step >= 2 }"><span>2</span>驱动与名称</div>
      <i />
      <div class="step" :class="{ on: step >= 3 }"><span>3</span>确认创建</div>
    </section>

    <section v-if="step === 1" class="card block">
      <div class="block-head">
        <div>
          <h3>共享打印机地址</h3>
          <p>填主机名或 IP，以及对方共享出来的打印机名。</p>
        </div>
        <button class="btn ghost small" :disabled="loading" @click="loadOptions">
          <AppIcon name="refresh" :size="14" />
          {{ loading ? '读取中…' : '刷新本机清单' }}
        </button>
      </div>
      <div class="row">
        <label>主机名 / IP<input v-model="host" class="input" placeholder="192.168.1.10 或 PC-01" /></label>
        <label>共享名<input v-model="share" class="input" placeholder="HP404" /></label>
      </div>
      <p class="unc-preview">UNC：<code>{{ uncPath || '\\\\主机\\共享名' }}</code></p>
      <div class="actions">
        <button class="btn primary" @click="next">下一步</button>
      </div>
    </section>

    <section v-else-if="step === 2" class="card block">
      <div class="block-head">
        <div>
          <h3>选择驱动与新打印机名称</h3>
          <p>驱动必须是本机已安装的打印驱动；新名称是建在本机的那台“映射打印机”。</p>
        </div>
      </div>
      <div v-if="printers.length" class="quick">
        <span>从本机打印机取驱动：</span>
        <button v-for="item in printers.slice(0, 6)" :key="item.name" class="btn ghost small" @click="usePrinter(item)">
          {{ item.name }}
        </button>
      </div>
      <div class="row">
        <label>驱动
          <select v-model="driver" class="input">
            <option value="">请选择驱动</option>
            <option v-for="name in drivers" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <label>新打印机名称<input v-model="printerName" class="input" placeholder="HP404-Local" /></label>
      </div>
      <div class="actions">
        <button class="btn ghost" @click="prev">上一步</button>
        <button class="btn primary" @click="next">下一步</button>
      </div>
    </section>

    <section v-else class="card block">
      <div class="block-head">
        <div>
          <h3>确认创建映射</h3>
          <p>将执行：创建 Local Port → 用所选驱动创建打印机。过程需要一次 UAC。</p>
        </div>
      </div>
      <div class="review">
        <div><span>UNC 地址</span><code>{{ uncPath }}</code></div>
        <div><span>驱动</span><strong>{{ driver }}</strong></div>
        <div><span>本机打印机名</span><strong>{{ printerName }}</strong></div>
      </div>
      <p class="hint">失败时不会删除任何已有打印机；已创建的端口可能残留，可在「打印工作台」中清理。</p>
      <div class="actions">
        <button class="btn ghost" @click="prev">上一步</button>
        <button class="btn primary" :disabled="busy" @click="askCreate">
          <AppIcon name="share" :size="15" />
          {{ busy ? '创建中…' : '创建映射' }}
        </button>
        <button v-if="result" class="btn ghost" @click="reset">重新开始</button>
      </div>
      <div v-if="result" class="result" :class="{ fail: !result.ok }">
        <strong>{{ result.ok ? '映射完成' : '映射未完成' }}</strong>
        <p v-if="result.message">{{ result.message }}</p>
        <p v-if="result.unc_path">端口：<code>{{ result.unc_path }}</code></p>
        <p v-if="result.port">端口输出：{{ result.port }}</p>
        <p v-if="result.printer">打印机输出：{{ result.printer }}</p>
        <p v-if="result.snapshot_id">快照：<code>{{ result.snapshot_id }}</code></p>
        <p v-if="result.error">错误：{{ result.error }}</p>
      </div>
    </section>

<p v-if="error" class="notice fail">{{ error }}</p>

    <div v-if="fallbackInfo" class="fallback">
      <strong>
        提权未完成：{{ fallbackInfo.reason_label || fallbackInfo.reason_code || '未知原因' }}
      </strong>
      <ul v-if="(fallbackInfo.fallback || []).length">
        <li v-for="item in fallbackInfo.fallback || []" :key="item.id">
          {{ item.label }}<span v-if="item.note" class="muted"> · {{ item.note }}</span>
        </li>
      </ul>
      <div v-if="fallbackInfo.manual_command" class="cmd-row">
        <code>{{ fallbackInfo.manual_command }}</code>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="confirmOpen" class="mask" @click.self="confirmOpen = false">
        <div class="dialog card">
          <h3>确认创建 UNC 映射</h3>
          <p>将对 <code>{{ uncPath }}</code> 创建 Local Port，并用驱动「{{ driver }}」建立本机打印机「{{ printerName }}」。</p>
          <p class="warn-text">这会在系统中新增打印机对象，需要管理员权限。会先自动创建快照。</p>
          <div class="dialog-actions">
            <button class="btn ghost" @click="confirmOpen = false">取消</button>
            <button class="btn primary" @click="createMap">确认创建</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.unc {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--surface-alt);
}
.banner strong {
  display: block;
  font-size: 13px;
}
.banner p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.banner .actions {
  margin-left: auto;
  display: flex;
  gap: 8px;
  align-items: center;
}
.steps {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 18px;
}
.step {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-muted);
}
.step span {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  border: 1px solid var(--border);
  font-size: 11px;
}
.step.on {
  color: var(--text);
}
.step.on span {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
}
.steps i {
  flex: 1;
  height: 1px;
  background: var(--border);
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
.row {
  display: flex;
  gap: 14px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.row label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  color: var(--text-secondary);
  flex: 1;
  min-width: 200px;
}
.input {
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.input:focus {
  border-color: var(--primary);
}
.unc-preview {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.unc-preview code,
.review code,
.result code {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text);
}
.quick {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  flex-wrap: wrap;
  font-size: 11px;
  color: var(--text-muted);
}
.review {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 16px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--input);
  font-size: 12px;
}
.review div {
  display: flex;
  gap: 12px;
}
.review span {
  width: 100px;
  color: var(--text-muted);
}
.actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 18px;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.result {
  margin-top: 16px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--pass-soft);
  font-size: 12px;
  line-height: 1.7;
}
.result.fail {
  background: var(--fail-soft);
}
.result p {
  margin: 4px 0 0;
  word-break: break-all;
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
.notice.pass {
  background: var(--pass-soft);
  color: var(--pass);
}
.mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: grid;
  place-items: center;
  z-index: 40;
}
.dialog {
  width: 440px;
  padding: 20px 22px;
}
.dialog h3 {
  margin: 0;
  font-size: 15px;
}
.dialog p {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
}
.warn-text {
  color: var(--warn) !important;
}
.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 18px;
}
.fallback {
  padding: 12px 14px;
  border: 1px solid var(--warn);
  border-radius: 8px;
  background: var(--warn-soft);
  color: var(--warn);
  font-size: 12px;
  line-height: 1.7;
}
.fallback ul {
  margin: 6px 0 0;
  padding-left: 18px;
}
.fallback .cmd-row {
  margin-top: 8px;
}
.fallback code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  word-break: break-all;
}
</style>