# Experiments

These scripts produce the evidence required by Component 3 of the assignment. They use mock data only, as permitted. The library requires macOS and Python 3.11+ with `lxml>=6.1,<7`.

Install from the repository root:

    python -m pip install -e .

## 1. Correctness under multi-process access

    python experiments/concurrency_test.py --processes 8 --ops 100

Each process creates its own conversations, appends a user message and an assistant response, and runs searches. All processes also race to append to one shared conversation; exactly one call may succeed because `expected_endpoint_id` rejects stale context. The script verifies that every created conversation is visible afterwards and that each record still validates. JSON output: `experiments/results/concurrency.json`.

## 2. Large data volume

Quick smoke test (1 MB of XML):

    python experiments/scale_test.py --target-bytes 1048576

Full test required by the assignment (10 GB of XML):

    python experiments/scale_test.py --target-bytes 10737418240

`generate_dataset.py` supports two modes. `direct` writes schema-valid XML files straight into the hashed store layout and is intended for bulk scale generation. `api` writes every record through `ConversationLibrary` and is intended for smaller, realistic correctness checks. Both use a fixed random seed.

The scale report records build time, store size, first-page listing latency, scan search latency, index rebuild time, index metrics, indexed search latency, index validity and peak resident memory. JSON output: `experiments/results/scale.json`.

## Interpreting the results in the report

- The 10 GB ceiling is the assignment's stated test maximum, not a claim about production capacity.
- `list_conversations` performs a full scan of record summaries before applying cursor pagination. Report its measured latency honestly and discuss an index-backed listing as future work.
- `rebuild_search_index` holds an exclusive lock for the whole rebuild. Report the duration and describe it as a maintenance operation.
- Peak memory is reported from `resource.getrusage`; on macOS the value is in bytes, on Linux it is in kilobytes.
- The index is derived data: `ready.xml` is revoked on relevant commits and verified by checksum before use.
