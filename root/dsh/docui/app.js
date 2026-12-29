/* 文档智能体前端 —— 纯浏览器端，无外部依赖。
   所有请求经 /docapi/* 同源代理，Bearer 由代理注入。 */
(() => {
'use strict'

const WS = 'web'
const API = '/docapi/workspaces/' + WS
const TERMINAL = new Set(['succeeded', 'partial', 'failed', 'cancelled', 'interrupted'])

const $ = (s, r = document) => r.querySelector(s)
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s))
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const num = (n) => (n === undefined || n === null || n === '') ? '—' : (typeof n === 'number' ? n.toLocaleString('zh-CN') : String(n))
const pct = (n) => (typeof n === 'number' ? (n * 100).toFixed(1) + '%' : '—')
const short = (s, n = 72) => (s && s.length > n ? s.slice(0, n) + '…' : (s || ''))
const when = (s) => { if (!s) return '—'; const d = new Date(s); return isNaN(d) ? s : d.toLocaleString('zh-CN', { hour12: false }) }
const uuid = (prefix) => prefix + String(Math.random()).slice(2, 8)

const VIEW_TITLE = {
  dashboard: '概览', docs: '文档解析', graph: '知识图谱',
  qa: '文档问答', report: '报告生成', audit: '审计与运行时'
}
const DOMAINS = [['paper', '论文'], ['textbook', '教科书'], ['finance', '财报'], ['legal', '法律']]
const FUNCS = [['qa', '问答'], ['report', '报告'], ['graph', '图谱']]

const state = {
  runtime: null, models: { list: [], chosen: '35b', slot: null, pending: '' }, flows: [], versions: [], active: null,
  view: 'dashboard',
  selectedFlow: { qa: 'paper-qa', report: 'paper-report', graph: 'paper-graph' },
  docs: { versionId: null, sections: null, open: null, blocks: {}, search: [] },
  graph: { versionId: null, stats: null, data: null, selected: null },
  qa: { taskId: null, task: null, timer: null, evidence: null, flow: null, picked: null, colorOf: null, order: [], preview: null },
  report: { id: null, row: null, timer: null, md: null, flow: null, target: null, mdOpen: false, prov: null },
  audit: { action: '', rows: null }
}

/* ---------------- 基础工具 ---------------- */
function toast(msg, kind) {
  const el = document.createElement('div')
  el.className = 't' + (kind ? ' ' + kind : '')
  el.textContent = msg
  $('#toast').appendChild(el)
  setTimeout(() => el.remove(), 4600)
}

async function api(path, { method = 'GET', body, raw, headers = {}, signal } = {}) {
  const opt = { method, headers: { accept: 'application/json', ...headers }, signal }
  if (body !== undefined) {
    if (raw) { opt.body = body; opt.headers['content-type'] = headers['content-type'] || 'application/octet-stream' }
    else { opt.body = JSON.stringify(body); opt.headers['content-type'] = 'application/json' }
  }
  let res
  try { res = await fetch(API + path, opt) }
  catch (e) { throw new Error('无法连接文档服务：' + e.message) }
  const ct = (res.headers.get('content-type') || '').toLowerCase()
  let data = null, text = ''
  if (ct.includes('application/json')) { data = await res.json().catch(() => null) }
  else { text = await res.text() }
  if (!res.ok) {
    const detail = (data && data.detail) || text || res.statusText || ('HTTP ' + res.status)
    const err = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
    err.status = res.status
    throw err
  }
  return ct.includes('application/json') ? data : text
}

const flowOf = (fn, domain) => {
  const f = state.flows.find(x => x.function === fn && x.domain === (domain || (state.selectedFlow[fn] || '').split('-')[0]))
  if (f) return f.flow_id
  const fallback = state.flows.find(x => x.function === fn)
  return fallback ? fallback.flow_id : state.selectedFlow[fn]
}

const flowsFor = (fn) => state.flows.filter(f => f.function === fn)

function setActive(version, { silent = false } = {}) {
  if (!version) return
  state.active = version
  try { localStorage.setItem('docagent.active', version.version_id) } catch (_) {}
  renderActiveChip()
  if (!silent) toast('已选中：' + (version.title || version.version_id))
}

function renderActiveChip() {
  const chip = $('#activeDocChip')
  if (!chip) return
  const v = state.active
  if (!v) { chip.textContent = '未选中文档'; chip.classList.remove('on'); return }
  chip.classList.add('on')
  chip.innerHTML = '<span class="mono">' + esc(short(v.title || v.version_id, 30)) + '</span>'
  chip.title = (v.title || '') + ' · ' + v.version_id + '（点击前往文档解析）'
}

/* ---------------- 数据加载 ---------------- */
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

function renderRuntimePill() {
  const pill = $('#runtimePill')
  if (!pill) return
  const r = state.runtime
  if (!r) { pill.textContent = '运行时不可用'; return }
  const m = state.models.list.find(x => x.active) || {}
  pill.innerHTML = '<b>' + esc(m.label || m.weights || r.model_id || '—') + '</b><br>context ' +
    num(r.effective_context) + '<br><span class="faint mono">' + esc(r.model_id || '—') + '</span>'
}

async function loadRuntime() {
  try {
    state.runtime = await api('/runtime')
    renderRuntimePill()
  } catch (e) {
    state.runtime = null
    renderRuntimePill()
  }
}

async function loadFlows() {
  try { state.flows = await api('/flows') || [] }
  catch (e) { state.flows = []; toast('Flow 列表加载失败：' + e.message, 'bad') }
}

function renderModelPicker() {
  const sel = $('#modelPick')
  if (!sel) return
  const slot = state.models.slot || {}
  const switching = slot.status === 'switching'
  const active = state.models.chosen
  const pick = switching ? (slot.target || active) : active
  sel.innerHTML = state.models.list.map(m => {
    let tag = ''
    if (switching && m.name === slot.target) tag = '（切换中…）'
    else if (switching && m.name === active) tag = '（卸下中…）'
    else if (m.name === active) tag = m.up ? '（当前）' : '（加载异常）'
    else if (slot.status === 'failed' && m.name === slot.target) tag = '（启动失败）'
    return `<option value="${esc(m.name)}">${esc(m.label || m.weights || m.name)}${tag}</option>`
  }).join('')
  if (pick && state.models.list.some(m => m.name === pick)) sel.value = pick
  sel.disabled = switching
  sel.onchange = () => chooseModel(sel.value)
  if (state.models.pending && !switching && state.models.pending !== active) {
    // keep the pending target visible while the backend writes its first state
    sel.value = state.models.pending
  }
}

async function loadModels() {
  let payload = null
  try { payload = await api('/models/status') }
  catch (e) { toast('模型状态加载失败：' + e.message, 'bad') }
  state.models.list = (payload && payload.models) || []
  state.models.slot = payload
  if (payload && payload.active) state.models.chosen = payload.active
  else if (state.models.list.length) state.models.chosen = state.models.list[0].name
  renderModelPicker()
  renderRuntimePill()
  if (payload && payload.status === 'switching' && payload.target) pollModelSwap(payload.target)
}

async function chooseModel(name) {
  if (!name || name === state.models.chosen) { renderModelPicker(); return }
  const label = modelLabel(name)
  state.models.pending = name
  state.models.slot = { status: 'switching', target: name, active: state.models.chosen }
  renderModelPicker()
  toast('正在把 ' + label + ' 换入 GPU（约 1–2 分钟，期间推理不可用）…')
  try {
    await api('/models/select', { method: 'POST', body: { name } })
  } catch (e) {
    state.models.pending = ''
    toast('模型切换被拒绝：' + e.message, 'bad')
    await loadModels()
    return
  }
  pollModelSwap(name)
}

async function pollModelSwap(name) {
  for (let i = 0; i < 210; i++) {
    await sleep(2000)
    let p
    try { p = await api('/models/status') } catch (_) { continue }
    state.models.list = p.models || []
    state.models.slot = p
    if (p.status === 'ready' && p.active === name) {
      state.models.chosen = name
      state.models.pending = ''
      try { localStorage.setItem('docagent.model', name) } catch (_) {}
      renderModelPicker()
      renderRuntimePill()
      if (state.view === 'dashboard') renderDashboard()
      toast('已切换到 ' + modelLabel(name), 'ok')
      return
    }
    if (p.status === 'failed') {
      state.models.pending = ''
      renderModelPicker()
      toast('模型启动失败，详见 /root/logs/model-swap.log', 'bad')
      return
    }
    renderModelPicker()
  }
  state.models.pending = ''
  toast('模型切换超时，请查看 /root/logs/model-swap.log', 'bad')
  await loadModels()
}

async function loadVersions(prefer) {
  try {
    const rows = await api('/documents') || []
    state.versions = rows
    let pick = null
    if (prefer) pick = rows.find(v => v.version_id === prefer)
    if (!pick) { try { const id = localStorage.getItem('docagent.active'); pick = rows.find(v => v.version_id === id) } catch (_) {} }
    if (!pick && state.active) pick = rows.find(v => v.version_id === state.active.version_id)
    if (!pick) pick = rows[0]
    state.active = pick || null
    renderActiveChip()
    return rows
  } catch (e) {
    state.versions = []
    toast('文档列表加载失败：' + e.message, 'bad')
    return []
  }
}

/* ---------------- 视图路由 ---------------- */
function go(view, { render = true } = {}) {
  if (!VIEW_TITLE[view]) view = 'dashboard'
  state.view = view
  $$('#nav button').forEach(b => b.classList.toggle('active', b.dataset.view === view))
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + view))
  $('#viewTitle').textContent = VIEW_TITLE[view]
  if (render) renderView(view)
}

function renderView(view) {
  if (view === 'dashboard') renderDashboard()
  if (view === 'docs') renderDocs()
  if (view === 'graph') renderGraph()
  if (view === 'qa') renderQA()
  if (view === 'report') renderReport()
  if (view === 'audit') renderAudit()
}

function openFlow(fn, flowId) {
  state.selectedFlow[fn] = flowId
  if (fn === 'qa') { state.qa.flow = flowId; go('qa') }
  if (fn === 'report') { state.report.flow = flowId; go('report') }
  if (fn === 'graph') { state.selectedFlow.graph = flowId; go('graph') }
}

/* ---------------- 概览 ---------------- */
function renderDashboard() {
  const v = state.versions
  const docs = new Set(v.map(x => x.doc_id)).size
  const el = $('#view-dashboard')
  const latest = v.slice(0, 6)
  const matrix = DOMAINS.map(([d, dl]) =>
    '<tr><th>' + dl + ' <span class="mono faint">' + d + '</span></th>' +
    FUNCS.map(([fn, fl]) => {
      const f = state.flows.find(x => x.domain === d && x.function === fn)
      if (!f) return '<td><div class="flowcell"><b>未配置</b><span>' + d + '-' + fn + '</span></div></td>'
      return '<td><button class="flowcell fn-' + fn + '" data-flow="' + esc(f.flow_id) + '" data-fn="' + fn + '">' +
        '<b>' + fl + '</b><span>' + esc(f.flow_id) + '</span></button></td>'
    }).join('') + '</tr>').join('')

  el.innerHTML = `
    <div class="grid g4">
      <div class="stat"><div class="k">文档</div><div class="v big-num">${num(docs)}</div><div class="d">当前工作空间</div></div>
      <div class="stat"><div class="k">版本</div><div class="v big-num">${num(v.length)}</div><div class="d">可问答 / 出报告</div></div>
      <div class="stat"><div class="k">Flow</div><div class="v big-num">${num(state.flows.length)}</div><div class="d">领域 × 功能 可组装</div></div>
      <div class="stat"><div class="k">当前模型</div><div class="v" style="font-size:18px">${esc(modelLabel())}</div><div class="d">GPU 单槽 · 右上角切换 · context ${num(state.runtime && state.runtime.effective_context)}</div></div>
    </div>

    <div class="card mt16">
      <div class="card-h"><h3><span class="dot"></span>功能组装</h3><span class="sub">选择文件类型 × 功能，进入对应 Flow</span></div>
      <table class="matrix"><thead><tr><th>文件类型</th><th>问答</th><th>报告</th><th>图谱</th></tr></thead><tbody>${matrix}</tbody></table>
    </div>

    <div class="grid g2 mt16">
      <div class="card">
        <div class="card-h"><h3>最近文档</h3><button class="btn sm ghost" id="dashRefresh">刷新</button></div>
        <div class="list">${latest.length ? latest.map(versionItemHTML).join('') : '<div class="empty">还没有文档。前往「文档解析」上传 PDF / DOCX / PPTX / XLSX / HTML。</div>'}</div>
      </div>
      <div class="card">
        <div class="card-h"><h3>三条主链路</h3><span class="sub">全部结论可回溯到原文块</span></div>
        <div class="list">
          <div class="item" style="cursor:default"><div><div class="t">① 结构化解析与知识图谱</div><div class="m">PaperWeave + PaddleOCR-VL → 章节/块 → 确定性图谱 + 小模型实体关系（逐字引文校验）</div></div><span class="badge info">graph</span></div>
          <div class="item" style="cursor:default"><div><div class="t">② 文档报告生成</div><div class="m">逐节抽取 claims，引文精确匹配；数字必须出现在引文里；可独立复核 → Markdown + 溯源清单</div></div><span class="badge warn">report</span></div>
          <div class="item" style="cursor:default"><div><div class="t">③ 文档问答</div><div class="m">读取 → 证据 → 陈述，答案带 block/页码与 coverage；可导出并重验 provenance</div></div><span class="badge good">qa</span></div>
        </div>
      </div>
    </div>`

  $$('#view-dashboard [data-flow]').forEach(b => b.addEventListener('click', () => openFlow(b.dataset.fn, b.dataset.flow)))
  $$('#view-dashboard .item[data-version]').forEach(it => it.addEventListener('click', () => { selectVersionById(it.dataset.version); go('docs') }))
  $('#dashRefresh').addEventListener('click', async () => { await loadVersions(); renderDashboard() })
}

const STATUS_LABEL = { ready: '已就绪', ready_partial: '已就绪·有瑕疵', failed: '解析失败', ingesting: '解析中', pending: '排队中' }

function versionItemHTML(v) {
  const st = (v.status || '').toLowerCase()
  const badge = st === 'ready' ? 'good' : (st === 'failed' ? 'bad' : 'warn')
  const label = STATUS_LABEL[st] || v.status || '?'
  const issues = Array.isArray(v.issues) ? v.issues : []
  // Notes (e.g. MinerU merge repair not applicable) do not make a version partial.
  const blocking = issues.filter(i => i.severity !== 'note')
  const issueTitle = blocking.length ? esc(blocking.map(i => i.type || JSON.stringify(i)).join(' / ')) : ''
  return `<div class="item" data-version="${esc(v.version_id)}">
    <div class="flex1">
      <div class="t ellipsis">${esc(v.title || v.doc_id || v.version_id)}</div>
      <div class="m">${num(v.page_count)} 页 · ${num(v.block_count)} 块 · ${esc(v.parser_version || '')} · ${when(v.created_at)}</div>
    </div>
    <div class="r"><span class="badge ${badge}" title="${issueTitle}">${esc(label)}</span>
      ${blocking.length ? '<span class="badge mute" title="' + issueTitle + '">' + blocking.length + ' 项提示</span>' : ''}
      <div class="m mono">${esc(short(v.version_id, 18))}</div></div>
  </div>`
}

/* ---- 证据配色：按陈述顺序给每条 evidence 一个颜色 ---- */
const PALETTE = ['#4da3ff', '#2dd4bf', '#f5b544', '#f472b6', '#a78bfa', '#fb923c', '#34d399', '#f26d6d']

function evidenceOrder() {
  const t = state.qa.task
  const order = []
  if (t && t.result) for (const s of t.result.statements || []) for (const id of s.evidence_ids || [])
    if (!order.includes(id)) order.push(id)
  state.qa.order = order
  state.qa.colorOf = new Map(order.map((id, i) => [id, PALETTE[i % PALETTE.length]]))
  return state.qa.colorOf
}

function highlightSpans() {
  const colorOf = state.qa.colorOf
  if (!colorOf || !colorOf.size) return {}
  const map = {}
  for (const e of state.qa.evidence || []) {
    const color = colorOf.get(e.evidence_id)
    if (!color) continue
    for (const sp of e.source_spans || []) {
      if (!sp.quote || typeof sp.start !== 'number' || typeof sp.end !== 'number') continue
      ;(map[sp.block_id] = map[sp.block_id] || []).push({ start: sp.start, end: sp.end, color, id: e.evidence_id })
    }
  }
  return map
}

function markedText(text, spans) {
  if (!spans || !spans.length) return esc(text)
  const sorted = spans.slice().sort((a, b) => a.start - b.start)
  let out = '', last = 0
  for (const sp of sorted) {
    if (sp.start < last || sp.start >= text.length) continue
    const end = Math.min(sp.end, text.length)
    out += esc(text.slice(last, sp.start))
    out += `<mark class="ev" style="background:${sp.color}2e;border-bottom:2px solid ${sp.color}" title="${esc(sp.id)}">${esc(text.slice(sp.start, end))}</mark>`
    last = end
  }
  return out + esc(text.slice(last))
}

function relatedDocChipsHTML() {
  const colorOf = state.qa.colorOf
  if (!colorOf || !colorOf.size) return ''
  const counts = new Map()
  for (const e of state.qa.evidence || []) {
    const color = colorOf.get(e.evidence_id)
    if (!color || !e.version_id) continue
    const cur = counts.get(e.version_id) || { n: 0, colors: [] }
    cur.n++
    if (!cur.colors.includes(color)) cur.colors.push(color)
    counts.set(e.version_id, cur)
  }
  return [...counts.entries()].map(([vid, info]) => {
    const v = state.versions.find(x => x.version_id === vid)
    return `<span class="ev-doc" data-vid="${esc(vid)}">${info.colors.map(c => `<i class="ev-swatch" style="background:${c}"></i>`).join('')}
      ${esc(short((v && v.title) || vid, 40))}<span class="mono">${info.n} 条证据</span></span>`
  }).join('')
}

function bindDocChipClicks(root) {
  $$(root + ' .ev-doc[data-vid]').forEach(el => el.addEventListener('click', () => {
    const v = state.versions.find(x => x.version_id === el.dataset.vid)
    if (v) { setActive(v, { silent: true }); go('docs') }
  }))
}

function relatedDocsHTML() {
  const colorOf = state.qa.colorOf
  if (!colorOf || !colorOf.size) return ''
  const counts = new Map()
  for (const e of state.qa.evidence || []) {
    const color = colorOf.get(e.evidence_id)
    if (!color || !e.version_id) continue
    const cur = counts.get(e.version_id) || { n: 0, colors: [] }
    cur.n++
    if (!cur.colors.includes(color)) cur.colors.push(color)
    counts.set(e.version_id, cur)
  }
  if (!counts.size) return ''
  const chips = [...counts.entries()].map(([vid, info]) => {
    const v = state.versions.find(x => x.version_id === vid)
    return `<span class="ev-doc" data-vid="${esc(vid)}">${info.colors.map(c => `<i class="ev-swatch" style="background:${c}"></i>`).join('')}
      ${esc(short((v && v.title) || vid, 40))}<span class="mono">${info.n} 条证据</span></span>`
  }).join('')
  const legend = state.qa.order.map((id, i) => {
    const color = colorOf.get(id)
    const e = (state.qa.evidence || []).find(x => x.evidence_id === id)
    return `<span class="ev-doc" data-eid="${esc(id)}"><i class="ev-swatch" style="background:${color}"></i>
      证据 ${i + 1}${e && e.source_spans && e.source_spans[0] && e.source_spans[0].page ? ' · 第 ' + e.source_spans[0].page + ' 页' : ''}</span>`
  }).join('')
  return `<div class="card mt16"><div class="card-h"><h3><span class="dot"></span>与提问相关的文档</h3>
    <span class="sub">证据按陈述顺序着色</span></div>
    <div class="ev-legend">${chips}</div>
    <div class="ev-legend mt8">${legend}</div></div>`
}

function selectVersionById(id) {
  const v = state.versions.find(x => x.version_id === id)
  if (!v) return
  setActive(v, { silent: true })
}

/* ---------------- 文档解析 ---------------- */
function renderDocs() {
  const el = $('#view-docs')
  el.innerHTML = `
    <div class="card">
      <div class="card-h"><h3><span class="dot"></span>上传与摄入</h3><span class="sub">PDF / DOCX / PPTX / XLSX / HTML · PaperWeave → PaddleOCR-VL</span></div>
      <div class="drop" id="drop">
        <b>拖入文件，或点击选择</b>
        <small>解析为章节与块（含页码），上传即产生新版本；解析串行执行，可能需要数十秒</small>
        <input type="file" id="file" hidden accept=".pdf,.docx,.doc,legacy,.pptx,.xlsx,.html,.htm,.md">
      </div>
      <div class="hint mt8">上传后服务端同步解析，返回 <span class="mono">status=ready</span> 即完成；<span class="mono">ready_partial</span> 只在出现真实缺陷（缺页、空块等）时出现，表格结构不再计入。</div>
    </div>
    ${relatedDocsHTML()}

    <div class="grid g-side mt16">
      <div class="card">
        <div class="card-h"><h3>文档版本</h3><span class="row"><button class="btn sm ghost" id="refreshDocs">刷新</button></span></div>
        <div class="list" id="docList"></div>
      </div>
      <div class="card">
        <div class="card-h"><h3>结构解析</h3><span class="sub" id="docMeta"></span></div>
        <div id="docDetail"><div class="empty">选择左侧任一版本文档查看大纲与原文块。</div></div>
      </div>
    </div>`

  const input = $('#file'), drop = $('#drop')
  drop.addEventListener('click', () => input.click())
  input.addEventListener('change', () => { if (input.files[0]) uploadFile(input.files[0]); input.value = '' })
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over') })
  drop.addEventListener('dragleave', () => drop.classList.remove('over'))
  drop.addEventListener('drop', e => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]) })
  $('#refreshDocs').addEventListener('click', async () => { await loadVersions(); renderDocs() })

  renderDocList()
  $$('#view-docs .ev-doc[data-vid]').forEach(el => el.addEventListener('click', async () => {
    const v = state.versions.find(x => x.version_id === el.dataset.vid)
    if (v) { setActive(v, { silent: true }); renderDocList(); await loadOutline(v.version_id) }
  }))
  $$('#view-docs .ev-doc[data-eid]').forEach(el => el.addEventListener('click', () => {
    const e = (state.qa.evidence || []).find(x => x.evidence_id === el.dataset.eid)
    const sp = e && e.source_spans && e.source_spans.find(s => s.quote)
    if (!sp) { toast('该证据没有可用原文'); return }
    const v = state.versions.find(x => x.version_id === e.version_id)
    if (v) { setActive(v, { silent: true }); renderDocList(); }
    toast('证据所在块：' + short(sp.block_id, 30) + (sp.page ? '（第 ' + sp.page + ' 页）' : ''))
  }))
  if (state.active) loadOutline(state.active.version_id)
}

function renderDocList() {
  const list = $('#docList')
  if (!list) return
  if (!state.versions.length) { list.innerHTML = '<div class="empty">暂无文档</div>'; return }
  list.innerHTML = state.versions.map(versionItemHTML).join('')
  $$('#docList .item').forEach(it => it.addEventListener('click', async () => {
    selectVersionById(it.dataset.version)
    renderDocList()
    if (state.view === 'dashboard') return
    await loadOutline(state.active.version_id)
  }))
  $$('#docList .item').forEach(it => it.classList.toggle('on', !!(state.active && it.dataset.version === state.active.version_id)))
}

async function uploadFile(file) {
  const drop = $('#drop')
  if (drop) drop.innerHTML = '<span class="spinner"></span><b>正在上传并解析</b><small>' + esc(file.name) + ' · 首次解析可能需要数十秒</small>'
  try {
    const v = await api('/documents?filename=' + encodeURIComponent(file.name), { method: 'POST', body: file, raw: true })
    toast('解析完成：' + (v.title || v.version_id), 'ok')
    await loadVersions(v.version_id)
    state.docs = { versionId: null, sections: null, open: null, blocks: {}, search: [] }
    renderDocs()
    if (v.status && v.status !== 'ready') toast('注意：版本状态为 ' + v.status, 'bad')
  } catch (e) {
    toast('上传失败：' + e.message, 'bad')
    if ($('#drop')) {
      $('#drop').innerHTML = '<b>拖入文件，或点击选择</b><small>解析为章节与块（含页码），上传即产生新版本</small>'
    }
  }
}

async function loadOutline(versionId) {
  if (!versionId) return
  const detail = $('#docDetail')
  if (detail) detail.innerHTML = '<div class="empty"><span class="spinner"></span> 载入大纲…</div>'
  const meta = $('#docMeta')
  const v = state.active
  if (meta && v) meta.innerHTML = '<span class="mono">' + esc(v.version_id) + '</span> · ' + num(v.page_count) + ' 页 · ' + num(v.block_count) + ' 块'
  try {
    const sections = await api('/versions/' + encodeURIComponent(versionId) + '/outline')
    state.docs.versionId = versionId
    state.docs.sections = sections || []
    state.docs.open = null
    state.docs.blocks = {}
    if (!detail) return
    if (!state.docs.sections.length) { detail.innerHTML = '<div class="empty">该版本没有章节结构（可能是纯文本或解析失败）。</div>'; return }
    detail.innerHTML = `
      <div class="tabs">
        <button class="active" data-dtab="outline">大纲与原文</button>
        <button data-dtab="retrieve">检索</button>
      </div>
      <div id="dtab-outline">
        <div class="section-list">${state.docs.sections.map((s, i) => sectionRowHTML(s, i)).join('')}</div>
      </div>
      <div id="dtab-retrieve" style="display:none">
        <div class="row">
          <input class="input" id="qRetrieve" placeholder="检索原文：关键词 / 问句（BM25 + 字面，dense 未部署）">
          <button class="btn primary" id="btnRetrieve">检索</button>
        </div>
        <div id="retrieveOut" class="mt12"></div>
      </div>`
    $$('#docDetail .tabs button').forEach(b => b.addEventListener('click', () => {
      $$('#docDetail .tabs button').forEach(x => x.classList.toggle('active', x === b))
      $('#dtab-outline').style.display = b.dataset.dtab === 'outline' ? '' : 'none'
      $('#dtab-retrieve').style.display = b.dataset.dtab === 'retrieve' ? '' : 'none'
    }))
    $$('#dtab-outline .section-row .sh').forEach(sh => sh.addEventListener('click', () => toggleSection(sh.closest('.section-row').dataset.sid)))
    $('#btnRetrieve').addEventListener('click', () => retrieveDoc())
    $('#qRetrieve').addEventListener('keydown', e => { if (e.key === 'Enter') retrieveDoc() })
  } catch (e) {
    if (detail) detail.innerHTML = '<div class="empty">大纲加载失败：' + esc(e.message) + '</div>'
  }
}

function sectionRowHTML(s, i) {
  const depth = Math.max(0, (s.section_path || []).length - 1)
  return `<div class="section-row" data-sid="${esc(s.section_id)}">
    <div class="sh" style="padding-left:${10 + depth * 14}px">
      <span class="idx">${String(i + 1).padStart(2, '0')}</span>
      <span class="ttl">${esc(s.title || '（无标题）')}</span>
      <span class="tk">${num(s.token_count)} tok</span>
      <span class="tag">${num((s.block_range || [0, 0])[1] - (s.block_range || [0, 0])[0] + 1)} 块</span>
    </div>
    <div class="section-body" style="display:none"></div>
  </div>`
}

async function toggleSection(sid) {
  if (state.docs.open === sid) { state.docs.open = null; updateSectionOpen(); return }
  state.docs.open = sid
  updateSectionOpen()
  const row = $(`.section-row[data-sid="${cssEsc(sid)}"]`)
  const body = row && row.querySelector('.section-body')
  if (!body) return
  if (state.docs.blocks[sid]) { body.innerHTML = state.docs.blocks[sid]; return }
  body.innerHTML = '<div class="empty"><span class="spinner"></span> 载入原文块…</div>'
  try {
    const data = await api('/versions/' + encodeURIComponent(state.docs.versionId) + '/sections/' + encodeURIComponent(sid) + '?limit=200')
    body.innerHTML = blocksHTML(data.blocks || []) + (data.next_offset !== null && data.next_offset !== undefined
      ? `<button class="btn sm ghost mt8" data-more="${esc(sid)}" data-offset="${data.next_offset}">加载更多</button>` : '')
  } catch (e) {
    body.innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>'
  }
  state.docs.blocks[sid] = body.innerHTML
  const more = body.querySelector('[data-more]')
  if (more) more.addEventListener('click', () => loadMoreBlocks(sid, Number(more.dataset.offset), body))
}

function updateSectionOpen() {
  $$('#dtab-outline .section-row').forEach(r => {
    const open = r.dataset.sid === state.docs.open
    r.querySelector('.section-body').style.display = open ? '' : 'none'
    r.classList.toggle('on', open)
  })
}

async function loadMoreBlocks(sid, offset, body) {
  try {
    const data = await api('/versions/' + encodeURIComponent(state.docs.versionId) + '/sections/' + encodeURIComponent(sid) + '?limit=200&offset=' + offset)
    const more = body.querySelector('[data-more]')
    if (more) more.remove()
    body.insertAdjacentHTML('beforeend', blocksHTML(data.blocks || '') ||
      (data.next_offset !== null && data.next_offset !== undefined
        ? `<button class="btn sm ghost mt8" data-more="${esc(sid)}" data-offset="${data.next_offset}">加载更多</button>` : ''))
    state.docs.blocks[sid] = body.innerHTML
    const m = body.querySelector('[data-more]')
    if (m) m.addEventListener('click', () => loadMoreBlocks(sid, Number(m.dataset.offset), body))
  } catch (e) { toast('加载更多失败：' + e.message, 'bad') }
}

function safeTable(html) {
  const doc = new DOMParser().parseFromString(String(html || ''), 'text/html')
  const allowed = new Set(['TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TD', 'TH', 'CAPTION', 'BR', 'B', 'STRONG', 'I', 'EM', 'SUP', 'SUB', 'SPAN'])
  const walk = (node) => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType !== 1) continue
      if (!allowed.has(child.tagName)) {
        const text = doc.createTextNode(child.textContent || '')
        child.parentNode.replaceChild(text, child)
        continue
      }
      for (const attr of Array.from(child.attributes)) {
        if (!['colspan', 'rowspan'].includes(attr.name.toLowerCase())) child.removeAttribute(attr.name)
      }
      walk(child)
    }
  }
  walk(doc.body)
  return doc.body.innerHTML
}

function assetURL(assetId) {
  return API + '/versions/' + encodeURIComponent(state.docs.versionId) + '/assets/' + encodeURIComponent(assetId)
}

function blockMediaHTML(b, spans) {
  const ids = Array.isArray(b.asset_ids) ? b.asset_ids : []
  const imgs = (b.type === 'image' || b.type === 'chart') && ids.length
    ? ids.map(id => `<img class="asset" loading="lazy" src="${esc(assetURL(id))}" alt="${esc(short(b.block_id, 20))}">`).join('')
    : ''
  if (b.type === 'table') {
    if (b.text && /<table/i.test(b.text)) return `<div class="tx">${safeTable(b.text)}</div>`
    if (imgs) return `<div class="tx">${imgs}</div>`
    return `<div class="tx"><span class="asset-miss">表格内容缺失（解析时未生成 HTML）</span></div>`
  }
  if (b.type === 'equation') return `<div class="eq">${markedText(b.text || '（公式为空）', spans)}</div>`
  return `<div class="tx">${markedText(b.text || '', spans)}${b.text ? '' : '<span class="asset-miss">（空块）</span>'}</div>${imgs}`
}

function blocksHTML(blocks) {
  if (!blocks || !blocks.length) return ''
  const hm = highlightSpans()
  return blocks.map(b => `<div class="block type-${esc(b.type || 'text')}">
    <div class="bh"><span class="tag">${esc(b.type || 'text')}</span>${b.page ? '<span>第 ' + b.page + ' 页</span>' : ''}
      <span class="mono">${esc(short(b.block_id, 26))}</span>${b.heading_level ? '<span>H' + b.heading_level + '</span>' : ''}</div>
    ${blockMediaHTML(b, hm[b.block_id])}</div>`).join('')
}

async function retrieveDoc() {
  const q = ($('#qRetrieve').value || '').trim()
  if (!q || !state.active) return
  const out = $('#retrieveOut')
  out.innerHTML = '<div class="empty"><span class="spinner"></span> 检索中…</div>'
  try {
    const data = await api('/versions/' + encodeURIComponent(state.active.version_id) + '/retrieve?q=' + encodeURIComponent(q) + '&k=12')
    const blocks = data.blocks || []
    out.innerHTML = (data.dense_used ? '<span class="badge info">dense 已启用</span>' : '<span class="badge mute">仅词法层 · dense 未部署</span>') +
      (blocks.length ? blocks.map(b => `<div class="block">
        <div class="bh"><span class="score">${typeof b.score === 'number' ? b.score.toFixed(3) : ''}</span>
          ${b.page ? '<span>第 ' + b.page + ' 页</span>' : ''}
          <span class="tag">${esc((b.layers || []).join('+') || 'lexical')}</span>
          <span class="mono">${esc(short(b.block_id, 26))}</span></div>
        <div class="tx">${esc(b.text || '')}</div></div>`).join('') : '<div class="empty">没有命中</div>')
  } catch (e) { out.innerHTML = '<div class="empty">检索失败：' + esc(e.message) + '</div>' }
}

/* ---------------- 知识图谱 ---------------- */
function graphVersion() {
  return (state.graph.versionId && state.versions.find(v => v.version_id === state.graph.versionId)) ? state.graph.versionId : (state.active && state.active.version_id)
}

function renderGraph() {
  const el = $('#view-graph')
  const vid = graphVersion()
  if (!vid) {
    el.innerHTML = '<div class="empty">先在「文档解析」上传并选中一份文档。</div>'
    return
  }
  const gflow = state.selectedFlow.graph
  el.innerHTML = `
    <div class="card">
      <div class="card-h"><h3><span class="dot"></span>图谱构建</h3><span class="sub mono">${esc(vid)}</span></div>
      <div class="row">
        <div class="field" style="max-width:200px"><label>LLM 增强章节数（0 = 仅确定性层）</label>
          <input class="input" id="gLlm" type="number" min="0" max="32" value="0"></div>
        <div class="field" style="max-width:220px"><label>增强模型</label>
          <input class="input" value="${esc(modelLabel())}" readonly title="右上角全局切换"></div>
        <div class="field" style="max-width:220px"><label>Flow（领域）</label>
          <select class="select" id="gFlow">${flowsFor('graph').map(f => `<option value="${esc(f.flow_id)}" ${f.flow_id === gflow ? 'selected' : ''}>${esc(f.flow_id)}</option>`).join('')}</select></div>
        <button class="btn primary" id="gBuild">构建 / 重建</button>
        <span class="hint" id="gBuildHint">重建是幂等的：先清空本版本图谱再写入。</span>
      </div>
      <div id="gStats" class="mt12"><div class="hint">尚未构建。确定性层无需模型；LLM 增强逐条校验精确引文，不合规丢弃并计数。</div></div>
    </div>

    <div class="card mt16">
      <div class="card-h"><h3>子图浏览</h3><span class="sub" id="gCount"></span></div>
      <div class="row">
        <input class="input flex1" id="gTerm" placeholder="按 label / key 模糊搜索，例如：营业收入、tracking、第3条">
        <select class="select" id="gKind">
          <option value="">全部类型</option>
          ${['document', 'section', 'definition', 'clause', 'table', 'fact', 'block', 'entity'].map(k => `<option value="${k}">${k}</option>`).join('')}
        </select>
        <button class="btn primary" id="gQuery">查询</button>
        <button class="btn ghost" id="gReset">重置</button>
      </div>
      <div class="gwrap mt12">
        <svg id="gSvg" viewBox="0 0 900 560" preserveAspectRatio="xMidYMid meet"></svg>
        <div class="glegend">
          ${['document', 'section', 'definition', 'clause', 'table', 'fact', 'block', 'entity'].map(k => `<span><i style="background:var(--kind-${k})"></i>${k}</span>`).join('')}
        </div>
        <div class="gtools"><button class="btn sm ghost" id="gRedraw">重排</button></div>
      </div>
        <div class="hint mt8">默认绘制结构层（document/section/table/block/definition/clause）；LLM 实体与表格单元格在“全部类型”里单独选 entity / fact 查看，表格单元格最多绘 60 个。</div>
    </div>

    <div class="grid split mt16">
      <div class="card"><div class="card-h"><h3>节点</h3><span class="sub" id="gNodeCount"></span></div><div id="gNodes" class="list"></div></div>
      <div class="card"><div class="card-h"><h3>节点详情</h3><span class="sub">点击图中节点</span></div><div id="gDetail"><div class="empty">点击左侧节点或图中圆点，查看关联边与元数据。</div></div></div>
    </div>`

  $('#gBuild').addEventListener('click', buildGraph)
  $('#gQuery').addEventListener('click', () => queryGraph())
  $('#gTerm').addEventListener('keydown', e => { if (e.key === 'Enter') queryGraph() })
  $('#gReset').addEventListener('click', async () => { $('#gTerm').value = ''; $('#gKind').value = ''; await queryGraph() })
  $('#gRedraw').addEventListener('click', () => { if (state.graph.data) drawGraph(state.graph.data) })

  if (state.graph.versionId !== vid) {
    state.graph = { versionId: vid, stats: null, data: null, selected: null }
  }
  loadGraphStats()
  queryGraph()
}

async function buildGraph() {
  const vid = graphVersion()
  if (!vid) return
  const btn = $('#gBuild'); btn.disabled = true
  const llm = Math.max(0, Math.min(32, Number($('#gLlm').value || 0)))
  $('#gStats').innerHTML = '<div class="hint"><span class="spinner"></span> 构建中' + (llm ? '（含 ' + llm + ' 个章节的 LLM 增强，可能需要数分钟）' : '') + '…</div>'
  try {
    const stats = await api('/versions/' + encodeURIComponent(vid) + '/graph/build', {
      method: 'POST',
      body: { llm_sections: llm, profile: state.models.chosen, flow_id: $('#gFlow').value }
    })
    state.graph.stats = stats
    toast('图谱已构建：' + num(stats.node_total) + ' 节点 / ' + num(stats.edge_total) + ' 边' + (stats.rejected ? '，拒绝 ' + stats.rejected + ' 条 LLM 候选' : ''), 'ok')
    renderGraphStats(stats)
    await queryGraph()
  } catch (e) {
    $('#gStats').innerHTML = '<div class="empty">构建失败：' + esc(e.message) + '</div>'
    toast('图谱构建失败：' + e.message, 'bad')
  } finally { btn.disabled = false }
}

async function loadGraphStats() {
  const vid = graphVersion(); if (!vid) return
  try {
    const stats = await api('/versions/' + encodeURIComponent(vid) + '/graph/stats')
    state.graph.stats = stats
    renderGraphStats(stats)
  } catch (e) { /* 未构建时静默 */ }
}

function renderGraphStats(stats) {
  const box = $('#gStats'); if (!box || !stats) return
  if (!stats.node_total) {
    box.innerHTML = '<div class="hint">本版本尚未构建图谱。<button class="btn sm primary" id="gBuild2">立即构建（确定性层）</button></div>'
    const b = $('#gBuild2'); if (b) b.addEventListener('click', buildGraph)
    return
  }
  const kinds = (stats.nodes || []).slice().sort((a, b) => b.count - a.count)
  const types = (stats.edges || []).slice().sort((a, b) => b.count - a.count)
  const skipTotal = Object.values(stats.skipped || {}).reduce((n, v) => n + (Number(v) || 0), 0)
  const maxN = Math.max(1, ...kinds.map(k => k.count))
  box.innerHTML = `
    <div class="row" style="justify-content:space-between"><span class="badge info">${num(stats.node_total)} 节点</span><span class="badge mute">${num(stats.edge_total)} 边</span>
      ${(stats.llm_sections || skipTotal) ? `<span class="badge warn">LLM 章节 ${stats.llm_sections} · 实体 ${num(stats.entities)} · 关系 ${num(stats.relations)} · 拒绝 ${num(stats.rejected)}${skipTotal ? ' · 跳过 ' + skipTotal : ''}</span>` : ''}</div>
    <div class="grid g2 mt12">
      <div>${kinds.map(k => `<div class="mt8"><div class="row" style="justify-content:space-between"><span class="tag">${esc(k.kind)}</span><span class="mono small">${num(k.count)}</span></div>
        <div class="bar mt8" style="height:6px"><i style="width:${Math.max(3, k.count / maxN * 100)}%;background:var(--kind-${cssKind(k.kind)})"></i></div></div>`).join('')}</div>
      <div>${types.map(t => `<div class="mt8"><div class="row" style="justify-content:space-between"><span class="tag">${esc(t.type)}</span><span class="mono small">${num(t.count)}</span></div>
        <div class="bar mt8" style="height:6px"><i style="width:${Math.max(3, t.count / Math.max(1, types[0].count) * 100)}%;background:#3d5a78"></i></div></div>`).join('')}</div>
    </div>`
}

function cssKind(kind) { return ['document', 'section', 'definition', 'clause', 'table', 'fact', 'block', 'entity'].includes(kind) ? kind : 'block' }

async function queryGraph() {
  const vid = graphVersion(); if (!vid) return
  const term = ($('#gTerm') && $('#gTerm').value || '').trim()
  const kind = $('#gKind') && $('#gKind').value || ''
  const svg = $('#gSvg')
  if (svg) svg.innerHTML = '<text x="450" y="210" text-anchor="middle" fill="#5d6b7c" font-size="12">查询中…</text>'
  try {
    let qs = '?limit=200'
    if (term) qs += '&term=' + encodeURIComponent(term)
    if (kind) qs += '&kind=' + encodeURIComponent(kind)
    // 默认只取结构层（表格单元格由 fact 类型或表格节点聚焦时再取），
    // 否则 `fact` 会把子图名额挤满，只剩一团散点。
    if (!term && !kind) qs = '?kinds=' + encodeURIComponent(GRAPH_KINDS.join(',')) + '&limit=400'
    const data = await api('/versions/' + encodeURIComponent(vid) + '/graph' + qs)
    state.graph.data = data
    state.graph.selected = null
    drawGraph(data)
    renderGraphNodes(data)
    renderGraphDetail(null)
  } catch (e) {
    if (svg) svg.innerHTML = '<text x="450" y="210" text-anchor="middle" fill="#f26d6d" font-size="12">查询失败：' + esc(e.message) + '</text>'
  }
}

function renderGraphNodes(data) {
  const nodes = data.nodes || []
  const cnt = $('#gNodeCount')
  if (cnt) cnt.textContent = nodes.length + ' 个节点'
  const box = $('#gNodes'); if (!box) return
  if (!nodes.length) { box.innerHTML = '<div class="empty">没有节点。先构建图谱，或更换搜索条件。</div>'; return }
  box.innerHTML = nodes.map(n => `<div class="item" data-node="${esc(n.node_id)}">
    <div class="flex1"><div class="t ellipsis">${esc(n.label || n.key || n.node_id)}</div>
      <div class="m"><span class="tag">${esc(n.kind)}</span> <span class="mono">${esc(short(n.node_id, 20))}</span>${n.value ? ' · ' + esc(short(String(n.value), 40)) : ''}</div></div>
    <span class="badge mute">${n.metadata && (n.metadata.page ? '第 ' + n.metadata.page + ' 页' : '')}</span>
  </div>`).join('')
  $$('#gNodes .item').forEach(it => it.addEventListener('click', () => focusNode(it.dataset.node)))
}

async function focusNode(nodeId) {
  const vid = graphVersion(); if (!vid || !nodeId) return
  try {
    const data = await api('/versions/' + encodeURIComponent(vid) + '/graph?node_id=' + encodeURIComponent(nodeId) + '&limit=200')
    state.graph.data = data
    const node = (data.nodes || []).find(n => n.node_id === nodeId) || null
    state.graph.selected = nodeId
    drawGraph(data, nodeId)
    renderGraphNodes(data)
    renderGraphDetail(data, node)
  } catch (e) { toast('节点查询失败：' + e.message, 'bad') }
}

function renderGraphDetail(data, node) {
  const box = $('#gDetail'); if (!box) return
  if (!data || !node) { box.innerHTML = '<div class="empty">点击左侧节点或图中圆点，查看关联边与元数据。</div>'; return }
  const edges = (data.edges || []).filter(e => e.src === node.node_id || e.dst === node.node_id)
  const byId = new Map((data.nodes || []).map(n => [n.node_id, n]))
  const md = node.metadata && Object.keys(node.metadata).length ? JSON.stringify(node.metadata, null, 2) : ''
  box.innerHTML = `
    <div class="row" style="justify-content:space-between"><span class="tag">${esc(node.kind)}</span><span class="mono small faint">${esc(node.node_id)}</span></div>
    <div class="mt8" style="font-weight:600">${esc(node.label || node.key || '')}</div>
    ${node.value ? '<div class="muted mt8">' + esc(String(node.value)) + '</div>' : ''}
    ${md ? '<div class="panel-title mt12">metadata</div><pre class="codebox">' + esc(md) + '</pre>' : ''}
    <div class="panel-title mt12">关联边 · ${edges.length}</div>
    ${edges.length ? '<table class="table"><thead><tr><th>类型</th><th>方向</th><th>对端</th></tr></thead><tbody>' + edges.map(e => {
      const other = byId.get(e.src === node.node_id ? e.dst : e.src)
      return `<tr><td><span class="tag">${esc(e.type)}</span></td><td>${e.src === node.node_id ? '→' : '←'}</td><td>${esc((other && (other.label || other.key)) || (e.src === node.node_id ? e.dst : e.src))}</td></tr>`
    }).join('') + '</tbody></table>' : '<div class="hint">没有关联边。</div>'}`
}

/* 图谱布局：以 document 为中心的分层同心环（BFS 深度 = 环），
   结构性节点全画，表格单元格最多画 60 个（其余在左侧节点列表检索）。 */
const GRAPH_KINDS = ['document', 'section', 'table', 'block', 'definition', 'clause']
const GRAPH_RANK = { document: 0, section: 1, table: 2, block: 3, definition: 4, clause: 5, entity: 6, fact: 9 }
const GRAPH_LABEL_KINDS = new Set(['document', 'section', 'table', 'entity', 'definition', 'clause'])
const GRAPH_MAX_NODES = 200
const GRAPH_MAX_FACTS = 60

function drawGraph(data, highlight) {
  const svg = $('#gSvg'); if (!svg) return
  const W = 900, H = 560
  const rank = n => (n.node_id === highlight ? -1 : (GRAPH_RANK[n.kind] ?? 7))
  const sorted = (data.nodes || []).slice().sort((a, b) =>
    rank(a) - rank(b) || String(a.label || '').localeCompare(String(b.label || '')))
  const structural = sorted.filter(n => n.kind !== 'fact')
  const facts = sorted.filter(n => n.kind === 'fact')
  const nodes = structural.concat(facts.slice(0, GRAPH_MAX_FACTS)).slice(0, GRAPH_MAX_NODES)
  const ids = new Set(nodes.map(n => n.node_id))
  const edges = (data.edges || []).filter(e => ids.has(e.src) && ids.has(e.dst)).slice(0, 900)
  if (!nodes.length) { svg.innerHTML = '<text x="450" y="280" text-anchor="middle" fill="#5d6b7c" font-size="12">没有可绘制的节点</text>'; return }

  const idx = new Map(nodes.map((n, i) => [n.node_id, i]))
  const links = edges.map(e => [idx.get(e.src), idx.get(e.dst)]).filter(([a, b]) => a !== undefined && b !== undefined)

  const adj = nodes.map(() => [])
  for (const [a, b] of links) { adj[a].push(b); adj[b].push(a) }
  let root = nodes.findIndex(n => n.kind === 'document')
  if (root < 0) root = adj.reduce((best, list, i) => (list.length > adj[best].length ? i : best), 0)
  const depth = new Array(nodes.length).fill(-1)
  depth[root] = 0
  let frontier = [root], maxDepth = 0
  while (frontier.length) {
    const next = []
    for (const i of frontier) for (const j of adj[i]) if (depth[j] < 0) { depth[j] = depth[i] + 1; next.push(j) }
    if (next.length) maxDepth++
    frontier = next
  }
  nodes.forEach((_, i) => { if (depth[i] < 0) depth[i] = maxDepth + 1 })

  const layers = new Map()
  nodes.forEach((n, i) => { const d = depth[i]; if (!layers.has(d)) layers.set(d, []); layers.get(d).push(i) })
  const pos = new Array(nodes.length)
  const unit = Math.min(96, (H / 2 - 64) / Math.max(1, maxDepth))
  for (const [d, list] of [...layers.entries()].sort((a, b) => a[0] - b[0])) {
    list.sort((a, b) => String(nodes[a].label || '').localeCompare(String(nodes[b].label || '')))
    if (d === 0 && list.length === 1) { pos[list[0]] = { x: W / 2, y: H / 2 }; continue }
    const base = d === 0 ? 40 : 46 + d * unit
    let rest = list, ring = 0
    while (rest.length) {
      const r = base + ring * 34
      const cap = Math.max(6, Math.floor((2 * Math.PI * r * 1.35) / 34))
      const chunk = rest.slice(0, cap); rest = rest.slice(cap)
      const offset = ring % 2 ? Math.PI / Math.max(1, chunk.length) : 0
      chunk.forEach((i, k) => {
        const a = -Math.PI / 2 + offset + 2 * Math.PI * (k + 0.5) / chunk.length
        pos[i] = { x: W / 2 + Math.cos(a) * r * 1.35, y: H / 2 + Math.sin(a) * r }
      })
      ring++
    }
  }

  const deg = new Map()
  for (const [a, b] of links) { deg.set(a, (deg.get(a) || 0) + 1); deg.set(b, (deg.get(b) || 0) + 1) }
  const hi = highlight || null
  let out = ''
  for (const [a, b] of links) {
    const active = hi && (nodes[a].node_id === hi || nodes[b].node_id === hi)
    const fine = nodes[a].kind === 'fact' || nodes[b].kind === 'fact'
    out += `<line x1="${pos[a].x.toFixed(1)}" y1="${pos[a].y.toFixed(1)}" x2="${pos[b].x.toFixed(1)}" y2="${pos[b].y.toFixed(1)}" stroke="${active ? '#4d8fc9' : '#22303f'}" stroke-width="${active ? 1.6 : (fine ? 0.5 : 0.9)}" opacity="${active ? 1 : 0.55}" />`
  }
  nodes.forEach((n, i) => {
    const p = pos[i]
    const kind = cssKind(n.kind)
    const r = n.kind === 'document' ? 12 : (n.kind === 'section' ? 8 : (n.kind === 'fact' ? 4 : 5.5))
    const label = short(String(n.label || n.key || ''), 14)
    out += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${r}" fill="var(--kind-${kind})" opacity="${hi && n.node_id !== hi ? .3 : .92}" data-nid="${esc(n.node_id)}"><title>${esc(n.kind + ' · ' + (n.label || n.key || '') + (n.value ? ' = ' + String(n.value).slice(0, 80) : ''))}</title></circle>`
    const layerSize = (layers.get(depth[i]) || []).length
    const showLabel = GRAPH_LABEL_KINDS.has(n.kind) && label &&
      (layerSize <= 26 || n.kind === 'document' || n.kind === 'table' || n.node_id === hi)
    if (showLabel) {
      const left = p.x < W / 2
      out += `<text x="${(p.x + (left ? -r - 3 : r + 3)).toFixed(1)}" y="${(p.y + 3).toFixed(1)}" text-anchor="${left ? 'end' : 'start'}" font-size="9.5" fill="${hi && n.node_id === hi ? '#dfe9f5' : '#9fb0c4'}" opacity="${hi && n.node_id !== hi ? .5 : 1}">${esc(label)}</text>`
    }
  })
  const drawnFacts = nodes.filter(n => n.kind === 'fact').length
  if (facts.length > drawnFacts) {
    out += `<text x="12" y="18" font-size="10.5" fill="#5d6b7c">仅绘出 ${drawnFacts} / ${facts.length} 个表格单元格；其余在左侧节点列表按 label 检索</text>`
  }
  svg.innerHTML = out
  $$('#gSvg circle').forEach(c => c.addEventListener('click', () => focusNode(c.dataset.nid)))
}

/* ---------------- 文档问答 ---------------- */
function modelLabel(name) {
  const n = name || state.models.chosen
  const m = state.models.list.find(x => x.name === n)
  return (m && (m.label || m.weights)) || n || '—'
}

function renderQA() {
  const el = $('#view-qa')
  const qaFlows = flowsFor('qa')
  const flow = state.qa.flow || state.selectedFlow.qa || (qaFlows[0] && qaFlows[0].flow_id)
  state.qa.flow = flow
  if (state.qa.picked === null) state.qa.picked = new Set(state.active ? [state.active.version_id] : [])
  state.qa.picked = new Set([...state.qa.picked].filter(id => state.versions.some(v => v.version_id === id)))
  const docs = state.versions
  el.innerHTML = `
    <div class="grid g-side">
      <div class="card">
        <div class="card-h"><h3><span class="dot"></span>提问</h3><span class="sub">答案带原文证据 · 可多文档</span></div>
        <div class="field"><label>Flow（领域 × 问答）</label>
          <select class="select" id="qaFlow">${qaFlows.map(f => `<option value="${esc(f.flow_id)}" ${f.flow_id === flow ? 'selected' : ''}>${esc(f.flow_id)} · ${esc(f.description || '')}</option>`).join('')}</select></div>
        <div class="field"><label>目标文档（可多选）</label>
          <div class="row" style="justify-content:space-between">
            <span class="hint">勾选参与问答的文档</span>
            <span class="row"><button class="btn sm ghost" id="qaAll">全选</button><button class="btn sm ghost" id="qaNone">清空</button></span>
          </div>
          <div class="doc-pick mt8" id="qaDocPick">${docs.length ? docs.map(v => `<label class="row">
            <input type="checkbox" data-vid="${esc(v.version_id)}" ${state.qa.picked.has(v.version_id) ? 'checked' : ''}>
            <span class="t">${esc(v.title || v.version_id)}</span>
            <span class="v">${esc(STATUS_LABEL[(v.status || '').toLowerCase()] || v.status || '')}</span></label>`).join('')
            : '<div class="empty">暂无文档，先在「文档解析」上传或在此上传</div>'}</div>
          <div class="upload-mini mt8" id="qaUpload">＋ 上传新文档（解析完成后自动勾选）<input type="file" id="qaFile" hidden accept=".pdf,.docx,.doc,.pptx,.xlsx,.html,.htm,.md"></div>
        </div>
        <div class="field"><label>问题</label>
          <textarea class="textarea" id="qaQuestion" placeholder="例如：这几份文档的检测方法分别在哪些数据集上评估？指标是多少？"></textarea></div>
        <div class="row">
          <div class="field" style="max-width:190px"><label>推理模型</label><input class="input" value="${esc(modelLabel())}" readonly title="在右上角切换"></div>
          <div class="field" style="max-width:130px"><label>追问</label><label class="check"><input type="checkbox" id="qaFollow">follow_up</label></div>
        </div>
        <div class="row mt8">
          <button class="btn primary" id="qaSubmit">提交问答</button>
          <button class="btn ghost" id="qaCancel" disabled>取消</button>
        </div>
        <div class="hint mt8">已勾选 <span id="qaPickCount">${state.qa.picked.size}</span> 份文档；未勾选时不会提交。</div>
      </div>
      <div class="card">
        <div class="card-h"><h3>运行状态</h3><span class="sub" id="qaTaskId"></span></div>
        <div id="qaStatus"><div class="empty">提交问题后，这里显示读取 → 证据 → 综合 → 复核的进度。</div></div>
        <div id="qaProv" class="mt12"></div>
      </div>
    </div>
    <div class="card mt16">
      <div class="card-h"><h3>答案与证据</h3><span class="sub" id="qaCoverage"></span></div>
      <div id="qaAnswer"><div class="empty">尚无结果。</div></div>
    </div>`

  const syncPicked = () => {
    state.qa.picked = new Set($$('#qaDocPick input[type=checkbox]').filter(c => c.checked).map(c => c.dataset.vid))
    const n = $('#qaPickCount'); if (n) n.textContent = state.qa.picked.size
  }
  $$('#qaDocPick input[type=checkbox]').forEach(c => c.addEventListener('change', syncPicked))
  $('#qaAll').addEventListener('click', () => { $$('#qaDocPick input[type=checkbox]').forEach(c => { c.checked = true }); syncPicked() })
  $('#qaNone').addEventListener('click', () => { $$('#qaDocPick input[type=checkbox]').forEach(c => { c.checked = false }); syncPicked() })
  const upload = $('#qaUpload'), file = $('#qaFile')
  upload.addEventListener('click', e => { if (e.target !== file) file.click() })
  file.addEventListener('change', async () => {
    if (!file.files[0]) return
    upload.textContent = '正在上传并解析：' + file.files[0].name + '（可能需要数十秒）'
    try {
      const v = await api('/documents?filename=' + encodeURIComponent(file.files[0].name), { method: 'POST', body: file.files[0], raw: true })
      await loadVersions(v.version_id)
      state.qa.picked.add(v.version_id)
      toast('解析完成：' + (v.title || v.version_id), v.status === 'ready' ? 'ok' : 'bad')
    } catch (e) { toast('上传失败：' + e.message, 'bad') }
    file.value = ''
    renderQA()
  })
  $('#qaFlow').addEventListener('change', e => { state.qa.flow = e.target.value; state.selectedFlow.qa = e.target.value })
  $('#qaSubmit').addEventListener('click', submitQA)
  $('#qaCancel').addEventListener('click', cancelQA)
  $('#qaQuestion').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) submitQA() })
  if (state.qa.task) {
    evidenceOrder()
    $$('#qaAnswer .ev-doc[data-vid]').forEach(el => el.addEventListener('click', () => {
      const v = state.versions.find(x => x.version_id === el.dataset.vid)
      if (v) { setActive(v, { silent: true }); go('docs') }
    }))
    renderQAStatus(); renderQAAnswer()
  }
}

async function submitQA() {
  const q = ($('#qaQuestion').value || '').trim()
  if (!q) { toast('请输入问题', 'bad'); return }
  const picked = [...state.qa.picked]
  if (!picked.length) { toast('请至少勾选一份文档', 'bad'); return }
  const btn = $('#qaSubmit'); btn.disabled = true
  $('#qaCancel').disabled = false
  $('#qaStatus').innerHTML = '<div class="empty"><span class="spinner"></span> 提交任务…</div>'
  $('#qaAnswer').innerHTML = '<div class="empty">等待模型读取…</div>'
  $('#qaProv').innerHTML = ''
  try {
    const body = {
      question: q, mode: 'selected', version_ids: picked,
      follow_up: !!$('#qaFollow').checked, profile: state.models.chosen,
    }
    const res = await api('/flows/' + encodeURIComponent(state.qa.flow) + '/tasks', { method: 'POST', body })
    state.qa.taskId = res.task_id
    state.qa.task = null
    state.qa.evidence = null
    state.qa.colorOf = null
    state.qa.order = []
    state.qa.preview = null
    $('#qaTaskId').textContent = res.task_id
    toast('任务已受理', 'ok')
    await pollTask(res.task_id)
  } catch (e) {
    $('#qaStatus').innerHTML = '<div class="empty">提交失败：' + esc(e.message) + '</div>'
    toast('提交失败：' + e.message, 'bad')
    btn.disabled = false; $('#qaCancel').disabled = true
  }
}

function stopQATimer() { if (state.qa.timer) { clearTimeout(state.qa.timer); state.qa.timer = null } }

async function pollTask(taskId) {
  stopQATimer()
  try {
    const t = await api('/tasks/' + encodeURIComponent(taskId) + '?detail=true')
    state.qa.task = t
      try { localStorage.setItem('docagent.lastTask', taskId) } catch (_) {}
    renderQAStatus()
    if (!TERMINAL.has(t.status)) {
      state.qa.timer = setTimeout(() => pollTask(taskId), 1600)
    } else {
      $('#qaSubmit').disabled = false
      $('#qaCancel').disabled = true
      await loadTaskEvidence(taskId)
      evidenceOrder()
      state.docs.blocks = {}
      renderQAAnswer()
    }
  } catch (e) {
    $('#qaStatus').innerHTML = '<div class="empty">查询任务失败：' + esc(e.message) + '</div>'
    state.qa.timer = setTimeout(() => pollTask(taskId), 3500)
  }
}

async function cancelQA() {
  if (!state.qa.taskId) return
  try { await api('/tasks/' + encodeURIComponent(state.qa.taskId) + '/cancel', { method: 'POST' }); toast('已取消', 'ok') }
  catch (e) { toast('取消失败：' + e.message, 'bad') }
}

async function loadTaskEvidence(taskId) {
  try { state.qa.evidence = await api('/tasks/' + encodeURIComponent(taskId) + '/evidence') || [] }
  catch (_) { state.qa.evidence = [] }
}

const STAGES = ['pending', 'running', 'verifying', 'synthesizing', 'succeeded']

function renderQAStatus() {
  const t = state.qa.task
  const box = $('#qaStatus'); if (!box) return
  if (!t) return
  const idx = STAGES.indexOf(t.status)
  const done = t.status === 'succeeded' || t.status === 'partial'
  box.innerHTML = `
    <div class="stepper">${STAGES.map((s, i) => `<span class="s ${done || (idx >= 0 && i < idx) ? 'done' : (i === idx ? 'now' : '')}">${s}</span>`).join('')}
      ${TERMINAL.has(t.status) && !done ? '<span class="s now">' + esc(t.status) + '</span>' : ''}</div>
    <div class="kv mt12">
      <span class="k">状态</span><span>${badgeFor(t.status)}</span>
      <span class="k">任务</span><span class="mono small">${esc(t.task_id || state.qa.taskId)}</span>
      <span class="k">flow</span><span class="mono small">${esc((t.plan && t.plan.flow_id) || state.qa.flow || '—')}</span>
      <span class="k">更新</span><span>${when(t.updated_at || t.created_at)}</span>
    </div>`
  const cov = $('#qaCoverage')
  if (cov) {
    const coverage = t.coverage || []
    const total = coverage.reduce((s, c) => s + (c.count || 0), 0)
    cov.textContent = total ? total + ' 个语料单元被读取/抽取' : ''
  }
}

function badgeFor(status) {
  const map = { succeeded: 'good', partial: 'warn', failed: 'bad', cancelled: 'mute', interrupted: 'warn', running: 'info', pending: 'mute', verifying: 'info', synthesizing: 'info' }
  return '<span class="badge ' + (map[status] || 'mute') + '">' + esc(status || '?') + '</span>'
}

function renderQAAnswer() {
  const box = $('#qaAnswer'); if (!box) return
  const t = state.qa.task
  if (!t) { box.innerHTML = '<div class="empty">尚无结果。</div>'; return }
  if (!TERMINAL.has(t.status)) { box.innerHTML = '<div class="empty"><span class="spinner"></span> 模型处理中…</div>'; return }
  if (t.status === 'failed') { box.innerHTML = '<div class="empty">任务失败：' + esc((t.result && (t.result.reason || t.result.error)) || '未知原因') + '</div>'; return }
  if (t.status === 'cancelled' || t.status === 'interrupted') { box.innerHTML = '<div class="empty">任务已 ' + esc(t.status) + '</div>'; return }

  const r = t.result || {}
  const sts = r.statements || []
  const ev = new Map((state.qa.evidence || []).map(e => [e.evidence_id, e]))
  const answerBadge = r.answer_status === 'answered' ? '<span class="badge good">answered</span>'
    : '<span class="badge warn">' + esc(r.answer_status || 'insufficient') + '</span>'

  box.innerHTML = `
    <div class="row" style="justify-content:space-between">
      <div class="row">${answerBadge}<span class="badge mute">${num(sts.length)} 条陈述</span>
        ${r.uncertainty && r.uncertainty.length ? '<span class="badge warn">不确定性 ' + num(r.uncertainty.length) + '</span>' : ''}</div>
      <button class="btn sm ghost" id="qaVerifyProv">重验溯源清单</button>
    </div>
    <div class="mt12">${sts.length ? sts.map((s, i) => statementHTML(s, i, ev)).join('') : '<div class="empty">模型未给出受证据支持的陈述。</div>'}</div>
    <div id="qaPreview" class="pdf-panel mt16" hidden></div>
    ${relatedDocChipsHTML() ? '<div class="panel-title mt12">相关文档</div><div class="ev-legend">' + relatedDocChipsHTML() + '</div>' : ''}
    ${r.uncertainty && r.uncertainty.length ? '<div class="panel-title mt12">不确定性</div><div class="hint">' + r.uncertainty.map(u => esc(String(u))).join('<br>') + '</div>' : ''}`

  const vb = $('#qaVerifyProv'); if (vb) vb.addEventListener('click', verifyTaskProvenance)
  $$('#qaAnswer .cite').forEach(c => c.addEventListener('click', () => showEvidence(c.dataset.eid, c)))
  $$('#qaAnswer .quote[data-eid]').forEach(q => q.addEventListener('click', () => openPdfPreview(q.dataset.eid)))
  $$('#qaAnswer .ev-doc[data-eid]').forEach(ch => ch.addEventListener('click', () => openPdfPreview(ch.dataset.eid)))
  bindDocChipClicks('#qaAnswer')
  if (state.qa.preview) renderPdfPreview()
}

function statementHTML(s, i, evById) {
  const ids = s.evidence_ids || []
  const colorOf = state.qa.colorOf || new Map()
  const spans = []
  for (const id of ids) {
    const e = evById.get(id)
    if (e && e.source_spans) for (const sp of e.source_spans) if (sp.quote) spans.push({ id, sp })
  }
  return `<div class="statement">
    <div class="txt"><span class="mono faint">${i + 1}.</span> ${esc(s.text || '')} ${s.type ? '<span class="tag">' + esc(s.type) + '</span>' : ''}</div>
    ${ids.length ? '<div class="cites">' + ids.map(id => {
      const c = colorOf.get(id)
      const style = c ? ` style="border-color:${c};color:${c}"` : ''
      return '<span class="cite"' + style + ' data-eid="' + esc(id) + '">' + esc(short(id, 14)) + '</span>'
    }).join('') + '</div>' : ''}
    ${spans.slice(0, 3).map(x => quoteHTML(x.sp, colorOf.get(x.id), x.id)).join('')}
  </div>`
}

function quoteHTML(sp, color, eid) {
  const style = color ? ` style="border-left-color:${color};background:${color}14"` : ''
  const ev = eid ? ` class="quote quote-ev" data-eid="${esc(eid)}"` : ' class="quote"'
  return `<div${ev}${style}>“${esc(short(sp.quote, 220))}”<span class="pg">${sp.page ? '第 ' + sp.page + ' 页 · ' : ''}${esc(short(sp.block_id || '', 24))}</span></div>`
}

/* ---- PDF 页预览：在原文版面上框出证据位置 ----
   bbox 是 200dpi 像素坐标（与后端 /pages 默认渲染一致），
   用图片自然尺寸换算成百分比，缩放到任意宽度都不漂移。 */
function versionOf(id) { return state.versions.find(x => x.version_id === id) }

function openPdfPreview(eid) {
  const e = (state.qa.evidence || []).find(x => x.evidence_id === eid)
  if (!e) { toast('证据未找到', 'bad'); return }
  const spans = (e.source_spans || []).filter(s => s.bbox && s.page)
  if (!spans.length) { toast('该证据没有可定位的版面坐标（可能是视觉/表格资产）', 'bad'); return }
  state.qa.preview = { eid, versionId: e.version_id, page: spans[0].page }
  renderPdfPreview()
  const box = $('#qaPreview')
  if (box) { box.hidden = false; box.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }
}

function gotoPreviewPage(page) {
  const p = state.qa.preview
  if (!p || page < 1) return
  const v = versionOf(p.versionId)
  if (v && v.page_count && page > v.page_count) return
  p.page = page
  renderPdfPreview()
}

function renderPdfPreview() {
  const box = $('#qaPreview')
  if (!box) return
  const p = state.qa.preview
  if (!p) { box.hidden = true; box.innerHTML = ''; return }
  const v = versionOf(p.versionId)
  const title = (v && v.title) || p.versionId
  const total = (v && v.page_count) || null
  const colorOf = state.qa.colorOf || new Map()
  // Several evidence items can quote the same paragraph; one box per
  // footprint, marked selected when the clicked evidence is among them.
  const spots = new Map()
  for (const e of state.qa.evidence || []) {
    if (e.version_id !== p.versionId) continue
    for (const sp of e.source_spans || []) {
      if (!sp.bbox || sp.page !== p.page) continue
      const key = sp.bbox.map(n => Math.round(n)).join(':')
      const hit = spots.get(key) || { bbox: sp.bbox, eids: [] }
      hit.eids.push(e.evidence_id)
      spots.set(key, hit)
    }
  }
  const boxes = [...spots.values()].map(b => {
    const sel = b.eids.includes(p.eid)
    return { sel, color: colorOf.get(sel ? p.eid : b.eids[0]), bbox: b.bbox }
  })
  boxes.sort((a, b) => b.sel - a.sel)
  box.hidden = false
  box.innerHTML = `
    <div class="card-h"><h3><span class="dot"></span>PDF 证据预览</h3>
      <span class="sub">${esc(short(title, 48))} · 第 ${p.page}${total ? ' / ' + total : ''} 页</span>
      <span class="row"><button class="btn sm ghost" id="pdfPrev">上一页</button>
        <button class="btn sm ghost" id="pdfNext">下一页</button>
        <button class="btn sm ghost" id="pdfClose">收起</button></span></div>
    <div class="pdf-stage"><img id="pdfImg" alt="第 ${p.page} 页"
      src="${API}/versions/${encodeURIComponent(p.versionId)}/pages/${p.page}"><div class="pdf-overlay" id="pdfOverlay"></div></div>
    <div class="hint mt8">色框为答案引用的原文位置${boxes.length ? '（本页 ' + boxes.length + ' 处）' : '：本页没有可定位的引文'}；点击其他原文引文可跳页。</div>`

  const img = $('#pdfImg')
  const draw = () => {
    const over = $('#pdfOverlay')
    if (!over || !img.naturalWidth) return
    const W = img.naturalWidth, H = img.naturalHeight
    over.innerHTML = boxes.map(b => {
      const [x0, y0, x1, y1] = b.bbox
      const sel = b.sel ? ' sel' : ''
      const c = b.color || '#4da3ff'
      const style = `left:${(x0 / W * 100).toFixed(3)}%;top:${(y0 / H * 100).toFixed(3)}%;` +
        `width:${((x1 - x0) / W * 100).toFixed(3)}%;height:${((y1 - y0) / H * 100).toFixed(3)}%;` +
        `border-color:${c};background:${c}22`
      return `<span class="pdf-box${sel}" style="${style}"></span>`
    }).join('')
  }
  if (img.complete && img.naturalWidth) draw()
  else img.addEventListener('load', draw)
  img.addEventListener('error', () => {
    const stage = box.querySelector('.pdf-stage')
    if (stage) stage.innerHTML = '<div class="empty" style="padding:40px">该文档没有可用的 PDF 页预览（非 PDF 或历史版本已归档）。</div>'
  })
  $('#pdfPrev').addEventListener('click', () => gotoPreviewPage(p.page - 1))
  $('#pdfNext').addEventListener('click', () => gotoPreviewPage(p.page + 1))
  $('#pdfClose').addEventListener('click', () => { state.qa.preview = null; renderPdfPreview() })
}

function showEvidence(eid, node) {
  const e = (state.qa.evidence || []).find(x => x.evidence_id === eid)
  if (!e) { toast('证据未找到', 'bad'); return }
  const exist = $(`.quote[data-for="${cssEsc(eid)}"]`)
  if (exist) { exist.remove(); return }
  const html = `<div class="quote" data-for="${esc(eid)}" style="margin-top:8px">
    ${esc(e.claim || '')}
    ${(e.source_spans || []).filter(s => s.quote).map(s => quoteHTML(s)).join('')}
    <div class="faint small mt8">${esc(e.evidence_type || '')} ${e.dimension ? '· ' + esc(e.dimension) : ''} ${e.verification_status ? '· ' + esc(e.verification_status) : ''}</div>
  </div>`
  node.insertAdjacentHTML('afterend', html)
}

async function verifyTaskProvenance() {
  const id = state.qa.taskId || (state.qa.task && state.qa.task.task_id)
  if (!id) return
  const box = $('#qaProv')
  box.innerHTML = '<div class="hint"><span class="spinner"></span> 重验中…</div>'
  try {
    const data = await api('/tasks/' + encodeURIComponent(id) + '/provenance?verify=true')
    const v = data.verification || {}
    box.innerHTML = `<div class="row">${v.passed ? '<span class="badge good">passed</span>' : '<span class="badge bad">failed</span>'}
      <span class="badge ${v.valid_digest ? 'good' : 'bad'}">digest ${v.valid_digest ? 'valid' : 'invalid'}</span>
      <span class="badge mute">${num(v.citations_checked)} 引文</span></div>
      <div class="mono small faint mt8">${esc((data.manifest && data.manifest.checks_digest) || '')}</div>
      ${(v.failures || []).length ? '<div class="hint mt8" style="color:var(--bad)">' + v.failures.map(f => esc(typeof f === 'string' ? f : JSON.stringify(f))).join('<br>') + '</div>' : ''}`
  } catch (e) { box.innerHTML = '<div class="hint" style="color:var(--bad)">重验失败：' + esc(e.message) + '</div>' }
}

/* ---------------- 报告生成 ---------------- */
function renderReport() {
  const el = $('#view-report')
  const rFlows = flowsFor('report')
  const flow = state.report.flow || state.selectedFlow.report || (rFlows[0] && rFlows[0].flow_id)
  state.report.flow = flow
  if (!state.versions.some(v => v.version_id === state.report.target)) {
    state.report.target = state.active ? state.active.version_id : ((state.versions[0] && state.versions[0].version_id) || '')
  }
  el.innerHTML = `
    <div class="grid g-side">
      <div class="card">
        <div class="card-h"><h3><span class="dot"></span>生成报告</h3><span class="sub">逐节 claims + 精确引文</span></div>
        <div class="field"><label>Flow（领域 × 报告）</label>
          <select class="select" id="rpFlow">${rFlows.map(f => `<option value="${esc(f.flow_id)}" ${f.flow_id === flow ? 'selected' : ''}>${esc(f.flow_id)} · ${esc(f.description || '')}</option>`).join('')}</select></div>
        <div class="field"><label>目标文档</label>
          <select class="select" id="rpTarget">${state.versions.map(v => `<option value="${esc(v.version_id)}" ${v.version_id === state.report.target ? 'selected' : ''}>${esc(v.title || v.version_id)} · ${esc(STATUS_LABEL[(v.status || '').toLowerCase()] || v.status || '')}</option>`).join('') || '<option value="">（暂无文档）</option>'}</select></div>
        <div class="field"><label>主题 / 标题（可空）</label>
          <input class="input" id="rpTopic" placeholder="留空则用文档标题"></div>
        <div class="row mt8">
          <button class="btn primary" id="rpRun">生成报告</button>
          <button class="btn ghost" id="rpCancel" disabled>取消</button>
        </div>
        <div class="hint mt8">推理模型：<span class="mono">${esc(modelLabel())}</span>（右上角切换）· 节数与 token 预算由 Flow 默认值决定。</div>
      </div>
      <div class="card">
        <div class="card-h"><h3>运行状态</h3><span class="sub" id="rpId"></span></div>
        <div id="rpStatus"><div class="empty">提交后显示 pending → running → succeeded / failed。</div></div>
        <div id="rpProv" class="mt12"></div>
      </div>
    </div>

    <div class="card mt16">
      <div class="card-h"><h3>报告结果</h3>
        <div class="row"><button class="btn sm ghost" id="rpTabMd">Markdown</button><a class="btn sm ghost" id="rpDownload" target="_blank" rel="noopener" style="display:none">下载 .md</a></div>
      </div>
      <div id="rpResult"><div class="empty">尚无报告。</div></div>
      <div id="rpMarkdown" style="display:none" class="mt12"></div>
    </div>`

  $('#rpFlow').addEventListener('change', e => { state.report.flow = e.target.value; state.selectedFlow.report = e.target.value })
  $('#rpTarget').addEventListener('change', e => { state.report.target = e.target.value })
  $('#rpRun').addEventListener('click', runReport)
  $('#rpCancel').addEventListener('click', cancelReport)
  $('#rpTabMd').addEventListener('click', toggleMarkdown)
  if (state.report.row) { renderReportStatus(); renderReportResult() }
}

async function runReport() {
  const vid = $('#rpTarget') && $('#rpTarget').value
  if (!vid) { toast('请选择目标文档', 'bad'); return }
  const flow = $('#rpFlow').value
  const topic = ($('#rpTopic').value || '').trim()
  const options = { profile: state.models.chosen }
  const btn = $('#rpRun'); btn.disabled = true
  $('#rpCancel').disabled = false
  $('#rpStatus').innerHTML = '<div class="empty"><span class="spinner"></span> 提交报告任务…</div>'
  $('#rpResult').innerHTML = '<div class="empty">报告生成中，可能需要数分钟（逐节请求 + 复核）。</div>'
  $('#rpProv').innerHTML = ''
  state.report.md = null
  try {
    const res = await api('/flows/' + encodeURIComponent(flow) + '/run', {
      method: 'POST',
      body: { version_ids: [vid], question: topic, options }
    })
    state.report.id = res.report_id
    state.report.row = null
    $('#rpId').textContent = res.report_id
    toast('报告已受理', 'ok')
    await pollReport(res.report_id)
  } catch (e) {
    $('#rpStatus').innerHTML = '<div class="empty">提交失败：' + esc(e.message) + '</div>'
    toast('报告提交失败：' + e.message, 'bad')
    btn.disabled = false; $('#rpCancel').disabled = true
  }
}

function stopReportTimer() { if (state.report.timer) { clearTimeout(state.report.timer); state.report.timer = null } }

async function pollReport(id) {
  stopReportTimer()
  try {
    const row = await api('/reports/' + encodeURIComponent(id))
    state.report.row = row
    renderReportStatus()
    if (row.status === 'pending' || row.status === 'running') {
      state.report.timer = setTimeout(() => pollReport(id), 1800)
      return
    }
    $('#rpRun').disabled = false
    $('#rpCancel').disabled = true
    if (row.status === 'succeeded') {
      renderReportResult()
      await loadReportMarkdown(id, false)
      toast('报告完成', 'ok')
    } else {
      renderReportResult()
    }
  } catch (e) {
    $('#rpStatus').innerHTML = '<div class="empty">查询报告失败：' + esc(e.message) + '</div>'
    state.report.timer = setTimeout(() => pollReport(id), 4000)
  }
}

async function cancelReport() {
  if (!state.report.id) return
  try { await api('/reports/' + encodeURIComponent(state.report.id) + '/cancel', { method: 'POST' }); toast('已取消', 'ok') }
  catch (e) { toast('取消失败：' + e.message, 'bad') }
}

function renderReportStatus() {
  const row = state.report.row
  const box = $('#rpStatus'); if (!box || !row) return
  box.innerHTML = `
    <div class="kv">
      <span class="k">状态</span><span>${badgeFor(row.status)}</span>
      <span class="k">报告</span><span class="mono small">${esc(row.report_id)}</span>
      <span class="k">flow</span><span class="mono small">${esc(row.flow_id)}</span>
      <span class="k">更新</span><span>${when(row.updated_at)}</span>
    </div>
    ${row.status === 'running' ? '<div class="bar mt12"><i style="width:36%;animation:pulse 1.4s infinite"></i></div><div class="hint mt8">逐节抽取并校验引文…</div>' : ''}
    ${row.status === 'failed' && row.result ? '<div class="hint mt12" style="color:var(--bad)">' + esc(row.result.reason || row.result.error || '失败') + '</div>' : ''}`
}

function renderReportResult() {
  const box = $('#rpResult'); if (!box) return
  const row = state.report.row
  if (!row) { box.innerHTML = '<div class="empty">尚无报告。</div>'; return }
  if (row.status !== 'succeeded' || !row.result) { box.innerHTML = '<div class="empty">报告未完成（' + esc(row.status) + '）。</div>'; return }
  const r = row.result
  const sections = r.sections || []
  box.innerHTML = `
    <div class="row" style="justify-content:space-between">
      <div class="row"><span class="badge good">succeeded</span><span class="badge mute">${num(sections.length)} 节</span></div>
      <button class="btn sm ghost" id="rpVerifyProv">重验溯源清单</button>
    </div>
    <div class="hr"></div>
    <div class="section-list">${sections.map((s, i) => `
      <div class="section-row"><div class="sh" style="cursor:default"><span class="idx">${String(i + 1).padStart(2, '0')}</span>
        <span class="ttl">${esc(s.title || '')}</span><span class="tag">${num((s.claims || []).length)} claims</span></div>
        <div class="section-body">${(s.claims || []).map(c => `<div class="statement">
          <div class="txt">${esc(c.text || '')}</div>
          <div class="cites">${(c.citations || []).map(ci => `<span class="cite" title="quote">${esc(short(ci.block_id || '', 20))} · 第 ${num(ci.page)} 页</span>`).join('')}</div>
        </div>`).join('') || '<div class="hint">本节无受支持的 claims。</div>'}</div>
      </div>`).join('')}</div>
    <div class="hint mt12">Markdown 路径：<span class="mono">${esc(r.markdown_path || '')}</span> · 溯源摘要 <span class="mono">${esc(r.provenance_digest || '')}</span></div>`

  const vb = $('#rpVerifyProv'); if (vb) vb.addEventListener('click', verifyReportProvenance)
  const dl = $('#rpDownload')
  if (dl && state.report.id) { dl.href = API + '/reports/' + encodeURIComponent(state.report.id) + '/markdown'; dl.style.display = '' }
}

async function toggleMarkdown() {
  const box = $('#rpMarkdown')
  if (!box) return
  if (box.style.display !== 'none') { box.style.display = 'none'; return }
  box.style.display = ''
  if (state.report.md === null && state.report.id) {
    box.innerHTML = '<div class="empty"><span class="spinner"></span> 载入 Markdown…</div>'
    await loadReportMarkdown(state.report.id, true)
  } else if (state.report.md !== null) {
    box.innerHTML = '<div class="markdown">' + markdownHTML(state.report.md) + '</div>'
  }
}

async function loadReportMarkdown(id, render) {
  try {
    const md = await api('/reports/' + encodeURIComponent(id) + '/markdown')
    state.report.md = md
    if (render) { const b = $('#rpMarkdown'); if (b) b.innerHTML = '<div class="markdown">' + markdownHTML(md) + '</div>' }
  } catch (e) {
    if (render) { const b = $('#rpMarkdown'); if (b) b.innerHTML = '<div class="empty">Markdown 尚不可用：' + esc(e.message) + '</div>' }
  }
}

async function verifyReportProvenance() {
  const id = state.report.id || (state.report.row && state.report.row.report_id)
  if (!id) return
  const box = $('#rpProv')
  box.innerHTML = '<div class="hint"><span class="spinner"></span> 重验中…</div>'
  try {
    const data = await api('/reports/' + encodeURIComponent(id) + '/provenance?verify=true')
    const v = data.verification || {}
    box.innerHTML = `<div class="row">${v.passed ? '<span class="badge good">passed</span>' : '<span class="badge bad">failed</span>'}
      <span class="badge ${v.valid_digest ? 'good' : 'bad'}">digest ${v.valid_digest ? 'valid' : 'invalid'}</span>
      <span class="badge mute">${num(v.citations_checked)} 引文</span></div>
      <div class="mono small faint mt8">${esc((data.manifest && data.manifest.checks_digest) || '')}</div>
      ${(v.failures || []).length ? '<div class="hint mt8" style="color:var(--bad)">' + v.failures.map(f => esc(typeof f === 'string' ? f : JSON.stringify(f))).join('<br>') + '</div>' : ''}`
  } catch (e) { box.innerHTML = '<div class="hint" style="color:var(--bad)">重验失败：' + esc(e.message) + '</div>' }
}

/* 极简 Markdown（先转义，仅还原结构） */
function markdownHTML(src) {
  const lines = String(src || '').replace(/\r\n/g, '\n').split('\n')
  let out = [], inList = false, inCode = false, table = []
  const inline = (s) => esc(s)
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
  const flushList = () => { if (inList) { out.push('</ul>'); inList = false } }
  const flushTable = () => {
    if (!table.length) return
    const rows = table.filter(r => !/^\|?\s*[-:| ]+\s*\|?$/.test(r))
    if (rows.length) {
      out.push('<table>')
      rows.forEach((r, i) => {
        const cells = r.replace(/^\||\|$/g, '').split('|').map(c => inline(c.trim()))
        out.push('<tr>' + cells.map(c => i === 0 ? '<th>' + c + '</th>' : '<td>' + c + '</td>').join('') + '</tr>')
      })
      out.push('</table>')
    }
    table = []
  }
  for (const raw of lines) {
    const line = raw
    if (line.startsWith('```')) { flushList(); flushTable(); inCode = !inCode; out.push(inCode ? '<pre class="codebox">' : '</pre>'); continue }
    if (inCode) { out.push(esc(line) + '\n'); continue }
    if (/^\s*\|.*\|\s*$/.test(line)) { flushList(); table.push(line); continue }
    flushTable()
    const h = line.match(/^(#{1,4})\s+(.*)$/)
    if (h) { flushList(); out.push('<h' + h[1].length + '>' + inline(h[2]) + '</h' + h[1].length + '>'); continue }
    const bq = line.match(/^>\s?(.*)$/)
    if (bq) { flushList(); out.push('<blockquote>' + inline(bq[1]) + '</blockquote>'); continue }
    const li = line.match(/^\s*[-*]\s+(.*)$/)
    if (li) { if (!inList) { out.push('<ul>'); inList = true } out.push('<li>' + inline(li[1]) + '</li>'); continue }
    if (!line.trim()) { flushList(); continue }
    flushList(); out.push('<p>' + inline(line) + '</p>')
  }
  flushList(); flushTable()
  return out.join('')
}

/* ---------------- 审计与运行时 ---------------- */
function renderAudit() {
  const el = $('#view-audit')
  el.innerHTML = `
    <div class="card">
      <div class="card-h"><h3><span class="dot"></span>审计</h3><span class="sub">追加写，不修改历史</span></div>
      <div class="row">
        <div class="field" style="max-width:240px"><label>动作过滤</label>
          <select class="select" id="auAction">
            <option value="">全部</option>
            ${['document.ingest', 'task.submit', 'flow.task', 'flow.run', 'graph.build', 'report.cancel'].map(a => `<option value="${a}">${a}</option>`).join('')}
          </select></div>
        <div class="field" style="max-width:110px"><label>条数</label><input class="input" id="auLimit" type="number" min="1" max="500" value="120"></div>
        <button class="btn primary" id="auLoad">加载</button>
      </div>
      <div id="auBody" class="mt12"><div class="empty">加载最近审计记录。</div></div>
    </div>

    <div class="grid g2 mt16">
      <div class="card"><div class="card-h"><h3>运行时</h3><span class="sub">模型路由与上下文</span></div><div id="rtBody"><div class="empty">—</div></div></div>
      <div class="card"><div class="card-h"><h3>服务与入口</h3><span class="sub">loopback</span></div>
        <div class="kv">
          <span class="k">文档服务</span><span class="mono">127.0.0.1:8791</span>
          <span class="k">模型槽位（单槽）</span><span class="mono">127.0.0.1:8010</span>
          <span class="k">当前权重</span><span class="mono">${esc(modelLabel())}</span>
          <span class="k">OCR</span><span class="mono">127.0.0.1:8017</span>
          <span class="k">DSH 工作台</span><span class="mono">127.0.0.1:6006（前端代理）</span>
          <span class="k">本页</span><span class="mono">/docui/</span>
        </div>
        <div class="hint mt12">本前端与文档服务由 6006 前端代理同源提供；Bearer 在代理侧注入，浏览器不持有凭据。</div>
      </div>
    </div>`

  $('#auLoad').addEventListener('click', loadAudit)
  $('#auAction').addEventListener('change', loadAudit)
  loadAudit()
  loadRuntimePanel()
}

async function loadAudit() {
  const body = $('#auBody'); if (!body) return
  body.innerHTML = '<div class="empty"><span class="spinner"></span> 载入…</div>'
  try {
    const action = $('#auAction').value
    const qs = '?limit=' + Number($('#auLimit').value || 120) + (action ? '&action=' + encodeURIComponent(action) : '')
    const rows = await api('/audit' + qs)
    state.audit.rows = rows
    if (!rows.length) { body.innerHTML = '<div class="empty">没有记录。</div>'; return }
    body.innerHTML = `<table class="table"><thead><tr><th>时间</th><th>动作</th><th>对象</th><th>来源</th><th>详情</th></tr></thead><tbody>
      ${rows.slice(0, 200).map(r => `<tr><td class="small faint nowrap">${when(r.at)}</td>
        <td><span class="tag">${esc(r.action)}</span></td>
        <td class="mono small">${esc(r.object_type || '')} ${esc(short(r.object_id || '', 18))}</td>
        <td class="small">${esc(r.actor || '')}</td>
        <td class="small">${esc(short(JSON.stringify(r.detail || {}), 80))}</td></tr>`).join('')}
    </tbody></table>`
  } catch (e) { body.innerHTML = '<div class="empty">审计加载失败：' + esc(e.message) + '</div>' }
}

async function loadRuntimePanel() {
  try {
    const r = state.runtime || await api('/runtime')
    state.runtime = r
    const box = $('#rtBody'); if (!box) return
    box.innerHTML = `<div class="kv">
      <span class="k">模型</span><span class="mono">${esc(r.model_id)}</span>
      <span class="k">effective_context</span><span class="mono">${num(r.effective_context)}</span>
      <span class="k">vision</span><span>${r.vision ? '是' : '否'}</span>
      <span class="k">dense 检索</span><span>${r.embed_endpoint ? '已配置' : '未配置（仅词法）'}</span>
      <span class="k">profiles</span><span class="mono">${esc(r.routes && r.routes.profiles ? JSON.stringify(r.routes.profiles) : '—')}</span>
    </div>`
  } catch (e) {
    const box = $('#rtBody'); if (box) box.innerHTML = '<div class="empty">运行时不可用：' + esc(e.message) + '</div>'
  }
}

/* ---------------- 启动 ---------------- */
function bindNav() {
  $$('#nav button').forEach(b => b.addEventListener('click', () => { location.hash = b.dataset.view }))
  window.addEventListener('hashchange', () => go(location.hash.replace('#', '') || 'dashboard'))
  $('#activeDocChip').addEventListener('click', () => go('docs'))
}

function cssEsc(v) { return String(v).replace(/\\/g, '\\\\').replace(/"/g, '\\"') }

async function restoreLastTask() {
  let id = ''
  try { id = localStorage.getItem('docagent.lastTask') || '' } catch (_) {}
  if (!id || state.qa.task) return
  try {
    const t = await api('/tasks/' + encodeURIComponent(id) + '?detail=true')
    if (!TERMINAL.has(t.status)) return
    state.qa.taskId = id
    state.qa.task = t
    state.qa.flow = (t.plan && t.plan.flow_id) || state.qa.flow
    await loadTaskEvidence(id)
    evidenceOrder()
  } catch (_) { /* stale task id */ }
}

async function boot() {
  bindNav()
  await Promise.allSettled([loadRuntime(), loadFlows(), loadVersions(), loadModels()])
  await restoreLastTask()
  const view = (location.hash || '#dashboard').replace('#', '')
  go(view || 'dashboard')
}
boot()
})()