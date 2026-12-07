# SOE-CW2: conversation-context XML library and demonstration layer

This repository contains the submission package for SOE206TC Assessment 002. It combines the core XML conversation library with a Chrome demonstration layer, an English project website, report skeletons and reproducible experiments.

## Contents

| Path | Description |
|---|---|
| `src/conversation_store/` | Production library. Public entry point: `ConversationLibrary`. |
| `docs/public-api.md` | Complete public method inventory (FR01-FR12). |
| `docs/deployment-and-errors.md` | Deployment limits, error taxonomy and transaction semantics. |
| `docs/fr_traceability_matrix.md` | DeepSeek page operations mapped to library methods. |
| `docs/literature_review_outline.md` | Skeleton and verification checklist for Component 1. |
| `extension/` | Chrome MV3 extension: content script, service worker and side panel. |
| `bridge/server.py` | Local HTTP bridge that invokes the real library from the extension. |
| `site/index.html` | English project website with extension download link. |
| `experiments/` | Multi-process and large-data-volume experiment scripts. |
| `dist/` | Packaged Chrome extension archive. |

## Quick start

    python -m pip install -e .
    python bridge/server.py

Load the unpacked `extension/` directory in `chrome://extensions` with Developer mode enabled, then open the side panel on `chat.deepseek.com`.

## Website

`site/index.html` is a standalone English landing page. For local preview:

    python -m http.server 8000 --directory site

The download button points to `dist/soe-cw2-extension.zip` in this repository.

## Experiments

    python experiments/concurrency_test.py --processes 8 --ops 100
    python experiments/scale_test.py --target-bytes 1048576

See `experiments/README.md` for the full 10 GB command and interpretation notes.

## Scope and limitations

The library manages externally supplied conversation data. It does not run a model, host public sharing links, upload files or search the web. Transactions are guaranteed for cooperating processes on a local macOS filesystem; power-loss and OS-crash durability are not claimed. The search index is rebuildable derived data.

AI tools were used in the preparation of these materials. Full tool names, versions, access dates, roles and reflections must be recorded in the submitted report's AI disclosure section.
