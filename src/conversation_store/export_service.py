"""Consistent incremental export with no-clobber atomic hard-link publication."""
import os
from pathlib import Path
import tempfile
from lxml import etree
from .models import utc_now
from .sharing_models import DataPreferences, ExportResult
from .record_codec import encode_record
from .validation import require
from .exceptions import ExportOutcomeUnknownError


class ExportServiceMixin:
    def _export_checkpoint(self,event):
        hook=getattr(self,'_export_fault_hook',None)
        if hook is not None:hook(event)

    def export_collection(self,destination):
        require(isinstance(destination,(str,os.PathLike)),'Export destination must be a path')
        requested=Path(destination).expanduser()
        require(requested.name not in ('','.', '..'),'Export destination must name a file')
        parent=requested.parent.resolve(strict=True)
        require(parent.is_dir(),'Export parent must be a directory')
        require(not parent.is_relative_to(self._repository.root),'Export must be outside storage root')
        target=parent/requested.name
        directory_fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        temporary=None;published=False;unknown=False;raw_fd=None
        try:
            # lexists rejects a dangling symlink too. The link call enforces this again atomically.
            if os.path.lexists(target):raise FileExistsError(str(target))
            fd,temporary=tempfile.mkstemp(prefix='.cw2-export-',suffix='.tmp',dir=parent)
            raw_fd=fd
            temporary=Path(temporary)
            counts=[0,0,0]
            with self._repository.read_transaction() as tx:
                with os.fdopen(fd,'wb') as stream:
                    raw_fd=None
                    with etree.xmlfile(stream,encoding='UTF-8') as writer:
                        writer.write_declaration()
                        with writer.element('collection_export',format_version='1',exported_at=utc_now()):
                            try:pref=tx.get_record('preferences','collection')
                            except KeyError:pref=DataPreferences()
                            writer.write(etree.fromstring(encode_record('preferences',pref)))
                            with writer.element('conversations'):
                                for c in tx.iter_conversations():
                                    writer.write(etree.fromstring(encode_record('conversation',c)))
                                    counts[0]+=1;del c
                                    self._export_checkpoint('record_written')
                            with writer.element('shares'):
                                for s in tx.iter_records('share'):
                                    writer.write(etree.fromstring(encode_record('share',s)))
                                    counts[1 if s.revoked_at is None else 2]+=1;del s
                                    self._export_checkpoint('record_written')
                    stream.flush();os.fsync(stream.fileno());size=os.fstat(stream.fileno()).st_size
                self._export_checkpoint('before_publish')
                try:
                    os.link(temporary.name,target.name,src_dir_fd=directory_fd,dst_dir_fd=directory_fd,follow_symlinks=False)
                    published=True
                except OSError as exc:
                    # A wrapper/OS error may occur after link publication; distinguish from a collision.
                    try:
                        a=os.stat(temporary.name,dir_fd=directory_fd,follow_symlinks=False)
                        try:b=os.stat(target.name,dir_fd=directory_fd,follow_symlinks=False)
                        except FileNotFoundError:b=None
                        published=b is not None and (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino)
                    except OSError as probe:
                        unknown=True
                        raise ExportOutcomeUnknownError(target) from probe
                    if not published:raise exc
            # Once published, cleanup/diagnostic failures cannot change the complete result.
            try:
                self._export_checkpoint('published')
                os.unlink(temporary.name,dir_fd=directory_fd)
                self._export_checkpoint('cleanup')
                os.fsync(directory_fd)
            except Exception:
                pass
            return ExportResult(target,*counts,size)
        finally:
            if raw_fd is not None:os.close(raw_fd)
            if not published and not unknown and temporary is not None:
                try:os.unlink(temporary.name,dir_fd=directory_fd)
                except OSError:pass
            os.close(directory_fd)
