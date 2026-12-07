"""Large-data-volume experiment for the XML conversation library.

Builds a synthetic store up to the given XML byte target, then measures list,
scan search, index rebuild, indexed search and resident memory. The assignment
sets 10 GB as the maximum dataset size; use a small target for smoke tests.
"""
import argparse
import json
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conversation_store import ConversationLibrary  # noqa: E402
from generate_dataset import build_dataset  # noqa: E402


def timed(callable_):
    started = time.perf_counter()
    value = callable_()
    return round(time.perf_counter() - started, 3), value


def store_bytes(root):
    return sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", default=str(Path(__file__).parent / "data" / "scale"))
    parser.add_argument("--target-bytes", type=int, default=10 * 1024 ** 3)
    parser.add_argument("--mode", choices=("api", "direct"), default="direct")
    parser.add_argument("--query", default="transaction")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--json", default=str(Path(__file__).parent / "results" / "scale.json"))
    args = parser.parse_args()

    store = Path(args.store).expanduser().resolve()
    report = {"target_bytes": args.target_bytes, "mode": args.mode, "query": args.query}

    if not args.skip_build:
        report["build"] = build_dataset(store, args.target_bytes, args.mode)
    report["store_bytes"] = store_bytes(store)

    library = ConversationLibrary(store)
    seconds, first_page = timed(lambda: library.list_conversations(limit=50))
    report["list_first_page_seconds"] = seconds
    report["list_first_page_items"] = len(first_page.items)

    seconds, scan = timed(lambda: library.search(args.query, scope="all", limit=50, strategy="scan"))
    report["scan_search_seconds"] = seconds
    report["scan_hits"] = len(scan.items)

    seconds, index = timed(library.rebuild_search_index)
    report["index_rebuild_seconds"] = seconds
    report["index_metrics"] = {
        "document_count": index.document_count,
        "posting_count": index.posting_count,
        "bytes_written": index.bytes_written,
        "sort_buffer_peak_bytes": index.sort_buffer_peak_bytes,
        "initial_run_count": index.initial_run_count,
        "max_merge_inputs": index.max_merge_inputs,
    }

    seconds, indexed = timed(lambda: library.search(args.query, scope="all", limit=50, strategy="indexed"))
    report["indexed_search_seconds"] = seconds
    report["indexed_hits"] = len(indexed.items)
    report["index_strategy_used"] = indexed.strategy_used
    report["index_fallback_reason"] = indexed.fallback_reason
    report["status"] = library.get_search_index_status().valid
    report["max_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report["passed"] = (report["status"] and indexed.strategy_used == "indexed" and
                        len(indexed.items) == len(scan.items))

    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
