"""Streaming XML postings and strict derived-index validation."""
import hashlib
import re
from lxml import etree
from .validation import identifier, text


class IndexUnavailable(Exception):
    def __init__(self, reason):
        self.reason=reason
        super().__init__(reason)


def shard_for(gram):
    return hashlib.sha256(gram.encode('utf-8')).hexdigest()[:2]


def posting_element(row):
    _,gram,cid,kind,mid=row
    attrs=dict(gram=gram,conversation_id=cid,document_type='title' if kind==0 else 'message')
    if kind:attrs['message_id']=mid
    return etree.Element('posting',**attrs)


def parse_posting(e):
    kind=e.get('document_type')
    expected={'gram','conversation_id','document_type'}|({'message_id'} if kind=='message' else set())
    if e.tag!='posting' or set(e.attrib)!=expected or kind not in ('title','message') or len(e) or (e.text or '').strip():
        raise IndexUnavailable('index_structure')
    gram,cid,mid=e.get('gram'),e.get('conversation_id'),e.get('message_id','')
    text(gram,'trigram');identifier(cid)
    if len(gram)!=3:raise IndexUnavailable('index_structure')
    if kind=='message':identifier(mid)
    return shard_for(gram),gram,cid,0 if kind=='title' else 1,mid


def read_rows(path, *, shard=None, strict=False):
    """Bounded element retention; fully consumed strict streams validate their root."""
    previous=None;root=None
    with path.open('rb') as stream:
        parser=etree.iterparse(stream,events=('start','end'),resolve_entities=False,load_dtd=False,no_network=True)
        for event,e in parser:
            if root is None:
                root=e
                tag='postings' if shard is not None else 'run'
                attrs={'format_version':'1'}|({'shard':shard} if shard is not None else {})
                if e.tag!=tag or dict(e.attrib)!=attrs:raise IndexUnavailable('index_structure')
                continue
            if event=='start':
                if e.getparent() is not root:raise IndexUnavailable('index_structure')
                continue
            if e is root:continue
            row=parse_posting(e)
            if shard is not None and row[0]!=shard:raise IndexUnavailable('index_structure')
            if previous is not None and (row<=previous if strict else row<previous):raise IndexUnavailable('index_order')
            if (e.tail or '').strip():raise IndexUnavailable('index_structure')
            previous=row
            e.clear()
            while e.getprevious() is not None:del root[0]
            yield row
        if root is None or root.getroottree().docinfo.doctype or (root.text or '').strip():
            raise IndexUnavailable('index_structure')
