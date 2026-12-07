"""Rebuildable XML trigram generations. Ready is a revocable completeness claim."""
from dataclasses import replace
import itertools
import os
import re
import shutil
import uuid
from lxml import etree
from .journal import safe_path, file_digest
from .models import utc_now
from .validation import timestamp, require
from .metadata_validation import parse_integer
from .exceptions import ValidationError, StorageError, RecoveryError, IndexPublicationOutcomeUnknownError
from .search_contract import (NORMALIZATION_VERSION, normalize_search_text, SearchIndexStatus,
                              SearchHit, preview)
from .index_io import IndexUnavailable, shard_for, read_rows
from .index_sort import external_sort, write_rows

SHARDS=tuple(f'{i:02x}' for i in range(256))


def checkpoint(repo,event):
    hook=getattr(repo,'_index_fault_hook',None)
    if hook is not None:hook(event)


def invalidate(repo):
    from .repository import _sync_directory
    ready=safe_path(repo.root,'search_index/ready.xml')
    try:ready.unlink()
    except FileNotFoundError:return
    _sync_directory(ready.parent)


def projection(c):
    return c.title,{m.id:m.content for m in c.messages}


def invalidate_for_commit(repo,directory,operations):
    # Avoid reparsing unchanged projections when no published index exists.
    ready=safe_path(repo.root,'search_index/ready.xml')
    if not ready.exists():return
    for op in operations:
        if op.record_type!='conversation':continue
        try:old=repo._load(op.identifier)
        except KeyError:old=None
        if op.kind=='delete':changed=old is not None
        else:
            from .xml_codec import from_xml
            new=from_xml((directory/op.stage).read_bytes())
            changed=old is None or projection(old)!=projection(new)
            del new
        del old
        if changed:invalidate(repo);return


def _read_ready(repo):
    try:
        path=safe_path(repo.root,'search_index/ready.xml')
        if not path.exists():raise IndexUnavailable('index_missing_or_invalidated')
        if path.stat().st_size>262144:raise IndexUnavailable('index_manifest')
        root=etree.fromstring(path.read_bytes(),etree.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
        attrs={'generation_id','format_version','normalization_version','built_at','document_count','posting_count','bytes_written'}
        if root.tag!='search_index' or set(root.attrib)!=attrs or root.getroottree().docinfo.doctype or (root.text or '').strip():raise IndexUnavailable('index_manifest')
        if root.get('format_version')!='1' or root.get('normalization_version')!=NORMALIZATION_VERSION:raise IndexUnavailable('index_version')
        gen=root.get('generation_id')
        if not re.fullmatch('[0-9a-f]{32}',gen):raise IndexUnavailable('index_manifest')
        timestamp(root.get('built_at'))
        docs,posts,size=(parse_integer(root.get(k)) for k in ('document_count','posting_count','bytes_written'))
        entries={}
        for e in root:
            if e.tag!='shard' or set(e.attrib)!={'id','sha256','posting_count','bytes'} or len(e) or (e.text or '').strip() or (e.tail or '').strip():raise IndexUnavailable('index_manifest')
            sid=e.get('id');sha=e.get('sha256')
            if sid not in SHARDS or sid in entries or not re.fullmatch('[0-9a-f]{64}',sha):raise IndexUnavailable('index_manifest')
            entries[sid]=(sha,parse_integer(e.get('posting_count')),parse_integer(e.get('bytes')))
        if set(entries)!=set(SHARDS) or sum(e[1] for e in entries.values())!=posts or sum(e[2] for e in entries.values())!=size:raise IndexUnavailable('index_manifest')
        return root,entries
    except IndexUnavailable:raise
    except (OSError,etree.LxmlError,ValidationError,ValueError,RecoveryError) as exc:raise IndexUnavailable('index_manifest') from exc


def _shard_path(repo,gen,sid):
    return safe_path(repo.root,f'search_index/generations/{gen}/shard-{sid}.xml')


def _validate_shards(repo,root,entries,selected):
    try:
        for sid in sorted(selected):
            path=_shard_path(repo,root.get('generation_id'),sid);sha,count,size=entries[sid]
            if path.stat().st_size!=size or file_digest(path)!=sha:raise IndexUnavailable('index_checksum')
            actual=sum(1 for _ in read_rows(path,shard=sid,strict=True))
            if actual!=count:raise IndexUnavailable('index_count')
    except IndexUnavailable:raise
    except (OSError,etree.LxmlError,ValidationError,ValueError,RecoveryError) as exc:raise IndexUnavailable('index_shard') from exc


def _status(root):
    return SearchIndexStatus(True,root.get('generation_id'),root.get('built_at'),
        parse_integer(root.get('document_count')),parse_integer(root.get('posting_count')),parse_integer(root.get('bytes_written')))


def status(repo):
    try:
        root,entries=_read_ready(repo);_validate_shards(repo,root,entries,SHARDS)
        return _status(root)
    except IndexUnavailable as exc:return SearchIndexStatus(False,reason=exc.reason)


def rebuild(repo,tx):
    from .repository import _sync_directory, _write_file
    base=safe_path(repo.root,'search_index');base.mkdir(exist_ok=True)
    generations=safe_path(repo.root,'search_index/generations');generations.mkdir(exist_ok=True)
    gen=uuid.uuid4().hex;directory=safe_path(repo.root,f'search_index/generations/{gen}');directory.mkdir()
    runs=directory/'runs';runs.mkdir();published=False;publication_attempted=False
    metrics=dict(sort_buffer_peak_bytes=0,initial_run_count=0,max_merge_inputs=0)
    documents=0
    def rows():
        nonlocal documents
        for c in tx.iter_conversations():
            def texts():
                yield 0,'',c.title
                for m in c.messages:yield 1,m.id,m.content
            for kind,mid,value in texts():
                documents+=1;normalized=normalize_search_text(value)
                for i in range(len(normalized)-2):
                    gram=normalized[i:i+3];yield shard_for(gram),gram,c.id,kind,mid
            checkpoint(repo,'index_record_read')
    try:
        ordered=external_sort(rows(),runs,metrics,lambda event:checkpoint(repo,event))
        groups=itertools.groupby(ordered,key=lambda row:row[0]);group=next(groups,None);entries={}
        try:
            for sid in SHARDS:
                path=directory/f'shard-{sid}.xml'
                if group is not None and group[0]==sid:
                    count=write_rows(path,group[1],shard=sid);group=next(groups,None)
                else:count=write_rows(path,(),shard=sid)
                entries[sid]=(file_digest(path),count,path.stat().st_size)
                checkpoint(repo,'index_shard_written')
        finally:ordered.close()
        shutil.rmtree(runs)
        root=etree.Element('search_index',generation_id=gen,format_version='1',normalization_version=NORMALIZATION_VERSION,
                           built_at=utc_now(),document_count=str(documents),posting_count=str(sum(e[1] for e in entries.values())),
                           bytes_written=str(sum(e[2] for e in entries.values())))
        for sid,(sha,count,size) in entries.items():etree.SubElement(root,'shard',id=sid,sha256=sha,posting_count=str(count),bytes=str(size))
        _validate_shards(repo,root,entries,SHARDS)
        _sync_directory(directory);_sync_directory(generations)
        temp=base/f'ready-{gen}.tmp';payload=etree.tostring(root,encoding='UTF-8',xml_declaration=True)
        _write_file(temp,payload);checkpoint(repo,'index_before_publish')
        publication_attempted=True
        try:os.replace(temp,base/'ready.xml')
        except Exception as exc:
            raise IndexPublicationOutcomeUnknownError('Index publication uncertain; inspect get_search_index_status()') from exc
        published=True
        # Publication is the outcome; subsequent cleanup failures cannot turn it into failure.
        try:
            _sync_directory(base);checkpoint(repo,'index_published')
            for old in generations.iterdir():
                if old.name!=gen and re.fullmatch('[0-9a-f]{32}',old.name) and not old.is_symlink():shutil.rmtree(old)
            for old in base.glob('ready-*.tmp'):
                if not old.is_symlink():old.unlink()
            checkpoint(repo,'index_cleanup')
        except Exception:pass
        return replace(_status(root),**metrics)
    except BaseException:
        if not published and not publication_attempted:
            try:shutil.rmtree(directory)
            except OSError:pass
        raise


def _posting_list(repo,gen,gram):
    sid=shard_for(gram)
    rows=None
    try:
        rows=read_rows(_shard_path(repo,gen,sid),shard=sid,strict=True)
        for row in rows:
            if row[1]==gram:yield row[2:]
            elif row[1]>gram:break
    except IndexUnavailable:raise
    except (OSError,etree.LxmlError,ValidationError,ValueError,RecoveryError) as exc:raise IndexUnavailable('index_shard') from exc

    finally:
        if rows is not None:rows.close()


def _intersection(streams):
    if not streams:return
    values=[]
    try:
        for s in streams:values.append(next(s))
        while True:
            target=max(values)
            for i,s in enumerate(streams):
                while values[i]<target:values[i]=next(s)
            if all(v==target for v in values):
                yield target
                for i,s in enumerate(streams):values[i]=next(s)
    except StopIteration:return
    finally:
        for s in streams:s.close()


def indexed_hits(repo,tx,q,scope,source):
    root,entries=_read_ready(repo)
    grams=sorted({q[i:i+3] for i in range(len(q)-2)})[:8]
    _validate_shards(repo,root,entries,{shard_for(g) for g in grams})
    streams=[_posting_list(repo,root.get('generation_id'),g) for g in grams]
    candidates=_intersection(streams)
    try:
        for cid,group in itertools.groupby(candidates,key=lambda key:key[0]):
            if source is not None and cid!=source:
                for _ in group:pass
                continue
            try:c=tx.get(cid)
            except KeyError as exc:raise IndexUnavailable('index_candidate_missing') from exc
            active={m.id for m in c.context()}
            nodes={m.id:m for m in c.messages}
            for _,kind,mid in group:
                if kind==0:
                    value=normalize_search_text(c.title)
                    if q in value:yield SearchHit(cid,'title',None,None,preview(value,q),None)
                else:
                    node=nodes.get(mid)
                    if node is None:raise IndexUnavailable('index_candidate_missing')
                    if scope=='current' and mid not in active:continue
                    value=normalize_search_text(node.content)
                    if q in value:yield SearchHit(cid,'message',mid,node.role,preview(value,q),mid in active)
            del c,nodes,active
    finally:candidates.close()
