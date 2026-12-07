"""Lock-scoped views. Publication and recovery remain owned by XMLRepository."""
import os
import threading
import uuid

from .exceptions import TransactionScopeError, TransactionAbortedError
from .journal import Operation, conversation_path, safe_path, digest
from .validation import require
from .xml_codec import to_xml, from_xml
from .record_codec import encode_record, decode_record, record_id
from .journal import record_path


class _ScopedIterator:
    def __init__(self, scope, iterator):
        self.scope, self.iterator = scope, iterator
        scope._iterators.add(self)

    def __iter__(self):
        return self

    def __next__(self):
        self.scope._ensure()
        try:
            return next(self.iterator)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.iterator.close()
        self.scope._iterators.discard(self)


class ReadTransaction:
    """Valid only inside repository.read_transaction()/write_transaction()."""
    def __init__(self, repository):
        self._repository = repository
        self._owner = (os.getpid(), threading.get_ident())
        self._open = True
        self._iterators = set()

    def _ensure(self):
        if not self._open or self._owner != (os.getpid(), threading.get_ident()):
            raise TransactionScopeError('Transaction scope ended or belongs to another thread/process')

    def _close(self):
        self._open = False
        for iterator in tuple(self._iterators):
            iterator.close()

    def get(self, identifier):
        self._ensure()
        return self._repository._load(identifier)

    def exists(self, identifier):
        self._ensure()
        try:
            self.get(identifier)
        except KeyError:
            return False
        return True

    def iter_conversations(self):
        self._ensure()
        return _ScopedIterator(self, self._repository._iter_conversations_locked())

    def get_record(self, record_type, identifier):
        self._ensure()
        return self._repository._load_record(record_type, identifier)

    def exists_record(self, record_type, identifier):
        self._ensure()
        try: self.get_record(record_type, identifier)
        except KeyError: return False
        return True

    def iter_records(self, record_type):
        self._ensure()
        return _ScopedIterator(self, self._repository._iter_records_locked(record_type))

    def stage_record(self, record_type, value):
        self._ensure()
        raise TransactionScopeError('Read transaction cannot stage records')

    def stage_write(self, conversation):
        self._ensure()
        raise TransactionScopeError('Read transaction cannot stage writes')

    def stage_delete(self, identifier):
        self._ensure()
        raise TransactionScopeError('Read transaction cannot stage deletions')


class WriteTransaction(ReadTransaction):
    """Stage one operation per ID, with read-your-writes; commit once on clean exit.

    No stage directory is created for a read-only/no-op scope. A failed staging call
    poisons the scope even if its exception is caught inside the with block.
    transaction_id is a post-exit receipt, None for no-op; it is NOT a live view.
    """
    def __init__(self, repository):
        super().__init__(repository)
        self._candidate_id = uuid.uuid4().hex
        self._directory = None
        self._operations = []
        self._by_id = {}
        self._targets = set()
        self._poisoned = False
        self._transaction_id = None

    @property
    def transaction_id(self):
        return self._transaction_id

    def _ensure(self):
        super()._ensure()
        if self._poisoned:
            raise TransactionScopeError('Transaction is rollback-only after a staging failure')

    def _directory_for_stage(self):
        if self._directory is None:
            from .repository import _sync_directory
            directory = safe_path(self._repository.root, f'active/{self._candidate_id}')
            directory.mkdir()
            self._directory = directory
            _sync_directory(directory.parent)
        return self._directory

    def get(self, identifier):
        self._ensure()
        conversation_path(identifier)
        op = self._by_id.get(('conversation', identifier))
        if op is None:
            return super().get(identifier)
        if op.kind == 'delete':
            raise KeyError(identifier)
        return from_xml((self._directory / op.stage).read_bytes())

    def get_record(self, record_type, identifier):
        self._ensure(); record_path(record_type, identifier)
        op = self._by_id.get((record_type, identifier))
        if op is None: return super().get_record(record_type, identifier)
        if op.kind == 'delete': raise KeyError(identifier)
        return decode_record(record_type, (self._directory / op.stage).read_bytes())

    def iter_records(self, record_type):
        self._ensure()
        if self._operations: raise TransactionScopeError('Scan before staging')
        return super().iter_records(record_type)

    def iter_conversations(self):
        self._ensure()
        if self._operations:
            raise TransactionScopeError('Scan before staging; get() supports read-your-writes')
        return super().iter_conversations()

    def stage_record(self, record_type, value):
        self._ensure()
        try:
            # Existing iterators must not scan a staged/live mixture.
            require(not self._iterators, 'Close scan iterators before staging')
            payload = encode_record(record_type, value)
            identifier = record_id(record_type, value)
            target = conversation_path(identifier) if record_type == 'conversation' else record_path(record_type, identifier)
            require(target not in self._targets, 'Duplicate/conflicting transaction target')
            self._repository._check_existing_record(record_type, identifier)
            directory = self._directory_for_stage()
            stage = f'{len(self._operations):06d}.xml'
            from .repository import _write_file
            _write_file(directory / stage, payload)
            op = Operation('write', identifier, target, stage, digest(payload), record_type)
            self._operations.append(op)
            self._targets.add(target)
            self._by_id[(record_type, identifier)] = op
        except OSError as exc:
            self._poisoned = True
            raise TransactionAbortedError('Staging failed before commit', self._candidate_id) from exc
        except BaseException:
            self._poisoned = True
            raise

    def stage_write(self, conversation):
        return self.stage_record('conversation', conversation)

    def stage_delete(self, identifier):
        self._ensure()
        try:
            require(not self._iterators, 'Close scan iterators before staging')
            target = conversation_path(identifier)
            require(target not in self._targets, 'Duplicate/conflicting transaction target')
            self._repository._check_existing(identifier)
            self._directory_for_stage()
            op = Operation('delete', identifier, target)
            self._operations.append(op)
            self._targets.add(target)
            self._by_id[('conversation', identifier)] = op
        except OSError as exc:
            self._poisoned = True
            raise TransactionAbortedError('Staging failed before commit', self._candidate_id) from exc
        except BaseException:
            self._poisoned = True
            raise
