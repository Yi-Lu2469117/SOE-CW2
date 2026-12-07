"""Stage 1.5: local XML storage, serialized transactions and roll-forward recovery.

Only supported on macOS local filesystems, with all accesses through this protocol.
No network filesystem, power-loss, OS-crash or arbitrary external mutation guarantee.
"""
import os
import re
import shutil
import sys
import uuid
import warnings
from contextlib import contextmanager
from pathlib import Path

from .exceptions import (ValidationError, StorageError, RecoveryError,
    TransactionAbortedError, CommitPendingRecoveryError, TransactionOutcomeUnknownError)
from .journal import (TXID, Operation, conversation_path, safe_path, digest, file_digest,
    manifest_bytes, marker_bytes, read_manifest, validate_marker)
from .locking import CollectionLock
from .record_codec import decode_record, record_id
from .journal import record_path
from .models import Conversation, utc_now
from .validation import require
from .xml_codec import to_xml, from_xml


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _marker_exists(directory):
    # Permission/I/O failures are not evidence that a commit marker is absent.
    try:
        (directory / 'commit.xml').lstat()
    except FileNotFoundError:
        return False
    return True


def _write_file(path, data):
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


class XMLRepository:
    """Low-level upsert/delete transactions; not the final conversation business API.

    read_many() is one consistent read. Separate read() calls may straddle a commit.
    update() holds the write lock across read/modify/commit to prevent lost updates.
    Caller callbacks must not reenter this repository or perform external effects.
    _fault_hook is a private test seam, invoked as (event, transaction_id, index).
    """
    def __init__(self, root, *, _fault_hook=None):
        if sys.platform != 'darwin':
            raise StorageError('Stage 1.5 supports macOS local filesystems only')
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._fault_hook = _fault_hook
        self._lock = CollectionLock(self.root / '.collection.lock')
        with self._lock.hold(exclusive=True):
            for relative in ('conversations', 'shares', 'active', 'garbage'):
                directory = safe_path(self.root, relative)
                if not directory.exists():
                    directory.mkdir(exist_ok=True)
            _sync_directory(self.root)
        # Recovery also occurs before EVERY normal access, not only construction.

    def _checkpoint(self, event, transaction_id, index=None):
        if self._fault_hook:
            self._fault_hook(event, transaction_id, index)

    def _active(self):
        path = safe_path(self.root, 'active')
        result = sorted(path.iterdir())
        for entry in result:
            if not TXID.fullmatch(entry.name) or entry.is_symlink() or not entry.is_dir():
                raise RecoveryError('Unexpected active transaction entry')
        return result

    @contextmanager
    def _reading(self):
        while True:
            with self._lock.hold(exclusive=False):
                if not self._active():
                    yield
                    return
            # Never upgrade flock in place. Another process may recover first.
            with self._lock.hold(exclusive=True):
                self._recover_locked()
            # Recheck under shared lock: a writer could have failed in between.

    @contextmanager
    def read_transaction(self):
        """Yield a non-reentrant, lifetime-checked shared-lock view."""
        from .transactions import ReadTransaction
        with self._reading():
            scope = ReadTransaction(self)
            try:
                yield scope
            finally:
                scope._close()

    @contextmanager
    def write_transaction(self):
        """All checks and staging occur under one lock; clean exit commits once."""
        from .transactions import WriteTransaction
        with self._lock.hold(exclusive=True):
            self._recover_locked()
            scope = WriteTransaction(self)
            try:
                try:
                    yield scope
                    scope._ensure()
                except BaseException:
                    # Before publication only: never discard a decided transaction.
                    self._discard_scope(scope)
                    raise
                else:
                    if scope._operations:
                        scope._transaction_id = self._commit_locked((), (), _prepared=scope)
            finally:
                scope._close()

    @contextmanager
    def maintenance_transaction(self):
        """Exclusive read-only view for derived-index rebuilding; no nested locking."""
        from .transactions import ReadTransaction
        with self._lock.hold(exclusive=True):
            self._recover_locked()
            scope = ReadTransaction(self)
            try: yield scope
            finally: scope._close()

    def _discard_scope(self, scope):
        if scope._directory is not None:
            try:
                self._retire(scope._directory)
                self._collect_garbage()
            except Exception:
                # No marker was published. Later recovery can abandon preparation.
                pass

    def _iter_records_locked(self, record_type):
        """Fixed-depth scandir traversal: no materialized list of collection paths."""
        require(record_type in ('conversation', 'share'), 'Only conversation/share scans supported')
        namespace = 'conversations' if record_type == 'conversation' else 'shares'
        root = safe_path(self.root, namespace)
        try:
            with os.scandir(root) as first:
                for a in first:
                    if not re.fullmatch(r'[0-9a-f]{2}', a.name) or not a.is_dir(follow_symlinks=False):
                        raise StorageError('Unexpected conversation shard entry')
                    one = safe_path(self.root, f'{namespace}/{a.name}')
                    with os.scandir(one) as second:
                        for b in second:
                            if not re.fullmatch(r'[0-9a-f]{2}', b.name) or not b.is_dir(follow_symlinks=False):
                                raise StorageError('Unexpected conversation shard entry')
                            two = safe_path(self.root, f'{namespace}/{a.name}/{b.name}')
                            with os.scandir(two) as records:
                                for entry in records:
                                    if not re.fullmatch(r'[0-9a-f]{64}\.xml', entry.name) or not entry.is_file(follow_symlinks=False):
                                        raise StorageError('Unexpected conversation file')
                                    relative = f'{namespace}/{a.name}/{b.name}/{entry.name}'
                                    path = safe_path(self.root, relative)
                                    c = from_xml(path.read_bytes()) if record_type == 'conversation' else decode_record(record_type, path.read_bytes())
                                    if record_path(record_type, c.id) != relative:
                                        raise StorageError('Conversation ID does not match scanned path')
                                    yield c
                                    del c
        except (OSError, ValidationError) as exc:
            raise StorageError('Cannot scan valid conversation records') from exc

    def _load_record(self, record_type, identifier):
        path = safe_path(self.root, record_path(record_type, identifier))
        if not path.exists():
            raise KeyError(identifier)
        try:
            c = from_xml(path.read_bytes()) if record_type == 'conversation' else decode_record(record_type, path.read_bytes())
        except (OSError, ValidationError) as exc:
            raise StorageError('Cannot read valid conversation XML') from exc
        if record_id(record_type, c) != identifier:
            raise StorageError('Conversation ID does not match hashed storage path')
        return c

    def _iter_conversations_locked(self):
        return self._iter_records_locked('conversation')

    def _load(self, identifier):
        return self._load_record('conversation', identifier)

    def read(self, identifier):
        conversation_path(identifier)  # reject invalid ID before lock acquisition
        with self._reading():
            return self._load(identifier)

    def read_many(self, identifiers):
        ids = tuple(identifiers)
        for identifier in ids: conversation_path(identifier)
        with self._reading():
            return [self._load(identifier) for identifier in ids]

    def apply(self, writes=(), deletes=()):
        """Atomically upsert supplied conversations and delete supplied IDs.

        Empty/duplicate/conflicting targets are rejected. Deleting an absent record
        is an idempotent no-op. These storage primitives do not fix future FR03
        business-level batch policies. Returns transaction ID after finalization.
        Detached read()+apply() is replacement, NOT a concurrency-safe edit.
        """
        with self._lock.hold(exclusive=True):
            self._recover_locked()
            return self._commit_locked(writes, deletes)

    def update(self, identifier, mutator):
        """Run mutator(conversation) under exclusive lock, validate and commit it.

        mutator edits the detached object in-place; its return value is ignored.
        Exceptions before committing leave stored data unchanged. ID is immutable.
        """
        conversation_path(identifier)
        require(callable(mutator), 'mutator must be callable')
        with self._lock.hold(exclusive=True):
            self._recover_locked()
            c = self._load(identifier)
            mutator(c)
            require(c.id == identifier, 'update cannot change conversation ID')
            c.updated_at = utc_now()
            return self._commit_locked([c], [])

    def recover(self):
        """Finish committed active transactions, abandon uncommitted ones, collect garbage."""
        with self._lock.hold(exclusive=True):
            self._recover_locked()

    def transaction_status(self, transaction_id):
        """Diagnostic only; no recovery. No permanent transaction receipt is retained.

        Returns committed_pending, not_committed, or unknown (absent/retired).
        A malformed marker raises RecoveryError, never reports not_committed.
        After cleanup, inspect the affected business IDs before retrying a request.
        """
        require(isinstance(transaction_id, str) and TXID.fullmatch(transaction_id), 'Invalid transaction ID')
        with self._lock.hold(exclusive=True):
            directory = safe_path(self.root, f'active/{transaction_id}')
            if not directory.exists(): return 'unknown'
            if not _marker_exists(directory): return 'not_committed'
            self._committed_operations(directory)
            return 'committed_pending'

    def _commit_locked(self, writes, deletes, *, _prepared=None):
        transaction_id = _prepared._candidate_id if _prepared is not None else uuid.uuid4().hex
        directory = _prepared._directory if _prepared is not None else safe_path(self.root, f'active/{transaction_id}')
        committed, publishing, retired = False, False, False
        try:
            if _prepared is not None:
                operations = _prepared._operations
            else:
                directory.mkdir()
                _sync_directory(directory.parent)
                operations, seen = [], set()
                try:
                    write_iter, delete_iter = iter(writes), iter(deletes)
                except TypeError as exc:
                    raise ValidationError('writes and deletes must be iterables') from exc
                for c in write_iter:
                    require(isinstance(c, Conversation), 'Expected Conversation')
                    payload = to_xml(c)
                    target = conversation_path(c.id)
                    require(target not in seen, 'Duplicate/conflicting transaction target')
                    seen.add(target)
                    self._check_existing(c.id)
                    stage = f'{len(operations):06d}.xml'
                    _write_file(directory / stage, payload)
                    operations.append(Operation('write', c.id, target, stage, digest(payload)))
                    del payload
                for identifier in delete_iter:
                    target = conversation_path(identifier)
                    require(target not in seen, 'Duplicate/conflicting transaction target')
                    seen.add(target)
                    self._check_existing(identifier)
                    operations.append(Operation('delete', identifier, target))
            require(bool(operations), 'Empty transaction')
            manifest = manifest_bytes(transaction_id, operations)
            _write_file(directory / 'manifest.xml', manifest)
            _sync_directory(directory)
            self._checkpoint('prepared', transaction_id)
            _write_file(directory / 'commit.tmp', marker_bytes(transaction_id, manifest))
            self._checkpoint('before_commit', transaction_id)
            prepared_manifest = (directory / 'manifest.xml').read_bytes()
            validate_marker((directory / 'commit.tmp').read_bytes(), transaction_id, prepared_manifest)
            operations = self._validate_materials(directory, prepared_manifest)
            from .search_index import invalidate_for_commit
            invalidate_for_commit(self, directory, operations)
            self._checkpoint('index_invalidated', transaction_id)
            publishing = True
            os.replace(directory / 'commit.tmp', directory / 'commit.xml')
            committed = True  # logical decision; an fsync error after this is not abort
            _sync_directory(directory)
            self._checkpoint('committed', transaction_id)
            self._apply(directory, operations, recovering=False)
            self._retire(directory)
            retired = True
            self._checkpoint('retired', transaction_id)
        except Exception as exc:
            if retired:
                # Data and retirement succeeded. Garbage cleanup is nontransactional.
                return transaction_id
            if committed:
                raise CommitPendingRecoveryError('Commit decided; recovery required', transaction_id) from exc
            if publishing:
                try:
                    marker = directory / 'commit.xml'
                    # stat raises on inaccessible entries rather than treating them as absent.
                    try: marker.lstat()
                    except FileNotFoundError: decided = False
                    else:
                        self._committed_operations(directory)
                        decided = True
                except Exception as probe_error:
                    raise TransactionOutcomeUnknownError('Cannot determine published commit decision', transaction_id) from probe_error
                if decided:
                    raise CommitPendingRecoveryError('Commit decided; recovery required', transaction_id) from exc
            # No commit publication took place. Live targets were never touched.
            try:
                if directory.exists(): self._retire(directory)
            except OSError:
                pass  # later recovery can discard this uncommitted directory
            if isinstance(exc, ValidationError): raise
            raise TransactionAbortedError('Transaction aborted before commit', transaction_id) from exc
        self._collect_garbage()
        return transaction_id

    def _check_existing(self, identifier):
        target = safe_path(self.root, conversation_path(identifier))
        if target.exists(): self._load(identifier)  # includes internal ID verification

    def _committed_operations(self, directory):
        try:
            manifest_path = safe_path(self.root, f'active/{directory.name}/manifest.xml')
            marker_path = safe_path(self.root, f'active/{directory.name}/commit.xml')
            manifest = manifest_path.read_bytes()
            validate_marker(marker_path.read_bytes(), directory.name, manifest)
            return self._validate_materials(directory, manifest)
        except RecoveryError:
            raise
        except (OSError, ValidationError) as exc:
            raise RecoveryError('Unreadable or invalid committed recovery materials') from exc

    def _validate_materials(self, directory, manifest):
        """Identical preflight for publication and recovery; apply nothing until all pass."""
        operations = read_manifest(manifest, directory.name)
        for op in operations:
            safe_path(self.root, op.target)
            if op.kind == 'write':
                stage = safe_path(self.root, f'active/{directory.name}/{op.stage}')
                if file_digest(stage) != op.sha256: raise RecoveryError('Staged XML checksum mismatch')
                value = decode_record(op.record_type, stage.read_bytes())
                if record_id(op.record_type, value) != op.identifier:
                    raise RecoveryError('Staged record identity mismatch')
        return operations

    def _check_existing_record(self, record_type, identifier):
        path = safe_path(self.root, record_path(record_type, identifier))
        if path.exists(): self._load_record(record_type, identifier)

    def _apply(self, directory, operations, *, recovering):
        for index, op in enumerate(operations):
            target = safe_path(self.root, op.target)
            if op.kind == 'write':
                # Sync creation of each shard directory before publishing its files.
                chain = [target.parent.parent, target.parent]
                for folder in chain:
                    if not folder.exists():
                        folder.mkdir()
                        _sync_directory(folder.parent)
                temporary = safe_path(self.root, f'active/{directory.name}/apply.tmp')
                if temporary.exists(): temporary.unlink()
                with (directory / op.stage).open('rb') as source, temporary.open('xb') as dest:
                    shutil.copyfileobj(source, dest, length=65536)
                    dest.flush()
                    os.fsync(dest.fileno())
                os.replace(temporary, target)
                _sync_directory(target.parent)
            else:
                try: target.unlink()
                except FileNotFoundError: pass
                if target.parent.exists(): _sync_directory(target.parent)
            self._checkpoint('recover_applied' if recovering else 'applied', directory.name, index)

    def _retire(self, directory):
        # The single rename separates recovery work from discardable garbage.
        destination = safe_path(self.root, f'garbage/{directory.name}')
        os.replace(directory, destination)
        _sync_directory(safe_path(self.root, 'active'))
        _sync_directory(safe_path(self.root, 'garbage'))

    def _recover_locked(self):
        try:
            for directory in self._active():
                if _marker_exists(directory):
                    operations = self._committed_operations(directory)
                    if any(op.record_type == 'conversation' for op in operations):
                        from .search_index import invalidate
                        invalidate(self)
                    self._apply(directory, operations, recovering=True)
                # Missing marker is uncommitted, even if preparation was incomplete.
                self._retire(directory)
                self._checkpoint('retired', directory.name)
            self._collect_garbage()
        except RecoveryError:
            raise
        except Exception as exc:
            raise RecoveryError('Recovery did not finish; normal access remains blocked') from exc

    def _collect_garbage(self):
        # Never inspect commit markers here: contents may already be partially removed.
        try:
            garbage = safe_path(self.root, 'garbage')
            for directory in sorted(garbage.iterdir()):
                if not TXID.fullmatch(directory.name) or directory.is_symlink() or not directory.is_dir():
                    raise OSError('Unexpected garbage directory entry')
                for entry in sorted(directory.iterdir()):
                    # Protocol creates only flat files. Never recurse through a foreign tree.
                    if entry.is_dir() and not entry.is_symlink():
                        raise OSError('Unexpected nested garbage directory')
                    entry.unlink()
                    self._checkpoint('gc_unlinked', directory.name)
                directory.rmdir()
            _sync_directory(garbage)
        except Exception as exc:
            # Diagnostics are also best-effort: warning filters and custom handlers
            # can raise. Neither may alter a completed commit or block recovery.
            try:
                warnings.warn(f'Committed data is unaffected; garbage cleanup deferred: {exc}',
                              RuntimeWarning, stacklevel=2)
            except Exception:
                pass  # suppress diagnostic failures only; do not swallow process interrupts
