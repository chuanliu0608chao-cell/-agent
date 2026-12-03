<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { bridgeAvailable, call, waitBridge } from '../bridge'

interface Entry {
  code: string
  aliases: string[]
  scene: string
  root_cause: string
  checks: string[]
  action: string
  risk: string
  action_id: string
  _hit?: string
}

interface TreeNode {
  title?: string
  question?: string
  yes?: string
  no?: string
  is_conclusion?: boolean
}

const router = useRouter()
const entries = ref<Entry[]>([])
const allEntries = ref<Entry[]>([])
const scenes = ref<string[]>([])
const stats = ref({ total: 0, executable: 0, advisory: 0 })
const query = ref('')
const scene = ref('全部')
const expanded = ref('')
const busy = ref('')
const error = ref('')
const previewMode = ref(false)
const treeOpen = ref(false)
const nodeId = ref('start')
const node = ref<TreeNode | null>(null)

const riskMeta: Record<string, { label: string; cls: string }> = {
  low: { label: '低风险', cls: 'pass' },
  medium: { label: '中风险', cls: 'warn' },
  high: { label: '高风险', cls: 'fail' },
}

const filtered = computed(() => {
  if (scene.value === '全部') return entries.value
  return entries.value.filter((e) => e.scene === scene.value)
})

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
  await loadAll()
  await loadNode('start')
}

async function loadAll() {
  try {
    const res = await call<{
      ok: boolean
      items: Entry[]
      scenes: string[]
      stats: { total: number; executable: number; advisory: number }
      error?: string
    }>('knowledge_list')
    if (!res.ok) throw new Error(res.error || '读取失败')
    entries.value = res.items || []
    allEntries.value = res.items || []
    scenes.value = res.scenes || []
    stats.value = res.stats || stats.value
  } catch (err) {
    error.value = msg(err)
  }
}

async function search() {
  const text = query.value.trim()
  error.value = ''
  if (!text) {
    entries.value = allEntries.value
    return
  }
  busy.value = '检索'
  try {
    const res = await call<{ ok: boolean; items: Entry[]; error?: string }>('knowledge_search', text)
    if (!res.ok) throw new Error(res.error || '检索失败')
    entries.value = res.items || []
  } catch (err) {
    error.value = msg(err)
  } finally {
    busy.value = ''
  }
}

function clearSearch() {
  query.value = ''
  scene.value = '全部'
  expanded.value = ''
  entries.value = allEntries.value
}

function pickScene(value: string) {
  scene.value = value
}

function toggle(code: string) {
  expanded.value = expanded.value === code ? '' : code
}

async function loadNode(id: string) {
  try {
    const res = await call<{ ok: boolean; id: string; node: TreeNode; error?: string }>(
      'decision_node', id,
    )
    if (!res.ok) throw new Error(res.error || '读取失败')
    nodeId.value = res.id
    node.value = res.node
  } catch (err) {
    error.value = msg(err)
  }
}

function restartTree() {
  loadNode('start')
}

interface Suggestion {
  step: string
  verdict: string
  layer: string
  action_id?: string | null
  action_name?: string
}

const suggestions = ref<Suggestion[]>([])
const suggestBusy = ref(false)

async function loadSuggestions() {
  if (suggestBusy.value) return
  suggestBusy.value = true
  error.value = ''
  try {
    const res = await call<{ ok: boolean; steps?: Suggestion[]; error?: string }>(
      'diagnosis_suggestions',
    )
    if (!res.ok) throw new Error(res.error || '需要先执行一次诊断')
    suggestions.value = res.steps || []
  } catch (err) {
    error.value = msg(err)
  } finally {
    suggestBusy.value = false
  }
}

function gotoRepair() {
  router.push({ name: 'repair' })
}

onMounted(boot)
</script>

<template>
  <div class="kb">
    <section class="stats">
      <article class="card stat">
        <span>知识库条目</span>
        <strong>{{ stats.total }}</strong>
      </article>
      <article class="card stat">
        <span>关联白名单动作</span>
        <strong class="pass">{{ stats.executable }}</strong>
      </article>
      <article class="card stat">
        <span>仅文字建议</span>
        <strong class="warn">{{ stats.advisory }}</strong>
      </article>
    </section>

    <section class="card block">
      <div class="row">
        <AppIcon name="search" :size="16" class="search-icon" />
        <input
          v-model="query"
          class="input"
          placeholder="错误码、别名或中文现象：0x11b / 0x709 / 80070035 / 卡纸 / SMB签名"
          @keyup.enter="search"
        />
        <button class="btn primary" :disabled="!!busy" @click="search">搜索</button>
        <button v-if="query || scene !== '全部'" class="btn ghost" @click="clearSearch">清空</button>
        <button class="btn secondary" @click="router.push({ name: 'manual_library' })">
          <AppIcon name="book" :size="15" />
          维修手册库
        </button>
        <span v-if="busy" class="chip muted">{{ busy }}…</span>
        <span v-if="previewMode" class="chip muted">浏览器预览 · 无后端</span>
      </div>
      <div class="scenes">
        <span class="label">场景</span>
        <button class="seg" :class="{ on: scene === '全部' }" @click="pickScene('全部')">全部</button>
        <button
          v-for="item in scenes"
          :key="item"
          class="seg"
          :class="{ on: scene === item }"
          @click="pickScene(item)"
        >
          {{ item }}
        </button>
      </div>
    </section>

    <section class="card block tree">
      <div class="block-head">
        <div>
          <h3>故障决策树</h3>
          <p>按现象逐步问答，最后给出处置结论。</p>
        </div>
        <button class="btn ghost" @click="treeOpen = !treeOpen">
          {{ treeOpen ? '收起' : '展开' }}
        </button>
      </div>
      <template v-if="treeOpen && node">
        <div class="diag-suggest">
          <div class="suggest-head">
            <span>基于最近一次诊断的排查顺序</span>
            <button class="btn ghost small" :disabled="suggestBusy" @click="loadSuggestions">
              {{ suggestBusy ? '读取中…' : '生成建议' }}
            </button>
          </div>
          <div v-if="suggestions.length" class="suggest-list">
            <div v-for="(item, idx) in suggestions" :key="idx" class="suggest-row">
              <span
                class="chip"
                :class="item.verdict === 'FAIL' ? 'fail' : item.verdict === 'WARN' ? 'warn' : 'muted'"
              >
                {{ item.verdict }}
              </span>
              <span class="suggest-text">{{ item.step }}</span>
              <button v-if="item.action_id" class="btn ghost small" @click="gotoRepair">
                {{ item.action_name || item.action_id }}
              </button>
            </div>
          </div>
          <p v-else class="hint">先到「智能诊断」执行一次诊断，这里会按异常层给出动作顺序。</p>
        </div>
        <div class="tree-body" :class="{ conclusion: node.is_conclusion }">
          <strong>{{ node.title }}</strong>
          <p>{{ node.question }}</p>
        </div>
        <div class="tree-actions">
          <template v-if="node.is_conclusion">
            <button class="btn primary" @click="restartTree">重新开始</button>
          </template>
          <template v-else>
            <button class="btn primary" @click="loadNode(node.yes || 'start')">是</button>
            <button class="btn secondary" @click="loadNode(node.no || 'start')">否</button>
          </template>
          <span class="step">当前节点：{{ nodeId }}</span>
        </div>
      </template>
    </section>

    <div class="result-head">
      <h3>检索结果</h3>
      <span>{{ filtered.length }} 条{{ query.trim() ? ` · 关键词「${query.trim()}」` : '' }}</span>
    </div>

    <div v-if="filtered.length" class="entries">
      <article
        v-for="entry in filtered"
        :key="entry.code"
        class="card entry"
        :class="{ open: expanded === entry.code }"
      >
        <div class="entry-head" @click="toggle(entry.code)">
          <div class="entry-title">
            <strong>{{ entry.code }}</strong>
            <span class="scene">{{ entry.scene }}</span>
          </div>
          <div class="chips">
            <span v-if="entry._hit" class="chip muted">命中：{{ entry._hit }}</span>
            <span class="chip" :class="riskMeta[entry.risk]?.cls || 'muted'">
              {{ riskMeta[entry.risk]?.label || entry.risk }}
            </span>
            <span class="chip" :class="entry.action_id ? 'pass' : 'muted'">
              {{ entry.action_id ? '可执行' : '仅建议' }}
            </span>
          </div>
        </div>

        <p class="root" @click="toggle(entry.code)">{{ entry.root_cause }}</p>

        <div v-if="expanded === entry.code" class="detail">
          <div class="section">
            <span class="label">必查证据</span>
            <ul>
              <li v-for="check in entry.checks || []" :key="check">{{ check }}</li>
            </ul>
          </div>
          <div class="section">
            <span class="label">建议维修动作</span>
            <p>{{ entry.action }}</p>
          </div>
          <div class="section">
            <span class="label">别名</span>
            <p class="mono">{{ (entry.aliases || []).join(' / ') }}</p>
          </div>
          <div class="entry-foot">
            <template v-if="entry.action_id">
              <span>关联白名单动作：{{ entry.action_id }}</span>
              <button class="btn secondary small" @click="gotoRepair">前往修复中心</button>
            </template>
            <span v-else>未关联白名单动作，仅提供维修建议，不提供一键执行。</span>
          </div>
        </div>
      </article>
    </div>

    <section v-else class="card empty">
      <p>没有匹配的知识库条目</p>
      <span>换一个错误码写法或清空筛选条件。知识库由内置条目与 data/knowledge 下的手册组成。</span>
    </section>

    <p v-if="error" class="notice fail">{{ error }}</p>
  </div>
</template>

<style scoped>
.kb {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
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
.stat strong.pass {
  color: var(--pass);
}
.stat strong.warn {
  color: var(--warn);
}
.block {
  padding: 18px 20px;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.search-icon {
  color: var(--text-muted);
  flex: 0 0 16px;
}
.input {
  flex: 1;
  min-width: 0;
  height: 34px;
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
.scenes {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 12px;
  flex-wrap: wrap;
}
.label {
  font-size: 11px;
  color: var(--text-muted);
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
.seg.on {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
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
.tree-body {
  margin-top: 14px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.tree-body.conclusion {
  background: var(--primary-soft);
  border-color: var(--primary);
}
.tree-body strong {
  font-size: 13px;
}
.tree-body p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
  white-space: pre-wrap;
}
.tree-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}
.step {
  margin-left: auto;
  font-size: 11px;
  color: var(--text-muted);
  font-family: Consolas, "Cascadia Mono", monospace;
}
.result-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-top: 4px;
}
.result-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.result-head span {
  font-size: 11px;
  color: var(--text-muted);
}
.entries {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.entry {
  padding: 14px 18px;
  cursor: pointer;
  transition: border-color 0.15s;
}
.entry.open {
  border-color: var(--primary);
}
.entry-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.entry-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}
.entry-title strong {
  font-family: Consolas, "Cascadia Mono", monospace;
  font-size: 14px;
  font-weight: 600;
}
.scene {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}
.chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.root {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.detail {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--divider);
}
.section {
  margin-top: 10px;
}
.section .label {
  display: block;
  margin-bottom: 4px;
  font-weight: 600;
}
.section ul {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.8;
}
.section p {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
}
.mono {
  font-family: Consolas, "Cascadia Mono", monospace;
  color: var(--text-muted);
}
.entry-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
  font-size: 11px;
  color: var(--text-muted);
}
.entry-foot .btn {
  margin-left: auto;
}
.btn.small {
  height: 28px;
  padding: 0 12px;
  font-size: 12px;
}
.empty {
  padding: 36px 26px;
  text-align: center;
}
.empty p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.empty span {
  display: block;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-muted);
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
.diag-suggest {
  margin-top: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.suggest-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11px;
  color: var(--text-muted);
}
.suggest-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}
.suggest-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-secondary);
}
.suggest-text {
  flex: 1;
  min-width: 0;
}
</style>