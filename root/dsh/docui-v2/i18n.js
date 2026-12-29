/* =========================================================================
   i18n.js — 界面语言包
   LANG = 'zh' | 'en'；t('key', {n:1}) 取当前语言文案并替换 {占位符}
   数据文件（data.js / data-en.js）负责文档内容，这里只管界面文案
   ========================================================================= */

let LANG = (() => { try { return localStorage.getItem('docagent.lang') || 'zh'; } catch (e) { return 'zh'; } })();

const UI = {
zh: {
  addDocument:'添加文档', upload:'上传附件', send:'发送', documentCountUnit:'份文档',
  networkError:'网络错误，请重试。', askUnavailable:'问答服务暂不可用。',
  askFailed:'问答失败。', askTimeout:'问答超时。', reportFailed:'报告生成失败。',
  reportDesc:'逐节生成报告，每条引用可定位到原文。', reportEvidence:'点击引用查看原文。',
  /* 左栏 */
  product:'文档智能体', collapse:'折叠', newTask:'新的任务', search:'搜索', searchPh:'搜索任务…',
  tasks:'任务', noTasks:'暂无任务数据 :)', library:'文档库', audit:'外发审计', settings:'设置',
  deleteTask:'删除对话', deleteTaskConfirm:'删除对话「{name}」？已入库的文档会保留。',
  offlineFirst:'离线优先', offlineSub:'文档、索引、图谱仅存于本机', user:'本机用户',
  uploaded:'上传文件', onlineFlag:'已联网', langLabel:'语言',

  /* 顶部 */
  modeQA:'问答', modeGraph:'解析 · 图谱', modeReport:'报告', panelToggle:'显示/隐藏右侧面板', panelResize:'调整右侧面板宽度',
  pages:'页', elements:'个结构元素', entities:'实体', relations:'关系', autoDetected:'自动识别',
  online:'联网', offline:'离线', noDoc:'未添加文档', egressCount:'本任务外网请求 {n} 次',

  /* 首页 */
  heroTitle:'保密文档，本地读懂', heroSub:'解析 · 图谱 · 报告 · 问答，每个结论都能回到原文',
  uploadTab:'上传文档', autoDomain:'自动识别领域', dropTitle:'拖入文件或点击选择',
  dropSub:'在本机完成解析与建图，不上传任何内容', chipScans:'扫描件', orSample:'或选择一个领域的示例文档',
  sealLocal:'仅限<br>本机', stampNo:'No. 002', stampMeta:'Local<br>Offline',
  docParsedSeal:'已本地<br>解析', indexed:'indexed',

  /* 解析 */
  stepDomain:'识别文档领域', stepLayout:'版面分析与 OCR', stepTable:'表格 / 公式 / 条款识别',
  stepTree:'构建结构树（页码 + 坐标）', stepGraph:'抽取实体与关系，构建知识图谱', stepIndex:'建立关键词与向量索引',
  parsingNow:'本地解析中 · 0 字节上传', detectedAs:'识别为', pagesWord:'页',

  /* 问答 */
  readySub:'{domain} · {strategy}。可以提问、查看图谱或生成报告。',
  starting:'正在调用 {tool}', calledTools:'调用了 {n} 个工具', allLocal:'全部本地', oneOutbound:'含 1 次外网',
  enableNetRetry:'开启联网并重试', copy:'复制', regenerate:'重新生成',
  citationsMeta:'{n} 条原文引用 · {model} · 本地', askPh:'针对文档提问，Enter 发送，Shift+Enter 换行',
  captionIndex:'原文题注索引',

  /* 图谱 */
  entityTypes:'实体类型', findEntity:'查找实体', legendExt:'原文抽取（实线）', legendInf:'模型推断（虚线）',
  legendClick:'点击节点 → 右侧查看原文出处', zoomIn:'放大', zoomOut:'缩小', zoomFit:'复位',
  statEntities:'实体', statRelations:'关系', statExtract:'原文抽取', statInferred:'模型推断，需复核',
  graphPick:'点击图谱中的任一实体', graphPickSub:'这里会列出它在原文中的所有出处',
  mentions:'原文出处 · {n} 处', pageN:'第 {n} 页', locate:'定位', related:'关联实体', none:'无',
  extBadge:'原文抽取', infBadge:'模型推断 · 需复核',

  /* 报告 */
  genOutline:'生成大纲', writeOutline:'按大纲撰写', regenOutline:'重新生成大纲', regenReport:'重新生成',
  writing:'撰写中 {i}/{n}', exportMd:'导出 Markdown', reportHintCite:'点击小节里的引用编号，右侧回到原文',
  reportHintOutline:'大纲可以先确认再撰写', reportEmpty:'报告会先生成大纲，确认后逐节撰写。每段都带原文引用，右侧会显示每一节的<b>证据覆盖情况</b>：哪些有原文支撑，哪些是模型补写。',
  waiting:'等待撰写…', covOk:'有原文支撑', covPart:'部分支撑', covGen:'模型生成', covMiss:'证据不足',
  coverage:'证据覆盖 · 已完成 {a}/{b} 节', covHint:'撰写开始后，这里会逐节显示<br>每一节有多少原文支撑',
  notWritten:'未撰写', citeCount:'{n} 条原文引用', outlineDone:'已根据文档结构生成大纲，可确认后撰写',
  reportDone:'报告已生成', mdCopied:'已复制 Markdown（引用转为页码）', mdExported:'已导出 Markdown',
  srcDoc:'来源文档', mdNote:'本地生成，引用标注为原文页码', evidenceNote:'证据说明',

  /* 右栏 */
  tabDoc:'原文', tabEv:'证据', tabTrace:'轨迹', tabTree:'结构树', tabEnt:'实体', tabCov:'证据覆盖',
  treeHead:'结构树 · {n} 个节点 · 点击跳到原文', treeNote:'置信度低于 90 的节点标为黄色，建议人工复核',
  confTip:'解析置信度 {n}', addDocFirst:'添加文档后<br>在这里预览原文与高亮定位',
  uploadNoPreview:'演示版未接入真实解析器<br>上传的文件无法预览',
  evEmpty:'提问后，这里会列出回答用到的<br>每一条原文证据及核验结果',
  evHead:'本轮回答的证据 · {n} 条', evHint:'点卡片在原文中定位',
  evNone:'没有可引用的证据', refusedBadge:'已拒答',
  evNoneText:'检索未命中高于阈值的段落，智能体按规则输出「文档中未找到」，没有编造数字。',
  traceEmpty:'智能体每一步调用了什么工具<br>会实时显示在这里',
  toolCalls:'工具调用', toolTime:'工具耗时', outbound:'外网请求',
  computed:'计算得出', inputs:'输入来源 {x}', webSource:'网络来源 {x}', cannotVerify:'无法逐字核验',
  missingItem:'缺失项 · 非引用', verified:'原文核验 {n}', open:'打开',

  /* 联网 / 审计 / 弹层 */
  netTooltip:'切换联网', netOnTitle:'为当前任务开启联网？',
  netOnDesc:'开启后，智能体在需要文档以外的信息时可以联网检索。',
  netBullet1:'只发送<b>问题关键词</b>，<b>不发送</b>文档原文、表格、图谱或文件名',
  netBullet2:'每次外网请求都会记录在「外发审计」里，可随时查看',
  netBullet3:'网络来源会以 <span class="cite web">网1</span> 橙色标出，与文档引用区分',
  netBullet4:'仅对当前任务生效，新建任务默认离线',
  cancel:'取消', enableNet:'开启联网', netEnabled:'已为当前任务开启联网', netDisabled:'已切回离线模式',
  auditTitle:'外发审计', auditAll:'（全部任务）', auditHintAny:'以下是离开本机的全部请求。文档内容从未被发送。',
  auditHintNone:'目前没有任何数据离开本机。文档、索引、图谱和对话都只存在本地。',
  thTime:'时间', thTask:'任务', thDest:'目标', thPayload:'发送内容', thHasDoc:'含文档内容', no:'否', ok:'好的',
  busyWait:'请等待当前生成完成', pageMissing:'演示文档只包含部分页面',
  libSoon:'文档库：演示版未开放', soon:'演示版暂未开放', demoLink:'演示数据，没有真实链接',
  modelFixed:'演示版固定使用本地模型', copyDone:'已复制（含引用编号）',
  addDocTip:'请先添加文档：点击输入框左侧的 <b>＋</b>，或选择一个领域的示例文档。',
  uploadTip:'演示版没有接入真实解析器，无法回答上传文件的内容。可以新建任务，选择示例文档体验完整流程。',
  onlyPreset:'演示版只预置了几个问题，可以试试：',
  uploadDone:'已在本机完成 <b>{name}</b> 的解析流程演示。<br>演示版没有接入真实解析器，不读取文件内容；完整功能请使用四个领域的示例文档。',
  newTaskName:'新任务 {n}', now:'刚刚', today:'今天', yesterday:'昨天',

  /* 引用预览 */
  calcTip:'计算得出 · numexpr', webTip:'网络来源 · {title}', citeTip:'第 {page} 页 · {loc}',
  clickEvidence:'点击查看证据卡片', clickSource:'点击在原文中高亮定位',
  egressSuffix:'（已联网）', langZh:'中', langEn:'EN'
},
en: {
  addDocument:'Add document', upload:'Upload attachment', send:'Send', documentCountUnit:'docs',
  networkError:'Network error. Try again.', askUnavailable:'The answer service is unavailable.',
  askFailed:'The answer could not be generated.', askTimeout:'The answer timed out.', reportFailed:'The report could not be generated.',
  reportDesc:'Generate a report by section with links to the source pages.', reportEvidence:'Select a citation to inspect the source.',
  product:'DocAgent', collapse:'Collapse', newTask:'New task', search:'Search', searchPh:'Search tasks…',
  tasks:'Tasks', noTasks:'No tasks yet :)', library:'Library', audit:'Egress log', settings:'Settings',
  deleteTask:'Delete conversation', deleteTaskConfirm:'Delete “{name}”? Its documents will stay in the library.',
  offlineFirst:'Offline first', offlineSub:'Docs, index and graph stay on this device', user:'Local user',
  uploaded:'Uploaded', onlineFlag:'Online', langLabel:'Language',

  modeQA:'Ask', modeGraph:'Parse · Graph', modeReport:'Report', panelToggle:'Toggle side panel', panelResize:'Resize right panel',
  pages:'pp', elements:'structure elements', entities:'entities', relations:'relations', autoDetected:'Auto-detected',
  online:'Online', offline:'Offline', noDoc:'No document', egressCount:'{n} outbound request(s) in this task',

  heroTitle:'Read confidential documents locally', heroSub:'Parse · graph · report · ask — every conclusion traces back to the source',
  uploadTab:'Upload', autoDomain:'Auto domain detection', dropTitle:'Drop a file or click to choose',
  dropSub:'Parsing and graph building run on this machine — nothing is uploaded', chipScans:'Scans', orSample:'Or start from a sample document',
  sealLocal:'LOCAL<br>ONLY', stampNo:'No. 002', stampMeta:'Local<br>Offline',
  docParsedSeal:'Parsed<br>locally', indexed:'indexed',

  stepDomain:'Detect document domain', stepLayout:'Layout analysis & OCR', stepTable:'Tables / formulas / clauses',
  stepTree:'Build structure tree (page + bbox)', stepGraph:'Extract entities and relations', stepIndex:'Build keyword & vector index',
  parsingNow:'Parsing locally · 0 bytes uploaded', detectedAs:'Detected:', pagesWord:'pp',

  readySub:'{domain} · {strategy}. Ask a question, explore the graph, or write a report.',
  starting:'Calling {tool}', calledTools:'{n} tool calls', allLocal:'all local', oneOutbound:'1 outbound request',
  enableNetRetry:'Enable web search and retry', copy:'Copy', regenerate:'Regenerate',
  citationsMeta:'{n} source citations · {model} · local', askPh:'Ask about the document — Enter to send, Shift+Enter for a new line',
  captionIndex:'Caption index',

  entityTypes:'Entity types', findEntity:'Find entity', legendExt:'From source (solid)', legendInf:'Model-inferred (dashed)',
  legendClick:'Click a node → sources appear on the right', zoomIn:'Zoom in', zoomOut:'Zoom out', zoomFit:'Reset',
  statEntities:'entities', statRelations:'relations', statExtract:'from source', statInferred:'inferred · review',
  graphPick:'Click any entity in the graph', graphPickSub:'Every mention in the source will be listed here',
  mentions:'Mentions in source · {n}', pageN:'Page {n}', locate:'Locate', related:'Related entities', none:'None',
  extBadge:'From source', infBadge:'Inferred · review',

  genOutline:'Generate outline', writeOutline:'Write from outline', regenOutline:'Regenerate outline', regenReport:'Regenerate',
  writing:'Writing {i}/{n}', exportMd:'Export Markdown', reportHintCite:'Click any citation to jump back to the source',
  reportHintOutline:'Review the outline before writing', reportEmpty:'The report starts with an outline. After you confirm, each section is written in turn, with citations. The right panel shows <b>evidence coverage</b>: what is grounded in the source and what the model wrote.',
  waiting:'Waiting…', covOk:'Grounded', covPart:'Partly grounded', covGen:'Model-written', covMiss:'Insufficient evidence',
  coverage:'Evidence coverage · {a}/{b} sections done', covHint:'Once writing starts, each section’s<br>evidence is shown here',
  notWritten:'Not written', citeCount:'{n} citations', outlineDone:'Outline generated from the document structure — review, then write',
  reportDone:'Report generated', mdCopied:'Markdown copied (citations → page numbers)', mdExported:'Markdown exported',
  srcDoc:'Source document', mdNote:'generated locally; citations refer to source pages', evidenceNote:'Evidence note',

  tabDoc:'Source', tabEv:'Evidence', tabTrace:'Trace', tabTree:'Structure', tabEnt:'Entity', tabCov:'Coverage',
  treeHead:'Structure · {n} nodes · click to jump', treeNote:'Nodes below 90% confidence are marked amber — review them',
  confTip:'Parse confidence {n}', addDocFirst:'Add a document to preview<br>the source with highlights here',
  uploadNoPreview:'Real parsing is not wired up in this demo<br>uploaded files cannot be previewed',
  evEmpty:'After you ask, every cited passage<br>and its verification result appears here',
  evHead:'Evidence for this answer · {n}', evHint:'Click a card to locate it in the source',
  evNone:'No citable evidence', refusedBadge:'Declined',
  evNoneText:'No passage scored above the threshold. The agent returned “not found in the document” instead of inventing a number.',
  traceEmpty:'Every tool the agent calls<br>shows up here in real time',
  toolCalls:'tool calls', toolTime:'tool time', outbound:'outbound',
  computed:'Computed', inputs:'inputs {x}', webSource:'Web source {x}', cannotVerify:'Not verifiable verbatim',
  missingItem:'Missing item · not a citation', verified:'Verified {n}', open:'Open',

  netTooltip:'Toggle web access', netOnTitle:'Enable web access for this task?',
  netOnDesc:'When enabled, the agent may search the web for information outside the document.',
  netBullet1:'Only <b>question keywords</b> are sent — never document text, tables, graph or file names',
  netBullet2:'Every outbound request is recorded in the egress log',
  netBullet3:'Web sources are marked <span class="cite web">W1</span> in orange, distinct from document citations',
  netBullet4:'Applies to this task only; new tasks start offline',
  cancel:'Cancel', enableNet:'Enable web', netEnabled:'Web access enabled for this task', netDisabled:'Back to offline mode',
  auditTitle:'Egress log', auditAll:' (all tasks)', auditHintAny:'Everything that left this machine. No document content was sent.',
  auditHintNone:'Nothing has left this machine. Documents, index, graph and conversations stay local.',
  thTime:'Time', thTask:'Task', thDest:'Destination', thPayload:'Sent', thHasDoc:'Doc content', no:'No', ok:'OK',
  busyWait:'Please wait for the current generation to finish', pageMissing:'The demo includes only some pages',
  libSoon:'Library: not available in the demo', soon:'Not available in the demo', demoLink:'Demo data — no real link',
  modelFixed:'The demo always uses the local model', copyDone:'Copied (with citation numbers)',
  addDocTip:'Add a document first: click <b>＋</b> left of the input, or pick a sample document.',
  uploadTip:'Real parsing is not wired up, so uploaded files cannot be answered. Create a task and pick a sample document instead.',
  onlyPreset:'The demo answers a few preset questions. Try:',
  uploadDone:'Finished the local parsing walkthrough for <b>{name}</b>.<br>Real parsing is not wired up; use one of the four sample documents for the full experience.',
  newTaskName:'New task {n}', now:'just now', today:'today', yesterday:'yesterday',

  calcTip:'Computed · numexpr', webTip:'Web source · {title}', citeTip:'Page {page} · {loc}',
  clickEvidence:'Click to open the evidence card', clickSource:'Click to highlight it in the source',
  egressSuffix:' (web on)', langZh:'中', langEn:'EN'
}
};

/* 文档领域 / 结构类型 / 实体类型的英文名（数据里保持中文键，显示时映射） */
const DOMAIN_EN = { '论文':'Paper', '教科书':'Textbook', '金融财报':'Financial report', '法律文件':'Legal document' };
const TYPE_EN = {
  '概念':'Concept','方法':'Method','数据集':'Dataset','指标':'Metric','结论':'Finding','局限':'Limitation',
  '文档':'Document','章节':'Section','图表':'Figure','实体':'Entity',
  '定理':'Theorem','数据结构':'Structure','机构':'Organization','业务':'Business','风险':'Risk',
  '主体':'Party','金额':'Amount','义务':'Obligation','违约':'Breach','期限':'Term','条款':'Clause',
  '章':'Chapter','节':'Section','表':'Table','图':'Figure','公式':'Formula','定义':'Definition',
  '算法':'Algorithm','例题':'Example','习题':'Exercise'
};

function t(key, vars){
  let s = (UI[LANG] && UI[LANG][key]) || (UI.zh[key]) || key;
  if (vars) for (const k in vars) s = s.replace(new RegExp('\\{' + k + '\\}', 'g'), vars[k]);
  return s;
}
const domName = d => LANG === 'en' ? (DOMAIN_EN[d.domain] || d.domain) : d.domain;
const typeName = x => LANG === 'en' ? (TYPE_EN[x] || x) : x;
const NODES = () => LANG === 'zh' ? DOCS : DOCS_EN;
const setLang = l => { LANG = l; try { localStorage.setItem('docagent.lang', l); } catch (e) {} };
