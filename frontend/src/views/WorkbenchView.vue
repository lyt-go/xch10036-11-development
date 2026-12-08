<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
          <th>关联</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
          <td>
            <button
              class="link"
              type="button"
              :data-testid="`cross-ref-${row.id}`"
              @click="toggleRefs(row)"
            >
              {{ expandedRow === row.id ? '收起' : '查看关联' }}
            </button>
            <button
              v-if="meta.key === 'defect_record'"
              class="link"
              type="button"
              :data-testid="`approval-check-${row.id}`"
              @click="toggleApprovalCheck(row)"
            >
              {{ approvalCheckRow === row.id ? '收起核对' : '批准核对' }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 跨模块关联面板 -->
    <div v-if="expandedRow && crossRefs" class="cross-ref-panel" data-testid="cross-ref-panel">
      <h4>关联信息 - {{ crossRefs.entry?.status || '未知' }}</h4>
      <div v-if="crossRefs.total_outgoing === 0 && crossRefs.total_incoming === 0" class="cross-empty">
        暂无跨模块关联
      </div>
      <div v-if="crossRefs.total_outgoing > 0" class="cross-section">
        <h5>出向关联 ({{ crossRefs.total_outgoing }})</h5>
        <ul>
          <li v-for="ref in crossRefs.refs?.outgoing" :key="`out-${ref.module}-${ref.id}`" class="cross-item out">
            <span class="cross-type">{{ ref.ref_type }}</span>
            <span class="cross-module">{{ ref.module }}</span>
            <span class="cross-summary">{{ ref.summary || `#${ref.id}` }}</span>
          </li>
        </ul>
      </div>
      <div v-if="crossRefs.total_incoming > 0" class="cross-section">
        <h5>入向关联 ({{ crossRefs.total_incoming }})</h5>
        <ul>
          <li v-for="ref in crossRefs.refs?.incoming" :key="`in-${ref.module}-${ref.id}`" class="cross-item in">
            <span class="cross-type">{{ ref.ref_type }}</span>
            <span class="cross-module">{{ ref.module }}</span>
            <span class="cross-summary">{{ ref.summary || `#${ref.id}` }}</span>
          </li>
        </ul>
      </div>
    </div>

    <!-- 病害批准核对面板：确认哪张维修批准有效、欠签找谁 -->
    <div v-if="approvalCheckRow && approvalCheck" class="cross-ref-panel approval-panel" data-testid="approval-check-panel">
      <h4>批准核对 - {{ approvalCheck.病害编号 }}（{{ approvalCheck.对应桥梁 }}）</h4>
      <p :class="approvalCheck.可执行 ? 'approval-ok' : 'approval-warn'">
        {{ approvalCheck.message }}
      </p>
      <div v-for="plan in approvalCheck.方案核对" :key="plan.方案编号" class="cross-section">
        <h5>{{ plan.方案编号 }} · {{ plan.方案状态 }} · 工序「{{ plan.审批工序 }}」</h5>
        <ul>
          <li v-for="item in plan.可执行批准" :key="`ok-${item.批准编号}`" class="cross-item out">
            <span class="cross-type">可执行</span>
            <span class="cross-module">{{ item.批准编号 }}</span>
            <span class="cross-summary">{{ item.审批人 }}（{{ item.批准来源 }}）{{ item.说明 }}</span>
          </li>
          <li v-for="item in plan.核对不通过" :key="`bad-${item.批准编号}`" class="cross-item in">
            <span class="cross-type">不通过</span>
            <span class="cross-module">{{ item.批准编号 }}</span>
            <span class="cross-summary">{{ item.说明 }}</span>
          </li>
          <li v-for="item in plan.受理中请求" :key="`pend-${item.批准编号}`" class="cross-item">
            <span class="cross-type">受理中</span>
            <span class="cross-module">{{ item.批准编号 }}</span>
            <span class="cross-summary">{{ item.审批人 }} 待接续</span>
          </li>
        </ul>
      </div>
      <div class="cross-section">
        <h5>欠签字时下一步审批人</h5>
        <ul>
          <li v-for="who in approvalCheck.下一步审批人" :key="`who-${who.方案编号}-${who.审批人}`" class="cross-item out">
            <span class="cross-type">{{ who.身份 }}</span>
            <span class="cross-module">{{ who.审批人 }}</span>
            <span class="cross-summary">
              {{ who.方案编号 }} / {{ who.审批工序 }}
              <template v-if="who.委托编号">（委托 {{ who.委托编号 }}，截止 {{ who.授权截止 }}）</template>
            </span>
          </li>
        </ul>
      </div>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  fetchCrossRefs,
  fetchDefectApprovalCheck,
} from '@/api/backend-service'
import type { DefectApprovalCheck, EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const expandedRow = ref<number | null>(null)
const crossRefs = ref<{
  entry: Record<string, unknown>
  refs: { outgoing: Array<{ module: string; id: number; ref_type: string; summary: string | null }>; incoming: Array<{ module: string; id: number; ref_type: string; summary: string | null }> }
  total_outgoing: number
  total_incoming: number
} | null>(null)

async function toggleRefs(row: EntryRow) {
  if (expandedRow.value === row.id) {
    expandedRow.value = null
    crossRefs.value = null
    return
  }
  expandedRow.value = Number(row.id)
  crossRefs.value = null
  try {
    crossRefs.value = await fetchCrossRefs(meta.key, Number(row.id))
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : '关联信息加载失败'
  }
}

const approvalCheckRow = ref<number | null>(null)
const approvalCheck = ref<DefectApprovalCheck | null>(null)

async function toggleApprovalCheck(row: EntryRow) {
  if (approvalCheckRow.value === row.id) {
    approvalCheckRow.value = null
    approvalCheck.value = null
    return
  }
  approvalCheckRow.value = Number(row.id)
  approvalCheck.value = null
  try {
    approvalCheck.value = await fetchDefectApprovalCheck(String(row['病害编号']))
  } catch (e) {
    errorMessage.value = e instanceof Error ? e.message : '批准核对加载失败'
  }
}

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.cross-ref-panel {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 16px;
  margin: 16px 0;
}
.cross-ref-panel h4 {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1e293b;
}
.cross-ref-panel h5 {
  margin: 8px 0 4px;
  font-size: 13px;
  color: #64748b;
}
.cross-empty {
  color: #94a3b8;
  font-size: 13px;
  padding: 8px 0;
}
.cross-section ul {
  list-style: none;
  padding: 0;
  margin: 0;
}
.cross-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  font-size: 13px;
  border-radius: 4px;
}
.cross-item.out {
  background: #eff6ff;
  color: #1d4ed8;
}
.cross-item.in {
  background: #f0fdf4;
  color: #15803d;
}
.cross-type {
  font-size: 11px;
  padding: 1px 6px;
  background: rgba(0,0,0,0.06);
  border-radius: 3px;
  white-space: nowrap;
}
.cross-module {
  font-weight: 600;
  white-space: nowrap;
}
.cross-summary {
  color: #475569;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.approval-panel .approval-ok {
  color: #15803d;
  font-weight: 600;
}
.approval-panel .approval-warn {
  color: #b45309;
  font-weight: 600;
}
.approval-panel .cross-item:not(.out):not(.in) {
  background: #fef3c7;
  color: #92400e;
}
</style>