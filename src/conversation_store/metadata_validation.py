"""Typed metadata validation, shared by APIs and XML/model loading."""
import re
from decimal import Decimal
from .limits import MAX_INTEGER
from .models import (Feedback, AttachmentMetadata, ResponseMode, SearchReference,
                     Usage, ResponseMetadata, MessageNode)
from .validation import require, text, identifier, timestamp


def integer(value, label):
    require(type(value) is int and 0 <= value <= MAX_INTEGER, f'{label} must be an integer in 0..9223372036854775807')


def optional_text(value, label):
    if value is not None:
        text(value, label)


def decimal_text(value, label):
    text(value, label)
    require(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value) is not None,
            f'{label} must be nonnegative decimal text without exponent')


def validate_metadata(value):
    if value is None:
        return
    require(isinstance(value, ResponseMetadata), 'Expected ResponseMetadata')
    if value.mode is not None:
        require(isinstance(value.mode, ResponseMode), 'Expected ResponseMode')
        for flag in (value.mode.deep_thinking, value.mode.web_search):
            require(flag is None or type(flag) is bool, 'Mode must be optional boolean')
    optional_text(value.reasoning_text, 'reasoning text')
    if value.search_references is not None:
        require(isinstance(value.search_references, tuple), 'Search references must be a tuple')
        seen = set()
        for ref in value.search_references:
            require(isinstance(ref, SearchReference), 'Expected SearchReference')
            identifier(ref.id, 'reference ID')
            require(ref.id not in seen, 'Duplicate search reference ID'); seen.add(ref.id)
            for name in ('title', 'url', 'snippet'):
                optional_text(getattr(ref, name), name)
    if value.usage is not None:
        u = value.usage
        require(isinstance(u, Usage), 'Expected Usage')
        for name in ('cached_input_tokens', 'uncached_input_tokens', 'output_tokens'):
            if getattr(u, name) is not None: integer(getattr(u, name), name)
        if u.estimated_cost is not None:
            decimal_text(u.estimated_cost, 'cost')
            require(u.currency is not None, 'Cost requires currency')
        if u.currency is not None: text(u.currency, 'currency', True)
        if u.context_usage_percent is not None:
            decimal_text(u.context_usage_percent, 'context percentage')
            require(Decimal(u.context_usage_percent) <= 100, 'Context percentage exceeds 100')


def validate_attachment(a):
    require(isinstance(a, AttachmentMetadata), 'Expected AttachmentMetadata')
    identifier(a.id, 'attachment ID'); text(a.filename, 'filename', True)
    optional_text(a.media_type, 'media type'); optional_text(a.external_ref, 'external reference')
    if a.size_bytes is not None: integer(a.size_bytes, 'size bytes')
    timestamp(a.created_at)


def validate_extensions(c):
    require(isinstance(c.attachments, list), 'attachments must be a list')
    ids = set()
    for a in c.attachments:
        validate_attachment(a)
        require(a.id not in ids, 'Duplicate attachment ID'); ids.add(a.id)
    for m in c.messages:
        require(isinstance(m, MessageNode), 'Expected MessageNode')
        require(isinstance(m.attachment_ids, tuple), 'Attachment references must be a tuple')
        seen = set()
        for aid in m.attachment_ids:
            identifier(aid, 'attachment reference')
            require(aid not in seen, 'Duplicate attachment reference'); seen.add(aid)
            require(aid in ids, 'Missing attachment reference')
        if m.role == 'assistant':
            integer(m.response_revision, 'response revision')
            require(not m.attachment_ids, 'Assistant cannot have attachments')
        else:
            require(m.response_revision is None and m.feedback is None and m.metadata is None,
                    'Response fields belong only to assistant messages')
        if m.feedback is not None:
            f = m.feedback
            require(isinstance(f, Feedback), 'Expected Feedback')
            text(f.rating, 'rating'); require(f.rating in ('like', 'dislike'), 'Invalid rating')
            optional_text(f.reason, 'feedback reason'); timestamp(f.updated_at)
        validate_metadata(m.metadata)


def parse_integer(value, label='XML integer'):
    text(value, label)
    lexical = value.strip()
    require(re.fullmatch(r'[+]?[0-9]+', lexical) is not None, f'{label}: invalid integer')
    digits = lexical.lstrip('+').lstrip('0') or '0'
    maximum = str(MAX_INTEGER)
    require(len(digits) < len(maximum) or (len(digits) == len(maximum) and digits <= maximum),
            f'{label} exceeds 9223372036854775807')
    return int(digits)
