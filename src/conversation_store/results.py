from dataclasses import dataclass
from .models import MessageNode


@dataclass(frozen=True)
class ConversationSummary:
    id: str
    title: str
    created_at: str
    updated_at: str
    pinned: bool


@dataclass(frozen=True)
class MutationResult:
    conversation_id: str
    changed: bool
    transaction_id: str | None


@dataclass(frozen=True)
class BatchResult:
    requested_count: int
    changed_count: int
    unchanged_count: int
    transaction_id: str | None


@dataclass(frozen=True)
class ConversationPage:
    items: tuple[ConversationSummary, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class MessageMutationResult:
    conversation_id: str
    message_id: str
    changed: bool
    selected_endpoint_id: str | None
    transaction_id: str | None


# MessageNode is frozen and contains immutable scalar fields. These tuples are
# detached read results, not handles back into a repository or live transaction.
@dataclass(frozen=True)
class ContextResult:
    conversation_id: str
    messages: tuple[MessageNode, ...]
    endpoint_id: str | None
    selected_endpoint_id: str | None


@dataclass(frozen=True)
class VersionList:
    conversation_id: str
    parent_id: str | None
    versions: tuple[MessageNode, ...]
    selected_message_id: str
    is_current_position: bool


@dataclass(frozen=True)
class ResponseMutationResult:
    conversation_id: str
    message_id: str
    changed: bool
    selected_endpoint_id: str | None
    state: str
    response_revision: int
    transaction_id: str | None


@dataclass(frozen=True)
class AttachmentMutationResult:
    conversation_id: str
    attachment_id: str
    changed: bool
    transaction_id: str | None
