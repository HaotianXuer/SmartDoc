// Host-rewrite front for DSH web behind the AutoDL port mapping.
// The mapping forwards Host without the public :8443 port, which defeats
// dsh's same-origin Origin check (browser sends Origin ...:8443). Re-add the
// port so the browser-trust fence sees matching authorities.
//
// Also serves the document-agent frontend under /docui/ and proxies /docapi/*
// to the document_agent service with the workspace Bearer injected server-side,
// so the browser never holds the token.
import http from 'node:http'
import net from 'node:net'
import fs from 'node:fs'
import path from 'node:path'

const LISTEN_HOST = process.env.DSH_FRONT_HOST || '127.0.0.1'
const LISTEN_PORT = Number(process.env.DSH_FRONT_PORT || 6006)
const UPSTREAM_HOST = process.env.DSH_UPSTREAM_HOST || '127.0.0.1'
const UPSTREAM_PORT = Number(process.env.DSH_UPSTREAM_PORT || 16007)
const HOST_HEADER = process.env.DSH_FRONT_HOST_HEADER || 'u114338-lggpixnr6uqwvdtyb5unknfbueiuepzu-85uh-429f3057.weste.seetacloud.com:8443'

const DOCUI_ROOT = process.env.DOCUI_ROOT || '/root/dsh/docui'
const DOCAPI_HOST = process.env.DOCAPI_HOST || '127.0.0.1'
const DOCAPI_PORT = Number(process.env.DOCAPI_PORT || 8791)
const DOCAPI_WORKSPACE = process.env.DOCAPI_WORKSPACE || 'web'

let docToken = process.env.DOCAGENT_TOKEN || ''
try {
  const keys = JSON.parse(process.env.DOCUMENT_AGENT_WORKSPACE_KEYS || '{}')
  if (keys && typeof keys === 'object' && keys[DOCAPI_WORKSPACE]) docToken = String(keys[DOCAPI_WORKSPACE])
} catch (_) { /* keep DOCAGENT_TOKEN fallback */ }

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
}

const HOP = new Set(['connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
  'te', 'trailer', 'transfer-encoding'])

function withHost(headers) {
  const out = {}
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === 'host') continue
    out[k] = v
  }
  out.host = HOST_HEADER
  return out
}

function forwardHeaders(headers) {
  const out = {}
  for (const [k, v] of Object.entries(headers)) {
    if (k.toLowerCase() === 'host') continue
    if (HOP.has(k.toLowerCase())) continue
    out[k] = v
  }
  out.host = HOST_HEADER
  return out
}

function send(res, status, type, body, extra) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(String(body ?? ''))
  res.writeHead(status, { 'content-type': type, 'content-length': buf.length, 'cache-control': 'no-store', ...(extra || {}) })
  res.end(buf)
}

function serveDocui(req, res) {
  if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, 'text/plain; charset=utf-8', 'method not allowed')
  let urlPath = req.url.split('?')[0] || ''
  try { urlPath = decodeURIComponent(urlPath) } catch (_) { return send(res, 400, 'text/plain; charset=utf-8', 'bad path') }
  if (urlPath === '/docui') { res.writeHead(302, { location: '/docui/' }); return res.end() }
  let rel = urlPath.slice('/docui'.length)
  if (rel === '' || rel === '/') rel = '/index.html'
  const root = path.resolve(DOCUI_ROOT)
  const full = path.resolve(root, '.' + rel)
  if (full !== root && !full.startsWith(root + path.sep)) return send(res, 403, 'text/plain; charset=utf-8', 'forbidden')
  fs.readFile(full, (err, buf) => {
    if (err) return send(res, 404, 'text/plain; charset=utf-8', 'not found')
    const type = MIME[path.extname(full).toLowerCase()] || 'application/octet-stream'
    if (req.method === 'HEAD') { res.writeHead(200, { 'content-type': type, 'content-length': buf.length }); return res.end() }
    send(res, 200, type, buf)
  })
}

function proxyDocApi(req, res) {
  const rest = req.url.replace(/^\/docapi/, '') || '/'
  const headers = {}
  for (const [k, v] of Object.entries(req.headers)) {
    const lk = k.toLowerCase()
    if (lk === 'host' || lk === 'authorization' || HOP.has(lk)) continue
    headers[k] = v
  }
  headers.host = DOCAPI_HOST + ':' + DOCAPI_PORT
  if (docToken) headers.authorization = 'Bearer ' + docToken

  const up = http.request({ host: DOCAPI_HOST, port: DOCAPI_PORT, method: req.method, path: rest, headers }, (upRes) => {
    const out = {}
    for (const [k, v] of Object.entries(upRes.headers)) {
      if (!HOP.has(k.toLowerCase())) out[k] = v
    }
    res.writeHead(upRes.statusCode || 502, out)
    upRes.pipe(res)
  })
  up.on('error', (err) => {
    console.error(new Date().toISOString(), 'docapi upstream error:', err.message)
    if (!res.headersSent) send(res, 502, 'application/json; charset=utf-8', JSON.stringify({ detail: 'document service unreachable' }))
    else res.end()
  })
  req.pipe(up)
}

const server = http.createServer((req, res) => {
  const p = (req.url || '/').split('?')[0]
  if (p === '/docui' || p.startsWith('/docui/')) return serveDocui(req, res)
  if (p === '/docapi' || p.startsWith('/docapi/')) return proxyDocApi(req, res)

  const up = http.request({
    host: UPSTREAM_HOST,
    port: UPSTREAM_PORT,
    method: req.method,
    path: req.url,
    headers: forwardHeaders(req.headers),
  }, (upRes) => {
    res.writeHead(upRes.statusCode || 502, upRes.headers)
    upRes.pipe(res)
  })
  up.on('error', (err) => {
    console.error(new Date().toISOString(), 'http upstream error:', err.message)
    if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain' })
    res.end('bad gateway')
  })
  req.pipe(up)
})

server.on('upgrade', (req, socket, head) => {
  const p = (req.url || '/').split('?')[0]
  if (p.startsWith('/docapi')) { socket.destroy(); return }
  const socket2 = socket
  socket2.setNoDelay(true)
  const up = net.connect(UPSTREAM_PORT, UPSTREAM_HOST, () => {
    up.setNoDelay(true)
    const headers = withHost(req.headers)
    let raw = `${req.method} ${req.url} HTTP/1.1\r\n`
    for (const [k, v] of Object.entries(headers)) {
      if (Array.isArray(v)) for (const item of v) raw += `${k}: ${item}\r\n`
      else if (v !== undefined) raw += `${k}: ${v}\r\n`
    }
    raw += '\r\n'
    up.write(raw)
    if (head && head.length) up.write(head)
    up.pipe(socket2)
    socket2.pipe(up)
  })
  up.on('error', (err) => {
    console.error(new Date().toISOString(), 'ws upstream error:', err.message)
    socket2.destroy()
  })
  socket2.on('error', () => up.destroy())
})

server.on('error', (err) => {
  console.error(new Date().toISOString(), 'front listener error:', err.message)
  process.exitCode = 1
})

server.listen(LISTEN_PORT, LISTEN_HOST, () => {
  console.log(new Date().toISOString(), `front ${LISTEN_HOST}:${LISTEN_PORT} -> dsh ${UPSTREAM_HOST}:${UPSTREAM_PORT} (host=${HOST_HEADER})`)
  console.log(new Date().toISOString(), `docui ${DOCUI_ROOT}  docapi -> ${DOCAPI_HOST}:${DOCAPI_PORT} (bearer=${docToken ? 'set' : 'unset'})`)
})