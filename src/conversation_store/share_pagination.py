"""Domain-separated seek cursors bound to the source-ID filter, not snapshots."""
import base64
import json
import re
from .pagination import encode_cursor, decode_cursor, _unique_object
from .validation import require
from .limits import MAX_CURSOR_CHARS
from .exceptions import ValidationError


def encode_share_cursor(key, source):
    raw=json.dumps(dict(type='share',v=1,source=source,key=encode_cursor(key)),ensure_ascii=True,separators=(',',':')).encode('ascii')
    result=base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    require(len(result)<=MAX_CURSOR_CHARS,'Share cursor exceeds resource limit')
    return result


def decode_share_cursor(cursor, source):
    require(isinstance(cursor,str) and 0<len(cursor)<=MAX_CURSOR_CHARS,'Invalid share cursor length/type')
    require(re.fullmatch('[A-Za-z0-9_-]+',cursor) is not None,'Invalid share cursor encoding')
    try:
        raw=base64.b64decode(cursor+'='*(-len(cursor)%4),altchars=b'-_',validate=True)
        require(base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')==cursor,'Noncanonical share cursor')
        fields=json.loads(raw,object_pairs_hook=_unique_object)
    except (ValueError,UnicodeError,RecursionError) as exc:raise ValidationError('Invalid share cursor') from exc
    require(isinstance(fields,dict) and set(fields)=={'type','v','source','key'},'Invalid share cursor fields')
    require(fields['type']=='share' and type(fields['v']) is int and fields['v']==1,'Wrong cursor domain/version')
    require(fields['source']==source,'Share cursor filter mismatch')
    key=decode_cursor(fields['key']);require(key.pinned is False,'Invalid share sort key')
    return key
