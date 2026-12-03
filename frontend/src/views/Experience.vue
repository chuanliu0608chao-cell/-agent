<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import AppModal from '../components/AppModal.vue'
import { useBridge, useAsyncAction } from '../composables'
import * as api from '../api/bridge-api'

const { ensure, previewMode } = useBridge()
const { busy, error, toast, run } = useAsyncAction()

const stats = ref<Awaited<ReturnType<typeof api.experienceStats>> | null>(null)
const cases = ref<api.ExperienceCase[]>([])
const total = ref(0)
const query = ref('')
const statusFilter = ref('')
const selected = ref<api.ExperienceCase | null>(null)
const detail = ref({
  root_cause: '',
  resolution_note: '',
  notes: '',
  status: 'open',
  tags: '',
  verified: false,
  error_code: '',
})
const suggestions = ref<Awaited<ReturnType<typeof api.experienceSuggest>> | null>(null)
const candidates = ref<api.LearningRule[]>([])
const rules = ref<api.LearningRule[]>([])
const versions = ref<{ version: number; rules: number; updated_at: string; current?: boolean }[]>([])
const learningVersion = ref(0)
const confirmAction = ref<{ title: string; text: string; run: () => Promise<void> } | null>(null)
const form = ref({
  symptom: '',
  error_code: '',
  printer: '',
  root_cause: '',
  resolution_note: '',
  notes: '',
  tags: '',
  status: 'resolved',
})
const draftLayers = ref<{ name: string; verdict: string; detail: string }[]>([])
const autoCaseId = ref('')

const statusMeta: Record<string, { label: string; cls: string }> = {
  open: { label: '处理中', cls: 'muted' },
  resolved: { label: '已解决', cls: 'pass' },
  partial: { label: '部分解决', cls: 'warn' },
  unresolved: { label: '未解决', cls: 'fail' },
}

const statsCards = computed(() => [
  { label: '案例总数', value: stats.value?.total ?? 0, cls: '' },
  { label: '处理中', value: stats.value?.open ?? 0, cls: 'warn' },
  { label: '成功率', value: `${Math.round((stats.value?.success_rate ?? 0) * 100)}%`, cls: 'pass' },
  { label: '自学习规则', value: stats.value?.learned?.enabled ?? rules.value.filter((r) => r.enabled).length, cls: 'pass' },
])

const statusOptions = [
  { value: '', label: '全部' },
  { value: 'open', label: '处理中' },
  { value: 'resolved', label: '已解决' },
  { value: 'partial', label: '部分解决' },
  { value: 'unresolved', label: '未解决' },
]

const canCreate = computed(() => form.value.symptom.trim() || draftLayers.value.length > 0)

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function fetchOverview() {
  const [s, list] = await Promise.all([
    api.experienceStats(),
    api.experienceList(query.value.trim(), statusFilter.value, 80, 0),
  ])
  if (!s.ok) throw new Error(s.error || '读取统计失败')
  if (!list.ok) throw new Error(list.error || '读取案例失败')
  return { s, list }
}

async function fetchLearning() {
  const [c, r, v] = await Promise.all([
    api.learningCandidates(),
    api.learningRules(),
    api.learningVersions(),
  ])
  if (!c.ok) throw new Error(c.error || '读取候选失败')
  if (!r.ok) throw new Error(r.error || '读取规则失败')
  return { c, r, v }
}

function applyOverview(res: Awaited<ReturnType<typeof fetchOverview>>) {
  stats.value = res.s
  cases.value = res.list.items || []
  total.value = res.list.total || 0
  if (selected.value) {
    const next = cases.value.find((c) => c.id === selected.value?.id)
    if (next) selectCase(next)
  }
}

function applyLearning(res: Awaited<ReturnType<typeof fetchLearning>>) {
  candidates.value = res.c.items || []
  rules.value = res.r.rules || []
  learningVersion.value = res.r.version || 0
  versions.value = res.v.items || []
}

async function boot() {
  if (!await ensure()) return
  await reloadAll('加载经验库')
}

/** 案例与自学习必须一次性刷新：run() 在 busy 时会直接返回，串行 Promise.all 会丢请求。 */
async function reloadAll(label = '刷新经验库') {
  const res = await run(label, async () => {
    const [overview, learning] = await Promise.all([fetchOverview(), fetchLearning()])
    return { overview, learning }
  })
  if (!res) return
  applyOverview(res.overview)
  applyLearning(res.learning)
}

async function loadOverview() {
  const res = await run('加载经验库', fetchOverview)
  if (res) applyOverview(res)
}

async function loadCases() {
  await loadOverview()
}

async function loadLearning() {
  const res = await run('加载自学习', fetchLearning)
  if (res) applyLearning(res)
}

function selectCase(caseRow: api.ExperienceCase) {
  selected.value = caseRow
  detail.value = {
    root_cause: caseRow.root_cause || '',
    resolution_note: caseRow.resolution_note || '',
    notes: caseRow.notes || '',
    status: caseRow.status || 'open',
    tags: (caseRow.tags || []).join('，'),
    verified: Boolean(caseRow.verified),
    error_code: caseRow.error_code || '',
  }
}

function closeCase() {
  selected.value = null
}

async function saveDetail() {
  if (!selected.value) return
  const res = await run('保存案例结论', async () => {
    const r = await api.experienceUpdate(selected.value!.id, {
      root_cause: detail.value.root_cause,
      resolution_note: detail.value.resolution_note,
      notes: detail.value.notes,
      status: detail.value.status,
      tags: detail.value.tags.split(/[,，;；\s]+/).filter(Boolean),
      verified: detail.value.verified,
      error_code: detail.value.error_code,
    })
    if (!r.ok) throw new Error(r.error || '保存失败')
    return r
  }, { toastOnSuccess: () => '案例结论已保存，自学习引擎会重新评估' })
  if (res?.case) {
    selectCase(res.case)
    await reloadAll()
  }
}

async function feedback(helpful: boolean) {
  if (!selected.value) return
  const res = await run('记录反馈', async () => {
    const r = await api.experienceFeedback(selected.value!.id, helpful)
    if (!r.ok) throw new Error(r.error || '反馈失败')
    return r
  }, { toastOnSuccess: () => helpful ? '已标记为有帮助' : '已记录，后续会降低该案例权重' })
  if (res?.case) {
    selectCase(res.case)
    await loadOverview()
  }
}

function askDelete(caseRow: api.ExperienceCase) {
  confirmAction.value = {
    title: '删除经验案例',
    text: `确认删除「${caseRow.symptom || caseRow.id}」？删除后无法恢复，但不会影响知识库内置条目。`,
    run: async () => {
      await run('删除案例', async () => {
        const r = await api.experienceDelete(caseRow.id)
        if (!r.ok) throw new Error(r.error || '删除失败')
        return r
      }, { toastOnSuccess: () => '案例已删除' })
      if (selected.value?.id === caseRow.id) closeCase()
      await reloadAll()
    },
  }
}

async function loadDraft() {
  const res = await run('读取最近诊断', async () => {
    const r = await api.experienceDraft()
    if (!r.ok) throw new Error(r.error || '需要先执行一次诊断')
    return r
  })
  if (!res?.draft) return
  const draft = res.draft as Record<string, any>
  form.value = {
    symptom: String(draft.symptom || ''),
    error_code: String(draft.error_code || ''),
    printer: String(draft.printer?.name || draft.printer?.model || ''),
    root_cause: String(draft.root_cause || ''),
    resolution_note: String(draft.resolution_note || ''),
    notes: String(draft.notes || ''),
    tags: (draft.tags || []).join('，'),
    status: 'resolved',
  }
  draftLayers.value = Array.isArray(draft.layers) ? draft.layers : []
  autoCaseId.value = String(res.case_id || '')
  toast.value = autoCaseId.value ? '已填入最近诊断；该诊断已有自动记录，可直接编辑它' : '已填入最近诊断草稿'
}

async function createCase() {
  if (!canCreate.value) {
    error.value = '请先填写现象，或从最近诊断生成草稿'
    return
  }
  const res = await run('保存处理记录', async () => {
    const r = await api.experienceCreate({
      source: 'manual',
      symptom: form.value.symptom,
      error_code: form.value.error_code,
      printer: { name: form.value.printer },
      layers: draftLayers.value,
      root_cause: form.value.root_cause,
      resolution_note: form.value.resolution_note,
      notes: form.value.notes,
      status: form.value.status,
      tags: form.value.tags.split(/[,，;；\s]+/).filter(Boolean),
      verified: form.value.status === 'resolved' || Boolean(form.value.root_cause),
    })
    if (!r.ok) throw new Error(r.error || '保存失败')
    return r
  }, { toastOnSuccess: () => '处理记录已保存' })
  if (res?.case) {
    selectCase(res.case)
    form.value = {
      symptom: '', error_code: '', printer: '', root_cause: '',
      resolution_note: '', notes: '', tags: '', status: 'resolved',
    }
    draftLayers.value = []
    autoCaseId.value = ''
    await reloadAll()
  }
}

async function loadSuggestions() {
  const res = await run('生成相似案例建议', async () => {
    const r = await api.experienceSuggest()
    if (!r.ok) throw new Error(r.error || '需要先执行一次诊断')
    return r
  })
  if (res) suggestions.value = res
}

function useSuggestion(caseRow: api.ExperienceCase) {
  selectCase(caseRow)
  form.value.root_cause = caseRow.root_cause || ''
  form.value.resolution_note = caseRow.resolution_note || ''
}

async function evolve() {
  const res = await run('自动迭代规则', async () => {
    const r = await api.learningEvolve()
    if (!r.ok) throw new Error(r.error || '迭代失败')
    return r
  }, {
    toastOnSuccess: (r) =>
      r.changed
        ? `迭代完成：新增 ${r.adopted || 0} / 更新 ${r.updated || 0} / 降级 ${r.disabled || 0}`
        : '当前样本不足以产生新规则',
  })
  if (res) await reloadAll()
}

async function adopt(candidate: api.LearningRule) {
  await run('采纳学习候选', async () => {
    const r = await api.learningAdopt(candidate)
    if (!r.ok) throw new Error(r.error || '采纳失败')
    return r
  }, { toastOnSuccess: () => '已写入知识库并生成新版本' })
  await reloadAll()
}

async function toggleRule(rule: api.LearningRule) {
  await run('切换规则', async () => {
    const r = await api.learningToggle(rule.id, !rule.enabled)
    if (!r.ok) throw new Error(r.error || '切换失败')
    return r
  }, { toastOnSuccess: () => rule.enabled ? '规则已停用' : '规则已启用' })
  await reloadAll()
}

function askDeleteRule(rule: api.LearningRule) {
  confirmAction.value = {
    title: '删除自学习规则',
    text: `确认删除「${rule.code}」？该规则会立即从知识库检索中移除，历史案例仍保留。`,
    run: async () => {
      await run('删除规则', async () => {
        const r = await api.learningDelete(rule.id)
        if (!r.ok) throw new Error(r.error || '删除失败')
        return r
      }, { toastOnSuccess: () => '规则已删除' })
      await reloadAll()
    },
  }
}

function askRollback(version: number) {
  confirmAction.value = {
    title: `回滚到版本 ${version}`,
    text: '回滚会把当前自学习规则替换为该历史版本的规则；当前版本会先归档，可再次回滚回来。',
    run: async () => {
      await run('回滚学习版本', async () => {
        const r = await api.learningRollback(version)
        if (!r.ok) throw new Error(r.error || '回滚失败')
        return r
      }, { toastOnSuccess: () => `已回滚到版本 ${version}` })
      await reloadAll()
    },
  }
}

async function exportPack() {
  const res = await run('导出经验包', async () => {
    const r = await api.experienceExport(false)
    if (!r.ok) throw new Error(r.error || '导出失败')
    return r
  })
  if (res) toast.value = `已导出 ${res.cases || 0} 条案例 / ${res.rules || 0} 条规则：${res.path || ''}`
}

async function importPack() {
  await run('导入经验包', async () => {
    const r = await api.experienceChoosePack()
    if (!r.ok) throw new Error(r.error || '导入失败')
    return r
  }, {
    toastOnSuccess: (r) =>
      `导入完成：新增 ${r.added || 0} / 更新 ${r.updated || 0} / 跳过 ${r.skipped || 0} / 规则 ${r.rules || 0}`,
  })
  await reloadAll()
}

async function executeConfirm() {
  const action = confirmAction.value
  confirmAction.value = null
  if (action) await action.run()
}

onMounted(boot)
</script>

<template>
  <div class="exp">
    <section class="stats">
      <article v-for="card in statsCards" :key="card.label" class="card stat">
        <span>{{ card.label }}</span>
        <strong :class="card.cls">{{ card.value }}</strong>
      </article>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>相似案例推荐</h3>
          <p>基于最近一次诊断的失败层、错误码与型号检索历史案例，并汇总成功动作。</p>
        </div>
        <button class="btn secondary" :disabled="!!busy" @click="loadSuggestions">
          <AppIcon name="spark" :size="15" />基于最近诊断生成
        </button>
      </div>
      <div v-if="suggestions" class="suggest">
        <div v-if="suggestions.actions.length" class="action-strip">
          <span class="label">历史成功动作</span>
          <span v-for="action in suggestions.actions" :key="action.id" class="chip pass">
            {{ action.name }} · {{ action.success }}/{{ action.used }}
          </span>
        </div>
        <div v-if="suggestions.cases.length" class="mini-cases">
          <button
            v-for="caseRow in suggestions.cases"
            :key="caseRow.id"
            class="mini-case"
            @click="useSuggestion(caseRow)"
          >
            <span class="chip" :class="statusMeta[caseRow.status]?.cls || 'muted'">
              {{ statusMeta[caseRow.status]?.label || caseRow.status }}
            </span>
            <strong>{{ caseRow.symptom || '未命名案例' }}</strong>
            <small>{{ caseRow.root_cause || caseRow.resolution_note || '尚未填写根因' }}</small>
            <span class="score">匹配 {{ caseRow._score ?? 0 }}</span>
          </button>
        </div>
        <p v-else class="hint">还没有相似的历史案例。完成一次处理后，把结论记录到下方即可开始积累。</p>
      </div>
      <p v-else class="hint">先到「智能诊断」执行一次诊断，再回到这里生成推荐。</p>
    </section>

    <div class="two-col">
      <section class="card block form-block">
        <div class="block-head">
          <div>
            <h3>记录一次处理</h3>
            <p>诊断会自动生成一条处理中案例；这里补充根因与结论，让经验真正可复用。</p>
          </div>
          <button class="btn ghost" :disabled="!!busy" @click="loadDraft">
            <AppIcon name="download" :size="15" />填入最近诊断
          </button>
        </div>
        <p v-if="autoCaseId" class="hint">
          最近诊断已自动记录为案例，可在右侧列表找到并直接编辑；也可以继续填写生成一条人工案例。
        </p>
        <div class="form">
          <label class="wide">现象 / 标题
            <input v-model="form.symptom" maxlength="200" placeholder="例如：共享打印机 0x0000011b 无法连接" />
          </label>
          <label>错误码<input v-model="form.error_code" maxlength="120" placeholder="0x0000011b" /></label>
          <label>打印机型号<input v-model="form.printer" maxlength="120" placeholder="HP MFP M427fdw" /></label>
          <label class="wide">根因
            <textarea v-model="form.root_cause" rows="3" maxlength="1200" placeholder="最终确认的根因，别只写现象" />
          </label>
          <label class="wide">处理过程 / 结论
            <textarea v-model="form.resolution_note" rows="3" maxlength="2000" placeholder="执行了哪些动作、结果如何、以后如何快速判断" />
          </label>
          <label>状态
            <select v-model="form.status">
              <option value="resolved">已解决</option>
              <option value="partial">部分解决</option>
              <option value="unresolved">未解决</option>
              <option value="open">继续处理</option>
            </select>
          </label>
          <label>标签<input v-model="form.tags" maxlength="200" placeholder="共享，RPC，常用" /></label>
          <label class="wide">备注
            <textarea v-model="form.notes" rows="2" maxlength="2000" placeholder="现场环境、客户偏好、注意事项" />
          </label>
        </div>
        <div class="form-actions">
          <button class="btn primary" :disabled="!!busy || !canCreate" @click="createCase">
            <AppIcon name="check" :size="15" />保存处理记录
          </button>
          <span class="hint">保存后会自动重新评估自学习候选，不会上传到任何服务器。</span>
        </div>
      </section>

      <section class="card block list-block">
        <div class="block-head">
          <div>
            <h3>案例列表 <span class="count">{{ total }}</span></h3>
            <p>按更新时间倒序；点击案例查看与补充结论。</p>
          </div>
          <div class="actions">
            <button class="btn ghost small" :disabled="!!busy" @click="exportPack">导出经验包</button>
            <button class="btn ghost small" :disabled="!!busy" @click="importPack">导入</button>
          </div>
        </div>
        <div class="filters">
          <AppIcon name="search" :size="15" class="search-icon" />
          <input v-model="query" class="input" placeholder="搜索现象、根因、错误码、动作" @keyup.enter="loadCases" />
          <button class="btn primary small" :disabled="!!busy" @click="loadCases">搜索</button>
        </div>
        <div class="status-row">
          <button
            v-for="option in statusOptions"
            :key="option.value"
            class="seg"
            :class="{ on: statusFilter === option.value }"
            @click="statusFilter = option.value; loadCases()"
          >
            {{ option.label }}
          </button>
        </div>
        <div v-if="cases.length" class="case-list">
          <button
            v-for="caseRow in cases"
            :key="caseRow.id"
            class="case-row"
            :class="{ on: selected?.id === caseRow.id }"
            @click="selectCase(caseRow)"
          >
            <span class="chip" :class="statusMeta[caseRow.status]?.cls || 'muted'">
              {{ statusMeta[caseRow.status]?.label || caseRow.status }}
            </span>
            <span class="case-body">
              <strong>{{ caseRow.symptom || '未命名案例' }}</strong>
              <small>{{ caseRow.root_cause || caseRow.resolution_note || caseRow.notes || '尚未填写结论' }}</small>
            </span>
            <span class="case-meta">
              <span>{{ caseRow.updated_at }}</span>
              <span v-if="caseRow.actions?.length">{{ caseRow.actions.length }} 个动作</span>
            </span>
          </button>
        </div>
        <div v-else class="empty-row">还没有案例。执行诊断或手动记录一次处理即可开始。</div>
      </section>
    </div>

    <section v-if="selected" class="card block detail-block">
      <div class="block-head">
        <div>
          <h3>案例详情</h3>
          <p>{{ selected.symptom }} · 更新于 {{ selected.updated_at }} · 置信度 {{ Math.round((selected.confidence || 0) * 100) }}%</p>
        </div>
        <div class="actions">
          <button class="btn ghost small" @click="feedback(true)">有帮助</button>
          <button class="btn ghost small" @click="feedback(false)">没帮助</button>
          <button class="btn ghost small" @click="askDelete(selected)">删除</button>
          <button class="btn ghost small" @click="closeCase">关闭</button>
        </div>
      </div>

      <div class="detail-grid">
        <div class="detail-main">
          <div class="chips">
            <span class="chip" :class="statusMeta[selected.status]?.cls || 'muted'">
              {{ statusMeta[selected.status]?.label || selected.status }}
            </span>
            <span v-if="selected.error_code" class="chip muted">错误码 {{ selected.error_code }}</span>
            <span v-if="selected.printer?.name || selected.printer?.model" class="chip muted">
              {{ selected.printer?.name || selected.printer?.model }}
            </span>
            <span v-if="selected.verified" class="chip pass">已人工验证</span>
            <span class="chip muted">有用 {{ selected.helpful }} / 无用 {{ selected.not_helpful }}</span>
          </div>

          <div class="layers">
            <div v-for="layer in selected.layers" :key="layer.name" class="layer-row">
              <span class="chip" :class="layer.verdict === 'FAIL' ? 'fail' : layer.verdict === 'WARN' ? 'warn' : 'pass'">
                {{ layer.verdict }}
              </span>
              <strong>{{ layer.name }}</strong>
              <span>{{ layer.detail }}</span>
            </div>
          </div>

          <div v-if="selected.actions?.length" class="actions-list">
            <span class="label">执行过的动作</span>
            <div v-for="action in selected.actions" :key="action.id + (action.at || '')" class="action-row">
              <span class="chip" :class="action.ok ? 'pass' : action.ok === false ? 'fail' : 'muted'">
                {{ action.state || (action.ok ? '完成' : '记录') }}
              </span>
              <strong>{{ action.name || action.id }}</strong>
              <small>{{ action.detail }}</small>
            </div>
          </div>

          <div class="form">
            <label class="wide">根因
              <textarea v-model="detail.root_cause" rows="2" maxlength="1200" />
            </label>
            <label class="wide">处理结论
              <textarea v-model="detail.resolution_note" rows="3" maxlength="2000" />
            </label>
            <label>状态
              <select v-model="detail.status">
                <option value="open">处理中</option>
                <option value="resolved">已解决</option>
                <option value="partial">部分解决</option>
                <option value="unresolved">未解决</option>
              </select>
            </label>
            <label>错误码<input v-model="detail.error_code" maxlength="120" /></label>
            <label class="wide">标签<input v-model="detail.tags" maxlength="200" /></label>
            <label class="wide">备注<textarea v-model="detail.notes" rows="2" maxlength="2000" /></label>
            <label class="inline"><input v-model="detail.verified" type="checkbox" />人工验证过</label>
          </div>
          <div class="form-actions">
            <button class="btn primary" :disabled="!!busy" @click="saveDetail">保存结论</button>
          </div>
        </div>

        <aside class="detail-side">
          <div class="side-block">
            <span class="label">故障签名</span>
            <code>{{ selected.signature }}</code>
          </div>
          <div class="side-block">
            <span class="label">标签</span>
            <div class="chips">
              <span v-for="tag in selected.tags" :key="tag" class="chip muted">{{ tag }}</span>
              <span v-if="!selected.tags?.length" class="hint">未设置</span>
            </div>
          </div>
          <div class="side-block">
            <span class="label">备注</span>
            <p class="side-text">{{ selected.notes || '无' }}</p>
          </div>
          <div class="side-block">
            <span class="label">AI 分析</span>
            <p class="side-text">{{ selected.ai_text || '无' }}</p>
          </div>
        </aside>
      </div>
    </section>

    <section class="card block">
      <div class="block-head">
        <div>
          <h3>自学习与知识迭代 <span class="count">v{{ learningVersion }}</span></h3>
          <p>案例达到支持度后会升级为知识库规则；每次变更自动归档，可回滚。</p>
        </div>
        <div class="actions">
          <button class="btn secondary" :disabled="!!busy" @click="evolve">
            <AppIcon name="spark" :size="15" />立即迭代
          </button>
          <button class="btn ghost" :disabled="!!busy" @click="loadLearning">刷新</button>
        </div>
      </div>

      <div class="learn-grid">
        <div class="learn-col">
          <div class="sub-head">
            <strong>候选规则</strong>
            <span>{{ candidates.length }}</span>
          </div>
          <div v-if="candidates.length" class="learn-list">
            <article v-for="item in candidates" :key="item.id" class="learn-card">
              <div class="learn-title">
                <strong>{{ item.code }}</strong>
                <span class="chip" :class="item.status === 'adopted' ? 'pass' : item.status === 'update' ? 'warn' : 'muted'">
                  {{ item.status === 'adopted' ? '已采纳' : item.status === 'update' ? '待更新' : '新候选' }}
                </span>
              </div>
              <p>{{ item.root_cause }}</p>
              <div class="chips">
                <span class="chip muted">支持 {{ item.support }}</span>
                <span class="chip pass">成功率 {{ Math.round(item.success_rate * 100) }}%</span>
                <span class="chip muted">置信度 {{ Math.round(item.confidence * 100) }}%</span>
                <span v-if="item.action_id" class="chip pass">动作 {{ item.action_id }}</span>
              </div>
              <div class="learn-actions">
                <button class="btn secondary small" :disabled="!!busy" @click="adopt(item)">
                  {{ item.status === 'adopted' ? '重新采纳' : '采纳为规则' }}
                </button>
              </div>
            </article>
          </div>
          <p v-else class="hint">暂无候选。至少需要 2 条同签名、已解决或部分解决的案例。</p>
        </div>

        <div class="learn-col">
          <div class="sub-head">
            <strong>已采纳规则</strong>
            <span>{{ rules.length }}</span>
          </div>
          <div v-if="rules.length" class="learn-list">
            <article v-for="rule in rules" :key="rule.id" class="learn-card">
              <div class="learn-title">
                <strong>{{ rule.code }}</strong>
                <span class="chip" :class="rule.enabled ? 'pass' : 'muted'">
                  {{ rule.enabled ? '启用' : '停用' }}
                </span>
              </div>
              <p>{{ rule.root_cause }}</p>
              <div class="chips">
                <span class="chip muted">支持 {{ rule.support }}</span>
                <span class="chip pass">成功率 {{ Math.round(rule.success_rate * 100) }}%</span>
                <span class="chip muted">置信度 {{ Math.round(rule.confidence * 100) }}%</span>
                <span v-if="rule.action_id" class="chip pass">动作 {{ rule.action_id }}</span>
              </div>
              <div class="learn-actions">
                <button class="btn ghost small" @click="toggleRule(rule)">{{ rule.enabled ? '停用' : '启用' }}</button>
                <button class="btn ghost small" @click="askDeleteRule(rule)">删除</button>
              </div>
            </article>
          </div>
          <p v-else class="hint">还没有已采纳规则。可以手动采纳候选，或让自动迭代按阈值处理。</p>
        </div>
      </div>

      <div class="versions">
        <span class="label">版本历史</span>
        <button v-for="item in versions.slice(0, 8)" :key="item.version" class="seg" :class="{ on: item.current }" @click="!item.current && askRollback(item.version)">
          v{{ item.version }} · {{ item.rules }} 条
        </button>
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
.exp { display: flex; flex-direction: column; gap: 18px; }
.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.stat { padding: 16px 18px; }
.stat span { display: block; font-size: 11px; color: var(--text-muted); }
.stat strong { display: block; margin-top: 4px; font-size: 24px; font-weight: 600; }
.stat strong.pass { color: var(--pass); }
.stat strong.warn { color: var(--warn); }
.stat strong.fail { color: var(--fail); }
.block { padding: 18px 20px; }
.block-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.block h3 { margin: 0; font-size: 15px; font-weight: 600; }
.block-head p { margin: 6px 0 0; font-size: 12px; color: var(--text-muted); line-height: 1.6; }
.count { margin-left: 6px; font-size: 11px; color: var(--text-muted); font-weight: 400; }
.actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.two-col { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 18px; align-items: start; }
.form-block, .list-block { height: 100%; }
.form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 11px 14px; margin-top: 14px; }
.form label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--text-secondary); }
.form label.wide { grid-column: span 2; }
.form label.inline { flex-direction: row; align-items: center; gap: 8px; padding-top: 20px; }
.form input, .form select, .form textarea {
  padding: 8px 9px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--input);
  color: var(--text);
  font-size: 12px;
  font-family: inherit;
  outline: none;
  resize: vertical;
}
.form input, .form select { height: 32px; }
.form input[type='checkbox'] { width: 14px; height: 14px; }
.form input:focus, .form select:focus, .form textarea:focus { border-color: var(--primary); }
.form-actions { display: flex; align-items: center; gap: 12px; margin-top: 14px; flex-wrap: wrap; }
.hint { margin: 8px 0 0; font-size: 11px; color: var(--text-muted); line-height: 1.6; }
.suggest { margin-top: 14px; display: flex; flex-direction: column; gap: 10px; }
.action-strip { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.label { font-size: 11px; color: var(--text-muted); }
.mini-cases { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px; }
.mini-case {
  display: flex; flex-direction: column; gap: 6px;
  padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border);
  background: var(--surface-alt); color: var(--text); text-align: left; cursor: pointer;
}
.mini-case:hover { border-color: var(--border-strong); }
.mini-case strong { font-size: 12px; }
.mini-case small { font-size: 11px; color: var(--text-muted); line-height: 1.5; }
.score { font-size: 10px; color: var(--primary); }
.filters { display: flex; align-items: center; gap: 8px; margin-top: 14px; }
.search-icon { color: var(--text-muted); flex: 0 0 15px; }
.input {
  flex: 1; min-width: 0; height: 32px; padding: 0 9px;
  border-radius: 8px; border: 1px solid var(--border);
  background: var(--input); color: var(--text); font-size: 12px; outline: none;
}
.input:focus { border-color: var(--primary); }
.status-row { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 10px; }
.seg {
  height: 28px; padding: 0 11px; border-radius: 7px;
  border: 1px solid var(--border); background: var(--input);
  color: var(--text-secondary); font-size: 11px; cursor: pointer;
}
.seg:hover { background: var(--card-hover); color: var(--text); }
.seg.on { border-color: var(--primary); background: var(--primary-soft); color: var(--text); }
.case-list { display: flex; flex-direction: column; gap: 7px; margin-top: 12px; max-height: 560px; overflow-y: auto; padding-right: 4px; }
.case-row {
  display: flex; align-items: flex-start; gap: 9px;
  padding: 9px 10px; border-radius: 8px; border: 1px solid var(--border);
  background: var(--surface-alt); color: var(--text); text-align: left; cursor: pointer;
}
.case-row:hover { border-color: var(--border-strong); }
.case-row.on { border-color: var(--primary); background: var(--primary-soft); }
.case-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.case-body strong { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.case-body small { font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.case-meta { display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted); white-space: nowrap; }
.empty-row { margin-top: 14px; font-size: 12px; color: var(--text-muted); }
.detail-block { border-color: var(--border-strong); }
.detail-grid { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 20px; margin-top: 14px; }
.detail-main { min-width: 0; }
.chips { display: flex; gap: 6px; flex-wrap: wrap; }
.layers { display: flex; flex-direction: column; gap: 6px; margin: 12px 0; }
.layer-row {
  display: flex; align-items: baseline; gap: 8px; padding: 7px 9px;
  border-radius: 7px; background: var(--surface-alt); font-size: 11px;
}
.layer-row strong { font-size: 11px; white-space: nowrap; }
.layer-row span:last-child { color: var(--text-muted); line-height: 1.5; }
.actions-list { margin: 12px 0; display: flex; flex-direction: column; gap: 6px; }
.action-row {
  display: flex; align-items: baseline; gap: 8px; padding: 7px 9px;
  border-radius: 7px; background: var(--surface-alt); font-size: 11px;
}
.action-row strong { white-space: nowrap; }
.action-row small { color: var(--text-muted); }
.detail-side { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.side-block { padding: 10px 12px; border-radius: 8px; background: var(--surface-alt); border: 1px solid var(--border); }
.side-block code { display: block; margin-top: 5px; font-family: Consolas, monospace; font-size: 10px; color: var(--text-secondary); word-break: break-all; }
.side-text { margin: 6px 0 0; font-size: 11px; color: var(--text-secondary); line-height: 1.6; white-space: pre-wrap; }
.learn-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin-top: 14px; }
.learn-col { min-width: 0; }
.sub-head { display: flex; justify-content: space-between; align-items: center; padding-bottom: 8px; border-bottom: 1px solid var(--divider); font-size: 12px; }
.sub-head span { color: var(--text-muted); font-size: 11px; }
.learn-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; max-height: 430px; overflow-y: auto; padding-right: 4px; }
.learn-card { padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface-alt); }
.learn-title { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.learn-title strong { font-size: 12px; }
.learn-card p { margin: 6px 0; font-size: 11px; color: var(--text-muted); line-height: 1.5; }
.learn-actions { display: flex; gap: 6px; margin-top: 8px; }
.versions { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--divider); }
.notice { margin: 0; padding: 10px 14px; border-radius: 8px; font-size: 12px; line-height: 1.6; }
.notice.fail { background: var(--fail-soft); color: var(--fail); }
.notice.pass { background: var(--pass-soft); color: var(--pass); }
.notice.warn { background: var(--warn-soft); color: var(--warn); }
.modal-text { white-space: pre-wrap; margin: 0; font-size: 13px; line-height: 1.7; }
.btn.small { height: 26px; padding: 0 9px; font-size: 11px; }
@media (max-width: 1200px) {
  .two-col { grid-template-columns: minmax(0, 1fr); }
  .detail-grid { grid-template-columns: minmax(0, 1fr); }
  .learn-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 900px) {
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
