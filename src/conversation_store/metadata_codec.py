"""Explicit typed XML representation; optional empty text differs from missing."""
from lxml import etree
from .metadata_validation import parse_integer
from .models import Feedback, AttachmentMetadata, ResponseMode, SearchReference, Usage, ResponseMetadata


def put(parent, name, value):
    if value is not None:
        etree.SubElement(parent, name).text = str(value)


def optional(e, name):
    node = e.find(name)
    return None if node is None else node.text or ''


def put_fields(e, obj, names):
    for name in names: put(e, name, getattr(obj, name))


ATTACHMENT_FIELDS = ('filename', 'media_type', 'size_bytes', 'external_ref', 'created_at')
USAGE_FIELDS = ('cached_input_tokens', 'uncached_input_tokens', 'output_tokens',
                'estimated_cost', 'currency', 'context_usage_percent')


def write_metadata(parent, value):
    if value is None: return
    e = etree.SubElement(parent, 'metadata')
    if value.mode is not None:
        mode = etree.SubElement(e, 'mode')
        for name in ('deep_thinking', 'web_search'):
            flag = getattr(value.mode, name)
            if flag is not None: mode.set(name, str(flag).lower())
    put(e, 'reasoning_text', value.reasoning_text)
    if value.search_references is not None:
        refs = etree.SubElement(e, 'search_references')
        for ref in value.search_references:
            r = etree.SubElement(refs, 'reference', id=ref.id)
            put_fields(r, ref, ('title', 'url', 'snippet'))
    if value.usage is not None:
        put_fields(etree.SubElement(e, 'usage'), value.usage, USAGE_FIELDS)


def read_metadata(e):
    if e is None: return None
    mode = e.find('mode')
    if mode is not None:
        mode = ResponseMode(**{n: None if mode.get(n) is None else mode.get(n).strip() in ('true', '1')
                               for n in ('deep_thinking', 'web_search')})
    refs = e.find('search_references')
    if refs is not None:
        refs = tuple(SearchReference(r.get('id'), **{n: optional(r, n) for n in ('title', 'url', 'snippet')}) for r in refs)
    usage = e.find('usage')
    if usage is not None:
        values = {n: optional(usage, n) for n in USAGE_FIELDS}
        for name in USAGE_FIELDS[:3]:
            if values[name] is not None: values[name] = parse_integer(values[name])
        usage = Usage(**values)
    return ResponseMetadata(mode, optional(e, 'reasoning_text'), refs, usage)


def write_extensions(root, c):
    if c.attachments:
        group = etree.SubElement(root, 'attachments')
        for a in c.attachments:
            put_fields(etree.SubElement(group, 'attachment', id=a.id), a, ATTACHMENT_FIELDS)


def read_attachments(root):
    result = []
    for e in root.findall('attachments/attachment'):
        values = {n: optional(e, n) for n in ATTACHMENT_FIELDS}
        if values['size_bytes'] is not None: values['size_bytes'] = parse_integer(values['size_bytes'])
        result.append(AttachmentMetadata(e.get('id'), **values))
    return result


def write_message_fields(e, m):
    if m.response_revision is not None: e.set('response_revision', str(m.response_revision))
    if m.attachment_ids:
        refs = etree.SubElement(e, 'attachment_refs')
        for aid in m.attachment_ids: etree.SubElement(refs, 'attachment_ref', id=aid)
    if m.feedback is not None:
        f = etree.SubElement(e, 'feedback', rating=m.feedback.rating)
        put_fields(f, m.feedback, ('reason', 'updated_at'))
    write_metadata(e, m.metadata)


def read_message_fields(e):
    f = e.find('feedback')
    feedback = None if f is None else Feedback(f.get('rating'), optional(f, 'reason'), optional(f, 'updated_at'))
    revision = e.get('response_revision')
    return dict(response_revision=parse_integer(revision) if revision is not None else None,
                attachment_ids=tuple(r.get('id') for r in e.findall('attachment_refs/attachment_ref')),
                feedback=feedback, metadata=read_metadata(e.find('metadata')))
