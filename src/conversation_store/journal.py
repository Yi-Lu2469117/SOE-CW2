"""Strict XML transaction records, hashes and safe conversation path mapping.

Journal validation is explicit here (not the conversation XSD). Recovery verifies
all staged payloads before applying any operation from a committed transaction.
"""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from lxml import etree
from .exceptions import RecoveryError
from .validation import identifier as validate_identifier, timestamp
from .models import utc_now

PROTOCOL = '2'
SUPPORTED_PROTOCOLS = {'1', '2'}
HEX = re.compile(r'[0-9a-f]{64}\Z')
TXID = re.compile(r'[0-9a-f]{32}\Z')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def conversation_path(identifier):
    validate_identifier(identifier, 'conversation ID')
    key = digest(identifier.encode('utf-8'))
    return f'conversations/{key[:2]}/{key[2:4]}/{key}.xml'


def record_path(record_type, identifier):
    if record_type == 'conversation': return conversation_path(identifier)
    if record_type == 'preferences':
        if identifier != 'collection': raise RecoveryError('Invalid preferences identity')
        return 'preferences.xml'
    if record_type != 'share': raise RecoveryError('Unknown record type')
    validate_identifier(identifier, 'share ID')
    key = digest(identifier.encode('utf-8'))
    return f'shares/{key[:2]}/{key[2:4]}/{key}.xml'


def safe_path(root, relative):
    """Reject traversal and symlinks, including within nonexistent target paths.

    External concurrent replacement of filesystem entries is outside the supported
    deployment; the collection lock serializes all library writers.
    """
    parts = PurePosixPath(relative).parts
    if not parts or PurePosixPath(relative).is_absolute() or any(p in {'.', '..'} for p in parts):
        raise RecoveryError('Unsafe relative storage path')
    if str(PurePosixPath(relative)) != relative:
        raise RecoveryError('Noncanonical relative storage path')
    result = root
    device = root.stat().st_dev
    for part in parts:
        result = result / part
        if result.is_symlink():
            raise RecoveryError('Symlinks inside the store are not supported')
        if result.exists() and result.stat().st_dev != device:
            raise RecoveryError('All storage paths must share one filesystem')
    if not result.resolve().is_relative_to(root):
        raise RecoveryError('Storage path escapes the root')
    return result


@dataclass(frozen=True)
class Operation:
    kind: str
    identifier: str
    target: str
    stage: str | None = None
    sha256: str | None = None
    record_type: str = "conversation"


def xml_bytes(element):
    return etree.tostring(element, encoding='UTF-8', xml_declaration=True)


def manifest_bytes(transaction_id, operations):
    root = etree.Element('transaction', transaction_id=transaction_id, protocol_version=PROTOCOL)
    for op in operations:
        attrs = dict(kind=op.kind, record_type=op.record_type, record_id=op.identifier, target=op.target)
        if op.kind == 'write':
            attrs.update(stage=op.stage, sha256=op.sha256)
        etree.SubElement(root, 'operation', **attrs)
    return xml_bytes(root)


def marker_bytes(transaction_id, manifest):
    return xml_bytes(etree.Element('commit', transaction_id=transaction_id,
        manifest_sha256=digest(manifest), committed_at=utc_now(), protocol_version=_parse(manifest).get('protocol_version')))


def _parse(data):
    try:
        parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
        root = etree.fromstring(data, parser)
        if root.getroottree().docinfo.doctype:
            raise RecoveryError('DOCTYPE in transaction record')
        return root
    except (etree.LxmlError, ValueError) as exc:
        raise RecoveryError('Malformed XML transaction record') from exc


def _shape(element, tag, attributes):
    if element.tag != tag or set(element.attrib) != set(attributes):
        raise RecoveryError('Unexpected transaction record structure')
    if (element.text or '').strip() or (element.tail or '').strip():
        raise RecoveryError('Unexpected transaction record text')


def read_manifest(data, transaction_id):
    root = _parse(data)
    _shape(root, 'transaction', ['transaction_id', 'protocol_version'])
    if root.get('transaction_id') != transaction_id or root.get('protocol_version') not in SUPPORTED_PROTOCOLS:
        raise RecoveryError('Manifest identity or protocol mismatch')
    version = root.get('protocol_version')
    operations, seen, stages = [], set(), set()
    for child in root:
        kind = child.get('kind')
        fields = ['kind', 'conversation_id', 'target'] if version == '1' else ['kind', 'record_type', 'record_id', 'target']
        if kind == 'write': fields += ['stage', 'sha256']
        elif kind != 'delete': raise RecoveryError('Unsupported transaction operation')
        _shape(child, 'operation', fields)
        if len(child): raise RecoveryError('Nested operation content')
        identifier, target = child.get('conversation_id' if version == '1' else 'record_id'), child.get('target')
        record_type = 'conversation' if version == '1' else child.get('record_type')
        if kind == 'delete' and record_type != 'conversation': raise RecoveryError('Only conversations may be physically deleted')
        try:
            expected = record_path(record_type, identifier)
        except ValueError as exc:
            raise RecoveryError('Invalid conversation ID in manifest') from exc
        if target != expected or target in seen:
            raise RecoveryError('Invalid or duplicate transaction target')
        seen.add(target)
        stage, sha = child.get('stage'), child.get('sha256')
        if kind == 'write':
            if not re.fullmatch(r'[0-9]{6,}\.xml', stage) or stage in stages or not HEX.fullmatch(sha):
                raise RecoveryError('Invalid staged file or checksum')
            stages.add(stage)
        operations.append(Operation(kind, identifier, target, stage, sha, record_type))
    if not operations: raise RecoveryError('Empty committed transaction')
    return operations


def validate_marker(data, transaction_id, manifest):
    root = _parse(data)
    _shape(root, 'commit', ['transaction_id', 'manifest_sha256', 'committed_at', 'protocol_version'])
    if len(root) or root.get('transaction_id') != transaction_id or root.get('protocol_version') not in SUPPORTED_PROTOCOLS or root.get('protocol_version') != _parse(manifest).get('protocol_version'):
        raise RecoveryError('Invalid commit identity or version')
    if root.get('manifest_sha256') != digest(manifest):
        raise RecoveryError('Manifest checksum mismatch')
    try:
        timestamp(root.get('committed_at'))
    except ValueError as exc:
        raise RecoveryError('Invalid commit timestamp') from exc
