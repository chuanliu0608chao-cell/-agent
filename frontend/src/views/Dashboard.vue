<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

interface PrinterItem {
  name: string
  driver?: string
  port?: string
  shared?: boolean
  share_name?: string
}

interface Device {
  ip: string
  source?: string
  ports?: number[]
  server?: string
  print_shares?: string[]
  needs_credentials?: boolean
  share_error?: string
  confidence?: number
  confidence_label?: string
  evidence?: string[]
}

interface BatchItem {
  ip: string
  label: string
  status: string
  status_label?: string
  reason: string
  advice?: string
}

const router = useRouter()
const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()

const printers = ref<PrinterItem[]>([])
const devices = ref<Device[]>([])
const loading = ref(false)
const scanning = ref(false)
const selectedPrinter = ref('')
const selectedDevices = ref<Set<string>>(new Set())
const confirmBatch = ref(false)
const batchRunning = ref(false)
const batchResult = ref<{ results: BatchItem[]; summary: Record<string, number> } | null>(null)
const exporting = ref(false)

// ------------------------------------------------------------------ 硬件 / 网络
const machine = ref<api.MachineOverview | null>(null)
const metrics = ref<api.MachineMetrics | null>(null)
const machineLoading = ref(false)
const machineError = ref('')
const machineAt = ref('')
const machineEtag = ref('')
const metricsEtag = ref('')
const metricsAt = ref('')
const metricsError = ref('')
const demoMode = ref(false)

const PANEL_HARDWARE = 'pa.dashboard.hardware.open'
const PANEL_NETWORK = 'pa.dashboard.network.open'

function readPanel(key: string, fallback = true): boolean {
  try {
    const raw = window.localStorage.getItem(key)
    if (raw === '0') return false
    if (raw === '1') return true
  } catch {
    // 隐私模式或禁用 localStorage 时忽略，使用默认展开
  }
  return fallback
}

function writePanel(key: string, open: boolean) {
  try {
    window.localStorage.setItem(key, open ? '1' : '0')
  } catch {
    // 存不下就只在本次会话生效，不影响功能
  }
}

const hardwareOpen = ref(readPanel(PANEL_HARDWARE))
const networkOpen = ref(readPanel(PANEL_NETWORK))

function toggleHardware() {
  hardwareOpen.value = !hardwareOpen.value
  writePanel(PANEL_HARDWARE, hardwareOpen.value)
}

function toggleNetwork() {
  networkOpen.value = !networkOpen.value
  writePanel(PANEL_NETWORK, networkOpen.value)
}

const hardware = computed(() => machine.value?.hardware || null)
const network = computed(() => machine.value?.network || null)

const cpu = computed(() => hardware.value?.cpu?.[0] || null)
const cpuLoad = computed<number | null>(() => {
  if (metrics.value?.ok && typeof metrics.value.cpu_load === 'number') return metrics.value.cpu_load
  const load = cpu.value?.load
  return typeof load === 'number' ? load : null
})

const memory = computed(() => {
  if (metrics.value?.ok && metrics.value.memory) return metrics.value.memory
  return hardware.value?.memory || null
})

const volumeRows = computed<api.MachineVolume[]>(() => {
  const live = metrics.value?.ok && metrics.value.volumes?.length ? metrics.value.volumes : null
  const list = live || hardware.value?.volumes || []
  const labels = new Map((hardware.value?.volumes || []).map((v) => [v.drive, v]))
  return list.map((v) => {
    const cached = labels.get(v.drive)
    return {
      ...v,
      label: v.label || cached?.label || '',
      fs: v.fs || cached?.fs || '',
    }
  })
})

const printStatus = computed(() => metrics.value?.print || null)
const lastPrintEvent = computed(() => (printStatus.value?.recent_events || [])[0] || null)
const lastPrintEventFail = computed(() => {
  const level = (lastPrintEvent.value?.level || '').toLowerCase()
  return level.includes('error') || level.includes('错误') || level.includes('警告')
    || level.includes('warning')
})

const online = computed(() => (network.value?.counts?.up || 0) > 0)
const neighborRows = computed(() => (network.value?.neighbors || []).slice(0, 12))
const adapterRows = computed(() => network.value?.adapters || [])

const hardwareSummary = computed(() => {
  if (!hardware.value?.ok) return machineLoading.value ? '正在采集…' : '尚未采集'
  const parts = [`CPU ${cpuLoad.value === null ? '—' : `${cpuLoad.value}%`}`]
  if (memory.value) parts.push(`内存 ${memory.value.percent}%`)
  if (volumeRows.value.length) parts.push(`${volumeRows.value.length} 个分区`)
  if (printStatus.value?.ok) parts.push(`队列 ${printStatus.value.job_count} 个作业`)
  return parts.join(' · ')
})

const networkSummary = computed(() => {
  if (!network.value?.ok) return machineLoading.value ? '正在采集…' : '尚未采集'
  const parts: string[] = []
  if (network.value.hostname) parts.push(network.value.hostname)
  parts.push(online.value ? '已联网' : '未联网')
  if (network.value.counts) parts.push(`${network.value.counts.up}/${network.value.counts.total} 网卡`)
  parts.push(`邻居 ${network.value.neighbors?.length || 0}`)
  return parts.join(' · ')
})

const computerText = computed(() => {
  const c = hardware.value?.computer
  if (!c) return '—'
  return [c.manufacturer, c.model].filter(Boolean).join(' ') || c.hostname || '—'
})

const boardText = computed(() => {
  const b = hardware.value?.board
  if (!b) return '—'
  return [b.manufacturer, b.product].filter(Boolean).join(' ') || '—'
})

const gpuText = computed(() => {
  const list = hardware.value?.gpus || []
  if (!list.length) return '—'
  return list
    .map((g) => (g.memory ? `${g.name}（${fmtBytes(g.memory)} 显存）` : g.name))
    .join('、')
})

const osText = computed(() => {
  const os = hardware.value?.os
  if (!os) return '—'
  return [os.caption, os.build ? `Build ${os.build}` : '', os.arch].filter(Boolean).join(' · ') || '—'
})

const locationText = computed(() => {
  const profiles = network.value?.profiles || []
  if (!profiles.length) return '—'
  return profiles.map((p) => [p.name, profileLabel(p.category)].filter(Boolean).join(' · ')).join('；')
})

const wifiText = computed(() => {
  const wifi = network.value?.wifi
  if (wifi?.ssid) return wifi.ssid
  const wlan = adapterRows.value.find((a) => /wlan|wi-?fi|无线/i.test(`${a.name} ${a.description}`))
  if (wlan && wlan.status.toLowerCase() === 'up') return `已连接（${wlan.name}）`
  return '未连接'
})

const STATUS_LABELS: Record<string, string> = {
  up: '已连接',
  disconnected: '未连接',
  disabled: '已禁用',
  notpresent: '不存在',
  'not present': '不存在',
  authenticating: '认证中',
  'media disconnected': '网线未接',
}

function statusLabel(value?: string): string {
  const raw = (value || '').trim()
  return STATUS_LABELS[raw.toLowerCase()] || raw || '—'
}

function profileLabel(value?: string): string {
  const map: Record<string, string> = {
    private: '专用网络',
    public: '公用网络',
    domainauthenticated: '域网络',
  }
  return map[(value || '').toLowerCase()] || value || ''
}

function loadCls(value: number | null | undefined): string {
  if (value === null || value === undefined) return ''
  if (value >= 90) return 'hot'
  if (value >= 70) return 'warm'
  return ''
}

function fmtBytes(value?: number): string {
  const n = Number(value || 0)
  if (!n) return '—'
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']
  let size = n
  let unit = 0
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024
    unit += 1
  }
  return `${size >= 100 || unit === 0 ? Math.round(size) : size.toFixed(1)} ${units[unit]}`
}

function fmtUptime(seconds?: number): string {
  const total = Math.max(0, Math.floor(Number(seconds || 0)))
  if (!total) return '—'
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  const mins = Math.floor((total % 3600) / 60)
  if (days) return `${days} 天 ${hours} 小时`
  if (hours) return `${hours} 小时 ${mins} 分`
  return `${mins} 分钟`
}

const SAMPLE_OVERVIEW: api.MachineOverview = {
  ok: true,
  fetched_at: 0,
  collected_at: 0,
  ttl: 30,
  source: 'sample',
  hardware: {
    ok: true,
    os: {
      caption: 'Microsoft Windows 11 专业版',
      version: '10.0.26200',
      build: '26200',
      arch: '64 位',
      uptime_seconds: 86120,
      boot_time: '2026-11-16 12:02:52',
    },
    computer: { manufacturer: 'ASUS', model: 'PRIME B660M-K D4', domain: 'WORKGROUP', hostname: 'PC-DEMO' },
    board: { manufacturer: 'ASUSTeK', product: 'PRIME B660M-K D4', serial: '' },
    cpu: [{ name: '12th Gen Intel(R) Core(TM) i5-12600KF', cores: 10, threads: 16, max_mhz: 3700, load: 36 }],
    memory: { total: 68498669568, free: 15687024640, used: 52811644928, percent: 77, modules: [] },
    disks: [],
    volumes: [
      { drive: 'C:', label: '系统', fs: 'NTFS', total: 511776722944, free: 206421221376, used: 305355501568, percent: 60 },
      { drive: 'D:', label: '数据', fs: 'NTFS', total: 240055742464, free: 53795127296, used: 186260615168, percent: 78 },
    ],
    gpus: [{ name: 'NVIDIA GeForce RTX 3060', memory: 4293918720, driver: '32.0.16.2114' }],
    unsupported: ['温度', '风扇转速', '电池健康度'],
  },
  network: {
    ok: true,
    hostname: 'PC-DEMO',
    adapters: [
      {
        name: '以太网',
        description: 'Realtek PCIe 2.5GbE Family Controller',
        mac: '9C-8C-D8-14-2E-EB',
        speed: '1 Gbps',
        status: 'Up',
        virtual: false,
        ipv4: ['192.168.110.168/24'],
        ipv6: ['2409:8a28:7409:3824::4443/128'],
        gateway: ['192.168.110.1'],
        dns: ['192.168.110.1'],
        dhcp: true,
      },
      {
        name: 'WLAN',
        description: 'Intel(R) Wi-Fi 6 AX101',
        mac: '48-E1-50-9C-04-69',
        speed: '0 bps',
        status: 'Disconnected',
        virtual: false,
        ipv4: ['169.254.181.187/16'],
        ipv6: [],
        gateway: [],
        dns: [],
        dhcp: true,
      },
    ],
    profiles: [{ name: '网络', category: 'Private', ipv4: 'Internet', ipv6: 'Internet' }],
    neighbors: [
      { ip: '192.168.110.1', mac: 'C8-CD-55-F8-C5-0E', state: '可达', adapter: '以太网' },
      { ip: '192.168.110.89', mac: 'AC-22-0B-C8-9F-7C', state: '陈旧', adapter: '以太网' },
      { ip: '192.168.110.213', mac: '82-63-40-48-5D-BC', state: '陈旧', adapter: '以太网' },
    ],
    wifi: { ssid: '', state: 'disconnected' },
    counts: { total: 2, up: 1 },
  },
}

const SAMPLE_METRICS: api.MachineMetrics = {
  ok: true,
  cpu_load: 36,
  memory: { total: 68498669568, free: 15687024640, used: 52811644928, percent: 77 },
  volumes: [],
  print: {
    ok: true,
    spooler: { status: 'Running', start: 'Automatic' },
    job_count: 0,
    jobs: [],
    recent_events: [],
    listening: [],
    ports: { '135': true, '139': false, '445': true, '631': false, '9100': false },
  },
  at: 0,
  collected_at: 0,
  ttl: 5,
  source: 'sample',
}

function applySample() {
  demoMode.value = true
  machine.value = SAMPLE_OVERVIEW
  metrics.value = SAMPLE_METRICS
  machineAt.value = '示例数据'
  metricsAt.value = '示例数据'
  metricsError.value = ''
}

function fmtClock(value?: number): string {
  if (!value) return ''
  return new Date(value * 1000).toLocaleTimeString('zh-CN', { hour12: false })
}

async function refreshMachine(force = true) {
  if (previewMode.value) {
    applySample()
    return
  }
  machineLoading.value = true
  machineError.value = ''
  try {
    const res = await api.machineOverview(force, force ? '' : machineEtag.value)
    if (res.not_modified) {
      if (res.collected_at) machineAt.value = fmtClock(res.collected_at)
      if (res.etag) machineEtag.value = res.etag
      return
    }
    if (!res.ok && !res.hardware?.ok && !res.network?.ok) {
      throw new Error(res.error || '读取硬件/网络信息失败')
    }
    machine.value = res
    demoMode.value = false
    machineEtag.value = res.etag || ''
    machineAt.value = fmtClock(res.collected_at || res.fetched_at)
      || new Date().toLocaleTimeString('zh-CN', { hour12: false })
    const errors = [
      res.hardware?.ok ? '' : res.hardware?.error || '硬件信息采集失败',
      res.network?.ok ? '' : res.network?.error || '网络信息采集失败',
    ].filter(Boolean)
    machineError.value = errors.join('；')
  } catch (err) {
    machineError.value = msg(err)
  } finally {
    machineLoading.value = false
  }
}

async function loadMetrics() {
  if (previewMode.value) return
  try {
    const res = await api.machineMetrics(metricsEtag.value)
    if (res.not_modified) {
      if (res.collected_at) metricsAt.value = fmtClock(res.collected_at)
      if (res.etag) metricsEtag.value = res.etag
      metricsError.value = ''
      return
    }
    if (!res.ok) {
      metricsError.value = res.error || '实时占用采集失败'
      return
    }
    metrics.value = res
    metricsEtag.value = res.etag || ''
    metricsAt.value = fmtClock(res.collected_at || res.at)
    metricsError.value = ''
  } catch (err) {
    // 轮询失败保留上一次数值，同时明确标出采集失败
    metricsError.value = `实时占用采集失败：${msg(err)}`
  }
}

let metricsTimer: number | undefined

function startMetricsPolling() {
  stopMetricsPolling()
  metricsTimer = window.setInterval(() => {
    if (document.hidden) return
    void loadMetrics()
  }, 5000)
}

function stopMetricsPolling() {
  if (metricsTimer !== undefined) {
    window.clearInterval(metricsTimer)
    metricsTimer = undefined
  }
}

function onVisibilityChange() {
  if (!document.hidden) void loadMetrics()
}

const counts = computed(() => ({
  printers: printers.value.length,
  devices: devices.value.length,
}))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function statusCls(status: string): string {
  if (status === 'success') return 'pass'
  if (status === 'need_credentials' || status === 'driver_missing') return 'warn'
  if (status === 'permission_denied' || status === 'account_locked') return 'warn'
  if (status === 'smb_incompatible' || status === 'firewall_blocked') return 'fail'
  return 'fail'
}

function confidenceCls(value?: number): string {
  if (typeof value !== 'number') return 'muted'
  if (value >= 70) return 'pass'
  if (value >= 40) return 'warn'
  return 'muted'
}

async function boot() {
  if (!await ensure()) {
    applySample()
    return
  }
  await Promise.all([refreshPrinters(), refreshMachine(false)])
  void loadMetrics()
  startMetricsPolling()
}

async function refreshPrinters() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.studioPrinters()
    if (!res.ok) throw new Error(res.error || '读取打印机失败')
    printers.value = (res.items || []) as PrinterItem[]
    if (!selectedPrinter.value && printers.value.length) {
      selectedPrinter.value = printers.value[0].name
    }
  } catch (err) {
    error.value = msg(err)
  } finally {
    loading.value = false
  }
}

async function scanLan() {
  scanning.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await api.discoverPrinters()
    if (!res.ok) throw new Error(res.error || '扫描失败')
    devices.value = (res.devices || []) as Device[]
    selectedDevices.value = new Set()
    toast.value = `发现 ${devices.value.length} 台设备`
  } catch (err) {
    error.value = msg(err)
  } finally {
    scanning.value = false
  }
}

function toggleDevice(ip: string) {
  const next = new Set(selectedDevices.value)
  if (next.has(ip)) next.delete(ip)
  else next.add(ip)
  selectedDevices.value = next
}

function connectPrinter(item: PrinterItem) {
  router.push({ name: 'print_studio', query: { target: item.name } })
}

function connectDevice(item: Device) {
  const share = (item.print_shares || [])[0]
  const target = share ? `\\\\${item.ip}\\${share}` : item.ip
  router.push({ name: 'print_studio', query: { target } })
}

function connectSelectedPrinter() {
  const item = printers.value.find((p) => p.name === selectedPrinter.value)
  if (item) connectPrinter(item)
}

async function runBatch() {
  confirmBatch.value = false
  if (!selectedDevices.value.size) return
  batchRunning.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await api.connectBatch(devices.value, [...selectedDevices.value])
    if (!res.ok) throw new Error(res.error || '批量接入失败')
    batchResult.value = {
      results: (res.results || []) as BatchItem[],
      summary: res.summary || {},
    }
    toast.value = `成功 ${res.summary?.success ?? 0} / ${res.results?.length ?? 0}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    batchRunning.value = false
  }
}

function openStudio() {
  router.push({ name: 'print_studio' })
}

function openDriver() {
  router.push({ name: 'driver_library' })
}

function goPrintOps() {
  router.push({ name: 'print_ops' })
}

function goUnc() {
  router.push({ name: 'unc_map' })
}

async function exportReport() {
  if (exporting.value) return
  exporting.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await api.exportReport()
    if (!res.ok) throw new Error(res.error || '导出失败')
    toast.value = `诊断报告已导出：${res.path || ''}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    exporting.value = false
  }
}

onMounted(boot)
onMounted(() => document.addEventListener('visibilitychange', onVisibilityChange))
onUnmounted(() => {
  stopMetricsPolling()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="dash">
    <section class="hero card">
      <div class="hero-text">
        <h1>本机打印环境</h1>
        <p>
          已安装 {{ counts.printers }} 台打印机<span v-if="counts.devices"> · 已发现 {{ counts.devices }} 台网络设备</span>
        </p>
      </div>
      <div class="hero-actions">
        <span v-if="demoMode" class="chip muted">浏览器预览 · 示例数据</span>
        <button class="btn secondary" :disabled="loading" @click="refreshPrinters">
          <AppIcon name="refresh" :size="15" />
          {{ loading ? '读取中…' : '刷新本机打印机' }}
        </button>
        <button class="btn primary" :disabled="scanning" @click="scanLan">
          <AppIcon name="search" :size="15" />
          {{ scanning ? '扫描中…' : '扫描局域网' }}
        </button>
      </div>
    </section>

    <div class="machine-grid">
      <section class="card machine-card">
        <div class="machine-head">
          <button class="machine-toggle" :aria-expanded="hardwareOpen" @click="toggleHardware">
            <AppIcon class="chev" :class="{ open: hardwareOpen }" name="chevron" :size="13" />
            <AppIcon name="pulse" :size="15" />
            <h3>电脑硬件</h3>
            <span v-if="demoMode" class="chip muted">示例数据</span>
            <span v-else-if="machineAt" class="chip muted">{{ machineAt }}</span>
          </button>
          <button class="btn ghost small" :disabled="machineLoading" @click="refreshMachine(true)">
            <AppIcon name="refresh" :size="13" />
            {{ machineLoading ? '采集中…' : '刷新' }}
          </button>
        </div>

        <p v-if="!hardwareOpen" class="machine-summary">{{ hardwareSummary }}</p>

        <template v-if="hardwareOpen">
          <p v-if="machineError" class="machine-error">{{ machineError }}</p>

          <p v-if="machineLoading && !hardware" class="hint">正在采集硬件信息…</p>

          <div v-if="hardware?.ok" class="machine-body">
          <p v-if="metricsError" class="machine-error">
            {{ metricsError }}<span v-if="metricsAt">（保留 {{ metricsAt }} 的数值）</span>
          </p>

          <div class="metric">
            <div class="metric-line">
              <span class="metric-label">CPU</span>
              <span class="metric-value" :title="cpu?.name">{{ cpu?.name || '—' }}</span>
              <span class="metric-num">{{ cpuLoad === null ? '—' : `${cpuLoad}%` }}</span>
            </div>
            <span class="bar"><span :style="{ width: `${cpuLoad || 0}%` }" :class="loadCls(cpuLoad)" /></span>
            <div class="metric-sub">
              {{ cpu ? `${cpu.cores} 核 ${cpu.threads} 线程` : '—' }}
              <template v-if="cpu?.max_mhz"> · 基准 {{ (cpu.max_mhz / 1000).toFixed(1) }} GHz</template>
            </div>
          </div>

          <div class="metric">
            <div class="metric-line">
              <span class="metric-label">内存</span>
              <span class="metric-value">{{ memory ? `${fmtBytes(memory.used)} / ${fmtBytes(memory.total)}` : '—' }}</span>
              <span class="metric-num">{{ memory ? `${memory.percent}%` : '—' }}</span>
            </div>
            <span class="bar"><span :style="{ width: `${memory?.percent || 0}%` }" :class="loadCls(memory?.percent)" /></span>
            <div class="metric-sub">{{ memory ? `可用 ${fmtBytes(memory.free)}` : '—' }}</div>
          </div>

          <div class="metric">
            <div class="metric-line">
              <span class="metric-label">磁盘</span>
              <span class="metric-value muted-value">{{ volumeRows.length }} 个分区</span>
            </div>
            <div v-for="vol in volumeRows" :key="vol.drive" class="vol-row">
              <span class="vol-drive">{{ vol.drive }}</span>
              <span class="vol-label" :title="vol.label">{{ vol.label || vol.fs || '本地磁盘' }}</span>
              <span class="vol-bar"><span :style="{ width: `${vol.percent}%` }" :class="loadCls(vol.percent)" /></span>
              <span class="vol-num">{{ vol.percent }}%</span>
              <span class="vol-free">剩余 {{ fmtBytes(vol.free) }} / {{ fmtBytes(vol.total) }}</span>
            </div>
            <p v-if="!volumeRows.length" class="machine-note">未读取到固定磁盘分区。</p>
          </div>

          <div class="metric">
            <div class="metric-line">
              <span class="metric-label">打印</span>
              <span class="metric-value">
                {{ printStatus?.spooler?.status === 'Running' ? '后台服务正常' : '后台服务未运行或未知' }}
              </span>
              <span class="metric-num">{{ printStatus?.job_count ?? '—' }} 个作业</span>
            </div>
            <div class="metric-sub">
              Spooler {{ printStatus?.spooler?.status || '未知' }}
              <template v-if="printStatus?.spooler?.start"> · 启动类型 {{ printStatus.spooler.start }}</template>
              <template v-if="metricsAt"> · 采集于 {{ metricsAt }}</template>
            </div>
            <div class="port-chips">
              <span
                v-for="(opened, port) in (printStatus?.ports || {})"
                :key="port"
                class="chip"
                :class="opened ? 'pass' : 'muted'"
              >
                {{ port }} {{ opened ? '监听' : '未监听' }}
              </span>
              <span v-if="!printStatus" class="chip muted">端口状态未采集</span>
            </div>
            <p
              v-if="lastPrintEvent"
              class="machine-note"
              :class="{ 'event-fail': lastPrintEventFail }"
            >
              最近事件：{{ lastPrintEvent.time }} · {{ lastPrintEvent.message }}
            </p>
          </div>

          <dl class="spec">
            <div><dt>整机</dt><dd>{{ computerText }}</dd></div>
            <div><dt>主板</dt><dd>{{ boardText }}</dd></div>
            <div><dt>显卡</dt><dd>{{ gpuText }}</dd></div>
            <div><dt>系统</dt><dd>{{ osText }}</dd></div>
            <div>
              <dt>开机</dt>
              <dd>
                {{ fmtUptime(hardware.os?.uptime_seconds) }}
                <span v-if="hardware.os?.boot_time" class="muted"> · {{ hardware.os.boot_time }}</span>
              </dd>
            </div>
          </dl>
          <p class="machine-note">
            温度、风扇转速、电池健康度需要厂商驱动或管理员接口，本工具未采集，不显示估算值。
          </p>
        </div>
          <p v-else-if="!machineLoading" class="hint">{{ machineError || '尚未采集到硬件信息。' }}</p>
        </template>
      </section>

      <section class="card machine-card">
        <div class="machine-head">
          <button class="machine-toggle" :aria-expanded="networkOpen" @click="toggleNetwork">
            <AppIcon class="chev" :class="{ open: networkOpen }" name="chevron" :size="13" />
            <AppIcon name="share" :size="15" />
            <h3>网络信息</h3>
            <span v-if="network?.ok" class="chip" :class="online ? 'pass' : 'muted'">{{ online ? '已联网' : '未联网' }}</span>
            <span v-else class="chip muted">{{ machineLoading ? '采集中' : '未采集' }}</span>
          </button>
          <button class="btn ghost small" :disabled="machineLoading" @click="refreshMachine(true)">
            <AppIcon name="refresh" :size="13" />
            {{ machineLoading ? '采集中…' : '刷新' }}
          </button>
        </div>

        <p v-if="!networkOpen" class="machine-summary">{{ networkSummary }}</p>

        <template v-if="networkOpen">
          <p v-if="machineError" class="machine-error">{{ machineError }}</p>

          <p v-if="machineLoading && !network" class="hint">正在采集网络信息…</p>

          <div v-if="network?.ok" class="machine-body">
          <div class="net-summary">
            <span><b>主机名</b>{{ network.hostname || '—' }}</span>
            <span><b>网络位置</b>{{ locationText }}</span>
            <span><b>Wi-Fi</b>{{ wifiText }}</span>
            <span><b>网卡</b>{{ network.counts?.up || 0 }} / {{ network.counts?.total || 0 }} 已连接</span>
          </div>

          <div v-for="ad in adapterRows" :key="ad.name" class="adapter">
            <div class="adapter-head">
              <span class="adapter-name">{{ ad.name }}</span>
              <span class="chip" :class="ad.status.toLowerCase() === 'up' ? 'pass' : 'muted'">
                {{ statusLabel(ad.status) }}
              </span>
              <span v-if="ad.virtual" class="chip muted">虚拟</span>
              <span class="adapter-desc" :title="ad.description">{{ ad.description || '—' }}</span>
            </div>
            <div class="adapter-kv">
              <span><b>IPv4</b>{{ ad.ipv4.join('、') || '—' }}</span>
              <span><b>IPv6</b>{{ ad.ipv6.join('、') || '—' }}</span>
              <span><b>网关</b>{{ ad.gateway.join('、') || '—' }}</span>
              <span><b>DNS</b>{{ ad.dns.join('、') || '—' }}</span>
              <span><b>MAC</b>{{ ad.mac || '—' }}</span>
              <span><b>速率</b>{{ ad.speed || '—' }}</span>
              <span><b>DHCP</b>{{ ad.dhcp ? '已启用' : '未启用' }}</span>
            </div>
          </div>
          <p v-if="!adapterRows.length" class="machine-note">没有读取到网卡。</p>

          <div class="neighbor-block">
            <div class="neighbor-head">
              <span>邻居设备（当前网段 ARP 表）</span>
              <span>共 {{ network.neighbors?.length || 0 }} 条</span>
            </div>
            <div v-if="neighborRows.length" class="neighbor-table">
              <div class="nb-row nb-head">
                <span>IP</span><span>MAC</span><span>状态</span><span>网卡</span>
              </div>
              <div v-for="nb in neighborRows" :key="nb.ip + nb.mac" class="nb-row">
                <span class="mono">{{ nb.ip }}</span>
                <span class="mono">{{ nb.mac }}</span>
                <span class="muted">{{ nb.state || '—' }}</span>
                <span class="muted">{{ nb.adapter || '—' }}</span>
              </div>
            </div>
            <p v-else class="machine-note">当前网段没有可用邻居记录。</p>
            <p v-if="(network.neighbors?.length || 0) > neighborRows.length" class="machine-note">
              仅显示前 {{ neighborRows.length }} 条；邻居表随流量变化，长期未通信的地址会消失。
            </p>
          </div>
        </div>
          <p v-else-if="!machineLoading" class="hint">{{ machineError || '尚未采集到网络信息。' }}</p>
        </template>
      </section>
    </div>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>本机打印机</h3>
          <p>来自 Windows 打印队列；点击“接入”进入打印工作台并预填目标。</p>
        </div>
        <span class="count">{{ printers.length }} 台</span>
      </div>

      <div v-if="printers.length" class="table">
        <div class="tr thead">
          <span class="c-check"></span>
          <span>名称</span>
          <span>驱动</span>
          <span>端口</span>
          <span>共享</span>
          <span></span>
        </div>
        <div
          v-for="item in printers"
          :key="item.name"
          class="tr"
          :class="{ selected: selectedPrinter === item.name }"
          @click="selectedPrinter = item.name"
        >
          <span class="c-check">
            <span class="dot" :class="{ on: selectedPrinter === item.name }" />
          </span>
          <span class="c-name">{{ item.name }}</span>
          <span class="muted">{{ item.driver || '—' }}</span>
          <span class="mono">{{ item.port || '—' }}</span>
          <span class="muted">
            {{ item.shared ? `已共享 ${item.share_name || ''}` : '未共享' }}
          </span>
          <span class="row-actions">
            <button class="btn ghost small" @click.stop="connectPrinter(item)">接入</button>
          </span>
        </div>
      </div>
      <p v-else-if="!loading" class="hint">
        没有读取到本机打印机。可在打印工作台手动添加，或到驱动库安装驱动。
      </p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>局域网设备</h3>
          <p>勾选多台后可批量接入；只对已发现设备/已枚举共享执行，不自动装驱动。置信度来自端口、共享与 SSDP 证据。</p>
        </div>
        <span class="count">{{ devices.length }} 台 · 已选 {{ selectedDevices.size }}</span>
      </div>

      <div v-if="devices.length" class="table">
        <div class="tr thead">
          <span class="c-check"></span>
          <span>IP</span>
          <span>置信度</span>
          <span>端口</span>
          <span>共享 / 证据</span>
          <span></span>
        </div>
        <div
          v-for="item in devices"
          :key="item.ip + (item.source || '')"
          class="tr"
          :class="{ selected: selectedDevices.has(item.ip) }"
          @click="toggleDevice(item.ip)"
        >
          <span class="c-check">
            <span class="check" :class="{ on: selectedDevices.has(item.ip) }">
              <AppIcon v-if="selectedDevices.has(item.ip)" name="check" :size="11" />
            </span>
          </span>
          <span class="mono">{{ item.ip }}</span>
          <span>
            <span v-if="typeof item.confidence === 'number'" class="chip" :class="confidenceCls(item.confidence)">
              {{ item.confidence_label || '可信度' }} {{ item.confidence }}
            </span>
            <span v-else class="muted">{{ item.source || '—' }}</span>
          </span>
          <span class="mono">{{ (item.ports || []).join('、') || '无' }}</span>
          <span class="muted">
            <template v-if="(item.print_shares || []).length">
              {{ (item.print_shares || []).slice(0, 3).join('、') }}
            </template>
            <template v-else-if="item.needs_credentials">枚举被拒，可能需要凭据</template>
            <template v-else-if="(item.evidence || []).length">
              {{ (item.evidence || []).slice(0, 2).join('；') }}
            </template>
            <template v-else>{{ item.share_error || item.server || '—' }}</template>
          </span>
          <span class="row-actions">
            <button class="btn ghost small" @click.stop="connectDevice(item)">接入</button>
          </span>
        </div>
      </div>
      <p v-else class="hint">
        尚未扫描。点右上角“扫描局域网”，约 10–30 秒。
      </p>
    </section>

    <section class="footer card">
      <div class="selection">
        <span v-if="selectedPrinter">已选打印机：{{ selectedPrinter }}</span>
        <span v-else>未选择本机打印机</span>
      </div>
      <div class="footer-actions">
        <button class="btn ghost" @click="goPrintOps">
          <AppIcon name="grid" :size="15" />
          打印运维
        </button>
        <button class="btn ghost" @click="goUnc">
          <AppIcon name="share" :size="15" />
          UNC 映射
        </button>
        <button class="btn ghost" :disabled="exporting" @click="exportReport">
          <AppIcon name="file" :size="15" />
          {{ exporting ? '导出中…' : '导出诊断报告' }}
        </button>
        <button class="btn secondary" :disabled="!selectedPrinter" @click="connectSelectedPrinter">
          接入勾选打印机
        </button>
        <button
          class="btn primary"
          :disabled="!selectedDevices.size || batchRunning"
          @click="confirmBatch = true"
        >
          <AppIcon name="printer" :size="15" />
          {{ batchRunning ? '接入中…' : `安装勾选（${selectedDevices.size} 台）` }}
        </button>
        <button class="btn ghost" @click="openStudio">
          <AppIcon name="pulse" :size="15" />
          打印工作台
        </button>
        <button class="btn ghost" @click="openDriver">
          <AppIcon name="disc" :size="15" />
          驱动库
        </button>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmBatch"
      title="批量接入打印机"
      confirm-text="开始接入"
      @cancel="confirmBatch = false"
      @confirm="runBatch"
    >
      <p>将接入 {{ selectedDevices.size }} 台设备：</p>
      <ul>
        <li v-for="ip in [...selectedDevices]" :key="ip">{{ ip }}</li>
      </ul>
      <p class="muted">
        只对已发现设备/已枚举共享执行；逐台执行，失败继续；不自动安装驱动；首次可能弹一次 UAC。
      </p>
    </AppModal>

    <AppModal
      v-if="batchResult"
      wide
      title="批量接入结果"
      confirm-text="关闭"
      @cancel="batchResult = null"
      @confirm="batchResult = null"
    >
      <div class="result-summary">
        <span class="chip pass">成功 {{ batchResult.summary.success || 0 }}</span>
        <span class="chip warn">需要凭据 {{ batchResult.summary.need_credentials || 0 }}</span>
        <span class="chip warn">权限不足 {{ batchResult.summary.permission_denied || 0 }}</span>
        <span class="chip fail">共享不存在 {{ batchResult.summary.share_not_found || 0 }}</span>
        <span class="chip fail">SMB 不兼容 {{ batchResult.summary.smb_incompatible || 0 }}</span>
        <span class="chip fail">账号锁定 {{ batchResult.summary.account_locked || 0 }}</span>
        <span class="chip fail">防火墙拦截 {{ batchResult.summary.firewall_blocked || 0 }}</span>
        <span class="chip warn">驱动缺失 {{ batchResult.summary.driver_missing || 0 }}</span>
        <span class="chip fail">不可达 {{ batchResult.summary.unreachable || 0 }}</span>
        <span class="chip fail">其他失败 {{ batchResult.summary.failed || 0 }}</span>
      </div>
      <div class="result-list">
        <div v-for="item in batchResult.results" :key="item.label + item.status" class="result-row">
          <span class="chip" :class="statusCls(item.status)">
            {{ item.status_label || item.status }}
          </span>
          <code>{{ item.label }}</code>
          <span class="reason">{{ item.reason }}</span>
          <p v-if="item.advice" class="advice">→ {{ item.advice }}</p>
        </div>
      </div>
    </AppModal>
  </div>
</template>

<style scoped>
.dash {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 20px 24px;
}
.hero-text h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}
.hero-text p {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.hero-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.block {
  padding: 16px 20px;
}
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.block h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.block-head p {
  margin: 5px 0 0;
  font-size: 11px;
  color: var(--text-muted);
}
.count {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}
.table {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  grid-template-columns: 30px minmax(180px, 1.4fr) minmax(150px, 1fr) minmax(120px, 0.8fr) minmax(140px, 1fr) 70px;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 5px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
  cursor: pointer;
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
  cursor: default;
}
.tr.selected {
  background: var(--primary-soft);
}
.tr:hover:not(.thead) {
  background: var(--card-hover);
}
.c-name {
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.mono {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.muted {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dot {
  display: block;
  width: 8px;
  height: 8px;
  margin: 0 auto;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  background: transparent;
}
.dot.on {
  background: var(--primary);
  border-color: var(--primary);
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
.row-actions {
  display: flex;
  justify-content: flex-end;
}
.hint {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 18px;
  flex-wrap: wrap;
}
.selection {
  font-size: 11px;
  color: var(--text-muted);
  min-width: 220px;
}
.footer-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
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
.result-summary {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.result-list {
  max-height: 360px;
  overflow-y: auto;
}
.result-row {
  display: grid;
  grid-template-columns: 88px minmax(170px, 1fr) minmax(160px, 1.2fr);
  gap: 8px;
  align-items: center;
  padding: 6px 0;
  border-top: 1px solid var(--divider);
  font-size: 12px;
}
.result-row code {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-secondary);
  word-break: break-all;
}
.result-row .reason {
  font-size: 11px;
  color: var(--text-muted);
  word-break: break-all;
}
.result-row .advice {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-secondary);
}

/* ---------------------------------------------------------- 硬件 / 网络卡片 */
.machine-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  align-items: start;
}
.machine-card {
  padding: 16px 20px;
  min-width: 0;
}
.machine-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.machine-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  margin: 0;
  padding: 2px 4px 2px 0;
  border: 0;
  border-radius: 6px;
  background: none;
  color: var(--text-secondary);
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.machine-toggle:hover {
  color: var(--text);
}
.machine-toggle:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}
.machine-toggle h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
}
.machine-toggle .chip {
  font-size: 10px;
}
.machine-toggle .chev {
  flex: none;
  color: var(--text-muted);
  transform: rotate(180deg);
  transition: transform 0.15s ease;
}
.machine-toggle .chev.open {
  transform: rotate(-90deg);
}
.machine-summary {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.machine-body {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.metric {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}
.metric-line {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 12px;
  min-width: 0;
}
.metric-label {
  flex: none;
  width: 40px;
  font-size: 11px;
  color: var(--text-muted);
}
.metric-value {
  flex: 1;
  min-width: 0;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.muted-value {
  font-weight: 500;
  color: var(--text-muted);
}
.metric-num {
  flex: none;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  color: var(--text-secondary);
}
.bar,
.vol-bar {
  display: block;
  height: 6px;
  border-radius: 3px;
  background: var(--surface-alt);
  overflow: hidden;
}
.bar > span,
.vol-bar > span {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--primary);
  transition: width 0.4s ease;
}
.bar > span.warm,
.vol-bar > span.warm {
  background: var(--warn);
}
.bar > span.hot,
.vol-bar > span.hot {
  background: var(--fail);
}
.metric-sub {
  font-size: 11px;
  color: var(--text-muted);
}
.port-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.port-chips .chip {
  font-size: 10px;
}
.vol-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 34px auto;
  align-items: center;
  gap: 8px;
  font-size: 11px;
}
.vol-drive {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-weight: 600;
  color: var(--text-secondary);
}
.vol-label {
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.vol-num {
  text-align: right;
  color: var(--text-secondary);
}
.vol-free {
  font-size: 10px;
  color: var(--text-muted);
  white-space: nowrap;
}
.spec {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.spec > div {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr);
  gap: 8px;
  font-size: 11px;
}
.spec dt {
  color: var(--text-muted);
}
.spec dd {
  margin: 0;
  color: var(--text-secondary);
  word-break: break-word;
}
.machine-note {
  margin: 0;
  font-size: 10px;
  color: var(--text-muted);
  line-height: 1.6;
}
.machine-note.event-fail {
  color: var(--warn);
}
.machine-error {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--warn);
  line-height: 1.6;
}
.net-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  font-size: 11px;
  color: var(--text-secondary);
}
.net-summary b {
  font-weight: 500;
  color: var(--text-muted);
  margin-right: 5px;
}
.adapter {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 10px;
  border: 1px solid var(--divider);
  border-radius: 8px;
  min-width: 0;
}
.adapter-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  flex-wrap: wrap;
  min-width: 0;
}
.adapter-name {
  font-weight: 600;
  white-space: nowrap;
}
.adapter-head .chip {
  font-size: 10px;
}
.adapter-desc {
  flex: 1;
  min-width: 0;
  font-size: 10px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.adapter-kv {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 3px 12px;
  font-size: 10px;
  color: var(--text-secondary);
}
.adapter-kv span {
  overflow-wrap: anywhere;
}
.adapter-kv b {
  font-weight: 500;
  color: var(--text-muted);
  margin-right: 5px;
}
.neighbor-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.neighbor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.neighbor-table {
  border: 1px solid var(--divider);
  border-radius: 8px;
  overflow: hidden;
}
.nb-row {
  display: grid;
  grid-template-columns: minmax(88px, 1fr) minmax(108px, 1.1fr) 48px minmax(56px, 0.8fr);
  gap: 8px;
  padding: 4px 8px;
  font-size: 11px;
  border-top: 1px solid var(--divider);
}
.nb-row:first-child {
  border-top: 0;
}
.nb-head {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 10px;
}
@media (max-width: 1180px) {
  .machine-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
