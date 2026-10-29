"""Verify the delivered package manifest without third-party dependencies."""
from pathlib import Path
import hashlib,json,sys
root=Path(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parents[1]).resolve()
manifest=json.loads((root/'PACKAGE_MANIFEST.json').read_text(encoding='utf-8'))
errors=[]
for item in manifest['files']:
    path=(root/item['path']).resolve()
    if not path.is_relative_to(root):raise ValueError('Unsafe manifest path')
    if not path.is_file():errors.append(item['path']+': missing');continue
    raw=path.read_bytes()
    if len(raw)!=item['bytes'] or hashlib.sha256(raw).hexdigest()!=item['sha256']:errors.append(item['path']+': changed')
print(json.dumps(dict(files=len(manifest['files']),errors=errors,ok=not errors),indent=2))
raise SystemExit(bool(errors))
