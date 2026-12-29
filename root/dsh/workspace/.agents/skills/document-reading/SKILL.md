---
name: document-reading
description: Use the local DSH Document Agent to upload, read, compare, and answer follow-up questions about user documents with original citations.
---

Use the Document Agent API described in `document_agent/README.md`. Uploads return immutable version IDs. When a question accompanies an upload, pass those version IDs as `uploaded`. Use `selected` with explicit document or version IDs when the user has specified documents. Use `current_and_history` for a new upload compared with the workspace history. Reuse the session ID for follow-ups and name the document scope when reporting results.

Submit one reading task and poll its status. The service builds shards, schedules reading, and verifies evidence. Report the final statements with their cited originals, document versions, and available pages. Report unresolved references and incomplete text, image, or parser coverage when surfaced. When a question depends on a missing fact, state that the task did not find verified evidence in the processed scope.
