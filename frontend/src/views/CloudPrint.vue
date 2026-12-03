<script setup lang="ts">
import { onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface Solution {
  name: string
  path: string
  rel: string
  kind: string
  ext: string
  size: number
}

interface ServerStatus {
  running: boolean
  port?: number
  jobs?: number
  last_job?: string
  last_error?: string
}

const kindMeta: Record<string, { label: string; icon: string }> = {
  installer: { label: '安装程序', icon: 'download' },
  script: { label: '脚本', icon: 'file' },
  doc: { label: '文档', icon: 'book' },
  archive: { label: '压缩包', icon: 'layers' },
  dir: { label: '目录', icon: 'folder' },
  other: { label: '文件', icon: 'file' },
}

const root = ref('')
const items = ref<Solution[]>([])
const truncated = ref(false)
const server = ref<ServerStatus>({ running: false, jobs: 0 })
const ips = ref<string[]>([])
const port = ref('17798')
const token = ref('')
const printer = ref('')
const host = ref('127.0.0.1')
const clientPort = ref('17798')
const clientToken = ref('')
const pdfPath = ref('')
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const confirm = ref<{ title: string; text: string; run: () => void } | null>(null)

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function sizeText(size: number): string {
  if (size >= 1048576) return (size / 1048576).toFixed(1) + ' MB'
  if (size >= 1024) return Math.round(size / 1024) + ' KB'
  return `${size} B`
}

async function load() {
  busy.value = '读取云打印方案'
  error.value = ''
  try {
    const res = await call<{
      ok: boolean
      root?: string
      items?: Solution[]
      truncated?: boolean
      server?: ServerStatus
      ips?: string[]
      error?: string
    }>('cloud_overview')
    root.value = res.root || ''
    items.value = res.items || []
    truncated.value = Boolean(res.truncated)
    server.value = res.server || { running: false, jobs: 0 }
    ips.value = res.ips || []
    if (!res.ok) error.value = res.error || ''
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function chooseRoot() {
  try {
    const res = await call<{ ok: boolean; root?: string; error?: string }>('cloud_choose_root')
    if (!res.ok) {
      if (res.error && res.error !== '未选择目录') error.value = res.error
      return
    }
    await load()
  } catch (err) {
    error.value = msg(err)
  }
}

async function startServer() {
  busy.value = '启动服务'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'silent_start', Number(port.value) || 17798, token.value.trim(), printer.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || '启动失败')
    toast.value = res.message || '服务已启动'
    await load()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function stopServer() {
  busy.value = '停止服务'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>('silent_stop')
    if (!res.ok) throw new Error(res.error || '停止失败')
    toast.value = res.message || '服务已停止'
    await load()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function choosePdf() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('choose_pdf')
    if (!res.ok) {
      if (res.error && res.error !== '未选择文件') error.value = res.error
      return
    }
    pdfPath.value = res.path || ''
  } catch (err) {
    error.value = msg(err)
  }
}

async function testClient() {
  busy.value = '测试连接'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'silent_test', host.value.trim(), Number(clientPort.value) || 17798,
    )
    if (!res.ok) throw new Error(res.error || '服务端不可达')
    toast.value = res.message || '服务端可达'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function askSend() {
  if (!pdfPath.value) {
    error.value = '请先选择 PDF 文件'
    return
  }
  confirm.value = {
    title: '发送静默打印',
    text: `将把 ${pdfPath.value} 发送到 ${host.value}:${clientPort.value}，由服务端本机打印。\n\n仅支持 PDF，单文件上限 50MB。`,
    run: doSend,
  }
}

async function doSend() {
  busy.value = '发送打印'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'silent_send', host.value.trim(), Number(clientPort.value) || 17798,
      pdfPath.value, clientToken.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || '发送失败')
    toast.value = res.message || '已发送到服务端'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function openSolution(item: Solution) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('cloud_open', item.path)
    if (!res.ok) throw new Error(res.error || '无法打开')
  } catch (err) {
    error.value = msg(err)
  }
}

async function launchSolution(item: Solution) {
  confirm.value = {
    title: '启动云打印方案',
    text: `将启动外部程序：\n${item.path}\n\n外部程序行为与退出码不受本工具控制。`,
    run: async () => {
      try {
        const res = await call<{ ok: boolean; error?: string }>('cloud_launch', item.path)
        if (!res.ok) throw new Error(res.error || '启动失败')
        toast.value = `已启动 ${item.name}`
      } catch (err) {
        error.value = msg(err)
      }
    },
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
  <div class="cp">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>静默打印服务仅在局域网使用，前台运行、退出程序即停止。</strong>
        <p>建议设置 token，并只在可信网络开启；外部方案启动后不受本工具控制。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <span v-if="busy" class="chip create">{{ busy }}…</span>
        <button class="btn secondary" :disabled="!!busy" @click="load">
          <AppIcon name="refresh" :size="15" />
          刷新
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>静默打印服务端</h3>
          <p>接收 PDF 并交给本机默认打印；指定打印机需要 SumatraPDF。</p>
        </div>
        <span class="chip" :class="server.running ? 'pass' : 'muted'">
          {{ server.running ? '运行中' : '未运行' }}
        </span>
      </div>
      <div class="meta">
        <span>本机 IP：{{ ips.join(' / ') || '—' }}</span>
        <span>已处理 {{ server.jobs || 0 }} 个任务</span>
        <span v-if="server.last_job">最近：{{ server.last_job }}</span>
        <span v-if="server.last_error" class="fail-text">最近错误：{{ server.last_error }}</span>
      </div>
      <div class="row">
        <label>监听端口<input v-model="port" class="input short" /></label>
        <label>访问 token<input v-model="token" class="input short" type="password" /></label>
        <label>指定打印机<input v-model="printer" class="input" /></label>
      </div>
      <div class="actions">
        <button class="btn primary" :disabled="!!busy || server.running" @click="startServer">
          启动服务
        </button>
        <button class="btn secondary" :disabled="!!busy || !server.running" @click="stopServer">
          停止服务
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>静默打印客户端</h3>
          <p>把 PDF 发送到服务端，由服务端本机打印；仅支持 PDF，单文件上限 50MB。</p>
        </div>
      </div>
      <div class="row">
        <label>服务端 IP<input v-model="host" class="input short" /></label>
        <label>端口<input v-model="clientPort" class="input tiny" /></label>
        <label>token<input v-model="clientToken" class="input short" type="password" /></label>
      </div>
      <div class="row">
        <input v-model="pdfPath" class="input" placeholder="PDF 文件路径" readonly />
        <button class="btn secondary" :disabled="!!busy" @click="choosePdf">选择 PDF</button>
      </div>
      <div class="actions">
        <button class="btn secondary" :disabled="!!busy" @click="testClient">测试连接</button>
        <button class="btn primary" :disabled="!!busy" @click="askSend">
          <AppIcon name="printer" :size="15" />
          发送打印
        </button>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>云打印方案与工具</h3>
          <p>{{ truncated ? '已截断，仅显示前 300 项' : `共 ${items.length} 项` }}；打开文档不会执行脚本。</p>
        </div>
        <button class="btn secondary" :disabled="!!busy" @click="chooseRoot">
          <AppIcon name="folder" :size="15" />
          选择目录
        </button>
      </div>
      <div class="path">{{ root || '未设置云打印方案目录' }}</div>

      <div v-if="items.length" class="list">
        <div v-for="item in items" :key="item.path" class="item">
          <span class="item-icon">
            <AppIcon :name="kindMeta[item.kind]?.icon || 'file'" :size="16" />
          </span>
          <div class="item-text">
            <strong>{{ item.name }}</strong>
            <span>{{ item.rel }}</span>
          </div>
          <span class="chip muted">{{ kindMeta[item.kind]?.label || '文件' }}</span>
          <span class="size">{{ sizeText(item.size) }}</span>
          <button
            v-if="['installer', 'script'].includes(item.kind)"
            class="btn primary small"
            :disabled="!!busy"
            @click="launchSolution(item)"
          >
            启动
          </button>
          <button class="btn ghost small" @click="openSolution(item)">打开</button>
        </div>
      </div>
      <p v-else class="hint">
        目录为空或不存在。把云打印方案放到该目录后点“刷新”，或点上方“选择目录”更换位置。
      </p>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirm"
      :title="confirm.title"
      confirm-text="确认"
      danger
      @cancel="confirm = null"
      @confirm="runConfirm"
    >
      <p class="pre">{{ confirm.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.cp {
  display: flex;
  flex-direction: column;
  gap: 16px;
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
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 12px;
}
.banner .actions {
  margin-left: auto;
  margin-top: 0;
  justify-content: flex-end;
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
.meta {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  margin-top: 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.fail-text {
  color: var(--fail);
}
.row {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.row label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 11px;
  color: var(--text-secondary);
}
.input {
  flex: 1;
  min-width: 180px;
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
.input.short {
  min-width: 120px;
  width: 120px;
}
.input.tiny {
  min-width: 80px;
  width: 80px;
}
.input:focus {
  border-color: var(--primary);
}
.path {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: 7px;
  background: var(--input);
  border: 1px solid var(--border);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
.list {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--card);
}
.item-icon {
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: var(--primary-soft);
  color: var(--primary);
}
.item-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.item-text strong {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.item-text span {
  font-size: 10px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.size {
  font-size: 10px;
  color: var(--text-muted);
  min-width: 60px;
  text-align: right;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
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