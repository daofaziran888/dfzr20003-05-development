<template>
  <section class="page loan-page" data-testid="loan-transfer">
    <header class="page-head">
      <div>
        <h2>巡展调拨与逐件交接</h2>
        <p class="page-desc">
          策展人按借展展品清单成组批量调拨；作品创作台凭逐件交接签单交付或退回指定实物。
          同件实物展期冲突只能由一场展览接收，同清单重传沿用原交接凭据。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn ghost" type="button" data-testid="loan-reload" @click="reloadAll">刷新数据</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">批量调拨单</span>
        <strong class="stat-value">{{ batches.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待交付签单</span>
        <strong class="stat-value">{{ countByStatus('待交付') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">在途签单</span>
        <strong class="stat-value">{{ countByStatus('在途') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已签收在展</span>
        <strong class="stat-value">{{ countByStatus('已签收') }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已退回</span>
        <strong class="stat-value">{{ countByStatus('已退回') }}</strong>
      </article>
    </div>

    <p v-if="feedback" class="feedback" :class="feedbackOk ? 'ok' : 'err'" data-testid="loan-feedback">
      {{ feedback }}
    </p>

    <!-- 策展人：借展展品清单批量调拨 -->
    <section class="panel" data-testid="batch-panel">
      <h3>① 策展人 · 批量调拨（按借展展品清单成组提交）</h3>
      <div class="form-grid">
        <div class="form-block">
          <span class="block-title">选择巡展安排（展期冲突的同件实物只能归一场）</span>
          <label
            v-for="exh in exhibitions"
            :key="exh.id"
            class="pick-card"
            :class="{ active: selectedExhibitionId === exh.id }"
          >
            <input v-model="selectedExhibitionId" type="radio" name="exhibition" :value="exh.id" />
            <div>
              <strong>{{ exh.展览主题 }}</strong>
              <p>{{ exh.巡展馆 }} · {{ exh.展期开始 }} 至 {{ exh.展期结束 }}</p>
            </div>
          </label>
        </div>
        <div class="form-block">
          <span class="block-title">勾选借展实物（可多选成组）</span>
          <label
            v-for="art in artifacts"
            :key="art.id"
            class="pick-card"
            :class="{ active: selectedArtifactIds.includes(art.id) }"
          >
            <input
              v-model="selectedArtifactIds"
              type="checkbox"
              :value="art.id"
              :data-testid="`pick-artifact-${art.id}`"
            />
            <div>
              <strong>{{ art.实物名称 }}（{{ art.实物编号 }}）</strong>
              <p>当前持有：{{ art.当前持有方 }} · 作品登记号 {{ art.登记编号 }}</p>
            </div>
          </label>
        </div>
      </div>
      <div class="page-actions">
        <button class="btn primary" type="button" data-testid="submit-batch" :disabled="submitting" @click="onSubmitBatch">
          {{ submitting ? '提交中…' : '提交批量调拨' }}
        </button>
        <span class="hint">同一批清单重复提交将沿用原调拨单与已签收凭据，不会重复建单</span>
      </div>
    </section>

    <!-- 调拨单与逐件签单总览 -->
    <section class="panel" data-testid="batch-list">
      <h3>② 批量调拨单 · 逐件交接签单总览</h3>
      <table v-if="batches.length" class="data-table">
        <thead>
          <tr>
            <th>调拨单</th>
            <th>巡展安排</th>
            <th>展期</th>
            <th>交接凭据 / 实物</th>
            <th>单据状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="batch in batches" :key="batch.id">
            <td>{{ batch.调拨单编号 }}</td>
            <td>{{ batch.展览主题 }}<br /><span class="muted">{{ batch.巡展馆 }}</span></td>
            <td>{{ batch.展期起止 }}</td>
            <td>
              <div v-for="note in batch.交接签单" :key="note.id" class="note-line">
                <span class="badge" :data-status="note.状态">{{ note.状态 }}</span>
                {{ note.交接凭据编号 }} · {{ note.实物名称 }}（{{ note.实物编号 }}）
                <span v-if="note.来源凭据编号" class="muted">补件自 {{ note.来源凭据编号 }}</span>
              </div>
            </td>
            <td><span class="badge" :data-status="batch.状态">{{ batch.状态 }}</span></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="empty-state">暂无调拨单，请先在上方提交批量调拨</p>
    </section>

    <!-- 作品创作台：逐件交接 -->
    <section class="panel" data-testid="handover-panel">
      <h3>③ 作品创作台 · 逐件交接签单（确认下一馆拿到哪一件、属哪次巡展）</h3>
      <div class="filter-chips">
        <button
          v-for="chip in statusChips"
          :key="chip"
          class="btn"
          :class="{ primary: statusFilter === chip }"
          type="button"
          @click="statusFilter = chip"
        >
          {{ chip === '' ? '全部' : chip }}
        </button>
      </div>
      <table v-if="filteredNotes.length" class="data-table">
        <thead>
          <tr>
            <th>交接凭据编号</th>
            <th>巡展安排</th>
            <th>实物</th>
            <th>状态</th>
            <th>逐件操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="note in filteredNotes" :key="note.id" :data-testid="`note-row-${note.id}`">
            <td>{{ note.交接凭据编号 }}</td>
            <td>{{ note.巡展安排 }}</td>
            <td>{{ note.实物名称 }}（{{ note.实物编号 }}）</td>
            <td><span class="badge" :data-status="note.状态">{{ note.状态 }}</span></td>
            <td class="row-actions">
              <button
                v-if="note.状态 === '待交付'"
                class="link"
                type="button"
                :data-testid="`deliver-${note.id}`"
                @click="onNoteAction('deliver', note)"
              >
                交付实物
              </button>
              <template v-else-if="note.状态 === '在途'">
                <button class="link" type="button" :data-testid="`receive-${note.id}`" @click="onNoteAction('receive', note)">
                  当日收件确认（签收）
                </button>
                <button class="link danger" type="button" :data-testid="`return-${note.id}`" @click="onNoteAction('return', note)">
                  退回该件
                </button>
              </template>
              <button
                v-else-if="note.状态 === '已退回'"
                class="link"
                type="button"
                :data-testid="`supplement-${note.id}`"
                @click="openSupplement(note)"
              >
                补件
              </button>
              <span v-else class="muted">已签收在展，凭原编号 {{ note.交接凭据编号 }} 无须再签</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="empty-state">当前筛选下没有交接签单</p>
    </section>

    <!-- 补件弹窗：为已退回签单选择替代实物，沿用原凭据编号 -->
    <div v-if="supplementTarget" class="modal-backdrop" data-testid="supplement-modal">
      <form class="modal" @submit.prevent="confirmSupplement">
        <h3>补件 · 沿用原交接凭据 {{ supplementTarget.交接凭据编号 }}</h3>
        <p class="muted">巡展安排：{{ supplementTarget.巡展安排 }}；退回实物：{{ supplementTarget.实物名称 }}</p>
        <label v-for="art in supplementCandidates" :key="art.id" class="pick-card">
          <input v-model="replacementId" type="radio" name="replacement" :value="art.id" />
          <div>
            <strong>{{ art.实物名称 }}（{{ art.实物编号 }}）</strong>
            <p>当前持有：{{ art.当前持有方 }}</p>
          </div>
        </label>
        <p v-if="!supplementCandidates.length" class="empty-state">创作台暂无可用替代实物</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="supplementTarget = null">取消</button>
          <button class="btn primary" type="submit" :disabled="replacementId === null">确认补件</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  getArtifacts,
  getBatches,
  getExhibitions,
  getNotes,
  noteAction,
  submitBatch,
  supplementNote,
  type Artifact,
  type HandoverNote,
  type LoanBatch,
  type LoanExhibition,
  type NoteStatus,
} from '@/api/loan-service'

const artifacts = ref<Artifact[]>([])
const exhibitions = ref<LoanExhibition[]>([])
const batches = ref<LoanBatch[]>([])
const notes = ref<HandoverNote[]>([])

const selectedExhibitionId = ref<number | null>(null)
const selectedArtifactIds = ref<number[]>([])
const submitting = ref(false)
const feedback = ref('')
const feedbackOk = ref(true)
const statusFilter = ref<'' | NoteStatus>('')
const statusChips: Array<'' | NoteStatus> = ['', '待交付', '在途', '已签收', '已退回']

const supplementTarget = ref<HandoverNote | null>(null)
const replacementId = ref<number | null>(null)

const allNotes = computed<HandoverNote[]>(() =>
  batches.value.flatMap((batch) => batch.交接签单),
)

const filteredNotes = computed<HandoverNote[]>(() =>
  statusFilter.value === '' ? allNotes.value : allNotes.value.filter((n) => n.状态 === statusFilter.value),
)

const supplementCandidates = computed<Artifact[]>(() =>
  artifacts.value.filter((art) => art.当前持有方 === '作品创作台'),
)

function countByStatus(status: NoteStatus): number {
  return notes.value.filter((n) => n.状态 === status).length
}

function showFeedback(message: string, ok: boolean) {
  feedback.value = message
  feedbackOk.value = ok
}

async function reloadAll() {
  const [artList, exhList, batchList, noteList] = await Promise.all([
    getArtifacts(),
    getExhibitions(),
    getBatches(),
    getNotes(),
  ])
  artifacts.value = artList
  exhibitions.value = exhList
  batches.value = batchList
  notes.value = noteList
  if (selectedExhibitionId.value === null && exhList.length) {
    selectedExhibitionId.value = exhList[0].id
  }
}

async function onSubmitBatch() {
  if (selectedExhibitionId.value === null) {
    showFeedback('请先选择一场巡展安排', false)
    return
  }
  if (!selectedArtifactIds.value.length) {
    showFeedback('借展展品清单为空，请至少勾选一件实物', false)
    return
  }
  submitting.value = true
  try {
    const result = await submitBatch(selectedExhibitionId.value, [...selectedArtifactIds.value])
    showFeedback(result.message, true)
    selectedArtifactIds.value = []
    await reloadAll()
  } catch (error) {
    showFeedback(error instanceof Error ? error.message : '批量调拨失败', false)
  } finally {
    submitting.value = false
  }
}

async function onNoteAction(action: 'deliver' | 'receive' | 'return', note: HandoverNote) {
  try {
    const result = await noteAction(action, note.id)
    showFeedback(result.message, true)
    await reloadAll()
  } catch (error) {
    showFeedback(error instanceof Error ? error.message : '交接操作失败', false)
  }
}

function openSupplement(note: HandoverNote) {
  supplementTarget.value = note
  replacementId.value = null
}

async function confirmSupplement() {
  if (supplementTarget.value === null || replacementId.value === null) return
  try {
    const result = await supplementNote(supplementTarget.value.id, replacementId.value)
    showFeedback(result.message, true)
    supplementTarget.value = null
    await reloadAll()
  } catch (error) {
    showFeedback(error instanceof Error ? error.message : '补件失败', false)
  }
}

onMounted(() => {
  reloadAll().catch((error: unknown) => {
    showFeedback(error instanceof Error ? error.message : '巡展调拨数据加载失败', false)
  })
})
</script>

<style scoped>
.loan-page .panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.loan-page h3 {
  margin: 0 0 12px;
  font-size: 15px;
}
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.form-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.block-title {
  font-size: 13px;
  color: var(--muted);
}
.pick-card {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 10px;
  cursor: pointer;
  margin: 0;
}
.pick-card.active {
  border-color: var(--brand);
  background: #f0f6ff;
}
.pick-card p {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.hint {
  font-size: 12px;
  color: var(--muted);
  align-self: center;
}
.feedback {
  border-radius: 6px;
  padding: 8px 12px;
  font-size: 13px;
  margin: 0 0 12px;
}
.feedback.ok {
  background: #ecfdf3;
  color: #027a48;
  border: 1px solid #abefc6;
}
.feedback.err {
  background: #fef3f2;
  color: #b42318;
  border: 1px solid #fecdca;
}
.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 12px;
  background: #eef2f6;
  color: #475467;
  white-space: nowrap;
}
.badge[data-status='在途'] {
  background: #eff8ff;
  color: #175cd3;
}
.badge[data-status='已签收'],
.badge[data-status='已完成'] {
  background: #ecfdf3;
  color: #027a48;
}
.badge[data-status='已退回'] {
  background: #fef3f2;
  color: #b42318;
}
.badge[data-status='调拨中'] {
  background: #fffaeb;
  color: #b54708;
}
.note-line {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 2px 0;
  font-size: 13px;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
.filter-chips {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}
.link.danger {
  color: #b42318;
}
@media (max-width: 900px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
