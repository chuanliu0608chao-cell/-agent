<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'
import { store } from '../store'

interface ActionInfo {
  id: string
  name: string
  risk: string
  description: string
  reversible: boolean
  requires_elevation: boolean
  security_impact: string
  verify_hint: string
}

interface Group {
  key: string
  title: string

  note: string
  items: ActionInfo[]
}

interface ActionResult {
  state: string
  title: string
  detail: string
  snapshot_id?: string
}

const router = useRouter()
const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()

const groups = ref<Group[]>([])
const results = ref<Record<string, ActionResult>>({})
const confirmOpen = ref(false)
const pending = ref<ActionInfo | null>(null)
const planItems = ref<{ id: string; name: string; risk: string }[]>([])
const fallbackInfo = ref<(api.ElevationFailureFields & { action?: string }) | null>(null)

const riskMeta: Record<string, { label: string; cls: string }> = {
  low: { label: '低风险', cls: 'pass' },
  medium: { label: '中风险', cls: 'warn' },
  high: { label: '高风险', cls: 'fail' },
}

const hasDiagnosis = computed(() => Boolean(store.diagnosis))
const allActions = computed(() => groups.value.flatMap((g) => g.items))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function findAction(id: string): ActionInfo | undefined {
  return allActions.value.find((a) => a.id === id)
}

async function boot() {
  if (!await ensure()) return
  await run('读取修复动作', async () => {
    const res = await api.getActions()
    if (!res.ok) throw new Error(res.error || '读取失败')
    groups.value = (res.groups || []) as unknown as Group[]
  })
}

async function buildPlan() {
  if (!store.diagnosis) return
  error.value = ''
  toast.value = ''
  try {
    const res = await api.planAutoFix(store.diagnosis.layers)
    if (!res.ok) throw new Error(res.error || '生成计划失败')
    planItems.value = res.items || []
    toast.value = planItems.value.length
      ? `已生成 ${planItems.value.length} 个低风险动作，逐条确认后执行`
      : '当前诊断结果没有匹配到可自动修复的低风险项'
  } catch (err) {
    error.value = msg(err)
  }
}

function askRun(action: ActionInfo) {
  if (busy.value) return
  pending.value = action
  confirmOpen.value = true
}

async function copyCommand(text: string) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    toast.value = '命令已复制，请在管理员 PowerShell 中执行'
  } catch {
    error.value = '复制失败，请手动选择命令文本'
  }
}

async function doRun() {
  const action = pending.value
  confirmOpen.value = false
  if (!action) return
  const res = await run(action.name, async () => {
    const r = await api.runAction(action.id)
    results.value = {
      ...results.value,
      [action.id]: {
        state: r.state,
        title: r.title,
        detail: r.detail,
        snapshot_id: r.snapshot_id || undefined,
      },
    }
    return r
  })
  if (res) {
    if (res.state === 'pass') {
      toast.value = `${action.name}：${res.title}`
      fallbackInfo.value = null
    } else if (res.state === 'fail') {
      error.value = `${action.name}：${res.title}${res.detail ? ' · ' + res.detail : ''}`
      fallbackInfo.value = {
        action: action.name,
        reason_code: res.reason_code,
        reason_label: res.reason_label,
        fallback: res.fallback,
        manual_command: res.manual_command,
      }
    } else {
      toast.value = `${action.name}：${res.title}`
      fallbackInfo.value = null
    }
  }
  pending.value = null
}


onMounted(boot)
</script>

<template>
  <div class="rep">
    <section class="boundary card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>修复动作只能来自内核白名单（当前 {{ allActions.length }} 个条目），界面不能添加、拼装或执行任意命令。</strong>
        <p>AI 只产出文字建议，没有执行权限；每次真实执行都会触发 UAC，medium/high 风险动作执行前由 Helper 自动创建快照。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <button class="btn ghost small" @click="router.push({ name: 'snapshots' })">
        <AppIcon name="layers" :size="14" />
        快照管理
      </button>
      <button class="btn ghost small" @click="router.push({ name: 'evidence' })">
        <AppIcon name="file" :size="14" />
        查看证据
      </button>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>一键修复</h3>
          <p>只挑低风险动作；先出计划，逐条确认后才执行。</p>
        </div>
        <button v-if="hasDiagnosis" class="btn secondary" @click="buildPlan">
          <AppIcon name="pulse" :size="15" />
          根据诊断生成计划
        </button>
      </div>

      <div v-if="!hasDiagnosis" class="hint">
        <span>需要先诊断，才能根据分层结果生成修复计划。</span>
        <button class="btn ghost" @click="router.push({ name: 'diagnosis' })">去诊断</button>
      </div>

      <div v-else-if="planItems.length" class="plan">
        <p>建议执行 {{ planItems.length }} 个低风险动作：</p>
        <div v-for="item in planItems" :key="item.id" class="plan-row">
          <span class="dot" />
          <strong>{{ item.name }}</strong>
          <code>{{ item.id }}</code>
          <button
            class="btn secondary small"
            :disabled="!!busy"
            @click="askRun(findAction(item.id)!)"
          >
            执行
          </button>
        </div>
      </div>
      <p v-else class="hint">点右上角“根据诊断生成计划”。</p>
    </section>

    <section v-for="group in groups" :key="group.key" class="group">
      <div class="group-head">
        <strong :class="'risk-' + group.key">{{ group.title }}</strong>
        <span>{{ group.items.length }} 个动作 · {{ group.note }}</span>
      </div>

      <article
        v-for="action in group.items"
        :key="action.id"
        class="action card"
        :class="'risk-' + action.risk"
      >
        <span class="bar" />
        <div class="action-body">
          <div class="action-top">
            <strong>{{ action.name }}</strong>
            <code>{{ action.id }}</code>
            <span class="spacer" />
            <span v-if="!action.reversible" class="chip fail">不可逆</span>
            <span class="chip" :class="riskMeta[action.risk]?.cls || 'muted'">
              {{ riskMeta[action.risk]?.label || action.risk }}
            </span>
          </div>

          <p class="desc">{{ action.description }}</p>

          <div class="meta">
            <span>可逆性：{{ action.reversible ? '可回滚' : '不可逆' }}</span>
            <span>管理员权限：{{ action.requires_elevation ? '需要' : '不需要' }}</span>
            <span>验证项：{{ action.verify_hint || '无' }}</span>
            <span>执行通道：{{ action.requires_elevation ? 'Helper + UAC' : '进程内执行' }}</span>
          </div>

          <p v-if="action.security_impact" class="warn-box">安全影响：{{ action.security_impact }}</p>
          <p v-if="!action.reversible" class="warn-box irreversible">
            不可逆：执行后无法通过快照还原该变更，请先确认影响范围。
          </p>

          <div class="action-foot">
            <span>{{ action.risk === 'low' ? '执行前快照：该动作为低风险，Helper 不会自动建快照' : '执行前快照：由 Helper 自动创建（medium/high 风险）' }}</span>
            <button
              class="btn"
              :class="action.risk === 'high' ? 'danger' : action.reversible ? 'secondary' : 'caution'"
              :disabled="!!busy"
              @click="askRun(action)"
            >
              {{ action.risk === 'high' ? '高风险执行' : action.reversible ? '执行' : '执行（不可逆）' }}
            </button>
          </div>

          <div v-if="results[action.id]" class="result" :class="'state-' + results[action.id].state">
            <div class="result-head">
              <strong>{{ results[action.id].title }}</strong>
              <code v-if="results[action.id].snapshot_id">{{ results[action.id].snapshot_id }}</code>
            </div>
            <p v-if="results[action.id].detail">{{ results[action.id].detail }}</p>
          </div>
        </div>
      </article>
    </section>

    <p v-if="busy" class="notice info">正在执行「{{ busy }}」，等待 Helper 与 UAC 返回…</p>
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
        <button class="btn ghost small" @click="copyCommand(fallbackInfo?.manual_command || '')">
          复制命令
        </button>
      </div>
    </div>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmOpen && pending"
      title="确认执行修复动作"
      :confirm-text="pending.risk === 'high' ? '高风险执行' : '确认执行'"
      :danger="pending.risk === 'high' || !pending.reversible"
      @cancel="confirmOpen = false"
      @confirm="doRun"
    >
      <p><strong>{{ pending.name }}</strong> <code>{{ pending.id }}</code></p>
      <p>风险：{{ riskMeta[pending.risk]?.label }}；可逆性：{{ pending.reversible ? '可回滚' : '不可逆' }}；权限：{{ pending.requires_elevation ? '需要管理员（将弹出 UAC）' : '当前用户权限' }}</p>
      <p>{{ pending.description }}</p>
      <p v-if="pending.security_impact" class="danger-text">安全影响：{{ pending.security_impact }}</p>
      <p v-if="!pending.reversible" class="danger-text">该动作不可逆，快照无法还原此变更。</p>
      <p>确认执行？</p>
    </AppModal>
  </div>
</template>

<style scoped>
.rep {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.boundary {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
}
.boundary strong {
  display: block;
  font-size: 13px;
  color: var(--text);
}
.boundary p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.boundary .chip {
  margin-left: auto;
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
.hint {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  display: flex;
  align-items: center;
  gap: 10px;
}
.plan {
  margin-top: 14px;
}
.plan p {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--text-secondary);
}
.plan-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-top: 1px solid var(--divider);
  font-size: 12px;
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--primary);
}
.plan-row code,
.action code {
  color: var(--text-muted);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
}
.plan-row .btn {
  margin-left: auto;
}
.btn.small {
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
}
.btn.caution {
  background: var(--warn-soft);
  border: 1px solid var(--warn);
  color: var(--warn);
}
.btn.danger {
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  color: var(--fail);
}
.group {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.group-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 4px;
}
.group-head strong {
  font-size: 14px;
}
.group-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.risk-low {
  color: var(--pass);
}
.risk-medium {
  color: var(--warn);
}
.risk-high {
  color: var(--fail);
}
.action {
  display: flex;
  overflow: hidden;
}
.action .bar {
  width: 3px;
  flex: 0 0 3px;
  background: var(--pass);
}
.action.risk-medium .bar {
  background: var(--warn);
}
.action.risk-high .bar {
  background: var(--fail);
}
.action-body {
  flex: 1;
  min-width: 0;
  padding: 16px 18px;
}
.action-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.action-top strong {
  font-size: 14px;
  font-weight: 600;
}
.spacer {
  flex: 1;
}
.desc {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.warn-box {
  margin: 10px 0 0;
  padding: 7px 10px;
  border-radius: 6px;
  background: var(--fail-soft);
  color: var(--fail);
  font-size: 11px;
  line-height: 1.5;
}
.warn-box.irreversible {
  background: var(--warn-soft);
  color: var(--warn);
}
.action-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
.action-foot span {
  font-size: 11px;
  color: var(--text-muted);
}
.action-foot .btn {
  margin-left: auto;
}
.result {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--warn-soft);
  color: var(--warn);
}
.result.state-pass {
  background: var(--pass-soft);
  color: var(--pass);
}
.result.state-fail {
  background: var(--fail-soft);
  color: var(--fail);
}
.result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
}
.result p {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--text-secondary);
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
.notice.info {
  background: var(--primary-soft);
  color: var(--primary);
}
.danger-text {
  color: var(--fail);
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
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.fallback code {
  flex: 1;
  min-width: 0;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
</style>