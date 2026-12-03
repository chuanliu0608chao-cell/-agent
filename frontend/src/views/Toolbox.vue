<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface LanHostRow {
  ip: string
  hostname: string
  mac: string
  shares: string[]
}

interface Device {
  ip: string
  source?: string
  ports?: number[]
  sources?: string[]
  services?: string[]
  server?: string
  print_shares?: string[]
  needs_credentials?: boolean
  share_error?: string
  confidence?: number
  confidence_label?: string
  evidence?: string[]
}

function confidenceCls(value?: number): string {
  if (typeof value !== 'number') return 'muted'
  if (value >= 70) return 'pass'
  if (value >= 40) return 'warn'
  return 'muted'
}

interface Supply {
  name?: string
  description?: string
  percent?: number
  state?: string
}

interface SuppliesResult {
  ok: boolean
  host?: string
  name?: string
  descr?: string
  serial?: string
  pages?: number
  supplies?: Supply[]
  note?: string
  error?: string
}

interface DriverEntry {
  published: string
  original?: string
  provider?: string
  version?: string
  class?: string
  remove_command?: string
}

const router = useRouter()
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)

const mobile = ref({ port: '17800', token: '', printer: '', running: false, urls: [] as string[], qr: '' })
const devices = ref<Device[]>([])
const snmp = ref({ host: '', community: 'public' })
const supplies = ref<SuppliesResult | null>(null)
const cred = ref({ host: '', share: '', username: '', password: '' })
const credResult = ref<{ target?: string; reachable?: boolean; commands?: string[] } | null>(null)
const drivers = ref<DriverEntry[]>([])
const netTarget = ref('')
const netResult = ref<Record<string, any> | null>(null)
const evidencePath = ref('')
const confirm = ref<{ title: string; text: string; danger: boolean; run: () => void } | null>(null)

const printDrivers = computed(() =>
  drivers.value.filter((entry) => {
    const cls = String(entry.class || '')
    return !cls || cls.toLowerCase().includes('print') || cls.includes('打印')
  }),
)

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function ask(title: string, text: string, run: () => void, danger = false) {
  confirm.value = { title, text, danger, run }
}

async function runConfirm() {
  const action = confirm.value
  confirm.value = null
  action?.run()
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    toast.value = '已复制到剪贴板'
  } catch {
    toast.value = '复制失败，请手动选择文本复制'
  }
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
  await loadMobile()
}

// ---------------------------------------------------------------- 手机扫码
async function loadMobile() {
  try {
    const res = await call<{ running: boolean; port?: number; urls?: string[] }>('web_print_status')
    mobile.value.running = Boolean(res.running)
    mobile.value.urls = res.urls || []
    if (mobile.value.running && mobile.value.urls.length) {
      await loadQr(mobile.value.urls[0])
    } else {
      mobile.value.qr = ''
    }
  } catch {
    mobile.value.running = false
  }
}

async function loadQr(url: string) {
  try {
    const res = await call<{ ok: boolean; data_url?: string }>('qr_png', url)
    mobile.value.qr = res.ok ? res.data_url || '' : ''
  } catch {
    mobile.value.qr = ''
  }
}

async function startMobile() {
  busy.value = '启动手机打印'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'web_print_start', Number(mobile.value.port) || 17800,
      mobile.value.token.trim(), mobile.value.printer.trim(),
    )
    if (!res.ok) throw new Error(res.error || '启动失败')
    toast.value = res.message || '手机打印页已启动'
    await loadMobile()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function stopMobile() {
  try {
    await call('web_print_stop')
    await loadMobile()
    toast.value = '手机打印页已停止'
  } catch (err) {
    error.value = msg(err)
  }
}

// ---------------------------------------------------------------- 局域网发现
async function scanLan() {
  busy.value = '扫描局域网'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; devices?: Device[]; error?: string }>('discover_printers')
    if (!res.ok) throw new Error(res.error || '扫描失败')
    devices.value = res.devices || []
    toast.value = `发现 ${devices.value.length} 台设备（只读，不连接）`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

// ---------------------------------------------------------------- SNMP
async function loadIps() {
  try {
    const res = await call<{ ok: boolean; ips: string[]; error?: string }>('local_printer_ips')
    if (!res.ok || !res.ips.length) throw new Error(res.error || '本机打印机端口中没有 TCP/IP 地址')
    snmp.value.host = res.ips[0]
    toast.value = `已载入 ${res.ips.length} 个 IP，填入第一个`
  } catch (err) {
    error.value = msg(err)
  }
}

async function collectSnmp() {
  if (!snmp.value.host.trim()) {
    error.value = '请先填写打印机 IP'
    return
  }
  busy.value = '采集耗材'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<SuppliesResult>('snmp_supplies', snmp.value.host.trim(), snmp.value.community.trim())
    supplies.value = res
    if (!res.ok) error.value = res.error || '采集失败'
    else toast.value = '采集完成'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

// ---------------------------------------------------------------- 凭据
async function testUnc() {
  if (!cred.value.host.trim()) {
    error.value = '请先填写主机'
    return
  }
  busy.value = '测试 UNC'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<any>('credential_guide', cred.value.host.trim(), cred.value.share.trim())
    credResult.value = res
    toast.value = res.reachable ? '目标可达' : '目标不可达'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function saveCred() {
  if (!cred.value.host.trim() || !cred.value.username.trim() || !cred.value.password) {
    error.value = '请填写主机、用户名与密码'
    return
  }
  ask('写入凭据',
    `主机：${cred.value.host}\n用户名：${cred.value.username}\n\n密码只在本次写入中使用，程序不保存、不写日志、不进证据包。`,
    async () => {
      busy.value = '写入凭据'
      error.value = ''
      toast.value = ''
      try {
        const res = await call<{ ok: boolean; message?: string; error?: string }>(
          'save_credential', cred.value.host.trim(), cred.value.username.trim(), cred.value.password,
        )
        cred.value.password = ''
        if (!res.ok) throw new Error(res.error || '写入失败')
        toast.value = res.message || '凭据已写入本机凭据管理器'
      } catch (err) {
        error.value = msg(err)
      } finally {
        busy.value = ''
      }
    })
}

function removeCred() {
  if (!cred.value.host.trim()) {
    error.value = '请先填写主机'
    return
  }
  ask('清除凭据', `将从本机凭据管理器删除主机「${cred.value.host}」的凭据。`, async () => {
    try {
      const res = await call<{ ok: boolean; message?: string; error?: string }>(
        'remove_credential', cred.value.host.trim(),
      )
      if (!res.ok) throw new Error(res.error || '清除失败')
      toast.value = res.message || '凭据已删除'
    } catch (err) {
      error.value = msg(err)
    }
  }, true)
}

async function openCredMgr() {
  try {
    const res = await call<{ ok: boolean; error?: string }>('open_credential_manager')
    if (!res.ok) throw new Error(res.error || '打开失败')
  } catch (err) {
    error.value = msg(err)
  }
}

// ---------------------------------------------------------------- 驱动残留
async function listDrivers() {
  busy.value = '列出驱动包'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; entries?: DriverEntry[]; error?: string }>(
      'list_driver_packages',
    )
    if (!res.ok) throw new Error(res.error || '列出失败')
    drivers.value = res.entries || []
    toast.value = `共 ${drivers.value.length} 个驱动包，其中打印类 ${printDrivers.value.length} 个`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function removeDriver(entry: DriverEntry) {
  ask('卸载驱动包（单条）',
    `发布名称：${entry.published}\n原始名称：${entry.original || ''}\n提供程序：${entry.provider || ''}\n版本：${entry.version || ''}\n\n` +
    '执行会弹出管理员授权（UAC）。驱动正被使用时删除会失败，删除后相关打印机需要重装驱动。',
    async () => {
      busy.value = '卸载驱动'
      error.value = ''
      toast.value = ''
      try {
        const res = await call<{ ok: boolean; result?: string; verify?: string; error?: string }>(
          'remove_driver_package', entry.published,
        )
        if (!res.ok) throw new Error(res.error || '卸载失败')
        toast.value = `${entry.published}：${res.verify || res.result || '已执行'}`
        await listDrivers()
      } catch (err) {
        error.value = msg(err)
      } finally {
        busy.value = ''
      }
    }, true)
}

// ---------------------------------------------------------------- 跨网段
async function checkNet() {
  if (!netTarget.value.trim()) {
    error.value = '请填写目标 IP 或主机名'
    return
  }
  busy.value = '检测跨网段'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<Record<string, any>>('network_check', netTarget.value.trim())
    netResult.value = res
    if (!res.ok) error.value = res.error || '检测失败'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function exportEvidence() {
  busy.value = '导出证据包'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('export_evidence')
    if (!res.ok) throw new Error(res.error || '导出失败')
    evidencePath.value = res.path || ''
    toast.value = '证据包已导出'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function openSuggestion(url: string) {
  try {
    await call('open_driver_url', url)
  } catch (err) {
    error.value = msg(err)
  }
}

// ---------------------------------------------------------------- 系统维护
interface ToolAction {
  id: string
  name: string
  risk: string
  description: string
  reversible: boolean
  security_impact?: string
}

interface ToolSnapshot {
  spooler: Record<string, any>
  printers: any[]
  jobs: any[]
  drivers: any[]
  adapters: any[]
  ip: any[]
  prefix?: string
}

const MAINT_IDS = [
  'spooler_start', 'spooler_stop', 'purge_spool_files',
  'clear_all_printers', 'restore_printers',
  'clear_printer_connections', 'remove_thirdparty_drivers',
]

const PANELS = [
  { key: 'printers', label: '设备和打印机' },
  { key: 'devices', label: '打印管理控制台' },
  { key: 'network', label: '网络连接' },
  { key: 'services', label: '服务管理器' },
]

const toolSnap = ref<ToolSnapshot | null>(null)
const toolActions = ref<ToolAction[]>([])
const toolBusy = ref('')
const toolError = ref('')
const fallbackInfo = ref<{
  action?: string
  reason_code?: string
  reason_label?: string
  fallback?: { id: string; label: string; note?: string }[]
  manual_command?: string
} | null>(null)
const toolLog = ref<{ time: string; text: string; ok: boolean }[]>([])
const ipForm = ref({ adapter: '', ip: '', mask: '255.255.255.0', gateway: '', dns: '' })
const ipPlan = ref<Record<string, any> | null>(null)
const lanPrefix = ref('')
const lanHosts = ref<LanHostRow[]>([])
const pingHost = ref('')
const pingOut = ref('')

const maintActions = computed(() => toolActions.value.filter((item) => MAINT_IDS.includes(item.id)))

function logTool(text: string, ok: boolean) {
  toolLog.value.unshift({ time: new Date().toLocaleTimeString(), text, ok })
  if (toolLog.value.length > 20) toolLog.value.pop()
}

async function loadToolbox() {
  toolBusy.value = '读取系统状态'
  toolError.value = ''
  try {
    const res = await call<ToolSnapshot & { ok: boolean; error?: string }>('toolbox_snapshot')
    if (!res.ok) throw new Error(res.error || '读取失败')
    toolSnap.value = res
    lanPrefix.value = lanPrefix.value || res.prefix || ''
    if (!ipForm.value.adapter && res.adapters?.length) {
      ipForm.value.adapter = res.adapters[0].Name || res.adapters[0].name || ''
    }
    if (!toolActions.value.length) {
      const list = await call<{ ok: boolean; items?: ToolAction[]; error?: string }>('toolbox_actions')
      if (list.ok) toolActions.value = list.items || []
    }
  } catch (err) {
    toolError.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

function runTool(action: ToolAction) {
  ask(action.name,
    `${action.description}\n\n风险：${action.risk} · ${action.reversible ? '可回滚' : '不可回滚'}` +
    `${action.security_impact ? '\n安全影响：' + action.security_impact : ''}\n\n执行将弹出管理员授权（UAC）。`,
    async () => {
      toolBusy.value = action.name
      toolError.value = ''
      try {
        const res = await call<{
          ok: boolean
          title?: string
          detail?: string
          error?: string
          reason_code?: string
          reason_label?: string
          fallback?: { id: string; label: string; note?: string }[]
          manual_command?: string
        }>('toolbox_run', action.id)
        if (!res.ok) {
          fallbackInfo.value = {
            action: action.name,
            reason_code: res.reason_code,
            reason_label: res.reason_label,
            fallback: res.fallback,
            manual_command: res.manual_command,
          }
          throw new Error(res.error || res.reason_label || res.detail || '执行失败')
        }
        fallbackInfo.value = null
        logTool(`${action.name}：${res.detail || res.title || '完成'}`, true)
        toast.value = `${action.name} 已执行`
        await loadToolbox()
      } catch (err) {
        logTool(`${action.name}：${msg(err)}`, false)
        toolError.value = msg(err)
      } finally {
        toolBusy.value = ''
      }
    }, action.risk !== 'low')
}

async function openPanel(key: string) {
  try {
    const res = await call<{ ok: boolean; error?: string }>('toolbox_open_panel', key)
    if (!res.ok) throw new Error(res.error || '打开失败')
  } catch (err) {
    toolError.value = msg(err)
  }
}

async function planIp() {
  toolBusy.value = '生成 IP 计划'
  toolError.value = ''
  ipPlan.value = null
  try {
    const res = await call<{ ok: boolean; plan?: Record<string, any>; error?: string }>(
      'toolbox_ip_plan', ipForm.value.adapter, ipForm.value.ip,
      ipForm.value.mask, ipForm.value.gateway, ipForm.value.dns,
    )
    if (!res.ok) throw new Error(res.error || '生成失败')
    ipPlan.value = res.plan || null
  } catch (err) {
    toolError.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

function applyIp() {
  if (!ipPlan.value) return
  ask('应用静态 IP',
    `网卡：${ipPlan.value.adapter}\nIP：${ipPlan.value.ip}/${ipPlan.value.prefix_len}\n` +
    `网关：${ipPlan.value.gateway || '无'}\nDNS：${(ipPlan.value.dns || []).join('、') || '无'}\n\n` +
    '会先移除该网卡的现有 IPv4 地址与路由，再写入新配置。网络会短暂中断，可用「恢复 DHCP」回退。',
    async () => {
      toolBusy.value = '应用静态 IP'
      toolError.value = ''
      try {
        const res = await call<{ ok: boolean; detail?: string; error?: string }>(
          'toolbox_apply_ip', ipForm.value.adapter, ipForm.value.ip,
          ipForm.value.mask, ipForm.value.gateway, ipForm.value.dns,
        )
        if (!res.ok) throw new Error(res.error || res.detail || '应用失败')
        logTool(`静态 IP：${res.detail || '已应用'}`, true)
        toast.value = '静态 IP 已应用'
        ipPlan.value = null
        await loadToolbox()
      } catch (err) {
        logTool(`静态 IP：${msg(err)}`, false)
        toolError.value = msg(err)
      } finally {
        toolBusy.value = ''
      }
    }, true)
}

function restoreDhcp() {
  if (!ipForm.value.adapter) {
    toolError.value = '请先选择网卡'
    return
  }
  ask('恢复 DHCP', `网卡「${ipForm.value.adapter}」将切回自动获取 IP，并清除手动 DNS。`, async () => {
    toolBusy.value = '恢复 DHCP'
    toolError.value = ''
    try {
      const res = await call<{ ok: boolean; detail?: string; error?: string }>(
        'toolbox_restore_dhcp', ipForm.value.adapter,
      )
      if (!res.ok) throw new Error(res.error || res.detail || '恢复失败')
      logTool(`恢复 DHCP：${res.detail || '已恢复'}`, true)
      toast.value = '已切回 DHCP'
      await loadToolbox()
    } catch (err) {
      logTool(`恢复 DHCP：${msg(err)}`, false)
      toolError.value = msg(err)
    } finally {
      toolBusy.value = ''
    }
  }, true)
}

async function scanAlive() {
  toolBusy.value = '网段扫描'
  toolError.value = ''
  lanHosts.value = []
  try {
    // 优先 lan_hosts（IP + 主机名/MAC/共享列）；接口缺失时回退 toolbox_scan_lan（仅 IP）
    const prefix = lanPrefix.value.trim()
    const res = await call<{ ok: boolean; hosts?: LanHostRow[]; prefix?: string; error?: string }>(
      'lan_hosts', prefix, 600, true,
    )
    if (res.ok && Array.isArray(res.hosts)) {
      if (res.prefix) lanPrefix.value = res.prefix
      lanHosts.value = res.hosts
      toast.value = `存活主机 ${lanHosts.value.length} 台（含主机名/MAC/共享）`
      return
    }
    const fallback = await call<{ ok: boolean; prefix?: string; hosts?: string[]; error?: string }>(
      'toolbox_scan_lan', prefix,
    )
    if (!fallback.ok) throw new Error(fallback.error || '扫描失败')
    lanPrefix.value = fallback.prefix || lanPrefix.value
    lanHosts.value = (fallback.hosts || []).map((ip) => ({ ip, hostname: '', mac: '', shares: [] }))
    toast.value = `存活主机 ${lanHosts.value.length} 台`
  } catch (err) {
    toolError.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

async function doPing() {
  if (!pingHost.value.trim()) {
    toolError.value = '请填写要 Ping 的主机'
    return
  }
  toolBusy.value = 'Ping'
  toolError.value = ''
  pingOut.value = ''
  try {
    const res = await call<{ ok: boolean; output?: string; error?: string }>(
      'toolbox_ping', pingHost.value.trim(), 4,
    )
    if (!res.ok) throw new Error(res.error || 'Ping 失败')
    pingOut.value = res.output || ''
  } catch (err) {
    toolError.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

function connectDevice(item: Device) {
  const share = (item.print_shares || [])[0]
  if (!share) return
  ask('接入共享打印机', `将连接 \\\\${item.ip}\\${share}。首次连接可能需要目标主机凭据。`, async () => {
    try {
      const res = await call<{ ok: boolean; message?: string; error?: string }>(
        'connect_discovered', item.ip, share,
      )
      if (!res.ok) throw new Error(res.error || '连接失败')
      toast.value = res.message || '已连接'
    } catch (err) {
      error.value = msg(err)
    }
  })
}

onMounted(boot)
</script>

<template>
  <div class="tb">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>这里的工具只做检测与指引；变更类操作（驱动卸载、凭据写入）均为单条确认后执行。</strong>
        <p>不批量、不把端口暴露到公网、不自动连接打印机。</p>
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      <span v-if="busy" class="chip create">{{ busy }}…</span>
      <button class="btn ghost small" @click="router.push({ name: 'cloud_print' })">
        <AppIcon name="printer" :size="14" />
        云打印方案
      </button>

      <button class="btn ghost small" @click="router.push({ name: 'external_tools' })">
        <AppIcon name="external" :size="14" />
        外部工具
      </button>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>手机扫码打印</h3>
          <p>服务端生成上传页；手机扫码上传 PDF 或图片，服务端打印。</p>
        </div>
        <div class="actions">
          <button v-if="mobile.running" class="btn secondary" @click="stopMobile">停止</button>
          <button v-else class="btn primary" :disabled="!!busy" @click="startMobile">
            <AppIcon name="printer" :size="15" />
            启动
          </button>
        </div>
      </div>
      <div class="row">
        <label>端口<input v-model="mobile.port" class="input short" /></label>
        <label>token<input v-model="mobile.token" class="input short" /></label>
        <label>打印机（可选）<input v-model="mobile.printer" class="input" /></label>
      </div>
      <div v-if="mobile.running && mobile.urls.length" class="mobile-live">
        <img v-if="mobile.qr" :src="mobile.qr" class="qr" alt="手机打印二维码" />
        <div class="mobile-url">
          <span>手机扫码或打开：</span>
          <code>{{ mobile.urls[0] }}</code>
          <button class="btn ghost small" @click="copyText(mobile.urls[0])">复制链接</button>
        </div>
      </div>
      <p v-else class="hint">启动后生成局域网 URL 和二维码；手机需与电脑同一网络。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>局域网打印机发现</h3>
          <p>SSDP + ARP + 9100/631/445 探测；开 445 的主机会枚举共享名，只读不连接。</p>
        </div>
        <button class="btn primary" :disabled="!!busy" @click="scanLan">
          <AppIcon name="search" :size="15" />
          扫描局域网
        </button>
      </div>
      <div v-if="devices.length" class="table">
        <div class="tr thead">
          <span>IP</span><span>置信度</span><span>端口 / 服务</span><span>共享 / 证据</span>
        </div>
        <div
          v-for="item in devices.slice(0, 30)"
          :key="item.ip + (item.sources || []).join('')"
          class="tr"
        >
          <span class="mono">{{ item.ip }}</span>
          <span>
            <span
              v-if="typeof item.confidence === 'number'"
              class="chip"
              :class="confidenceCls(item.confidence)"
            >
              {{ item.confidence_label || '可信度' }} {{ item.confidence }}
            </span>
            <span v-else class="muted">{{ item.source || '—' }}</span>
          </span>
          <span class="mono">
            {{ (item.ports || []).join('、') || '无' }}
            <template v-if="(item.services || []).length"> · {{ (item.services || []).join('、') }}</template>
          </span>
          <span>
            <template v-if="(item.print_shares || []).length">
              共享：{{ (item.print_shares || []).slice(0, 4).join('、') }}
            </template>
            <template v-else-if="item.needs_credentials">枚举被拒，可能需要凭据</template>
            <template v-else-if="(item.evidence || []).length">
              {{ (item.evidence || []).slice(0, 2).join('；') }}
            </template>
            <template v-else>{{ item.share_error || item.server || '—' }}</template>
            <button
              v-if="(item.print_shares || []).length"
              class="btn ghost small"
              @click.stop="connectDevice(item)"
            >
              接入
            </button>
          </span>
        </div>
      </div>
      <p v-else class="hint">尚未扫描。扫描约 10–30 秒（含共享名枚举）。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>耗材监控（SNMP）</h3>
          <p>纯只读采集型号、序列号、总页数与耗材余量；默认 community=public。</p>
        </div>
        <div class="actions">
          <button class="btn ghost" @click="loadIps">载入本机打印机 IP</button>
          <button class="btn primary" :disabled="!!busy" @click="collectSnmp">
            <AppIcon name="pulse" :size="15" />
            采集
          </button>
        </div>
      </div>
      <div class="row">
        <label>打印机 IP<input v-model="snmp.host" class="input" placeholder="192.168.1.50" /></label>
        <label>community<input v-model="snmp.community" class="input short" /></label>
      </div>
      <div v-if="supplies && supplies.ok" class="snmp">
        <div class="snmp-head">
          <strong>{{ supplies.name || supplies.host }}</strong>
          <span>{{ supplies.descr }}</span>
        </div>
        <div class="meta">
          <span>序列号 {{ supplies.serial || '—' }}</span>
          <span>总页数 {{ supplies.pages ?? '—' }}</span>
        </div>
        <div v-for="(s, idx) in supplies.supplies || []" :key="idx" class="supply">
          <span class="supply-name">{{ s.name || s.description || '耗材' }}</span>
          <span class="supply-bar">
            <span
              class="supply-fill"
              :class="{ low: (s.percent ?? 100) <= 20 }"
              :style="{ width: (s.percent ?? 0) + '%' }"
            />
          </span>
          <span class="supply-num">{{ s.percent ?? '—' }}%</span>
          <span class="chip" :class="s.state === '偏低' ? 'fail' : 'muted'">{{ s.state || '未知' }}</span>
        </div>
        <p class="hint">{{ supplies.note }}</p>
      </div>
      <p v-else-if="supplies && !supplies.ok" class="notice fail">{{ supplies.error }}</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>凭据助手</h3>
          <p>凭据写入本机凭据管理器（不落盘、不回显、不走提权）；写入后测试 UNC 验证。</p>
        </div>
        <button class="btn ghost" @click="openCredMgr">打开凭据管理器</button>
      </div>
      <div class="row">
        <label>主机<input v-model="cred.host" class="input" placeholder="192.168.1.10" /></label>
        <label>共享名<input v-model="cred.share" class="input" placeholder="HP404" /></label>
      </div>
      <div class="row">
        <label>用户名<input v-model="cred.username" class="input" /></label>
        <label>密码<input v-model="cred.password" type="password" class="input" /></label>
      </div>
      <div class="actions">
        <button class="btn primary" :disabled="!!busy" @click="saveCred">写入凭据</button>
        <button class="btn ghost" @click="removeCred">清除凭据</button>
        <button class="btn secondary" :disabled="!!busy" @click="testUnc">测试 UNC</button>
      </div>
      <div v-if="credResult" class="detail" :class="{ fail: !credResult.reachable }">
        <strong>{{ credResult.target }} · {{ credResult.reachable ? '可达' : '不可达' }}</strong>
        <div v-for="cmd in credResult.commands || []" :key="cmd" class="cmd">
          <code>{{ cmd }}</code>
          <button class="btn ghost small" @click="copyText(cmd)">复制</button>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>驱动残留清理</h3>
          <p>列出驱动包；单条确认后经 Helper 用 pnputil 卸载，不做批量。</p>
        </div>
        <button class="btn primary" :disabled="!!busy" @click="listDrivers">
          <AppIcon name="layers" :size="15" />
          列出驱动包
        </button>
      </div>
      <div v-if="printDrivers.length" class="table">
        <div class="tr thead">
          <span>发布名</span><span>原始名</span><span>提供程序</span><span>版本</span><span></span>
        </div>
        <div v-for="entry in printDrivers.slice(0, 20)" :key="entry.published" class="tr">
          <span class="mono">{{ entry.published }}</span>
          <span class="mono">{{ entry.original }}</span>
          <span class="muted">{{ entry.provider }}</span>
          <span class="muted">{{ entry.version }}</span>
          <span class="row-actions">
            <button class="btn ghost small" @click="copyText(entry.remove_command || '')">复制命令</button>
            <button class="btn danger small" :disabled="!!busy" @click="removeDriver(entry)">卸载</button>
          </span>
        </div>
      </div>
      <p v-else class="hint">点右上角“列出驱动包”。只展示打印类驱动。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>跨网段打印</h3>
          <p>检测目标是否同网段与端口；优先组网，不暴露 445/9100 到公网。</p>
        </div>
      </div>
      <div class="row">
        <label>目标 IP / 主机<input v-model="netTarget" class="input" /></label>
        <button class="btn secondary" :disabled="!!busy" @click="checkNet">检测连通性</button>
      </div>
      <div v-if="netResult" class="detail">
        <strong>
          {{ netResult.scope_label || (netResult.same_subnet ? '当前网段' : '跨网段') }} ·
          解析：{{ netResult.resolved || '—' }} ·
          开放端口：{{ (netResult.ports || []).join('、') || '无' }}
        </strong>
        <p v-if="netResult.elevation_hint" class="notice warn">
          同网段但打印常用端口均不可达：先用管理员权限核对本机防火墙入站规则，再确认打印机是否在线。
        </p>
        <ul v-if="(netResult.next_actions || []).length" class="next-actions">
          <li v-for="(action, idx) in netResult.next_actions" :key="idx">{{ action }}</li>
        </ul>
        <div class="links">
          <span>免费组网方案：</span>
          <button
            v-for="item in netResult.suggestions || []"
            :key="item.name"
            class="btn ghost small"
            @click="openSuggestion(item.url)"
          >
            {{ item.name }}
          </button>
        </div>
        <p v-if="(netResult.mesh || []).length" class="ok-text">
          已检测到组网客户端：{{ (netResult.mesh || []).map((m: any) => `${m.name}（${m.status}）`).join('、') }}
        </p>
        <p v-else class="hint">未检测到 Tailscale/ZeroTier 服务；可先安装后再组网。</p>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>证据包导出</h3>
          <p>诊断 JSON、脱敏配置、打印机/驱动/端口/服务/事件日志，打包为 zip，便于远程支持与留档。</p>
        </div>
        <button class="btn secondary" :disabled="!!busy" @click="exportEvidence">
          <AppIcon name="download" :size="15" />
          导出证据包
        </button>
      </div>
      <div v-if="evidencePath" class="detail">
        <span class="label">已导出</span>
        <code>{{ evidencePath }}</code>
      </div>
      <p v-else class="hint">需要先执行一次诊断；未诊断时会提示。</p>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>系统维护</h3>
          <p>Spooler 控制、打印对象清理与驱动卸载；全部走白名单动作，单项确认后经 Helper 提权执行。</p>
        </div>
        <div class="actions">
          <button class="btn ghost small" @click="router.push({ name: 'snapshots' })">快照管理</button>

          <button class="btn secondary" :disabled="!!toolBusy" @click="loadToolbox">
            <AppIcon name="refresh" :size="14" />
            {{ toolBusy === '读取系统状态' ? '读取中…' : '刷新状态' }}
          </button>
        </div>
      </div>

      <div v-if="toolSnap" class="snap">
        <div class="snap-row">
          <span>Spooler</span>
          <strong>{{ toolSnap.spooler?.status || '未知' }}</strong>
          <span class="muted">
            启动类型 {{ toolSnap.spooler?.start || '—' }} · PID {{ toolSnap.spooler?.pid || '—' }} ·
            后台文件 {{ toolSnap.spooler?.spool_files ?? '—' }}
          </span>
        </div>
        <div class="snap-row">
          <span>对象</span>
          <span class="muted">
            打印机 {{ toolSnap.printers?.length || 0 }} 台 · 驱动 {{ toolSnap.drivers?.length || 0 }} 个 ·
            队列作业 {{ toolSnap.jobs?.length || 0 }} 个 · 网卡 {{ toolSnap.adapters?.length || 0 }} 张
          </span>
        </div>
      </div>
      <p v-else class="hint">点“刷新状态”读取 Spooler、打印机、驱动与网卡；不会改动系统。</p>

      <div v-if="maintActions.length" class="tool-grid">
        <button
          v-for="item in maintActions"
          :key="item.id"
          class="tool-btn"
          :class="item.risk"
          :disabled="!!toolBusy"
          @click="runTool(item)"
        >
          <strong>{{ item.name }}</strong>
          <span>{{ item.risk }} · {{ item.reversible ? '可回滚' : '不可逆' }}</span>
        </button>
      </div>

      <div class="panels">
        <span class="muted">系统面板：</span>
        <button v-for="panel in PANELS" :key="panel.key" class="btn ghost small" @click="openPanel(panel.key)">
          {{ panel.label }}
        </button>
      </div>

      <div v-if="fallbackInfo" class="fallback">
        <strong>提权未完成：{{ fallbackInfo.reason_label || fallbackInfo.reason_code || '未知原因' }}</strong>
        <ul v-if="(fallbackInfo.fallback || []).length">
          <li v-for="item in fallbackInfo.fallback || []" :key="item.id">
            {{ item.label }}<span v-if="item.note" class="muted"> · {{ item.note }}</span>
          </li>
        </ul>
        <div v-if="fallbackInfo.manual_command" class="cmd">
          <code>{{ fallbackInfo.manual_command }}</code>
          <button class="btn ghost small" @click="copyText(fallbackInfo?.manual_command || '')">
            复制命令
          </button>
        </div>
      </div>

      <div v-if="toolLog.length" class="log">
        <div v-for="(item, idx) in toolLog" :key="idx" class="log-row" :class="{ fail: !item.ok }">
          <code>{{ item.time }}</code>
          <span>{{ item.text }}</span>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>IP 修改器</h3>
          <p>先预览变更计划，确认后经 Helper 应用；可一键切回 DHCP。网络会短暂中断。</p>
        </div>
      </div>
      <div class="row">
        <label>网卡
          <select v-model="ipForm.adapter" class="input">
            <option value="">请先刷新状态</option>
            <option v-for="item in toolSnap?.adapters || []" :key="item.Name || item.name" :value="item.Name || item.name">
              {{ item.Name || item.name }}（{{ item.Status || item.status }}）
            </option>
          </select>
        </label>
        <label>IP<input v-model="ipForm.ip" class="input short" placeholder="192.168.1.50" /></label>
        <label>掩码<input v-model="ipForm.mask" class="input short" /></label>
        <label>网关<input v-model="ipForm.gateway" class="input short" /></label>
        <label>DNS<input v-model="ipForm.dns" class="input" placeholder="8.8.8.8,1.1.1.1" /></label>
      </div>
      <div class="actions">
        <button class="btn secondary" :disabled="!!toolBusy" @click="planIp">预览变更</button>
        <button class="btn primary" :disabled="!ipPlan || !!toolBusy" @click="applyIp">应用静态 IP</button>
        <button class="btn ghost" :disabled="!!toolBusy" @click="restoreDhcp">恢复 DHCP</button>
      </div>
      <div v-if="ipPlan" class="detail">
        <strong>{{ ipPlan.adapter }} → {{ ipPlan.ip }}/{{ ipPlan.prefix_len }}</strong>
        <p class="hint">
          网关：{{ ipPlan.gateway || '（无）' }} · DNS：{{ (ipPlan.dns || []).join('、') || '（无）' }}
        </p>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>网段探测</h3>
          <p>并发 ping 一个 /24 网段找存活主机；只读，不发打印任务。</p>
        </div>
        <button class="btn primary" :disabled="!!toolBusy" @click="scanAlive">
          {{ toolBusy === '网段扫描' ? '扫描中…' : '扫描存活主机' }}
        </button>
      </div>
      <div class="row">
        <label>网段前缀<input v-model="lanPrefix" class="input" placeholder="192.168.1." /></label>
        <label>Ping 主机<input v-model="pingHost" class="input" placeholder="192.168.1.50" /></label>
        <button class="btn secondary" :disabled="!!toolBusy" @click="doPing">Ping</button>
      </div>
      <div v-if="lanHosts.length" class="hosts">
        <div class="table">
          <div class="tr thead">
            <span>IP</span><span>主机名</span><span>MAC</span><span>共享</span>
          </div>
          <div v-for="h in lanHosts" :key="h.ip" class="tr lanhost">
            <span class="mono">{{ h.ip }}</span>
            <span class="muted">{{ h.hostname || '—' }}</span>
            <span class="mono muted">{{ h.mac || '—' }}</span>
            <span class="muted">{{ (h.shares || []).join('、') || '—' }}</span>
          </div>
        </div>
      </div>
      <pre v-if="pingOut" class="ping">{{ pingOut }}</pre>
      <p v-if="!lanHosts.length && !pingOut" class="hint">扫描约 10–45 秒；Ping 默认 4 次。</p>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toolError" class="notice fail">{{ toolError }}</p>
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
.tb {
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
  justify-content: flex-end;
}
.row {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  margin-top: 14px;
  flex-wrap: wrap;
}
.row label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--text-secondary);
}
.input {
  height: 32px;
  min-width: 200px;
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
  min-width: 110px;
  width: 110px;
}
.input:focus {
  border-color: var(--primary);
}
.hint {
  margin: 14px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.mobile-live {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 14px;
}
.qr {
  width: 132px;
  height: 132px;
  border-radius: 8px;
  background: #fff;
  padding: 6px;
}
.mobile-url {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 11px;
  color: var(--text-muted);
}
.mobile-url code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 12px;
  color: var(--text);
  word-break: break-all;
}
.table {
  margin-top: 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  grid-template-columns: 1.2fr 0.7fr 1fr 2fr;
  gap: 8px;
  align-items: center;
  padding: 7px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.tr.lanhost {
  grid-template-columns: 1fr 1.2fr 1.1fr 1.4fr;
}
.block:nth-of-type(5) .tr {
  grid-template-columns: 1fr 1.4fr 1fr 1fr 190px;
}
.mono {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted {
  color: var(--text-muted);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.row-actions {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
}
.snmp {
  margin-top: 14px;
}
.snmp-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.snmp-head strong {
  font-size: 13px;
}
.snmp-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.meta {
  display: flex;
  gap: 20px;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-muted);
}
.supply {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  font-size: 12px;
}
.supply-name {
  width: 180px;
  flex: 0 0 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.supply-bar {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: var(--surface-alt);
  overflow: hidden;
}
.supply-fill {
  display: block;
  height: 100%;
  background: var(--pass);
}
.supply-fill.low {
  background: var(--fail);
}
.supply-num {
  width: 50px;
  text-align: right;
  font-size: 11px;
  color: var(--text-muted);
}
.detail {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 12px;
  color: var(--text-secondary);
}
.detail.fail {
  background: var(--fail-soft);
  border-color: var(--fail);
  color: var(--fail);
}
.detail strong {
  font-size: 12px;
}
.cmd {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}
.cmd code {
  flex: 1;
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text);
  word-break: break-all;
}
.links {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  flex-wrap: wrap;
  font-size: 11px;
  color: var(--text-muted);
}
.ok-text {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--pass);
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
.notice.warn {
  background: var(--warn-soft);
  color: var(--warn);
}
.next-actions {
  margin: 8px 0 0;
  padding-left: 18px;
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-secondary);
}
.fallback {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--warn);
  border-radius: 8px;
  background: var(--warn-soft);
  color: var(--warn);
  font-size: 11px;
  line-height: 1.7;
}
.fallback ul {
  margin: 6px 0 0;
  padding-left: 18px;
}
.pre {
  white-space: pre-wrap;
}
.snap {
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.snap-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 12px;
  line-height: 1.8;
}
.snap-row > span:first-child {
  width: 64px;
  flex: 0 0 64px;
  color: var(--text-muted);
}
.snap-row strong {
  font-size: 13px;
}
.tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.tool-btn {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  text-align: left;
  cursor: pointer;
}
.tool-btn:hover:not(:disabled) {
  border-color: var(--primary);
}
.tool-btn strong {
  font-size: 12px;
  font-weight: 600;
}
.tool-btn span {
  font-size: 10px;
  color: var(--text-muted);
}
.tool-btn.medium {
  border-color: var(--warn);
}
.tool-btn.high {
  border-color: var(--fail);
}
.tool-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.panels {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 14px;
  flex-wrap: wrap;
  font-size: 11px;
}
.log {
  margin-top: 14px;
  border-top: 1px dashed var(--border);
  padding-top: 8px;
}
.log-row {
  display: flex;
  gap: 10px;
  padding: 3px 0;
  font-size: 11px;
  color: var(--text-secondary);
}
.log-row code {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-muted);
}
.log-row.fail span {
  color: var(--fail);
}
.hosts {
  margin-top: 4px;
}
.hosts code {
  padding: 3px 8px;
  border-radius: 6px;
  background: var(--surface-alt);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
}
.ping {
  margin: 12px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--input);
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  white-space: pre-wrap;
  max-height: 220px;
  overflow-y: auto;
}
</style>
