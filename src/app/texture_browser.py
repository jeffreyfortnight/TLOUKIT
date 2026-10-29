"""Embedded texture workstation. All parsing/decoding/export runs in workers."""
from pathlib import Path
from contextlib import closing
import io,json,time
from PySide6.QtCore import Qt,QTimer,Slot
from PySide6.QtGui import QImage,QPixmap,QPainter
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLineEdit,QComboBox,
    QLabel,QSplitter,QTableWidget,QTableWidgetItem,QTextEdit,QFileDialog,QTabWidget,
    QGraphicsView,QGraphicsScene,QHeaderView)
from jobs import Job
from texture_catalog import Catalog,index_paths,import_research,image_for
from material_export import export_asset,export_png


class ImageView(QGraphicsView):
    def __init__(self):
        super().__init__();self.setScene(QGraphicsScene(self));self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setBackgroundBrush(Qt.darkGray);self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.original=None
    def show_png(self,data,channel='RGBA'):
        self.original=data
        from PIL import Image
        im=Image.open(io.BytesIO(data)).convert('RGBA')
        if channel in 'RGBA' and len(channel)==1:im=im.getchannel(channel).convert('RGB')
        stream=io.BytesIO();im.save(stream,format='PNG')
        pix=QPixmap.fromImage(QImage.fromData(stream.getvalue()))
        self.scene().clear();self.scene().addPixmap(pix);self.scene().setSceneRect(0,0,pix.width(),pix.height())
        self.fitInView(self.sceneRect(),Qt.KeepAspectRatio)
    def wheelEvent(self,event):
        self.scale(1.2 if event.angleDelta().y()>0 else 1/1.2,1.2 if event.angleDelta().y()>0 else 1/1.2)
        event.accept()


class TextureBrowser(QWidget):
    def __init__(self,host):
        super().__init__(host);self.host=host;self.db=host.paths['textures'];self.job=None
        self.background={};self.query_serial=0;self.preview_serial=0;self.rows=[];self.offset=0
        self._link_serial=0;self._asset_serial=0
        self.selected=None;self.last_output='';self.viewer=None;self.assets=[];self.binding_rows=[]
        self.restoring=True
        with closing(Catalog(self.db)):pass
        root=QVBoxLayout(self);root.setContentsMargins(4,4,4,4);root.setSpacing(10)
        actions=QHBoxLayout()
        self.btn_game=QPushButton('Index game');self.btn_game.clicked.connect(self.index_game)
        self.btn_files=QPushButton('Add PAK / PSARC');self.btn_files.clicked.connect(self.add_files)
        self.btn_research=QPushButton('Import research');self.btn_research.clicked.connect(self.import_folder)
        self.btn_cancel=QPushButton('Cancel');self.btn_cancel.clicked.connect(self.cancel);self.btn_cancel.setEnabled(False)
        for b in (self.btn_game,self.btn_files,self.btn_research):actions.addWidget(b)
        actions.addStretch();actions.addWidget(self.btn_cancel);root.addLayout(actions)
        row=QHBoxLayout();self.mode=QComboBox();self.mode.addItems(['All Textures','Linked to Asset'])
        self.mode.setToolTip('All Textures: global catalogue, not filtered by asset. '
                             'Linked to Asset: table filtered to the selected asset.')
        self.scope=QLabel();self.scope.setWordWrap(True)
        self.asset=QComboBox();self.asset.setMinimumWidth(250);self.asset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.search=QLineEdit(self);self.search.setPlaceholderText('Search textures, paths, keys, materials, slots…');self.search.setClearButtonEnabled(True)
        # One global toolbar search is shared with this view. Keep the state/query
        # object here, but do not show a confusing second search field in this tab.
        self.search.hide()
        row.addWidget(self.mode);row.addWidget(self.scope,1);row.addWidget(self.asset,1);root.addLayout(row)
        filters=QHBoxLayout();self.fmt=QComboBox();self.fmt.addItems(['All formats','BC1','BC3','BC4','BC5','BC7','UNKNOWN 0x1C'])
        self.confidence=QComboBox();self.confidence.addItems(['Any confidence','Confirmed','Partially confirmed','Unresolved','Unsupported'])
        self.resolution=QComboBox();self.resolution.addItems(['Any size','≥ 256','≥ 512','≥ 1024','≥ 2048'])
        self.count=QLabel('Textures 0 of 0 · page 1/1');self.count.setObjectName('textureResultCount')
        self.count.setMinimumWidth(245)
        self.count.setToolTip('All indexed texture records matching the active search and filters. 300 rows per page; use the arrows to navigate.')
        self.prev=QPushButton('←');self.prev.setToolTip('Previous 300 texture records');self.next=QPushButton('→');self.next.setToolTip('Next 300 texture records')
        for x in (self.fmt,self.confidence,self.resolution):filters.addWidget(x)
        filters.addStretch();filters.addWidget(self.count);filters.addWidget(self.prev);filters.addWidget(self.next);root.addLayout(filters)
        self.split=QSplitter(Qt.Horizontal);root.addWidget(self.split,1)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['Texture / path','Key','Size','Format','Confidence','Source'])
        self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers);self.table.setAlternatingRowColors(True);self.table.verticalHeader().hide()
        self.table.setTextElideMode(Qt.ElideMiddle);self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setSectionsClickable(True);self.table.horizontalHeader().setSortIndicator(0,Qt.AscendingOrder)
        for i,w in enumerate((300,160,90,65,130,220)):self.table.setColumnWidth(i,w)
        self.table.itemSelectionChanged.connect(self.select_texture);self.split.addWidget(self.table)
        right=QWidget();rv=QVBoxLayout(right);rv.setContentsMargins(0,0,0,0)
        self.tabs=QTabWidget();self.image=ImageView();self.tabs.addTab(self.image,'2D · Texture')
        self.model_holder=QWidget();self.model_layout=QVBoxLayout(self.model_holder);self.model_layout.setContentsMargins(0,0,0,0)
        self.model_hint=QLabel('Select a model and press "3D".\nOnly assigned maps are shown; unknown slots stay open.')
        self.model_hint.setWordWrap(True);self.model_layout.addWidget(self.model_hint);self.tabs.addTab(self.model_holder,'3D · Model')
        rv.addWidget(self.tabs,3)
        viewrow=QHBoxLayout();self.channel=QComboBox();self.channel.addItems(['RGBA','R','G','B','A']);viewrow.addWidget(self.channel)
        self.lod=QComboBox();self.lod.addItem('LOD0',0);viewrow.addWidget(self.lod)
        self.btn_3d=QPushButton('3D');self.btn_3d.clicked.connect(self.preview_model);viewrow.addWidget(self.btn_3d)
        self.btn_png=QPushButton('Save PNG');self.btn_png.clicked.connect(self.save_png);viewrow.addWidget(self.btn_png);rv.addLayout(viewrow)
        self.inspector=QTextEdit();self.inspector.setReadOnly(True);self.inspector.setMinimumHeight(90);self.inspector.setMaximumHeight(140)
        self.inspector.setPlaceholderText('Select a texture: exact source, dimensions, evidence and unknown fields appear here.')
        rv.addWidget(self.inspector,1)
        self.binding=QComboBox();self.binding.setToolTip('Material and slot of the selected model');rv.addWidget(self.binding)
        choice=QHBoxLayout();self.role=QComboBox();self.role.addItems(['BaseColor','Normal','Roughness','AO','UNASSIGNED'])
        self.normal_y=QComboBox();self.normal_y.addItems(['Y: as stored','Y: invert'])
        self.alpha=QComboBox();self.alpha.addItems(['OPAQUE','MASK','BLEND']);self.alpha.setToolTip('Manual alpha: OPAQUE by default; MASK uses a 0.5 threshold; BLEND is transparency. Game shader semantics not proven.')
        choice.addWidget(self.role);choice.addWidget(self.normal_y);choice.addWidget(self.alpha);rv.addLayout(choice)
        assign=QHBoxLayout();self.btn_assign=QPushButton('Assign selected');self.btn_assign.clicked.connect(self.assign)
        self.btn_reset=QPushButton('Auto-select');self.btn_reset.clicked.connect(self.reset_assignment)
        assign.addWidget(self.btn_assign);assign.addWidget(self.btn_reset);rv.addLayout(assign)
        exports=QHBoxLayout();self.btn_glb=QPushButton('Export GLB · all LOD');self.btn_glb.clicked.connect(self.export_model)
        self.btn_blend=QPushButton('Export .blend');self.btn_blend.clicked.connect(self.export_blender)
        exports.addWidget(self.btn_glb);exports.addWidget(self.btn_blend);rv.addLayout(exports)
        self.split.addWidget(right);self.split.setSizes([850,600]);self.split.setStretchFactor(0,1);self.split.setStretchFactor(1,1)
        self.status=QLabel('Index is empty. Add sources or import unpacked research.');self.status.setWordWrap(True);root.addWidget(self.status)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(250);self.timer.timeout.connect(self.query)
        self.search.textChanged.connect(self.filter_changed)
        for x in (self.mode,self.fmt,self.confidence,self.resolution):x.currentIndexChanged.connect(self.filter_changed)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.asset.currentIndexChanged.connect(self.asset_changed);self.binding.currentIndexChanged.connect(self.binding_changed)
        self.table.horizontalHeader().sortIndicatorChanged.connect(self.filter_changed)
        self.prev.clicked.connect(lambda:self.page(-1));self.next.clicked.connect(lambda:self.page(1))
        self.channel.currentTextChanged.connect(lambda v:self.image.show_png(self.image.original,v) if self.image.original else None)
        self.refresh_assets();self.restore();self.restoring=False;self.mode_changed();self.query();self.update_actions()

    def mode_changed(self,*_):
        """Disambiguate global catalogue vs asset-filtered view (audit D).

        In All Textures the asset selector is hidden because it does NOT filter
        the table, and the scope label says the view is global. In Linked to
        Asset the selector is shown and the table is filtered to that asset.
        Runs immediately on every mode switch, including restores.
        """
        self._update_scope()
        if not self.restoring:
            self.filter_changed()

    def _update_scope(self):
        linked=self.mode.currentIndex()==1
        # A disabled asset selector looked like an active filter in the global
        # view. Hide it completely in All Textures; show it only when relevant.
        self.asset.setVisible(linked)
        if linked:
            label=self.asset.currentText() or '(no asset)'
            self.scope.setText(f'Linked to Asset · filtered to selected PAK: {label}')
            self.asset.setToolTip('Only textures linked to this asset are included. Search still applies.')
        else:
            self.scope.setText('Global catalogue · all indexed sources · search in the main toolbar')
            self.asset.setToolTip('Select an asset after switching to Linked to Asset.')

    def set_search(self, text):
        """Set the current view search from the single main-toolbar search field."""
        text = str(text or '')
        if self.search.text() != text:
            self.search.setText(text)  # textChanged schedules the debounced query
        elif not self.restoring:
            self.filter_changed()

    def state(self):
        return dict(mode=self.mode.currentIndex(),asset=self.asset.currentData(),search=self.search.text(),fmt=self.fmt.currentIndex(),
          confidence=self.confidence.currentIndex(),resolution=self.resolution.currentIndex(),header=bytes(self.table.horizontalHeader().saveState()).hex(),
          splitter=bytes(self.split.saveState()).hex(),selected=self.selected['id'] if self.selected else None,
          binding=self.binding.currentData(),channel=self.channel.currentText(),lod=self.lod.currentData())

    def restore(self):
        s=self.host.cfg.get('texture_browser',{})
        if not isinstance(s,dict):return
        for name in ('mode','fmt','confidence','resolution'):
            w=getattr(self,name);v=s.get(name,0)
            if isinstance(v,int) and 0<=v<w.count():w.setCurrentIndex(v)
        i=self.asset.findData(s.get('asset'));self.asset.setCurrentIndex(max(0,i));self.asset_changed()
        self.search.setText(s.get('search',''))
        self.channel.setCurrentText(s.get('channel','RGBA'))
        self.binding.setCurrentIndex(max(0,self.binding.findData(s.get('binding'))))
        self.lod.setCurrentIndex(max(0,self.lod.findData(s.get('lod',0))))
        self.restore_selected=s.get('selected')
        try:
            if s.get('header'):self.table.horizontalHeader().restoreState(bytes.fromhex(s['header']))
            if s.get('splitter'):self.split.restoreState(bytes.fromhex(s['splitter']))
        except (ValueError,TypeError):pass

    def refresh_assets(self):
        old=self.asset.currentData();self.asset.blockSignals(True);self.asset.clear()
        with closing(Catalog(self.db)) as c:self.assets=c.assets()
        for s in self.assets:
            label=s['inner_path'] or Path(s['path']).name
            self.asset.addItem(label,s['id']);self.asset.setItemData(self.asset.count()-1,s['path']+'!/'+s['inner_path'],Qt.ToolTipRole)
        self.asset.setCurrentIndex(max(0,self.asset.findData(old)));self.asset.blockSignals(False);self.asset_changed()

    def asset_changed(self,*_):
        # The real catalog holds ~1.4M bindings; loading one asset measured up to
        # 1.3 s on the user's machine. Tree clicks drive this slot, so the query
        # runs in a worker and the combos fill when it lands (latest request wins).
        sid=self.asset.currentData()
        self.binding.blockSignals(True);self.binding.clear();self.lod.clear()
        self.binding.blockSignals(False)
        self._asset_serial+=1;serial=self._asset_serial
        def work(progress=None,cancel=None,log=None):
            with closing(Catalog(self.db)) as c:rows=c.bindings(sid) if sid else []
            return dict(sid=sid,rows=rows,serial=serial)
        j=Job(work);self.background[j.job_id]=j
        j.signals.finished.connect(self._asset_done,Qt.QueuedConnection);j.start()
        self._update_scope();self.filter_changed();self.update_actions()

    @Slot(dict)
    def _asset_done(self,res):
        self.background.pop(res.get('job_id'),None)
        if res.get('serial')!=self._asset_serial:return
        self._apply_asset(res.get('sid'),res.get('rows') or [])

    def _apply_asset(self,sid,rows):
        self.binding_rows=rows
        self.binding.blockSignals(True);self.binding.clear();self.lod.clear()
        lods=set()
        for b in rows:
            d=json.loads(b['data']);lods.update(v for v in d['lods'] if v is not None)
            self.binding.addItem(b['material'].split(':')[0].rsplit('/',1)[-1]+' / '+b['slot'],b['id'])
            self.binding.setItemData(self.binding.count()-1,b['material']+'\n'+b['slot'],Qt.ToolTipRole)
        for lod in sorted(lods):self.lod.addItem('LOD'+str(lod),lod)
        self.binding.blockSignals(False)

    def link_asset(self,archive,path):
        # Called synchronously from every tree click on a PAK row; never touch
        # SQLite here. Resolve the asset in a worker, apply on the UI thread.
        self._link_serial+=1;serial=self._link_serial
        lookup=(str(Path(archive or path).resolve()),path if archive else '')
        def work(progress=None,cancel=None,log=None):
            with closing(Catalog(self.db)) as c:
                row=c.db.execute('SELECT id FROM sources WHERE path=? AND inner_path=?',lookup).fetchone()
            return dict(sid=row[0] if row else None,serial=serial)
        j=Job(work);self.background[j.job_id]=j
        j.signals.finished.connect(self._link_done,Qt.QueuedConnection);j.start()

    @Slot(dict)
    def _link_done(self,res):
        self.background.pop(res.get('job_id'),None)
        if res.get('serial')!=self._link_serial:return
        if res.get('sid') is not None:
            self.asset.setCurrentIndex(self.asset.findData(res['sid']));self.mode.setCurrentIndex(1)
            self.status.setText('Linked textures of the selected PAK (Linked to Asset mode)')
        else:self.status.setText('This PAK is not indexed yet. Action: Add PAK / PSARC, or Index game, then reselect the PAK.')

    def filter_changed(self,*_):
        if self.restoring:return
        self.offset=0;self.timer.start();self.host._save_timer.start()

    def page(self,direction):
        self.offset=max(0,self.offset+direction*300);self.query()

    def query(self):
        self.query_serial+=1;serial=self.query_serial
        header=self.table.horizontalHeader();sort=['name','key','width','format','confidence','source'][header.sortIndicatorSection()]
        args=dict(search=self.search.text(),linked=self.asset.currentData() if self.mode.currentIndex()==1 else None,
            fmt=self.fmt.currentText() if self.fmt.currentIndex() else '',confidence=self.confidence.currentText() if self.confidence.currentIndex() else '',
            min_size=[0,256,512,1024,2048][self.resolution.currentIndex()],order=sort,descending=header.sortIndicatorOrder()==Qt.DescendingOrder,offset=self.offset)
        def work(progress=None,cancel=None,log=None):
            with closing(Catalog(self.db)) as c:rows,total=c.query(**args)
            return dict(rows=rows,total=total,serial=serial)
        j=Job(work);self.background[j.job_id]=j;j.signals.finished.connect(self.query_done,Qt.QueuedConnection);j.start()

    @Slot(dict)
    def query_done(self,res):
        self.background.pop(res.get('job_id'),None)
        if res.get('serial')!=self.query_serial:return
        if res.get('errors'):self.status.setText(str(res['errors']));return
        selected=self.selected['id'] if self.selected else getattr(self,'restore_selected',None)
        self.rows=res['rows'];self.table.blockSignals(True);self.table.setRowCount(len(self.rows))
        index=-1
        for i,t in enumerate(self.rows):
            values=[t['name'],t['key'],f'{t["width"]} × {t["height"]}',t['format'],t['confidence'],t['inner_path'] or t['path']]
            for j,value in enumerate(values):
                item=QTableWidgetItem(value);item.setToolTip(value);self.table.setItem(i,j,item)
            if t['id']==selected:index=i
        self.table.blockSignals(False)
        if index>=0:self.table.selectRow(index)
        total=int(res['total']);shown=len(self.rows);page_size=300
        start=self.offset+1 if shown else 0;end=self.offset+shown
        pages=max(1,(total+page_size-1)//page_size);page=min(pages,self.offset//page_size+1)
        if total:
            self.count.setText(f'Textures {start:,}–{end:,} of {total:,} · page {page}/{pages}')
        else:
            self.count.setText('Textures 0 of 0 · page 1/1')
        self.count.setToolTip(f'{total:,} matching indexed texture records across the active source scope. {shown} rows on this page.')
        self.prev.setEnabled(self.offset>0);self.next.setEnabled(self.offset+shown<total)
        if not self.search.text().strip() and self.mode.currentIndex()==0:
            self.status.setText(f'Global texture catalogue · {total:,} matching records across indexed sources.')
        elif self.search.text().strip():
            self.status.setText(f"Search '{self.search.text().strip()}' · {total:,} matching texture records.")
        else:
            self.status.setText(f'Linked texture catalogue · {total:,} matching records.')
        # A prior selection must not leave a stale inspector/image visible after
        # filtering it out of the current results.
        if index < 0 and selected:
            self.selected=None
            self.inspector.clear()
            self.image.original=None
            self.image.scene().clear()
            self.update_actions()
        if self.host.workspace.currentIndex() == 1:
            self.host.status.showMessage(self.status.text())

    def select_texture(self):
        row=self.table.currentRow()
        if row<0 or row>=len(self.rows):return
        self.selected=self.rows[row];t=self.selected;d=json.loads(t['data'])
        self.show_inspector()
        self.preview_serial+=1;serial=self.preview_serial
        def work(progress=None,cancel=None,log=None):
            im,sha=image_for(t);stream=io.BytesIO();im.save(stream,format='PNG')
            return dict(png=stream.getvalue(),sha=sha,serial=serial)
        j=Job(work);self.background[j.job_id]=j;j.signals.finished.connect(self.preview_done,Qt.QueuedConnection);j.start()
        self.update_actions();self.host._save_timer.start()

    @Slot(dict)
    def preview_done(self,res):
        self.background.pop(res.get('job_id'),None)
        if res.get('serial')!=self.preview_serial:
            if res.get('errors'):self.status.setText(str(res['errors'][0]))
            return
        if res.get('png'):self.image.show_png(res['png'],self.channel.currentText());self.status.setText('PNG decoded · payload SHA-256: '+res['sha'])

    def _manual_choice(self, binding_id):
        """Read the saved manual choice without building a full Catalog.

        2026-10-26 review (§3.6): show_inspector() ran on every row click and
        opened Catalog(self.db), which mkdirs, sets PRAGMAs and runs a
        CREATE TABLE/INDEX script — schema writes on the UI thread for a
        one-row read. A read-only URI connection is enough and leaves the
        schema untouched.
        """
        import sqlite3
        from urllib.parse import quote
        try:
            uri = "file:" + quote(Path(self.db).resolve().as_posix(), safe="/:") + "?mode=ro"
            db = sqlite3.connect(uri, uri=True, timeout=5)
            try:
                db.row_factory = sqlite3.Row
                return db.execute('SELECT * FROM choices WHERE binding=?', (binding_id,)).fetchone()
            finally:
                db.close()
        except Exception:
            return None

    def show_inspector(self):
        t=self.selected;b=self.current_binding();value={}
        if t:
            value['texture']=dict(source=t['path'],virtual_path=t['inner_path'],key=t['key'],confidence=t['confidence'],evidence=t['evidence'],metadata=json.loads(t['data']))
        if b:
            row=self._manual_choice(b['id'])
            value['selected_slot']=dict(metadata=json.loads(b['data']),manual_choice=dict(row) if row else None,automatic_rule='Exact local key/path/primary role; larger direct candidates require decoded-content verification during export')
        self.inspector.setPlainText(json.dumps(value,ensure_ascii=False,indent=2))

    def current_binding(self):
        return next((b for b in self.binding_rows if b['id']==self.binding.currentData()),None)

    def binding_changed(self,*_):
        b=self.current_binding()
        if b and not self.restoring:
            self.search.setText(b['key'])
            if self.host.workspace.currentIndex()==1:
                self.host.set_texture_search_from_browser(b['key'])
            self.role.setCurrentText(b['role'] if b['role'] in ('BaseColor','Normal','AO','Roughness') else 'UNASSIGNED')
        self.show_inspector();self.update_actions()

    def assign(self):
        b=self.current_binding()
        if not b or not self.selected:return
        try:
            with closing(Catalog(self.db)) as c:c.select(b['id'],self.selected['id'],self.role.currentText(),'flip' if self.normal_y.currentIndex() else 'stored',self.alpha.currentText())
            self.show_inspector()
            self.status.setText('Manual choice saved for this material and all its LOD. Rebuild 3D / export.')
        except Exception as ex:self.status.setText(str(ex))

    def reset_assignment(self):
        b=self.current_binding()
        if b:
            with closing(Catalog(self.db)) as c:c.reset_choice(b['id'])
            self.status.setText('Auto-select restored. Only verified local maps; normals and alpha need a separate decision.')

    def update_actions(self):
        busy=self.job is not None;sid=self.asset.currentData();b=self.current_binding()
        for x in (self.btn_game,self.btn_files,self.btn_research):x.setEnabled(not busy)
        for x in (self.btn_3d,self.btn_glb):x.setEnabled(bool(sid) and not busy);x.setToolTip('Select an indexed model' if not sid else 'Operation running' if busy else '')
        self.btn_png.setEnabled(bool(self.selected) and not busy)
        allowed=bool(b and self.selected and b['key']==self.selected['key'])
        self.btn_assign.setEnabled(allowed and not busy);self.btn_assign.setToolTip('Select a candidate with the same key as the slot' if not allowed else 'Explicit manual assignment; source confidence is not raised')
        self.btn_reset.setEnabled(bool(b) and not busy);self.btn_blend.setEnabled(bool(self.last_output) and not busy)
        self.btn_blend.setToolTip('Export GLB first. External Blender is needed for .blend.')
        self.btn_cancel.setEnabled(busy)

    def start(self,fn,*args,kind='',**kwargs):
        if self.job:return
        self.kind=kind;self.job=Job(fn,*args,**kwargs)
        self.job.signals.progress.connect(self.progress,Qt.QueuedConnection)
        self.job.signals.message.connect(self.host._on_job_message,Qt.QueuedConnection)
        self.job.signals.finished.connect(self.finished,Qt.QueuedConnection)
        self.status.setText('Running…');self.update_actions();self.job.start()

    @Slot(int,int,str)
    def progress(self,done,total,name):self.status.setText(f'{done}/{total} · {name}')

    @Slot(dict)
    def finished(self,res):
        kind=self.kind;self.job=None;self.status.setText(f'{res.get("status","Failed")} · {res.get("ok",0)} · '+str(res.get('output',''))+(f' ({res["note"]})' if res.get('note') else ''))
        for error in res.get('errors',[])[:20]:self.host.log_msg('ERROR',error)
        for warning in res.get('warnings',[])[:20]:self.host.log_msg('WARNING',warning)
        self.host.log_msg('INFO',f'Texture Browser {kind}: {res.get("status","Failed")}')
        if self.host.workspace.currentIndex() == 1:
            self.host.status.showMessage(self.status.text())
        if kind=='index':self.refresh_assets();self.query()
        if kind in ('export','preview') and res.get('ok'):
            if kind=='export':self.last_output=res['output']
            if kind=='preview':
                files=res['files'];lod=self.lod.currentData()
                rec=next((f for f in files if f'/LOD{lod}/' in f['file'].replace('\\','/')),files[0])
                try:
                    if self.viewer is None:
                        from model_viewer import ModelViewer
                        self.viewer=ModelViewer(self);self.model_hint.hide();self.model_layout.addWidget(self.viewer)
                    self.viewer.load_glb(Path(res['output'])/rec['file']);self.tabs.setCurrentIndex(1)
                except Exception as ex:self.status.setText('3D unavailable: '+str(ex))
        self.update_actions()

    def index_game(self):
        paths=[e['path'] for e in self.host.archives]
        if not paths:self.status.setText('First point to the installed game folder in the Game section.');return
        self.start(index_paths,self.db,paths,kind='index')
    def add_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,'PAK / PSARC','','Resources (*.pak *.psarc)')
        if paths:self.start(index_paths,self.db,paths,kind='index')
    def import_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Unpacked texture_browser folder')
        if folder:self.start(import_research,self.db,folder,kind='index')
    def preview_model(self):self.start(export_asset,self.db,self.asset.currentData(),self.host.paths['cache']/'ModelPreview',kind='preview',lod_policy='all')
    def export_model(self):self.start(export_asset,self.db,self.asset.currentData(),self.host.paths['output_game'].parent/'Assets',kind='export',lod_policy='all')
    def save_png(self):self.start(export_png,self.db,self.selected['id'],self.host.paths['output_game'].parent/'Assets',kind='png')
    def export_blender(self):
        from blend_export import export_blend
        blender=self.host.cfg.get('blender_path','')
        if not blender or not Path(blender).is_file():
            blender,_=QFileDialog.getOpenFileName(self,'Select blender.exe','','Blender (blender.exe)')
            if not blender:return
            self.host.cfg['blender_path']=blender;self.host._autosave_state()
        self.start(export_blend,blender,Path(self.last_output)/'material_manifest.json',kind='blend')
    def cancel(self):
        if self.job:self.job.cancel();self.status.setText('Cancel requested…')
    def busy(self):return self.job is not None or bool(self.background) or bool(self.viewer and self.viewer.busy())
    def shutdown(self):
        self.timer.stop()
        if self.viewer:self.viewer.shutdown()
        for j in list(self.background.values())+([self.job] if self.job else []):j.cancel()
