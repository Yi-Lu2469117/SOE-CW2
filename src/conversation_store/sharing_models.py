"""Whitelist-only public snapshots; no original message metadata is copied."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SharedAttachment:
    filename: str
    media_type: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class SharedMessage:
    source_id: str
    role: str
    content: str
    state: str | None = None
    attachments: tuple[SharedAttachment, ...] = ()


@dataclass(frozen=True)
class SharedTurn:
    number: int
    user: SharedMessage
    assistant: SharedMessage


@dataclass(frozen=True)
class ShareSnapshot:
    title: str
    turns: tuple[SharedTurn, ...]


@dataclass(frozen=True)
class ShareRecord:
    id: str
    conversation_id: str
    created_at: str
    revoked_at: str | None = None
    snapshot: ShareSnapshot | None = None


@dataclass(frozen=True)
class DataPreferences:
    allow_model_improvement: bool | None = None


@dataclass(frozen=True)
class ShareSummary:
    id: str
    conversation_id: str
    created_at: str
    revoked: bool
    revoked_at: str | None


@dataclass(frozen=True)
class SharePage:
    items: tuple[ShareSummary, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class ShareMutationResult:
    share_id: str
    changed: bool
    transaction_id: str | None


@dataclass(frozen=True)
class PreferencesMutationResult:
    changed: bool
    transaction_id: str | None


@dataclass(frozen=True)
class DeleteAllResult:
    deleted_conversation_count: int
    revoked_share_count: int
    transaction_id: str | None


@dataclass(frozen=True)
class ExportResult:
    destination: Path
    conversation_count: int
    active_share_count: int
    revoked_share_count: int
    bytes_written: int
