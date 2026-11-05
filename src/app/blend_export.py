"""Optional Blender subprocess; publish a scene only after geometry/image checks."""
from pathlib import Path
import json
import os
import subprocess
import time


def _log_reason(log_text: str) -> str:
    """The most useful line of a Blender log (the real reason a scene failed).

    2026-10-28 (user report): the dialog only said "scene was not published; see
    <log>" while the actual cause was an ImportError inside Blender. Blender
    exits 0 even when its Python script raises, so the log is the only witness.
    """
    if not log_text:
        return ""
    import re
    exc = re.compile(r"^(ImportError|ModuleNotFoundError|AttributeError|ValueError|"
                     r"TypeError|KeyError|RuntimeError|AssertionError|OSError|"
                     r"FileNotFoundError|Error):\s*(.+)$")
    reason = ""
    for line in log_text.splitlines():
        m = exc.match(line.strip())
        if m and m.group(2).strip() and m.group(2).strip() != "Python: Traceback (most recent call last):":
            reason = f"{m.group(1)}: {m.group(2).strip()}"
    loc = ""
    for line in log_text.splitlines():
        if line.strip().startswith("Location:"):
            loc = line.strip()
    if reason and loc:
        return f"{reason} ({loc})"
    if reason:
        return reason
    tail = [ln.strip() for ln in log_text.splitlines() if ln.strip()]
    return tail[-1][:300] if tail else ""


def export_blend(blender, manifest, progress=None, cancel=None, log=None, fmt='blend'):
    """Build a Blender scene from the exported GLBs.

    fmt='blend' writes scene.blend; fmt='fbx' writes scene.fbx with the same
    rebuilt materials (textures copied beside it).
    """
    if not blender or not Path(blender).is_file():
        return dict(ok=0, status='Failed', errors=['Blender executable is required for scene export'])
    fmt = 'fbx' if str(fmt).lower() == 'fbx' else 'blend'
    script = Path(__file__).parent / 'resources' / 'export_blend_scene.py'
    out = Path(manifest).parent / ('scene.fbx' if fmt == 'fbx' else 'scene.blend')
    # Generate into a temporary sibling. Never delete/overwrite a user's previous
    # valid scene until Blender and the geometry-position audit both pass.
    build_out = out.with_name(out.stem + '.building' + out.suffix)
    build_report = build_out.with_name(build_out.stem + '_geometry_validation.json')
    geometry_report = out.with_name('scene_geometry_validation.json')
    build_log = out.with_name(out.stem + '.building.blender.log')
    final_log = out.with_suffix('.blender.log')
    for stale in (build_out, build_report):
        try:
            if stale.is_file():
                stale.unlink()
        except OSError as ex:
            return dict(ok=0, status='Failed', errors=[f'cannot clear previous temporary result {stale}: {ex}'])
    try:
        with build_log.open('w', encoding='utf-8') as logstream:
            proc = subprocess.Popen(
                [str(blender), '--background', '--factory-startup', '--python', str(script),
                 '--', str(manifest), str(build_out), fmt],
                stdout=logstream, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            started = time.monotonic()
            while proc.poll() is None:
                if cancel and cancel():
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    return dict(ok=0, status='Cancelled', cancelled=True, output=str(build_log))
                if time.monotonic() - started > 1800:
                    proc.kill()
                    proc.wait()
                    return dict(ok=0, status='Failed', errors=['Blender exceeded 30 minutes'], output=str(build_log))
                time.sleep(.15)
    except Exception as ex:
        return dict(ok=0, status='Failed', errors=[f'Blender process failed: {type(ex).__name__}: {ex}'],
                    output=str(build_log))

    log_text = build_log.read_text(encoding='utf-8', errors='replace') if build_log.exists() else ''
    scene_written = proc.returncode == 0 and build_out.is_file() and 'TLOUKIT_BLEND_SAVED' in log_text
    if not scene_written:
        # Preserve the previous final scene. Keep build log/report as failure evidence.
        reason = _log_reason(log_text)
        return dict(ok=0, status='Failed', output=str(out), diagnostic_log=str(build_log),
                    geometry_report=str(build_report) if build_report.is_file() else '',
                    errors=[f'Blender exit {proc.returncode}; scene was not published'
                            + (f': {reason}' if reason else '')
                            + f' (log: {build_log})'])

    try:
        if not build_report.is_file():
            raise ValueError('geometry validation report was not produced')
        geometry_data = json.loads(build_report.read_text(encoding='utf-8'))
        if geometry_data.get('status') != 'PASS':
            raise ValueError('neutral-pose geometry checks did not pass')
        failed = [r for r in geometry_data.get('files', []) if not r.get('geometry_position_ok')]
        if failed:
            raise ValueError(f'{len(failed)} input GLB geometry-position check(s) failed')
    except Exception as ex:
        return dict(ok=0, status='Failed', output=str(out), diagnostic_log=str(build_log),
                    geometry_report=str(build_report),
                    errors=[f'.blend scene not published because geometry verification failed: {ex}; see {build_log}'])

    # A .blend without its textures is Partial, never silent Success.
    import re
    saved = skipped = total = None
    for line in log_text.splitlines():
        match = re.match(r'TLOUKIT_BLEND_IMAGES saved=(\d+) skipped=(\d+) total=(\d+)', line)
        if match:
            saved, skipped, total = map(int, match.groups())
    if total is None:
        # no marker at all: the scene script never reached image extraction, so
        # publishing would ship an unchecked texture state
        return dict(ok=0, status='Failed', output=str(out), diagnostic_log=str(build_log),
                    geometry_report=str(build_report), geometry_validation=geometry_data,
                    errors=['the scene script reported no image extraction marker '
                            '(TLOUKIT_BLEND_IMAGES); scene not published'])
    warnings = []
    if total > 0 and saved == 0:
        return dict(ok=0, status='Failed', output=str(out), diagnostic_log=str(build_log),
                    geometry_report=str(build_report), geometry_validation=geometry_data,
                    errors=[f'geometry passed, but no images were extracted (0/{total}); scene not published'])
    if skipped:
        warnings.append(f'{skipped} images skipped; see Blender log')

    try:
        # Publish scene and evidence atomically after successful validation. os.replace
        # may replace an earlier scene only at this final, proven-successful stage.
        os.replace(str(build_out), str(out))
        os.replace(str(build_report), str(geometry_report))
        os.replace(str(build_log), str(final_log))
    except OSError as ex:
        return dict(ok=0, status='Failed', output=str(out), geometry_report=str(geometry_report),
                    diagnostic_log=str(build_log), errors=[f'validated scene could not be published atomically: {ex}'])

    return dict(ok=1, status='Partial' if warnings else 'Success', output=str(out), format=fmt,
                geometry_report=str(geometry_report), geometry_validation=geometry_data,
                errors=[], warnings=warnings, blender_log=str(final_log))
