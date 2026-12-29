"""Verifiable provenance manifests for answers and reports.

A manifest is a self-describing JSON object: every claim points to exact
original spans (block, page, byte range, quote), the document identity
(content hash, version, parser), and the generator identity (model id,
revision, flow).  `verify` re-checks quote integrity against the immutable
store and recomputes the digest, so a manifest can be handed to a third party
together with the original files.
"""
from __future__ import annotations

import hashlib

from .model import encode, fingerprint
from .storage import Missing

VERSION = 1


def document_refs(store, workspace, version_ids):
    refs = []
    for version_id in dict.fromkeys(version_ids):
        version = store.version(workspace, version_id, historical=True)
        refs.append({
            "doc_id": version["doc_id"], "version_id": version["version_id"],
            "title": version.get("title"), "content_hash": version.get("content_hash"),
            "parser_version": version.get("parser_version"), "page_count": version.get("page_count"),
        })
    return refs


def check_citation(store, workspace, citation):
    version_id = citation.get("version_id")
    block_id = citation.get("block_id")
    if not version_id or not block_id:
        return {**citation, "quote_verified": False, "reason": "citation is incomplete"}
    try:
        block = store.block(workspace, version_id, block_id, historical=True)
    except Missing:
        return {**citation, "quote_verified": False, "reason": "cited block is unavailable"}
    quote = citation.get("quote") or ""
    start, end = citation.get("start"), citation.get("end")
    verified = bool(quote) and isinstance(start, int) and isinstance(end, int) \
        and block["text"][start:end] == quote
    if not verified and quote:
        position = block["text"].find(quote)
        if position >= 0:
            start, end, verified = position, position + len(quote), True
    return {**citation, "page": citation.get("page") or block.get("page"),
            "start": start, "end": end, "quote_verified": verified,
            **({} if verified else {"reason": "quote does not match the original span"})}


def build_manifest(*, object_type, object_id, workspace, documents, generator, claims):
    manifest = {
        "manifest_version": VERSION, "object_type": object_type, "object_id": object_id,
        "workspace": workspace, "documents": documents, "generator": generator,
        "claims": claims,
    }
    checked = [claim for claim in claims if claim.get("citations")]
    verified = [claim for claim in checked if all(c.get("quote_verified") for c in claim["citations"])]
    manifest["checks_digest"] = "sha256:" + hashlib.sha256(encode(manifest).encode()).hexdigest()
    manifest["checks"] = {
        "claims": len(claims), "claims_with_citations": len(checked),
        "quote_integrity": all(c.get("quote_verified") for claim in checked for c in claim["citations"]),
        "verified": len(verified),
        "unsupported": [claim.get("claim_id") for claim in claims if claim not in verified],
    }
    return manifest


def from_task(store, workspace, task):
    """Build a manifest for a completed document-reading task."""
    result = task.get("result") or {}
    snapshot = (task.get("plan") or {}).get("snapshot") or result.get("document_snapshot") or []
    documents = document_refs(store, workspace, [v["version_id"] for v in snapshot])
    citations = result.get("citations") or {}
    claims = []
    for index, statement in enumerate(result.get("statements") or []):
        cited = []
        for evidence_id in statement.get("evidence_ids") or []:
            evidence = citations.get(evidence_id)
            if not evidence:
                continue
            for span in evidence.get("source_spans") or []:
                cited.append(check_citation(store, workspace, {
                    "evidence_id": evidence_id, "version_id": evidence.get("version_id"),
                    "block_id": span.get("block_id"), "page": span.get("page"),
                    "start": span.get("start"), "end": span.get("end"),
                    "quote": span.get("quote") or span.get("observation"),
                }))
        claims.append({"claim_id": f"c{index + 1}", "text": statement.get("text"),
                       "type": statement.get("type"), "citations": cited})
    generator = {"model_id": None, "flow_id": "qa", "method": "document_reading_task"}
    return build_manifest(object_type="task", object_id=task["task_id"], workspace=workspace,
                          documents=documents, generator=generator, claims=claims)


def verify(store, workspace, manifest):
    """Re-check every citation against the immutable store; never trust the file.

    Works on a copy: the caller's manifest (and its digest inputs) stay intact.
    """
    import copy

    checked = 0
    failures = []
    working = copy.deepcopy(manifest)
    for claim in working.get("claims") or []:
        for index, citation in enumerate(claim.get("citations") or []):
            checked += 1
            result = check_citation(store, workspace, citation)
            claim["citations"][index] = result
            if not result["quote_verified"]:
                failures.append({"claim_id": claim.get("claim_id"), "citation": index,
                                 "reason": result.get("reason")})
    copy_manifest = {key: value for key, value in manifest.items() if key != "checks_digest"}
    copy_manifest.pop("checks", None)
    digest = "sha256:" + hashlib.sha256(encode(copy_manifest).encode()).hexdigest()
    return {"valid_digest": digest == manifest.get("checks_digest"),
            "citations_checked": checked, "failures": failures,
            "passed": digest == manifest.get("checks_digest") and not failures}