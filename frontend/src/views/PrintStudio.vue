<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface PrinterItem {
  name: string
  driver?: string
  port?: string
  shared?: boolean
  share_name?: string
}

const route = useRoute()
const step = ref(0)
const mode = ref('local')
const printers = ref<PrinterItem[]>([])
const selected = ref('')
const manual = ref('')
const searching = ref(false)
const busy = ref('')
const error = ref('')
const toast = ref('')
const previewMode = ref(false)

const shareName = ref('')
const sharePrinter = ref('')
const confirmPdf = ref(false)
const confirmShare = ref(false)

const batchFiles = ref<string[]>([])
const batchPrinter = ref('')
const batchCopies = ref('1')
const batchResults = ref<{ path?: string; ok?: boolean; message?: string }[]>([])

const steps = ['选择打印方式', '选择设备', '完成']
const modalHint = '本地打印从本机已安装打印机中选择；远程打印可填写 \\\\主机\\共享名 或设备 IP。'
const canNext = computed(() => step.value !== 1 || Boolean(selected.value || manual.value))
const currentPrinter = computed(() => selected.value || manual.value)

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
  await search()
  await loadTools()
  const target = String(route.query.target || '').trim()
  if (target) {
    const match = printers.value.find((p) => p.name === target)
    if (match) selected.value = match.name
    else manual.value = target
    step.value = 1
  }
}

async function search() {
  searching.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; items: PrinterItem[]; error?: string }>('studio_printers')
    if (!res.ok) throw new Error(res.error || '搜索失败')
    printers.value = res.items || []
    if (!selected.value && printers.value.length) selected.value = printers.value[0].name
    if (!batchPrinter.value && printers.value.length) batchPrinter.value = printers.value[0].name
    if (!sharePrinter.value && printers.value.length) sharePrinter.value = printers.value[0].name
    if (!testPrinter.value && printers.value.length) testPrinter.value = printers.value[0].name
  } catch (err) {
    error.value = msg(err)
  } finally {
    searching.value = false
  }
}

function next() {
  if (!canNext.value) {
    error.value = '请先选择一台打印机或填写手动目标'
    return
  }
  if (step.value === 1 && manual.value.trim() && !selected.value) {
    selected.value = manual.value.trim()
  }
  step.value = Math.min(2, step.value + 1)
}

function prev() {
  step.value = Math.max(0, step.value - 1)
}

function reset() {
  step.value = 0
  toast.value = '流程已完成，可重新开始'
}

function useManual() {
  if (!manual.value.trim()) {
    error.value = '请输入共享路径或打印机 IP'
    return
  }
  selected.value = manual.value.trim()
  step.value = 2
}

async function openSettings() {
  try {
    await call('open_printer_settings')
  } catch (err) {
    error.value = msg(err)
  }
}

const testPrinter = ref('')
function askTest() {
  if (testPrinter.value) confirmTest.value = true
}
const confirmTest = ref(false)
async function doTest() {
  confirmTest.value = false
  try {
    const res = await call<{ ok: boolean; error?: string }>('studio_test_page', testPrinter.value)
    if (!res.ok) throw new Error(res.error || '发送失败')
    toast.value = `已向「${testPrinter.value}」发送测试页`
  } catch (err) {
    error.value = msg(err)
  }
}

function askPdf() {
  confirmPdf.value = true
}
async function doPdf() {
  confirmPdf.value = false
  busy.value = '启用 PDF 虚拟打印机'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>('studio_enable_pdf')
    if (!res.ok) throw new Error(res.error || '启用失败')
    toast.value = res.message || 'PDF 虚拟打印机已启用'
    await search()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function askShare() {
  if (!sharePrinter.value || !shareName.value.trim()) {
    error.value = '请选择打印机并填写共享名'
    return
  }
  confirmShare.value = true
}
async function doShare() {
  confirmShare.value = false
  busy.value = '设置共享'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'studio_share', sharePrinter.value, shareName.value.trim(),
    )
    if (!res.ok) throw new Error(res.error || '共享失败')
    toast.value = res.message || '共享已设置'
    await search()
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

async function chooseFiles() {
  error.value = ''
  try {
    const res = await call<{ ok: boolean; paths?: string[]; error?: string }>('choose_print_files')
    if (!res.ok) {
      if (res.error && res.error !== '未选择文件') error.value = res.error
      return
    }
    batchFiles.value = res.paths || []
    batchResults.value = []
  } catch (err) {
    error.value = msg(err)
  }
}

async function runBatch() {
  if (!batchFiles.value.length) {
    error.value = '请先选择要打印的文件'
    return
  }
  busy.value = '批量打印'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{
      ok: boolean
      results?: { path?: string; ok?: boolean; message?: string }[]
      ok_count?: number
      total?: number
      error?: string
    }>('studio_batch_print', batchFiles.value, batchPrinter.value, Number(batchCopies.value) || 1)
    batchResults.value = res.results || []
    if (res.error) throw new Error(res.error)
    toast.value = `成功 ${res.ok_count ?? 0} / ${res.total ?? batchFiles.value.length}`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

const updateInfo = ref<{ paused: boolean; expiry: string }>({ paused: false, expiry: '' })
const updateDays = ref('30')
const xiucai = ref<{ path: string; exists: boolean; print_port: boolean; file_port: boolean }>({
  path: '', exists: false, print_port: false, file_port: false,
})
const toolBusy = ref('')
const toolConfirm = ref<{ title: string; text: string; run: () => void } | null>(null)

async function loadTools() {
  try {
    const u = await call<{ ok: boolean; paused: boolean; expiry: string }>('update_status')
    if (u.ok) updateInfo.value = { paused: Boolean(u.paused), expiry: u.expiry || '' }
    const x = await call<{
      ok: boolean
      path: string
      exists: boolean
      print_port: boolean
      file_port: boolean
    }>('xiucai_status')
    if (x.ok) {
      xiucai.value = {
        path: x.path || '',
        exists: Boolean(x.exists),
        print_port: Boolean(x.print_port),
        file_port: Boolean(x.file_port),
      }
    }
  } catch {
    /* 维护工具状态失败不阻塞主流程 */
  }
}

function askPauseUpdate() {
  toolConfirm.value = {
    title: '暂停 Windows 更新',
    text: `将暂停 Windows 更新 ${updateDays.value} 天。\n\n需要管理员权限，会弹出 UAC。`,
    run: doPauseUpdate,
  }
}

async function doPauseUpdate() {
  toolBusy.value = '暂停更新'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'update_pause', Number(updateDays.value) || 30,
    )
    if (!res.ok) throw new Error(res.error || '暂停失败')
    toast.value = res.message || `已暂停 ${updateDays.value} 天`
    await loadTools()
  } catch (err) {
    error.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

function askResumeUpdate() {
  toolConfirm.value = {
    title: '恢复 Windows 更新',
    text: '将清除 Windows 更新暂停设置，需要管理员权限（UAC）。',
    run: doResumeUpdate,
  }
}

async function doResumeUpdate() {
  toolBusy.value = '恢复更新'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>('update_resume')
    if (!res.ok) throw new Error(res.error || '恢复失败')
    toast.value = res.message || '已恢复 Windows 更新'
    await loadTools()
  } catch (err) {
    error.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

async function chooseXiucai() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('choose_xiucai')
    if (!res.ok) {
      if (res.error && res.error !== '未选择文件') error.value = res.error
      return
    }
    await loadTools()
  } catch (err) {
    error.value = msg(err)
  }
}

function askLaunchXiucai() {
  toolConfirm.value = {
    title: '启动秀才 USB 打印服务器',
    text: `将启动：${xiucai.value.path}\n\n外部程序，行为不受本工具控制。`,
    run: doLaunchXiucai,
  }
}

async function doLaunchXiucai() {
  toolBusy.value = '启动秀才'
  error.value = ''
  toast.value = ''
  try {
    const res = await call<{ ok: boolean; message?: string; error?: string }>('xiucai_launch')
    if (!res.ok) throw new Error(res.error || '启动失败')
    toast.value = res.message || '已启动秀才服务'
    await loadTools()
  } catch (err) {
    error.value = msg(err)
  } finally {
    toolBusy.value = ''
  }
}

function runToolConfirm() {
  const action = toolConfirm.value
  toolConfirm.value = null
  action?.run()
}

const converters = ref<Record<string, any> | null>(null)

async function loadConverters() {
  try {
    const res = await call<{ ok: boolean; error?: string }>('office_converters')
    if (res.ok) converters.value = res
  } catch {
    /* 转换器检测失败不阻塞打印流程 */
  }
}

async function chooseFilee() {
  try {
    const res = await call<{ ok: boolean; filee?: string; error?: string }>('office_choose_filee')
    if (!res.ok) {
      if (res.error && res.error !== '未选择文件') error.value = res.error
      return
    }
    converters.value = { ...(converters.value || {}), filee: res.filee || '' }
    toast.value = res.filee ? 'Filee 路径已保存' : '尚未找到 Filee'
  } catch (err) {
    error.value = msg(err)
  }
}

function clearBatch() {
  batchFiles.value = []
  batchResults.value = []
}

onMounted(loadConverters)
onMounted(boot)
</script>

<template>
  <div class="studio">
    <section class="card stepper">
      <div v-for="(label, idx) in steps" :key="label" class="step-item">
        <span class="dot" :class="{ done: idx < step, active: idx === step }">
          {{ idx < step ? '✓' : idx + 1 }}
        </span>
        <span class="step-label" :class="{ active: idx === step }">{{ label }}</span>
        <span v-if="idx < steps.length - 1" class="line" :class="{ done: idx < step }" />
      </div>
      <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
    </section>

    <section v-if="step === 0" class="card block">
      <div class="block-head">
        <div>
          <h3>请选择电脑打印方式</h3>
          <p>本页面只显示当前网络下的设备；分享设备可供远程打印使用。</p>
        </div>
        <span class="step-num">1 / 3</span>
      </div>
      <div class="choices">
        <button class="choice" :class="{ on: mode === 'local' }" @click="mode = 'local'">
          <span class="choice-icon"><AppIcon name="printer" :size="22" /></span>
          <div>
            <strong>本地打印</strong>
            <span>办公室正常办公，电脑与打印机在同一网络；公司内部打印、家用打印机都选这个。</span>
          </div>
          <span v-if="mode === 'local'" class="chip create">已选择</span>
        </button>
        <button class="choice" :class="{ on: mode === 'remote' }" @click="mode = 'remote'">
          <span class="choice-icon"><AppIcon name="share" :size="22" /></span>
          <div>
            <strong>远程打印</strong>
            <span>打印机与电脑不在同一网络；跨地区远程打印请选这个，稳定性低于本地打印。</span>
          </div>
          <span v-if="mode === 'remote'" class="chip create">已选择</span>
        </button>
      </div>
    </section>

    <section v-else-if="step === 1" class="card block">
      <div class="block-head">
        <div>
          <h3>请选择需要安装的设备</h3>
          <p>{{ modalHint }}</p>
        </div>
        <span class="step-num">2 / 3</span>
      </div>

      <div class="actions">
        <button class="btn primary" :disabled="searching" @click="search">
          <AppIcon name="search" :size="15" />
          {{ searching ? '搜索中…' : '重新搜索本机打印机' }}
        </button>
        <button class="btn ghost" @click="openSettings">
          <AppIcon name="gear" :size="15" />
          打开系统打印机设置
        </button>
        <span class="muted">已找到 {{ printers.length }} 台</span>
      </div>

      <div v-if="printers.length" class="printer-list">
        <button
          v-for="item in printers"
          :key="item.name"
          class="printer-row"
          :class="{ on: selected === item.name }"
          @click="selected = item.name"
        >
          <div class="printer-text">
            <strong>{{ item.name }}</strong>
            <span>{{ item.driver || '-' }} · {{ item.port || '-' }}<template v-if="item.shared"> · 已共享 {{ item.share_name }}</template></span>
          </div>
          <span v-if="selected === item.name" class="chip create">已选择</span>
        </button>
      </div>
      <p v-else-if="!searching" class="hint">未发现本机打印机，可点“重新搜索”或使用下方手动目标。</p>

      <div class="manual">
        <strong>手动添加设备</strong>
        <p>填写 \\主机名\共享名 或打印机 IP，下一步会按该目标接入。</p>
        <div class="manual-row">
          <input v-model="manual" class="input" placeholder="\\HOST\HP404 或 192.168.1.50" />
          <button class="btn secondary" @click="useManual">使用此目标</button>
        </div>
      </div>
    </section>

    <section v-else class="card block">
      <div class="block-head">
        <div>
          <h3>设备接入已完成</h3>
          <p>当前目标：<code>{{ currentPrinter || '未选择' }}</code></p>
        </div>
        <span class="step-num">3 / 3</span>
      </div>

      <div class="done-grid">
        <div class="done-card">
          <strong>打印测试页</strong>
          <select v-model="testPrinter" class="select">
            <option v-for="item in printers" :key="item.name" :value="item.name">{{ item.name }}</option>
          </select>
          <button class="btn secondary" :disabled="!testPrinter" @click="askTest">发送测试页</button>
        </div>

        <div class="done-card">
          <strong>共享当前打印机</strong>
          <select v-model="sharePrinter" class="select">
            <option v-for="item in printers" :key="item.name" :value="item.name">{{ item.name }}</option>
          </select>
          <input v-model="shareName" class="input" placeholder="共享名，建议英文无空格" />
          <button class="btn secondary" :disabled="!!busy" @click="askShare">设置共享</button>
        </div>

        <div class="done-card">
          <strong>PDF 虚拟打印机</strong>
          <p>启用 Microsoft Print to PDF，用于本地生成 PDF。</p>
          <button class="btn secondary" :disabled="!!busy" @click="askPdf">启用</button>
        </div>
      </div>

      <div class="batch">
        <div class="block-head">
          <div>
            <h3>批量打印</h3>
            <p>支持 PDF、Office、图片；逐文件打印，失败不影响后续。</p>
          </div>
          <button class="btn secondary" :disabled="!!busy" @click="chooseFiles">
            <AppIcon name="folder" :size="15" />
            选择文件
          </button>
        </div>
        <div v-if="batchFiles.length" class="batch-row">
          <span class="muted">{{ batchFiles.length }} 个文件</span>
          <select v-model="batchPrinter" class="select">
            <option v-for="item in printers" :key="item.name" :value="item.name">{{ item.name }}</option>
          </select>
          <input v-model="batchCopies" class="input small" placeholder="份数" />
          <button class="btn primary" :disabled="!!busy" @click="runBatch">开始打印</button>
          <button class="btn ghost" @click="clearBatch">清空</button>
        </div>
        <ul v-if="batchFiles.length" class="files">
          <li v-for="path in batchFiles.slice(0, 8)" :key="path">{{ path }}</li>
          <li v-if="batchFiles.length > 8" class="muted">…还有 {{ batchFiles.length - 8 }} 个</li>
        </ul>
        <div v-if="batchResults.length" class="batch-results">
          <div v-for="(item, idx) in batchResults" :key="idx" class="batch-result" :class="{ fail: !item.ok }">
            <span>{{ item.ok ? '成功' : '失败' }}</span>
            <code>{{ item.path }}</code>
            <span v-if="!item.ok" class="muted">{{ item.message }}</span>
          </div>
        </div>
      </div>

      <div class="maintenance">
        <div class="block-head">
          <div>
            <h3>维护工具</h3>
            <p>Windows 更新暂停与秀才 USB 打印服务器；外部程序启动前会再次确认。</p>
          </div>
          <router-link :to="{ name: 'print_ops' }" class="btn ghost">
            打印运维
          </router-link>
        </div>
        <div class="done-grid">
          <div class="done-card">
            <strong>Windows 更新暂停</strong>
            <p :class="updateInfo.paused ? 'ok-text' : 'muted'">
              {{ updateInfo.paused ? `已暂停至 ${updateInfo.expiry}` : '当前未检测到暂停' }}
            </p>
            <select v-model="updateDays" class="select">
              <option value="7">7 天</option>
              <option value="14">14 天</option>
              <option value="30">30 天</option>
              <option value="35">35 天（系统上限）</option>
            </select>
            <div class="inline-actions">
              <button class="btn secondary" :disabled="!!toolBusy" @click="askPauseUpdate">暂停</button>
              <button class="btn ghost" :disabled="!!toolBusy || !updateInfo.paused" @click="askResumeUpdate">恢复</button>
            </div>
          </div>
<div class="done-card">
            <strong>秀才 USB 打印服务器</strong>
            <p class="mono ellipsis">{{ xiucai.path || '未配置路径' }}</p>
            <p class="muted">
              文件 {{ xiucai.exists ? '存在' : '不存在' }} ·
              9100 {{ xiucai.print_port ? '开放' : '关闭' }} ·
              1314 {{ xiucai.file_port ? '开放' : '关闭' }}
            </p>
            <div class="inline-actions">
              <button class="btn secondary" :disabled="!!toolBusy" @click="chooseXiucai">选择 exe</button>
              <button class="btn primary" :disabled="!!toolBusy || !xiucai.exists" @click="askLaunchXiucai">启动</button>
            </div>
          </div>
          <div class="done-card">
            <strong>Office 转 PDF 能力</strong>
            <p class="muted">
              Office COM {{ converters?.office_com ? '可用' : '不可用' }} ·
              Filee {{ converters?.filee ? '已找到' : '未配置' }} ·
              LibreOffice {{ converters?.libreoffice ? '已找到' : '未找到' }}
            </p>
            <p class="mono ellipsis">{{ converters?.filee || 'Filee CLI 未配置（可选）' }}</p>
            <div class="inline-actions">
              <button class="btn ghost" @click="loadConverters">重新检测</button>
              <button class="btn secondary" @click="chooseFilee">选择 Filee</button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section class="card footer">
      <button v-if="step > 0" class="btn secondary" @click="prev">上一步</button>
      <button v-if="step < 2" class="btn primary" :disabled="step === 1 && !canNext" @click="next">
        下一步
      </button>
      <button v-else class="btn primary" @click="reset">完成</button>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>

    <AppModal v-if="confirmTest" title="打印测试页" confirm-text="发送" @cancel="confirmTest = false" @confirm="doTest">
      <p>将向「{{ testPrinter }}」发送 Windows 测试页。</p>
    </AppModal>
    <AppModal v-if="confirmPdf" title="启用 PDF 虚拟打印机" confirm-text="启用" @cancel="confirmPdf = false" @confirm="doPdf">
      <p>将启用 Microsoft Print to PDF，需要管理员权限（会弹 UAC）。</p>
    </AppModal>
    <AppModal v-if="confirmShare" title="设置打印机共享" confirm-text="设置" @cancel="confirmShare = false" @confirm="doShare">
      <p>将把「{{ sharePrinter }}」共享为「{{ shareName }}」，需要管理员权限（会弹 UAC）。</p>
    </AppModal>
    <AppModal
      v-if="toolConfirm"
      :title="toolConfirm.title"
      confirm-text="确认执行"
      danger
      @cancel="toolConfirm = null"
      @confirm="runToolConfirm"
    >
      <p class="pre">{{ toolConfirm.text }}</p>
    </AppModal>
  </div>
</template>


<style scoped>
.studio {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.stepper {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 20px;
  flex-wrap: wrap;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 8px;
}
.dot {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text-muted);
  font-size: 12px;
}
.dot.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
}
.dot.done {
  border-color: var(--primary);
  background: var(--primary);
  color: var(--on-primary);
}
.step-label {
  font-size: 12px;
  color: var(--text-muted);
}
.step-label.active {
  color: var(--text);
  font-weight: 600;
}
.line {
  width: 42px;
  height: 1px;
  background: var(--divider);
  margin: 0 4px;
}
.line.done {
  background: var(--primary);
}
.block {
  padding: 20px 22px;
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
  font-size: 16px;
  font-weight: 600;
}
.block-head p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}
.step-num {
  font-size: 11px;
  color: var(--text-muted);
}
.choices {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 18px;
}
.choice {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--card);
  text-align: left;
  cursor: pointer;
}
.choice.on {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.choice-icon {
  width: 40px;
  height: 40px;
  flex: 0 0 40px;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: var(--primary-soft);
  color: var(--primary);
}
.choice strong {
  display: block;
  font-size: 14px;
}
.choice span {
  display: block;
  margin-top: 5px;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.chip.create {
  background: var(--primary-soft);
  color: var(--primary);
  margin-left: auto;
}
.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.muted {
  font-size: 11px;
  color: var(--text-muted);
}
.printer-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
}
.printer-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--card);
  text-align: left;
  cursor: pointer;
}
.printer-row.on {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.printer-text {
  flex: 1;
  min-width: 0;
}
.printer-text strong {
  display: block;
  font-size: 13px;
}
.printer-text span {
  display: block;
  margin-top: 3px;
  font-size: 11px;
  color: var(--text-muted);
  font-family: Consolas, "Cascadia Mono", monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.manual {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--divider);
}
.manual strong {
  font-size: 13px;
}
.manual p {
  margin: 5px 0 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.manual-row {
  display: flex;
  gap: 8px;
}
.input {
  flex: 1;
  min-width: 0;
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
.input.small {
  width: 70px;
  flex: 0 0 70px;
}
.select {
  height: 32px;
  min-width: 180px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  outline: none;
}
.done-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-top: 18px;
}
.done-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
.done-card strong {
  font-size: 13px;
}
.done-card p {
  margin: 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.5;
}
.batch {
  margin-top: 20px;
  padding-top: 18px;
  border-top: 1px solid var(--divider);
}
.batch-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.files {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 11px;
  color: var(--text-secondary);
  line-height: 1.8;
  max-height: 180px;
  overflow-y: auto;
}
.batch-results {
  margin-top: 10px;
}
.batch-result {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 0;
  font-size: 11px;
  color: var(--pass);
}
.batch-result.fail {
  color: var(--fail);
}
.batch-result code {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 14px 18px;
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
.maintenance {
  margin-top: 20px;
  padding-top: 18px;
  border-top: 1px solid var(--divider);
}
.inline-actions {
  display: flex;
  gap: 6px;
}
.ok-text {
  color: var(--pass);
  font-size: 11px;
}
.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pre {
  white-space: pre-wrap;
}
</style>