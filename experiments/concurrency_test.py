"""Multi-process correctness experiment for the XML conversation library.

Each worker owns a set of conversations and performs create/append/search calls.
All workers also race to extend one shared conversation; exactly one call may win,
which verifies that expected_endpoint_id rejects stale context under concurrency.
"""
import argparse
import json
import multiprocessing as mp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conversation_store import ConversationLibrary  # noqa: E402


def worker(task):
    wid, ops, store = task
    library = ConversationLibrary(store)
    stats = {"worker": wid, "created": 0, "appended": 0, "searches": 0,
             "errors": [], "shared_wins": 0, "conflicts": 0}
    for i in range(ops):
        cid = "c-%03d-%04d" % (wid, i)
        uid = "u-%03d-%04d" % (wid, i)
        aid = "a-%03d-%04d" % (wid, i)
        try:
            library.create_conversation(cid, "Worker %d conversation %d" % (wid, i))
            stats["created"] += 1
            library.append_user_message(cid, uid, "concurrency transaction xml", expected_endpoint_id=None)
            library.append_assistant_response(cid, aid, "atomic response", expected_endpoint_id=uid)
            stats["appended"] += 1
            if i % 10 == 0:
                library.search("transaction", scope="all", limit=5)
                stats["searches"] += 1
        except Exception as exc:
            stats["errors"].append("%s: %s" % (type(exc).__name__, exc))
    try:
        library.append_user_message("shared", "winner-%03d" % wid, "race",
                                    expected_endpoint_id=None)
        stats["shared_wins"] += 1
    except Exception as exc:
        if "ContextConflict" in type(exc).__name__:
            stats["conflicts"] += 1
        else:
            stats["errors"].append("shared: %s: %s" % (type(exc).__name__, exc))
    return stats


def verify(store, expected):
    library = ConversationLibrary(store)
    cursor = None
    seen = 0
    while True:
        page = library.list_conversations(limit=1000, cursor=cursor)
        seen += len(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    valid = 0
    for summary in library.list_conversations(limit=1000).items:
        library.get_conversation(summary.id).validate()
        valid += 1
    return seen, valid, expected == seen


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", default=str(Path(__file__).parent / "data" / "concurrency"))
    parser.add_argument("--processes", type=int, default=8)
    parser.add_argument("--ops", type=int, default=100)
    parser.add_argument("--json", default=str(Path(__file__).parent / "results" / "concurrency.json"))
    args = parser.parse_args()

    store = Path(args.store).expanduser().resolve()
    if store.exists():
        for child in store.iterdir():
            if child.is_dir():
                import shutil
                shutil.rmtree(child)
            else:
                child.unlink()
    store.mkdir(parents=True, exist_ok=True)
    library = ConversationLibrary(store)
    library.create_conversation("shared", "Shared endpoint")

    tasks = [(i, args.ops, str(store)) for i in range(args.processes)]
    started = time.perf_counter()
    with mp.Pool(processes=args.processes) as pool:
        results = pool.map(worker, tasks)
    elapsed = time.perf_counter() - started

    total_created = sum(r["created"] for r in results)
    total_appended = sum(r["appended"] for r in results)
    shared_wins = sum(r["shared_wins"] for r in results)
    conflicts = sum(r["conflicts"] for r in results)
    errors = [e for r in results for e in r["errors"]]
    seen, valid, count_ok = verify(store, expected=total_created + 1)
    report = {
        "processes": args.processes,
        "ops_per_process": args.ops,
        "seconds": round(elapsed, 3),
        "conversations_created": total_created,
        "conversations_appended": total_appended,
        "conversations_visible": seen,
        "records_validated": valid,
        "count_matches": count_ok,
        "shared_endpoint_wins": shared_wins,
        "shared_endpoint_conflicts": conflicts,
        "errors": errors[:20],
        "error_count": len(errors),
        "passed": count_ok and shared_wins == 1 and not errors,
    }
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
