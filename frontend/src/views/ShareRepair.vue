<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import * as api from '../api/bridge-api'

const step = ref(1) // 1: detect, 2: recommend, 3: execute, 4: update, 5: replace
const osInfo = ref<api.OSFamilyInfo | null>(null)
const recommend = ref<api.ShareRepairRecommend | null>(null)
const selectedIds = ref<string[]>([])
const results = ref<api.ShareRepairPlanResult | null>(null)
const busy = ref<boolean | string>(false)
const error = ref('')
const toast = ref('')

// 替换文件（最后手段）
const replaceSource = ref('')
const replaceTarget = ref('')
const replaceBusy = ref(false)
const backups = ref<api.FileBackupItem[]>([])
const restoreTarget = ref('')
const showReplaceModal = ref(false)
const showRestoreModal = ref(false)

const riskMeta: Record<string, { label: string; cls: string }> = {
  low: { label: '低风险', cls: 'pass' },
  medium: { label: '中风险', cls: 'warn' },
  high: { label: '高风险', cls: 'fail' },
}

const familyLabel = computed(() => {
  const f = osInfo.value?.family
  return f === 'win7' ? 'Windows 7' : f === 'win11' ? 'Windows 11' : f === 'win10' ? 'Windows 10/11' : '未知'
})

async function detectOS() {
  busy.value = '检测系统版本…'
  error.value = ''
  try {
    const res = await api.shareRepairDetectOS()
    if (!res.ok) throw new Error(res.error || '检测失败')
    osInfo.value = res
    step.value = 2
    await loadRecommend(res.family)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

async function loadRecommend(family: string) {
  try {
    const res = await api.shareRepairRecommend(family)
    if (!res.ok) throw new Error(res.error || '推荐获取失败')
    recommend.value = res
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
}

function toggleAction(id: string) {
  const idx = selectedIds.value.indexOf(id)
  if (idx >= 0) selectedIds.value.splice(idx, 1)
  else selectedIds.value.push(id)
}

function isSelected(id: string) {
  return selectedIds.value.includes(id)
}

async function executePlan() {
  if (!selectedIds.value.length) { toast.value = '请至少选择一项修复动作'; return }
  busy.value = '执行修复中…'
  error.value = ''
  try {
    const res = await api.shareRepairRunPlan(selectedIds.value)
    results.value = res
    step.value = 4
    if (res.ok) toast.value = '共享修复计划全部执行完成'
    else toast.value = '部分动作执行失败，请查看详情'
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

async function pauseUpdate() {
  busy.value = '暂停 Windows 更新…'
  error.value = ''
  try {
    const res = await api.shareRepairPauseUpdate(35)
    if (!res.ok) throw new Error(res.error || '暂停失败')
    toast.value = 'Windows 自动更新已暂停 35 天'
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

async function loadBackups() {
  try {
    const res = await api.shareRepairListBackups()
    if (res.ok) backups.value = res.items || []
  } catch {}
}

async function doReplace() {
  if (!replaceSource.value || !replaceTarget.value) { toast.value = '请填写源文件路径和目标文件名'; return }
  replaceBusy.value = true
  error.value = ''
  try {
    const res = await api.shareRepairReplaceFile(replaceSource.value, replaceTarget.value)
    if (!res.ok) throw new Error(res.error || '替换失败')
    toast.value = '文件替换完成，原文件已备份'
    showReplaceModal.value = false
    replaceSource.value = ''
    await loadBackups()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    replaceBusy.value = false
  }
}

async function doRestore() {
  if (!restoreTarget.value) { toast.value = '请选择要还原的文件'; return }
  replaceBusy.value = true
  error.value = ''
  try {
    const res = await api.shareRepairRestoreFile(restoreTarget.value)
    if (!res.ok) throw new Error(res.error || '还原失败')
    toast.value = '文件已还原'
    showRestoreModal.value = false
    restoreTarget.value = ''
    await loadBackups()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    replaceBusy.value = false
  }
}

onMounted(detectOS)
</script>

<template>
  <div class="sr">
    <!-- 进度指示 -->
    <div class="steps">
      <div v-for="s in 5" :key="s" class="step" :class="{ active: step === s, done: step > s }">{{ s }}</div>
    </div>

    <!-- Step 1: 系统检测 -->
    <section v-if="step === 1" class="card block">
      <h3>第一步：检测系统版本</h3>
      <p>不同 Windows 版本的打印机共享故障成因不同，先判定系统族系，再推荐差异化修复动作。</p>
      <button class="btn primary" :disabled="!!busy" @click="detectOS">
        <AppIcon name="pulse" :size="15" /> {{ busy || '开始检测' }}
      </button>
      <p v-if="error" class="notice fail">{{ error }}</p>
    </section>

    <!-- Step 2: 差异化建议 -->
    <section v-if="step === 2" class="card block">
      <h3>第二步：查看推荐修复动作</h3>
      <p><strong>当前系统：{{ familyLabel }}</strong></p>
      <p class="hint">{{ recommend?.note }}</p>
      <div v-if="recommend?.recommended?.length" class="action-list">
        <article v-for="a in recommend.recommended" :key="a.id" class="action card">
          <div class="action-head">
            <input type="checkbox" :id="a.id" :checked="isSelected(a.id)" @change="toggleAction(a.id)" />
            <label :for="a.id"><strong>{{ a.name }}</strong> <code>{{ a.id }}</code></label>
            <span class="chip" :class="riskMeta[a.risk]?.cls">{{ riskMeta[a.risk]?.label }}</span>
            <span v-if="a.requires_elevation" class="chip muted">需管理员</span>
          </div>
          <p>{{ a.description }}</p>
          <p v-if="a.security_impact" class="warn-box">{{ a.security_impact }}</p>
        </article>
      </div>
      <div class="actions">
        <button class="btn ghost" @click="step = 1">重新检测</button>
        <button class="btn primary" :disabled="!selectedIds.length || !!busy" @click="executePlan">
          {{ busy || '执行选中的修复动作' }}
        </button>
      </div>
    </section>

    <!-- Step 3: 执行结果 -->
    <section v-if="step === 3" class="card block">
      <h3>第三步：执行结果</h3>
      <div v-for="r of results?.results || []" :key="r.id" class="result card" :class="{ 'state-ok': r.ok, 'state-fail': !r.ok }">
        <strong>{{ r.id }}</strong>
        <span class="chip" :class="r.ok ? 'pass' : 'fail'">{{ r.ok ? '成功' : '失败' }}</span>
        <p v-if="r.title">{{ r.title }}</p>
        <p v-if="r.error" class="fail-text">{{ r.error }}</p>
        <p v-if="r.manual_command" class="cmd-hint">手动命令：<code>{{ r.manual_command }}</code></p>
      </div>
      <div class="actions">
        <button class="btn ghost" @click="step = 2">调整选择</button>
        <button class="btn primary" @click="step = 4">下一步：系统更新提醒</button>
      </div>
    </section>

    <!-- Step 4: Windows 更新提醒 -->
    <section v-if="step === 4" class="card block warn-box">
      <h3>第四步：系统更新提醒（重要）</h3>
      <p>参考现场经验，打印机共享修复成功后，<strong>系统更新可能会重置共享设置，导致修复失效</strong>。</p>
      <p>建议：修复完成后暂停/关闭 Windows 自动更新，直到您确认共享长期稳定。</p>
      <div class="actions">
        <button class="btn ghost" @click="step = 3">返回结果</button>
        <button class="btn primary" :disabled="!!busy" @click="pauseUpdate">{{ busy || '暂停 Windows 自动更新（35 天）' }}</button>
        <button class="btn secondary" @click="step = 5">跳过，进入文件替换（最后手段）</button>
      </div>
      <p v-if="toast" class="notice pass">{{ toast }}</p>
    </section>

    <!-- Step 5: 替换文件（最后手段） -->
    <section v-if="step === 5" class="card block">
      <h3>第五步：替换打印服务文件（最后手段）</h3>
      <p>仅在常规修复全部无效时使用。替换前会自动备份原文件，支持还原。</p>
      <p class="warn-box">高危操作：替换系统级打印服务文件可能导致打印服务无法启动，请仅在可信来源、明确版本匹配时使用。</p>
      <div class="row">
        <input v-model="replaceSource" class="input" placeholder="替换源文件完整路径（如 D:\drivers\spoolsv.exe）" />
        <select v-model="replaceTarget" class="select">
          <option value="spoolsv.exe">spoolsv.exe（打印后台服务）</option>
          <option value="printfilterpipelinesvc.exe">printfilterpipelinesvc.exe（打印筛选管道）</option>
          <option value="printconfig.dll">printconfig.dll（打印配置）</option>
        </select>
        <button class="btn danger" :disabled="replaceBusy || !replaceSource || !replaceTarget" @click="showReplaceModal = true">确认替换</button>
      </div>
      <div v-if="backups.length" class="backup-list">
        <strong>已备份的文件：</strong>
        <div v-for="b in backups" :key="b.name" class="backup-item">
          <span>{{ b.target }} · {{ b.mtime }}</span>
          <button class="btn ghost small" @click="restoreTarget = b.target; showRestoreModal = true">还原</button>
        </div>
      </div>
      <div class="actions">
        <button class="btn ghost" @click="step = 4">返回更新提醒</button>
      </div>
    </section>

    <!-- 替换确认弹窗 -->
    <AppModal v-if="showReplaceModal" title="确认替换打印服务文件" :danger="true" @cancel="showReplaceModal = false" @confirm="doReplace">
      <p>将用 <code>{{ replaceSource }}</code> 替换系统文件 <strong>{{ replaceTarget }}</strong>。</p>
      <p>原文件会自动备份到数据目录的 backup\print_files\ 目录。</p>
      <p>替换后需要重启 Print Spooler 服务才能生效。</p>
      <p>确认继续？</p>
    </AppModal>

    <AppModal v-if="showRestoreModal" title="确认还原打印服务文件备份" :danger="false" @cancel="showRestoreModal = false" @confirm="doRestore">
      <p>将把备份的 <strong>{{ restoreTarget }}</strong> 还原到系统目录。</p>
      <p>确认继续？</p>
    </AppModal>

    <p v-if="error" class="notice fail">{{ error }}</p>
    <p v-if="toast && step !== 4" class="notice pass">{{ toast }}</p>
  </div>
</template>

<style scoped>
.sr {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.steps {
  display: flex;
  gap: 8px;
  margin-bottom: 4px;
}
.step {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  color: var(--text-muted);
}
.step.active {
  background: var(--primary);
  color: #fff;
  border-color: var(--primary);
}
.step.done {
  background: var(--pass);
  color: #fff;
  border-color: var(--pass);
}
.block {
  padding: 18px 20px;
}
.block h3 {
  margin: 0 0 8px 0;
  font-size: 15px;
  font-weight: 600;
}
.block p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
}
.hint {
  font-size: 11px;
  color: var(--text-muted);
}
.warn-box {
  margin: 10px 0 0;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--fail-soft);
  color: var(--fail);
  font-size: 12px;
  line-height: 1.6;
}
.action-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 10px;
}
.action {
  display: flex;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.action-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  flex: 1;
}
.action-head input {
  accent-color: var(--primary);
}
.action p {
  margin: 0;
  padding: 0 14px 10px 14px;
  font-size: 12px;
  color: var(--text-secondary);
}
.actions {
  display: flex;
  gap: 10px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.result {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  margin-top: 8px;
}
.result.state-ok {
  border-color: var(--pass);
  background: var(--pass-soft);
}
.result.state-fail {
  border-color: var(--fail);
  background: var(--fail-soft);
}
.fail-text {
  color: var(--fail);
  font-size: 11px;
}
.cmd-hint {
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 4px;
}
.row {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 10px;
}
.input {
  flex: 1;
  min-width: 260px;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
}
.select {
  height: 32px;
  min-width: 220px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
}
.backup-list {
  margin-top: 12px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--input);
}
.backup-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 0;
  border-bottom: 1px solid var(--divider);
  font-size: 12px;
}
.backup-item:last-child {
  border-bottom: none;
}
.notice {
  margin: 10px 0 0;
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
code {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 11px;
}
</style>