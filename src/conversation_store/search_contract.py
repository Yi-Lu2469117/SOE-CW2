"""FR04 search semantics shared by scan and indexed verification."""
import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from .validation import require, text, identifier
from .exceptions import ValidationError
from .pagination import _unique_object
from .limits import MAX_CURSOR_CHARS

QUERY_BYTES = 4096
SNIPPET_CHARS = 240
NORMALIZATION_VERSION = 'NFC-casefold-1:' + unicodedata.unidata_version


@dataclass(frozen=True)
class SearchHit:
    conversation_id: str
    match_type: str
    message_id: str | None
    role: str | None
    snippet: str
    is_on_current_path: bool | None


@dataclass(frozen=True)
class SearchPage:
    items: tuple[SearchHit, ...]
    next_cursor: str | None
    strategy_used: str
    fallback_reason: str | None


@dataclass(frozen=True)
class SearchIndexStatus:
    valid: bool
    generation_id: str | None = None
    built_at: str | None = None
    document_count: int | None = None
    posting_count: int | None = None
    bytes_written: int | None = None
    reason: str | None = None
    sort_buffer_peak_bytes: int | None = None
    initial_run_count: int | None = None
    max_merge_inputs: int | None = None


def normalize_search_text(value):
    return unicodedata.normalize('NFC', value).casefold()


def query_text(value):
    text(value, 'query', True)
    require(len(value.encode('utf-8')) <= QUERY_BYTES, 'Query exceeds 4096 UTF-8 bytes')
    result = normalize_search_text(value)
    require(len(result.encode('utf-8')) <= QUERY_BYTES, 'Normalized query exceeds 4096 UTF-8 bytes')
    return result


def preview(normalized, query):
    position = normalized.find(query)
    start = max(0, position - 60)
    # Reserve ellipsis space on each side before selecting the normalized window.
    capacity = SNIPPET_CHARS - (1 if start else 0)
    end = min(len(normalized), start + capacity)
    if end < len(normalized): end -= 1
    return ('…' if start else '') + normalized[start:end] + ('…' if end < len(normalized) else '')


def hit_key(hit):
    return hit.conversation_id, 0 if hit.match_type == 'title' else 1, hit.message_id or ''


def document_hits(c, query, scope):
    active = {m.id for m in c.context()}
    value = normalize_search_text(c.title)
    if query in value:
        yield SearchHit(c.id, 'title', None, None, preview(value, query), None)
    for m in c.messages:
        if scope == 'current' and m.id not in active: continue
        value = normalize_search_text(m.content)
        if query in value:
            yield SearchHit(c.id, 'message', m.id, m.role, preview(value, query), m.id in active)


def encode_search_cursor(key, query, scope, source):
    raw = json.dumps(dict(type='search', v=1, query=query, scope=scope, source=source, key=key),
                     ensure_ascii=True, separators=(',', ':')).encode('ascii')
    result = base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    require(len(result) <= MAX_CURSOR_CHARS, 'Search cursor exceeds resource limit')
    return result


def decode_search_cursor(cursor, query, scope, source):
    require(isinstance(cursor, str) and 0 < len(cursor) <= MAX_CURSOR_CHARS, 'Invalid search cursor length/type')
    require(re.fullmatch('[A-Za-z0-9_-]+', cursor) is not None, 'Invalid search cursor encoding')
    try:
        raw = base64.b64decode(cursor + '=' * (-len(cursor) % 4), altchars=b'-_', validate=True)
        require(base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=') == cursor, 'Noncanonical search cursor')
        obj = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValidationError('Invalid search cursor') from exc
    require(isinstance(obj, dict) and set(obj) == {'type','v','query','scope','source','key'}, 'Invalid search cursor fields')
    require(obj['type'] == 'search' and type(obj['v']) is int and obj['v'] == 1, 'Wrong search cursor domain/version')
    require((obj['query'],obj['scope'],obj['source']) == (query,scope,source), 'Search cursor binding mismatch')
    key = obj['key']
    require(isinstance(key,list) and len(key)==3, 'Invalid search cursor key')
    identifier(key[0], 'cursor conversation ID')
    require(type(key[1]) is int and key[1] in (0,1), 'Invalid match type')
    if key[1] == 0: require(key[2] == '', 'Title cursor cannot have message ID')
    else: identifier(key[2], 'cursor message ID')
    if source is not None: require(key[0] == source, 'Cursor outside filter')
    return tuple(key)
