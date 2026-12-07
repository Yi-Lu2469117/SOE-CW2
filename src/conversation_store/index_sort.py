"""External merge sorting; run XML is temporary derived data, never authoritative."""
import heapq
import os
import sys
from lxml import etree
from .index_io import read_rows, posting_element

SORT_BUFFER_BYTES=16*1024*1024
MERGE_FAN_IN=16


def write_rows(path,rows,*,shard=None):
    count=0
    with path.open('xb') as stream:
        with etree.xmlfile(stream,encoding='UTF-8') as writer:
            writer.write_declaration()
            with writer.element('run' if shard is None else 'postings',**({'format_version':'1'}|({'shard':shard} if shard is not None else {}))):
                for row in rows:writer.write(posting_element(row));count+=1
        stream.flush();os.fsync(stream.fileno())
    return count


def external_sort(rows,directory,metrics,checkpoint):
    """Yield sorted unique rows, using bounded batches and bounded merge fan-in.

    Run path metadata scales with the number of runs. The buffer estimate includes
    tuple/string/int sizes plus list pointer, not the entire Python process RSS.
    """
    runs=[];buffer=[];budget=0;serial=0
    def flush():
        nonlocal buffer,budget,serial
        path=directory/f'run-{serial:08d}.xml';serial+=1
        buffer.sort();write_rows(path,buffer);runs.append(path)
        buffer=[];budget=0;checkpoint('index_run_written')
    for row in rows:
        cost=sys.getsizeof(row)+sum(sys.getsizeof(v) for v in row)+8
        if buffer and budget+cost>SORT_BUFFER_BYTES:flush()
        buffer.append(row);budget+=cost
        metrics['sort_buffer_peak_bytes']=max(metrics['sort_buffer_peak_bytes'],budget)
        if budget>=SORT_BUFFER_BYTES:flush()
    if buffer:flush()
    metrics['initial_run_count']=len(runs)
    while len(runs)>MERGE_FAN_IN:
        next_runs=[]
        for start in range(0,len(runs),MERGE_FAN_IN):
            batch=runs[start:start+MERGE_FAN_IN];metrics['max_merge_inputs']=max(metrics['max_merge_inputs'],len(batch))
            streams=[read_rows(p) for p in batch];path=directory/f'run-{serial:08d}.xml';serial+=1
            try:write_rows(path,heapq.merge(*streams))
            finally:
                for stream in streams:stream.close()
            for old in batch:old.unlink()
            next_runs.append(path);checkpoint('index_merge_written')
        runs=next_runs
    metrics['max_merge_inputs']=max(metrics['max_merge_inputs'],len(runs))
    streams=[read_rows(p) for p in runs];previous=None
    try:
        for row in heapq.merge(*streams):
            if row!=previous:yield row;previous=row
    finally:
        for stream in streams:stream.close()
