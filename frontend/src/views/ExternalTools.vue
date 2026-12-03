<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import * as api from '../api/bridge-api'
import type { RecommendedTool } from '../api/bridge-api'

interface Tool {
  id: string
  name: string
  path: string
  args?: string
  note?: string
  requires_elevation?: boolean
}

const tools = ref<Tool[]>([])
const name = ref('')
const path = ref('')
const args = ref('')
const note = ref('')
const elevate = ref(false)
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const confirm = ref<{ title: string; text: string; danger: boolean; run: () => void } | null>(null)
const recommended = ref<RecommendedTool[]>([])
const recBusy = ref('')


function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function load() {
  busy.value = '读取外部工具'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; items?: Tool[]; error?: string }>('external_tools')
    if (!res.ok) throw new Error(res.error || '读取失败')
    tools.value = res.items || []
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function loadRecommended() {
  if (previewMode.value) return
  try {
    const res = await api.externalRecommended()
    if (res.ok) recommended.value = res.items || []
  } catch {
    recommended.value = []
  }
}

function askAddRecommended(tool: RecommendedTool) {
  if (!tool.installed) {
    error.value = `本机未检测到 ${tool.name}（已扫描常见安装目录）。可先手动选择程序路径添加，或从官网获取：${tool.homepage}`
    return
  }
  confirm.value = {
    title: '添加推荐工具',
    text: `程序：${tool.name}\n路径：${tool.local_path}\n许可：${tool.license}\n\n${tool.note || ''}\n\n外部程序不经过诊断内核与动作白名单，请确认是可信程序。`,
    danger: false,
    run: () => doAddRecommended(tool),
  }
}

async function doAddRecommended(tool: RecommendedTool) {
  recBusy.value = '添加中'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; tool?: Tool; error?: string }>('external_add', {
      name: tool.name,
      path: tool.local_path,
      args: '',
      note: `${tool.purpose}（许可 ${tool.license}）`,
      elevate: tool.requires_elevation || false,
    })
    if (!res.ok) throw new Error(res.error || '添加失败')
    toast.value = `已添加 ${tool.name}`
    await load()
    await loadRecommended()
  } catch (err) {
    error.value = msg(err)
  } finally {
    recBusy.value = ''
  }
}

async function choosePath() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>(
      'choose_external_path',
    )
    if (!res.ok) {
      if (res.error && res.error !== '未选择文件') error.value = res.error
      return
    }
    path.value = res.path || ''
    if (!name.value.trim() && path.value) {
      const parts = path.value.split('\\')
      name.value = parts[parts.length - 1].replace(/\.(exe|bat|cmd|com)$/i, '')
    }
  } catch (err) {
    error.value = msg(err)
  }
}

function askAdd() {
  if (!path.value.trim()) {
    error.value = '请先选择程序路径'
    return
  }
  confirm.value = {
    title: '登记外部程序',
    text: `程序：${path.value}\n` +
      `参数：${args.value.trim() || '（无）'}\n` +
      `提权启动：${elevate.value ? '是（每次触发 UAC）' : '否'}\n\n` +
      '外部程序不经过诊断内核与动作白名单，请只登记可信程序。',
    danger: Boolean(elevate.value),
    run: doAdd,
  }
}

async function doAdd() {
  busy.value = '登记外部程序'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; tool?: Tool; error?: string }>('external_add', {
      name: name.value.trim(),
      path: path.value.trim(),
      args: args.value.trim(),
      note: note.value.trim(),
      elevate: elevate.value,
    })
    if (!res.ok) throw new Error(res.error || '登记失败')
    toast.value = `已登记 ${res.tool?.name || name.value}`
    resetForm()
    await load()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function resetForm() {
  name.value = ''
  path.value = ''
  args.value = ''
  note.value = ''
  elevate.value = false
}

function askLaunch(tool: Tool) {
  confirm.value = {
    title: '启动外部程序',
    text: `程序：${tool.name}\n路径：${tool.path}\n` +
      `参数：${tool.args || '（无）'}\n` +
      (tool.requires_elevation ? '\n该程序将以管理员权限启动，会弹出 UAC。' : ''),
    danger: Boolean(tool.requires_elevation),
    run: () => doLaunch(tool),
  }
}

async function doLaunch(tool: Tool) {
  busy.value = '启动外部程序'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'external_launch', tool.id,
    )
    if (!res.ok) throw new Error(res.error || '启动失败')
    toast.value = res.message || `已启动 ${tool.name}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function askRemove(tool: Tool) {
  confirm.value = {
    title: '移除外部程序',
    text: `仅从登记列表移除「${tool.name}」，不会删除磁盘上的程序文件。`,
    danger: false,
    run: () => doRemove(tool),
  }
}

async function doRemove(tool: Tool) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('external_remove', tool.id)
    if (!res.ok) throw new Error(res.error || '移除失败')
    toast.value = `已移除 ${tool.name}`
    await load()
  } catch (err) {
    error.value = msg(err)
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
  await loadRecommended()
})
</script>

<template>
  <div class="ext">
    <section class="boundary card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>外部程序不经过诊断内核与修复白名单，行为与退出码由外部程序自行决定。</strong>
        <p>请只登记可信程序；提权启动会每次弹出 UAC，需要你逐次确认。这里不会自动执行任何程序。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <span v-if="busy" class="chip create">{{ busy }}…</span>
    </section>

    <section v-if="!previewMode && recommended.length" class="card block">
      <div class="block-head">
        <div>
          <h3>推荐配套工具</h3>
          <p>以下为对照全网开源候选后建议配合使用的外部程序；本项目只登记本机已存在的程序，不内置下载。本机已检测到的可一键添加。</p>
        </div>
      </div>
      <div class="rec-list">
        <article v-for="t in recommended" :key="t.key" class="rec card" :class="{ has: t.installed }">
          <span class="rec-icon"><AppIcon name="external" :size="16" /></span>
          <div class="rec-text">
            <strong>{{ t.name }}</strong>
            <span class="rec-purp">{{ t.purpose }}</span>
            <span class="meta">许可：{{ t.license }}<template v-if="t.note"> · {{ t.note }}</template></span>
          </div>
          <span v-if="t.installed" class="chip pass">本机已检测到</span>
          <span v-else class="chip muted">本机未检测到</span>
          <div class="tool-actions">
            <a :href="t.homepage" target="_blank" rel="noreferrer" class="btn ghost small">官网</a>
            <button class="btn primary small" :disabled="!t.installed || !!recBusy" @click="askAddRecommended(t)">
              {{ t.installed ? '添加' : '未安装' }}
            </button>
          </div>
        </article>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>已登记程序</h3>
          <p>{{ tools.length ? `共 ${tools.length} 个` : '还没有登记外部程序' }}；启动前会再次确认路径。</p>
        </div>
        <button class="btn secondary" :disabled="!!busy" @click="load">
          <AppIcon name="refresh" :size="15" />
          刷新
        </button>
      </div>

      <div v-if="tools.length" class="list">
        <article v-for="tool in tools" :key="tool.id" class="tool card">
          <span class="tool-icon"><AppIcon name="disc" :size="16" /></span>
          <div class="tool-text">
            <strong>{{ tool.name }}</strong>
            <code>{{ tool.path }}</code>
            <span v-if="tool.args" class="meta">参数：{{ tool.args }}</span>
            <span v-if="tool.note" class="meta">{{ tool.note }}</span>
          </div>
          <span v-if="tool.requires_elevation" class="chip warn">需要管理员</span>
          <div class="tool-actions">
            <button class="btn primary small" :disabled="!!busy" @click="askLaunch(tool)">启动</button>
            <button class="btn ghost small" @click="askRemove(tool)">移除</button>
          </div>
        </article>
      </div>
      <p v-else class="hint">
        在下方填写程序路径并保存，即可从本页一键启动。
      </p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>登记新程序</h3>
          <p>支持 exe / bat / cmd / com；参数按空格拆分，可用双引号包裹。</p>
        </div>
      </div>

      <div class="form">
        <label>显示名称<input v-model="name" class="input" placeholder="留空则使用文件名" /></label>
        <label class="wide">
          程序路径
          <div class="path-row">
            <input v-model="path" class="input" placeholder="选择 exe / bat / cmd / com" readonly />
            <button class="btn secondary" :disabled="!!busy" @click="choosePath">选择</button>
          </div>
        </label>
        <label>启动参数<input v-model="args" class="input" placeholder='可选，例如 /silent "C:\\Temp\\a b.txt"' /></label>
        <label>备注<input v-model="note" class="input" placeholder="可选，例如 仅限现场工程师使用" /></label>
      </div>

      <div class="form-foot">
        <label class="check">
          <input v-model="elevate" type="checkbox" />
          <span>需要管理员权限启动（触发 UAC）</span>
        </label>
        <div class="form-actions">
          <button class="btn primary" :disabled="!!busy" @click="askAdd">
            <AppIcon name="check" :size="15" />
            添加程序
          </button>
          <button class="btn ghost" @click="resetForm">清空</button>
        </div>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirm"
      :title="confirm.title"
      :confirm-text="confirm.danger ? '确认执行' : '确认'"
      :danger="confirm.danger"
      @cancel="confirm = null"
      @confirm="runConfirm"
    >
      <p class="pre">{{ confirm.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.ext {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.boundary {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 16px 18px;
  background: var(--warn-soft);
  border-color: var(--warn);
  color: var(--warn);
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
}
.boundary .chip {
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
  gap: 14px;
}
.block h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}
.block-head p {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}
.tool {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
}
.tool-icon {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--primary-soft);
  color: var(--primary);
}
.tool-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.tool-text strong {
  font-size: 12px;
  font-weight: 600;
}
.tool-text code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
  word-break: break-all;
}
.meta {
  font-size: 10px;
  color: var(--text-muted);
}
.tool-actions {
  display: flex;
  gap: 4px;
}
.rec-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}
.rec {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
}
.rec.has {
  border-color: var(--primary);
}
.rec-icon {
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--primary-soft);
  color: var(--primary);
}
.rec-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.rec-text strong {
  font-size: 12px;
  font-weight: 600;
}
.rec-purp {
  font-size: 11px;
  color: var(--text-secondary);
}
.form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 18px;
  margin-top: 14px;
}
.form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11px;
  color: var(--text-secondary);
}
.form label.wide {
  grid-column: span 2;
}
.input {
  width: 100%;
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
.path-row {
  display: flex;
  gap: 8px;
}
.path-row .input {
  flex: 1;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
}
.form-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 14px;
  flex-wrap: wrap;
}
.check {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-secondary);
}
.check input {
  accent-color: var(--primary);
}
.form-actions {
  display: flex;
  gap: 8px;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.btn.small {
  height: 27px;
  padding: 0 11px;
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
.pre {
  white-space: pre-wrap;
}
</style>
