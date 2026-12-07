"""Conversation and message APIs composed with Stage 4 response/metadata services."""
import heapq
from .exceptions import ConversationAlreadyExistsError, ConversationNotFoundError, ValidationError
from .models import Conversation, MessageNode, utc_now
from .repository import XMLRepository
from .results import ConversationSummary, MutationResult, BatchResult, ConversationPage
from .pagination import summary_key, encode_cursor, decode_cursor, exact_time
from .validation import require, text, identifier
from .exceptions import MessageAlreadyExistsError, MessageNotFoundError, ContextConflictError
from .results import MessageMutationResult, ContextResult, VersionList

from .response_service import ResponseServiceMixin, guard_generating, attachment_refs
from .metadata_validation import validate_metadata

_UNSET = object()  # omission is current context; explicit None is the virtual root


def _message_inputs(conversation_id, expected_endpoint_id):
    identifier(conversation_id, 'conversation ID')
    if expected_endpoint_id is not None:
        identifier(expected_endpoint_id, 'expected endpoint ID')


def _checked_context(conversation, expected_endpoint_id):
    path = conversation.context()
    actual = path[-1].id if path else None
    if expected_endpoint_id != actual:
        raise ContextConflictError(conversation.id, expected_endpoint_id, actual)
    return path, {message.id: message for message in conversation.messages}


def _require_message(conversation_id, nodes, message_id):
    if message_id not in nodes:
        raise MessageNotFoundError(conversation_id, message_id)
    return nodes[message_id]


def _require_new_message(conversation_id, nodes, message_id):
    if message_id in nodes:
        raise MessageAlreadyExistsError(conversation_id, message_id)



def _title(value):
    text(value, 'title')
    require(value == '' or bool(value.strip()), 'Nonempty title must not be whitespace-only')


def _identifier(value):
    identifier(value, 'conversation ID')


def _ids(values):
    require(not isinstance(values, (str, bytes)), 'Batch IDs must be an iterable of IDs')
    try:
        identifiers = tuple(values)
    except TypeError as exc:
        raise ValidationError('Batch IDs must be iterable') from exc
    require(bool(identifiers), 'Batch must not be empty')
    seen = set()
    for identifier in identifiers:
        _identifier(identifier)
        require(identifier not in seen, 'Batch IDs must be unique')
        seen.add(identifier)
    return identifiers


def _get(transaction, identifier):
    try:
        return transaction.get(identifier)
    except KeyError as exc:
        raise ConversationNotFoundError(identifier) from exc


def _require_all(transaction, identifiers):
    missing = tuple(identifier for identifier in identifiers if not transaction.exists(identifier))
    if missing:
        raise ConversationNotFoundError(missing)


from .sharing_service import SharingServiceMixin, cascade_targets, stage_revocations
from .export_service import ExportServiceMixin


from .search_service import SearchServiceMixin


class ConversationLibrary(ResponseServiceMixin, SharingServiceMixin, ExportServiceMixin, SearchServiceMixin):
    """Public Stage 2–4 API. Accepts a store path or an existing XMLRepository.

    A business method owns one lock scope. Do not invoke methods from inside an
    existing repository transaction/callback (locks are non-reentrant).
    """
    def __init__(self, store):
        self._repository = store if isinstance(store, XMLRepository) else XMLRepository(store)

    def create_conversation(self, id, title):
        _identifier(id); _title(title)
        with self._repository.write_transaction() as tx:
            if tx.exists(id): raise ConversationAlreadyExistsError(id)
            now = utc_now()
            tx.stage_write(Conversation(id, title, created_at=now, updated_at=now))
        return MutationResult(id, True, tx.transaction_id)

    def get_conversation(self, id):
        _identifier(id)
        with self._repository.read_transaction() as tx:
            return _get(tx, id)

    def rename_conversation(self, id, title):
        _identifier(id); _title(title)
        with self._repository.write_transaction() as tx:
            c = _get(tx, id)
            changed = c.title != title
            if changed:
                c.title, c.updated_at = title, utc_now()
                tx.stage_write(c)
        return MutationResult(id, changed, tx.transaction_id)

    def delete_conversation(self, id):
        _identifier(id)
        with self._repository.write_transaction() as tx:
            if not tx.exists(id): raise ConversationNotFoundError(id)
            shares = cascade_targets(tx, [id])
            tx.stage_delete(id)
            stage_revocations(tx, shares)
        return MutationResult(id, True, tx.transaction_id)

    def set_pinned(self, id, pinned):
        _identifier(id)
        require(type(pinned) is bool, 'pinned must be boolean')
        with self._repository.write_transaction() as tx:
            c = _get(tx, id)
            changed = c.pinned != pinned
            if changed:
                c.pinned, c.updated_at = pinned, utc_now()
                tx.stage_write(c)
        return MutationResult(id, changed, tx.transaction_id)

    def batch_pin(self, ids):
        identifiers = _ids(ids)
        with self._repository.write_transaction() as tx:
            _require_all(tx, identifiers)
            changed = 0
            now = utc_now()
            for identifier in identifiers:
                c = tx.get(identifier)
                if not c.pinned:
                    c.pinned, c.updated_at = True, now
                    tx.stage_write(c)
                    changed += 1
                del c  # only a single complete conversation is retained here
        return BatchResult(len(identifiers), changed, len(identifiers) - changed, tx.transaction_id)

    def batch_delete(self, ids):
        identifiers = _ids(ids)
        with self._repository.write_transaction() as tx:
            _require_all(tx, identifiers)
            shares = cascade_targets(tx, identifiers)
            for identifier in identifiers:
                tx.stage_delete(identifier)
            stage_revocations(tx, shares)
        return BatchResult(len(identifiers), len(identifiers), 0, tx.transaction_id)

    def list_conversations(self, *, limit=50, cursor=None):
        require(type(limit) is int and 1 <= limit <= 1000, 'limit must be an integer in 1..1000')
        boundary = decode_cursor(cursor) if cursor is not None else None
        with self._repository.read_transaction() as tx:
            def candidates():
                for c in tx.iter_conversations():
                    summary = ConversationSummary(c.id, c.title, c.created_at, c.updated_at, c.pinned)
                    del c
                    key = summary_key(summary)
                    if boundary is None or boundary < key:
                        yield key, summary
            # k+1 distinguishes a final page without buffering the full collection.
            selected = heapq.nsmallest(limit + 1, candidates(), key=lambda pair: pair[0])
        page = selected[:limit]
        cursor = encode_cursor(page[-1][0]) if len(selected) > limit else None
        return ConversationPage(tuple(summary for _, summary in page), cursor)


    def append_user_message(self, conversation_id, message_id, content, *, expected_endpoint_id, attachment_ids=()):
        return self._append_message(conversation_id, message_id, content, 'user', expected_endpoint_id, attachment_ids=attachment_ids)

    def append_assistant_response(self, conversation_id, message_id, content, *, expected_endpoint_id, metadata=None):
        return self._append_message(conversation_id, message_id, content, 'assistant', expected_endpoint_id, metadata=metadata)

    def _append_message(self, conversation_id, message_id, content, role, expected_endpoint_id, *, attachment_ids=(), metadata=None):
        _message_inputs(conversation_id, expected_endpoint_id)
        identifier(message_id, 'message ID'); text(content, 'message content')
        validate_metadata(metadata)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            path, nodes = _checked_context(c, expected_endpoint_id)
            _require_new_message(conversation_id, nodes, message_id)
            guard_generating(path)
            refs = attachment_refs(c, attachment_ids)
            if role == 'user':
                require(not path or path[-1].role == 'assistant', 'User message requires root or assistant endpoint')
            else:
                require(bool(path) and path[-1].role == 'user', 'Assistant response requires a user endpoint')
            parent_id = path[-1].id if path else None
            now = utc_now()
            c.add_message(MessageNode(message_id, role, content, parent_id, now,
                                      'completed' if role == 'assistant' else None,
                                      attachment_ids=refs, metadata=metadata))
            c.updated_at = now
            tx.stage_write(c)
            endpoint = c.selected_endpoint
        return MessageMutationResult(conversation_id, message_id, True, endpoint, tx.transaction_id)

    def edit_user_message(self, conversation_id, target_id, new_message_id, content, *, expected_endpoint_id, attachment_ids=()):
        return self._alternative(conversation_id, target_id, new_message_id, content,
                                 'user', expected_endpoint_id, attachment_ids=attachment_ids)

    def regenerate_response(self, conversation_id, target_id, new_message_id, content, *, expected_endpoint_id, metadata=None):
        """Store externally supplied alternative text; never invoke model generation."""
        return self._alternative(conversation_id, target_id, new_message_id, content,
                                 'assistant', expected_endpoint_id, metadata=metadata)

    def _alternative(self, conversation_id, target_id, new_message_id, content, role, expected_endpoint_id, *, attachment_ids=(), metadata=None):
        _message_inputs(conversation_id, expected_endpoint_id)
        identifier(target_id, 'target message ID'); identifier(new_message_id, 'new message ID')
        text(content, 'message content'); validate_metadata(metadata)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            path, nodes = _checked_context(c, expected_endpoint_id)
            target = _require_message(conversation_id, nodes, target_id)
            require(target.role == role, 'Target message has the wrong role')
            require(target_id in {m.id for m in path}, 'Target message is not on the current path')
            _require_new_message(conversation_id, nodes, new_message_id)
            guard_generating(path)
            refs = attachment_refs(c, attachment_ids, target.attachment_ids if role == 'user' else ())
            now = utc_now()
            c.add_message(MessageNode(new_message_id, role, content, target.parent_id, now,
                                      'completed' if role == 'assistant' else None,
                                      attachment_ids=refs, metadata=metadata))
            c.updated_at = now
            tx.stage_write(c)
            endpoint = c.selected_endpoint
        return MessageMutationResult(conversation_id, new_message_id, True, endpoint, tx.transaction_id)

    def select_version(self, conversation_id, message_id, *, expected_endpoint_id):
        _message_inputs(conversation_id, expected_endpoint_id)
        identifier(message_id, 'message ID')
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            path, nodes = _checked_context(c, expected_endpoint_id)
            target = _require_message(conversation_id, nodes, message_id)
            require(target.parent_id is None or target.parent_id in {m.id for m in path},
                    'Version position is not reachable from the current path')
            choices = {choice.parent_id: choice.selected_child_id for choice in c.selections}
            changed = choices[target.parent_id] != message_id
            if changed:
                guard_generating(path)
                c.select(target.parent_id, message_id)
                c.updated_at = utc_now()
                tx.stage_write(c)
            endpoint = c.selected_endpoint
        return MessageMutationResult(conversation_id, message_id, changed, endpoint, tx.transaction_id)

    def get_message(self, conversation_id, message_id):
        identifier(conversation_id, 'conversation ID'); identifier(message_id, 'message ID')
        with self._repository.read_transaction() as tx:
            c = _get(tx, conversation_id)
            return _require_message(conversation_id, {m.id: m for m in c.messages}, message_id)

    def get_context(self, conversation_id, *, endpoint_id=_UNSET):
        identifier(conversation_id, 'conversation ID')
        if endpoint_id is not _UNSET and endpoint_id is not None:
            identifier(endpoint_id, 'endpoint ID')
        with self._repository.read_transaction() as tx:
            c = _get(tx, conversation_id)
            current = c.context()
            selected = current[-1].id if current else None
            if endpoint_id is _UNSET:
                path = current
            else:
                try:
                    path = c.path_to(endpoint_id)
                except KeyError as exc:
                    raise MessageNotFoundError(conversation_id, endpoint_id) from exc
            endpoint = path[-1].id if path else None
            return ContextResult(conversation_id, tuple(path), endpoint, selected)

    def list_versions(self, conversation_id, message_id):
        identifier(conversation_id, 'conversation ID'); identifier(message_id, 'message ID')
        with self._repository.read_transaction() as tx:
            c = _get(tx, conversation_id)
            target = _require_message(conversation_id, {m.id: m for m in c.messages}, message_id)
            versions = tuple(sorted((m for m in c.messages if m.parent_id == target.parent_id),
                                    key=lambda m: (exact_time(m.created_at), m.id)))
            choices = {choice.parent_id: choice.selected_child_id for choice in c.selections}
            reachable = target.parent_id is None or target.parent_id in {m.id for m in c.context()}
            return VersionList(conversation_id, target.parent_id, versions,
                               choices[target.parent_id], reachable)
