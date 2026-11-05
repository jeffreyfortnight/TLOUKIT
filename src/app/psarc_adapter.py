"""Read-only archive access and bounded, atomic extraction with explicit outcomes."""
import os
from pathlib import Path
import tempfile
from archive_io import Archive
from safe_paths import relative_path, destination

class PsarcError(ValueError):
    pass

def _safe_rel(name):
    try:
        return relative_path(name)
    except ValueError as ex:
        raise PsarcError(str(ex)) from ex

def toc_summary(psarc_path):
    a = Archive(psarc_path)
    try:
        return {'entries':len(a.entries),'psarc_blocks':len(a.blocks),
                'block_size':a.header['block_size'],'full_size':a.reader.full_size}
    finally:
        a.close()

def list_names(psarc_path):
    a = Archive(psarc_path)
    try:
        return sorted(set(a.names()))
    finally:
        a.close()

def extract_entries(psarc_path, wanted, out_raw, progress=None, cancel=None):
    result = dict(ok=0,skipped=0,errors=[],bytes=0,files=0,cancelled=False,status='Failed')
    a = None
    try:
        if cancel and cancel():
            result['cancelled'] = True
            return result
        a = Archive(psarc_path)
        names = list(dict.fromkeys(a.names()))
        wanted_set = set(wanted) if wanted is not None else None
        files = names if wanted_set is None else [n for n in names if n in wanted_set]
        missing = sorted(set(wanted or [])-set(names))
        result['errors'].extend(f'No archive entry: {n}' for n in missing)
        result['skipped'] += len(missing)
        result['files'] = len(files)+len(missing)
        destinations = set()
        for i,name in enumerate(files):
            if cancel and cancel():
                result['cancelled'] = True
                break
            tmp = None
            try:
                dest = destination(out_raw,name)
                identity = str(dest).casefold()
                if identity in destinations:
                    raise PsarcError('Windows output collision: '+name)
                destinations.add(identity)
                reader = a.entry(name)
                dest.parent.mkdir(parents=True,exist_ok=True)
                fd,tmpname = tempfile.mkstemp(prefix=dest.name+'.',suffix='.tloukit-tmp',dir=dest.parent)
                tmp = Path(tmpname)
                with os.fdopen(fd,'wb') as f:
                    for offset in range(0,reader.size,1024*1024):
                        if cancel and cancel():
                            result['cancelled'] = True
                            break
                        f.write(reader.read(offset,min(1024*1024,reader.size-offset)))
                    f.flush()
                    os.fsync(f.fileno())
                if result['cancelled']:
                    break
                if tmp.stat().st_size != reader.size:
                    raise ValueError('Extracted size mismatch')
                tmp.replace(dest)
                result['ok'] += 1
                result['bytes'] += reader.size
            except Exception as ex:
                result['errors'].append(f'{name}: {type(ex).__name__}: {ex}')
                result['skipped'] += 1
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
            if progress:
                progress(i+1,len(files),name)
    except Exception as ex:
        result['errors'].append(f'Archive failed: {type(ex).__name__}: {ex}')
    finally:
        if a is not None:
            a.close()
        result['status'] = ('Cancelled' if result['cancelled'] else
            'Partial' if result['ok'] and result['errors'] else
            'Failed' if result['errors'] or not result['ok'] else 'Success')
    return result
