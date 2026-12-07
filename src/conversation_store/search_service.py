"""Search under one consistent read scope; derived failures alone permit fallback."""
import heapq
from .validation import require, identifier
from .search_contract import (query_text, document_hits, hit_key, SearchPage,
                              encode_search_cursor, decode_search_cursor)


class SearchServiceMixin:
    def search(self, query, *, scope='current', conversation_id=None, limit=50, cursor=None, strategy='indexed'):
        from .service import _get
        q = query_text(query)
        require(isinstance(scope,str) and scope in ('current','all'), 'Invalid search scope')
        require(isinstance(strategy,str) and strategy in ('scan','indexed'), 'Invalid search strategy')
        require(type(limit) is int and 1 <= limit <= 1000, 'limit must be an integer in 1..1000')
        if conversation_id is not None: identifier(conversation_id)
        boundary = None if cursor is None else decode_search_cursor(cursor,q,scope,conversation_id)
        with self._repository.read_transaction() as tx:
            # Preserve missing/corrupt-source errors independently of index state.
            if conversation_id is not None:
                _get(tx, conversation_id)
            def scan():
                records = (_get(tx,conversation_id),) if conversation_id is not None else tx.iter_conversations()
                for c in records:
                    yield from document_hits(c,q,scope)
            def page(hits):
                return heapq.nsmallest(limit+1,(h for h in hits if boundary is None or hit_key(h)>boundary),key=hit_key)
            used, reason = 'scan', None
            if strategy == 'scan':
                found = page(scan())
            elif len(q)<3:
                reason = 'short_query';found=page(scan())
            else:
                # Derived-index errors alone permit a fresh scan in this same read scope.
                from .search_index import indexed_hits, IndexUnavailable
                try:
                    found=page(indexed_hits(self._repository,tx,q,scope,conversation_id));used='indexed'
                except IndexUnavailable as exc:
                    reason=exc.reason;found=page(scan())
        items=tuple(found[:limit])
        next_cursor=encode_search_cursor(hit_key(items[-1]),q,scope,conversation_id) if len(found)>limit else None
        return SearchPage(items,next_cursor,used,reason)

    def rebuild_search_index(self):
        from .search_index import rebuild
        with self._repository.maintenance_transaction() as tx:
            return rebuild(self._repository,tx)

    def get_search_index_status(self):
        from .search_index import status
        with self._repository.read_transaction():
            return status(self._repository)
