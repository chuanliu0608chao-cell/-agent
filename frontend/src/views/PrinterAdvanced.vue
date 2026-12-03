<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface PortRow {
  Name: string
  Description?: string
  PrinterHostAddress?: string
  PrinterPortNumber?: number
  SNMPEnabled?: boolean
  SNMPCommunity?: string
  LprQueueName?: string
}

interface MonitorRow {
  name: string
  driver: string
}

interface PolicyRow {
  key: string
  label: string
  value: string
  set: boolean
}

interface PrinterRow {
  name: string
  driver: string
  port: string
  shared: boolean
  share_name: string
  default: boolean
  processor: string
  data_type: string
  keep_jobs: boolean
  priority: number
  separator: string
  work_offline: boolean
  status: number
}

interface AclRow {
  name: string
  sddl: string
  flags: string[]
}

interface ServiceRow {
  name: string
  display: string
  status: string
  start: string
}

interface Result {
  ok: boolean
  timestamp: string
  ports: PortRow[]
  monitors: MonitorRow[]
  processors: MonitorRow[]
  policies: PolicyRow[]
  printers: PrinterRow[]
  acl: AclRow[]
  services: ServiceRow[]
  errors: string[]
  elapsed_ms: number
}

const router = useRouter()
const busy = ref(false)
const result = ref<Result | null>(null)
const error = ref('')
const toast = ref('')
const previewMode = ref(false)
const showSddl = ref(false)
const aclBusy = ref(false)
const aclRows = ref<AclRow[] | null>(null)
const applyBusy = ref(false)
const applyForm = ref({ printer: '', paper: '', duplex: '', color: '' })
const confirmState = ref<{ title: string; text: string; run: () => Promise<void> } | null>(null)

const aclList = computed(() => aclRows.value ?? result.value?.acl ?? [])

const setPolicies = computed(() => (result.value?.policies || []).filter((p) => p.set))
const unsetPolicies = computed(() => (result.value?.policies || []).filter((p) => !p.set))
const tcpPorts = computed(() =>
  (result.value?.ports || []).filter((p) => Boolean(p.PrinterHostAddress)))
const otherPorts = computed(() =>
  (result.value?.ports || []).filter((p) => !p.PrinterHostAddress))

function msg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function running(row: ServiceRow): boolean {
  return String(row.status || '').toLowerCase() === 'running'
}

function serviceCls(row: ServiceRow): string {
  if (row.status === '未安装') return 'muted'
  return running(row) ? 'pass' : 'warn'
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
  await load()
}

async function load() {
  if (busy.value) return
  if (previewMode.value) {
    error.value = '浏览器预览模式没有后端，请在应用窗口中运行。'
    return
  }
  busy.value = true
  error.value = ''
  toast.value = ''
  try {
    const res = await call<Result>('printer_config')
    if (!res.ok) throw new Error((res as any).error || '读取失败')
    result.value = res
    toast.value = `已读取 · 耗时 ${res.elapsed_ms}ms`
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = false
  }
}

async function exportEvidence() {
  try {
    const res = await call<{ ok: boolean; path?: string; error?: string }>('export_evidence')
    if (!res.ok) throw new Error(res.error || '导出失败')
    toast.value = `证据包已导出：${res.path || ''}`
  } catch (err) {
    error.value = msg(err)
  }
}

function duplexLabel(value: string): string {
  if (value === 'OneSided') return '单面'
  if (value === 'TwoSidedLongEdge') return '双面（长边翻转）'
  if (value === 'TwoSidedShortEdge') return '双面（短边翻转）'
  return value || '保持不变'
}

function askConfirm(title: string, text: string, run: () => Promise<void>) {
  confirmState.value = { title, text, run }
}

async function runConfirm() {
  const state = confirmState.value
  confirmState.value = null
  if (!state) return
  try {
    await state.run()
  } catch (err) {
    error.value = msg(err)
  }
}

function setDefault(row: PrinterRow) {
  askConfirm('设为默认打印机', `将把「${row.name}」设为系统默认打印机。`, async () => {
    const res = await call<{ ok: boolean; message?: string; error?: string }>(
      'set_default_printer', row.name,
    )
    if (!res.ok) throw new Error(res.error || '设置失败')
    toast.value = `默认打印机已切换：${row.name}`
    await load()
  })
}

function applyConfig() {
  if (!applyForm.value.printer) {
    error.value = '请选择打印机'
    return
  }
  const { printer, paper, duplex, color } = applyForm.value
  if (!paper && !duplex && !color) {
    error.value = '至少选择纸张、双面或颜色中的一项'
    return
  }
  const text = [
    `打印机：${printer}`,
    `纸张：${paper || '保持不变'}`,
    `双面：${duplexLabel(duplex)}`,
    `颜色：${color === 'Color' ? '彩色' : color === 'Monochrome' ? '黑白' : '保持不变'}`,
  ].join('\n')
  askConfirm('修改打印默认设置', text, async () => {
    applyBusy.value = true
    try {
      const res = await call<{ ok: boolean; message?: string; error?: string }>(
        'set_print_config', printer, paper, duplex, color,
      )
      if (!res.ok) throw new Error(res.error || '修改失败')
      toast.value = res.message || '打印默认设置已更新'
      await load()
    } finally {
      applyBusy.value = false
    }
  })
}

async function reloadAcl() {
  aclBusy.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; acl?: AclRow[]; error?: string }>('printer_acl_elevated')
    if (!res.ok) throw new Error(res.error || '读取失败')
    aclRows.value = res.acl || []
    toast.value = '已以管理员权限重读 ACL'
  } catch (err) {
    error.value = msg(err)
  } finally {
    aclBusy.value = false
  }
}

onMounted(boot)
</script>

<template>
  <div class="adv">
    <section class="banner card">
      <AppIcon name="info" :size="17" />
      <div>
        <strong>这里只读取打印端口、策略、队列参数与 ACL，不提供一键修改。</strong>
        <p>改动 Point and Print / 驱动安装限制 / ACL 都属于安全基线变更，需要回到系统策略或修复中心单独评估。</p>
      </div>
      <div class="actions">
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
        <button class="btn ghost small" @click="exportEvidence">导出证据包</button>
        <button class="btn ghost small" @click="router.push({ name: 'driver_library' })">驱动库</button>
        <button class="btn ghost small" @click="router.push({ name: 'print_studio' })">打印工作台</button>
        <button class="btn secondary" :disabled="busy" @click="load">
          <AppIcon name="refresh" :size="14" />
          {{ busy ? '读取中…' : '刷新' }}
        </button>
      </div>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast" class="notice pass">{{ toast }}</p>
    <p v-for="item in result?.errors || []" :key="item" class="notice warn">{{ item }}</p>

    <template v-if="result">
      <section class="summary card">
        <span class="chip muted">打印机 {{ result.printers.length }}</span>
        <span class="chip muted">端口 {{ result.ports.length }}（TCP/IP {{ tcpPorts.length }}）</span>
        <span class="chip muted">监视器 {{ result.monitors.length }}</span>
        <span class="chip muted">处理器 {{ result.processors.length }}</span>
        <span class="chip" :class="setPolicies.length ? 'warn' : 'pass'">
          已设置策略 {{ setPolicies.length }}
        </span>
        <span class="muted">{{ result.timestamp }}</span>
      </section>

      <div class="section-head">
        <h3>打印机与队列参数</h3>
        <span>默认打印机、保留文档、优先级、分隔页与数据格式</span>
      </div>
      <section class="card block">
        <div class="table">
          <div class="tr thead prt">
            <span>打印机</span><span>端口</span><span>驱动</span><span>处理器/格式</span><span>队列参数</span>
          </div>
          <div v-for="row in result.printers" :key="row.name" class="tr prt">
            <span>
              <strong>{{ row.name }}</strong>
              <span class="tags">
                <span v-if="row.default" class="chip pass">默认</span>
                <span v-if="row.shared" class="chip muted">共享 {{ row.share_name }}</span>
                <span v-if="row.work_offline" class="chip warn">脱机</span>
              </span>
            </span>
            <span class="mono">{{ row.port }}</span>
            <span class="muted">{{ row.driver }}</span>
            <span class="mono">{{ row.processor || '—' }} / {{ row.data_type || '默认' }}</span>
            <span class="muted">
              保留文档 {{ row.keep_jobs ? '开' : '关' }} · 优先级 {{ row.priority }} ·
              分隔页 {{ row.separator || '无' }}
              <button
                v-if="!row.default"
                class="btn ghost small"
                @click="setDefault(row)"
              >
                设为默认
              </button>
              <span v-else class="chip pass">当前默认</span>
            </span>
          </div>
          <div v-if="!result.printers.length" class="empty-row">没有读取到打印机对象</div>
        </div>
      </section>

      <section class="card block">
        <div class="block-head">
          <div>
            <h3>修改打印默认设置</h3>
            <p>默认纸张 / 双面 / 颜色写入打印机配置，执行前需二次确认，并会弹管理员授权（UAC）。</p>
          </div>
        </div>
        <div class="form-row">
          <label>打印机
            <select v-model="applyForm.printer" class="select">
              <option value="">请选择</option>
              <option v-for="row in result.printers" :key="row.name" :value="row.name">
                {{ row.name }}
              </option>
            </select>
          </label>
          <label>纸张
            <select v-model="applyForm.paper" class="select">
              <option value="">保持不变</option>
              <option value="A4">A4</option>
              <option value="A3">A3</option>
              <option value="A5">A5</option>
              <option value="Letter">Letter</option>
              <option value="Legal">Legal</option>
            </select>
          </label>
          <label>双面
            <select v-model="applyForm.duplex" class="select">
              <option value="">保持不变</option>
              <option value="OneSided">单面</option>
              <option value="TwoSidedLongEdge">双面（长边）</option>
              <option value="TwoSidedShortEdge">双面（短边）</option>
            </select>
          </label>
          <label>颜色
            <select v-model="applyForm.color" class="select">
              <option value="">保持不变</option>
              <option value="Color">彩色</option>
              <option value="Monochrome">黑白</option>
            </select>
          </label>
          <button class="btn primary" :disabled="applyBusy" @click="applyConfig">
            {{ applyBusy ? '应用中…' : '应用设置' }}
          </button>
        </div>
        <p class="hint">
          “保持不变”的项不会提交；至少选择一项。单面前建议确认打印机支持所选纸张，否则会打印空白或卡纸。
        </p>
      </section>

      <div class="section-head">
        <h3>端口与监视器</h3>
        <span>TCP/IP、WSD、LPR 与本地端口；端口监视器决定协议能力</span>
      </div>
      <section class="card block">
        <div class="table">
          <div class="tr thead port">
            <span>端口名</span><span>类型/描述</span><span>地址</span><span>端口号</span><span>SNMP</span>
          </div>
          <div v-for="row in tcpPorts" :key="row.Name" class="tr port">
            <span class="mono">{{ row.Name }}</span>
            <span class="muted">{{ row.Description || '—' }}</span>
            <span class="mono">{{ row.PrinterHostAddress || '—' }}</span>
            <span class="mono">{{ row.PrinterPortNumber ?? '—' }}</span>
            <span class="muted">{{ row.SNMPEnabled ? row.SNMPCommunity || '开' : '关' }}</span>
          </div>
        </div>
        <p v-if="!tcpPorts.length" class="hint">
          没有 TCP/IP 端口；本机打印机可能走 WSD、USB 或虚拟端口。
        </p>
        <p v-if="otherPorts.length" class="hint">
          其他端口 {{ otherPorts.length }} 个：{{ otherPorts.slice(0, 8).map((p) => p.Name).join('、') }}
          <span v-if="otherPorts.length > 8">…</span>
        </p>
        <div class="pairs">
          <div class="pair">
            <span class="label">端口监视器</span>
            <div class="items">
              <span v-for="m in result.monitors" :key="m.name" class="chip muted">
                {{ m.name }}
              </span>
            </div>
          </div>
          <div class="pair">
            <span class="label">打印处理器</span>
            <div class="items">
              <span v-for="p in result.processors" :key="p.name" class="chip muted">
                {{ p.name }}<template v-if="p.driver"> · {{ p.driver }}</template>
              </span>
            </div>
          </div>
        </div>
      </section>

      <div class="section-head">
        <h3>Point and Print 与驱动安装策略</h3>
        <span>0x11b / 0x709 / 驱动下发失败的直接证据；未设置表示走系统默认</span>
      </div>
      <section class="card block">
        <div class="policy-list">
          <div v-for="row in setPolicies" :key="row.key" class="policy" :class="{ on: true }">
            <div class="policy-head">
              <strong>{{ row.label }}</strong>
              <code>{{ row.key }}</code>
              <span class="chip warn">已设置 {{ row.value }}</span>
            </div>
            <p class="hint">
              <template v-if="row.key.startsWith('PointAndPrint')">
                会改变客户端对共享驱动安装的信任范围；放宽前需确认服务器可信。
              </template>
              <template v-else-if="row.key === 'RestrictDriverInstallationToAdministrators'">
                值 1 = 仅管理员装驱动（更安全，但非管理员添加共享打印机会失败）。
              </template>
              <template v-else>
                该策略会影响打印链路行为，修改前建议先建快照。
              </template>
            </p>
          </div>
          <p v-if="!setPolicies.length" class="hint">
            以上策略均未设置，系统使用默认值；若出现 0x11b/0x709，优先看主机端补丁与驱动，而不是直接放宽这里。
          </p>
        </div>
        <details class="unset">
          <summary>查看未设置的 {{ unsetPolicies.length }} 项</summary>
          <div class="unset-list">
            <span v-for="row in unsetPolicies" :key="row.key" class="chip muted">
              {{ row.label }}（{{ row.key }}）
            </span>
          </div>
        </details>
      </section>

      <div class="section-head">
        <h3>打印机 ACL</h3>
        <span>SDDL 只读回显；共享能连上但打印被拒时看这里</span>
      </div>
      <section class="card block">
        <div class="acl-head">
          <span class="muted">SDDL 只读回显；共享能连上但打印被拒时看这里</span>
          <button class="btn ghost small" :disabled="aclBusy" @click="reloadAcl">
            <AppIcon name="refresh" :size="13" />
            {{ aclBusy ? '读取中…' : '以管理员权限重读' }}
          </button>
        </div>
        <div class="table">
          <div class="tr thead acl">
            <span>打印机</span><span>权限主体</span><span>SDDL</span>
          </div>
          <div v-for="row in aclList" :key="row.name" class="tr acl">
            <span class="mono">{{ row.name }}</span>
            <span>
              <span v-for="flag in row.flags" :key="flag" class="chip muted">{{ flag }}</span>
              <span v-if="!row.flags.length" class="muted">未识别</span>
            </span>
            <span class="mono sddl">{{ row.sddl || '未读取到（可能需要管理员权限）' }}</span>
          </div>
        </div>
        <button class="btn ghost small" @click="showSddl = !showSddl">
          {{ showSddl ? '收起 SDDL 说明' : 'SDDL 说明' }}
        </button>
        <p v-if="showSddl" class="hint">
          SDDL 里的 WD = Everyone、AU = Authenticated Users、BA = Built-in Administrators；
          “含 Everyone + 打印权限”意味着任何能连到共享的人都能打印。
        </p>
      </section>

      <div class="section-head">
        <h3>打印相关服务（补充）</h3>
        <span>通知、HTTP、LPD、SNMP、蓝牙与打印工作流</span>
      </div>
      <section class="card block">
        <div class="table">
          <div class="tr thead svc">
            <span>服务</span><span>状态</span><span>启动类型</span><span>说明</span>
          </div>
          <div v-for="row in result.services" :key="row.name" class="tr svc">
            <span class="mono">{{ row.name }}</span>
            <span><span class="chip" :class="serviceCls(row)">{{ row.status }}</span></span>
            <span class="muted">{{ row.start || '—' }}</span>
            <span class="muted">{{ row.display || '—' }}</span>
          </div>
        </div>
      </section>
    </template>

    <section v-else-if="!busy && !error" class="card empty">
      <p>尚未读取</p>
      <span>点上方「刷新」读取本机打印端口、策略、队列参数与 ACL；只读，不会修改系统。</span>
      <button class="btn primary" @click="load">读取配置</button>
    </section>

    <Teleport to="body">
      <div v-if="confirmState" class="mask" @click.self="confirmState = null">
        <div class="dialog card">
          <h3>{{ confirmState.title }}</h3>
          <p class="pre">{{ confirmState.text }}</p>
          <p class="hint">执行会弹出管理员授权（UAC），并自动创建快照。</p>
          <div class="dialog-actions">
            <button class="btn ghost" @click="confirmState = null">取消</button>
            <button class="btn primary" @click="runConfirm">确认执行</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.adv {
  display: flex;
  flex-direction: column;
  gap: 10px;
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
.banner .actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.block {
  padding: 16px 18px;
}
.summary {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 18px;
  font-size: 12px;
  flex-wrap: wrap;
}
.section-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 6px;
}
.section-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.section-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.table {
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.tr {
  display: grid;
  gap: 8px;
  align-items: center;
  padding: 8px 10px;
  font-size: 12px;
  border-top: 1px solid var(--divider);
}
.tr.thead {
  background: var(--surface-alt);
  color: var(--text-muted);
  font-size: 11px;
  border-top: 0;
}
.tr.prt {
  grid-template-columns: 1.4fr 1fr 1fr 1.2fr 1.6fr;
}
.tr.port {
  grid-template-columns: 1.2fr 1fr 1fr 80px 90px;
}
.tr.acl {
  grid-template-columns: 1fr 1fr 2fr;
}
.tr.svc {
  grid-template-columns: 1.1fr 80px 100px 1.4fr;
}
.tags {
  display: inline-flex;
  gap: 4px;
  margin-left: 8px;
  flex-wrap: wrap;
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
}
.sddl {
  white-space: normal;
  word-break: break-all;
}
.empty-row {
  padding: 16px;
  text-align: center;
  font-size: 11px;
  color: var(--text-muted);
}
.pairs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 12px;
  margin-top: 14px;
}
.pair {
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.pair .label {
  display: block;
  font-size: 11px;
  color: var(--text-muted);
  margin-bottom: 8px;
}
.items {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.policy-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.policy {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--warn);
}
.policy-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
}
.policy-head strong {
  font-size: 12px;
}
.policy-head code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 10px;
  color: var(--text-muted);
}
.policy-head .chip {
  margin-left: auto;
}
.unset {
  margin-top: 12px;
  font-size: 11px;
  color: var(--text-muted);
}
.unset summary {
  cursor: pointer;
}
.unset-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.hint {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
}
.empty {
  padding: 36px 24px;
  text-align: center;
}
.empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.empty span {
  display: block;
  margin: 6px auto 14px;
  max-width: 560px;
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.6;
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
.notice.warn {
  background: var(--warn-soft);
  color: var(--warn);
}
.form-row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
}
.form-row label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11px;
  color: var(--text-muted);
}
.select {
  height: 32px;
  min-width: 150px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
}
.acl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}
.mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: grid;
  place-items: center;
  z-index: 40;
}
.dialog {
  width: 440px;
  padding: 20px 22px;
}
.dialog h3 {
  margin: 0;
  font-size: 15px;
}
.dialog .pre {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  white-space: pre-wrap;
}
.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 16px;
}
</style>