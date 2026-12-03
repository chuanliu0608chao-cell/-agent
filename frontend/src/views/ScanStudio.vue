<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()

const config = ref<NonNullable<Awaited<ReturnType<typeof api.scanConfig>>['config']> | null>(null)
const folder = ref<api.ScanFolderInfo | null>(null)
const devices = ref<api.ScanDevice[]>([])
const pnpDevices = ref<api.ScanDevice[]>([])
const services = ref<{ name: string; display: string; status: string; start: string }[]>([])
const checks = ref<api.ScanCheck[]>([])
const overall = ref('')
const deviceId = ref('')
const editingId = ref('')
const profileName = ref('')
const dpi = ref(300)
const color = ref('color')
const paper = ref('a4')
const format = ref('pdf')
const duplex = ref(false)
const pages = ref(1)
const fileName = ref('')
const scanResult = ref<Awaited<ReturnType<typeof api.scanRun>> | null>(null)
const shareName = ref('PrinterScan')
const guides = ref<{ id: string; title: string; path: string; exists: boolean }[]>([])
const confirmAction = ref<{ title: string; text: string; run: () => Promise<void> } | null>(null)

const profiles = computed(() => config.value?.profiles || [])
const outputDir = computed(() => config.value?.output_dir || '')
const selectedProfile = computed(() => profiles.value.find((p) => p.id === editingId.value) || null)

const colorOptions = [
  { value: 'color', label: '彩色' },
  { value: 'gray', label: '灰度' },
  { value: 'bw', label: '黑白' },
]
const paperOptions = [
  { value: 'auto', label: '自动' },
  { value: 'a4', label: 'A4' },
  { value: 'a5', label: 'A5' },
  { value: 'letter', label: 'Letter' },
  { value: 'legal', label: 'Legal' },
  { value: '4x6', label: '4x6 照片' },
]
const formatOptions = [
  { value: 'pdf', label: 'PDF（多页合并）' },
  { value: 'png', label: 'PNG（无损）' },
  { value: 'jpg', label: 'JPEG（体积小）' },
]
const dpiOptions = [100, 150, 200, 300, 400, 600, 1200]

function applyProfile(profile: api.ScanProfile) {
  editingId.value = profile.id
  profileName.value = profile.name
  dpi.value = profile.dpi
  color.value = profile.color
  paper.value = profile.paper
  format.value = profile.format
  duplex.value = profile.duplex
}

function newProfile() {
  editingId.value = ''
  profileName.value = '自定义扫描配置'
  dpi.value = 300
  color.value = 'color'
  paper.value = 'a4'
  format.value = 'pdf'
  duplex.value = false
}

async function loadConfig() {
  const res = await run('读取扫描配置', async () => {
    const r = await api.scanConfig()
    if (!r.ok) throw new Error(r.error || '读取失败')
    return r
  })
  if (!res) return
  config.value = res.config || null
  folder.value = res.folder || null
  shareName.value = res.config?.share_name || 'PrinterScan'
  if (!editingId.value && res.config?.profiles?.length) applyProfile(res.config.profiles[0])
}

async function loadDevices() {
  const res = await run('检测扫描设备', async () => {
    const r = await api.scanDevices()
    if (!r.ok && r.error) throw new Error(r.error)
    return r
  })
  if (!res) return
  devices.value = res.devices || []
  pnpDevices.value = res.pnp_devices || []
  services.value = res.services || []
  if (!deviceId.value) {
    deviceId.value = config.value?.last_device || devices.value[0]?.id || ''
  }
}

async function loadDiagnostics() {
  const res = await run('检查扫描配置', async () => {
    const r = await api.scanDiagnostics()
    if (!r.ok && r.error) throw new Error(r.error)
    return r
  })
  if (!res) return
  checks.value = res.checks || []
  overall.value = res.overall || ''
  if (res.devices?.length) devices.value = res.devices
}

async function boot() {
  if (!await ensure()) return
  // run() 在 busy 时会直接返回，因此这里必须串行，不能 Promise.all
  await loadConfig()
  await loadDevices()
  await loadDiagnostics()
  await loadGuides()
}

async function saveProfile() {
  if (!profileName.value.trim()) {
    error.value = '请填写配置名称'
    return
  }
  const res = await run('保存扫描配置', async () => {
    const r = await api.scanSaveProfile({
      id: editingId.value || undefined,
      name: profileName.value.trim(),
      dpi: dpi.value,
      color: color.value,
      paper: paper.value,
      format: format.value,
      duplex: duplex.value,
    })
    if (!r.ok) throw new Error(r.error || '保存失败')
    return r
  }, { toastOnSuccess: () => '扫描配置已保存' })
  if (res?.profiles) {
    if (config.value) config.value.profiles = res.profiles
    if (res.profile) applyProfile(res.profile)
  }
}

async function removeProfile() {
  if (!editingId.value) {
    newProfile()
    return
  }
  confirmAction.value = {
    title: '删除扫描配置',
    text: `确认删除「${profileName.value}」？不会删除已经扫描的文件。`,
    run: async () => {
      const res = await run('删除扫描配置', async () => {
        const r = await api.scanDeleteProfile(editingId.value)
        if (!r.ok) throw new Error(r.error || '删除失败')
        return r
      }, { toastOnSuccess: () => '已删除扫描配置' })
      if (res?.profiles) {
        if (config.value) config.value.profiles = res.profiles
        if (res.profiles.length) applyProfile(res.profiles[0])
        else newProfile()
      }
    },
  }
}

async function chooseFolder() {
  const res = await run('选择扫描目录', async () => {
    const r = await api.scanChooseFolder()
    if (!r.ok) throw new Error(r.error || '未选择目录')
    return r
  })
  if (res?.output_dir && config.value) {
    config.value.output_dir = res.output_dir
    await loadFolder()
  }
}

async function loadFolder() {
  try {
    const r = await api.scanFolderInfo()
    if (r.ok) folder.value = r
  } catch {
    /* 文件夹状态失败不阻塞扫描 */
  }
}

async function startScan() {
  scanResult.value = null
  const res = await run('执行扫描', async () => {
    const r = await api.scanRun({
      device_id: deviceId.value,
      profile_id: editingId.value,
      dpi: dpi.value,
      color: color.value,
      paper: paper.value,
      format: format.value,
      duplex: duplex.value,
      pages: pages.value,
      file_name: fileName.value.trim(),
      output_dir: outputDir.value,
    })
    if (!r.ok) throw new Error(r.error || '扫描失败')
    return r
  }, { toastOnSuccess: (r) => `扫描完成：${r.pages || 0} 页` })
  if (res) {
    scanResult.value = res
    if (res.warning) toast.value = res.warning
  }
}

async function loadGuides() {
  try {
    const r = await api.scanGuides()
    if (r.ok) guides.value = r.items || []
  } catch {
    guides.value = []
  }
}

async function openFile(path: string) {
  try {
    const r = await api.openLocalFile(path)
    if (!r.ok) throw new Error(r.error || '无法打开文件')
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  }
}

async function openFolder() {
  try {
    const r = await api.scanOpenFolder(outputDir.value)
    if (!r.ok) throw new Error(r.error || '无法打开目录')
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  }
}

function askShare() {
  confirmAction.value = {
    title: '创建扫描到文件夹共享',
    text:
      `将把目录「${outputDir.value}」创建为 SMB 共享「${shareName.value}」，并授予本机 Users 组修改权限。\n\n` +
      '这会让局域网用户可写入该目录，请只在可信内网使用；需要管理员权限并会弹出 UAC。',
    run: async () => {
      const res = await run('创建扫描共享', async () => {
        const r = await api.scanShareFolder(outputDir.value, shareName.value)
        if (!r.ok) throw new Error(r.error || '创建共享失败')
        return r
      }, { toastOnSuccess: () => '扫描共享已创建' })
      if (res) {
        await loadConfig()
        await loadDiagnostics()
      }
    },
  }
}

function askUnshare() {
  confirmAction.value = {
    title: '取消扫描文件夹共享',
    text: `确认删除 SMB 共享「${shareName.value}」？目录与已有扫描文件不会被删除。`,
    run: async () => {
      await run('取消扫描共享', async () => {
        const r = await api.scanUnshareFolder(shareName.value)
        if (!r.ok) throw new Error(r.error || '取消共享失败')
        return r
      }, { toastOnSuccess: () => '已取消扫描共享' })
      await loadConfig()
      await loadDiagnostics()
    },
  }
}

async function executeConfirm() {
  const action = confirmAction.value
  confirmAction.value = null
  if (action) await action.run()
}

const statusClass = (status: string) => {
  if (status === 'PASS') return 'pass'
  if (status === 'WARN') return 'warn'
  return 'fail'
}

onMounted(boot)
</script>

<template>
  <div class="scan">
    <section class="stats">
      <article class="card stat">
        <span>WIA 扫描设备</span>
        <strong :class="devices.length ? 'pass' : 'fail'">{{ devices.length }}</strong>
      </article>
      <article class="card stat">
        <span>PnP 图像设备</span>
        <strong>{{ pnpDevices.length }}</strong>
      </article>
      <article class="card stat">
        <span>扫描配置检查</span>
        <strong :class="overall === 'PASS' ? 'pass' : overall === 'FAIL' ? 'fail' : 'warn'">
          {{ overall || '—' }}
        </strong>
      </article>
      <article class="card stat">
        <span>扫描到文件夹</span>
        <strong :class="folder?.share?.exists ? 'pass' : 'warn'">
          {{ folder?.share?.exists ? '已共享' : '未共享' }}
        </strong>
      </article>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>扫描设备</h3>
          <p>通过 Windows WIA 枚举；没有 WIA 设备时，下方会列出 PnP 图像设备用于排查驱动。</p>
        </div>
        <div class="actions">
          <button class="btn secondary" :disabled="!!busy" @click="loadDevices">
            <AppIcon name="refresh" :size="15" />刷新设备
          </button>
          <button class="btn ghost" :disabled="!!busy" @click="loadDiagnostics">
            <AppIcon name="check" :size="15" />配置检查
          </button>
        </div>
      </div>

      <div v-if="devices.length" class="devices">
        <button
          v-for="device in devices"
          :key="device.id"
          class="device"
          :class="{ on: deviceId === device.id }"
          @click="deviceId = device.id"
        >
          <span class="device-icon"><AppIcon name="scan" :size="18" /></span>
          <span class="device-body">
            <strong>{{ device.name || '未命名扫描设备' }}</strong>
            <small>{{ device.kind }} · {{ device.manufacturer || device.source }} · {{ device.port || device.id }}</small>
          </span>
          <span v-if="deviceId === device.id" class="chip pass">已选择</span>
        </button>
      </div>
      <div v-else class="empty-row">
        <span>未发现可扫描的 WIA 设备。</span>
        <span v-if="pnpDevices.length">
          PnP 图像设备：{{ pnpDevices.map((d) => d.name).join('、') }}（驱动已装但 WIA 未暴露，请检查驱动或 WIA 服务）
        </span>
      </div>

      <div v-if="services.length" class="services">
        <span
          v-for="svc in services"
          :key="svc.name"
          class="chip"
          :class="svc.status === 'Running' ? 'pass' : 'warn'"
        >
          {{ svc.name }} · {{ svc.status }}
        </span>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>扫描配置检查</h3>
          <p>服务、设备、输出目录、共享与防火墙的就绪状态；失败项会给出处理方向。</p>
        </div>
        <span v-if="overall" class="chip" :class="overall === 'PASS' ? 'pass' : overall === 'FAIL' ? 'fail' : 'warn'">
          {{ overall }}
        </span>
      </div>
      <div class="checks">
        <div v-for="check in checks" :key="check.name" class="check">
          <span class="chip" :class="statusClass(check.status)">{{ check.status }}</span>
          <div class="check-body">
            <strong>{{ check.name }}</strong>
            <span>{{ check.detail }}</span>
            <small v-if="check.suggestion">{{ check.suggestion }}</small>
          </div>
          <span v-if="check.action_id" class="chip muted">关联动作：{{ check.action_id }}</span>
        </div>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>扫描参数</h3>
          <p>扫描配置可复用；单次扫描会用下方参数覆盖所选配置。</p>
        </div>
        <div class="actions">
          <button class="btn ghost" @click="newProfile">新建配置</button>
          <button class="btn secondary" :disabled="!!busy" @click="saveProfile">
            <AppIcon name="check" :size="15" />保存配置
          </button>
          <button v-if="editingId" class="btn ghost" @click="removeProfile">删除</button>
        </div>
      </div>

      <div class="profiles">
        <button
          v-for="profile in profiles"
          :key="profile.id"
          class="seg"
          :class="{ on: editingId === profile.id }"
          @click="applyProfile(profile)"
        >
          {{ profile.name }}
        </button>
      </div>

      <div class="form">
        <label class="wide">配置名称<input v-model="profileName" maxlength="60" placeholder="文档 · 彩色 300dpi" /></label>
        <label>分辨率
          <select v-model.number="dpi">
            <option v-for="value in dpiOptions" :key="value" :value="value">{{ value }} dpi</option>
          </select>
        </label>
        <label>颜色
          <select v-model="color">
            <option v-for="item in colorOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
        <label>纸张
          <select v-model="paper">
            <option v-for="item in paperOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
        <label>输出格式
          <select v-model="format">
            <option v-for="item in formatOptions" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
        </label>
        <label class="inline">
          <input v-model="duplex" type="checkbox" />
          双面扫描（ADF）
        </label>
        <label>页数上限（ADF）
          <input v-model.number="pages" type="number" min="1" max="20" />
        </label>
        <label class="wide">文件名（可留空自动生成）
          <input v-model="fileName" maxlength="80" placeholder="scan_20261117_103000" />
        </label>
      </div>

      <div class="folder-row">
        <div>
          <span class="label">输出目录</span>
          <code>{{ outputDir || '未设置' }}</code>
        </div>
        <button class="btn ghost" :disabled="!!busy" @click="chooseFolder">选择目录</button>
        <button class="btn ghost" @click="openFolder">打开目录</button>
      </div>

      <div class="scan-actions">
        <button class="btn primary" :disabled="!!busy || !devices.length" @click="startScan">
          <AppIcon name="scan" :size="16" />
          {{ busy === '执行扫描' ? '扫描中…' : '开始扫描' }}
        </button>
        <span class="hint">扫描是只读动作：只从设备取图并写入本机目录，不改设备配置。</span>
      </div>

      <div v-if="scanResult?.files?.length" class="result">
        <div class="result-head">
          <strong>扫描结果 · {{ scanResult.pages }} 页 · {{ scanResult.format?.toUpperCase() }}</strong>
          <span>{{ scanResult.elapsed_ms }} ms</span>
        </div>
        <div v-for="file in scanResult.files" :key="file" class="file-row">
          <AppIcon name="file" :size="15" />
          <code>{{ file }}</code>
          <button class="btn ghost small" @click="openFile(file)">打开</button>
        </div>
        <p v-if="scanResult.warning" class="notice warn">{{ scanResult.warning }}</p>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>扫描到文件夹</h3>
          <p>在一体机上配置 SMB 目的地，扫描件直接落到本机目录；共享由提权 Helper 创建。</p>
        </div>
        <div class="actions">
          <span class="chip" :class="folder?.share?.exists ? 'pass' : 'muted'">
            {{ folder?.share?.exists ? '共享已启用' : '仅本机扫描' }}
          </span>
        </div>
      </div>

      <div class="share-form">
        <label>共享名<input v-model="shareName" maxlength="32" placeholder="PrinterScan" /></label>
        <button class="btn secondary" :disabled="!!busy" @click="askShare">
          <AppIcon name="share" :size="15" />创建 / 更新共享
        </button>
        <button v-if="folder?.share?.exists" class="btn ghost" :disabled="!!busy" @click="askUnshare">
          取消共享
        </button>
      </div>

      <div v-if="folder" class="share-info">
        <div class="share-line">
          <span>共享目录</span>
          <code>{{ folder.share?.path || folder.output_dir }}</code>
        </div>
        <div class="share-line">
          <span>本机地址</span>
          <code>{{ (folder.ips || []).join(' / ') || '未读取到 IPv4' }}</code>
        </div>
        <div v-if="folder.unc_paths?.length" class="share-line">
          <span>一体机填写</span>
          <div class="unc-list">
            <code v-for="unc in folder.unc_paths" :key="unc">{{ unc }}</code>
          </div>
        </div>
        <ol class="instructions">
          <li v-for="line in folder.instructions || []" :key="line">{{ line }}</li>
        </ol>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>复合机扫描配置</h3>
          <p>柯美（Konica Minolta）数码复合机的 SMB / 邮箱 / FTP 扫描配置手册，含电脑端准备与地址簿注册。</p>
        </div>
      </div>
      <div class="actions" style="flex-wrap: wrap; gap: 8px;">
        <button
          v-for="g in guides"
          :key="g.id"
          class="btn ghost small"
          :disabled="!g.exists"
          @click="openFile(g.path)"
        >
          <AppIcon name="book" :size="15" />{{ g.title }}
        </button>
        <span v-if="!guides.length" class="muted">未找到扫描配置手册（data/knowledge）</span>
      </div>
    </section>

    <p v-if="previewMode" class="notice warn">浏览器预览模式没有后端，请在应用窗口中运行。</p>
    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal
      v-if="confirmAction"
      :title="confirmAction.title"
      confirm-text="确认执行"
      @cancel="confirmAction = null"
      @confirm="executeConfirm"
    >
      <p class="modal-text">{{ confirmAction.text }}</p>
    </AppModal>
  </div>
</template>

<style scoped>
.scan {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}
.stat {
  padding: 16px 18px;
}
.stat span {
  display: block;
  font-size: 11px;
  color: var(--text-muted);
}
.stat strong {
  display: block;
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
}
.stat strong.pass { color: var(--pass); }
.stat strong.warn { color: var(--warn); }
.stat strong.fail { color: var(--fail); }
.block { padding: 18px 20px; }
.block-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.block h3 { margin: 0; font-size: 15px; font-weight: 600; }
.block-head p { margin: 6px 0 0; font-size: 12px; color: var(--text-muted); line-height: 1.6; }
.actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.devices { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; }
.device {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 9px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--text);
  text-align: left;
  cursor: pointer;
}
.device:hover { border-color: var(--border-strong); }
.device.on { border-color: var(--primary); background: var(--primary-soft); }
.device-icon {
  width: 34px; height: 34px; flex: 0 0 34px;
  display: grid; place-items: center;
  border-radius: 8px; background: var(--input); color: var(--primary);
}
.device-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.device-body strong { font-size: 13px; }
.device-body small { font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.empty-row { margin-top: 14px; display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: var(--text-muted); }
.services { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
.checks { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; }
.check {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-alt);
}
.check-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.check-body strong { font-size: 12px; }
.check-body span { font-size: 12px; color: var(--text-secondary); word-break: break-all; }
.check-body small { font-size: 11px; color: var(--warn); line-height: 1.5; }
.profiles { display: flex; gap: 8px; flex-wrap: wrap; margin: 14px 0 4px; }
.seg {
  height: 30px;
  padding: 0 13px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}
.seg:hover { background: var(--card-hover); color: var(--text); }
.seg.on { border-color: var(--primary); background: var(--primary-soft); color: var(--text); }
.form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px 16px;
  margin-top: 12px;
}
.form label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12px;
  color: var(--text-secondary);
}
.form label.wide { grid-column: span 3; }
.form label.inline { flex-direction: row; align-items: center; gap: 8px; padding-top: 22px; }
.form input,
.form select {
  height: 32px;
  padding: 0 9px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.form input[type='checkbox'] { width: 14px; height: 14px; padding: 0; }
.form input:focus,
.form select:focus { border-color: var(--primary); }
.folder-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-alt);
  font-size: 12px;
}
.folder-row > div { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.label { font-size: 11px; color: var(--text-muted); }
.folder-row code,
.share-line code,
.file-row code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
  color: var(--text-secondary);
  word-break: break-all;
}
.scan-actions { display: flex; align-items: center; gap: 12px; margin-top: 16px; flex-wrap: wrap; }
.hint { font-size: 11px; color: var(--text-muted); }
.result {
  margin-top: 16px;
  padding: 12px 14px;
  border-radius: 9px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
.result-head { display: flex; justify-content: space-between; gap: 10px; font-size: 12px; color: var(--text-secondary); }
.file-row { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.file-row code { flex: 1; min-width: 0; }
.share-form { display: flex; align-items: flex-end; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
.share-form label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--text-secondary); }
.share-form input {
  width: 220px;
  height: 32px;
  padding: 0 9px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.share-info { margin-top: 14px; display: flex; flex-direction: column; gap: 8px; }
.share-line { display: flex; align-items: baseline; gap: 12px; font-size: 12px; }
.share-line > span { width: 90px; flex: 0 0 90px; color: var(--text-muted); }
.unc-list { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.instructions { margin: 8px 0 0; padding-left: 20px; font-size: 12px; color: var(--text-secondary); line-height: 1.8; }
.notice {
  margin: 0;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}
.notice.fail { background: var(--fail-soft); color: var(--fail); }
.notice.pass { background: var(--pass-soft); color: var(--pass); }
.notice.warn { background: var(--warn-soft); color: var(--warn); }
.modal-text { white-space: pre-wrap; margin: 0; font-size: 13px; line-height: 1.7; }
.btn.small { height: 26px; padding: 0 9px; font-size: 11px; }
@media (max-width: 1100px) {
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .form label.wide { grid-column: span 2; }
}
</style>
