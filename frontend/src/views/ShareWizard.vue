<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface CheckItem {
  name: string
  status: string
  detail: string
  action_id?: string
}

interface Assess {
  ready: boolean
  checks: CheckItem[]
  fails: number
  warns: number
  actions: string[]
  printers?: string[]
  timestamp?: string
  error?: string
}

interface KnowledgeEntry {
  code: string
  scene: string
  root_cause: string
  action: string
  risk: string
}

const router = useRouter()
const role = ref('printer_host')
const code = ref('')
const assess = ref<Assess | null>(null)
const knowledge = ref<KnowledgeEntry[]>([])
const testPrinter = ref('')
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const confirmTest = ref(false)

const roles = [
  {
    value: 'printer_host',
    label: '打印主机',
    desc: '共享打印机、防火墙、网络发现、共享名',
  },
  {
    value: 'client',
    label: '客户机',
    desc: 'Ghost 连接、RPC、目标探测、SMB 设置',
  },
]

const statusMeta: Record<string, { label: string; cls: string }> = {
  PASS: { label: '正常', cls: 'pass' },
  WARN: { label: '需关注', cls: 'warn' },
  FAIL: { label: '异常', cls: 'fail' },
  UNKNOWN: { label: '未知', cls: 'muted' },
}

const summary = computed(() => {
  if (!assess.value?.ready) return null
  if (assess.value.fails) return { text: `异常 ${assess.value.fails} 项`, cls: 'fail' }
  if (assess.value.warns) return { text: `关注 ${assess.value.warns} 项`, cls: 'warn' }
  return { text: '未发现明显共享问题', cls: 'pass' }
})

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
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
    const current = boot.app?.role || ''
    if (current === 'printer_host' || current === 'client') role.value = current
  } catch {
    /* 保持默认 */
  }
  await Promise.all([loadAssess(), loadKnowledge()])
}

async function loadAssess() {
  busy.value = '评估共享项'
  error.value = ''
  try {
    const res = await call<Assess>('share_assess', role.value)
    assess.value = res
    if (res.printers?.length) testPrinter.value = res.printers[0]
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function loadKnowledge() {
  try {
    const res = await call<{ ok: boolean; items: KnowledgeEntry[] }>('share_knowledge', code.value)
    if (res.ok) knowledge.value = res.items || []
  } catch {
    knowledge.value = []
  }
}

function setRole(value: string) {
  role.value = value
  loadAssess()
}

function goDiagnosis() {
  router.push({ name: 'diagnosis' })
}

function goRepair() {
  router.push({ name: 'repair' })
}

function askTest() {
  if (testPrinter.value) confirmTest.value = true
}

async function doTest() {
  confirmTest.value = false
  busy.value = '发送测试页'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; error?: string }>('print_test_page', testPrinter.value)
    if (!res.ok) throw new Error(res.error || '发送失败')
    toast.value = `已向「${testPrinter.value}」发送测试页`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

onMounted(boot)
</script>

<template>
  <div class="sw">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>本页只读分析最近一次诊断证据；修复动作仍需到「智能修复」逐项确认。</strong>
        <p>不会在这里直接修改注册表、服务或共享权限。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <span v-if="busy" class="chip create">{{ busy }}…</span>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>选择本机角色</h3>
          <p>主机和客户机的检查项不同。</p>
        </div>
        <button class="btn ghost" @click="router.push({ name: 'unc_map' })">
          UNC 映射（Local Port）
        </button>
      </div>
      <div class="roles">
        <button
          v-for="item in roles"
          :key="item.value"
          class="role-card"
          :class="{ on: role === item.value }"
          @click="setRole(item.value)"
        >
          <div class="role-top">
            <strong>{{ item.label }}</strong>
            <span v-if="role === item.value" class="chip create">当前</span>
          </div>
          <span>{{ item.desc }}</span>
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="row">
        <input
          v-model="code"
          class="input"
          placeholder="错误码或现象（可选），例如 0x0000011b、709、找不到共享打印机"
          @keyup.enter="loadKnowledge"
        />
        <button class="btn primary" @click="loadKnowledge">搜索</button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>共享专项检测</h3>
          <p>基于最近一次诊断；未诊断时请先运行诊断。</p>
        </div>
        <div class="actions">
          <span v-if="summary" class="chip" :class="summary.cls">{{ summary.text }}</span>
          <span v-if="assess?.timestamp" class="chip muted">诊断时间：{{ assess.timestamp }}</span>
        </div>
      </div>

      <div v-if="!assess?.ready" class="empty">
        <strong>还没有诊断数据</strong>
        <p>共享专项需要读取 Spooler、服务、网络、防火墙、注册表等证据。</p>
        <button class="btn primary" @click="goDiagnosis">
          <AppIcon name="pulse" :size="15" />
          去诊断
        </button>
      </div>

      <div v-else class="checks">
        <article
          v-for="item in assess.checks"
          :key="item.name"
          class="check card"
          :class="'v-' + item.status.toLowerCase()"
        >
          <span class="bar" />
          <div class="check-body">
            <div class="check-top">
              <strong>{{ item.name }}</strong>
              <span class="chip" :class="statusMeta[item.status]?.cls || 'muted'">
                {{ statusMeta[item.status]?.label || '未知' }} {{ item.status }}
              </span>
            </div>
            <p>{{ item.detail }}</p>
            <div v-if="item.action_id" class="check-foot">
              <span>建议动作：{{ item.action_id }}</span>
              <button class="btn ghost small" @click="goRepair">去修复</button>
            </div>
          </div>
        </article>
      </div>

      <div v-if="assess?.ready && (assess.actions || []).length" class="suggest card">
        <strong>建议动作：{{ (assess.actions || []).join('、') }}</strong>
        <button class="btn primary" @click="goRepair">前往智能修复</button>
      </div>
    </section>

    <section v-if="knowledge.length" class="card block">
      <div class="block-head">
        <div>
          <h3>匹配知识库</h3>
          <p>按错误码或现象匹配；手册条目不自动执行。</p>
        </div>
        <button class="btn ghost" @click="router.push({ name: 'knowledge' })">查看完整知识库</button>
      </div>
      <article v-for="entry in knowledge" :key="entry.code" class="kb-entry">
        <div class="kb-top">
          <strong>{{ entry.code }}</strong>
          <span class="muted">{{ entry.scene }}</span>
          <span class="chip" :class="entry.risk === 'high' ? 'fail' : entry.risk === 'medium' ? 'warn' : 'pass'">
            {{ entry.risk === 'high' ? '高风险' : entry.risk === 'medium' ? '中风险' : '低风险' }}
          </span>
        </div>
        <p>{{ entry.root_cause }}</p>
        <span class="muted">建议：{{ entry.action }}</span>
      </article>
    </section>

    <section v-if="(assess?.printers || []).length" class="card block">
      <div class="block-head">
        <div>
          <h3>修复后验证</h3>
          <p>打印测试页确认队列与驱动链路。</p>
        </div>
      </div>
      <div class="row">
        <select v-model="testPrinter" class="select">
          <option v-for="name in assess?.printers || []" :key="name" :value="name">{{ name }}</option>
        </select>
        <button class="btn primary" :disabled="!!busy" @click="askTest">
          <AppIcon name="printer" :size="15" />
          打印测试页
        </button>
        <span class="hint">会调用 Windows 测试页；请确认打印机已就绪。</span>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmTest"
      title="打印测试页"
      confirm-text="发送"
      @cancel="confirmTest = false"
      @confirm="doTest"
    >
      <p>将向「{{ testPrinter }}」发送 Windows 测试页，请确认打印机已就绪。</p>
    </AppModal>
  </div>
</template>

<style scoped>
.sw {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.banner {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--primary-soft);
  border-color: var(--primary);
  color: var(--primary);
}
.banner strong {
  display: block;
  font-size: 13px;
  color: var(--text);
}
.banner p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
}
.banner .chip {
  margin-left: auto;
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
}
.block {
  padding: 18px 20px;
}
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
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
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.roles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
}
.role-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  text-align: left;
  cursor: pointer;
}
.role-card.on {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.role-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.role-top strong {
  font-size: 13px;
  font-weight: 600;
}
.role-card > span {
  font-size: 11px;
  color: var(--text-muted);
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.input {
  flex: 1;
  min-width: 240px;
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
.select {
  height: 32px;
  min-width: 240px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.empty {
  margin-top: 16px;
  padding: 20px;
  border-radius: 8px;
  border: 1px dashed var(--border);
}
.empty strong {
  font-size: 13px;
}
.empty p {
  margin: 6px 0 12px;
  font-size: 12px;
  color: var(--text-muted);
}
.checks {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}
.check {
  display: flex;
  overflow: hidden;
}
.check .bar {
  width: 3px;
  flex: 0 0 3px;
  background: var(--text-muted);
}
.check.v-pass .bar {
  background: var(--pass);
}
.check.v-warn .bar {
  background: var(--warn);
}
.check.v-fail .bar {
  background: var(--fail);
}
.check-body {
  padding: 12px 16px;
  min-width: 0;
}
.check-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.check-top strong {
  font-size: 13px;
  font-weight: 600;
}
.check-body p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.check-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.check-foot .btn {
  margin-left: auto;
}
.suggest {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  padding: 12px 16px;
  border-color: var(--primary);
  background: var(--primary-soft);
}
.suggest strong {
  font-size: 12px;
}
.kb-entry {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--divider);
}
.kb-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.kb-top strong {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 13px;
}
.kb-entry p {
  margin: 5px 0 3px;
  font-size: 12px;
  color: var(--text-secondary);
}
.muted {
  font-size: 11px;
  color: var(--text-muted);
}
.hint {
  font-size: 11px;
  color: var(--text-muted);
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