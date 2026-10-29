import json, pathlib
base = json.loads(pathlib.Path(r'C:\TLOUKIT\ASTRA ULTRA HIGH OUTPUT\work\package\manifest.json').read_text(encoding='utf-8'))
new = json.loads(pathlib.Path(r'C:\TLOUKIT\m3_work\package\manifest.json').read_text(encoding='utf-8'))
print('baseline entries:', len(base), 'm3 entries:', len(new))
assert len(base) == len(new) == 123, (len(base), len(new))
bb = {e['file']: e for e in base}
mismatch = 0
for e in new:
  b = bb.get(e['file'])
  if b is None:
    print('NEW FILE not in baseline:', e['file']); mismatch += 1; continue
  for k in ('meshes', 'vertices', 'triangles', 'sources'):
    if e.get(k) != b.get(k):
      print('DIFF', e['file'], k, b.get(k), '->', e.get(k)); mismatch += 1
print('per-asset mismatches:', mismatch)
# skeleton check on one M3 GLB (joel body part): joints count vs joel-skel 893 via manifest-adjacent data
print('M3 manifest comparison done')
