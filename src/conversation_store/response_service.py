"""FR07/08/10/11 methods composed into the public library; one transaction per call."""
from dataclasses import replace
from .models import MessageNode, Feedback, AttachmentMetadata, ResponseMetadata, utc_now
from .validation import require, identifier, text
from .metadata_validation import integer, optional_text, validate_metadata, validate_attachment
from .exceptions import (ResponseRevisionConflictError, InvalidResponseStateError,
                         AttachmentAlreadyExistsError, AttachmentNotFoundError, AttachmentInUseError)
from .results import ResponseMutationResult, MessageMutationResult, AttachmentMutationResult

UNSET = object()


def guard_generating(path):
    if path and path[-1].state == 'generating':
        raise InvalidResponseStateError('Stop or complete the current response before leaving its endpoint')


def attachment_refs(c, values, reusable=()):
    require(isinstance(values, (tuple, list)), 'attachment_ids must be a list or tuple')
    ids, known, used = set(), {a.id for a in c.attachments}, {a for m in c.messages for a in m.attachment_ids}
    for aid in values:
        identifier(aid, 'attachment ID')
        require(aid not in ids, 'Duplicate attachment reference'); ids.add(aid)
        if aid not in known: raise AttachmentNotFoundError(aid)
        if aid in used and aid not in reusable: raise AttachmentInUseError(aid)
    return tuple(values)


def replace_node(c, node):
    c.messages = [node if m.id == node.id else m for m in c.messages]
    c.updated_at = utc_now()


def get_assistant(c, message_id):
    from .service import _require_message
    node = _require_message(c.id, {m.id: m for m in c.messages}, message_id)
    require(node.role == 'assistant', 'Expected an assistant response')
    return node


class ResponseServiceMixin:
    def start_assistant_response(self, conversation_id, message_id, *, expected_endpoint_id,
                                 content='', metadata=None):
        from .service import _message_inputs, _get, _checked_context, _require_new_message
        _message_inputs(conversation_id, expected_endpoint_id)
        identifier(message_id, 'message ID'); text(content, 'content'); validate_metadata(metadata)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            path, nodes = _checked_context(c, expected_endpoint_id)
            require(bool(path) and path[-1].role == 'user', 'Start requires a user endpoint')
            _require_new_message(conversation_id, nodes, message_id)
            node = MessageNode(message_id, 'assistant', content, path[-1].id,
                               state='generating', response_revision=0, metadata=metadata)
            c.add_message(node)
            tx.stage_write(c)
        return ResponseMutationResult(c.id, node.id, True, node.id, node.state, 0, tx.transaction_id)

    def _response_change(self, conversation_id, message_id, expected_endpoint_id, revision, transform):
        from .service import _message_inputs, _get, _checked_context
        _message_inputs(conversation_id, expected_endpoint_id)
        identifier(message_id, 'message ID'); integer(revision, 'expected response revision')
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            path, _ = _checked_context(c, expected_endpoint_id)
            node = get_assistant(c, message_id)
            require(bool(path) and path[-1].id == message_id, 'Response must be the current endpoint')
            if node.response_revision != revision:
                raise ResponseRevisionConflictError(c.id, node.id, revision, node.response_revision)
            updated = transform(node)
            changed = updated != node
            if changed:
                integer(revision + 1, 'response revision')
                updated = replace(updated, response_revision=revision + 1)
                replace_node(c, updated); tx.stage_write(c)
        return ResponseMutationResult(c.id, node.id, changed, node.id, updated.state,
                                      updated.response_revision, tx.transaction_id)

    def append_response_text(self, conversation_id, message_id, text, *, expected_endpoint_id,
                             expected_response_revision):
        from .validation import text as check_text
        check_text(text, 'response text')
        def change(m):
            if m.state != 'generating': raise InvalidResponseStateError('Append requires generating')
            return replace(m, content=m.content + text)
        return self._response_change(conversation_id, message_id, expected_endpoint_id,
                                     expected_response_revision, change)

    def stop_response(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision):
        def change(m):
            if m.state not in ('generating', 'stopped'): raise InvalidResponseStateError('Stop requires generating or stopped')
            return replace(m, state='stopped')
        return self._response_change(conversation_id, message_id, expected_endpoint_id, expected_response_revision, change)

    def resume_response(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision):
        def change(m):
            if m.state != 'stopped': raise InvalidResponseStateError('Resume requires stopped')
            return replace(m, state='generating')
        return self._response_change(conversation_id, message_id, expected_endpoint_id, expected_response_revision, change)

    def complete_response(self, conversation_id, message_id, *, expected_endpoint_id,
                          expected_response_revision, final_text='', metadata=UNSET):
        text(final_text, 'final text')
        if metadata is not UNSET: validate_metadata(metadata)
        def change(m):
            value = m.metadata if metadata is UNSET else metadata
            if m.state == 'completed' and not final_text and value == m.metadata: return m
            if m.state != 'generating': raise InvalidResponseStateError('Complete requires generating; completed only permits no-op')
            return replace(m, content=m.content + final_text, metadata=value, state='completed')
        return self._response_change(conversation_id, message_id, expected_endpoint_id, expected_response_revision, change)

    def update_response_metadata(self, conversation_id, message_id, *, expected_endpoint_id,
                                 expected_response_revision, mode=UNSET, reasoning_text=UNSET,
                                 search_references=UNSET, usage=UNSET):
        def change(m):
            changes = {k: v for k, v in dict(mode=mode, reasoning_text=reasoning_text,
                       search_references=search_references, usage=usage).items() if v is not UNSET}
            if not changes: return m
            value = replace(m.metadata or ResponseMetadata(), **changes)
            validate_metadata(value)
            # Clearing absent fields is a semantic no-op, not creation of an empty wrapper.
            if m.metadata is None and value == ResponseMetadata(): return m
            return replace(m, metadata=value)
        return self._response_change(conversation_id, message_id, expected_endpoint_id, expected_response_revision, change)

    def get_response_metadata(self, conversation_id, message_id):
        m = self.get_message(conversation_id, message_id)
        require(m.role == 'assistant', 'Expected an assistant response')
        return m.metadata

    def _feedback_change(self, conversation_id, message_id, rating, reason):
        from .service import _get
        identifier(conversation_id); identifier(message_id)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id); m = get_assistant(c, message_id)
            changed = (m.feedback is not None) if rating is None else (
                m.feedback is None or (m.feedback.rating, m.feedback.reason) != (rating, reason))
            if changed:
                f = None if rating is None else Feedback(rating, reason)
                replace_node(c, replace(m, feedback=f)); tx.stage_write(c)
            endpoint = c.selected_endpoint
        return MessageMutationResult(c.id, m.id, changed, endpoint, tx.transaction_id)

    def set_feedback(self, conversation_id, message_id, rating, *, reason=None):
        text(rating, 'rating'); require(rating in ('like', 'dislike'), 'Invalid rating')
        optional_text(reason, 'reason')
        return self._feedback_change(conversation_id, message_id, rating, reason)

    def clear_feedback(self, conversation_id, message_id):
        return self._feedback_change(conversation_id, message_id, None, None)

    def get_feedback(self, conversation_id, message_id):
        m = self.get_message(conversation_id, message_id)
        require(m.role == 'assistant', 'Expected an assistant response')
        return m.feedback

    def add_pending_attachment(self, conversation_id, attachment_id, filename, *, media_type=None,
                               size_bytes=None, external_ref=None):
        from .service import _get
        identifier(conversation_id)
        a = AttachmentMetadata(attachment_id, filename, media_type, size_bytes, external_ref)
        validate_attachment(a)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            if any(x.id == a.id for x in c.attachments): raise AttachmentAlreadyExistsError(a.id)
            c.attachments.append(a); c.updated_at = utc_now(); tx.stage_write(c)
        return AttachmentMutationResult(c.id, a.id, True, tx.transaction_id)

    def remove_pending_attachment(self, conversation_id, attachment_id):
        from .service import _get
        identifier(conversation_id); identifier(attachment_id)
        with self._repository.write_transaction() as tx:
            c = _get(tx, conversation_id)
            if not any(a.id == attachment_id for a in c.attachments): raise AttachmentNotFoundError(attachment_id)
            if any(attachment_id in m.attachment_ids for m in c.messages): raise AttachmentInUseError(attachment_id)
            c.attachments = [a for a in c.attachments if a.id != attachment_id]
            c.updated_at = utc_now(); tx.stage_write(c)
        return AttachmentMutationResult(c.id, attachment_id, True, tx.transaction_id)

    def get_attachment(self, conversation_id, attachment_id):
        identifier(attachment_id)
        c = self.get_conversation(conversation_id)
        for a in c.attachments:
            if a.id == attachment_id: return a
        raise AttachmentNotFoundError(attachment_id)

    def list_pending_attachments(self, conversation_id):
        from .pagination import exact_time
        c = self.get_conversation(conversation_id)
        used = {aid for m in c.messages for aid in m.attachment_ids}
        return tuple(sorted((a for a in c.attachments if a.id not in used),
                            key=lambda a: (exact_time(a.created_at), a.id)))
