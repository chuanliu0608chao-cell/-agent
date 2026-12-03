<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface Snapshot {
  snapshot_id: string
  created_at: string
  reason?: string
  services_state?: Record<string, string>
  net_profile?: any
}

interface Caps {
  included: string[]
  excluded: string[]
  dir: string
}

const snaps = ref<Snapshot[]>([])
const caps = ref<Caps>({ included: [], excluded: [], dir: '' })
const selected = ref('')
const reason = ref('手动创建')
const loading = ref(false)
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const confirm = ref<{ title: string; text: string; run: () => void } | null>(null)

const current = computed(() =>
  snaps.value.find((item) => item.snapshot_id === selected.value) || null,
)
const services = computed(() => Object.entries(current.value?.services_state || {}).slice(0, 9))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function created(item: Snapshot): string {
  return String(item.created_at || '').replace('T', ' ').slice(0, 19)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const capsRes = await call<{
      ok: boolean
      included?: string[]
      excluded?: string[]
      dir?: string
      error?: string
    }>('snapshot_capabilities')
    if (capsRes.ok) {
      caps.value = {
        included: capsRes.included || [],
        excluded: capsRes.excluded || [],
        dir: capsRes.dir || '',
      }
    }
    const list = await call<{ ok: boolean; items?: Snapshot[]; error?: string }>(
      'list_snapshots',
    )
    if (!list.ok) throw new Error(list.error || '读取快照失败')
    snaps.value = list.items || []
    if (selected.value && !snaps.value.some((s) => s.snapshot_id === selected.value)) {
      selected.value = ''
    }
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

function askCreate() {
  confirm.value = {
    title: '创建快照',
    text: '将保存：5 个注册表分支、9 个服务的启动类型与运行状态、网络配置类别。\n\n' +
      '不包含：打印作业、已安装驱动、打印机对象、端口、防火墙启用状态。',
    run: doCreate,
  }
}

async function doCreate() {
  busy.value = '创建快照'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; snapshot_id?: string; error?: string }>(
      'create_snapshot', reason.value.trim() || '手动创建',
    )
    if (!res.ok) throw new Error(res.error || '创建失败')
    toast.value = `已创建 ${res.snapshot_id}`
    await load()
    if (res.snapshot_id) selected.value = res.snapshot_id
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function askRestore() {
  if (!selected.value) {
    error.value = '请先选择一个快照'
    return
  }
  confirm.value = {
    title: '还原快照',
    text: `将把 ${selected.value} 记录的注册表分支、服务启动类型与网络配置类别写回本机。\n\n` +
      '不会恢复打印作业、驱动、打印机对象、端口或防火墙启用状态。还原前建议先确认当前状态。',
    run: doRestore,
  }
}

async function doRestore() {
  busy.value = '还原快照'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'restore_snapshot', selected.value,
    )
    if (!res.ok) throw new Error(res.error || res.message || '还原失败')
    toast.value = res.message || '快照已还原'
    await load()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function runConfirm() {
  const action = confirm.value
  confirm.value = null
  action?.run()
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
  <div class="snap">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>快照只覆盖注册表分支、服务状态与网络配置类别。</strong>
        <p>不能还原已删除的打印作业、驱动、打印机对象或端口；界面不会宣称可恢复全部系统状态。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn secondary" :disabled="loading" @click="load">
          <AppIcon name="refresh" :size="15" />
          刷新
        </button>
        <button class="btn primary" :disabled="!!busy" @click="askCreate">
          <AppIcon name="layers" :size="15" />
          创建快照
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="caps">
        <div class="cap-pass">
          <strong>会被保存并还原</strong>
          <span v-for="item in caps.included" :key="item">· {{ item }}</span>
        </div>
        <div class="cap-warn">
          <strong>不会被快照覆盖</strong>
          <span v-for="item in caps.excluded" :key="item">· {{ item }}</span>
        </div>
      </div>
      <p class="dir">存储位置：{{ caps.dir }}</p>
    </section>

    <section class="card block">
      <div class="head">
        <div>
          <h3>快照列表</h3>
          <p>{{ snaps.length ? `共 ${snaps.length} 个` : '暂无快照' }}；中/高风险修复动作会由 Helper 自动创建快照。</p>
        </div>
        <div class="create-row">
          <input v-model="reason" class="input" placeholder="创建原因（可选）" />
          <button class="btn danger" :disabled="!selected || !!busy" @click="askRestore">
            还原所选
          </button>
        </div>
      </div>

      <div v-if="snaps.length" class="list">
        <button
          v-for="item in snaps"
          :key="item.snapshot_id"
          class="snap-row"
          :class="{ on: selected === item.snapshot_id }"
          @click="selected = item.snapshot_id"
        >
          <div class="snap-top">
            <strong>{{ item.snapshot_id }}</strong>
            <code>{{ created(item) }}</code>
            <span v-if="selected === item.snapshot_id" class="chip create">已选中</span>
          </div>
          <span class="snap-reason">{{ item.reason || '（未记录原因）' }}</span>
          <span class="snap-meta">
            服务状态 {{ Object.keys(item.services_state || {}).length }} 个 ·
            网络配置 {{ item.net_profile ? '已记录' : '无' }}
          </span>
        </button>
      </div>
      <p v-else class="hint">
        还没有快照。中/高风险修复动作会由 Helper 自动创建快照；也可以在上方手动创建还原点。
      </p>

      <div v-if="current && services.length" class="services">
        <strong>服务状态记录</strong>
        <div class="svc-grid">
          <div v-for="[name, state] in services" :key="name" class="svc-row">
            <code>{{ name }}</code>
            <span>{{ state }}</span>
          </div>
        </div>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirm"
      :title="confirm.title"
      confirm-text="确认执行"
      danger
      @cancel="confirm = null"
      @confirm="runConfirm"
    >
      <p class="pre">{{ confirm.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.snap {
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
.block {
  padding: 16px 20px;
}
.caps {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.cap-pass,
.cap-warn {
  padding: 12px 14px;
  border-radius: 8px;
  font-size: 11px;
  line-height: 1.7;
}
.cap-pass {
  background: var(--pass-soft);
  border: 1px solid var(--pass);
  color: var(--text-secondary);
}
.cap-warn {
  background: var(--warn-soft);
  border: 1px solid var(--warn);
  color: var(--text-secondary);
}
.cap-pass strong,
.cap-warn strong {
  display: block;
  margin-bottom: 4px;
}
.cap-pass strong {
  color: var(--pass);
}
.cap-warn strong {
  color: var(--warn);
}
.cap-pass span,
.cap-warn span {
  display: block;
}
.dir {
  margin: 10px 0 0;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
  word-break: break-all;
}
.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.head p {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.create-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.input {
  width: 200px;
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
.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}
.snap-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--card);
  text-align: left;
  cursor: pointer;
}
.snap-row:hover {
  background: var(--card-hover);
}
.snap-row.on {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.snap-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.snap-top strong {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 13px;
}
.snap-top code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
}
.chip.create {
  margin-left: auto;
  background: var(--primary-soft);
  color: var(--primary);
}
.snap-reason {
  font-size: 12px;
  color: var(--text-secondary);
}
.snap-meta {
  font-size: 10px;
  color: var(--text-muted);
}
.services {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--divider);
}
.services > strong {
  font-size: 12px;
}
.svc-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 14px;
  margin-top: 8px;
}
.svc-row {
  display: flex;
  gap: 8px;
  font-size: 11px;
  color: var(--text-muted);
}
.svc-row code {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-secondary);
  min-width: 120px;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.btn.danger {
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  color: var(--fail);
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
.pre {
  white-space: pre-wrap;
}
</style>