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
        ok=bool(records) and all(v['ok'] for v in validations) and not result['skipped'] and materials.get('status') in ('Success','Partial'))
    (out/'core_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['ok'] else 1


def ui(out,catalog=None,preview=None):
    import sqlite3
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ['TLOUKIT_DATA_DIR']=str(out/'data')
    import settings as S
    paths=S.ensure_dirs();initial=S.load_settings()
    if catalog:
        with sqlite3.connect(catalog) as src,sqlite3.connect(paths['textures']) as dst:src.backup(dst)
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from ui_main import Main
    app=QApplication([]);w=Main();w.resize(1720,1000);w.show();w.workspace.setCurrentIndex(1)
    tb=w.texture_browser;start=time.monotonic()
    report=dict(frozen=bool(getattr(sys,'frozen',False)),qt_platform=app.platformName(),scale_factor=os.environ.get('QT_SCALE_FACTOR','1'),device_pixel_ratio=w.devicePixelRatioF(),
        restored_workspace=initial.get('workspace'),restored_texture_state=initial.get('texture_browser',{}))
    finished=False;stage=0
    def save():
        nonlocal finished
        if finished:return
        finished=True
        w._save_state();report['saved_texture_state']=tb.state();report['seconds']=time.monotonic()-start
        report['ok']=report.get('visible',False) and report.get('image_loaded',False) and (not preview or report.get('opengl',{}).get('frames',0)>0) and not report.get('error')
        (out/'ui_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        w.close();QTimer.singleShot(1000,app.quit)
    def begin():
        report['visible']=w.isVisible();report['native_window']=int(w.winId())
        i=next((i for i in range(tb.asset.count()) if tb.asset.itemText(i)=='joel-head.pak'),0)
        tb.asset.setCurrentIndex(i);tb.mode.setCurrentIndex(1);tb.search.setText('g_tNdFetchBaseColor01Map')
        QTimer.singleShot(1200,select)
    def select():
        if tb.background:QTimer.singleShot(200,select);return
        report['rows']=tb.table.rowCount()
        if tb.table.rowCount():tb.table.selectRow(0)
        QTimer.singleShot(800,model)
    def model():
        if tb.background:QTimer.singleShot(200,model);return
        report['image_loaded']=bool(tb.image.original);w.grab().save(str(out/'texture_browser_2d.png'))
        if not preview:save();return
        from model_viewer import ModelViewer
        tb.viewer=ModelViewer(tb);tb.model_hint.hide();tb.model_layout.addWidget(tb.viewer);tb.tabs.setCurrentIndex(1)
        tb.viewer.load_glb(preview);QTimer.singleShot(500,check)
    def check():
        nonlocal stage
        status=dict(tb.viewer.status)
        if status.get('error'):report['error']=status['error'];report['opengl']=status;save();return
        if status.get('loaded') and status.get('frames',0)>0:
            if stage==0:
                w.grab().save(str(out/'texture_browser_3d.png'))
                im=tb.viewer.canvas.grabFramebuffer();report['frame_size']=[im.width(),im.height()]
                import hashlib
                report['frame_before']=hashlib.sha256(bytes(im.constBits())).hexdigest()
                tb.viewer.canvas.yaw+=35;tb.viewer.canvas.update();stage=1;QTimer.singleShot(300,check);return
            import hashlib
            frame=tb.viewer.canvas.grabFramebuffer()
            report['orbit_changes_frame']=report['frame_before']!=hashlib.sha256(bytes(frame.constBits())).hexdigest()
            report['opengl']=status;save();return
        if time.monotonic()-start>40:report['error']='3D timeout';save();return
        QTimer.singleShot(250,check)
    QTimer.singleShot(1200,begin)
    def timeout():report['error']='UI timeout';save()
    QTimer.singleShot(60000,timeout)
    app.exec()
    return 0 if report.get('ok') else 1
