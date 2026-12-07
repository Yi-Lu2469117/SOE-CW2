from datetime import datetime
import re
from .models import Conversation, MessageNode, BranchSelection
from .exceptions import ValidationError
from .limits import MAX_ID_UTF8_BYTES, MAX_FRACTION_DIGITS


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def text(value, label, nonempty=False):
    require(isinstance(value, str), f"{label} must be text")
    require(not nonempty or bool(value.strip()), f"{label} must not be blank")
    require(all(c in "\t\n\r" or 0x20 <= ord(c) <= 0xD7FF
                or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF
                for c in value), f"{label} contains invalid XML characters")


def identifier(value, label="ID"):
    text(value, label, True)
    require(len(value) <= MAX_ID_UTF8_BYTES and len(value.encode("utf-8")) <= MAX_ID_UTF8_BYTES,
            f"{label} exceeds {MAX_ID_UTF8_BYTES} UTF-8 bytes")


def timestamp(value):
    text(value, "timestamp", True)
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})", value) is not None,
            "Timestamp requires T, seconds and timezone")
    fraction = re.search(r"\.([0-9]+)", value)
    require(fraction is None or len(fraction.group(1)) <= MAX_FRACTION_DIGITS,
            f"Timestamp fraction exceeds {MAX_FRACTION_DIGITS} digits")
    if not value.endswith("Z"):
        hours, minutes = int(value[-5:-3]), int(value[-2:])
        require(minutes < 60 and (hours < 14 or (hours == 14 and minutes == 0)),
                "Timestamp timezone must be within +/-14:00")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError("Invalid timestamp") from exc
    require(dt.tzinfo is not None, "Timestamp must include timezone")


def validate_conversation(c):
    require(isinstance(c, Conversation), "Expected Conversation")
    require(isinstance(c.messages, list), "messages must be a list")
    require(isinstance(c.selections, list), "selections must be a list")
    identifier(c.id, "conversation ID")
    text(c.title, "title")
    require(type(c.pinned) is bool, "pinned must be boolean")
    timestamp(c.created_at); timestamp(c.updated_at)
    from .metadata_validation import validate_extensions
    validate_extensions(c)
    nodes = {}
    children = {}
    for m in c.messages:
        require(isinstance(m, MessageNode), "Expected MessageNode")
        identifier(m.id, "message ID"); text(m.content, "content")
        timestamp(m.created_at)
        require(m.id not in nodes, "Duplicate message ID")
        text(m.role, "role")
        if m.state is not None:
            text(m.state, "state")
        require(m.role in {"user", "assistant"}, "Invalid role")
        require(m.state in {"generating", "stopped", "completed"} if m.role == "assistant"
                else m.state is None, "Invalid role/state combination")
        if m.parent_id is not None:
            identifier(m.parent_id, "parent ID")
        nodes[m.id] = m
        children.setdefault(m.parent_id, []).append(m.id)
    for m in c.messages:
        require(m.parent_id is None or m.parent_id in nodes, "Missing parent")
    # Iterative linear-time cycle detection: valid for deep conversations.
    done = set()
    for start in nodes:
        current, visiting = start, set()
        while current is not None and current not in done:
            require(current not in visiting, "Cycle in parent references")
            visiting.add(current)
            current = nodes[current].parent_id
        done.update(visiting)
    for m in c.messages:
        require(m.role == "user" if m.parent_id is None
                else m.role != nodes[m.parent_id].role, "Invalid role alternation")
    choices = {}
    for choice in c.selections:
        require(isinstance(choice, BranchSelection), "Expected BranchSelection")
        if choice.parent_id is not None:
            identifier(choice.parent_id, "selection parent ID")
        identifier(choice.selected_child_id, "selected child ID")
        require(choice.parent_id not in choices, "Duplicate selection parent")
        require(choice.selected_child_id in children.get(choice.parent_id, []),
                "Selection must identify a direct child")
        choices[choice.parent_id] = choice.selected_child_id
    require(set(choices) == set(children), "Every non-leaf needs exactly one selection")
