class ValidationError(ValueError):
    """The in-memory conversation violates its integrity contract."""

class XMLValidationError(ValidationError):
    """Malformed XML, disallowed constructs, or XSD validation failure."""


class StorageError(RuntimeError):
    """Persistent data cannot safely be read or accessed."""


class TransactionError(StorageError):
    def __init__(self, message, transaction_id):
        super().__init__(message)
        self.transaction_id = transaction_id


class TransactionAbortedError(TransactionError):
    """No commit decision was published; this attempt did not modify live data."""


class CommitPendingRecoveryError(TransactionError):
    """Commit was decided; application/finalization needs recovery. Do not retry blindly."""


class TransactionOutcomeUnknownError(TransactionError):
    """The commit decision cannot be determined safely. Preserve recovery materials."""


class RecoveryError(StorageError):
    """Recovery cannot proceed safely; normal access is blocked."""


class TransactionScopeError(StorageError):
    """A scoped transaction is closed, poisoned, read-only, or used by another owner."""


class ConversationError(Exception):
    """Public conversation-business error, distinct from persistence failures."""


class ConversationAlreadyExistsError(ConversationError):
    def __init__(self, conversation_id):
        self.conversation_id = conversation_id
        super().__init__(f'Conversation already exists: {conversation_id!r}')


class ConversationNotFoundError(ConversationError):
    def __init__(self, identifiers):
        self.missing_ids = (identifiers,) if isinstance(identifiers, str) else tuple(identifiers)
        self.conversation_id = self.missing_ids[0] if len(self.missing_ids) == 1 else None
        super().__init__(f'Conversations not found: {self.missing_ids!r}')


class MessageAlreadyExistsError(ConversationError):
    def __init__(self, conversation_id, message_id):
        self.conversation_id, self.message_id = conversation_id, message_id
        super().__init__(f'Message already exists in {conversation_id!r}: {message_id!r}')


class MessageNotFoundError(ConversationError):
    def __init__(self, conversation_id, message_id):
        self.conversation_id, self.message_id = conversation_id, message_id
        super().__init__(f'Message not found in {conversation_id!r}: {message_id!r}')


class ContextConflictError(ConversationError):
    def __init__(self, conversation_id, expected_endpoint_id, actual_endpoint_id):
        self.conversation_id = conversation_id
        self.expected_endpoint_id = expected_endpoint_id
        self.actual_endpoint_id = actual_endpoint_id
        super().__init__(f'Context changed in {conversation_id!r}: expected '
                         f'{expected_endpoint_id!r}, actual {actual_endpoint_id!r}')


class ResponseRevisionConflictError(ConversationError):
    def __init__(self, conversation_id, message_id, expected, actual):
        self.conversation_id, self.message_id = conversation_id, message_id
        self.expected_response_revision, self.actual_response_revision = expected, actual
        super().__init__(f'Response revision conflict: expected {expected}, actual {actual}')


class InvalidResponseStateError(ConversationError):
    pass


class AttachmentAlreadyExistsError(ConversationError):
    pass


class AttachmentNotFoundError(ConversationError):
    pass


class AttachmentInUseError(ConversationError):
    pass


class ShareAlreadyExistsError(ConversationError):
    pass


class ShareNotFoundError(ConversationError):
    pass


class ShareRevokedError(ConversationError):
    pass


class ExportOutcomeUnknownError(ConversationError):
    """Publication could not be established reliably; inspect destination before retry."""
    def __init__(self, destination):
        self.destination = destination
        super().__init__(f'Export publication outcome unknown; inspect {destination}')


class IndexPublicationOutcomeUnknownError(StorageError):
    """Inspect index status after an ambiguous publication; materials are retained."""
