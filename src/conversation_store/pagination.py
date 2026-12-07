"""Exact UTC ordering and a validated, stateless seek cursor (not a snapshot)."""
import base64
import binascii
from dataclasses import dataclass
from datetime import datetime, date
from functools import total_ordering
import json
import re
from .exceptions import ValidationError
from .validation import require, identifier, timestamp
from .limits import MAX_CURSOR_CHARS, MAX_FRACTION_DIGITS

MIN_SECONDS = 86400 - 14 * 3600
MAX_SECONDS = date(9999, 12, 31).toordinal() * 86400 + 86399 + 14 * 3600


def exact_time(value):
    """Return UTC whole seconds since ordinal zero and canonical fractional digits.

    No float, microsecond truncation or Decimal context rounding. Lexicographic
    comparison of non-trailing-zero fractional strings equals decimal comparison.
    UTC seconds may extend beyond the local calendar at a timezone boundary.
    """
    timestamp(value)
    local = datetime.fromisoformat(value[:19])
    seconds = local.toordinal() * 86400 + local.hour * 3600 + local.minute * 60 + local.second
    if value.endswith('Z'):
        remainder = value[19:-1]
    else:
        offset = int(value[-5:-3]) * 3600 + int(value[-2:]) * 60
        seconds -= offset if value[-6] == '+' else -offset
        remainder = value[19:-6]
    fraction = remainder[1:].rstrip('0') if remainder else ''
    return seconds, fraction


@total_ordering
@dataclass(frozen=True)
class SortKey:
    pinned: bool
    seconds: int
    fraction: str
    identifier: str

    def __lt__(self, other):
        if not isinstance(other, SortKey): return NotImplemented
        if self.pinned != other.pinned: return self.pinned > other.pinned
        if self.seconds != other.seconds: return self.seconds > other.seconds
        if self.fraction != other.fraction: return self.fraction > other.fraction
        return self.identifier < other.identifier


def summary_key(summary):
    seconds, fraction = exact_time(summary.updated_at)
    return SortKey(summary.pinned, seconds, fraction, summary.id)


def encode_cursor(key):
    identifier(key.identifier, 'cursor ID')
    require(isinstance(key.fraction, str) and len(key.fraction) <= MAX_FRACTION_DIGITS,
            'Cursor fractional seconds exceed supported precision')
    raw = json.dumps(dict(v=1, pinned=key.pinned, seconds=key.seconds,
                          fraction=key.fraction, id=key.identifier),
                     ensure_ascii=True, separators=(',', ':')).encode('ascii')
    cursor = base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    require(len(cursor) <= MAX_CURSOR_CHARS, 'Cursor exceeds 65536 characters; boundary ID/time is too large')
    return cursor


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate cursor field')
        result[key] = value
    return result


def decode_cursor(cursor):
    require(isinstance(cursor, str) and 0 < len(cursor) <= MAX_CURSOR_CHARS, 'Invalid cursor type or length')
    require(re.fullmatch(r'[A-Za-z0-9_-]+', cursor) is not None, 'Invalid cursor encoding')
    try:
        raw = base64.b64decode(cursor + '=' * (-len(cursor) % 4), altchars=b'-_', validate=True)
        require(base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=') == cursor, 'Noncanonical cursor')
        fields = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, UnicodeError, binascii.Error, RecursionError) as exc:
        raise ValidationError('Invalid cursor payload') from exc
    require(isinstance(fields, dict) and set(fields) == {'v', 'pinned', 'seconds', 'fraction', 'id'},
            'Invalid cursor fields')
    require(type(fields['v']) is int and fields['v'] == 1, 'Unsupported cursor version')
    require(type(fields['pinned']) is bool, 'Invalid cursor pin state')
    require(type(fields['seconds']) is int and MIN_SECONDS <= fields['seconds'] <= MAX_SECONDS,
            'Invalid cursor UTC seconds')
    fraction = fields['fraction']
    require(isinstance(fraction, str) and len(fraction) <= MAX_FRACTION_DIGITS and (fraction == '' or re.fullmatch(r'[0-9]*[1-9]', fraction) is not None),
            'Invalid cursor fractional seconds')
    identifier(fields['id'], 'cursor ID')
    return SortKey(fields['pinned'], fields['seconds'], fraction, fields['id'])
