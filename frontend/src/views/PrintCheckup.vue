<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface CheckItem {
  name: string
  status: string
  detail: string
  action_id?: string
}

interface CheckupResult {
  local: CheckItem[]
  deps: CheckItem[]
  drivers: CheckItem[]
  extra: Record<string, unknown>
}

const router = useRouter()
const result = ref<CheckupResult | null>(null)
const timestamp = ref('')
const busy = ref(false)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const testPrinter = ref('')
const testSending = ref(false)
const recommendations = ref<any[]>([])

const LOG_NAMES = new Set(['共享权限', '系统事件日志', '打印操作日志'])

const logs = computed(() =>
  (result.value?.deps || []).filter((item) => LOG_NAMES.has(item.name)),
)
const deps = computed(() =>
  (result.value?.deps || []).filter((item) => !LOG_NAMES.has(item.name)),
)
const actions = computed(() => {
  const all = [
    ...(result.value?.local || []),
    ...(result.value?.deps || []),
  ]
  return [...new Set(all.map((i) => i.action_id).filter(Boolean))]
})
const counts = computed(() => {
  const all = [
    ...(result.value?.local || []),
    ...(result.value?.deps || []),
    ...(result.value?.drivers || []),
  ]
  const c = { PASS: 0, WARN: 0, FAIL: 0, UNKNOWN: 0 }
  for (const item of all) {
    if (item.status in c) c[item.status as keyof typeof c] += 1
  }
  return c
})

const statusMeta: Record<string, { label: string; cls: string }> = {
  PASS: { label: '正常', cls: 'pass' },
  WARN: { label: '需关注', cls: 'warn' },
  FAIL: { label: '异常', cls: 'fail' },
  UNKNOWN: { label: '未知', cls: 'muted' },
}

const printers = computed(() => {
  const extra = result.value?.extra as Record<string, any> | undefined
  const list = extra?.printers
  return Array.isArray(list) ? list.map((p: any) => p?.name || p?.Name).filter(Boolean) : []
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
}

async function runCheckup() {
  if (busy.value) return
  if (previewMode.value) {
    error.value = '浏览器预览模式没有后端，请在应用窗口中运行。'
    return
  }
  busy.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{
      ok: boolean
      result?: CheckupResult
      timestamp?: string
      error?: string
    }>('run_checkup')
    if (!res.ok || !res.result) throw new Error(res.error || '体检失败')
    result.value = res.result
    timestamp.value = res.timestamp || ''
    const names = (res.result.extra as any)?.printers
    if (Array.isArray(names) && names.length) {
      testPrinter.value = testPrinter.value || names[0]?.name || names[0]?.Name || ''
    }
    toast.value = '体检完成'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = false
  }
}

function goDiagnosis() {
  router.push({ name: 'diagnosis' })
}

function goRepair() {
  router.push({ name: 'repair' })
}

function goDriverLibrary() {
  router.push({ name: 'driver_library' })
}

function goToolbox() {
  router.push({ name: 'toolbox' })
}

function goShare() {
  router.push({ name: 'share_wizard' })
}

function goPrintOps() {
  router.push({ name: 'print_ops' })
}

async function sendTestPage() {
  if (!testPrinter.value) {
    error.value = '请选择打印机'
    return
  }
  testSending.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'print_test_page', testPrinter.value,
    )
    if (!res.ok) throw new Error(res.error || res.message || '发送失败')
    toast.value = '测试页已发送'
  } catch (err) {
    error.value = msg(err)
  } finally {
    testSending.value = false
  }
}

async function loadRecommendations() {
  try {
    const res = await call<{ ok: boolean; items?: any[]; reason?: string; error?: string }>(
      'recommend_drivers',
    )
    if (!res.ok) throw new Error(res.error || '推荐失败')
    recommendations.value = res.items || []
    if (!recommendations.value.length && res.reason) toast.value = res.reason
  } catch (err) {
    error.value = msg(err)
  }
}

async function openDriverItem(item: any) {
  try {
    await call('open_driver', item.path || item.rel || item.name || '', false)
  } catch (err) {
    error.value = msg(err)
  }
}

async function installDriverItem(item: any) {
  try {
    const res = await call<{ ok: boolean; error?: string }>(
      'install_driver', item.path || item.rel || item.name || '',
    )
    if (!res.ok) throw new Error(res.error || '安装失败')
    toast.value = '已启动安装'
  } catch (err) {
    error.value = msg(err)
  }
}

onMounted(boot)
</script>

<template>
  <div class="cu">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>体检只读，不自动修改服务、注册表或驱动。</strong>
        <p>修复动作请到「智能修复」或「驱动库」逐项确认。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <span v-if="busy" class="chip create">正在补充采集…</span>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>一键打印体检</h3>
          <p v-if="timestamp">最近诊断：{{ timestamp }}</p>
          <p v-else>需要最近一次诊断证据；未诊断时请先去诊断。</p>
        </div>
        <div class="actions">
          <button class="btn primary" :disabled="busy" @click="runCheckup">
            <AppIcon name="pulse" :size="15" />
            {{ busy ? '体检中…' : '一键体检' }}
          </button>
          <button class="btn secondary" @click="goDriverLibrary">
            <AppIcon name="disc" :size="15" />
            打开驱动库
          </button>
        </div>
      </div>
      <div class="links">
        <span>相关专项：</span>
        <button class="btn ghost small" @click="goShare">共享专项</button>
        <button class="btn ghost small" @click="goToolbox">打印工具</button>
        <button class="btn ghost small" @click="goPrintOps">打印运维</button>
        <button class="btn ghost small" @click="goDiagnosis">返回诊断</button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>打印测试页</h3>
          <p>向本机已安装打印机发送 Windows 测试页；用于修复后验证链路是否恢复。</p>
        </div>
        <div class="actions">
          <select v-model="testPrinter" class="select">
            <option value="">选择打印机</option>
            <option v-for="name in printers" :key="name" :value="name">{{ name }}</option>
          </select>
          <button class="btn primary" :disabled="testSending || !testPrinter" @click="sendTestPage">
            {{ testSending ? '发送中…' : '发送测试页' }}
          </button>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>驱动推荐</h3>
          <p>基于最近一次诊断的打印机型号与驱动库扫描结果，按确定性匹配排序。</p>
        </div>
        <button class="btn secondary" @click="loadRecommendations">
          <AppIcon name="disc" :size="15" />
          匹配驱动
        </button>
      </div>
      <div v-if="recommendations.length" class="rec-list">
        <div v-for="(rec, idx) in recommendations.slice(0, 10)" :key="idx" class="rec-row">
          <div class="rec-main">
            <strong>{{ rec.item?.name || rec.item?.rel || '驱动文件' }}</strong>
            <span class="chip" :class="rec.level === 'exact' ? 'pass' : rec.level === 'fuzzy' ? 'warn' : 'muted'">
              {{ rec.level }}
            </span>
            <p>{{ rec.reason }}</p>
          </div>
          <div class="rec-actions">
            <button class="btn ghost small" @click="openDriverItem(rec.item)">打开</button>
            <button
              v-if="rec.item?.kind === 'installer'"
              class="btn primary small"
              @click="installDriverItem(rec.item)"
            >
              安装
            </button>
          </div>
        </div>
      </div>
      <p v-else class="hint">需要先体检或诊断；驱动库未扫描时请先到驱动库选择目录并扫描。</p>
    </section>

    <section v-if="busy" class="card block progress">
      <span class="spinner" />
      <div>
        <strong>正在补充采集</strong>
        <p>默认打印机、脱机设备、PnP 问题、驱动签名、服务与监听端口、转换器兼容性。</p>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>

    <section v-if="result" class="summary card">
      <span>PASS {{ counts.PASS }}</span>
      <span>WARN {{ counts.WARN }}</span>
      <span>FAIL {{ counts.FAIL }}</span>
      <span v-if="counts.UNKNOWN">UNKNOWN {{ counts.UNKNOWN }}</span>
      <button v-if="actions.length" class="btn ghost small" @click="goRepair">
        建议动作：{{ actions.length }} 项 · 去修复
      </button>
    </section>

    <template v-if="result">
      <div class="section-head">
        <h3>本地打印</h3>
        <span>Spooler、队列、默认打印机、脱机、端口、驱动</span>
      </div>
      <article
        v-for="item in result.local"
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

      <template v-if="logs.length">
        <div class="section-head">
          <h3>权限与日志</h3>
          <span>共享 ACL、System 事件、打印操作日志</span>
        </div>
        <article
          v-for="item in logs"
          :key="'log-' + item.name"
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
          </div>
        </article>
      </template>

      <div class="section-head">
        <h3>服务与网络</h3>
        <span>服务、端口、防火墙、发现、RPC、驱动签名、Office 转换器</span>
      </div>
      <article
        v-for="item in deps"
        :key="'dep-' + item.name"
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

      <div class="section-head">
        <h3>驱动闭环</h3>
        <span>问题设备、驱动签名、架构一致性</span>
      </div>
      <article
        v-for="item in result.drivers"
        :key="'drv-' + item.name"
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
    </template>

    <section v-else-if="!busy && !error" class="card empty">
      <p>尚未体检</p>
      <span>点击上方「一键体检」，补充采集默认打印机、脱机、问题设备、驱动签名、服务与端口、转换器兼容性。</span>
      <button class="btn primary" @click="goDiagnosis">去诊断</button>
    </section>

    <p v-if="toast" class="notice pass">{{ toast }}</p>
  </div>
</template>

<style scoped>
.cu {
  display: flex;
  flex-direction: column;
  gap: 10px;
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
  gap: 8px;
}
.links {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 12px;
  font-size: 11px;
  color: var(--text-muted);
}
.progress {
  display: flex;
  align-items: center;
  gap: 14px;
}
.spinner {
  width: 20px;
  height: 20px;
  flex: 0 0 20px;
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
.progress p {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.summary {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 12px 18px;
  font-size: 12px;
  color: var(--text-secondary);
}
.summary .btn {
  margin-left: auto;
}
.section-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 8px;
}
.section-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.section-head span {
  font-size: 11px;
  color: var(--text-muted);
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
  flex: 1;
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
.empty {
  padding: 34px 24px;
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
.select {
  height: 32px;
  min-width: 200px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.rec-list {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.rec-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.rec-main {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.rec-main strong {
  font-size: 12px;
}
.rec-main p {
  width: 100%;
  margin: 0;
  font-size: 11px;
  color: var(--text-muted);
}
.rec-actions {
  display: flex;
  gap: 6px;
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