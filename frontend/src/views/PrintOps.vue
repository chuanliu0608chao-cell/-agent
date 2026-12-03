<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import * as api from '../api/bridge-api'

interface BackupItem {
  path: string
  name: string
  size: number
  mtime: string
}

interface PlanItem {
  kind: string
  name: string
  action: string
  reason: string
  key: string
}

interface PlanSummary {
  create: number
  skip: number
  conflict: number
  warn: number
  total: number
  executable: number
}

interface Plan {
  ok: boolean
  items: PlanItem[]
  summary: PlanSummary
  error?: string
  path?: string
}

const backups = ref<BackupItem[]>([])
const selectedPath = ref('')
const plan = ref<Plan | null>(null)
const chosen = ref<Set<string>>(new Set())
const busy = ref('')
const error = ref('')
const toast = ref('')
const confirmOpen = ref(false)
const previewMode = ref(false)

const canApply = computed(() => chosen.value.size > 0 && !busy.value)

const actionMeta: Record<string, { label: string; cls: string }> = {
  create: { label: '新建', cls: 'create' },
  skip: { label: '跳过', cls: 'muted' },
  conflict: { label: '冲突', cls: 'fail' },
  warn: { label: '提示', cls: 'warn' },
}

function message(err: unknown): string {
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
  await Promise.all([refreshBackups(), loadPrinters(), loadRaw()])
}

async function refreshBackups() {
  busy.value = '读取备份'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; items: BackupItem[]; error?: string }>('list_config_backups')
    if (!res.ok) throw new Error(res.error || '读取失败')
    backups.value = res.items || []
    if (!selectedPath.value && backups.value.length) selectedPath.value = backups.value[0].path
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = ''
  }
}

async function exportConfig() {
  busy.value = '导出配置'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; path?: string; counts?: Record<string, number>; error?: string }>('export_config')
    if (!res.ok) throw new Error(res.error || '导出失败')
    toast.value = `已导出 ${res.counts?.printers ?? 0} 台打印机 / ${res.counts?.ports ?? 0} 个端口 / ${res.counts?.drivers ?? 0} 个驱动`
    await refreshBackups()
    if (res.path) selectedPath.value = res.path
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = ''
  }
}

async function preview() {
  if (!selectedPath.value || busy.value) return
  busy.value = '预览变更'
  plan.value = null
  error.value = ''
  toast.value = ''
  try {
    const res = await call<Plan>('plan_restore', selectedPath.value)
    if (!res.ok) throw new Error(res.error || '预览失败')
    plan.value = res
    chosen.value = new Set(res.items.filter((i) => i.action === 'create').map((i) => i.key))
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = ''
  }
}

function toggle(key: string) {
  const next = new Set(chosen.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  chosen.value = next
}

function askApply() {
  if (canApply.value) confirmOpen.value = true
}

async function applyPlan() {
  confirmOpen.value = false
  busy.value = '应用变更'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{
      ok: boolean
      applied?: unknown[]
      errors?: { name: string; output: string }[]
      error?: string
    }>('apply_restore', selectedPath.value, [...chosen.value])
    const applied = res.applied?.length || 0
    const errors = res.errors || []
    if (errors.length) {
      error.value =
        `成功 ${applied} 项，失败 ${errors.length} 项：` +
        errors.map((e) => `${e.name} ${String(e.output || '').slice(0, 80)}`).join('；')
    } else if (res.ok === false && res.error) {
      error.value = res.error
    } else {
      toast.value = `成功新建 ${applied} 项`
    }
    plan.value = null
    chosen.value = new Set()
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = ''
  }
}

interface JobItem {
  PrinterName?: string
  Id?: number
  DocumentName?: string
  JobStatus?: string
  Size?: number
}

interface BatchPrinter {
  Name?: string
  Status?: string
  Driver?: string
  Port?: string
  Shared?: boolean
  Jobs?: number
}

const printers = ref<{ name: string }[]>([])
const jobPrinter = ref('')
const jobs = ref<JobItem[]>([])
const shareHost = ref('')
const shareName = ref('')
const shareProbe = ref<string[]>([])
const assetPath = ref('')
const assetCounts = ref<Record<string, number>>({})
const checkupRows = ref<BatchPrinter[]>([])
const jobBusy = ref('')
const jobsLoaded = ref(false)
const probeDone = ref(false)

const rawHost = ref('')
const rawPort = ref(9100)
const rawDriver = ref('')
const rawName = ref('')
const rawDrivers = ref<string[]>([])
const rawPrinters = ref<{ name: string; driver: string; port: string; status: string }[]>([])
const confirmJob = ref<{ title: string; text: string; run: () => void } | null>(null)

async function loadPrinters() {
  try {
    const res = await call<{ ok: boolean; items: { name: string }[]; error?: string }>(
      'studio_printers',
    )
    if (!res.ok) return
    printers.value = res.items || []
    if (!jobPrinter.value && printers.value.length) {
      jobPrinter.value = printers.value[0].name
    }
  } catch {
    /* 打印机列表失败不阻塞备份区 */
  }
}

async function loadRaw() {
  try {
    const [drivers, printers] = await Promise.all([
      api.printClientDrivers(),
      api.printClientPrinters(),
    ])
    rawDrivers.value = drivers.items || []
    rawPrinters.value = printers.items || []
  } catch {
    /* 只读读取失败不阻塞页面 */
  }
}

async function testRawConn() {
  jobBusy.value = '测试连接'
  error.value = ''
  toast.value = ''
  try {
    const res = await api.printClientTest(rawHost.value.trim(), Number(rawPort.value) || 9100)
    if (res.ok) toast.value = res.message || '连接成功'
    else error.value = res.error || '连接失败'
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

function askAddRaw() {
  confirmJob.value = {
    title: '添加打印服务器 RAW 队列',
    text: `将在本机创建标准 TCP/IP 端口 PA-${rawHost.value || '主机'}-${rawPort.value}，` +
      `并用驱动「${rawDriver.value || '（未选）'}」新建打印队列「${rawName.value || '（未填）'}」。

` +
      '需要管理员权限（UAC）；执行后会回读验证端口名。',
    run: doAddRaw,
  }
}

async function doAddRaw() {
  confirmJob.value = null
  jobBusy.value = '添加队列'
  error.value = ''
  toast.value = ''
  try {
    const res = await api.printClientAdd(
      rawHost.value.trim(), Number(rawPort.value) || 9100,
      rawDriver.value, rawName.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || '添加失败')
    toast.value = '已添加并验证通过'
    rawName.value = ''
    await loadRaw()
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

function askRemoveRaw(name: string) {
  confirmJob.value = {
    title: '删除 RAW 打印队列',
    text: `将删除本机打印队列「${name}」及其 PA-* 端口；只影响本机队列对象，不影响打印服务器。

需要管理员权限（UAC）。`,
    run: () => doRemoveRaw(name),
  }
}

async function doRemoveRaw(name: string) {
  confirmJob.value = null
  jobBusy.value = '删除队列'
  error.value = ''
  toast.value = ''
  try {
    const res = await api.printClientRemove(name)
    if (!res.ok) throw new Error(res.error || '删除失败')
    toast.value = '已删除'
    await loadRaw()
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

async function loadJobs() {
  if (!jobPrinter.value) {
    error.value = '请先选择打印机'
    return
  }
  jobBusy.value = '读取队列'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; jobs?: JobItem[]; error?: string }>(
      'print_jobs', jobPrinter.value,
    )
    if (!res.ok) throw new Error(res.error || '读取队列失败')
    jobs.value = res.jobs || []
    jobsLoaded.value = true
    toast.value = `队列中 ${jobs.value.length} 个作业`
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

function jobAction(job: JobItem, action: string) {
  const labels: Record<string, string> = {
    suspend: '暂停', resume: '恢复', cancel: '取消', reprint: '重打',
  }
  const label = labels[action] || action
  confirmJob.value = {
    title: `确认${label}作业`,
    text: `打印机：${job.PrinterName || jobPrinter.value}\n作业：${job.DocumentName || ''}（ID ${job.Id}）\n\n` +
      (action === 'cancel' ? '取消会永久删除该作业。' : '执行后队列状态会变化。'),
    run: async () => {
      jobBusy.value = label
      error.value = ''
      toast.value = ''
      try {
        const res = await call<{ ok: boolean; message?: string; error?: string }>(
          'print_job_action', job.PrinterName || jobPrinter.value, job.Id || 0, action,
        )
        if (!res.ok) throw new Error(res.error || '操作失败')
        toast.value = res.message || '已执行'
        await loadJobs()
      } catch (err) {
        error.value = message(err)
      } finally {
        jobBusy.value = ''
      }
    },
  }
}

async function probeShares() {
  if (!shareHost.value.trim()) {
    error.value = '请填写主机名或 IP'
    return
  }
  jobBusy.value = '探测共享'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; shares?: string[]; error?: string }>(
      'probe_shares', shareHost.value.trim(),
    )
    shareProbe.value = res.shares || []
    probeDone.value = true
    if (!res.ok) error.value = res.error || '探测失败'
    else toast.value = `发现 ${shareProbe.value.length} 个共享`
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

function connectShare() {
  if (!shareHost.value.trim() || !shareName.value.trim()) {
    error.value = '请填写主机与共享名'
    return
  }
  confirmJob.value = {
    title: '连接共享打印机',
    text: `将连接 \\\\${shareHost.value.trim()}\\${shareName.value.trim()}\n\n` +
      '会调用 Add-Printer；需要凭据时请先在实用工具箱写入。',
    run: async () => {
      jobBusy.value = '连接共享'
      error.value = ''
      toast.value = ''
      try {
        const res = await call<{ ok: boolean; message?: string; error?: string }>(
          'connect_shared', shareHost.value.trim(), shareName.value.trim(),
        )
        if (!res.ok) throw new Error(res.error || '连接失败')
        toast.value = res.message || '已连接'
        await loadPrinters()
      } catch (err) {
        error.value = message(err)
      } finally {
        jobBusy.value = ''
      }
    },
  }
}

async function makeAsset() {
  jobBusy.value = '生成资产报告'
  error.value = ''
  try {
    const res = await call<{
      ok: boolean
      path?: string
      printers?: number
      drivers?: number
      ports?: number
      shares?: number
      error?: string
    }>('asset_report')
    if (!res.ok) throw new Error(res.error || '生成失败')
    assetPath.value = res.path || ''
    assetCounts.value = {
      printers: res.printers || 0,
      drivers: res.drivers || 0,
      ports: res.ports || 0,
      shares: res.shares || 0,
    }
    toast.value = '资产报告已生成'
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

async function openAsset() {
  try {
    const res = await call<{ ok: boolean; error?: string }>('open_local_file', assetPath.value)
    if (!res.ok) throw new Error(res.error || '无法打开报告')
  } catch (err) {
    error.value = message(err)
  }
}

async function runBatchCheckup() {
  jobBusy.value = '批量体检'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; printers?: BatchPrinter[]; error?: string }>(
      'batch_checkup',
    )
    if (!res.ok) throw new Error(res.error || '批量体检失败')
    checkupRows.value = res.printers || []
    toast.value = `已体检 ${checkupRows.value.length} 台打印机`
  } catch (err) {
    error.value = message(err)
  } finally {
    jobBusy.value = ''
  }
}

function runConfirmJob() {
  const action = confirmJob.value
  confirmJob.value = null
  action?.run()
}

onMounted(boot)
</script>

<template>
  <div class="ops">
    <section class="card block">
      <div class="block-head">
        <div>
          <h3>打印机配置备份 / 还原</h3>
          <p>导出打印机、端口、驱动、共享清单；还原前先预览变更，只创建缺失项。</p>
        </div>
        <div class="head-actions">
          <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
          <span v-if="busy" class="chip create">{{ busy }}…</span>
          <button class="btn secondary" :disabled="!!busy" @click="exportConfig">
            <AppIcon name="download" :size="15" />
            导出配置
          </button>
        </div>
      </div>

      <div class="row">
        <select v-model="selectedPath" class="select" :disabled="!backups.length">
          <option value="" disabled>选择备份文件</option>
          <option v-for="b in backups" :key="b.path" :value="b.path">
            {{ b.name }} · {{ b.mtime }}
          </option>
        </select>
        <button class="btn secondary" :disabled="!selectedPath || !!busy" @click="preview">
          <AppIcon name="pulse" :size="15" />
          预览变更
        </button>
      </div>

      <p v-if="!backups.length && !busy && !previewMode" class="empty">
        还没有备份文件，先点“导出配置”。
      </p>

      <template v-if="plan">
        <div class="plan-head">
          <strong>变更预览</strong>
          <span class="chips">
            <span class="chip create">新建 {{ plan.summary.create }}</span>
            <span class="chip muted">跳过 {{ plan.summary.skip }}</span>
            <span class="chip fail">冲突 {{ plan.summary.conflict }}</span>
            <span class="chip warn">提示 {{ plan.summary.warn }}</span>
          </span>
        </div>

        <div class="table">
          <div class="tr thead">
            <span class="c-check"></span>
            <span class="c-kind">类型</span>
            <span class="c-name">名称</span>
            <span class="c-action">动作</span>
            <span class="c-reason">说明</span>
          </div>
          <div
            v-for="item in plan.items"
            :key="item.key"
            class="tr"
            :class="{ selected: chosen.has(item.key), clickable: item.action === 'create' }"
            @click="item.action === 'create' && toggle(item.key)"
          >
            <span class="c-check">
              <span
                class="check"
                :class="{ on: chosen.has(item.key), off: item.action !== 'create' }"
              >
                <AppIcon v-if="chosen.has(item.key)" name="check" :size="11" />
              </span>
            </span>
            <span class="c-kind">{{ item.kind === 'port' ? '端口' : '打印机' }}</span>
            <span class="c-name">{{ item.name }}</span>
            <span class="c-action">
              <span class="chip" :class="actionMeta[item.action]?.cls || 'muted'">
                {{ actionMeta[item.action]?.label || item.action }}
              </span>
            </span>
            <span class="c-reason">{{ item.reason }}</span>
          </div>
        </div>

        <div class="plan-foot">
          <button class="btn primary" :disabled="!canApply" @click="askApply">
            <AppIcon name="check" :size="15" />
            应用选中项
          </button>
          <span>只执行勾选的“新建”项；跳过/冲突/提示不会执行，也不会安装驱动。</span>
        </div>
      </template>

      <p v-if="error" class="notice fail">{{ error }}</p>
      <p v-if="toast" class="notice pass">{{ toast }}</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>打印队列管理</h3>
          <p>查看作业，暂停 / 恢复 / 重打 / 取消；写操作逐条确认。</p>
        </div>
        <div class="head-actions">
          <select v-model="jobPrinter" class="select">
            <option v-for="p in printers" :key="p.name" :value="p.name">{{ p.name }}</option>
          </select>
          <button class="btn secondary" :disabled="!!jobBusy" @click="loadJobs">
            <AppIcon name="refresh" :size="15" />
            刷新队列
          </button>
        </div>
      </div>
      <div v-if="jobs.length" class="job-table">
        <div class="job-row thead">
          <span>ID</span><span>文档</span><span>状态</span><span>大小</span><span></span>
        </div>
        <div v-for="job in jobs" :key="job.Id" class="job-row">
          <span class="mono">{{ job.Id }}</span>
          <span>{{ job.DocumentName || '—' }}</span>
          <span>{{ job.JobStatus || '—' }}</span>
          <span class="mono">{{ job.Size ? Math.round(job.Size / 1024) + ' KB' : '—' }}</span>
          <span class="job-actions">
            <button class="btn ghost small" :disabled="!!jobBusy" @click="jobAction(job, 'suspend')">暂停</button>
            <button class="btn ghost small" :disabled="!!jobBusy" @click="jobAction(job, 'resume')">恢复</button>
            <button class="btn ghost small" :disabled="!!jobBusy" @click="jobAction(job, 'reprint')">重打</button>
            <button class="btn danger small" :disabled="!!jobBusy" @click="jobAction(job, 'cancel')">取消</button>
          </span>
        </div>
      </div>
      <p v-else-if="jobsLoaded" class="hint">队列中没有作业。</p>
      <p v-else class="hint">选择打印机后点“刷新队列”。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>连接共享打印机</h3>
          <p>客户机侧按 \\主机\共享名 连接；可先探测共享名。</p>
        </div>
      </div>
      <div class="row">
        <input v-model="shareHost" class="input" placeholder="主机名或 IP" />
        <input v-model="shareName" class="input" placeholder="共享名" />
        <button class="btn secondary" :disabled="!!jobBusy" @click="probeShares">探测共享</button>
        <button class="btn primary" :disabled="!!jobBusy" @click="connectShare">连接</button>
      </div>
      <div v-if="shareProbe.length" class="probe">
        <span class="muted">发现共享：</span>
        <button v-for="s in shareProbe" :key="s" class="seg" @click="shareName = s">{{ s }}</button>
      </div>
      <p v-else-if="probeDone" class="hint">未发现共享，或主机需要凭据。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>打印服务器 RAW 接入</h3>
          <p>用 USB 打印服务器（9100）场景：在本机建标准 TCP/IP 端口 + 队列，不装驱动、不改服务端。需 UAC。</p>
        </div>
        <button class="btn ghost small" :disabled="!!jobBusy" @click="loadRaw">刷新</button>
      </div>
      <div class="row">
        <input v-model="rawHost" class="input" placeholder="服务器 IP 或主机名" style="width: 180px" />
        <input v-model.number="rawPort" class="input" placeholder="端口" style="width: 90px" />
        <button class="btn secondary" :disabled="!!jobBusy" @click="testRawConn">测试 9100 连通</button>
      </div>
      <div class="row">
        <select v-model="rawDriver" class="input" style="width: 300px">
          <option value="">选择本机已装驱动…</option>
          <option v-for="d in rawDrivers" :key="d" :value="d">{{ d }}</option>
        </select>
        <input v-model="rawName" class="input" placeholder="队列名（如 打印服务器-1F）" style="width: 220px" />
        <button class="btn primary" :disabled="!!jobBusy" @click="askAddRaw">添加队列</button>
      </div>
      <div v-if="rawPrinters.length" class="job-table">
        <div class="job-row thead"><span>队列</span><span>驱动</span><span>端口</span><span>状态</span><span></span></div>
        <div v-for="p in rawPrinters" :key="p.name" class="job-row">
          <span>{{ p.name }}</span>
          <span class="muted">{{ p.driver || '—' }}</span>
          <span class="mono">{{ p.port }}</span>
          <span class="muted">{{ p.status || '—' }}</span>
          <span class="job-actions">
            <button class="btn danger small" :disabled="!!jobBusy" @click="askRemoveRaw(p.name)">删除</button>
          </span>
        </div>
      </div>
      <p v-else class="hint">本机还没有 PA-* 客户端队列；「测试 9100 连通」只探测端口，不创建任何东西。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>打印资产清单</h3>
          <p>打印机、驱动、端口、共享数量与明细，生成 HTML。</p>
        </div>
        <button class="btn primary" :disabled="!!jobBusy" @click="makeAsset">
          <AppIcon name="download" :size="15" />
          生成资产报告
        </button>
      </div>
      <div v-if="assetPath" class="asset">
        <div class="asset-counts">
          <span>打印机 {{ assetCounts.printers }}</span>
          <span>驱动 {{ assetCounts.drivers }}</span>
          <span>端口 {{ assetCounts.ports }}</span>
          <span>共享 {{ assetCounts.shares }}</span>
        </div>
        <div class="asset-path">
          <code>{{ assetPath }}</code>
          <button class="btn ghost small" @click="openAsset">打开报告</button>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>多打印机批量体检</h3>
          <p>逐个读取状态、驱动、端口与队列数量。</p>
        </div>
        <button class="btn primary" :disabled="!!jobBusy" @click="runBatchCheckup">
          <AppIcon name="pulse" :size="15" />
          开始体检
        </button>
      </div>
      <div v-if="checkupRows.length" class="job-table">
        <div class="job-row thead">
          <span>打印机</span><span>状态</span><span>驱动</span><span>端口</span><span>队列</span>
        </div>
        <div v-for="row in checkupRows" :key="row.Name" class="job-row">
          <span>{{ row.Name }}</span>
          <span>{{ row.Status || '—' }}</span>
          <span class="muted">{{ row.Driver || '—' }}</span>
          <span class="mono">{{ row.Port || '—' }}</span>
          <span>{{ row.Jobs ?? 0 }}</span>
        </div>
      </div>
    </section>

    <AppModal
      v-if="confirmOpen"
      title="应用变更"
      confirm-text="确认执行"
      @cancel="confirmOpen = false"
      @confirm="applyPlan"
    >
      <p>将执行 <strong>{{ chosen.size }}</strong> 项新建操作：</p>
      <ul>
        <li v-for="key in [...chosen]" :key="key">{{ key }}</li>
      </ul>
      <p class="muted">只创建缺失的端口/打印机，不覆盖已有项，不安装驱动。</p>
    </AppModal>

    <AppModal
      v-if="confirmJob"
      :title="confirmJob.title"
      confirm-text="确认执行"
      @cancel="confirmJob = null"
      @confirm="runConfirmJob"
    >
      <p class="pre">{{ confirmJob.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.ops {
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
  flex-wrap: wrap;
  justify-content: flex-end;
}
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
}
.select {
  flex: 1;
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.select:focus {
  border-color: var(--primary);
}
.empty {
  margin: 14px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.plan-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 20px 0 10px;
  font-size: 13px;
}
.chips {
  display: flex;
  gap: 6px;
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
}
.table {
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
  min-width: 720px;
}
.tr {
  display: grid;
  grid-template-columns: 30px 64px minmax(150px, 1.1fr) 70px minmax(200px, 2fr);
  align-items: center;
  gap: 8px;
  min-height: 38px;
  padding: 0 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.tr.clickable {
  cursor: pointer;
}
.tr.clickable:hover {
  background: var(--card-hover);
}
.tr.selected {
  background: var(--primary-soft);
}
.c-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: Consolas, "Cascadia Mono", monospace;
}
.c-reason {
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.check {
  width: 16px;
  height: 16px;
  display: grid;
  place-items: center;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  background: var(--input);
  color: var(--on-primary);
}
.check.on {
  background: var(--primary);
  border-color: var(--primary);
}
.check.off {
  opacity: 0.35;
}
.plan-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
}
.plan-foot span {
  font-size: 11px;
  color: var(--text-muted);
}
.notice {
  margin: 14px 0 0;
  padding: 10px 12px;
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
.pending h3 {
  color: var(--text-secondary);
}
.pending p {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.muted {
  color: var(--text-muted);
}
.job-table {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.job-row {
  display: grid;
  grid-template-columns: 60px minmax(180px, 1.6fr) 100px 90px minmax(220px, 1.2fr);
  gap: 8px;
  align-items: center;
  padding: 6px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.job-row.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.job-actions {
  display: flex;
  gap: 4px;
  justify-content: flex-end;
}
.input {
  flex: 1;
  min-width: 160px;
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
.probe {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  flex-wrap: wrap;
}
.seg {
  height: 26px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text-muted);
  font-size: 11px;
  cursor: pointer;
}
.seg:hover {
  background: var(--card-hover);
  color: var(--text);
}
.asset {
  margin-top: 12px;
}
.asset-counts {
  display: flex;
  gap: 18px;
  font-size: 12px;
  color: var(--text-secondary);
}
.asset-path {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.asset-path code {
  flex: 1;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-muted);
  word-break: break-all;
}
.btn.small {
  height: 26px;
  padding: 0 10px;
  font-size: 11px;
}
.btn.danger {
  background: var(--fail-soft);
  border: 1px solid var(--fail);
  color: var(--fail);
}
.pre {
  white-space: pre-wrap;
}
</style>