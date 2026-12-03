<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'
import type { NavItem, NavGroup } from '../bridge'

interface Capabilities {
  qr_generate: boolean
  qr_decode: boolean
  pdf_text: boolean
}

interface BundledTools {
  umioocr?: { installed: boolean; data_ready?: boolean }
  everything?: { installed: boolean }
  hwcheck?: { crystaldiskinfo: boolean; cpuz: boolean; displayx: boolean }
}

interface OcrImage {
  path: string
  data_url: string
}

interface HardwareSummary {
  ok: boolean
  cpu?: Array<{ name: string; cores: number; logical: number; max_mhz: number }>
  ram_gb?: number
  os?: { caption: string; version: string }
  disks?: Array<{ name: string; media: string; bus: string; health: string; size_gb: number }>
  volumes?: Array<{ letter: string; label: string; size_gb: number; free_gb: number }>
  unhealthy_disks?: string[]
  error?: string
}

const previewMode = ref(false)
const router = useRouter()
const busy = ref('')
const error = ref('')
const toast = ref('')
const confirm = ref<{ title: string; text: string; danger: boolean; run: () => void } | null>(null)

const nav = ref<NavGroup[]>([])

const FALLBACK_NAV: NavGroup[] = [
  { group: '工具与知识', items: [
    { key: 'toolbox', label: '实用工具箱', icon: 'tool' },
    { key: 'toolbox_pro', label: '工具箱增强', icon: 'scan' },
  ] },
]

const navItems = computed<NavItem[]>(() => {
  const source = nav.value.length
    ? nav.value.find((g) => g.group === '工具与知识')?.items
    : undefined
  return (source && source.length ? source : FALLBACK_NAV[0].items)
    .filter((item) => item.key === 'toolbox' || item.key === 'toolbox_pro')
})

const caps = ref<Capabilities>({ qr_generate: true, qr_decode: true, pdf_text: true })

// 二维码生成
const qrText = ref('')
const qrImage = ref('')
const qrPath = ref('')
const qrSaving = ref(false)

// 二维码识别
const qrDecoding = ref(false)
const qrDecodeItems = ref<{ text: string; kind: string }[]>([])
const qrDecodeCount = ref(0)
const qrDecodePath = ref('')

// PDF 文本
const pdfPath = ref('')
const pdfExtracting = ref(false)
const pdfResult = ref<{ pages: number; extracted: number; encrypted: boolean; text: string } | null>(null)
const pdfMaxPages = ref(0)

// WLAN
const wifiLoading = ref(false)
const wifiProfiles = ref<string[]>([])
const wifiSelected = ref('')
const wifiKey = ref('')
const wifiAuth = ref('')

// 激活状态
const actLoading = ref(false)
const actXpr = ref('')
const actDli = ref('')

// 右键菜单
const menuState = ref<'classic' | 'modern' | ''>('')
const menuBusy = ref(false)

// 定时关机
const shutdownMinutes = ref(30)

// ---- 内置外部工具（tools/ 目录）----
const bundled = ref<BundledTools>({})

// Umi-OCR
const ocrRunning = ref(false)
const ocrPort = ref(0)
const ocrBusy = ref('')
const ocrImage = ref<OcrImage | null>(null)
const ocrResult = ref('')
const ocrError = ref('')

// Everything
const esRunning = ref(false)
const esBusy = ref('')
const esQuery = ref('')
const esResults = ref<string[]>([])
const esError = ref('')

// 硬件体检
const hwBusy = ref(false)
const hwSummary = ref<HardwareSummary | null>(null)

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function boot() {
  if (!bridgeAvailable()) {
    try { await waitBridge(4000) } catch { previewMode.value = true; return }
  }
  try {
    const res = await call<{ ok: boolean; qr_generate?: boolean; qr_decode?: boolean; pdf_text?: boolean }>(
      'toolbox_capabilities',
    )
    if (res.ok) {
      caps.value = {
        qr_generate: Boolean(res.qr_generate),
        qr_decode: Boolean(res.qr_decode),
        pdf_text: Boolean(res.pdf_text),
      }
    }
  } catch { /* non-fatal */ }
  loadWifiProfiles()
  loadMenuState()
  loadNav()
  loadBundled()
}

async function loadNav() {
  try {
    const res = await call<{ ok: boolean; nav?: NavGroup[] }>('get_bootstrap')
    if (res.ok && Array.isArray(res.nav)) {
      nav.value = res.nav
    }
  } catch { /* 使用 fallback 导航 */ }
}

async function loadBundled() {
  try {
    const status = await call<{ ok: boolean; tools?: BundledTools; error?: string }>('bundled_tools_status')
    if (status.ok && status.tools) {
      bundled.value = status.tools
    }
  } catch { /* 非致命 */ }
  await refreshOcrStatus()
  await refreshEsStatus()
}

async function refreshOcrStatus() {
  try {
    const res = await call<{ ok: boolean; running?: boolean; port?: number }>('bundled_umioocr_status')
    ocrRunning.value = Boolean(res.running)
    ocrPort.value = res.port || 0
  } catch { ocrRunning.value = false }
}

async function refreshEsStatus() {
  try {
    const res = await call<{ ok: boolean; running?: boolean }>('bundled_everything_status')
    esRunning.value = Boolean(res.running)
  } catch { esRunning.value = false }
}

// ---- Umi-OCR ----
async function ocrToggle() {
  if (ocrRunning.value) {
    ocrBusy.value = '停止服务'
    try {
      const res = await call<{ ok: boolean; message?: string; error?: string }>('bundled_umioocr_stop')
      ocrError.value = res.ok ? '' : res.error || '停止失败'
      ocrRunning.value = false
    } catch (err) {
      ocrError.value = msg(err)
    } finally {
      ocrBusy.value = ''
    }
    return
  }
  ocrBusy.value = '启动服务（首次约 10 秒）'
  ocrError.value = ''
  try {
    const res = await call<{ ok: boolean; port?: number; error?: string }>('bundled_umioocr_start')
    if (!res.ok) throw new Error(res.error || '启动失败')
    ocrRunning.value = true
    ocrPort.value = res.port || 1224
  } catch (err) {
    ocrRunning.value = false
    ocrError.value = msg(err)
  } finally {
    ocrBusy.value = ''
    await refreshOcrStatus()
  }
}

async function pickOcrImage() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('choose_image_path', false)
    if (!res.ok || !res.path) return
    ocrImage.value = { path: res.path, data_url: '' }
    await runOcr()
  } catch (err) {
    ocrError.value = msg(err)
  }
}

async function runOcr() {
  if (!ocrImage.value) { ocrError.value = '请先选择图片'; return }
  ocrBusy.value = '识别中…'
  ocrError.value = ''
  ocrResult.value = ''
  try {
    const res = await call<{ ok: boolean; text?: string; error?: string }>(
      'bundled_ocr_recognize', ocrImage.value.path,
    )
    if (!res.ok) throw new Error(res.error || '识别失败')
    ocrResult.value = res.text || '（未识别到文字）'
  } catch (err) {
    ocrError.value = msg(err)
  } finally {
    ocrBusy.value = ''
  }
}

// ---- Everything ----
async function esToggle() {
  if (esRunning.value) {
    esBusy.value = '停止服务'
    try {
      const res = await call<{ ok: boolean; message?: string; error?: string }>('bundled_everything_stop')
      esError.value = res.ok ? '' : res.error || '停止失败'
      esRunning.value = false
    } catch (err) {
      esError.value = msg(err)
    } finally {
      esBusy.value = ''
    }
    return
  }
  esBusy.value = '启动 ES 服务'
  esError.value = ''
  try {
    const res = await call<{ ok: boolean; error?: string }>('bundled_everything_start')
    if (!res.ok) throw new Error(res.error || '启动失败')
    esRunning.value = true
  } catch (err) {
    esRunning.value = false
    esError.value = msg(err)
  } finally {
    esBusy.value = ''
    await refreshEsStatus()
  }
}

async function runEsQuery() {
  if (!esQuery.value.trim()) { esError.value = '请输入查询内容'; return }
  esBusy.value = '检索中…'
  esError.value = ''
  esResults.value = []
  try {
    const res = await call<{ ok: boolean; items?: string[]; count?: number; error?: string }>(
      'bundled_everything_query', esQuery.value.trim(), 50,
    )
    if (!res.ok) throw new Error(res.error || '查询失败')
    esResults.value = res.items || []
    if (!esResults.value.length) esError.value = '未找到匹配文件'
  } catch (err) {
    esError.value = msg(err)
  } finally {
    esBusy.value = ''
  }
}

// ---- 硬件体检 ----
async function loadHardware() {
  hwBusy.value = true
  hwSummary.value = null
  try {
    const res = await call<HardwareSummary & { ok: boolean }>('bundled_hardware_summary')
    hwSummary.value = res
  } catch (err) {
    hwSummary.value = { ok: false, error: msg(err) }
  } finally {
    hwBusy.value = false
  }
}

async function launchHwtool(kind: string) {
  ocrError.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'bundled_hwcheck_launch', kind,
    )
    if (!res.ok) throw new Error(res.error || '启动失败')
    toast.value = res.message || '已启动'
  } catch (err) {
    ocrError.value = msg(err)
  }
}
// ---- 二维码生成 ----
async function generateQr() {
  if (!qrText.value.trim()) { error.value = '请输入内容'; return }
  busy.value = '生成二维码'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; data_url?: string; path?: string; error?: string }>(
      'toolbox_qr_generate', qrText.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || '生成失败')
    qrImage.value = res.data_url || ''
    qrPath.value = res.path || ''
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function saveQr() {
  if (!qrImage.value) return
  qrSaving.value = true
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>(
      'toolbox_qr_save', qrImage.value,
    )
    if (!res.ok) {
      if (res.error && res.error !== '未选择保存位置') error.value = res.error
      return
    }
    qrPath.value = res.path || ''
    toast.value = '已保存：' + res.path
  } catch (err) {
    error.value = msg(err)
  } finally {
    qrSaving.value = false
  }
}

// ---- 二维码识别 ----
async function pickImage() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('choose_image_path', false)
    if (!res.ok || !res.path) return
    await decodeImage(res.path)
  } catch (err) {
    error.value = msg(err)
  }
}

async function decodeImage(path: string) {
  qrDecoding.value = true
  error.value = ''
  qrDecodeItems.value = []
  try {
    const res = await call<{ ok: boolean; items?: { text: string; kind: string }[]; count?: number; error?: string }>(
      'toolbox_qr_decode', path,
    )
    if (!res.ok) throw new Error(res.error || '识别失败')
    qrDecodeItems.value = res.items || []
    qrDecodeCount.value = res.count || 0
    qrDecodePath.value = path
  } catch (err) {
    error.value = msg(err)
  } finally {
    qrDecoding.value = false
  }
}

// ---- PDF 文本 ----
async function pickPdf() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('choose_pdf_path')
    if (!res.ok || !res.path) return
    pdfPath.value = res.path
    await extractPdf()
  } catch (err) {
    error.value = msg(err)
  }
}

async function extractPdf() {
  if (!pdfPath.value) { error.value = '请先选择 PDF 文件'; return }
  pdfExtracting.value = true
  error.value = ''
  pdfResult.value = null
  try {
    const res = await call<{
      ok: boolean; pages?: number; extracted?: number;
      encrypted?: boolean; text?: string; error?: string
    }>('toolbox_pdf_text', pdfPath.value, pdfMaxPages.value)
    if (!res.ok) throw new Error(res.error || '抽取失败')
    pdfResult.value = {
      pages: res.pages || 0,
      extracted: res.extracted || 0,
      encrypted: Boolean(res.encrypted),
      text: res.text || '',
    }
  } catch (err) {
    error.value = msg(err)
  } finally {
    pdfExtracting.value = false
  }
}

// ---- WLAN ----
async function loadWifiProfiles() {
  wifiLoading.value = true
  try {
    const res = await call<{ ok: boolean; items?: { name: string }[]; error?: string }>(
      'toolbox_wifi_profiles',
    )
    if (res.ok) {
      wifiProfiles.value = (res.items || []).map((i) => i.name)
      if (!wifiSelected.value && wifiProfiles.value.length) {
        wifiSelected.value = wifiProfiles.value[0]
      }
    }
  } catch { /* non-fatal */ } finally {
    wifiLoading.value = false
  }
}

async function showWifiKey() {
  if (!wifiSelected.value) { error.value = '请选择 WLAN 配置'; return }
  busy.value = '读取密码'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; key?: string; auth?: string; error?: string }>(
      'toolbox_wifi_key', wifiSelected.value,
    )
    if (!res.ok) throw new Error(res.error || '读取失败')
    wifiKey.value = res.key || ''
    wifiAuth.value = res.auth || ''
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

// ---- 激活状态 ----
async function loadActivation() {
  actLoading.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; xpr?: string; dli?: string; error?: string }>(
      'toolbox_activation',
    )
    if (!res.ok) throw new Error(res.error || '采集失败')
    actXpr.value = res.xpr || ''
    actDli.value = res.dli || ''
  } catch (err) {
    error.value = msg(err)
  } finally {
    actLoading.value = false
  }
}

// ---- 右键菜单 ----
async function loadMenuState() {
  try {
    const res = await call<{ ok: boolean; mode?: string; error?: string }>(
      'toolbox_classic_menu_state',
    )
    if (res.ok) menuState.value = res.mode as 'classic' | 'modern'
  } catch { /* non-fatal */ }
}

function askSwitchMenu(mode: 'classic' | 'modern') {
  const label = mode === 'classic' ? '经典右键菜单' : 'Windows 11 新版右键菜单'
  confirm.value = {
    title: '切换右键菜单',
    text: `将切换到：${label}\n完成后 explorer.exe 会自动重启，桌面和任务栏会闪一下。`,
    danger: false,
    run: () => doSwitchMenu(mode),
  }
}

async function doSwitchMenu(mode: 'classic' | 'modern') {
  menuBusy.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; state?: string; title?: string; detail?: string }>(
      'toolbox_set_classic_menu', mode,
    )
    if (!res.ok) throw new Error(res.detail || res.title || '切换失败')
    toast.value = `已切换到${mode === 'classic' ? '经典' : '新版'}右键菜单`
    menuState.value = mode
  } catch (err) {
    error.value = msg(err)
  } finally {
    menuBusy.value = false
  }
}

// ---- 定时关机 ----
function askScheduleShutdown() {
  const minutes = Number(shutdownMinutes.value) || 30
  if (minutes < 1 || minutes > 1440) { error.value = '分钟数 1-1440'; return }
  confirm.value = {
    title: '定时关机',
    text: `${minutes} 分钟后本机将自动关机。\n如需取消，可随时点「取消定时关机」。`,
    danger: true,
    run: doScheduleShutdown,
  }
}

async function doScheduleShutdown() {
  busy.value = '设置定时关机'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; error?: string; detail?: string }>(
      'toolbox_schedule_shutdown', Number(shutdownMinutes.value) || 30,
    )
    if (!res.ok) throw new Error(res.detail || res.error || '设置失败')
    toast.value = `已安排 ${shutdownMinutes.value} 分钟后关机`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function askCancelShutdown() {
  confirm.value = {
    title: '取消定时关机',
    text: '撤销已安排的定时关机？',
    danger: false,
    run: doCancelShutdown,
  }
}

async function doCancelShutdown() {
  busy.value = '取消定时关机'
  error.value = ''
  try {
    const res = await call<{ ok: boolean; error?: string; detail?: string }>(
      'toolbox_cancel_shutdown',
    )
    if (!res.ok) throw new Error(res.detail || res.error || '取消失败')
    toast.value = '已取消定时关机'
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function runConfirm() {
  const action = confirm.value
  confirm.value = null
  await action?.run()
}

onMounted(boot)
</script>

<template>
  <div class="pro" :class="{ preview: previewMode }">
    <p v-if="previewMode" class="banner">预览模式：后端未连接，功能不可用。</p>
    <p v-if="error" class="banner fail">{{ error }}</p>
    <p v-if="toast" class="banner pass">{{ toast }}</p>

    <div class="topnav">
      <button
        v-for="item in navItems"
        :key="item.key"
        class="topnav-btn"
        :class="{ active: item.key === 'toolbox_pro' }"
        @click="item.key !== 'toolbox_pro' && router.push({ name: item.key })"
      >
        <AppIcon :name="item.icon" :size="14" />
        {{ item.label }}
      </button>
    </div>

    <div class="grid">
      <!-- 二维码生成 -->
      <section class="card">
        <header>
          <AppIcon name="scan" :size="18" />
          <h3>二维码生成</h3>
          <span v-if="!caps.qr_generate" class="chip muted">依赖缺失</span>
        </header>
        <textarea v-model="qrText" rows="3" placeholder="输入内容（URL / 文本 / 凭据）" class="field" />
        <div class="row">
          <button class="btn primary" :disabled="!!busy || !caps.qr_generate" @click="generateQr">
            <AppIcon name="scan" :size="14" />
            生成
          </button>
          <button v-if="qrImage" class="btn secondary" :disabled="qrSaving" @click="saveQr">
            <AppIcon name="download" :size="14" />
            保存
          </button>
          <button v-if="qrImage" class="btn ghost" @click="qrImage = ''; qrPath = ''">清空</button>
        </div>
        <div v-if="qrImage" class="qr-preview">
          <img :src="qrImage" alt="二维码" />
          <p v-if="qrPath" class="muted small">已保存到 {{ qrPath }}</p>
        </div>
      </section>

      <!-- 二维码识别 -->
      <section class="card">
        <header>
          <AppIcon name="search" :size="18" />
          <h3>二维码识别</h3>
          <span v-if="!caps.qr_decode" class="chip muted">依赖缺失</span>
        </header>
        <div class="row">
          <button class="btn primary" :disabled="!!busy || !caps.qr_decode" @click="pickImage">
            <AppIcon name="folder" :size="14" />
            选择图片
          </button>
        </div>
        <div v-if="qrDecodeCount" class="qr-results">
          <p class="muted small">{{ qrDecodePath }}</p>
          <ul>
            <li v-for="(item, idx) in qrDecodeItems" :key="idx" class="qr-item">
              <code>{{ item.text }}</code>
            </li>
          </ul>
        </div>
        <p v-if="qrDecodeCount === 0 && !qrDecoding" class="hint">未识别到二维码</p>
      </section>

      <!-- PDF 文本抽取 -->
      <section class="card">
        <header>
          <AppIcon name="file" :size="18" />
          <h3>PDF 文本抽取</h3>
          <span v-if="!caps.pdf_text" class="chip muted">依赖缺失</span>
        </header>
        <div class="row">
          <button class="btn primary" :disabled="!!busy || !caps.pdf_text" @click="pickPdf">
            <AppIcon name="folder" :size="14" />
            选择 PDF
          </button>
          <label class="label">页数上限
            <input v-model.number="pdfMaxPages" type="number" min="0" max="9999" class="field small" />
          </label>
        </div>
        <div v-if="pdfExtracting" class="hint">抽取中…</div>
        <div v-if="pdfResult" class="pdf-result">
          <p class="muted small">
            共 {{ pdfResult.pages }} 页，已抽取 {{ pdfResult.extracted }} 页
            <span v-if="pdfResult.encrypted" class="chip warn">加密</span>
          </p>
          <pre class="text-block">{{ pdfResult.text || '（无文本层，可能是扫描件）' }}</pre>
        </div>
      </section>

      <!-- WLAN 密码 -->
      <section class="card">
        <header>
          <AppIcon name="pulse" :size="18" />
          <h3>WLAN 密码查看</h3>
        </header>
        <div class="row">
          <select v-model="wifiSelected" class="field">
            <option value="">选择配置…</option>
            <option v-for="name in wifiProfiles" :key="name" :value="name">{{ name }}</option>
          </select>
          <button class="btn primary" :disabled="!!busy || !wifiSelected" @click="showWifiKey">
            <AppIcon name="search" :size="14" />
            查看
          </button>
        </div>
        <div v-if="wifiKey" class="wifi-result">
          <p><strong>密码：</strong><code>{{ wifiKey }}</code></p>
          <p v-if="wifiAuth" class="muted small">安全类型：{{ wifiAuth }}</p>
        </div>
      </section>

      <!-- 激活状态 -->
      <section class="card">
        <header>
          <AppIcon name="check" :size="18" />
          <h3>Windows 激活状态</h3>
        </header>
        <div class="row">
          <button class="btn primary" :disabled="!!busy" @click="loadActivation">
            <AppIcon name="refresh" :size="14" />
            采集
          </button>
        </div>
        <div v-if="actXpr" class="act-result">
          <pre class="text-block">{{ actXpr }}</pre>
          <pre v-if="actDli" class="text-block muted">{{ actDli }}</pre>
        </div>
      </section>

      <!-- 右键菜单 -->
      <section class="card">
        <header>
          <AppIcon name="layers" :size="18" />
          <h3>Win11 右键菜单</h3>
        </header>
        <p class="hint">当前模式：<strong>{{ menuState === 'classic' ? '经典' : menuState === 'modern' ? '新版' : '未检测' }}</strong></p>
        <div class="row">
          <button
            class="btn" :class="{ primary: menuState === 'classic' }"
            :disabled="menuBusy"
            @click="askSwitchMenu('classic')"
          >经典菜单</button>
          <button
            class="btn" :class="{ primary: menuState === 'modern' }"
            :disabled="menuBusy"
            @click="askSwitchMenu('modern')"
          >新版菜单</button>
        </div>
      </section>

      <!-- 定时关机 -->
      <section class="card">
        <header>
          <AppIcon name="info" :size="18" />
          <h3>定时关机</h3>
        </header>
        <div class="row">
          <label class="label">分钟
            <input v-model.number="shutdownMinutes" type="number" min="1" max="1440" class="field small" />
          </label>
          <button class="btn primary" :disabled="!!busy" @click="askScheduleShutdown">
            <AppIcon name="info" :size="14" />
            设置
          </button>
          <button class="btn ghost" :disabled="!!busy" @click="askCancelShutdown">取消</button>
        </div>
      </section>

      <!-- Umi-OCR -->
      <section class="card">
        <header>
          <AppIcon name="scan" :size="18" />
          <h3>Umi-OCR 图文识别</h3>
          <span class="chip" :class="ocrRunning ? 'pass' : 'muted'">{{ ocrRunning ? '服务运行中' : '服务已停止' }}</span>
          <span v-if="bundled.umioocr && !bundled.umioocr.installed" class="chip warn">未安装</span>
        </header>
        <p class="hint">本地离线识别，截图、扫描件转文字。首次启动约 6–10 秒。</p>
        <div class="row">
          <button
            class="btn" :class="{ primary: !ocrRunning }"
            :disabled="!!ocrBusy || (bundled.umioocr && !bundled.umioocr.installed)"
            @click="ocrToggle"
          >
            <AppIcon name="pulse" :size="14" />
            {{ ocrRunning ? '停止服务' : '启动服务' }}
          </button>
          <button class="btn primary" :disabled="!!ocrBusy || !ocrRunning" @click="pickOcrImage">
            <AppIcon name="folder" :size="14" />
            选图识别
          </button>
          <button v-if="ocrImage" class="btn ghost" :disabled="!!ocrBusy" @click="runOcr">重新识别</button>
        </div>
        <p v-if="ocrBusy" class="hint">{{ ocrBusy }}</p>
        <p v-if="ocrError" class="hint fail-text">{{ ocrError }}</p>
        <div v-if="ocrImage" class="hw-result">
          <p class="muted small">{{ ocrImage.path }}</p>
          <pre class="text-block">{{ ocrResult || '（等待识别）' }}</pre>
        </div>
      </section>

      <!-- Everything 检索 -->
      <section class="card">
        <header>
          <AppIcon name="search" :size="18" />
          <h3>Everything 本地检索</h3>
          <span class="chip" :class="esRunning ? 'pass' : 'muted'">{{ esRunning ? 'ES 已就绪' : 'ES 未启用' }}</span>
          <span v-if="bundled.everything && !bundled.everything.installed" class="chip warn">未安装</span>
        </header>
        <p class="hint">基于 Everything 索引，毫秒级定位驱动、日志与打印队列文件。</p>
        <div class="row">
          <button class="btn" :class="{ primary: !esRunning }" :disabled="!!esBusy" @click="esToggle">
            <AppIcon name="pulse" :size="14" />
            {{ esRunning ? '停止服务' : '启动服务' }}
          </button>
        </div>
        <div class="row">
          <input
            v-model="esQuery"
            class="field"
            placeholder="文件名或通配符，如 *.spl / print*.log"
            @keyup.enter="runEsQuery"
          />
          <button class="btn primary" :disabled="!!esBusy || !esRunning" @click="runEsQuery">
            <AppIcon name="search" :size="14" />
            检索
          </button>
        </div>
        <p v-if="esBusy" class="hint">{{ esBusy }}</p>
        <p v-if="esError" class="hint fail-text">{{ esError }}</p>
        <ul v-if="esResults.length" class="es-list">
          <li v-for="(item, idx) in esResults" :key="idx" :title="item">{{ item }}</li>
        </ul>
      </section>

      <!-- 硬件体检 -->
      <section class="card">
        <header>
          <AppIcon name="disc" :size="18" />
          <h3>硬件体检</h3>
          <span
            v-if="hwSummary && hwSummary.ok"
            class="chip"
            :class="hwSummary.unhealthy_disks && hwSummary.unhealthy_disks.length ? 'warn' : 'pass'"
          >
            {{ hwSummary.unhealthy_disks && hwSummary.unhealthy_disks.length ? '发现异常' : '全部正常' }}
          </span>
        </header>
        <div class="row">
          <button class="btn primary" :disabled="hwBusy" @click="loadHardware">
            <AppIcon name="refresh" :size="14" />
            {{ hwBusy ? '采集中…' : '开始体检' }}
          </button>
        </div>
        <div v-if="hwSummary && hwSummary.ok" class="hw-result">
          <p class="small">
            <strong>CPU</strong> {{ hwSummary.cpu?.[0]?.name || '未知' }}
            <span class="muted">· {{ hwSummary.cpu?.[0]?.cores }} 核 {{ hwSummary.cpu?.[0]?.logical }} 线程</span>
          </p>
          <p class="small">
            <strong>内存</strong> {{ hwSummary.ram_gb }} GB　
            <strong>系统</strong> {{ hwSummary.os?.caption }}
          </p>
          <table class="hw-table">
            <thead>
              <tr><th>磁盘</th><th>类型</th><th>容量</th><th>健康</th></tr>
            </thead>
            <tbody>
              <tr v-for="(d, idx) in hwSummary.disks" :key="idx">
                <td :title="d.name">{{ d.name }}</td>
                <td>{{ d.media }} / {{ d.bus }}</td>
                <td>{{ d.size_gb }} GB</td>
                <td :class="d.health.toLowerCase() === 'healthy' ? 'ok-text' : 'fail-text'">{{ d.health }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="hwSummary.unhealthy_disks && hwSummary.unhealthy_disks.length" class="hint fail-text">
            需关注：{{ hwSummary.unhealthy_disks.join('、') }}
          </p>
        </div>
        <p v-else-if="hwSummary && !hwSummary.ok" class="hint fail-text">{{ hwSummary.error || '采集失败' }}</p>
      </section>

      <!-- 硬件工具外链 -->
      <section class="card">
        <header>
          <AppIcon name="external" :size="18" />
          <h3>硬件工具外链</h3>
        </header>
        <p class="hint">GUI 工具无法稳定命令行取值，需要明细时一键拉起。</p>
        <div class="row">
          <button
            class="btn"
            :disabled="bundled.hwcheck && !bundled.hwcheck.crystaldiskinfo"
            @click="launchHwtool('crystaldiskinfo')"
          >CrystalDiskInfo</button>
          <button
            class="btn"
            :disabled="bundled.hwcheck && !bundled.hwcheck.cpuz"
            @click="launchHwtool('cpuz')"
          >CPU-Z</button>
          <button
            class="btn"
            :disabled="bundled.hwcheck && !bundled.hwcheck.displayx"
            @click="launchHwtool('displayx')"
          >DisplayX</button>
        </div>
      </section>
    </div>

    <AppModal
      v-if="confirm"
      :title="confirm.title"
      :danger="confirm.danger"
      @confirm="runConfirm"
      @cancel="confirm = null"
    >
      <p style="white-space: pre-wrap; margin: 0;">{{ confirm.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.pro { padding: 18px 22px 28px; }
.topnav { display: flex; gap: 6px; margin-bottom: 16px; }
.topnav-btn {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 12px; border-radius: 6px; font-size: 13px;
  border: 1px solid var(--border); background: transparent; color: var(--text-secondary);
  cursor: pointer;
}
.topnav-btn:hover { background: var(--card-hover); color: var(--text); }
.topnav-btn.active { background: var(--primary-soft); border-color: var(--primary); color: var(--text); font-weight: 600; }
.banner { padding: 8px 12px; border-radius: 6px; margin-bottom: 14px; font-size: 13px; }
.banner.fail { background: var(--fail-soft); color: var(--fail); }
.banner.pass { background: var(--pass-soft); color: var(--pass); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 14px; }
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px;
}
.card header { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.card h3 { font-size: 14px; font-weight: 600; }
.chip { font-size: 11px; padding: 2px 6px; border-radius: 4px; }
.chip.muted { background: var(--surface-alt); color: var(--text-muted); }
.chip.warn { background: var(--warn-soft); color: var(--warn); }
.field {
  width: 100%;
  background: var(--input);
  border: 1px solid var(--border);
  border-radius: 6px;
  color: var(--text);
  font-size: 13px;
  padding: 8px 10px;
  font-family: inherit;
  box-sizing: border-box;
}
.field.small { width: 70px; }
.row { display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
.btn {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 7px 14px; border-radius: 6px; font-size: 13px;
  border: 1px solid var(--border); background: var(--surface-alt); color: var(--text);
  cursor: pointer; transition: background 0.15s;
}
.btn:hover { background: var(--card-hover); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.btn.primary { background: var(--primary); border-color: var(--primary); color: var(--on-primary); }
.btn.primary:hover { background: var(--primary-hover); }
.btn.ghost { background: transparent; }
.label { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text-secondary); }
.hint { font-size: 12px; color: var(--text-muted); margin-top: 10px; }
.small { font-size: 12px; }
.muted { color: var(--text-secondary); }
.qr-preview { margin-top: 12px; text-align: center; }
.qr-preview img { max-width: 200px; border: 1px solid var(--border); border-radius: 6px; }
.qr-results { margin-top: 10px; }
.qr-results ul { list-style: none; padding: 0; margin: 6px 0 0; }
.qr-item { padding: 4px 0; border-bottom: 1px solid var(--divider); }
.qr-item code { font-size: 12px; word-break: break-all; }
.pdf-result { margin-top: 10px; }
.text-block {
  background: var(--surface-alt); border: 1px solid var(--border);
  border-radius: 6px; padding: 10px; font-size: 12px;
  max-height: 200px; overflow-y: auto; white-space: pre-wrap; word-break: break-all;
  font-family: "Cascadia Code", "Consolas", monospace;
}
.wifi-result { margin-top: 10px; font-size: 13px; }
.wifi-result code { background: var(--surface-alt); padding: 2px 6px; border-radius: 4px; font-size: 13px; }
.act-result { margin-top: 10px; }
.chip.pass { background: var(--pass-soft); color: var(--pass); }
.fail-text { color: var(--fail); }
.ok-text { color: var(--pass); }
.es-list {
  list-style: none; padding: 0; margin: 10px 0 0;
  max-height: 220px; overflow: auto; font-size: 12px;
}
.es-list li {
  padding: 3px 0; border-bottom: 1px solid var(--divider);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.hw-result { margin-top: 10px; }
.hw-table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; }
.hw-table th, .hw-table td { text-align: left; padding: 4px 6px; border-bottom: 1px solid var(--divider); }
.hw-table th { color: var(--text-muted); font-weight: 500; }
.hw-table td { max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
