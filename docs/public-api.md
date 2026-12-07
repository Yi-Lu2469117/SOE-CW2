# Public API signature inventory

Generated from the actual Stage 6 production implementation during Stage 7. UNSET means omission, distinct from explicit None; it is not an ID. See deployment-and-errors.md for shared exceptions and the stage design files for result semantics.

## FR01 — Conversation CRUD

`create_conversation(self, id, title)`

`get_conversation(self, id)`

`list_conversations(self, *, limit=50, cursor=None)`

`rename_conversation(self, id, title)`

`delete_conversation(self, id)`

## FR02 — Pinning and organisation

`set_pinned(self, id, pinned)`

`list_conversations(self, *, limit=50, cursor=None)`

## FR03 — Atomic batch operations

`batch_pin(self, ids)`

`batch_delete(self, ids)`

## FR04 — Substring search and index

`search(self, query, *, scope='current', conversation_id=None, limit=50, cursor=None, strategy='indexed')`

`rebuild_search_index(self)`

`get_search_index_status(self)`

## FR05 — Messages and context

`append_user_message(self, conversation_id, message_id, content, *, expected_endpoint_id, attachment_ids=())`

`append_assistant_response(self, conversation_id, message_id, content, *, expected_endpoint_id, metadata=None)`

`get_message(self, conversation_id, message_id)`

`get_context(self, conversation_id, *, endpoint_id=UNSET)`

## FR06 — Retained message versions

`edit_user_message(self, conversation_id, target_id, new_message_id, content, *, expected_endpoint_id, attachment_ids=())`

`regenerate_response(self, conversation_id, target_id, new_message_id, content, *, expected_endpoint_id, metadata=None)`

`select_version(self, conversation_id, message_id, *, expected_endpoint_id)`

`list_versions(self, conversation_id, message_id)`

## FR07 — Response state and revision

`start_assistant_response(self, conversation_id, message_id, *, expected_endpoint_id, content='', metadata=None)`

`append_response_text(self, conversation_id, message_id, text, *, expected_endpoint_id, expected_response_revision)`

`stop_response(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision)`

`resume_response(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision)`

`complete_response(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision, final_text='', metadata=UNSET)`

## FR08 — Feedback

`set_feedback(self, conversation_id, message_id, rating, *, reason=None)`

`clear_feedback(self, conversation_id, message_id)`

`get_feedback(self, conversation_id, message_id)`

## FR09 — Selective share snapshot

`create_share(self, conversation_id, share_id, response_ids, *, expected_endpoint_id)`

`get_share(self, share_id)`

`list_shares(self, *, conversation_id=None, limit=50, cursor=None)`

`revoke_share(self, share_id)`

## FR10 — Attachment metadata

`add_pending_attachment(self, conversation_id, attachment_id, filename, *, media_type=None, size_bytes=None, external_ref=None)`

`remove_pending_attachment(self, conversation_id, attachment_id)`

`get_attachment(self, conversation_id, attachment_id)`

`list_pending_attachments(self, conversation_id)`

## FR11 — Response supplementary metadata

`update_response_metadata(self, conversation_id, message_id, *, expected_endpoint_id, expected_response_revision, mode=UNSET, reasoning_text=UNSET, search_references=UNSET, usage=UNSET)`

`get_response_metadata(self, conversation_id, message_id)`

## FR12 — Preferences, export and global deletion

`get_data_preferences(self)`

`set_data_preferences(self, *, allow_model_improvement)`

`export_collection(self, destination)`

`delete_all_conversations(self)`

All operations are local library calls. Mutations return the documented immutable result objects (or explicit no-op); complete reads return detached records. Callers supply expected endpoint/revision tokens for protected message/response changes.
