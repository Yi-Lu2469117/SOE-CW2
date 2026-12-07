from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Optional


def utc_now():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Feedback:
    rating: str
    reason: Optional[str] = None
    updated_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class AttachmentMetadata:
    id: str
    filename: str
    media_type: Optional[str] = None
    size_bytes: Optional[int] = None
    external_ref: Optional[str] = None
    created_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class ResponseMode:
    deep_thinking: Optional[bool] = None
    web_search: Optional[bool] = None


@dataclass(frozen=True)
class SearchReference:
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    snippet: Optional[str] = None


@dataclass(frozen=True)
class Usage:
    cached_input_tokens: Optional[int] = None
    uncached_input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    estimated_cost: Optional[str] = None
    currency: Optional[str] = None
    context_usage_percent: Optional[str] = None


@dataclass(frozen=True)
class ResponseMetadata:
    mode: Optional[ResponseMode] = None
    reasoning_text: Optional[str] = None
    search_references: Optional[tuple[SearchReference, ...]] = None
    usage: Optional[Usage] = None


@dataclass(frozen=True)
class MessageNode:
    id: str
    role: str
    content: str
    parent_id: Optional[str] = None
    created_at: str = field(default_factory=utc_now)
    state: Optional[str] = None
    response_revision: Optional[int] = None
    feedback: Optional[Feedback] = None
    attachment_ids: tuple[str, ...] = ()
    metadata: Optional[ResponseMetadata] = None

    def __post_init__(self):
        if self.role == "assistant" and self.response_revision is None:
            object.__setattr__(self, "response_revision", 0)


@dataclass(frozen=True)
class BranchSelection:
    parent_id: Optional[str]
    selected_child_id: str


@dataclass
class Conversation:
    id: str
    title: str
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    pinned: bool = False
    messages: list[MessageNode] = field(default_factory=list)
    selections: list[BranchSelection] = field(default_factory=list)

    attachments: list[AttachmentMetadata] = field(default_factory=list)

    def validate(self):
        from .validation import validate_conversation
        validate_conversation(self)

    def context(self):
        self.validate()
        nodes = {m.id: m for m in self.messages}
        choices = {c.parent_id: c.selected_child_id for c in self.selections}
        path, parent = [], None
        while parent in choices:
            node = nodes[choices[parent]]
            path.append(node)
            parent = node.id
        return path

    def path_to(self, endpoint_id):
        """Read a retained root-to-node path without changing any selections.

        None denotes the virtual root; a missing ID raises KeyError. Traversal is
        iterative so deep retained branches do not depend on Python recursion.
        """
        from .validation import identifier
        if endpoint_id is not None:
            identifier(endpoint_id, "endpoint ID")
        self.validate()
        if endpoint_id is None:
            return []
        nodes = {m.id: m for m in self.messages}
        if endpoint_id not in nodes:
            raise KeyError(endpoint_id)
        path, current = [], endpoint_id
        while current is not None:
            node = nodes[current]
            path.append(node)
            current = node.parent_id
        path.reverse()
        return path

    @property
    def selected_endpoint(self):
        path = self.context()
        return path[-1].id if path else None

    def select(self, parent_id, child_id):
        self.validate()
        selections = [x for x in self.selections if x.parent_id != parent_id]
        selections.append(BranchSelection(parent_id, child_id))
        candidate = replace(self, selections=selections, updated_at=utc_now())
        candidate.validate()
        self.selections, self.updated_at = candidate.selections, candidate.updated_at

    def add_message(self, node):
        """Validate node and selection together before changing this object."""
        from .validation import require
        require(isinstance(node, MessageNode), "Expected MessageNode")
        self.validate()
        selections = [x for x in self.selections if x.parent_id != node.parent_id]
        selections.append(BranchSelection(node.parent_id, node.id))
        candidate = replace(self, messages=[*self.messages, node],
                            selections=selections, updated_at=utc_now())
        candidate.validate()
        self.messages, self.selections = candidate.messages, candidate.selections
        self.updated_at = candidate.updated_at
