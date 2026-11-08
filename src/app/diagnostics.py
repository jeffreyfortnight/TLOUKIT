"""Explicit self-checks for source and frozen builds. Writes only to the supplied directory."""
from pathlib import Path
import json,os,sys,time

def core(source,out):
    import glb_export as GX
    import glb_validate as GV
    from texture_catalog import Catalog,index_paths
    from material_export import export_asset
    from contextlib import closing
    source=Path(source).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    paks=sorted(source.glob('*.pak'))
    if not paks:raise ValueError('No .pak files in the supplied directory')
    result=GX.export_paks_to_glb(source,out/'geometry',lod_policy='all')
    records=result['glbs']+result.get('assemblies_built',[])
    validations=[GV.validate_file(out/'geometry'/r['file'],r) for r in records]
    db=out/'catalog.sqlite';indexed=index_paths(db,paks)
    with closing(Catalog(db)) as c:
        assets=c.assets();asset=next((a for a in assets if Path(a['path']).name=='joel-head.pak'),assets[0] if assets else None)
    materials=export_asset(db,asset['id'],out/'materials') if asset else {'status':'Unsupported'}
    report=dict(frozen=bool(getattr(sys,'frozen',False)),python=sys.version,source=str(source),
        paks=len(paks),export=result,index=indexed,validations=validations,materials=materials,
        # A pak with no geometry is a texture/data resource: skipping it is the
        # correct outcome, not a failure. Counting it as one made every run of
        # this check report ok=False, which is how a real regression would hide.
        unexpected_skips=[s for s in (result.get('skipped') or [])
                          if str(s.get('status') or '') != 'No geometry'],
        ok=bool(records) and all(v['ok'] for v in validations)
           and not [s for s in (result.get('skipped') or [])
                    if str(s.get('status') or '') != 'No geometry']
           and materials.get('status') in ('Success','Partial'))
    (out/'core_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['ok'] else 1


def ui(out, catalog=None, preview=None):
    """Launch the main window offscreen/visible, cycle the workspaces, grab a
    screenshot and save the state. The old texture-browser stages are gone
    with the browser itself (2026-11-05); `preview` is accepted for
    compatibility and ignored."""
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ['TLOUKIT_DATA_DIR']=str(out/'data')
    import settings as S
    paths=S.ensure_dirs();initial=S.load_settings()
    if catalog:
        import sqlite3
        with sqlite3.connect(catalog) as src,sqlite3.connect(paths['textures']) as dst:src.backup(dst)
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from ui_main import Main
    app=QApplication([]);w=Main();w.resize(1720,1000);w.show()
    start=time.monotonic()
    report=dict(frozen=bool(getattr(sys,'frozen',False)),qt_platform=app.platformName(),scale_factor=os.environ.get('QT_SCALE_FACTOR','1'),device_pixel_ratio=w.devicePixelRatioF(),
        restored_workspace=initial.get('workspace'))
    finished=[False]
    def save(*_):
        if finished[0]:return
        finished[0]=True
        try:w._save_state()
        except Exception:report['save_error']=True
        report['seconds']=time.monotonic()-start
        report['ok']=report.get('visible',False) and not report.get('error')
        (out/'ui_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        w.close();QTimer.singleShot(1000,app.quit)
    def begin():
        report['visible']=w.isVisible();report['native_window']=int(w.winId())
        report['workspaces']=w.workspace.count()
        w.grab().save(str(out/'main_window.png'))
        for i in range(w.workspace.count()):
            w.workspace.setCurrentIndex(i);app.processEvents()
        report['workspace_after_cycle']=w.workspace.currentIndex()
        save()
    QTimer.singleShot(1500,begin)
    def timeout():
        report['error']='UI timeout';save()
    QTimer.singleShot(60000,timeout)
    app.exec()
    return 0 if report.get('ok') else 1
