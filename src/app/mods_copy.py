"""Background loose-file copy retaining source-relative paths and explicit status."""
from pathlib import Path
import shutil,tempfile,os
from safe_paths import destination

def copy_files(paths,source_root,output_root,progress=None,cancel=None,log=None):
    root=Path(source_root).resolve();ok=0;errors=[];size=0;stopped=False
    for i,path in enumerate(paths):
        if cancel and cancel():stopped=True;break
        tmp=None;fd=None
        try:
            src=Path(path).resolve();rel=src.relative_to(root).as_posix();dest=destination(output_root,rel)
            dest.parent.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(dir=dest.parent,suffix='.tmp');tmp=Path(name)
            with src.open('rb') as inp,os.fdopen(fd,'wb') as out:
                fd=None  # ownership moved to the fdopen context manager
                while chunk:=inp.read(1024*1024):
                    if cancel and cancel():stopped=True;break
                    out.write(chunk)
            if stopped:break
            tmp.replace(dest);ok+=1;size+=dest.stat().st_size
        except Exception as ex:errors.append(f'{path}: {ex}')
        finally:
            # 2026-10-30 (review): if opening the source failed the raw fd used
            # to leak, and unlinking an open temp file raised PermissionError
            # that replaced the real per-file error. Close and clean quietly.
            if fd is not None:
                try:os.close(fd)
                except OSError:pass
            if tmp:
                try:tmp.unlink(missing_ok=True)
                except OSError:pass
        if progress:progress(i+1,len(paths),str(path))
    return dict(ok=ok,skipped=len(paths)-ok,errors=errors,bytes=size,files=len(paths),cancelled=stopped,
                status='Cancelled' if stopped else 'Partial' if errors and ok else 'Failed' if errors else 'Success')
