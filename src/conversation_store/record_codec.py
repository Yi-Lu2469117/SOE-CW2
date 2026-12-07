"""Typed record dispatch and actual XSD + business validation for Stage 5."""
from importlib.resources import files
from lxml import etree
from .sharing_models import (ShareRecord, ShareSnapshot, SharedTurn, SharedMessage,
                             SharedAttachment, DataPreferences)
from .validation import identifier, timestamp, require, text
from .metadata_validation import integer, optional_text, parse_integer
from .metadata_codec import put, optional
from .exceptions import XMLValidationError
from .xml_codec import to_xml, from_xml


def validate_share(r):
    require(isinstance(r, ShareRecord), 'Expected ShareRecord')
    identifier(r.id, 'share ID'); identifier(r.conversation_id, 'source conversation ID'); timestamp(r.created_at)
    if r.revoked_at is not None:
        timestamp(r.revoked_at); require(r.snapshot is None, 'Revoked share cannot retain snapshot')
        return
    s = r.snapshot
    require(isinstance(s, ShareSnapshot), 'Active share needs snapshot'); text(s.title, 'snapshot title')
    require(isinstance(s.turns, tuple) and bool(s.turns), 'Share needs a nonempty tuple of turns')
    last, seen = 0, set()
    for turn in s.turns:
        require(isinstance(turn, SharedTurn), 'Expected SharedTurn'); integer(turn.number, 'turn number')
        require(turn.number > last, 'Turn numbers must strictly increase'); last = turn.number
        for m, role in ((turn.user, 'user'), (turn.assistant, 'assistant')):
            require(isinstance(m, SharedMessage), 'Expected SharedMessage')
            identifier(m.source_id, 'source message ID'); require(m.source_id not in seen, 'Duplicate shared message'); seen.add(m.source_id)
            require(m.role == role, 'Shared role mismatch'); text(m.content, 'shared content')
            require(m.state in ('stopped', 'completed') if role == 'assistant' else m.state is None, 'Invalid shared response state')
            require(isinstance(m.attachments, tuple), 'Shared attachments must be a tuple')
            require(role == 'user' or not m.attachments, 'Only user attachments are shared')
            for a in m.attachments:
                require(isinstance(a, SharedAttachment), 'Expected SharedAttachment')
                text(a.filename, 'filename', True); optional_text(a.media_type, 'media type')
                if a.size_bytes is not None: integer(a.size_bytes, 'attachment size')


def validate_preferences(p):
    require(isinstance(p, DataPreferences), 'Expected DataPreferences')
    require(p.allow_model_improvement is None or type(p.allow_model_improvement) is bool, 'Preference must be optional boolean')


def validate_record_xml(data, record_type):
    try:
        parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, remove_comments=True, remove_pis=True)
        root = etree.fromstring(data, parser)
        if root.getroottree().docinfo.doctype: raise XMLValidationError('DOCTYPE is not supported')
        schema = files('conversation_store').joinpath(f'schemas/{record_type}.xsd').read_bytes()
        etree.XMLSchema(etree.fromstring(schema)).assertValid(root)
        return root
    except (etree.LxmlError, ValueError) as exc:
        raise XMLValidationError(str(exc)) from exc


def encode_record(kind, value):
    if kind == 'conversation': return to_xml(value)
    if kind == 'preferences':
        validate_preferences(value); root = etree.Element('preferences')
        if value.allow_model_improvement is not None: put(root, 'allow_model_improvement', str(value.allow_model_improvement).lower())
    else:
        require(kind == 'share', 'Unknown record type'); validate_share(value)
        attrs = dict(id=value.id, conversation_id=value.conversation_id, created_at=value.created_at)
        if value.revoked_at is not None: attrs['revoked_at'] = value.revoked_at
        root = etree.Element('share', **attrs)
        if value.snapshot is not None:
            snapshot = etree.SubElement(root, 'snapshot'); put(snapshot, 'title', value.snapshot.title)
            for t in value.snapshot.turns:
                turn = etree.SubElement(snapshot, 'turn', number=str(t.number))
                for m in (t.user, t.assistant):
                    attrs = dict(source_id=m.source_id, role=m.role)
                    if m.state is not None: attrs['state'] = m.state
                    message = etree.SubElement(turn, 'message', **attrs); put(message, 'content', m.content)
                    for a in m.attachments:
                        e = etree.SubElement(message, 'attachment');put(e, 'filename', a.filename)
                        put(e, 'media_type', a.media_type);put(e, 'size_bytes', a.size_bytes)
    data = etree.tostring(root, encoding='UTF-8', xml_declaration=True)
    validate_record_xml(data, kind)
    return data


def decode_record(kind, data):
    if kind == 'conversation': return from_xml(data)
    require(kind in ('share', 'preferences'), 'Unknown record type')
    root = validate_record_xml(data, kind)
    if kind == 'preferences':
        v = optional(root, 'allow_model_improvement')
        p = DataPreferences(None if v is None else v.strip() in ('true', '1')); validate_preferences(p);return p
    s = root.find('snapshot'); snapshot = None
    if s is not None:
        turns = []
        for t in s.findall('turn'):
            messages = []
            for m in t.findall('message'):
                attachments = tuple(SharedAttachment(optional(a, 'filename'), optional(a, 'media_type'),
                    None if optional(a, 'size_bytes') is None else parse_integer(optional(a, 'size_bytes')))
                    for a in m.findall('attachment'))
                messages.append(SharedMessage(m.get('source_id'), m.get('role'), optional(m, 'content'), m.get('state'), attachments))
            turns.append(SharedTurn(parse_integer(t.get('number')), *messages))
        snapshot = ShareSnapshot(optional(s, 'title'), tuple(turns))
    r = ShareRecord(root.get('id'), root.get('conversation_id'), root.get('created_at'), root.get('revoked_at'), snapshot)
    validate_share(r);return r


def record_id(kind, value):
    return 'collection' if kind == 'preferences' else value.id
