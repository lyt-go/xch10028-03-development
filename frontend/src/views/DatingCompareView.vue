<template>
  <section class="page compare-page" data-testid="compare-view" :data-stratum="selected">
    <header class="page-head">
      <div>
        <h2>年代比对视图</h2>
        <p class="page-desc">
          按「同一样袋 + 同一取样层位」比对两个实验室的测年区间，为地层剖面出具
          <strong>地层年代解释单</strong>。两个可比区间不相交时保留各自区间与实验来源，
          不生成已经确定的单个年代；剖面发布、复测触发与引用回查均沿解释单闭环。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="compare-reload" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '读取中…' : '刷新比对' }}
        </button>
      </div>
    </header>

    <ol class="flow-steps" data-testid="flow-steps">
      <li v-for="step in workflow" :key="step.key" :class="{ done: step.done }">
        <span class="flow-no">{{ step.done ? '✓' : step.step }}</span>
        <span class="flow-label">{{ step.label }}</span>
      </li>
    </ol>

    <div class="selector-bar">
      <label class="stratum-picker">
        <span>地层剖面层位</span>
        <select v-model="selected" data-testid="stratum-select" @change="loadAll">
          <option v-for="s in strata" :key="s.stratum_code" :value="s.stratum_code">
            {{ s.stratum_code }}（{{ s.trench_code }}）{{ s.description.slice(0, 16) }}
          </option>
        </select>
      </label>
      <span class="rule-hint">比对键：样袋编号 + 取样层位；取自相邻层的同编号样袋不参与本层比对</span>
    </div>

    <p v-if="error" class="error-text banner" role="alert" data-testid="page-error">{{ error }}</p>
    <p v-if="notice" class="notice-text banner" role="status" data-testid="action-notice">{{ notice }}</p>

    <template v-if="bundle && comparison">
      <!-- 原样袋核来历 -->
      <section class="panel" data-testid="bag-panel">
        <h3>① 原样袋核来历</h3>
        <div class="bag-grid">
          <article v-for="bag in comparison.bags" :key="'bag-' + bag.id" class="bag-card" data-testid="canonical-bag">
            <div class="bag-code">
              {{ bag.bag_code }}
              <span class="tag tag-ok">本层原样袋 · {{ bag.stratum_code }}</span>
            </div>
            <dl class="kv">
              <dt>所属探方</dt><dd>{{ bag.trench_code }}</dd>
              <dt>取样信息</dt><dd>{{ bag.sampler }} · {{ bag.sampled_at }} · {{ bag.method }}</dd>
              <dt>取样目的</dt><dd>{{ bag.purpose }}</dd>
              <dt>档案状态</dt><dd>{{ bag.status }}</dd>
              <dt>封袋备注</dt><dd>{{ bag.remark }}</dd>
            </dl>
          </article>
          <article v-for="bag in comparison.same_code_other_bags" :key="'adj-' + bag.id"
                   class="bag-card bag-excluded" data-testid="adjacent-bag">
            <div class="bag-code">
              {{ bag.bag_code }}
              <span class="tag tag-warn">相邻层同编号 · 不参与本层比对</span>
            </div>
            <dl class="kv">
              <dt>实际层位</dt><dd>{{ bag.stratum_code }} / {{ bag.trench_code }}</dd>
              <dt>取样信息</dt><dd>{{ bag.sampler }} · {{ bag.sampled_at }} · {{ bag.method }}</dd>
              <dt>排除依据</dt><dd>{{ bag.remark }}</dd>
            </dl>
          </article>
        </div>
      </section>

      <!-- 区间比对 -->
      <section class="panel" data-testid="compare-panel">
        <h3>② 两实验室区间比对（BP 年数，数值越大年代越古老）</h3>
        <div class="interval-axis" data-testid="interval-axis">
          <div class="axis-scale">
            <span>{{ axisDomain.lo }}</span><span>{{ axisDomain.mid }}</span><span>{{ axisDomain.hi }}</span>
            <em>BP 轴</em>
          </div>
          <div v-for="exp in comparison.comparable" :key="exp.id" class="axis-row">
            <span class="axis-label" :data-testid="`axis-label-${exp.experiment_code}`">{{ exp.experiment_code }}</span>
            <div class="axis-track">
              <div class="axis-bar" :class="`bar-${exp.id}`"
                   :style="barStyle(exp.interval_bp)"
                   :data-testid="`axis-bar-${exp.experiment_code}`"
                   :title="`${exp.source_name || exp.lab}：${exp.interval_bp?.range_text}`">
                {{ exp.interval_bp?.range_text }}
              </div>
            </div>
          </div>
        </div>

        <div class="interval-cards">
          <article v-for="exp in comparison.comparable" :key="exp.id" class="interval-card"
                   :data-testid="`interval-${exp.experiment_code}`">
            <header>
              <strong>{{ exp.experiment_code }}</strong>
              <span class="badge" :class="{ 'badge-supplement': exp.supplement }">
                {{ exp.supplement ? '补报区间' : '首批结果' }}
              </span>
            </header>
            <div class="interval-range" data-testid="interval-range">{{ exp.interval_bp?.range_text }}</div>
            <div class="meta-line source">{{ exp.source_name || exp.lab }}</div>
            <div class="meta-line">{{ exp.method }} · 可信级别 {{ exp.confidence.label || '未注明' }}</div>
            <div class="meta-line dim">{{ exp.test_date }} · 状态 {{ exp.status }}</div>
            <div v-if="exp.remark" class="meta-remark">{{ exp.remark }}</div>
          </article>
        </div>

        <div class="verdict-banner" :class="`verdict-${comparison.relation}`" data-testid="comparison-verdict">
          <strong class="verdict-mark" data-testid="age-mark">{{ comparison.age_mark }}</strong>
          <p>{{ comparison.verdict }}</p>
          <p v-if="comparison.determined_age" class="determined-line">
            单一区间参考值：<strong>{{ comparison.determined_age.range_text }}</strong>（仍标注实验来源）
          </p>
          <p v-else class="determined-none" data-testid="no-determined-age">
            ✕ 系统未生成、也不允许生成已经确定的单个年代：determined_age = null
          </p>
        </div>

        <div v-if="comparison.excluded.length" class="excluded-list" data-testid="excluded-list">
          <h4>已排除的同编号样袋 / 实验（{{ comparison.excluded.length }}）</h4>
          <ul>
            <li v-for="(item, idx) in comparison.excluded" :key="'ex-' + idx"
                :data-testid="`excluded-${item.experiment_code || item.bag_code}`">
              <span class="ex-code">{{ item.experiment_code || item.bag_code }}</span>
              <span v-if="item.interval_bp" class="ex-range">{{ item.interval_bp.range_text }}</span>
              <span class="ex-reason">{{ item.reason }}</span>
            </li>
          </ul>
        </div>

        <details class="supplement" data-testid="supplement-details">
          <summary>另一实验室补报第二个区间（登记后重新比对）</summary>
          <form class="supplement-form" data-testid="supplement-form" @submit.prevent="submitSupplement">
            <label class="field">实验室来源
              <input v-model="supplement.lab" data-testid="supplement-lab" required />
            </label>
            <label class="field">测年方法
              <input v-model="supplement.method" data-testid="supplement-method" />
            </label>
            <label class="field">区间下限 BP
              <input v-model.number="supplement.lower_bp" type="number" data-testid="supplement-lower" required />
            </label>
            <label class="field">区间上限 BP
              <input v-model.number="supplement.upper_bp" type="number" data-testid="supplement-upper" required />
            </label>
            <label class="field">可信级别
              <input v-model="supplement.confidence" data-testid="supplement-confidence" />
            </label>
            <button class="btn primary" type="submit" data-testid="supplement-submit" :disabled="busy">
              补报并重新比对
            </button>
          </form>
        </details>
      </section>

      <!-- 解释单与发布 -->
      <section class="panel" data-testid="sheet-panel">
        <h3>③ 地层年代解释单 · 剖面发布接口</h3>
        <div v-if="!bundle.sheet" class="publish-box">
          <p>
            当前层位尚无解释单。比对已归集 <strong>{{ comparison.comparable.length }}</strong> 份归属本层原样袋的实验；
            发布将生成解释单与带原引用编号的剖面说明，关联参与比对的两份实验。
          </p>
          <button class="btn primary big" data-testid="publish-sheet" type="button"
                  :disabled="busy || !comparison.comparable.length" @click="doPublish">
            从地层剖面办年代发布（出具解释单）
          </button>
        </div>
        <div v-else class="sheet-card" data-testid="sheet-card">
          <div class="sheet-head">
            <div class="sheet-title-line">
              <span class="sheet-code" data-testid="sheet-code">{{ bundle.sheet.sheet_code }}</span>
              <span class="badge badge-status" :class="sheetStatusClass" data-testid="sheet-status">{{ bundle.sheet.status }}</span>
            </div>
            <button v-if="!bundle.sheet.conclusion" class="btn primary" data-testid="trigger-retest"
                    type="button" :disabled="busy" @click="doRetest(bundle.sheet.id)">
              按解释单触发复测
            </button>
            <span v-else class="tag tag-ok">复测已结论 · 解释图开放</span>
          </div>
          <p class="sheet-verdict">{{ bundle.sheet.verdict }}</p>
          <div class="link-line">
            <span class="link-label">参与比对的实验：</span>
            <span v-for="exp in bundle.sheet.experiments" :key="exp.id" class="chip"
                  :data-testid="`sheet-exp-${exp.experiment_code}`">
              {{ exp.experiment_code }}｜{{ exp.interval_bp?.range_text }}｜{{ exp.source_name || exp.lab }}
            </span>
          </div>
          <div class="link-line">
            <span class="link-label">原引用编号：</span>
            <button v-for="code in bundle.sheet.citation_codes" :key="code" class="link citation-link"
                    :data-testid="`sheet-citation-${code}`" type="button" @click="lookup(code)">
              {{ code }}
            </button>
            <span v-if="!bundle.sheet.citation_codes.length" class="dim">发布后生成</span>
          </div>
          <div class="link-line" v-if="bundle.sheet.retest_orders && bundle.sheet.retest_orders.length">
            <span class="link-label">实际复测单：</span>
            <span v-for="order in bundle.sheet.retest_orders" :key="order.id" class="chip chip-order">
              {{ order.order_code }}（{{ order.status }}）
            </span>
          </div>
        </div>
      </section>

      <!-- 复测单 -->
      <section class="panel" data-testid="orders-panel">
        <h3>④ 复测单与测年组接手（沿原样袋核来历）</h3>
        <p v-if="!bundle.retest_orders.length" class="empty-state">
          尚未开出复测单；解释单发布后可按单触发，复测单会保存原样袋的层位、取样人与封袋备注。
        </p>
        <article v-for="order in bundle.retest_orders" :key="order.id" class="order-card"
                 :data-testid="`retest-order-${order.id}`">
          <header class="order-head">
            <strong data-testid="order-code">{{ order.order_code }}</strong>
            <span class="badge badge-status" :class="orderStatusClass(order.status)">{{ order.status }}</span>
            <span class="dim">关联 {{ order.sheet_code }} · 原样袋 {{ order.bag_code }} / {{ order.stratum_code }}</span>
          </header>
          <p class="order-reason">{{ order.reason }}</p>
          <dl class="kv provenance">
            <dt>原样袋来历</dt>
            <dd>
              {{ order.provenance.sampler }} · {{ order.provenance.sampled_at }} · {{ order.provenance.method }}；
              {{ order.provenance.remark }}
            </dd>
            <dt>复测要求</dt><dd>{{ order.requested_action }}</dd>
          </dl>
          <div class="order-actions">
            <button v-if="order.status === '已开出'" class="btn"
                    :data-testid="`accept-retest-${order.id}`" type="button" :disabled="busy"
                    @click="doAccept(order.id)">测年组接手（核原样袋来历）</button>
          </div>

          <div v-if="!order.conclusion" class="conclude-box">
            <h4>记录复测结论 —— 结论另记所用实验（不改写两家原始实验）</h4>
            <form class="conclude-form" :data-testid="`conclude-form-${order.id}`" @submit.prevent="doConclude(order.id)">
              <label class="field">实验室/来源
                <input v-model="conclude[order.id].lab" :data-testid="`conclude-lab-${order.id}`" required />
              </label>
              <label class="field">测年方法
                <input v-model="conclude[order.id].method" :data-testid="`conclude-method-${order.id}`" />
              </label>
              <label class="field">下限 BP
                <input v-model.number="conclude[order.id].lower_bp" type="number"
                       :data-testid="`conclude-lower-${order.id}`" required />
              </label>
              <label class="field">上限 BP
                <input v-model.number="conclude[order.id].upper_bp" type="number"
                       :data-testid="`conclude-upper-${order.id}`" required />
              </label>
              <label class="field">所用实验编号
                <input v-model="conclude[order.id].experiment_code" :data-testid="`conclude-code-${order.id}`" />
              </label>
              <button class="btn primary" type="submit" :data-testid="`conclude-submit-${order.id}`" :disabled="busy">
                提交复测结论
              </button>
            </form>
          </div>
          <div v-else class="conclusion-box" data-testid="conclusion-box">
            <h4>复测结论（所用实验已单独登记）</h4>
            <p>{{ order.conclusion.text }}</p>
            <p class="dim">
              所用实验：{{ order.conclusion.used_experiment.experiment_code }}｜
              {{ order.conclusion.used_experiment.lab }}｜{{ order.conclusion.used_experiment.method }}｜
              {{ order.conclusion.used_experiment.interval_bp?.range_text }}｜记录于 {{ order.conclusion.recorded_at }}
            </p>
          </div>
          <ul class="timeline">
            <li v-for="(ev, i) in order.timeline" :key="i">
              <span class="t-at">{{ ev.at }}</span>
              <strong>{{ ev.action }}</strong> · {{ ev.actor }}<span v-if="ev.note"> —— {{ ev.note }}</span>
            </li>
          </ul>
        </article>
      </section>

      <!-- 读者取件 -->
      <section class="panel reader-panel" data-testid="reader-panel">
        <h3>⑤ 读者取件核对：双区间不定说明 vs 解释图门禁</h3>
        <div class="reader-actions">
          <button class="btn" data-testid="reader-load" type="button" @click="loadReader">读取读者版双区间说明</button>
          <button class="btn" data-testid="map-load" type="button" @click="loadMap">取地层年代解释图</button>
        </div>
        <div v-if="reader" class="reader-result" data-testid="reader-note">
          <template v-if="reader.dual_interval_note">
            <div class="reader-mark" :class="`mark-${reader.relation}`" data-testid="reader-age-mark">
              读者所见年代标注：{{ reader.age_mark }}
            </div>
            <h4>已发布剖面说明 · 引用编号 {{ reader.dual_interval_note.citation_code }}</h4>
            <pre class="note-content" data-testid="reader-note-content">{{ reader.dual_interval_note.content }}</pre>
          </template>
          <template v-else>
            <p class="dim">剖面说明尚未正式发布，读者只能看到勘图组待发草稿，不能取得带引用编号的说明。</p>
            <pre v-if="reader.draft_note" class="note-content">{{ reader.draft_note.content }}</pre>
          </template>
        </div>
        <div v-if="mapGate" class="map-gate" data-testid="map-gate" role="status">
          <strong>🔒 解释图暂不可取，需等复测结论</strong>
          <p>{{ mapGate }}</p>
        </div>
        <div v-if="mapData" class="map-box" data-testid="map-panel">
          <h4>{{ mapData.title }}</h4>
          <div class="map-axis">
            <div v-for="track in mapTracks" :key="track.experiment_code + track.kind" class="axis-row">
              <span class="axis-label map-label" :class="{ adopted: track.adopted }">{{ track.label }}</span>
              <div class="axis-track">
                <div class="axis-bar map-bar" :class="`map-kind-${track.kind}`" :style="mapBarStyle(track)">
                  {{ track.range_text }}
                </div>
              </div>
            </div>
          </div>
          <p class="map-current" data-testid="map-current-age">
            当前解释年龄（复测结论所用实验 {{ mapData.current_age.source_experiment_code }}）：
            <strong>{{ mapData.current_age.range_text }}</strong>（{{ mapData.current_age.source_lab }}）
          </p>
          <p class="dim">{{ mapData.caveat }}</p>
        </div>
      </section>

      <!-- 引用回查 -->
      <section class="panel citation-panel" data-testid="citation-panel">
        <h3>⑥ 按原引用编号回查旧剖面说明</h3>
        <form class="citation-form" data-testid="citation-form" @submit.prevent="lookup(citationInput)">
          <input v-model="citationInput" data-testid="citation-input"
                 placeholder="如 CITE-STRA-0061-2026-001 或 CITE-STRA-0003-2025-006" />
          <button class="btn primary" type="submit" data-testid="citation-query">查回当时出处</button>
        </form>
        <div class="quick-cites">
          <span class="dim">快捷回查：</span>
          <button class="link" type="button" data-testid="quick-cite-old"
                  @click="lookup('CITE-STRA-0003-2025-006')">CITE-STRA-0003-2025-006（已被引用的旧说明）</button>
          <button v-if="bundle.citation" class="link" type="button" data-testid="quick-cite-new"
                  @click="lookup(bundle.citation.citation_code)">{{ bundle.citation.citation_code }}（本层新发布）</button>
        </div>
        <p v-if="citationError" class="error-text" data-testid="citation-error">{{ citationError }}</p>
        <div v-if="citationResult" class="citation-result" data-testid="citation-result">
          <div class="citation-head">
            <strong data-testid="citation-code-read">{{ citationResult.citation.citation_code }}</strong>
            <span class="badge">版本 v{{ citationResult.citation.version }}</span>
            <span class="dim">{{ citationResult.citation.published_at }} · {{ citationResult.citation.author }}</span>
          </div>
          <pre class="note-content" data-testid="citation-content">{{ citationResult.citation.content }}</pre>
          <div class="table-scroll">
            <table class="snapshot-table" data-testid="citation-sources">
              <thead>
                <tr><th>当时参与实验</th><th>实验来源</th><th>方法</th><th>区间 BP</th><th>可信级别</th></tr>
              </thead>
              <tbody>
                <tr v-for="s in citationResult.citation.source_snapshot" :key="s.experiment_id + s.experiment_code">
                  <td>{{ s.experiment_code }}</td>
                  <td>{{ s.lab }}</td>
                  <td>{{ s.method }}</td>
                  <td>{{ s.range_text || (s.interval_bp ? `${s.interval_bp[0]}-${s.interval_bp[1]} BP` : '—') }}</td>
                  <td>{{ s.confidence }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="dim" data-testid="citation-readback-note">{{ citationResult.citation.readback.note }}</p>
        </div>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  acceptRetest,
  concludeRetest,
  fetchCompareOverview,
  fetchCompareStrata,
  fetchInterpretationMap,
  fetchReaderBundle,
  issueRetest,
  lookupCitation,
  publishSheet,
  supplementInterval,
} from '@/api/backend-service'

const route = useRoute()

const strata = ref<any[]>([])
const selected = ref<string>((route.query.stratum as string) || 'STRA-0061')
const bundle = ref<any>(null)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')

const reader = ref<any>(null)
const mapData = ref<any>(null)
const mapGate = ref('')

const citationInput = ref('CITE-STRA-0003-2025-006')
const citationResult = ref<any>(null)
const citationError = ref('')

const supplement = reactive({
  lab: '第二实验室（中国科学院地球环境研究所）',
  method: '碳十四(AMS)复核',
  lower_bp: 4250,
  upper_bp: 4350,
  confidence: '95%',
})

const conclude = reactive<Record<number, {
  lab: string
  method: string
  lower_bp: number
  upper_bp: number
  experiment_code: string
}>>({})

const comparison = computed<any>(() => bundle.value?.comparison ?? null)
const workflow = computed<any[]>(() => bundle.value?.workflow ?? [])

const sheetStatusClass = computed(() => {
  const status = bundle.value?.sheet?.status || ''
  if (status.includes('结论')) return 'badge-ok'
  if (status.includes('复测')) return 'badge-warn'
  if (status.includes('不定')) return 'badge-danger'
  return 'badge-info'
})

function orderStatusClass(status: string): string {
  if (status === '已出结论') return 'badge-ok'
  if (status === '测年组已接手' || status === '复测中') return 'badge-warn'
  return 'badge-info'
}

function errText(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败，请检查后端服务'
}

function ensureConcludeForms() {
  for (const order of bundle.value?.retest_orders || []) {
    if (!conclude[order.id]) {
      conclude[order.id] = {
        lab: '测年组复测实验室（南京大学AMS中心）',
        method: '碳十四(AMS)平行复测',
        lower_bp: 4150,
        upper_bp: 4250,
        experiment_code: `DT-LAB612-RT-${order.id}`,
      }
    }
  }
}

async function loadStrata() {
  try {
    const data = await fetchCompareStrata()
    strata.value = data.strata || []
  } catch {
    strata.value = []
  }
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    bundle.value = await fetchCompareOverview(selected.value)
    ensureConcludeForms()
    reader.value = null
    mapData.value = null
    mapGate.value = ''
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}

async function submitSupplement() {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const bagCode = comparison.value?.bag_codes?.[0] || 'LAB-612'
    const result = await supplementInterval({
      stratum_code: selected.value,
      bag_code: bagCode,
      ...supplement,
    })
    if (!result.data.ok) throw new Error(result.data.message || '补报失败')
    notice.value = result.data.message || '补报完成，比对已刷新'
    await loadAll()
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function doPublish() {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await publishSheet(selected.value)
    if (!result.data.ok) throw new Error(result.data.message || '发布失败')
    notice.value = result.data.message || '年代解释单已发布'
    await loadAll()
    const code = result.data.citation?.citation_code
    if (code) {
      citationInput.value = code
      await lookup(code)
    }
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function doRetest(sheetId: number) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await issueRetest(sheetId)
    if (!result.data.ok) throw new Error(result.data.message || '复测单开出失败')
    notice.value = result.data.message || '复测单已开出'
    await loadAll()
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function doAccept(orderId: number) {
  busy.value = true
  error.value = ''
  try {
    const result = await acceptRetest(orderId)
    if (!result.data.ok) throw new Error(result.data.message || '接手失败')
    notice.value = result.data.message || '测年组已接手'
    await loadAll()
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function doConclude(orderId: number) {
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const form = conclude[orderId]
    const result = await concludeRetest(orderId, {
      lab: form.lab,
      method: form.method,
      lower_bp: form.lower_bp,
      upper_bp: form.upper_bp,
      experiment_code: form.experiment_code || undefined,
      actor: '测年组',
    })
    if (!result.data.ok) throw new Error(result.data.message || '结论提交失败')
    notice.value = result.data.message || '复测结论已记录'
    await loadAll()
    await loadMap()
    await loadReader()
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function lookup(code: string) {
  const citationCode = (code || '').trim()
  if (!citationCode) return
  citationInput.value = citationCode
  citationError.value = ''
  citationResult.value = null
  try {
    const result = await lookupCitation(citationCode)
    if (result.data.ok && result.data.citation) {
      citationResult.value = result.data
    } else {
      citationError.value = result.data.message || '未按引用编号查回说明'
    }
  } catch (e) {
    citationError.value = errText(e)
  }
}

async function loadReader() {
  error.value = ''
  try {
    reader.value = await fetchReaderBundle(selected.value)
  } catch (e) {
    error.value = errText(e)
  }
}

async function loadMap() {
  try {
    const result = await fetchInterpretationMap(selected.value)
    if (result.status === 200 && result.data.available) {
      mapData.value = result.data
      mapGate.value = ''
    } else {
      mapData.value = null
      mapGate.value = result.data.message || '解释图暂不可取'
    }
  } catch (e) {
    mapData.value = null
    mapGate.value = errText(e)
  }
}

// ---- 区间轴几何 ----
const axisDomain = computed(() => {
  const intervals = (comparison.value?.comparable || [])
    .map((exp: any) => exp.interval_bp)
    .filter(Boolean)
  const lows = intervals.map((i: any) => i.lower)
  const highs = intervals.map((i: any) => i.upper)
  if (!lows.length) return { lo: 3800, mid: 4150, hi: 4500 }
  const lo = Math.min(...lows) - 120
  const hi = Math.max(...highs) + 120
  return { lo, mid: Math.round((lo + hi) / 2), hi }
})

function pct(bp: number): number {
  const { lo, hi } = axisDomain.value
  if (hi === lo) return 0
  return Math.min(98, Math.max(2, ((bp - lo) / (hi - lo)) * 100))
}

function barStyle(interval: any): Record<string, string> {
  if (!interval) return { left: '0%', width: '100%' }
  const left = pct(interval.lower)
  const right = pct(interval.upper)
  return { left: `${left}%`, width: `${Math.max(right - left, 3)}%` }
}

const mapTracks = computed<any[]>(() => mapData.value?.tracks || [])

function mapBarStyle(track: any): Record<string, string> {
  const tracks = mapTracks.value
  const lows = tracks.map((t) => t.lower_bp).filter((v) => typeof v === 'number')
  const highs = tracks.map((t) => t.upper_bp).filter((v) => typeof v === 'number')
  const lo = Math.min(...lows) - 120
  const hi = Math.max(...highs) + 120
  const toPct = (bp: number) => Math.min(98, Math.max(2, ((bp - lo) / (hi - lo)) * 100))
  const left = toPct(track.lower_bp)
  const right = toPct(track.upper_bp)
  return { left: `${left}%`, width: `${Math.max(right - left, 3)}%` }
}

watch(() => route.query.stratum, (value) => {
  if (value && typeof value === 'string' && value !== selected.value) {
    selected.value = value
    void loadAll()
  }
})

onMounted(() => {
  void loadStrata()
  void loadAll()
  // 默认回查种子里已被引用的旧说明，证明原引用编号可回读。
  void lookup('CITE-STRA-0003-2025-006')
})
</script>

<style scoped>
.compare-page { display: flex; flex-direction: column; gap: 14px; }
.flow-steps { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
.flow-steps li { display: flex; align-items: flex-start; gap: 8px; background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; font-size: 12.5px; color: #50665e; }
.flow-steps li.done { border-color: #9cc7a8; background: #f0f7f1; color: #193e2c; }
.flow-no { flex: none; width: 22px; height: 22px; border-radius: 50%; background: #cfdbd5; color: #344e40; display: inline-flex; align-items: center; justify-content: center; font-weight: 700; font-size: 12px; }
.flow-steps li.done .flow-no { background: #175849; color: #fff; }
.flow-label { line-height: 1.5; }

.selector-bar { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.stratum-picker { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.stratum-picker select { font: inherit; min-width: 320px; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; background: #fff; color: #192e27; }
.rule-hint { font-size: 12px; color: #8a5a17; background: #fdf3e3; border: 1px solid #eccf9c; padding: 8px 12px; border-radius: 8px; }

.banner { margin: 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; }
.notice-text { background: #e7f4ec; border: 1px solid #9cc7a8; color: #1d5c3a; }
.error-text { color: #b42318; }

.panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; }
.panel h3 { margin: 0 0 12px; font-size: 16px; color: #173c32; }
.panel h4 { margin: 14px 0 8px; font-size: 14px; color: #344e40; }
.dim { color: var(--muted); font-size: 12px; }

.bag-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
.bag-card { border: 1px solid #cfdbd5; border-radius: 10px; padding: 12px 14px; background: #fafcfb; }
.bag-excluded { border-style: dashed; border-color: #d9a066; background: #fdf7ee; }
.bag-code { font-size: 16px; font-weight: 700; color: #173c32; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.tag { font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; }
.tag-ok { background: #e2f0e6; color: #1d5c3a; }
.tag-warn { background: #fbe9d2; color: #8a5a17; }
.kv { margin: 8px 0 0; display: grid; grid-template-columns: 84px 1fr; gap: 4px 10px; font-size: 12.5px; }
.kv dt { color: var(--muted); }
.kv dd { margin: 0; line-height: 1.55; }

/* 区间轴 */
.interval-axis { margin: 6px 0 14px; }
.axis-scale { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); padding: 0 150px 4px 110px; position: relative; }
.axis-scale em { font-style: normal; color: #8a5a17; }
.axis-row { display: grid; grid-template-columns: 104px 1fr; align-items: center; gap: 10px; margin-bottom: 10px; }
.axis-label { font-size: 12px; font-weight: 600; color: #344e40; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.axis-track { position: relative; height: 26px; background: #eef2ef; border-radius: 6px; }
.axis-bar { position: absolute; top: 3px; height: 20px; border-radius: 5px; display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 700; color: #fff; white-space: nowrap; overflow: hidden; padding: 0 6px; background: linear-gradient(90deg, #2f7d5b, #175849); box-shadow: 0 1px 3px rgb(23 60 50 / 30%); }
.axis-bar.bar-20 { background: linear-gradient(90deg, #c26a2d, #a34a16); }

.interval-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.interval-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fbfdfc; }
.interval-card header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.interval-range { font: 700 22px/1.4 "IBM Plex Mono", monospace; color: #173c32; margin: 6px 0 2px; }
.meta-line { font-size: 12.5px; color: #344e40; line-height: 1.6; }
.meta-line.source { font-weight: 700; color: #1d5c3a; }
.meta-remark { margin-top: 6px; font-size: 12px; color: #50665e; background: #f2f5f0; border-radius: 6px; padding: 6px 8px; line-height: 1.5; }
.badge { display: inline-block; font-size: 11px; padding: 2px 9px; border-radius: 999px; background: #e6ede7; color: #344e40; white-space: nowrap; }
.badge-supplement { background: #fbe9d2; color: #8a5a17; }
.badge-status { font-weight: 700; }
.badge-ok { background: #e2f0e6; color: #1d5c3a; }
.badge-warn { background: #fbe9d2; color: #8a5a17; }
.badge-danger { background: #fde4e1; color: #b42318; }
.badge-info { background: #e3edf7; color: #1c4e80; }

.verdict-banner { margin-top: 14px; border-radius: 10px; padding: 12px 16px; border: 1px solid; }
.verdict-disjoint { background: #fdf1ef; border-color: #f0b8b0; }
.verdict-overlapping { background: #fdf8ec; border-color: #eccf9c; }
.verdict-single { background: #eef6f0; border-color: #9cc7a8; }
.verdict-no_result { background: #f2f4f3; border-color: #cfdbd5; }
.verdict-mark { font-size: 16px; color: #b42318; }
.verdict-overlapping .verdict-mark, .verdict-single .verdict-mark { color: #1d5c3a; }
.verdict-banner p { margin: 6px 0 0; font-size: 13px; line-height: 1.7; color: #3f4d47; }
.determined-none { font-weight: 700; color: #b42318; }
.determined-line { color: #1d5c3a !important; }

.excluded-list { margin-top: 14px; border-top: 1px dashed var(--border); padding-top: 10px; }
.excluded-list h4 { margin: 0 0 8px; color: #8a5a17; }
.excluded-list ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.excluded-list li { display: grid; grid-template-columns: 150px 110px 1fr; gap: 10px; font-size: 12.5px; background: #fdf7ee; border: 1px solid #f0ddbd; border-radius: 8px; padding: 8px 10px; align-items: baseline; }
.ex-code { font-weight: 700; color: #8a5a17; }
.ex-range { font-family: "IBM Plex Mono", monospace; color: #8a5a17; }
.ex-reason { color: #6b5638; line-height: 1.55; }

.supplement { margin-top: 14px; border-top: 1px dashed var(--border); padding-top: 10px; }
.supplement summary { cursor: pointer; font-size: 13px; font-weight: 700; color: #175849; }
.supplement-form, .conclude-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-top: 10px; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.field input { font: inherit; min-width: 150px; padding: 8px 10px; border: 1px solid #9eafa4; border-radius: 6px; }

.publish-box { display: flex; flex-direction: column; gap: 12px; align-items: flex-start; background: #f6f9f7; border: 1px dashed #9cc7a8; border-radius: 10px; padding: 16px; }
.publish-box p { margin: 0; font-size: 13.5px; line-height: 1.7; }
.btn.big { min-height: 46px; font-size: 15px; padding: 10px 22px; }

.sheet-card { border: 1px solid #9cc7a8; background: #f4faf6; border-radius: 10px; padding: 14px 16px; }
.sheet-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.sheet-title-line { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sheet-code { font: 700 16px/1.4 "IBM Plex Mono", monospace; color: #175849; }
.sheet-verdict { font-size: 13px; line-height: 1.7; margin: 10px 0; color: #3f4d47; }
.link-line { display: flex; align-items: flex-start; gap: 8px; flex-wrap: wrap; margin-top: 8px; font-size: 12.5px; }
.link-label { color: var(--muted); flex: none; }
.chip { background: #fff; border: 1px solid #c4d6cb; color: #1d5c3a; border-radius: 999px; padding: 3px 10px; font-size: 12px; }
.chip-order { border-color: #e0c08a; color: #8a5a17; background: #fdf7ee; }
.citation-link { font-size: 12.5px; }

.order-card { border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; background: #fbfdfc; }
.order-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.order-head strong { font: 700 15px "IBM Plex Mono", monospace; color: #173c32; }
.order-reason { font-size: 13px; line-height: 1.7; margin: 8px 0; color: #3f4d47; }
.provenance { grid-template-columns: 84px 1fr; }
.order-actions { margin: 10px 0; }
.conclude-box { border-top: 1px dashed var(--border); padding-top: 10px; margin-top: 6px; }
.conclude-form .field input { min-width: 130px; }
.conclusion-box { margin-top: 10px; background: #eef6f0; border: 1px solid #9cc7a8; border-radius: 8px; padding: 10px 14px; }
.conclusion-box h4 { margin-top: 0; color: #1d5c3a; }
.conclusion-box p { margin: 4px 0; font-size: 13px; line-height: 1.7; }
.timeline { list-style: none; margin: 10px 0 0; padding: 10px 0 0; border-top: 1px dashed var(--border); display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #50665e; }
.t-at { font-family: "IBM Plex Mono", monospace; color: #7a8a82; margin-right: 8px; }

.reader-actions { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.reader-result { margin-top: 10px; }
.reader-mark { display: inline-block; font-weight: 700; border-radius: 8px; padding: 8px 14px; font-size: 14px; margin-bottom: 8px; }
.mark-disjoint { background: #fde4e1; color: #b42318; }
.mark-overlapping { background: #fbe9d2; color: #8a5a17; }
.mark-single { background: #e2f0e6; color: #1d5c3a; }
.mark-no_result { background: #eef2ef; color: #50665e; }
.note-content { white-space: pre-wrap; word-break: break-word; font-family: inherit; font-size: 13px; line-height: 1.8; background: #f7f9f7; border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; margin: 8px 0; color: #243b32; }
.map-gate { margin-top: 12px; border-radius: 10px; border: 1px solid #f0b8b0; background: #fdf1ef; padding: 12px 16px; color: #8a2418; }
.map-gate p { margin: 6px 0 0; font-size: 13px; line-height: 1.7; }
.map-box { margin-top: 14px; border: 1px solid #9cc7a8; border-radius: 10px; padding: 14px 16px; background: #fbfdfc; }
.map-axis { margin: 10px 0; }
.map-label { max-width: 260px; white-space: normal; line-height: 1.3; }
.map-bar.map-kind-original_comparison { background: linear-gradient(90deg, #7a8a82, #50665e); }
.map-bar.map-kind-retest_conclusion { background: linear-gradient(90deg, #2f7d5b, #0f4d3a); outline: 2px solid #dce9cc; }
.map-current { font-size: 14px; }
.citation-form { display: flex; gap: 10px; flex-wrap: wrap; }
.citation-form input { flex: 1; min-width: 260px; font: inherit; padding: 9px 12px; border: 1px solid #9eafa4; border-radius: 6px; }
.quick-cites { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; margin: 10px 0; }
.citation-result { margin-top: 12px; border-top: 1px dashed var(--border); padding-top: 12px; }
.citation-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.citation-head strong { font-family: "IBM Plex Mono", monospace; color: #175849; }
.snapshot-table { width: 100%; border-collapse: collapse; background: #fff; }
.snapshot-table th, .snapshot-table td { border: 1px solid var(--border); padding: 8px 10px; font-size: 12.5px; text-align: left; }
.snapshot-table th { background: #e6ede7; color: #344e40; }

@media (max-width: 720px) {
  .axis-scale { padding: 0 0 4px 0; }
  .axis-row { grid-template-columns: 84px 1fr; }
  .excluded-list li { grid-template-columns: 1fr; gap: 2px; }
  .stratum-picker select { min-width: 0; width: 100%; }
}
</style>
