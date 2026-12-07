"""FR09/FR12 business operations over one cross-record transaction boundary."""
from dataclasses import replace
import heapq
from .models import utc_now
from .sharing_models import (SharedMessage, SharedAttachment, SharedTurn, ShareSnapshot, ShareRecord,
    ShareSummary, SharePage, ShareMutationResult, DataPreferences, PreferencesMutationResult, DeleteAllResult)
from .exceptions import ShareNotFoundError, ShareAlreadyExistsError, ShareRevokedError
from .validation import require, identifier
from .pagination import exact_time, SortKey
from .share_pagination import encode_share_cursor, decode_share_cursor
from .record_codec import validate_preferences


def get_share_record(tx, share_id):
    try:return tx.get_record('share',share_id)
    except KeyError as exc:raise ShareNotFoundError(share_id) from exc


def cascade_targets(tx, conversation_ids=None):
    """Scan first, retain only IDs; staging while scanning remains prohibited."""
    selected=None if conversation_ids is None else set(conversation_ids)
    return [s.id for s in tx.iter_records('share')
            if s.revoked_at is None and (selected is None or s.conversation_id in selected)]


def stage_revocations(tx, share_ids):
    now=utc_now()
    for sid in share_ids:
        record=tx.get_record('share',sid)
        tx.stage_record('share',replace(record,revoked_at=now,snapshot=None))


class SharingServiceMixin:
    def create_share(self, conversation_id, share_id, response_ids, *, expected_endpoint_id):
        from .service import _message_inputs, _get, _checked_context
        _message_inputs(conversation_id,expected_endpoint_id);identifier(share_id,'share ID')
        require(isinstance(response_ids,(list,tuple)) and bool(response_ids),'Select a nonempty list/tuple of response IDs')
        selected=set()
        for rid in response_ids:
            identifier(rid,'response ID');require(rid not in selected,'Duplicate response selection');selected.add(rid)
        with self._repository.write_transaction() as tx:
            c=_get(tx,conversation_id);path,nodes=_checked_context(c,expected_endpoint_id)
            if tx.exists_record('share',share_id):raise ShareAlreadyExistsError(share_id)
            eligible={m.id for m in path if m.role=='assistant'}
            require(selected<=eligible,'Select assistant responses on the current path')
            attachments={a.id:a for a in c.attachments};turns=[];number=0
            for m in path:
                if m.role!='assistant':continue
                number+=1
                if m.id not in selected:continue
                require(m.state in ('stopped','completed'),'Generating response cannot be shared')
                u=nodes[m.parent_id]
                copies=tuple(SharedAttachment(attachments[a].filename,attachments[a].media_type,attachments[a].size_bytes) for a in u.attachment_ids)
                turns.append(SharedTurn(number,SharedMessage(u.id,'user',u.content,attachments=copies),
                                        SharedMessage(m.id,'assistant',m.content,m.state)))
            record=ShareRecord(share_id,c.id,utc_now(),snapshot=ShareSnapshot(c.title,tuple(turns)))
            tx.stage_record('share',record)
        return ShareMutationResult(share_id,True,tx.transaction_id)

    def get_share(self, share_id):
        identifier(share_id,'share ID')
        with self._repository.read_transaction() as tx:
            record=get_share_record(tx,share_id)
            if record.revoked_at is not None:raise ShareRevokedError(share_id)
            return record

    def list_shares(self, *, conversation_id=None, limit=50, cursor=None):
        if conversation_id is not None:identifier(conversation_id,'source conversation ID')
        require(type(limit) is int and 1<=limit<=1000,'limit must be an integer in 1..1000')
        boundary=None if cursor is None else decode_share_cursor(cursor,conversation_id)
        with self._repository.read_transaction() as tx:
            def candidates():
                for s in tx.iter_records('share'):
                    if conversation_id is not None and s.conversation_id!=conversation_id:continue
                    key=SortKey(False,*exact_time(s.created_at),s.id)
                    summary=ShareSummary(s.id,s.conversation_id,s.created_at,s.revoked_at is not None,s.revoked_at)
                    del s
                    if boundary is None or boundary<key:yield key,summary
            found=heapq.nsmallest(limit+1,candidates(),key=lambda pair:pair[0])
        page=found[:limit]
        next_cursor=encode_share_cursor(page[-1][0],conversation_id) if len(found)>limit else None
        return SharePage(tuple(s for _,s in page),next_cursor)

    def revoke_share(self, share_id):
        identifier(share_id,'share ID')
        with self._repository.write_transaction() as tx:
            record=get_share_record(tx,share_id);changed=record.revoked_at is None
            if changed:tx.stage_record('share',replace(record,revoked_at=utc_now(),snapshot=None))
        return ShareMutationResult(share_id,changed,tx.transaction_id)

    def get_data_preferences(self):
        with self._repository.read_transaction() as tx:
            try:return tx.get_record('preferences','collection')
            except KeyError:return DataPreferences()

    def set_data_preferences(self, *, allow_model_improvement):
        value=DataPreferences(allow_model_improvement);validate_preferences(value)
        with self._repository.write_transaction() as tx:
            try:current=tx.get_record('preferences','collection')
            except KeyError:current=DataPreferences()
            changed=current!=value
            if changed:tx.stage_record('preferences',value)
        return PreferencesMutationResult(changed,tx.transaction_id)

    def delete_all_conversations(self):
        with self._repository.write_transaction() as tx:
            ids=[c.id for c in tx.iter_conversations()]
            share_ids=cascade_targets(tx)
            for cid in ids:tx.stage_delete(cid)
            stage_revocations(tx,share_ids)
        return DeleteAllResult(len(ids),len(share_ids),tx.transaction_id)
