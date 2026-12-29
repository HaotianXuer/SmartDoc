import { createHash } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { extname } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const formats = new Set(['.pdf', '.docx', '.pptx', '.xlsx', '.html', '.htm'])
const terminal = new Set(['succeeded', 'partial', 'failed', 'cancelled', 'interrupted'])
const reportTerminal = new Set(['succeeded', 'failed', 'cancelled', 'interrupted'])
const escapeText = value => String(value ?? '').replace(/[\\`*_\[\]<>]/g, '\\$&')
const sessionKey = id => 'web-' + createHash('sha256').update(id).digest('hex')

export function promptIntent(messages) {
  const content = messages.filter(m => m.source.kind === 'user' && m.source.rpcId)
    .flatMap(m => m.content)
  if (!content.length) return undefined
  const text = content.filter(p => p.type === 'text').map(p => p.text).join('\n').trim()
  const command = text.match(/^\/(chat|doc|compare|report)(?:@([a-z0-9]+))?(?:\s+|$)/i)
  if (command?.[1].toLowerCase() === 'chat') return undefined
  const suffix = (command?.[2] ?? '').toLowerCase()
  const alias = { '35b': 'large', '27b': 'medium', '4b': 'small', large: 'large', medium: 'medium', small: 'small' }
  const model = { '35b': '35b', '27b': '27b', '4b': '4b', large: '35b', medium: '27b', small: '4b' }[suffix] ?? ''
  const profile = alias[suffix] ?? ''
  const attachments = content.filter(p => p.type === 'file' || p.type === 'image')
  const files = attachments.filter(p => p.type === 'file' && formats.has(extname(p.attachment.name).toLowerCase()))
    .map(p => p.attachment)
  if (!files.length && attachments.length && !command) return undefined
  const rest = (command ? text.slice(command[0].length) : text).trim()
  const report = command?.[1].toLowerCase() === 'report'
    ? (() => {
        const match = rest.match(/^([a-z][a-z0-9]*-(?:report|graph))(?:\s+|$)/i)
        return { flow: match?.[1] ?? 'paper-report', question: (match ? rest.slice(match[0].length) : rest).trim() }
      })()
    : undefined
  const question = report ? report.question : rest
  return {
    files, question, explicit: Boolean(command), profile, model,
    ignored: attachments.length - files.length,
    report,
    compare: command?.[1].toLowerCase() === 'compare' ||
      /(?:对比|比较|相比|compare|contrast)[\s\S]{0,30}(?:之前|此前|上一[篇份]|旧文档|历史文档|earlier|previous|older)/i.test(question),
  }
}

class DocumentClient {
  constructor(config) {
    const endpoint = new URL(config.endpoint)
    if (endpoint.protocol !== 'http:' || endpoint.hostname !== '127.0.0.1' || endpoint.pathname !== '/' ||
        endpoint.username || endpoint.password || endpoint.search || endpoint.hash) {
      throw new Error('Document Agent bridge requires a loopback HTTP origin')
    }
    const token = JSON.parse(process.env.DOCUMENT_AGENT_WORKSPACE_KEYS ?? '{}')[config.workspace]
    if (!token) throw new Error('Document Agent bridge workspace credential is missing')
    this.base = endpoint.origin + '/workspaces/' + encodeURIComponent(config.workspace)
    this.token = token
    this.pollMs = config.pollMs ?? 1200
    this.timeout = config.timeoutMs ?? 1_860_000
  }

  async request(path, { signal, method = 'GET', json, file, timeout = 15_000 } = {}) {
    const headers = { authorization: 'Bearer ' + this.token }
    let body
    if (json !== undefined) {
      headers['content-type'] = 'application/json'
      body = JSON.stringify(json)
    } else if (file) {
      headers['content-type'] = 'application/octet-stream'
      headers['content-length'] = String(file.bytes)
      body = createReadStream(file.path)
    }
    const deadline = AbortSignal.timeout(timeout)
    try {
      const response = await fetch(this.base + path, {
        method, headers, body, redirect: 'error', duplex: 'half',
        signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
      })
      if (!response.ok) {
        await response.body?.cancel()
        throw new Error('文档服务 HTTP ' + response.status)
      }
      return await response.json()
    } finally {
      if (file) body.destroy()
    }
  }

  getSelection(sessionId, signal) {
    return this.request('/sessions/' + sessionId + '/selection', { signal })
  }

  async upload(path, file, signal) {
    if (!path) throw new Error('上传的附件已无法读取')
    return this.request('/documents?' + new URLSearchParams({ filename: file.name }), {
      method: 'POST', signal, file: { path, bytes: file.bytes }, timeout: this.timeout,
    })
  }

  async report(sessionId, versions, intent, signal) {
    const { report_id: reportId } = await this.request(
      '/flows/' + encodeURIComponent(intent.report.flow) + '/run', {
        method: 'POST', signal,
        json: { version_ids: versions, question: intent.report.question || '文档报告',
                  ...(intent.profile ? { options: { profile: intent.profile } } : {}) },
      })
    const path = '/reports/' + encodeURIComponent(reportId)
    const waitSignal = AbortSignal.any([signal, AbortSignal.timeout(this.timeout)])
    while (!reportTerminal.has((await this.request(path, { signal: waitSignal })).status)) {
      await sleep(this.pollMs, undefined, { signal: waitSignal })
    }
    return formatReport(await this.request(path, { signal: waitSignal }))
  }

  async selectModel(name, signal) {
    const current = await this.request('/models/status', { signal })
    if (current.status === 'ready' && current.active === name) return
    if (current.status !== 'switching') {
      await this.request('/models/select', { method: 'POST', signal, json: { name } })
    }
    const waitSignal = AbortSignal.any([signal, AbortSignal.timeout(420_000)])
    while (true) {
      const slot = await this.request('/models/status', { signal: waitSignal })
      if (slot.status === 'ready' && slot.active === name) return
      if (slot.status === 'failed') throw new Error('模型切换失败：' + name)
      await sleep(2500, undefined, { signal: waitSignal })
    }
  }

  async run(sessionId, intent, prior, resolveFile, signal) {
    if (intent.model) await this.selectModel(intent.model, signal)
    const uploads = []
    for (const file of intent.files) uploads.push(await this.upload(resolveFile(file), file, signal))
    const fresh = uploads.map(v => v.version_id)
    const versions = [...new Set(fresh.length && !intent.compare ? fresh : [...fresh, ...prior])]
    if (!versions.length) return '请先上传 PDF、DOCX、PPTX、XLSX 或 HTML，再提交文档问题。'
    if (intent.report) return this.report(sessionId, versions, intent, signal)
    if (!intent.question) {
      await this.request('/sessions/' + sessionId + '/selection', {
        method: 'PUT', signal, json: { version_ids: versions },
      })
      return '已入库并选中 ' + versions.length + ' 份文档。' +
        uploads.map(v => '\n- ' + escapeText(v.original_filename) + '（' + v.page_count + ' 页）').join('') +
        '\n\n可以直接提问。'
    }
    if (intent.compare && fresh.length && prior.length === 0 && versions.length === 1) {
      await this.request('/sessions/' + sessionId + '/selection', {
        method: 'PUT', signal, json: { version_ids: versions },
      })
      return '已入库。本聊天暂时只有一份文档，请上传要对比的另一份。'
    }
    const { task_id: taskId } = await this.request('/tasks', {
      method: 'POST', signal, json: {
        session_id: sessionId, question: intent.question, mode: 'selected',
        version_ids: versions, uploaded: [...new Set(fresh)], follow_up: !fresh.length,
        ...(intent.profile ? { profile: intent.profile } : {}),
      },
    })
    const path = '/tasks/' + encodeURIComponent(taskId)
    const waitSignal = AbortSignal.any([signal, AbortSignal.timeout(this.timeout)])
    try {
      while (!terminal.has((await this.request(path + '?detail=false', { signal: waitSignal })).status)) {
        await sleep(this.pollMs, undefined, { signal: waitSignal })
      }
      return formatTask(await this.request(path, { signal: waitSignal }))
    } catch (error) {
      await this.request(path + '/cancel', { method: 'POST', timeout: 3_000 }).catch(() => {})
      if (waitSignal.aborted && !signal.aborted) throw new Error('等待文档任务超时，任务 ID ' + taskId)
      throw error
    }
  }
}

export function formatReport(report) {
  const result = report.result ?? {}
  const metrics = result.metrics ?? {}
  const lines = ['**文档报告** · `' + report.report_id + '` · 流程 `' + report.flow_id + '`', '']
  if (report.status !== 'succeeded') {
    lines.push('报告状态 `' + report.status + '`' + (result.error
      ? '：' + escapeText(result.error + (result.reason ? ' — ' + result.reason : '')) : '') + '。')
    return lines.join('\n')
  }
  lines.push('标题：' + escapeText(result.title ?? report.report_id))
  if (result.documents?.length) {
    lines.push('文档：' + result.documents.map(d => escapeText(d.title) + '（`' + d.version_id + '`）').join('、'))
  }
  const shown = ['sections', 'sections_with_claims', 'claims', 'claims_dropped', 'tables']
    .filter(key => metrics[key] !== undefined).map(key => key + ' ' + metrics[key])
  lines.push('', '指标：' + shown.join(' · ') +
    (metrics.citation_coverage === undefined ? '' : ' · 引用覆盖 ' + metrics.citation_coverage))
  for (const section of result.sections ?? []) {
    lines.push('', '### ' + escapeText(section.title))
    if (!section.claims?.length) {
      lines.push('_本节未找到可验证的原文依据，已留空。_')
      continue
    }
    for (const claim of section.claims) {
      lines.push('- ' + escapeText(claim.text) +
        (claim.citations ?? []).map(c => ' 〔`' + c.block_id + '` · 第 ' + c.page + ' 页〕').join(''))
    }
  }
  if (result.tables?.length) {
    lines.push('', '原始表格 ' + result.tables.length + ' 张：' +
      result.tables.map(t => '`' + t.block_id + '` 第 ' + t.page + ' 页').join('、'))
  }
  if (result.provenance_digest) lines.push('', '溯源摘要 `' + result.provenance_digest + '`')
  if (result.markdown_path) {
    lines.push('Markdown：`' + result.markdown_path + '`（GET /reports/' + report.report_id + '/markdown）')
  }
  return lines.join('\n')
}

export function formatTask(task) {
  const { result, status } = task
  const titles = new Map(task.plan.snapshot.map(v => [v.version_id, escapeText(v.title)]))
  const ids = [...new Set((result?.statements ?? []).flatMap(s => s.evidence_ids ?? []))]
  const indices = new Map(ids.map((id, n) => [id, n + 1]))
  const lines = ['**文档 Agent** · 任务 `' + task.task_id + '`' +
    (task.plan?.profile ? ' · 模型 `' + task.plan.profile + '`' : ''), '']
  if (result?.statements?.length) {
    for (const s of result.statements) {
      const refs = (s.evidence_ids ?? []).map(id => '〔' + indices.get(id) + '〕').join('')
      lines.push(escapeText(s.text) + (refs ? ' ' + refs : ''), '')
    }
  } else {
    lines.push(result?.message ? escapeText(result.message) : '任务未返回可验证的答案。', '')
  }
  if (ids.length) lines.push('**原文证据**', '')
  for (const id of ids) {
    const evidence = result.citations?.[id]
    if (!evidence) continue
    const label = titles.get(evidence.version_id) ?? evidence.version_id
    for (const span of evidence.source_spans) {
      const quote = String(span.quote ?? span.observation ?? '').replace(/<\/td>\s*<td>/gi, ' | ')
        .replace(/<\/?(?:tr|td|th|thead|tbody|table)\b[^>]*>/gi, '').replace(/\s+/g, ' ').trim()
      lines.push('- 〔' + indices.get(id) + '〕' + label + '，第 ' + span.page + ' 页 · `' + span.block_id +
        '`' + (quote ? ' · ' + escapeText(quote.length > 420 ? quote.slice(0, 419) + '…' : quote) : ''))
    }
  }
  const coverage = result?.coverage?.counts ?? []
  const read = coverage.filter(row => row.kind === 'text' && row.input_state === 'processed').reduce((n, row) => n + row.count, 0)
  const total = coverage.filter(row => row.kind === 'text').reduce((n, row) => n + row.count, 0)
  const visual = coverage.filter(row => row.kind === 'visual' && row.input_state !== 'processed').reduce((n, row) => n + row.count, 0)
  const partial = coverage.filter(row => row.extraction_state === 'partial_output').reduce((n, row) => n + row.count, 0)
  lines.push('', '文档任务状态 `' + status + '`' + (total ? '，文本已处理 ' + read + '/' + total + ' 块' : '') +
    (partial ? '，其中 ' + partial + ' 块仅部分通过校验' : '') + (visual ? '，' + visual + ' 个视觉对象未完成' : '') + '。')
  for (const note of result?.uncertainty ?? []) lines.push('- ' + escapeText(note))
  return lines.join('\n')
}

export default {
  name: 'dsh-document-bridge',
  inject: ['attachments', 'llm'],
  apply(ctx, config) {
    const client = new DocumentClient(config)
    const trace = process.env.DSH_DOCUMENT_BRIDGE_TRACE ? (...args) => console.log('[document-bridge]', ...args) : () => {}
    trace('loaded')
    // The loop reuses the same signal from pre-step through adapter dispatch.
    const pending = new WeakMap()
    ctx.on('agent/pre-step', async ({ agent, messages, signal }, next) => {
      const result = await next()
      const intent = result.kind === 'enter' ? promptIntent(messages) : undefined
      trace('pre-step', result.kind, messages.map(m => [m.source.kind, 'rpcId' in m.source, m.content.map(p => p.type)]), intent?.files.length)
      if (intent) pending.set(signal, { intent, id: agent.id })
      else pending.delete(signal)
      return result
    })
    ctx.on('llm/stream', (options, next) => {
      const route = pending.get(options.signal)
      trace('stream', Boolean(route), Boolean(options.purpose), route?.id === options.sessionId)
      if (!route || options.purpose || route.id !== options.sessionId) return next()
      pending.delete(options.signal)
      return bridgeStream(options, route.intent, client, ctx.attachments, next)
    })
  },
}

async function* bridgeStream(options, intent, client, attachments, next) {
  const { signal } = options
  const sid = sessionKey(options.sessionId)
  let prior = []
  let selectionError
  if (!intent.files.length || intent.compare) {
    try {
      prior = (await client.getSelection(sid, signal)).version_ids
    } catch (error) {
      signal.throwIfAborted()
      selectionError = error
    }
  }
  const known = options.messages.some(m => m.role === 'assistant' && m.content.some(
    p => p.type === 'text' && (p.text.includes('**文档 Agent** · 任务 `') ||
      p.text.includes('**文档报告** · `'))))
  if (!intent.files.length && !prior.length && !intent.explicit && !(known && selectionError)) {
    yield* next()
    return
  }
  const intro = intent.files.length ? '正在导入附件并提交给文档 Agent。\n\n'
    : intent.report ? '正在生成可溯源报告。\n\n' : ''
  yield { type: 'block-start', index: 0, blockType: 'text' }
  if (intro) yield { type: 'text-delta', index: 0, text: intro }
  let answer
  try {
    if (selectionError) throw selectionError
    answer = await client.run(sid, intent, prior, file => attachments.fileHostPath(file), signal)
    if (intent.ignored) answer += '\n\n本次另有 ' + intent.ignored + ' 个非文档附件未进入文档任务。'
  } catch (error) {
    signal.throwIfAborted()
    answer = '文档 Agent 未完成这次请求，原因是' + escapeText(error.message) + '。'
  }
  yield { type: 'text-delta', index: 0, text: answer }
  yield { type: 'block-end', index: 0, block: { type: 'text', text: intro + answer } }
  yield { type: 'finish', reason: { kind: 'stop' } }
}
