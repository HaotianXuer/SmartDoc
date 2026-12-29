const P = {
  plus:'<path d="M12 5v14M5 12h14"/>',
  search:'<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  file:'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  lock:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  up:'<path d="M12 19V5M5 12l7-7 7 7"/>',
  clip:'<path d="m21 11-8.5 8.5a5 5 0 0 1-7-7L14 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L15 7"/>',
  panelR:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
  panelL:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  down:'<path d="m6 9 6 6 6-6"/>',
  right:'<path d="m9 6 6 6-6 6"/>',
  left:'<path d="m15 6-6 6 6 6"/>',
  check:'<path d="M5 12l5 5L20 7"/>',
  shield:'<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  gear:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  book:'<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
  list:'<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  edit:'<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  copy:'<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
  refresh:'<path d="M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5"/>',
  upload:'<path d="M12 15V3M7 8l5-5 5 5"/><path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  alert:'<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  calc:'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>',
  table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
  eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  route:'<circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M8 19h8a3.5 3.5 0 0 0 0-7H8a3.5 3.5 0 0 1 0-7h8"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  brain:'<path d="M12 5a3 3 0 0 0-5.8-1A3 3 0 0 0 4 9a3 3 0 0 0 0 6 3 3 0 0 0 3 4 3 3 0 0 0 5 1z"/><path d="M12 5a3 3 0 0 1 5.8-1A3 3 0 0 1 20 9a3 3 0 0 1 0 6 3 3 0 0 1-3 4 3 3 0 0 1-5 1z"/>',
  chat:'<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
  trash:'<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
  moon:'<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
  ext:'<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
};
const ic = (n, c='') => `<svg class="i ${c}" viewBox="0 0 24 24">${P[n]}</svg>`;
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const sleep = ms => new Promise(r => setTimeout(r, ms));

/* V2 新增图标 */
Object.assign(P, {
  graph:'<circle cx="5" cy="6" r="2.2"/><circle cx="19" cy="6" r="2.2"/><circle cx="12" cy="18" r="2.2"/><circle cx="12" cy="10" r="1.6"/><path d="M7 7l3.6 2.2M17 7l-3.6 2.2M12 11.6V15.8"/>',
  report:'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h3"/>',
  tree:'<path d="M5 4h6M5 4v16M5 12h6M5 20h6"/><rect x="11" y="2" width="9" height="4" rx="1"/><rect x="11" y="10" width="9" height="4" rx="1"/><rect x="11" y="18" width="9" height="4" rx="1"/>',
  plusS:'<path d="M12 6v12M6 12h12"/>',
  minus:'<path d="M6 12h12"/>',
  focus:'<path d="M4 9V5a1 1 0 0 1 1-1h4M20 9V5a1 1 0 0 0-1-1h-4M4 15v4a1 1 0 0 0 1 1h4M20 15v4a1 1 0 0 1-1 1h-4"/>',
  sigma:'<path d="M18 4H6l6 8-6 8h12"/>',
  hash:'<path d="M5 9h14M5 15h14M10 4 8 20M16 4l-2 16"/>',
  image:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 17-5-5-9 8"/>',
  play:'<path d="M7 4v16l13-8z"/>',
  download:'<path d="M12 3v12M7 10l5 5 5-5"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  scale:'<path d="M12 3v18M5 21h14M3 7h18M6 7l-3 7a3 3 0 0 0 6 0zM18 7l-3 7a3 3 0 0 0 6 0z"/>',
  cap:'<path d="M22 10 12 5 2 10l10 5z"/><path d="M6 12v5c3 2 9 2 12 0v-5"/>',
  chart:'<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
});
const DOMAIN_ICON = { paper:'cap', book:'book', fin:'chart', legal:'scale' };
const NODE_COLOR = {
  '概念':'#4f7cc3','方法':'#2f6f57','数据集':'#8a5a3b','指标':'#c0661a','结论':'#5b55a0','局限':'#c0392b',
  '文档':'#5b55a0','章节':'#7a4fa8','图表':'#2f8a8a','实体':'#4f7cc3',
  '定理':'#7a4fa8','数据结构':'#2f8a8a',
  '机构':'#2f5fb3','业务':'#2f8a8a','风险':'#c0392b',
  '主体':'#2f5fb3','金额':'#c0661a','义务':'#2f6f57','违约':'#c0392b','期限':'#7a4fa8','条款':'#8a5a3b',
};
const STRUCT_ICON = { '章':'book','节':'list','表':'table','图':'image','公式':'sigma','定义':'hash','定理':'hash','算法':'route','例题':'edit','习题':'edit','条款':'scale' };


/* ================= 状态 ================= */
let uid = 10;
const hiddenTasks = (() => {
  try { return new Set(JSON.parse(localStorage.getItem('docagent.hiddenTasks') || '[]')); }
  catch { return new Set(); }
})();
const state = {
  cur:'', mode:'qa', panel:true, tab:'doc', focusMsg:null, focusRef:null, hlRef:null, busy:false, search:'', pgText:false,
  graphSel:null, graphFilter:{}, graphQ:'',
  tasks:(window.TASKS || []).filter(x => !hiddenTasks.has(x.id)).map(x => ({ ...x, docs:(x.doc ? [x.doc] : []), docSel:x.doc || null, audit:[], msgs:[], report:null })),
};
state.cur = state.tasks[0] ? state.tasks[0].id : '';
const PG_DPI = 150;
const docs = () => LANG === 'zh' ? DOCS : DOCS_EN;
const task = () => state.tasks.find(x => x.id === state.cur);
const docKeys = tt => { if (!tt) return []; const ks = (tt.docs && tt.docs.length) ? tt.docs : (tt.doc ? [tt.doc] : []); return ks.filter(k => docs()[k]); };
const docKeyOf = (tt = task()) => { const ks = docKeys(tt); if (!ks.length) return null; return ks.includes(tt.docSel) ? tt.docSel : ks[0]; };
const docOf = (tt = task()) => { const k = docKeyOf(tt); return k ? docs()[k] : null; };
const qaOf = tt => { const d = docOf(tt); return d ? d.qa : []; };
const nm = tt => tt.name[LANG] || tt.name.zh;
const relTime = k => (k in UI.zh && ['now','today','yesterday'].includes(k)) ? t(k) : k;
const hasChinese = value => /\p{Script=Han}/u.test(String(value ?? ''));
const englishText = (value, replacement = '') => esc(LANG === 'en' && hasChinese(value) ? replacement : value);
const parseStrategy = d => LANG === 'en' ? d.parse.strategy.replace('全文覆盖', 'Full text') : d.parse.strategy;
const reportTag = d => LANG === 'en' && hasChinese(d.report.tag) ? t('modeReport') : d.report.tag;
const citeLocation = loc => LANG === 'en' ? (loc || '').replace(/^块(?= )/, 'Block').replace('网络来源', 'Web source') : loc;
const traceLabel = method => ({
  plan:'Plan', tool:'Tool', note:'Result', read_page:'Read source', verify:'Verify', web_search:'Web search'
})[method] || method;
function traceStepName(step){
  return step[5] || (step[0] === 'tool' && step[1].match(/^(?:步骤|Step) \d+ · ([a-z_][\w.-]*)$/i)?.[1]) || step[0];
}
const countToolCalls = steps => steps.filter(s => s[0] !== 'plan' && s[0] !== 'note').length;
let modelName = 'Qwen3.5-35B-A3B';
function renderModel(){
  $('btnModel').title = modelName;
  $('btnModel').innerHTML = `${ic('brain','sm')}<span class="model-name">${esc(modelName)}</span> <em>${LANG === 'zh' ? '本地' : 'local'}</em>${ic('down','xs')}`;
}
const EN_RELATIONS = {
  '包含':'contains', '属于':'part of', '定义':'defines', '定义为':'defined as',
  '记录':'states', '引用':'references', '使用':'uses', '适用于':'applies to',
  '报告':'reports', '解决':'solves', '改进':'improves', '扩展':'extends',
  '基于':'built upon', '依赖':'relies on', '发表':'publishes', '发表于':'published in'
};
const relationLabel = value => LANG === 'en' ? EN_RELATIONS[value] || value : value;
const suggestedQuestions = [
  ['What are the main contributions of this document?', 'Source citations'],
  ['Summarize the most important methods or findings.', 'Methods and findings'],
  ['What are the key results or metrics?', 'Results and tables'],
  ['What limitations or risks does the document identify?', 'Limitations and risks']
];
function suggestions(d){
  return d.qa.map((item, index) => {
    if (LANG !== 'en' || !hasChinese(item.q)) return item;
    const [q, hint] = suggestedQuestions[index] || suggestedQuestions[0];
    return { ...item, q, hint };
  });
}
const specOf = (m, tt = task()) => {
  if (m.spec) return m.spec;
  if (m.src === 'report') return docOf(tt).report.sections[m.sec];
  const q = qaOf(tt).find(x => x.id === m.qid) || {};
  return q.offline ? q[m.variant] : q;
};

/* Generated answers are Markdown. Embedded HTML and remote images stay inert. */
const markdown = window.markdownit({ html:false, breaks:true });
markdown.renderer.rules.image = (tokens, i) => esc(tokens[i].content);
markdown.inline.ruler.before('escape', 'math_source', (input, silent) => {
  const match = /^(?:\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/.exec(input.src.slice(input.pos));
  if (!match) return false;
  if (!silent) input.push('math_source', '', 0).content = match[0];
  input.pos += match[0].length;
  return true;
});
markdown.renderer.rules.math_source = (tokens, i) => esc(tokens[i].content);
markdown.inline.ruler.before('link', 'evidence', (input, silent) => {
  const match = /^\[\[([cw]?\d+)\]\]/.exec(input.src.slice(input.pos));
  if (!match) return false;
  if (!silent) input.push('evidence', '', 0).content = match[1];
  input.pos += match[0].length;
  return true;
});
const refLabel = r => r[0] === 'c' ? t('computed') : r[0] === 'w' ? (LANG === 'en' ? 'W' : '网') + r.slice(1) : r;
markdown.renderer.rules.evidence = (tokens, index, options, env) => {
  const ref = tokens[index].content;
  const key = env.key;
  if (!env.cites?.[ref]) return '';
  const cls = ref[0] === 'c' ? ' calc' : ref[0] === 'w' ? ' web' : '';
  const act = String(state.focusMsg) === String(key) && state.focusRef === ref ? ' act' : '';
  return `<button type="button" class="cite${cls}${act}" data-k="${esc(key)}" data-r="${ref}">${esc(refLabel(ref))}</button>`;
};
function atomize(text){
  return String(text || '').split(/\r?\n/);
}
function renderAtoms(lines, n, key){
  const text = lines.slice(0, n).join('\n');
  return markdown.render(text, { key, cites:specByKey(key)?.cites });
}
function specByKey(key){
  if (String(key)[0] === 'r') return docOf().report.sections[+String(key).slice(1)];
  return specOf(task().msgs[+key], task());
}

/* ================= 左栏 ================= */
function renderSide(){
  const list = state.tasks.filter(x => !state.search || nm(x).toLowerCase().includes(state.search.toLowerCase()));
  $('side').innerHTML = `
    <div class="win"><span class="r"></span><span class="y"></span><span class="g"></span><i class="sp"></i>
      <button title="${t('collapse')}">${ic('panelL','sm')}</button><button>${ic('left','sm')}</button><button>${ic('right','sm')}</button></div>
    <div class="modes"><button class="mode on">${ic('layers','sm')}${t('product')}</button>
      <button class="langbtn" data-act="lang" title="${t('langLabel')}">${LANG === 'zh' ? 'EN' : 'ZH'}</button></div>
    <button class="nav" data-act="new">${ic('edit')}${t('newTask')}</button>
    <button class="nav" data-act="search">${ic('search')}${t('search')}</button>
    <div class="search-box ${state.searchOn ? 'on' : ''}"><input id="sq" placeholder="${t('searchPh')}" value="${esc(state.search)}"></div>
    <div class="sec">${t('tasks')}<button data-act="new" title="${t('newTask')}">${ic('plus','xs')}</button></div>
    <div class="tasks">${list.length ? list.map(x => {
      const d = docOf(x), nk = docKeys(x).length;
      return `<div class="task-row ${x.id === state.cur ? 'on' : ''}"><button class="task" data-task="${x.id}">
        ${ic(d ? DOMAIN_ICON[d.key] : 'chat','sm')}
        <span><b>${esc(nm(x))}</b><small>${d ? domName(d) + (nk > 1 ? ` · ${nk}${LANG === 'zh' ? ' 份' : ' docs'}` : '') + ' · ' : (x.upload ? t('uploaded') + ' · ' : '')}${esc(relTime(x.time))}${x.online ? ' · <span class="netflag">' + t('onlineFlag') + '</span>' : ''}</small></span>
      </button><button type="button" class="task-delete" data-act="delete-task" data-id="${x.id}"
        title="${t('deleteTask')}" aria-label="${esc(t('deleteTask') + ' · ' + nm(x))}">${ic('trash','sm')}</button></div>`; }).join('') : `<div class="empty-side">${t('noTasks')}</div>`}</div>
    <hr>
    <button class="nav" data-act="lib">${ic('book')}${t('library')}</button>
    <button class="nav" data-act="audit">${ic('list')}${t('audit')}</button>
    <button class="nav" data-act="soon">${ic('gear')}${t('settings')}</button>
    <div class="promo"><div class="ic">${ic('shield')}</div><div><b>${t('offlineFirst')}</b><small>${t('offlineSub')}</small></div></div>
    <div class="me"><div class="av">${LANG === 'zh' ? '本' : 'L'}</div><span>${t('user')}</span><button>${ic('moon','sm')}</button><button data-act="soon">${ic('gear','sm')}</button></div>`;
  const sq = $('sq');
  if (sq) sq.oninput = e => { state.search = e.target.value; renderSide(); const n = $('sq'); n.focus(); n.setSelectionRange(n.value.length, n.value.length); };
}

/* ================= 顶部：模式切换 + 领域条 ================= */
const MODE_KEYS = [['qa','modeQA','chat'],['graph','modeGraph','graph'],['report','modeReport','report']];
function renderTop(){
  const tt = task(), d = docOf(tt);
  $('taskTitle').textContent = d ? nm(tt) : '';
  $('modeSeg').innerHTML = MODE_KEYS.map(([k, key, i]) =>
    `<button class="${state.mode === k ? 'on' : ''}" data-mode="${k}" ${!d && k !== 'qa' ? 'disabled style="opacity:.4;cursor:default"' : ''}>${ic(i,'xs')}${t(key)}</button>`).join('');
  $('btnPanel').className = state.panel ? 'on' : '';
  const strip = $('domainStrip');
  if (d) {
    strip.style.display = '';
    strip.innerHTML = `<span class="dtag ${d.domainCls}">${ic(DOMAIN_ICON[d.key],'xs')}${esc(domName(d))}</span>
      <span class="stat"><b>${d.pages}</b>${t('pages')}</span><span class="dot">·</span>
      <span class="stat"><b>${d.parse.elements.toLocaleString()}</b>${t('elements')}</span><span class="dot">·</span>
      <span class="stat"><b>${d.parse.entities}</b>${t('entities')} / <b>${d.parse.relations}</b>${t('relations')}</span>
      <span class="auto" title="${esc(parseStrategy(d))}">${ic('check','xs')}${t('autoDetected')}</span>`;
  } else strip.style.display = 'none';
  renderModel();
  const n = $('btnNet');
  n.className = 'net' + (tt.online ? ' on' : '');
  n.title = t('netTooltip');
  n.innerHTML = `${ic(tt.online ? 'globe' : 'lock','xs')}${tt.online ? t('online') : t('offline')}<span class="sw"></span>`;
  $('composerWrap').style.display = state.mode === 'qa' ? '' : 'none';
  $('input').placeholder = t('askPh');
  const out = tt.audit.length;
  $('foot').innerHTML = `${ic('file','xs')}<span>${d ? esc(d.name) : tt.upload ? esc(tt.upload) : t('noDoc')}</span><span class="sp"></span>
    <button data-act="audit">${ic('shield','xs')}<span class="${out ? 'nz' : 'zero'}">${t('egressCount', { n: out })}</span>${ic('right','xs')}</button>`;
}

/* ================= 中栏：首页 / 解析 ================= */
function heroNew(){
  const all = Object.values(docs());
  const cards = ['paper','book','fin','legal'].map(k => all.find(d => d.domain === k)).filter(Boolean);
  return `<div class="hero">
    <div class="stampcard"><div class="thumb">${ic('file')}</div>
      <div class="meta">${t('stampNo')}<small>${t('stampMeta')}</small></div>
      <div class="seal">${t('sealLocal')}</div></div>
    <h1>${t('heroTitle')}</h1>
    <div class="sub">${t('heroSub')}</div>
    <div class="dropcard">
      <div class="tabs"><span class="on">${t('uploadTab')}</span><span>${t('autoDomain')}</span></div>
      <div class="drop" id="drop">${ic('upload')}
        <div><span class="big">${t('dropTitle')}</span>　${t('dropSub')}</div>
        <div class="chips"><span class="chip">PDF</span><span class="chip">Word</span><span class="chip">Excel</span><span class="chip">PPT</span><span class="chip">${t('chipScans')}</span></div>
      </div>
      <div class="or">${t('orSample')}</div>
      <div class="sugs">${cards.map(d => `
        <button class="sug" data-sample="${d.docKey}"><span style="display:flex;align-items:center;gap:8px;font-weight:500">${ic(DOMAIN_ICON[d.key],'sm')}${esc(domName(d))}<small style="margin:0 0 0 auto;color:var(--faint);font-weight:400">${esc(reportTag(d))}</small></span>
        <small>${esc(parseStrategy(d))}</small></button>`).join('')}</div>
    </div></div>`;
}
const PARSE_STEPS = [['stepDomain','Document classifier'],['stepLayout','PaddleOCR-VL'],['stepTable','pdfplumber · tables'],['stepTree','Docling'],['stepGraph','deterministic · LLM enrich'],['stepIndex','bm25s · Qwen3-Embedding']];
function docPicker(tt){
  const ks = docKeys(tt), cur = docKeyOf(tt);
  if (ks.length < 2) return '';
  return `<div class="dpick">${ks.map(k => `<button class="dchip ${k === cur ? 'on' : ''}" data-docsel="${k}">${ic('file','xs')}${esc(((docs()[k] || {}).short || (docs()[k] || {}).name || k).slice(0, 28))}</button>`).join('')}</div>`;
}
function parseHTML(tt){
  const k = tt.parseStep, d = tt.parsingDoc ? docs()[tt.parsingDoc] : null;
  let sub = t('parsingNow');
  if (tt.upTotal) {
    const mb = n => (n / 1048576).toFixed(1);
    sub = tt.upBytes < tt.upTotal
      ? (LANG === 'zh'
          ? `上传中 ${mb(tt.upBytes)} / ${mb(tt.upTotal)} MB · ${Math.round(tt.upBytes / tt.upTotal * 100)}%`
          : `Uploading ${mb(tt.upBytes)} / ${mb(tt.upTotal)} MB · ${Math.round(tt.upBytes / tt.upTotal * 100)}%`)
      : (LANG === 'zh'
          ? `已上传 ${mb(tt.upTotal)} MB · 服务器解析中${tt.parseT0 ? ` · 已 ${Math.round((Date.now() - tt.parseT0) / 1000)}s` : ''}`
          : `Uploaded ${mb(tt.upTotal)} MB · parsing on server${tt.parseT0 ? ` · ${Math.round((Date.now() - tt.parseT0) / 1000)}s` : ''}`);
  }
  return `<div class="docready"><div class="parse">
    <div class="pf"><span class="sample" style="border:0;padding:0;width:auto"><span class="fi ${d && d.kind === 'DOCX' ? 'w' : ''}">${d ? d.kind : 'FILE'}</span></span>
      <div><b>${esc(tt.parsing)}</b><br><small style="color:var(--muted)">${sub}${d && k >= 1 ? ` · ${t('detectedAs')} <b style="color:var(--accent)">${esc(domName(d))}</b>` : ''}</small></div></div>
    ${PARSE_STEPS.map(([key, lib], i) => `<div class="pstep ${i < k ? 'done' : i === k ? 'on' : ''}">${i < k ? ic('check','sm') : i === k ? '<span class="spin"></span>' : ic('right','sm')}${t(key)}<small>${lib}</small></div>`).join('')}
    <div class="bar"><i style="width:${tt.upTotal ? 6 + Math.round(tt.upBytes / tt.upTotal * 12) : k / PARSE_STEPS.length * 100}%"></i></div></div></div>`;
}

/* ================= 中栏：问答 ================= */
function qaHome(tt){
  const d = docOf(tt);
  return `<div class="docready" style="padding-top:5vh">
    <div class="stampcard"><div class="thumb">${ic(DOMAIN_ICON[d.key])}</div>
      <div class="meta">${d.kind}<small>${d.pages} ${t('pages')}<br>${t('indexed')}</small></div>
      <div class="seal">${t('docParsedSeal')}</div></div>
    <h2>${esc(d.name)}</h2>
    <p>${t('readySub', { domain: esc(domName(d)), strategy: esc(parseStrategy(d)) })}</p>
    <div class="sugs">${suggestions(d).map(q => `<button class="sug" data-q="${esc(q.q)}">${esc(q.q)}<small>${esc(q.hint)}</small></button>`).join('')}</div>
  </div>`;
}
function msgHTML(m, i){
  if (m.role === 'user') return `<div class="u"><div>${esc(m.text)}</div></div>`;
  if (m.role === 'sys') return `<div class="sys">${m.render()}</div>`;
  if (m.queued) return `<div class="a" id="m${i}"><div class="queued"><span class="spin"></span>${LANG === 'zh' ? '排队中' : 'Queued'}${m.qpos ? ` · ${LANG === 'zh' ? '第 ' + m.qpos + ' 位' : '#' + m.qpos}` : ''}<small>${LANG === 'zh' ? '前面的问题完成后自动开始；你可以继续提问或切换其他任务' : 'starts automatically after the current question; you can keep asking or switch tasks'}</small></div></div>`;
  const spec = specOf(m) || { text:'', cites:{}, trace:[], secs:'' };
  const atoms = atomize(spec.text || '');
  const steps = spec.trace.length;
  const calls = countToolCalls(spec.trace);
  const callLabel = LANG === 'en' && calls === 1 ? '1 tool call' : t('calledTools', { n:calls });
  const running = !m.done && m.stepsDone < steps;
  const line = running
    ? `<button class="toolline" data-trace="${i}"><span class="spin"></span><span class="live">${t('starting', { tool: esc(traceStepName(spec.trace[m.stepsDone])) })}</span> · ${m.stepsDone}/${steps}</button>`
    : `<button class="toolline" data-trace="${i}">${ic('route','xs')}${callLabel} · ${spec.trace.some(s => s[4]) ? `<span style="color:var(--web)">${t('oneOutbound')}</span>` : t('allLocal')} · ${spec.secs}${ic('right','xs')}</button>`;
  const body = m.shown > 0 ? renderAtoms(atoms, m.shown, i) + (m.done ? '' : '<span class="caret"></span>') : '';
  const nf = spec.notFound && m.shown > 0 ? ' notfound' : '';
  const nCite = Object.keys(spec.cites).filter(k => !isNaN(k)).length;
  return `<div class="a" id="m${i}">${line}
    <div class="body${nf}">${body}</div>
    ${m.done && spec.askNet && !task().online ? `<button class="inline-btn" data-act="netretry" data-m="${i}">${ic('globe','sm')}${t('enableNetRetry')}</button>` : ''}
    ${m.done ? `<div class="acts"><button data-act="copy" data-m="${i}" title="${t('copy')}">${ic('copy','sm')}</button><button data-act="regen" data-m="${i}" title="${t('regenerate')}">${ic('refresh','sm')}</button>
      <span class="meta">${t('citationsMeta', { n:nCite, model:spec.captionIndex ? t('captionIndex') : 'Qwen3.5-35B-A3B' })}</span></div>` : ''}
  </div>`;
}

/* ================= 中栏：解析 · 图谱 ================= */
let G = null;
function graphHTML(tt){
  const d = docOf(tt), g = d.graph;
  const types = [...new Set(g.nodes.map(n => n.type))];
  const nExt = g.nodes.filter(n => !n.inf).length;
  return `<div class="gv">${docPicker(tt)}
    <div class="gv-bar"><span class="lbl">${t('entityTypes')}</span>
      ${types.map(ty => `<button class="fchip ${state.graphFilter[ty] === false ? 'off' : 'on'}" data-gf="${ty}"><i style="background:${NODE_COLOR[ty] || '#888'}"></i>${esc(typeName(ty))} ${g.nodes.filter(n => n.type === ty).length}</button>`).join('')}
      <span style="flex:1"></span>
      <label class="gv-search">${ic('search','xs')}<input id="gq" placeholder="${t('findEntity')}" value="${esc(state.graphQ)}"></label>
    </div>
    <div class="gv-canvas" id="gcanvas"><svg id="gsvg"></svg>
      <div class="gv-legend"><span><i style="background:#9c9382"></i>${t('legendExt')}</span><span><span class="dash"></span>${t('legendInf')}</span><span>${t('legendClick')}</span></div>
      <div class="gv-zoom"><button data-gz="in" title="${t('zoomIn')}">${ic('plusS','xs')}</button><button data-gz="out" title="${t('zoomOut')}">${ic('minus','xs')}</button><button data-gz="fit" title="${t('zoomFit')}">${ic('focus','xs')}</button></div>
    </div>
    <div class="gv-stats">
      <div><b>${g.nodes.length}</b><small>${t('statEntities')}</small></div>
      <div><b>${g.edges.length}</b><small>${t('statRelations')}</small></div>
      <div><b>${nExt}</b><small>${t('statExtract')}</small></div>
      <div><b style="color:#5b55a0">${g.nodes.length - nExt}</b><small>${t('statInferred')}</small></div>
    </div></div>`;
}
function layoutGraph(g, W, H){
  const N = g.nodes.map((n, i) => ({ ...n, x: W/2 + Math.cos(i / g.nodes.length * 2 * Math.PI) * W * .3, y: H/2 + Math.sin(i / g.nodes.length * 2 * Math.PI) * H * .3, vx:0, vy:0 }));
  const idx = Object.fromEntries(N.map((n, i) => [n.id, i]));
  const E = g.edges.map(e => ({ ...e, a: idx[e.s], b: idx[e.t] }));
  for (let it = 0; it < 320; it++) {
    const k = 1 - it / 320;
    for (let i = 0; i < N.length; i++) for (let j = i + 1; j < N.length; j++) {
      let dx = N[j].x - N[i].x, dy = N[j].y - N[i].y, d2 = dx*dx + dy*dy + .01, f = 5200 / d2;
      const dd = Math.sqrt(d2); dx /= dd; dy /= dd;
      N[i].vx -= dx*f; N[i].vy -= dy*f; N[j].vx += dx*f; N[j].vy += dy*f;
    }
    for (const e of E) {
      const A = N[e.a], B = N[e.b]; let dx = B.x - A.x, dy = B.y - A.y; const dd = Math.sqrt(dx*dx + dy*dy) + .01;
      const f = (dd - 125) * .045; dx /= dd; dy /= dd;
      A.vx += dx*f; A.vy += dy*f; B.vx -= dx*f; B.vy -= dy*f;
    }
    for (const n of N) {
      n.vx += (W/2 - n.x) * .006; n.vy += (H/2 - n.y) * .006;
      n.x += Math.max(-18, Math.min(18, n.vx)) * k; n.y += Math.max(-18, Math.min(18, n.vy)) * k;
      n.vx *= .5; n.vy *= .5;
      n.x = Math.max(60, Math.min(W - 60, n.x)); n.y = Math.max(40, Math.min(H - 50, n.y));
    }
  }
  return { N, E, idx };
}
function drawGraph(){
  const svg = $('gsvg'); if (!svg) return;
  const d = docOf(), box = $('gcanvas').getBoundingClientRect();
  const W = box.width, H = box.height;
  if (!G || G.doc !== d.docKey || G.lang !== LANG) G = { doc: d.docKey, lang: LANG, ...layoutGraph(d.graph, W, H), tx:0, ty:0, s:1, W, H };
  const sel = state.graphSel, q = state.graphQ.trim();
  const nb = new Set(); if (sel) { nb.add(sel); G.E.forEach(e => { if (G.N[e.a].id === sel) nb.add(G.N[e.b].id); if (G.N[e.b].id === sel) nb.add(G.N[e.a].id); }); }
  const visible = n => state.graphFilter[n.type] !== false;
  const dimN = n => (sel && !nb.has(n.id)) || (q && !n.label.toLowerCase().includes(q.toLowerCase()));
  let h = `<g transform="translate(${G.tx},${G.ty}) scale(${G.s})">`;
  for (const e of G.E) {
    const A = G.N[e.a], B = G.N[e.b]; if (!visible(A) || !visible(B)) continue;
    const hi = sel && (A.id === sel || B.id === sel), dim = sel && !hi;
    h += `<line class="edge ${hi ? 'hi' : ''} ${dim ? 'dim' : ''}" x1="${A.x}" y1="${A.y}" x2="${B.x}" y2="${B.y}" ${A.inf || B.inf ? 'stroke-dasharray="4 3"' : ''}/>`;
    if (!dim) h += `<text class="edge-label" x="${(A.x + B.x)/2}" y="${(A.y + B.y)/2 - 3}">${esc(relationLabel(e.rel))}</text>`;
  }
  for (const n of G.N) {
    if (!visible(n)) continue;
    const c = NODE_COLOR[n.type] || '#888', r = 9 + Math.min(6, (n.occ || []).length * 2);
    h += `<g class="gnode ${sel === n.id ? 'sel' : ''} ${dimN(n) ? 'dim' : ''}" data-node="${n.id}" transform="translate(${n.x},${n.y})">
      <circle r="${r}" fill="${n.inf ? '#fffdf8' : c + '22'}" stroke="${c}" ${n.inf ? 'stroke-dasharray="3 2.5"' : ''}/>
      <circle r="3.2" fill="${c}"/>
      <text y="${r + 14}">${esc(n.label)}</text></g>`;
  }
  svg.innerHTML = h + '</g>';
}
function bindGraph(){
  const svg = $('gsvg'); if (!svg) return;
  let drag = null, moved = false;
  svg.onmousedown = e => {
    const nd = e.target.closest('.gnode');
    drag = nd ? { node: G.N[G.idx[nd.dataset.node]], x: e.clientX, y: e.clientY } : { pan: true, x: e.clientX, y: e.clientY, tx: G.tx, ty: G.ty };
    moved = false; svg.classList.add('drag');
  };
  window.onmousemove = e => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
    if (drag.pan) { G.tx = drag.tx + dx; G.ty = drag.ty + dy; }
    else { drag.node.x += dx / G.s; drag.node.y += dy / G.s; drag.x = e.clientX; drag.y = e.clientY; }
    drawGraph();
  };
  window.onmouseup = e => {
    if (!drag) return;
    svg.classList.remove('drag');
    if (!moved) {
      if (drag.node) selectNode(drag.node.id);
      else if (state.graphSel) { state.graphSel = null; state.hlRef = null; drawGraph(); renderPanel(); }
    }
    drag = null;
  };
  svg.onwheel = e => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.1 : 1/1.1); };
  const gq = $('gq'); if (gq) gq.oninput = e => { state.graphQ = e.target.value; drawGraph(); };
}
function zoom(f){
  const cx = G.W/2, cy = G.H/2, s2 = Math.max(.4, Math.min(2.5, G.s * f));
  G.tx = cx - (cx - G.tx) * s2 / G.s; G.ty = cy - (cy - G.ty) * s2 / G.s; G.s = s2; drawGraph();
}
function selectNode(id){
  state.graphSel = id; state.panel = true; state.tab = 'ent';
  const n = docOf().graph.nodes.find(x => x.id === id);
  if (n && n.occ && n.occ[0]) state.hlRef = { t: n.occ[0].t, label: '●', page: n.occ[0].page };
  drawGraph(); renderPanel();
}

/* ================= 中栏：报告 ================= */
const COV_LABEL = { ok:'covOk', part:'covPart', gen:'covGen', miss:'covMiss' };
const COV_CLS = { ok:'ok', part:'part', gen:'gen', miss:'miss' };
function reportHTML(tt){
  const d = docOf(tt), R = d.report, st = tt.report;
  const head = `<div class="rp-head">
    <div class="rt">${ic('report','sm')}<b>${esc(R.title)}</b><span class="tag">${esc(reportTag(d))}</span></div>
    <p>${esc(LANG === 'en' ? t('reportDesc') : R.desc)}</p>
    <div class="rp-acts">
      ${!st ? `<button class="btn-sm pri" data-act="rp-outline">${ic('list','xs')} ${t('genOutline')}</button>` :
        st.phase === 'outline' ? `<button class="btn-sm pri" data-act="rp-write">${ic('play','xs')} ${t('writeOutline')}</button><button class="btn-sm" data-act="rp-reset">${t('regenOutline')}</button>` :
        st.phase === 'queued' ? `<button class="btn-sm pri" disabled><span class="spin" style="display:inline-block;vertical-align:-2px;border-color:#fff6;border-top-color:#fff"></span> ${LANG === 'zh' ? '排队中…' : 'Queued…'}</button>` :
        st.phase === 'writing' ? `<button class="btn-sm pri" disabled><span class="spin" style="display:inline-block;vertical-align:-2px;border-color:#fff6;border-top-color:#fff"></span> ${t('writing', { i: st.cur + 1, n: R.sections.length })}</button>` :
        `<button class="btn-sm pri" data-act="rp-export">${ic('download','xs')} ${t('exportMd')}</button><button class="btn-sm" data-act="rp-copy">${ic('copy','xs')} ${t('copy')}</button><button class="btn-sm" data-act="rp-reset">${t('regenReport')}</button>`}
      <span class="hint">${st && st.phase !== 'outline' ? t('reportHintCite') : t('reportHintOutline')}</span>
    </div></div>`;
  if (!st) return `<div class="rp">${head}
    <div class="rsec"><div class="empty">${ic('report','sm')} ${t('reportEmpty')}</div></div></div>`;
  if (st.phase === 'outline') return `<div class="rp">${head}
    <div class="outline">${R.outline.map((o, i) => `<div class="orow"><span class="num">${i + 1}</span><b>${esc(o)}</b><span class="oedit">${ic('edit','xs')}</span></div>`).join('')}</div></div>`;
  if (st.phase === 'queued') return `<div class="rp">${head}
    <div class="rsec"><div class="empty">${ic('report','sm')} ${LANG === 'zh' ? '报告已排队，前面的问题完成后自动开始；期间可以继续提问或切换任务。' : 'Report queued; it starts automatically. You can keep working meanwhile.'}</div></div></div>`;
  return `<div class="rp">${head}
    ${R.sections.map((s, i) => {
      if (i > st.cur) return `<div class="rsec" style="opacity:.5"><h4><span class="num">${i + 1}</span>${esc(s.title)}</h4><div class="empty">${t('waiting')}</div></div>`;
      const shown = i < st.cur || st.phase === 'done' ? 1e9 : st.shown;
      const done = shown >= 1e9 || shown >= atomize(s.body).length;
      return `<div class="rsec" id="rs${i}"><h4><span class="num">${i + 1}</span>${esc(s.title)}${done ? `<span class="covbadge ${COV_CLS[s.cov]}">${t(COV_LABEL[s.cov])}</span>` : ''}</h4>
        <div class="body">${renderAtoms(atomize(s.body), shown, 'r' + i)}${done ? '' : '<span class="caret"></span>'}</div>
        ${done ? `<div class="note">${ic(s.cov === 'ok' ? 'check' : 'alert','xs')}<span>${englishText(s.note, t('reportEvidence')).replace(/\*\*(.+?)\*\*/g,'<b>$1</b>')}</span></div>` : ''}</div>`;
    }).join('')}</div>`;
}

/* ================= 中栏总控 ================= */
function renderContent(){
  const tt = task();
  const has = docKeys(tt).length > 0;
  let h;
  if (tt.parsing) h = parseHTML(tt);
  else if (!has) h = tt.msgs.length ? `<div class="msgs">${tt.msgs.map(msgHTML).join('')}</div>` : heroNew();
  else if (state.mode === 'graph') h = graphHTML(tt);
  else if (state.mode === 'report') h = reportHTML(tt);
  else h = tt.msgs.length ? `<div class="msgs">${tt.msgs.map(msgHTML).join('')}</div>` : qaHome(tt);
  const col = $('content');
  col.innerHTML = h;
  col.style.height = state.mode === 'graph' && has && !tt.parsing ? '100%' : '';
  col.style.paddingBottom = state.mode === 'graph' && has && !tt.parsing ? '16px' : '';
  bindDrop();
  mathify(col);
  if (state.mode === 'graph' && has && !tt.parsing) { requestAnimationFrame(() => { drawGraph(); bindGraph(); }); }
}
function updateMsg(i){ const el = $('m' + i); if (!el) return renderContent(); el.outerHTML = msgHTML(task().msgs[i], i); }

/* ================= 右栏 ================= */
function lastAI(tt = task()){ for (let i = tt.msgs.length - 1; i >= 0; i--) if (tt.msgs[i].role === 'ai') return i; return null; }
function panelTabs(){
  if (state.mode === 'graph') return [['doc','tabDoc','eye'],['ent','tabEnt','graph'],['tree','tabTree','tree']];
  if (state.mode === 'report') return [['doc','tabDoc','eye'],['cov','tabCov','check'],['tree','tabTree','tree']];
  return [['doc','tabDoc','eye'],['ev','tabEv','check'],['tr','tabTrace','route'],['tree','tabTree','tree']];
}
let pdfPageObserver;
function loadPdfPage(image){
  if (image.dataset.src) {
    image.src = image.dataset.src;
    delete image.dataset.src;
  }
}
function renderPanel(){
  pdfPageObserver?.disconnect();
  $('panel').className = 'panel' + (state.panel ? '' : ' off');
  $('panelDivider').hidden = !state.panel;
  if (!state.panel) return;
  const tt = task(), d = docOf(tt);
  const tabs = panelTabs();
  if (!tabs.some(x => x[0] === state.tab)) state.tab = 'doc';
  let mi = null, spec = null, m = null;
  if (state.mode === 'qa') { mi = state.focusMsg ?? lastAI(); m = mi != null ? tt.msgs[mi] : null; spec = m && m.role === 'ai' ? specOf(m) : null; }
  const nEv = spec && m.done ? Object.keys(spec.cites).length : 0;
  const nTr = spec ? countToolCalls(spec.trace.slice(0, m.stepsDone)) : 0;
  $('seg').innerHTML = tabs.map(([k, key, icn]) =>
    `<button class="${state.tab === k ? 'on' : ''}" data-tab="${k}">${ic(icn,'xs')}${t(key)}${k === 'ev' && nEv ? `<span class="n">${nEv}</span>` : ''}${k === 'tr' && nTr ? `<span class="n">${nTr}</span>` : ''}</button>`).join('');
  const pb = $('pbody');
  if (!d) { pb.innerHTML = `<div class="pempty">${ic('file')}<br>${tt.upload ? t('uploadNoPreview') : t('addDocFirst')}</div>`; return; }

  if (state.tab === 'doc') {
    const ks = docKeys(tt), cur = docKeyOf(tt);
    const picker = ks.length > 1 ? `<div class="dpick">${ks.map(k => `<button class="dchip ${k === cur ? 'on' : ''}" data-docsel="${k}">${ic('file','xs')}${esc(((docs()[k] || {}).short || (docs()[k] || {}).name || k).slice(0, 28))}</button>`).join('')}</div>` : '';
    const sheets = d.sheets || null;
    const textMode = !!state.pgText;
    const bodyHTML = sheets
      ? sheets.map(s => `<div class="pg" data-p="${s.p}"><div class="ph">${t('pageN', { n: s.p })} <span class="pgb">PDF</span></div>
          <div class="pgwrap"${textMode ? ' hidden' : ''}><img class="pgimg" width="210" height="297" fetchpriority="low" alt="" data-src="/api/page?v=${encodeURIComponent(cur)}&amp;p=${s.p}&amp;dpi=${PG_DPI}" onerror="pgFallback(this)"><div class="hllayer"></div></div>
          <div class="pgtxt"${textMode ? '' : ' hidden'}>${s.html}</div></div>`).join('')
      : d.html;
    pb.innerHTML = `<div class="dtool"><div class="dname">${ic('file','sm')}<span>${esc(d.name)}</span><small>${d.pages} ${t('pages')}${ks.length > 1 ? ` · ${ks.length} ${LANG === 'zh' ? '份文档' : 'documents'}` : ''}</small>
        <button class="dchip" data-pgtext="1" title="${LANG === 'zh' ? '在 PDF 原页与解析文本之间切换' : 'Toggle PDF / parsed text'}">${textMode ? 'PDF' : (LANG === 'zh' ? '文本' : 'Text')}</button></div>
      ${picker}
      <div class="toc">${d.toc.map(([n, p]) => `<button data-page="${p}">p${p} ${esc(n)}</button>`).join('')}</div></div>
      <div class="pages pgpdf" id="pages">${bodyHTML}</div>`;
    if (!textMode && sheets) {
      pdfPageObserver = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          loadPdfPage(entry.target);
          pdfPageObserver.unobserve(entry.target);
        }
      }, { root: pb });
      pb.querySelectorAll('.pgimg').forEach(image => pdfPageObserver.observe(image));
    }
    if (state.hlRef) applyHL();
    mathify(pb);
    return;
  }
  if (state.tab === 'tree') {
    pb.innerHTML = `<div class="stree">${docPicker(tt)}<div class="grp">${t('treeHead', { n: d.struct.length })}</div>
      ${d.struct.map(s => `<div class="snode ${s.conf < 90 ? 'low' : ''}" data-page="${s.page}" style="padding-left:${8 + s.lvl * 18}px">
        <span class="si">${ic(STRUCT_ICON[s.type] || 'list','xs')}</span><span class="nm">${esc(LANG === 'en' ? s.name.replace(/^表格(?= @p)/, 'Table') : s.name)}</span>
        ${s.lvl === 0 ? '' : `<span class="badge-t">${esc(typeName(s.type))}</span>`}
        <span class="cf" title="${t('confTip', { n: s.conf })}"><i style="width:${s.conf}%"></i></span>
        <span class="pnum">p${s.page}</span></div>`).join('')}
      <div class="grp" style="margin-top:18px">${t('treeNote')}</div></div>`;
    return;
  }
  if (state.tab === 'ent') {
    const n = d.graph.nodes.find(x => x.id === state.graphSel);
    if (!n) { pb.innerHTML = `<div class="pempty">${ic('graph')}<br>${t('graphPick')}<br>${t('graphPickSub')}</div>`; return; }
    const rel = d.graph.edges.filter(e => e.s === n.id || e.t === n.id).map(e => {
      const o = d.graph.nodes.find(x => x.id === (e.s === n.id ? e.t : e.s));
      return `<button class="fchip on" data-node="${o.id}" style="margin:0 6px 6px 0"><i style="background:${NODE_COLOR[o.type] || '#888'}"></i>${e.s === n.id ? '' : '← '}${esc(relationLabel(e.rel))} ${e.s === n.id ? '→ ' : ''}${esc(o.label)}</button>`; }).join('');
    pb.innerHTML = `<div class="ent-head"><div class="row1"><span style="width:10px;height:10px;border-radius:50%;background:${NODE_COLOR[n.type] || '#888'}"></span>
        <span class="nm">${esc(n.label)}</span><span class="ty">${esc(typeName(n.type))}</span>
        <span class="src ${n.inf ? 'inf' : 'ext'}">${n.inf ? t('infBadge') : t('extBadge')}</span></div>
      <div class="desc">${esc(n.desc)}</div></div>
      <div class="occ"><div class="oh">${t('mentions', { n: n.occ.length })}</div>
      ${n.occ.map((o, i) => `<div class="oi" data-occ="${i}"><div class="m">${ic('file','xs')}${t('pageN', { n: o.page })}<span style="margin-left:auto;color:var(--accent);font-size:12px">${t('locate')} ›</span></div>
        <div class="q">${n.inf ? esc(o.quote) : '“<em>' + esc(o.quote) + '</em>”'}</div></div>`).join('')}
      <div class="oh" style="margin-top:16px">${t('related')}</div><div>${rel || `<span style="color:var(--faint);font-size:12.5px">${t('none')}</span>`}</div></div>`;
    return;
  }
  if (state.tab === 'cov') {
    const R = d.report, st = tt.report;
    if (!st || st.phase === 'outline') { pb.innerHTML = `<div class="pempty">${ic('check')}<br>${t('covHint')}</div>`; return; }
    if (st.phase === 'queued') { pb.innerHTML = `<div class="pempty">${ic('check')}<br>${LANG === 'zh' ? '报告排队中，开始后这里会逐节显示覆盖情况' : 'Report queued; coverage appears once writing starts'}</div>`; return; }
    const done = R.sections.slice(0, st.phase === 'done' ? R.sections.length : st.cur);
    const cnt = k => done.filter(s => s.cov === k).length, tot = Math.max(1, R.sections.length);
    const COL = { ok:'#2f6f57', part:'#d9a441', gen:'#7f79c0', miss:'#c0392b' };
    pb.innerHTML = `<div class="cov"><div class="ch"><span>${t('coverage', { a: done.length, b: R.sections.length })}</span><span>${t('citeCount', { n: done.reduce((a, s) => a + Object.keys(s.cites).filter(k => !isNaN(k)).length, 0) })}</span></div>
      <div class="bar">${['ok','part','gen','miss'].map(k => `<i style="width:${cnt(k) / tot * 100}%;background:${COL[k]}"></i>`).join('')}</div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin:-4px 0 14px">${['ok','part','gen','miss'].map(k => `<span style="display:inline-flex;align-items:center;gap:5px"><i style="width:8px;height:8px;border-radius:2px;background:${COL[k]};display:inline-block"></i>${t(COV_LABEL[k])} ${cnt(k)}</span>`).join('')}</div>
      ${R.sections.map((s, i) => { const ok = i < done.length; return `<div class="crow" ${ok ? `data-rs="${i}" style="cursor:pointer"` : 'style="opacity:.5"'}>
        <div class="t"><span class="n">${i + 1}</span>${esc(s.title)}<span class="covbadge ${ok ? COV_CLS[s.cov] : ''}" style="margin-left:auto;font-size:11px;padding:2px 7px;border-radius:5px">${ok ? t(COV_LABEL[s.cov]) : t('notWritten')}</span></div>
        ${ok ? `<div class="s">${englishText(s.note, t('reportEvidence')).replace(/\*\*(.+?)\*\*/g,'$1')}</div>` : ''}</div>`; }).join('')}</div>`;
    return;
  }
  if (state.tab === 'ev') {
    if (!spec || !m.done) { pb.innerHTML = `<div class="pempty">${ic('check')}<br>${t('evEmpty')}</div>`; return; }
    const ks = Object.keys(spec.cites);
    if (!ks.length) { pb.innerHTML = `<div class="ev"><div class="card"><div class="ctop">${ic('alert','sm')}<span class="loc">${t('evNone')}</span><span class="badge warn">${t('refusedBadge')}</span></div><div class="quote" style="font-family:inherit">${t('evNoneText')}</div></div></div>`; return; }
    pb.innerHTML = `<div class="ev"><div class="evhead"><span>${t('evHead', { n: ks.length })}</span><span>${t('evHint')}</span></div>${ks.map(k => evCard(k, spec.cites[k], mi)).join('')}</div>`;
    return;
  }
  if (!spec) { pb.innerHTML = `<div class="pempty">${ic('route')}<br>${t('traceEmpty')}</div>`; return; }
  const steps = spec.trace.slice(0, Math.min(m.stepsDone + (m.done ? 0 : 1), spec.trace.length));
  const completed = spec.trace.slice(0, m.stepsDone);
  const web = completed.filter(s => s[4]).length;
  const ms = completed.filter(s => s[0] !== 'plan' && s[0] !== 'note').reduce((a, s) => a + s[3], 0);
  pb.innerHTML = `<div class="tr"><div class="trsum"><div><b>${countToolCalls(completed)}</b><small>${t('toolCalls')}</small></div><div><b>${ms} ms</b><small>${t('toolTime')}</small></div><div class="${web ? 'w' : 'z'}"><b>${web}</b><small>${t('outbound')}</small></div></div>
    ${steps.map((s, k) => { const run = k >= m.stepsDone;
      return `<div class="step ${s[4] ? 'web' : ''} ${run ? 'run' : ''}"><div class="sdot">${run ? '<span class="spin"></span>' : ic(s[4] ? 'globe' : toolIcon(s[0]),'xs')}</div>
      <div class="sbody"><div class="sname"><code>${esc(traceStepName(s))}</code><span class="lib">${englishText(s[1], traceLabel(s[0]))}</span><span class="ms">${run ? '…' : s[3] + 'ms'}</span></div>
      <div class="sdetail">${englishText(s[2]).replace(/\n/g,'<br>')}</div></div></div>`; }).join('')}</div>`;
}
const toolIcon = n => ({search:'search',read_page:'file',extract_table:'table',calculate:'calc',verify:'shield',get_outline:'list',note:'book',route:'route',formula_check:'sigma',compare:'layers'}[n] || 'check');
function evCard(k, c, mi){
  const f = state.focusRef === k && String(state.focusMsg) === String(mi) ? ' focus' : '';
  if (c.calc) return `<div class="card${f}" id="ev-${k}"><div class="ctop">${ic('calc','sm')}<span class="loc">${t('computed')}</span><span class="badge ok">${ic('check','xs')}numexpr</span></div>
    <div class="formula">${esc(c.calc)} = ${esc(c.res)}</div><div class="cfoot">${t('inputs', { x: esc(c.from) })}</div></div>`;
  if (c.web) return `<div class="card webc${f}" id="ev-${k}"><div class="ctop">${ic('globe','sm')}<span class="loc">${t('webSource', { x: refLabel(k) })}</span><span class="badge warn">${ic('alert','xs')}${t('cannotVerify')}</span></div>
    <div class="quote">${esc(c.quote)}</div><div class="cfoot">${esc(c.title)}<button data-act="toastweb" data-url="${esc(c.url || '')}">${ic('ext','xs')}${t('open')}</button></div></div>`;
  const miss = c.score === 0;
  return `<div class="card${f}" id="ev-${k}" data-k="${mi}" data-r="${k}" style="cursor:pointer"><div class="ctop"><span class="cite">${k}</span><span class="loc">${t('pageN', { n: c.page })} · ${esc(citeLocation(c.loc))}</span>
    <span class="badge ${miss ? 'warn' : c.score >= 98 ? 'ok' : 'warn'}">${ic(miss ? 'alert' : 'check','xs')}${miss ? t('missingItem') : t('verified', { n: c.score })}</span></div>
    <div class="quote">${esc(c.quote)}</div><div class="cfoot">bbox [${c.bbox.join(', ')}]<button>${t('locate')}${ic('right','xs')}</button></div></div>`;
}

/* ================= 原文高亮 ================= */
function pgFallback(img){
  const pg = img.closest('.pg'); if (!pg) return;
  const wrap = pg.querySelector('.pgwrap'); if (wrap) wrap.hidden = true;
  const txt = pg.querySelector('.pgtxt');
  if (txt) { txt.hidden = false; mathify(txt); }
}
function mathify(root){
  if (!root || !window.renderMathInElement) return;
  try {
    window.renderMathInElement(root, {
      delimiters:[{left:'$$', right:'$$', display:true},
                  {left:'$', right:'$', display:false},
                  {left:'\\[', right:'\\]', display:true},
                  {left:'\\(', right:'\\)', display:false}],
      throwOnError:false, errorCallback:()=>{},
    });
  } catch (e) {}
}
function scrollWithin(pane, target, align = 'center'){
  if (!target || !pane.contains(target) || target.offsetParent === null) return;
  const bounds = pane.getBoundingClientRect(), rect = target.getBoundingClientRect();
  const stickyHeight = pane.firstElementChild?.classList.contains('dtool') ? pane.firstElementChild.offsetHeight : 0;
  const top = bounds.top + stickyHeight;
  if (align === 'nearest' && rect.top >= top && rect.bottom <= bounds.bottom) return;
  const centerOffset = align === 'center' ? Math.max(0, (bounds.bottom - top - rect.height) / 2) : 8;
  const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  pane.scrollTo({ top:pane.scrollTop + rect.top - top - centerOffset, behavior });
}
function applyHL(){
  document.querySelectorAll('.blk.hl').forEach(e => e.classList.remove('hl','flash'));
  document.querySelectorAll('.hl-tag,.hlbox').forEach(e => e.remove());
  const r = state.hlRef; if (!r) return;
  const el = document.getElementById(r.t);
  if (el && el.offsetParent !== null) {
    el.classList.add('hl','flash');
    const tag = document.createElement('span'); tag.className = 'hl-tag'; tag.textContent = r.label;
    (el.tagName === 'TR' ? el.firstElementChild : el).appendChild(tag);
    requestAnimationFrame(() => scrollWithin($('pbody'), el));
    return;
  }
  if (!r.page) return;
  const pg = document.querySelector(`.pg[data-p="${r.page}"]`);
  if (!pg) return;
  const layer = pg.querySelector('.hllayer'), img = pg.querySelector('.pgimg');
  const bb = r.bbox || [];
  if (!layer || !img || bb.length < 4) { scrollWithin($('pbody'), pg, 'start'); return; }
  const draw = () => {
    if (state.hlRef !== r || !img.isConnected) return;
    const W = img.naturalWidth || 1, H = img.naturalHeight || 1;
    const [x0, y0, x1, y1] = bb.map(Number);
    if (![x0, y0, x1, y1].every(Number.isFinite)) return;
    // bbox 在后端是 200dpi 像素坐标；右边原图按 PG_DPI 渲染，换算回同一空间
    const BW = W * 200 / PG_DPI, BH = H * 200 / PG_DPI;
    const left = Math.max(0, Math.min(BW, Math.min(x0, x1))) / BW * 100;
    const top  = Math.max(0, Math.min(BH, Math.min(y0, y1))) / BH * 100;
    const w = Math.max(1.2, Math.abs(Math.min(BW, Math.max(x0, x1)) - Math.max(0, Math.min(x0, x1))) / BW * 100);
    const h = Math.max(0.7, Math.abs(Math.min(BH, Math.max(y0, y1)) - Math.max(0, Math.min(y0, y1))) / BH * 100);
    const box = document.createElement('div');
    box.className = 'hlbox flash';
    box.style.cssText = `left:${left}%;top:${top}%;width:${w}%;height:${h}%;`;
    layer.appendChild(box);
    scrollWithin($('pbody'), box);
  };
  if (img.complete && img.naturalWidth) draw();
  else {
    img.addEventListener('load', draw, { once:true });
    scrollWithin($('pbody'), pg, 'start');
    loadPdfPage(img);
  }
}
function openCite(key, ref){
  const spec = specByKey(key), c = spec && spec.cites[ref];
  if (!c) return;
  const tt = task();
  state.focusMsg = key; state.focusRef = ref; state.panel = true;
  if (c.page) {
    const vid = (c.t || '').split('-b')[0];
    if (vid && docs()[vid]) {
      if (!tt.docs.includes(vid)) tt.docs.push(vid);
      tt.docSel = vid; if (!tt.doc) tt.doc = vid;
    }
    state.tab = 'doc'; state.hlRef = { t:c.t, label:ref, page:c.page, bbox:c.bbox || [] };
  }
  else if (state.mode === 'qa') state.tab = 'ev';
  else { toast(c.calc ? `${c.calc} = ${c.res}` : t('webSource', { x: refLabel(ref) })); return; }
  if (state.mode === 'qa') renderAll();
  else {
    renderPanel();
    document.querySelectorAll('.cite.act').forEach(x => x.classList.remove('act'));
    document.querySelectorAll(`.cite[data-k="${key}"][data-r="${ref}"]`).forEach(x => x.classList.add('act'));
  }
  if (!c.page) scrollWithin($('pbody'), $('ev-' + ref));
}

/* ================= 问答流程（全局排队，前端不锁） ================= */
const api = (path, body) => fetch(path, body === undefined ? { priority:'high' } : { priority:'high', method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) }).then(r => r.json());
let runBusy = false;
const Q = [];
function refreshQueued(){
  Q.forEach((it, i) => { if (it.m) it.m.qpos = i + 1; });
  if (task() && state.mode === 'qa') renderContent();
}
function enqueue(item){ Q.push(item); refreshQueued(); renderSide(); pump(); }
function pump(){
  if (runBusy) return;
  const it = Q.shift();
  if (!it) { refreshQueued(); setSend(); return; }
  runBusy = true; refreshQueued();
  const done = () => { runBusy = false; refreshQueued(); pump(); setSend(); };
  (it.kind === 'report' ? reportRun(it.tt) : answerRun(it))
    .then(done).catch(e => { console.error(e); done(); });
}
async function ask(text){
  const tt = task();
  if (!text.trim()) return;
  state.mode = 'qa';
  const ks = docKeys(tt);
  if (!ks.length) {
    tt.msgs.push({ role:'user', text });
    tt.msgs.push({ role:'sys', render: () => tt.upload ? t('uploadTip') : t('addDocTip') });
    renderAll(); return;
  }
  tt.msgs.push({ role:'user', text });
  tt.time = 'now';
  const documents = { docs:ks, active_doc:docKeyOf(tt), uploaded_doc:tt.lastUploaded || null };
  const m = { role:'ai', qtext:text.trim(), documents, done:false, shown:0, stepsDone:0, queued:true, qpos:0,
              spec:{ text:'', cites:{}, trace:[], secs:'' } };
  tt.msgs.push(m);
  if (state.cur === tt.id) { state.focusMsg = tt.msgs.length - 1; state.focusRef = null; }
  enqueue({ kind:'ask', tt, m, q:text.trim() });
  scrollEnd();
}
function historyForBranch(tt, upto){
  const history = [];
  for (const msg of tt.msgs.slice(0, upto)) {
    if (msg.role === 'ai' && msg.done && msg.qtext && msg.spec?.text) {
      history.push({ role:'user', content:msg.qtext, scope_docs:msg.scopeDocs },
        { role:'assistant', content:msg.spec.text.replace(/\[\[[^\]]*\]\]/g, '') });
    }
  }
  return history.slice(-24);
}

async function answerRun(it){
  const { tt, m, q } = it;
  m.queued = false; m.qpos = 0;
  const mi = tt.msgs.indexOf(m);
  if (state.cur === tt.id && state.mode === 'qa') {
    state.focusMsg = mi; state.focusRef = null; state.hlRef = null;
    if (state.panel) state.tab = 'tr';
    renderAll(); scrollEnd();
  }
  let st;
  const conversation_id = !it.retry && tt.sessionIndex < mi ? tt.conversationId : null;
  m.history ??= historyForBranch(tt, mi);
  const body = { ...m.documents, question:q, net:!!tt.online, lang:LANG };
  if (conversation_id) body.conversation_id = conversation_id;
  else body.history = m.history;
  try { st = await api('/api/ask', body); }
  catch (e) { st = { error: t('networkError') }; }
  if (st.error) {
    m.done = true;
    const text = st.error_code === 'document_ordinal_out_of_range' ? st.error :
      t('askUnavailable') + (LANG === 'zh' ? ' ' + st.error : '');
    m.spec = { text, cites:{}, trace:[], secs:'0s', notFound:true, askNet:false };
    m.shown = atomize(text).length;
    if (state.cur === tt.id && state.mode === 'qa') renderAll();
    return;
  }
  m.scopeDocs = st.scope_docs;
  m.spec = { text:'', cites:{}, trace: st.trace, secs:'…', notFound:false, askNet:false };
  if (state.cur === tt.id && state.mode === 'qa') { updateMsg(mi); renderPanel(); }
  let out = null;
  for (let i = 0; i < 700; i++) {
    await sleep(1500);
    try { out = await api('/api/ask/status?id=' + encodeURIComponent(st.task_id)); }
    catch (e) { continue; }
    const live = ['pending', 'running', 'verifying', 'synthesizing'].includes(out.status);
    if (typeof out.stage === 'number') m.stepsDone = Math.max(m.stepsDone, Math.min(m.spec.trace.length - 1, out.stage));
    if (state.cur === tt.id && state.mode === 'qa') { updateMsg(mi); renderPanel(); }
    if (!live) break;
  }
  if (out && out.spec) {
    m.spec = out.spec;
    if (st.conversation_id && (tt.sessionIndex ?? -1) <= mi) {
      tt.conversationId = st.conversation_id;
      tt.sessionIndex = mi;
    }
  } else if (out && out.error) {
    m.spec = { text:t('askFailed') + (LANG === 'zh' ? ' ' + out.error : ''), cites:{}, trace: st.trace, secs:'—', notFound:true, askNet:false };
  } else {
    m.spec = { text:t('askTimeout'), cites:{}, trace: st.trace, secs:'—', notFound:true, askNet:false };
  }
  for (let k = m.stepsDone; k < m.spec.trace.length; k++) {
    await sleep(180);
    m.stepsDone = k + 1;
    if (state.cur === tt.id && state.mode === 'qa') { updateMsg(mi); renderPanel(); renderTop(); }
  }
  const atoms = atomize(m.spec.text);
  while (m.shown < atoms.length) {
    m.shown += 1;
    if (state.cur === tt.id && state.mode === 'qa') { updateMsg(mi); keepBottom(); }
    await sleep(16);
  }
  m.done = true;
  if (state.cur === tt.id && state.mode === 'qa') {
    const first = Object.keys(m.spec.cites).find(k => m.spec.cites[k].page && m.spec.cites[k].score !== 0);
    if (first) {
      const c = m.spec.cites[first];
      const vid = (c.t || '').split('-b')[0];
      if (vid && docs()[vid]) { if (!tt.docs.includes(vid)) tt.docs.push(vid); tt.docSel = vid; if (!tt.doc) tt.doc = vid; }
      state.tab = 'doc'; state.focusRef = first;
      state.hlRef = { t:c.t, label:first, page:c.page, bbox:c.bbox || [] };
    } else state.tab = 'ev';
    renderAll(); keepBottom();
    const el = document.getElementById('m' + mi); if (el) mathify(el);
  }
  renderSide(); setSend();
}
function scrollEnd(){ const s = $('scroll'); s.scrollTop = s.scrollHeight; }
function scrollTop(){ $('scroll').scrollTop = 0; }
function keepBottom(){ const s = $('scroll'); if (s.scrollHeight - s.scrollTop - s.clientHeight < 160) s.scrollTop = s.scrollHeight; }

/* ================= 报告流程（与问答同一队列） ================= */
async function reportOutline(){
  const tt = task(), k = docKeyOf(tt), d = docOf(tt);
  if (!k || !d) return toast(t('addDocFirst'));
  tt.report = { phase:'outline' }; state.tab = 'cov'; renderAll();
  try {
    const r = await api('/api/report/outline?doc=' + encodeURIComponent(k));
    if (r.outline && r.outline.length && d.report.sections.every(s => !s.body)) {
      d.report.outline = r.outline;
    }
  } catch (e) {}
  toast(t('outlineDone'));
}
function reportWrite(){
  const tt = task();
  if (!docKeys(tt).length) return toast(t('addDocFirst'));
  if (tt.report && tt.report.phase === 'queued') return;
  state.mode = 'report'; tt.report = { phase:'queued' }; state.tab = 'cov'; renderAll();
  enqueue({ kind:'report', tt });
  toast(LANG === 'zh' ? '报告已加入队列：前面的任务完成后自动开始，期间可继续提问或切换任务' : 'Report queued; keep working meanwhile');
}
async function reportRun(tt){
  const d = docOf(tt); if (!d) return;
  tt.report = { phase:'writing', cur:0, shown:0 };
  if (state.cur === tt.id) { state.mode = 'report'; state.tab = 'cov'; renderAll(); }
  toast(LANG === 'zh' ? '正在逐节生成带引文报告，请稍候…' : 'Generating the cited report…');
  let r;
  try { r = await api('/api/report/write', { docs:docKeys(tt), question:d.name, lang: LANG }); }
  catch (e) { r = { error: t('networkError') }; }
  if (r.error) { tt.report = null; if (state.cur === tt.id) renderAll(); toast(LANG === 'en' && hasChinese(r.error) ? t('reportFailed') : r.error); return; }
  if (r.sections && r.sections.length) d.report.sections = r.sections;
  if (r.outline && r.outline.length) d.report.outline = r.outline;
  const R = d.report;
  tt.report = { phase:'writing', cur:0, shown:0 }; if (state.cur === tt.id) renderAll();
  for (let i = 0; i < R.sections.length; i++) {
    tt.report.cur = i; tt.report.shown = 0;
    const atoms = atomize(R.sections[i].body);
    if (state.cur === tt.id && state.mode === 'report') { renderContent(); renderPanel(); scrollWithin($('scroll'), $('rs' + i), 'nearest'); }
    await sleep(350);
    while (tt.report.shown < atoms.length) {
      tt.report.shown += 1;
      if (state.cur === tt.id && state.mode === 'report') {
        const el = $('rs' + i);
        if (el) el.querySelector('.body').innerHTML = renderAtoms(atoms, tt.report.shown, 'r' + i) + '<span class="caret"></span>';
      }
      await sleep(16);
    }
    tt.report.shown = 1e9;
    if (state.cur === tt.id && state.mode === 'report') { renderContent(); renderPanel(); }
    await sleep(250);
  }
  tt.report = { phase:'done', cur:R.sections.length };
  if (state.cur === tt.id && state.mode === 'report') { renderAll(); mathify($('content')); }
  toast(t('reportDone'));
}
function reportMarkdown(){
  const d = docOf(), R = d.report;
  const clean = s => s.body.replace(/\[\[(\w+)\]\]/g, (_, r) => {
    const c = s.cites[r]; return c && c.page ? `[p${c.page}]` : c && c.calc ? `[${c.calc} = ${c.res}]` : '';
  });
  return `# ${R.title}\n\n> ${t('srcDoc')}: ${d.name} (${t('mdNote')})\n\n` +
    R.sections.map((s, i) => `## ${i + 1}. ${s.title}\n\n${clean(s)}\n\n> ${t('evidenceNote')}: ${s.note.replace(/\*\*/g,'')}\n`).join('\n');
}

/* ================= 上传 / 解析 ================= */
async function parseInto(tt, label, docKey, file, append){
  tt.parsing = label; tt.parsingDoc = docKey; tt.parseStep = 0; state.mode = 'qa'; renderAll();
  let job = null, settled = false, err = null, res = null;
  if (file && !docKey) {
    tt.upBytes = 0; tt.upTotal = file.size || 0; tt.parseT0 = Date.now();
    job = new Promise(resolve => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/upload?filename=' + encodeURIComponent(file.name));
      xhr.upload.onprogress = e => {
        if (!e.lengthComputable) return;
        tt.upBytes = e.loaded; tt.upTotal = e.total;
        if (state.cur === tt.id) renderContent();
      };
      xhr.onload = () => {
        try {
          const j = JSON.parse(xhr.responseText);
          if (j.error) throw new Error(j.error);
          res = j;
        } catch (e) { err = e; }
        settled = true; resolve();
      };
      xhr.onerror = () => { err = new Error('network error'); settled = true; resolve(); };
      xhr.send(file);
    });
  }
  for (let i = 0; i < PARSE_STEPS.length; i++) {
    await sleep(560); tt.parseStep = i + 1;
    if (state.cur === tt.id) renderContent();
  }
  while (job && !settled) {
    tt.parseStep = PARSE_STEPS.length;
    if (state.cur === tt.id) renderContent();
    await sleep(1500);
  }
  if (err) {
    tt.parsing = null;
    tt.msgs.push({ role:'sys', render: () => `${LANG === 'zh' ? '解析失败' : 'Parsing failed'}：${LANG === 'zh' ? ' ' + esc(err.message) : ''}` });
    renderAll(); return;
  }
  await sleep(350);
  tt.parsing = null;
  let key = docKey;
  if (res) {
    DOCS[res.key] = res.doc;
    if (window.DOCS_EN) DOCS_EN[res.key] = res.doc;
    key = res.key;
    tt.lastUploaded = key;
  }
  if (key) {
    if (!tt.docs) tt.docs = [];
    const first = !tt.docs.length;
    if (!tt.docs.includes(key)) tt.docs.push(key);
    tt.docSel = key; tt.doc = tt.doc || key;
    const d = docs()[key] || res.doc;
    if (first) tt.name = { zh: d.name.slice(0, 40), en: d.name.slice(0, 60) };
    tt.upload = null;
    G = null; state.graphSel = null; state.graphFilter = {};
    if (res) {
      const count = tt.docs.length;
      tt.msgs.push({ role:'sys', render: () => {
        const extra = count > 1 ? (LANG === 'zh' ? `（本对话第 ${count} 份文档）` : ` (document ${count})`) : '';
        return `${append ? (LANG === 'zh' ? '已加入本对话' : 'Added to this conversation') : (LANG === 'zh' ? '已完成解析并入库' : 'Parsed and indexed')} ${esc(label)}${extra}<br><small>${d.pages} ${t('pages')} · ${d.parse.elements} ${t('elements')} · ${LANG === 'zh' ? '可直接提问或生成报告' : 'ready for Q&A and reports'}</small>`;
      } });
    }
  } else {
    tt.upload = label; tt.name = { zh: label.replace(/\.[^.]+$/, '').slice(0, 16), en: label.replace(/\.[^.]+$/, '').slice(0, 24) };
    tt.msgs.push({ role:'sys', render: () => t('uploadDone', { name: esc(label) }) });
  }
  tt.report = null;
  renderAll();
}
function newTask(){
  const n = uid - 9;
  const tt = { id:'t' + (++uid), name:{ zh:`新任务 ${n}`, en:`New task ${n}` }, time:'now', doc:null, docs:[], docSel:null, online:false, audit:[], msgs:[], report:null };
  state.tasks.unshift(tt); switchTask(tt.id);
  return tt;
}
function switchTask(id){
  state.cur = id; state.focusMsg = null; state.focusRef = null; state.hlRef = null; state.tab = 'doc';
  state.graphSel = null; state.graphFilter = {}; state.graphQ = ''; G = null;
  if (!docKeys(task()).length) state.mode = 'qa';
  renderAll(); scrollTop();
}
function deleteTask(id){
  const index = state.tasks.findIndex(x => x.id === id);
  if (index < 0 || !window.confirm(t('deleteTaskConfirm', { name:nm(state.tasks[index]) }))) return;
  state.tasks.splice(index, 1);
  if ((window.TASKS || []).some(x => x.id === id)) {
    hiddenTasks.add(id);
    try { localStorage.setItem('docagent.hiddenTasks', JSON.stringify([...hiddenTasks])); } catch {}
  }
  for (let i = Q.length - 1; i >= 0; i--) {
    if (Q[i].tt.id === id) Q.splice(i, 1);
  }
  if (state.cur === id) {
    $('input').value = '';
    $('input').style.height = '';
    const next = state.tasks[index] || state.tasks[index - 1];
    if (next) switchTask(next.id);
    else newTask();
  } else renderSide();
  refreshQueued();
}
function bindDrop(){
  const d = $('drop'); if (!d) return;
  d.onclick = () => $('file').click();
  d.ondragover = e => { e.preventDefault(); d.classList.add('over'); };
  d.ondragleave = () => d.classList.remove('over');
  d.ondrop = e => { e.preventDefault(); d.classList.remove('over'); if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]); };
}
let upChain = Promise.resolve();
function handleFile(f){
  const tt = task() || newTask();
  const run = () => parseInto(tt, f.name, null, f, true);
  upChain = upChain.then(run, run);
}

/* ================= 文档库 ================= */
function showLibrary(){
  const rows = Object.entries(docs()).map(([k, d]) => ({ k, d }));
  rows.sort((a, b) => (a.d.name || '').localeCompare(b.d.name || ''));
  const has = new Set(docKeys(task()));
  modal(`<h3>${ic('book')}${t('library')} <small>${rows.length} ${LANG === 'zh' ? '份' : 'docs'}</small></h3>
    <p class="libhint">${LANG === 'zh' ? '选择文档加入当前对话；上传的新文档也会进入文档库。' : 'Pick documents to add to this conversation; uploads also land here.'}</p>
    <input class="libsearch" id="libq" placeholder="${LANG === 'zh' ? '搜索文档…' : 'Search documents…'}">
    <div class="liblist" id="liblist">${rows.map(({ k, d }) => `
      <div class="librow" data-name="${esc(((d.name || '') + ' ' + (d.short || '')).toLowerCase())}">
        <div class="libmeta"><b>${esc(d.name)}</b><small>${d.pages} ${t('pages')} · ${d.parse.elements.toLocaleString()} ${t('elements')} · ${esc(domName(d))}</small></div>
        <button class="btn-sm ${has.has(k) ? 'off' : ''}" data-libadd="${esc(k)}" ${has.has(k) ? 'disabled' : ''}>${has.has(k) ? (LANG === 'zh' ? '已在对话' : 'Added') : (LANG === 'zh' ? '加入对话' : 'Add')}</button>
      </div>`).join('')}</div>
    <div class="row"><button class="btn pri" data-act="close">${t('ok')}</button></div>`, true);
  const q = $('libq');
  if (q) q.oninput = () => {
    const s = q.value.trim().toLowerCase();
    [...document.querySelectorAll('.librow')].forEach(r => { r.style.display = (!s || (r.dataset.name || '').includes(s)) ? '' : 'none'; });
  };
}
function libAdd(k){
  const d = docs()[k]; if (!d) return;
  let tt = task(); if (!tt) tt = newTask();
  if (!tt.docs) tt.docs = [];
  if (tt.docs.includes(k)) return;
  const first = !tt.docs.length;
  tt.docs.push(k); tt.docSel = k; tt.doc = tt.doc || k;
  if (first) tt.name = { zh: d.name.slice(0, 40), en: d.name.slice(0, 60) };
  const count = tt.docs.length;
  tt.msgs.push({ role:'sys', render: () => `${LANG === 'zh' ? '已加入本对话' : 'Added to this conversation'} · ${esc(d.name)} (${count} ${t('documentCountUnit')})<br><small>${d.pages} ${t('pages')} · ${d.parse.elements.toLocaleString()} ${t('elements')}</small>` });
  state.mode = 'qa'; state.tab = 'doc'; G = null;
  closeModal(); renderAll();
}

/* ================= 联网 / 审计 / 弹窗 ================= */
function modal(html, wide){ $('modal').className = 'modal' + (wide ? ' wide' : ''); $('modal').innerHTML = html; $('mask').classList.add('on'); }
function closeModal(){ $('mask').classList.remove('on'); }
function toggleNet(m){
  const tt = task();
  const mi = (m === undefined || m === null || m === '') ? -1 : +m;
  if (mi >= 0) {
    const mm = tt.msgs[mi];
    tt.online = true;
    if (!mm || !mm.qtext) { renderTop(); toast(t('netEnabled')); return; }
    mm.done = false; mm.shown = 0; mm.stepsDone = 0; mm.queued = true;
    mm.spec = { text:'', cites:{}, trace:[], secs:'' };
    enqueue({ kind:'ask', tt, m:mm, q:mm.qtext, retry:true });
    toast(t('netEnabled'));
    renderAll(); scrollEnd();
    return;
  }
  tt.online = !tt.online;
  toast(tt.online ? t('netEnabled') : t('netDisabled'));
  renderTop();
}
function showAudit(all){
  const rows = (all ? state.tasks : [task()]).flatMap(x => x.audit);
  modal(`<h3>${ic('shield')}${t('auditTitle')}${all ? t('auditAll') : ''}</h3>
    <p>${rows.length ? t('auditHintAny') : t('auditHintNone')}</p>
    ${rows.length ? `<table class="audit"><tr><th>${t('thTime')}</th><th>${t('thTask')}</th><th>${t('thDest')}</th><th>${t('thPayload')}</th><th>${t('thHasDoc')}</th></tr>
      ${rows.map(r => `<tr><td>${r.time}</td><td>${esc(r.task)}</td><td><code>${r.dest}</code></td><td>${esc(r.payload)}</td><td style="color:var(--accent)">${t('no')}</td></tr>`).join('')}</table>` : ''}
    <div class="row"><button class="btn pri" data-act="close">${t('ok')}</button></div>`, true);
}
let toastT;
function toast(s){ const e = $('toast'); e.textContent = s; e.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => e.classList.remove('on'), 1800); }

/* ================= 语言切换 ================= */
function switchLang(l){
  setLang(l);
  $('tip').classList.remove('on');
  closeModal();
  G = null;
  renderAll();
  toast(l === 'zh' ? '已切换为中文' : 'Switched to English');
}

/* ================= 全局事件 ================= */
function renderAll(){
  document.documentElement.lang = LANG === 'zh' ? 'zh-CN' : 'en';
  for (const [id, key] of [['btnPanel','panelToggle'], ['panelDivider','panelResize'], ['btnPlus','addDocument'], ['btnClip','upload'], ['btnSend','send']]) {
    $(id).title = t(key);
    $(id).setAttribute('aria-label', t(key));
  }
  $('btnPanel').setAttribute('aria-expanded', String(state.panel));
  renderSide(); renderTop(); renderContent(); renderPanel(); setSend(); }
function setSend(){ $('btnSend').disabled = !$('input').value.trim(); }

document.addEventListener('click', async e => {
  const el = e.target.closest('[data-act],[data-task],[data-sample],[data-q],[data-tab],[data-trace],[data-page],[data-mode],[data-docsel],[data-pgtext],[data-gf],[data-gz],[data-occ],[data-rs],[data-libadd],.fchip[data-node],.cite[data-k],.card[data-r]');
  if (!el) return;
  const tt = task();
  if (el.dataset.task) return switchTask(el.dataset.task);
  if (el.dataset.mode) { if (!docKeys(tt).length || el.disabled) return; state.mode = el.dataset.mode; state.tab = 'doc'; state.hlRef = null; renderAll(); scrollTop(); return; }
  if (el.dataset.docsel) { tt.docSel = el.dataset.docsel; if (!tt.doc) tt.doc = tt.docSel; state.hlRef = null; G = null; renderAll(); return; }
  if (el.dataset.pgtext) { state.pgText = !state.pgText; renderPanel(); return; }
  if (el.classList.contains('cite') || (el.classList.contains('card') && el.dataset.r)) return openCite(el.dataset.k, el.dataset.r);
  if (el.dataset.sample) { let x = tt; if (docKeys(x).length || x.msgs.length) x = newTask(); return parseInto(x, docs()[el.dataset.sample].name, el.dataset.sample); }
  if (el.dataset.q) return ask(el.dataset.q);
  if (el.dataset.tab) { state.tab = el.dataset.tab; return renderPanel(); }
  if (el.dataset.trace) { state.focusMsg = +el.dataset.trace; state.tab = 'tr'; state.panel = true; return renderAll(); }
  if (el.dataset.gf) { const ty = el.dataset.gf; state.graphFilter[ty] = state.graphFilter[ty] === false; renderContent(); return; }
  if (el.dataset.gz) { if (el.dataset.gz === 'fit') { G.tx = 0; G.ty = 0; G.s = 1; drawGraph(); } else zoom(el.dataset.gz === 'in' ? 1.2 : 1/1.2); return; }
  if (el.dataset.node && el.classList.contains('fchip')) return selectNode(el.dataset.node);
  if (el.dataset.occ != null) { const n = docOf().graph.nodes.find(x => x.id === state.graphSel), o = n.occ[+el.dataset.occ]; state.hlRef = { t:o.t, label:'●' }; state.tab = 'doc'; return renderPanel(); }
  if (el.dataset.libadd) return libAdd(el.dataset.libadd);
  if (el.dataset.rs != null) { scrollWithin($('scroll'), $('rs' + el.dataset.rs), 'start'); return; }
  if (el.dataset.page) { if (state.tab !== 'doc') { state.tab = 'doc'; state.hlRef = null; renderPanel(); } const p = document.querySelector(`.pg[data-p="${el.dataset.page}"]`); if (p) scrollWithin($('pbody'), p, 'start'); else toast(t('pageMissing')); return; }
  const a = el.dataset.act;
  if (a === 'lang') return switchLang(LANG === 'zh' ? 'en' : 'zh');
  if (a === 'new') return newTask();
  if (a === 'delete-task') return deleteTask(el.dataset.id);
  if (a === 'search') { state.searchOn = !state.searchOn; renderSide(); if (state.searchOn) $('sq').focus(); return; }
  if (a === 'audit') return showAudit(el.closest('.side') != null);
  if (a === 'lib') return showLibrary();
  if (a === 'soon') return toast(t('soon'));
  if (a === 'close') return closeModal();
  if (a === 'toastweb') {
    const u = el.dataset.url || '';
    if (/^https?:\/\//.test(u)) { window.open(u, '_blank', 'noopener'); return; }
    return toast(t('demoLink'));
  }
  if (a === 'rp-outline') return reportOutline();
  if (a === 'rp-write') return reportWrite();
  if (a === 'rp-reset') { tt.report = null; renderAll(); return; }
  if (a === 'rp-copy') { navigator.clipboard?.writeText(reportMarkdown()); return toast(t('mdCopied')); }
  if (a === 'rp-export') {
    const b = new Blob([reportMarkdown()], { type:'text/markdown' });
    const u = document.createElement('a'); u.href = URL.createObjectURL(b); u.download = docOf().report.title + '.md'; u.click();
    return toast(t('mdExported'));
  }
  if (a === 'neton') {
    return toggleNet();
  }
  if (a === 'netretry') return toggleNet(+el.dataset.m);
  if (a === 'copy') {
    const s = specOf(tt.msgs[+el.dataset.m]).text.replace(/\*\*/g,'').replace(/\[\[(\w+)\]\]/g, (_, r) => `[${refLabel(r)}]`);
    navigator.clipboard?.writeText(s); return toast(t('copyDone'));
  }
  if (a === 'regen') {
    const m = tt.msgs[+el.dataset.m];
    if (!m || !m.qtext) return;
    tt.msgs.splice(+el.dataset.m, 1);
    const nm = { role:'ai', qtext:m.qtext, documents:m.documents, history:m.history,
                 done:false, shown:0, stepsDone:0, queued:true, qpos:0,
                 spec:{ text:'', cites:{}, trace:[], secs:'' } };
    tt.msgs.push(nm);
    state.focusMsg = tt.msgs.length - 1; state.focusRef = null;
    enqueue({ kind:'ask', tt, m:nm, q:m.qtext, retry:true });
    return;
  }
});

/* 引用悬停预览 */
document.addEventListener('mouseover', e => {
  const c = e.target.closest('.cite[data-k]'), tip = $('tip');
  if (!c) { tip.classList.remove('on'); return; }
  const spec = specByKey(c.dataset.k), x = spec && spec.cites[c.dataset.r]; if (!x) return;
  tip.innerHTML = x.calc ? `<div class="t1">${ic('calc','xs')}${t('calcTip')}</div><div class="t2" style="font-family:Menlo,monospace;font-size:12px">${esc(x.calc)} = ${esc(x.res)}</div><div class="t3">${t('inputs', { x: esc(x.from) })}</div>`
    : x.web ? `<div class="t1" style="color:var(--web)">${ic('globe','xs')}${t('webTip', { title: esc(x.title) })}</div><div class="t2">${esc(x.quote)}</div><div class="t3">${t('clickEvidence')}</div>`
    : `<div class="t1">${ic('file','xs')}${t('citeTip', { page: x.page, loc: esc(citeLocation(x.loc)) })}</div><div class="t2">“${esc(x.quote)}”</div><div class="t3">${t('clickSource')}</div>`;
  const r = c.getBoundingClientRect();
  tip.style.left = Math.min(r.left, innerWidth - 345) + 'px';
  tip.style.top = (r.bottom + 8) + 'px';
  tip.classList.add('on');
});

document.documentElement.lang = LANG === 'zh' ? 'zh-CN' : 'en';
$('btnPanel').innerHTML = ic('panelR');
$('btnPanel').title = t('panelToggle');
$('btnPanel').onclick = () => { state.panel = !state.panel; renderAll(); };
const panelDivider = $('panelDivider');
let preferredPanelWidth = 430;
try { preferredPanelWidth = Number(localStorage.getItem('docagent.panelWidth')) || preferredPanelWidth; } catch {}
function panelWidthBounds(){
  const available = panelDivider.parentElement.clientWidth - 8;
  const maximum = Math.max(0, Math.floor(available - Math.min(400, available * .48)));
  return [Math.min(260, maximum), maximum];
}
function setPanelWidth(width){
  const [min, max] = panelWidthBounds();
  const current = Math.max(min, Math.min(max, Math.round(width)));
  $('panel').style.setProperty('--panel-width', current + 'px');
  panelDivider.setAttribute('aria-valuemin', min);
  panelDivider.setAttribute('aria-valuemax', max);
  panelDivider.setAttribute('aria-valuenow', current);
  return current;
}
function savePanelWidth(){
  try { localStorage.setItem('docagent.panelWidth', String(preferredPanelWidth)); } catch {}
  if (state.mode === 'graph') { G = null; drawGraph(); }
}
let panelDrag = null;
panelDivider.addEventListener('pointerdown', e => {
  if (e.button !== 0 || panelDrag) return;
  panelDivider.focus({ preventScroll:true });
  panelDrag = { pointer:e.pointerId, x:e.clientX, width:$('panel').offsetWidth };
  panelDivider.setPointerCapture(e.pointerId);
  panelDivider.classList.add('dragging');
  document.body.classList.add('resizing-panel');
});
panelDivider.addEventListener('pointermove', e => {
  if (panelDrag?.pointer === e.pointerId)
    preferredPanelWidth = setPanelWidth(panelDrag.width + panelDrag.x - e.clientX);
});
panelDivider.addEventListener('lostpointercapture', e => {
  if (panelDrag?.pointer !== e.pointerId) return;
  panelDrag = null;
  panelDivider.classList.remove('dragging');
  document.body.classList.remove('resizing-panel');
  savePanelWidth();
});
panelDivider.addEventListener('keydown', e => {
  const [min, max] = panelWidthBounds(), current = $('panel').offsetWidth;
  const widths = { ArrowLeft:current + 32, ArrowRight:current - 32, Home:min, End:max };
  if (!Object.hasOwn(widths, e.key)) return;
  e.preventDefault();
  preferredPanelWidth = setPanelWidth(widths[e.key]);
  savePanelWidth();
});
setPanelWidth(preferredPanelWidth);
$('btnPlus').innerHTML = ic('plus');
$('btnClip').innerHTML = ic('clip');
$('btnPlus').onclick = $('btnClip').onclick = () => $('file').click();
$('file').onchange = e => { const fs = [...(e.target.files || [])]; e.target.value = ''; fs.forEach(handleFile); };
$('btnNet').onclick = () => toggleNet();
$('btnModel').onclick = () => toast(t('modelFixed'));
fetch('/api/models').then(r => r.json()).then(m => {
  const a = (m.models || []).find(x => x.active);
  if (a) { modelName = a.weights || a.label || modelName; renderModel(); }
}).catch(() => {});
$('btnSend').innerHTML = ic('up');
$('btnSend').onclick = () => { const v = $('input').value; $('input').value = ''; setSend(); ask(v); };
$('input').addEventListener('input', e => { e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 180) + 'px'; setSend(); });
$('input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('btnSend').click(); } });
$('mask').onclick = e => { if (e.target === $('mask')) closeModal(); };
$('scroll').addEventListener('scroll', () => $('tip').classList.remove('on'));
window.addEventListener('resize', () => {
  setPanelWidth(preferredPanelWidth);
  if (state.mode === 'graph') { G = null; renderContent(); }
});

if (task()) renderAll();
else newTask();
