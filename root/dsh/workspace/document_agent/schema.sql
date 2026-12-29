CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, workspace TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS documents_workspace ON documents(workspace, archived);
CREATE TABLE IF NOT EXISTS versions (
  version_id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES documents,
  content_hash TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
  metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS versions_document ON versions(doc_id, created_at DESC);
CREATE TABLE IF NOT EXISTS sections (
  section_id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES versions,
  ordinal INTEGER NOT NULL, metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sections_version ON sections(version_id, ordinal);
CREATE TABLE IF NOT EXISTS blocks (
  block_id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES versions,
  ordinal INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, metadata TEXT NOT NULL,
  UNIQUE(version_id, ordinal)
);
CREATE TABLE IF NOT EXISTS assets (
  asset_id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES versions,
  block_id TEXT NOT NULL REFERENCES blocks, metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS assets_version ON assets(version_id);
CREATE TABLE IF NOT EXISTS sessions (
  workspace TEXT NOT NULL, session_id TEXT NOT NULL, metadata TEXT NOT NULL,
  PRIMARY KEY(workspace, session_id)
);
CREATE TABLE IF NOT EXISTS tasks (
  task_id TEXT PRIMARY KEY, workspace TEXT NOT NULL, session_id TEXT NOT NULL,
  status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  plan TEXT NOT NULL, result TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  task_id TEXT NOT NULL REFERENCES tasks, job_id TEXT NOT NULL, state TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 0, metadata TEXT NOT NULL,
  PRIMARY KEY(task_id, job_id)
);
CREATE TABLE IF NOT EXISTS coverage (
  task_id TEXT NOT NULL REFERENCES tasks, version_id TEXT NOT NULL REFERENCES versions,
  object_id TEXT NOT NULL, kind TEXT NOT NULL, input_state TEXT NOT NULL DEFAULT 'parsed',
  extraction_state TEXT NOT NULL DEFAULT 'pending', job_id TEXT, error TEXT,
  PRIMARY KEY(task_id, object_id)
);
CREATE TABLE IF NOT EXISTS evidence (
  task_id TEXT NOT NULL, job_id TEXT NOT NULL, evidence_id TEXT NOT NULL, metadata TEXT NOT NULL,
  PRIMARY KEY(task_id, evidence_id), FOREIGN KEY(task_id, job_id) REFERENCES jobs
);
CREATE TABLE IF NOT EXISTS evidence_cache (
  cache_key TEXT PRIMARY KEY, value TEXT NOT NULL
);
-- Additive extensions: audit trail, lightweight knowledge graph, reports, RSI metrics, retrieval index.
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, workspace TEXT NOT NULL, at TEXT NOT NULL,
  actor TEXT NOT NULL, action TEXT NOT NULL, object_type TEXT, object_id TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS audit_workspace ON audit_log(workspace, id DESC);
CREATE TABLE IF NOT EXISTS kg_nodes (
  node_id TEXT PRIMARY KEY, version_id TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
  label TEXT NOT NULL, value TEXT, metadata TEXT NOT NULL,
  UNIQUE(version_id, kind, key)
);
CREATE INDEX IF NOT EXISTS kg_nodes_version ON kg_nodes(version_id, kind);
CREATE TABLE IF NOT EXISTS kg_edges (
  edge_id TEXT PRIMARY KEY, version_id TEXT NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL,
  type TEXT NOT NULL, evidence_block_id TEXT, metadata TEXT NOT NULL,
  UNIQUE(version_id, src, type, dst, evidence_block_id)
);
CREATE INDEX IF NOT EXISTS kg_edges_version ON kg_edges(version_id, src);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, workspace TEXT NOT NULL, flow_id TEXT NOT NULL,
  status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  request TEXT NOT NULL, result TEXT
);
CREATE INDEX IF NOT EXISTS reports_workspace ON reports(workspace, created_at DESC);
CREATE TABLE IF NOT EXISTS metrics (
  id INTEGER PRIMARY KEY AUTOINCREMENT, workspace TEXT NOT NULL, flow_id TEXT NOT NULL,
  object_type TEXT NOT NULL, object_id TEXT NOT NULL, at TEXT NOT NULL, metrics TEXT NOT NULL,
  UNIQUE(flow_id, object_type, object_id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS blocks_fts USING fts5(
  block_id UNINDEXED, version_id UNINDEXED, text, tokenize='trigram'
);
