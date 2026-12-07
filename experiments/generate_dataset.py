"""Generate synthetic XML conversation data for scale experiments.

Two modes:
  api    - every record is written through ConversationLibrary (realistic, slower)
  direct - valid XML files are written straight to the hashed store layout (fast, bulk only)

The assignment permits mock data. The default 10 GB target matches its test ceiling.
"""
import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conversation_store import Conversation, ConversationLibrary, MessageNode  # noqa: E402
from conversation_store.models import utc_now  # noqa: E402
from conversation_store.xml_codec import to_xml  # noqa: E402

WORDS = (
    "transaction journal schema xml branch version commit recovery index shard "
    "conversation context message response metadata attachment sharing export "
    "concurrency isolation durability atomic consistent search substring trigram "
    "prototype library interface validation record snapshot cursor merge sort "
).split()


def make_conversation(index, rng, turns):
    now = utc_now()
    conv = Conversation(id="gen-%08d" % index, title="Generated conversation %d" % index,
                        created_at=now, updated_at=now)
    parent = None
    for turn in range(turns):
        uid = "u-%08d-%03d" % (index, turn)
        aid = "a-%08d-%03d" % (index, turn)
        user_text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(18, 40)))
        assistant_text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(24, 55)))
        conv.add_message(MessageNode(uid, "user", user_text, parent, utc_now()))
        conv.add_message(MessageNode(aid, "assistant", assistant_text, uid, utc_now(),
                                     state="completed", response_revision=0))
        parent = aid
    return conv


def build_dataset(store, target_bytes, mode="direct", seed=2060, turns=3):
    store = Path(store).expanduser().resolve()
    store.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    written = 0
    count = 0
    started = time.perf_counter()
    library = ConversationLibrary(store) if mode == "api" else None

    while written < target_bytes:
        conv = make_conversation(count, rng, turns)
        payload = to_xml(conv)
        if mode == "api":
            library.create_conversation(conv.id, conv.title)
            current = None
            for message in conv.messages:
                if message.role == "user":
                    library.append_user_message(conv.id, message.id, message.content,
                                                expected_endpoint_id=current,
                                                attachment_ids=message.attachment_ids)
                else:
                    library.append_assistant_response(conv.id, message.id, message.content,
                                                      expected_endpoint_id=current,
                                                      metadata=message.metadata)
                current = message.id
        else:
            key = hashlib.sha256(conv.id.encode("utf-8")).hexdigest()
            target = store / "conversations" / key[:2] / key[2:4] / (key + ".xml")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(payload)
        written += len(payload)
        count += 1
        if count % 200 == 0:
            print("wrote %d conversations, %.1f MB" % (count, written / 1048576), flush=True)

    return {
        "mode": mode,
        "target_bytes": target_bytes,
        "written_bytes": written,
        "conversations": count,
        "seconds": round(time.perf_counter() - started, 3),
        "store": str(store),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", default=str(Path(__file__).parent / "data" / "scale"))
    parser.add_argument("--target-bytes", type=int, default=10 * 1024 ** 3)
    parser.add_argument("--mode", choices=("api", "direct"), default="direct")
    parser.add_argument("--seed", type=int, default=2060)
    parser.add_argument("--turns", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = build_dataset(args.store, args.target_bytes, args.mode, args.seed, args.turns)
    print(json.dumps(result, indent=2) if args.json else
          "%(conversations)d conversations, %(written_bytes)d bytes in %(seconds)s s -> %(store)s" % result)


if __name__ == "__main__":
    main()
