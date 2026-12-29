"""Document Agent service and existing PaperWeave corpus import."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ingestion import Ingestion, PaperWeave, read_json
from .model import LocalTokenizer, Settings
from .storage import Store, contained


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8791)
    imported = commands.add_parser("import-corpus")
    imported.add_argument("corpus", type=Path)
    imported.add_argument("--workspace", required=True)
    imported.add_argument("--paper-id", action="append", default=[])
    args = parser.parse_args()
    config = Settings.load(args.config)
    if args.command == "serve":
        import uvicorn
        from .api import create_app

        uvicorn.run(create_app(config), host="127.0.0.1", port=args.port, workers=1)
        return
    tokenizer = LocalTokenizer(config.tokenizer_path, config.template_kwargs)
    ingestion = Ingestion(Store(config.data_dir), tokenizer, PaperWeave(config))
    results = []
    for paper in sorted((args.corpus / "papers").glob("*/document.json")):
        meta = read_json(paper)
        if args.paper_id and meta["document_id"] not in args.paper_id:
            continue
        source = contained(args.corpus, meta["source_path"])
        version = ingestion.ingest(source, args.workspace, paper=paper.parent, corpus=args.corpus)
        results.append({key: version[key] for key in ("doc_id", "version_id", "title", "status", "issues")})
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
