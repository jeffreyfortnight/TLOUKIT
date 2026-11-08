"""Offline Qt/OpenGL inspection of an exported GLB in its neutral pose.

Reads meshes, materials (base colour / metallic-roughness / AO / normal), the
skin's bone segments and per-mesh names. Rendering flags (textures, bones) and a
mesh filter are runtime switches — the CPU parse stays in the worker job.
"""
import math
import numpy as np
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QImage, QMatrix4x4, QVector3D, QSurfaceFormat
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtOpenGL import (QOpenGLShaderProgram, QOpenGLShader, QOpenGLBuffer,
                              QOpenGLTexture)
from glb_validate import GlbReader
from jobs import Job

VERT = '''#version 120
attribute vec3 position; attribute vec3 normal; attribute vec2 uv;
uniform mat4 mvp; varying vec3 N; varying vec3 P; varying vec2 T;
void main() { N=normal; P=position; T=uv; gl_Position=mvp*vec4(position,1.0); }
'''
FRAG = '''#version 120
varying vec3 N; varying vec3 P; varying vec2 T;
uniform sampler2D baseMap; uniform sampler2D roughMap;
uniform sampler2D aoMap; uniform sampler2D normalMap;
uniform vec3 baseFactor; uniform float roughFactor; uniform int hasNormal;
uniform vec3 eye; uniform int alphaMode; uniform float alphaFactor;
uniform int useTexture; uniform int studio; uniform int hair;
void main() {
 vec3 n=normalize(N); if (!gl_FrontFacing) n=-n;
 vec4 base = useTexture==1 ? texture2D(baseMap,T) : vec4(1.0,1.0,1.0,1.0);
 if (useTexture==1 && hasNormal==1) {
   vec3 q1=dFdx(P), q2=dFdy(P); vec2 st1=dFdx(T), st2=dFdy(T);
   float det=st1.x*st2.y-st1.y*st2.x;
   if (abs(det)>0.00000001) {
     vec3 tangent=normalize((q1*st2.y-q2*st1.y)/det);
     tangent=normalize(tangent-n*dot(n,tangent));
     vec3 bitangent=normalize(cross(n,tangent))*sign(det);
     n=normalize(mat3(tangent,bitangent,n)*(texture2D(normalMap,T).xyz*2.0-1.0));
   }
 }
 float alpha=base.a*alphaFactor;
 if (alphaMode==1) {
   // Coverage dithering: a fragment survives in proportion to its own alpha,
   // so a hair card keeps its full width and only the cut edge fades away.
   // A hard 0.5 threshold turned hair into a comb; a fixed 0.4..0.6 band
   // still threw away half of every strand sheet.
   // The curve is sharpened first: the flyaway sheets ship a mean alpha of
   // 0.16, and keeping exactly that fraction paints a dusty veil over the
   // head instead of separate strands.
   float a=smoothstep(0.08,0.55,alpha);
   float d=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);
   if (a < d) discard;
 }
 vec3 albedo=pow(base.rgb,vec3(2.2))*baseFactor;
 float rough=clamp((useTexture==1 ? texture2D(roughMap,T).g : 0.8)*roughFactor,0.04,1.0);
 float ao=useTexture==1 ? texture2D(aoMap,T).r : 1.0;
 vec3 key=normalize(vec3(0.38,0.60,0.70));
 vec3 fill=normalize(vec3(-0.72,0.20,0.30));
 vec3 back=normalize(vec3(-0.10,0.42,-0.90));
 vec3 V=normalize(eye-P);
 vec3 sky=vec3(0.58,0.63,0.72), ground=vec3(0.24,0.20,0.16);
 vec3 amb=mix(ground,sky,n.y*0.5+0.5)*0.52*ao;
 float d1=max(dot(n,key),0.0)*1.00;
 float d2=max(dot(n,fill),0.0)*0.24;
 float d3=max(dot(n,back),0.0);
 // Hair is a rough dielectric with a wide sheen, not polished plastic: the
 // specular lobe is capped so strands never flash like a hard surface.
 float specStrength=hair==1 ? 0.09 : 0.35;
 float specPower=hair==1 ? mix(40.0,5.0,rough) : mix(120.0,8.0,rough);
 float spec=pow(max(dot(n,normalize(key+V)),0.0),specPower)*(1.0-rough)*specStrength;
 float fres=pow(1.0-max(dot(n,V),0.0),hair==1 ? 2.6 : 3.0);
 float rim=fres*(0.16+0.30*d3)*(hair==1 ? 0.55 : 1.0);
 vec3 color;
 if (studio==1) {
   color=albedo*(amb+vec3(1.00,0.96,0.90)*d1+vec3(0.80,0.86,1.00)*d2)
         +vec3(spec)+rim*vec3(0.62,0.66,0.76);
   color=color/(color+vec3(1.0));
 } else {
   // Flat preview: one light, no rim, no tone map — the previous look.
   float flat_diff=max(dot(n,key),0.0);
   color=albedo*(0.30*ao+0.80*flat_diff)+vec3(spec*0.35);
 }
 gl_FragColor=vec4(pow(max(color,vec3(0.0)),vec3(1.0/2.2)),alphaMode==2 ? alpha : 1.0);
}
'''
LINE_VERT = '''#version 120
attribute vec3 position; uniform mat4 mvp;
void main() { gl_Position=mvp*vec4(position,1.0); }
'''
LINE_FRAG = '''#version 120
uniform vec3 color;
void main() { gl_FragColor=vec4(color,1.0); }
'''


def read_scene(path, progress=None, cancel=None, log=None):
    """CPU parsing is a worker job; GPU objects are created only by the UI thread."""
    r = GlbReader(path)
    g = r.g
    records = []
    bounds = []
    missing_images = 0
    parents = {c: i for i, n in enumerate(g.get('nodes', [])) for c in n.get('children', [])}

    def world(i):
        n = g['nodes'][i]
        if 'matrix' in n:
            m = np.array(n['matrix'], dtype=float).reshape(4, 4).T
        else:
            x, y, z, w = n.get('rotation', [0, 0, 0, 1])
            m = np.eye(4)
            m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) \
                @ np.diag(n.get('scale', [1, 1, 1]))
            m[:3, 3] = n.get('translation', [0, 0, 0])
        return world(parents[i]) @ m if i in parents else m

    def texture(info):
        nonlocal missing_images
        if not info:
            return None
        im = g['images'][g['textures'][info['index']]['source']]
        if 'bufferView' not in im:
            missing_images += 1
            return None
        v = g['bufferViews'][im['bufferView']]
        o = v.get('byteOffset', 0)
        return r.bin[o:o + v['byteLength']]

    for ni, node in enumerate(g.get('nodes', [])):
        if 'mesh' not in node:
            continue
        m = world(ni)
        mesh = g['meshes'][node['mesh']]
        mesh_name = mesh.get('name') or node.get('name') or f'mesh{ni}'
        for p in mesh['primitives']:
            if cancel and cancel():
                return dict(cancelled=True)
            if p.get('mode', 4) != 4:
                raise ValueError('Preview supports triangles only')
            a = p['attributes']
            pos = r.array(a['POSITION']).astype(float)
            pos = pos @ m[:3, :3].T + m[:3, 3]
            normal = r.array(a['NORMAL']).astype(float) if 'NORMAL' in a else np.tile([0, 1, 0], (len(pos), 1))
            normal = normal @ np.linalg.inv(m[:3, :3])
            normal /= np.maximum(np.linalg.norm(normal, axis=1)[:, None], 1e-12)
            uv = r.array(a['TEXCOORD_0']) if 'TEXCOORD_0' in a else np.zeros((len(pos), 2))
            indices = r.array(p['indices']).astype('<u4').reshape(-1)
            if len(indices) and indices.max() >= len(pos):
                raise ValueError('Preview index outside vertices')
            mat = g.get('materials', [])[p['material']] if 'material' in p else {}
            pbr = mat.get('pbrMetallicRoughness', {})
            # Hair gets its own specular response (wide sheen instead of a hard
            # lobe). The hint comes from the material the game ships, not from a
            # guess about the mesh: every hair material is named `.../hair-*`.
            mat_name = str(mat.get('name') or '').lower()
            is_hair = 'hair' in mat_name or 'strand_hair' in mesh_name.lower()
            records.append(dict(
                mesh=mesh_name,
                hair=1 if is_hair else 0,
                vertices=np.column_stack((pos, normal, uv))[indices].astype('<f4').tobytes(),
                indices=indices.tobytes(), count=len(indices),
                base=texture(pbr.get('baseColorTexture')),
                rough=texture(pbr.get('metallicRoughnessTexture')),
                ao=texture(mat.get('occlusionTexture')),
                normal=texture(mat.get('normalTexture')),
                factor=pbr.get('baseColorFactor', [1, 1, 1, 1])[:3],
                roughness=pbr.get('roughnessFactor', 1),
                alpha=mat.get('alphaMode', 'OPAQUE'),
                alpha_factor=pbr.get('baseColorFactor', [1, 1, 1, 1])[3]))
            bounds.extend((pos.min(axis=0), pos.max(axis=0)))

    # Bone segments: joint -> nearest joint ancestor, in world space.
    bones = []
    for skin in g.get('skins', []):
        joints = skin.get('joints', [])
        jset = set(joints)
        for j in joints:
            p = parents.get(j)
            while p is not None and p not in jset:
                p = parents.get(p)
            if p is None:
                continue
            a = world(j)[:3, 3]
            b = world(p)[:3, 3]
            bones.append((float(a[0]), float(a[1]), float(a[2]),
                          float(b[0]), float(b[1]), float(b[2])))

    if not bounds:
        raise ValueError('This GLB has no mesh (skeleton-only resource)')
    points = np.asarray(bounds)
    lo = points.min(axis=0)
    hi = points.max(axis=0)
    return dict(records=records, bones=bones, missing_images=missing_images,
                center=((lo + hi) * .5).tolist(),
                radius=float(np.linalg.norm(hi - lo) * .5))


class Canvas(QOpenGLWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.records = []
        self.pending = None
        self.program = None
        self.line_program = None
        self.bones = []
        self.bone_vbo = None
        self.show_textures = True
        self.show_bones = False
        self.studio = True
        self.clear_requested = False
        self.hidden = set()
        fmt = QSurfaceFormat()
        fmt.setVersion(2, 1)
        fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.setMinimumHeight(220)
        self.center = QVector3D()
        self.radius = 1.
        self.distance = 3.
        self.yaw = 0.
        self.pitch = 0.
        self.pan = QVector3D()
        self.last = None
        # 2026-11-05 (review): the canvas was mouse-only; arrow keys orbit,
        # +/- zoom, R/Home reset (keyPressEvent below)
        self.setFocusPolicy(Qt.StrongFocus)

    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.yaw += -4.0 if key == Qt.Key_Left else 4.0 if key == Qt.Key_Right else 0.0
            self.pitch = max(-89.0, min(89.0, self.pitch
                                        + (4.0 if key == Qt.Key_Up else -4.0)))
        elif key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(120)
        elif key in (Qt.Key_Minus, Qt.Key_Underscore):
            self.zoom(-120)
        elif key in (Qt.Key_R, Qt.Key_Home):
            self.reset_view()
        else:
            super().keyPressEvent(e)
            return
        e.accept()
        self.update()

    def initializeGL(self):
        try:
            self.f = self.context().functions()
            self.f.initializeOpenGLFunctions()
            self.program = QOpenGLShaderProgram(self)
            for kind, source in ((QOpenGLShader.Vertex, VERT), (QOpenGLShader.Fragment, FRAG)):
                if not self.program.addShaderFromSourceCode(kind, source):
                    raise RuntimeError(self.program.log())
            for i, name in enumerate(('position', 'normal', 'uv')):
                self.program.bindAttributeLocation(name, i)
            if not self.program.link():
                raise RuntimeError(self.program.log())
            self.line_program = QOpenGLShaderProgram(self)
            for kind, source in ((QOpenGLShader.Vertex, LINE_VERT), (QOpenGLShader.Fragment, LINE_FRAG)):
                if not self.line_program.addShaderFromSourceCode(kind, source):
                    raise RuntimeError(self.line_program.log())
            self.line_program.bindAttributeLocation('position', 0)
            if not self.line_program.link():
                raise RuntimeError(self.line_program.log())
            self.context().aboutToBeDestroyed.connect(self.cleanup, Qt.DirectConnection)
            fmt = self.context().format()
            self.owner.status.update(ready=True, opengl=f'{fmt.majorVersion()}.{fmt.minorVersion()}')
        except Exception as ex:
            self.owner.failed(str(ex))

    def clear_records(self):
        for r in self.records:
            r['vbo'].destroy()
            for t in r['textures']:
                t.destroy()
        self.records = []
        if self.bone_vbo is not None:
            self.bone_vbo.destroy()
            self.bone_vbo = None

    def cleanup(self):
        self.makeCurrent()
        self.clear_records()
        self.program = None
        self.line_program = None
        self.doneCurrent()

    def upload(self):
        data = self.pending
        self.pending = None
        self.clear_records()
        for cpu in data['records']:
            r = dict(cpu)
            r['vbo'] = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            r['vbo'].create()
            r['vbo'].bind()
            r['vbo'].allocate(cpu['vertices'], len(cpu['vertices']))
            r['vbo'].release()
            r['textures'] = []
            for key in ('base', 'rough', 'ao', 'normal'):
                im = QImage.fromData(cpu[key]) if cpu[key] else QImage(1, 1, QImage.Format_RGBA8888)
                if not cpu[key]:
                    im.fill(Qt.white)
                if im.isNull():
                    raise ValueError('Embedded PNG cannot be read')
                tex = QOpenGLTexture(im)
                tex.setMinMagFilters(QOpenGLTexture.Linear, QOpenGLTexture.Linear)
                tex.setWrapMode(QOpenGLTexture.Repeat)
                r['textures'].append(tex)
            self.records.append(r)
        self.bones = data.get('bones') or []
        if self.bones:
            raw = np.asarray(self.bones, dtype='<f4').reshape(-1)
            self.bone_vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
            self.bone_vbo.create()
            self.bone_vbo.bind()
            self.bone_vbo.allocate(raw.tobytes(), raw.nbytes)
            self.bone_vbo.release()
        self.center = QVector3D(*data['center'])
        self.radius = max(data['radius'], .001)
        self.reset_view()
        self.owner.status.update(loaded=True, meshes=len(self.records),
                                 triangles=sum(r['count'] // 3 for r in self.records),
                                 bones=len(self.bones),
                                 textured=sum(1 for r in self.records if r['base']),
                                 missing_images=data.get('missing_images', 0))
        self.owner.describe()

    def set_textures(self, on):
        self.show_textures = bool(on)
        self.update()

    def set_studio(self, on):
        self.studio = bool(on)
        self.update()

    def set_bones(self, on):
        self.show_bones = bool(on)
        self.update()

    def set_filter(self, names):
        """Show only the meshes whose name starts with one of the given prefixes."""
        names = {n for n in (names or []) if n}
        self.hidden = set()
        if names:
            for r in self.records:
                if not any(r['mesh'].startswith(n) or n in r['mesh'] for n in names):
                    self.hidden.add(r['mesh'])
        self.update()

    def reset_view(self):
        self.distance = self.radius * 3.
        self.yaw = 0.
        self.pitch = 0.
        self.pan = QVector3D()
        self.update()

    def paintGL(self):
        if not self.program or not self.owner.status.get('ready'):
            return
        try:
            f = self.f
            f.glClearColor(.075, .085, .10, 1)
            f.glClear(0x4000 | 0x0100)
            f.glEnable(0x0B71)
            f.glEnable(0x809D)  # GL_MULTISAMPLE
            f.glDisable(0x0B44)
            if self.clear_requested:
                self.clear_requested = False
                self.clear_records()
                return
            if self.pending:
                self.upload()
            if not self.records:
                return
            yaw = math.radians(self.yaw)
            pitch = math.radians(self.pitch)
            target = self.center + self.pan
            eye = target + QVector3D(math.sin(yaw) * math.cos(pitch), math.sin(pitch),
                                     math.cos(yaw) * math.cos(pitch)) * self.distance
            view = QMatrix4x4()
            view.lookAt(eye, target, QVector3D(0, 1, 0))
            projection = QMatrix4x4()
            projection.perspective(45., max(1, self.width()) / max(1, self.height()),
                                   self.radius * .005, self.radius * 100)
            p = self.program
            p.bind()
            p.setUniformValue(p.uniformLocation('mvp'), projection * view)
            p.setUniformValue(p.uniformLocation('eye'), eye)
            # Scalars go through raw GL on purpose. Qt's setUniformValue(int,
            # float) resolved to the wrong overload for uniform location 0 and
            # silently left alphaFactor at 0.0, which discarded every
            # alpha-tested fragment: hair, lashes and brows disappeared and
            # only the solid `hair-base` shell was left ("clay hair").
            f.glUniform1i(p.uniformLocation('useTexture'), 1 if self.show_textures else 0)
            f.glUniform1i(p.uniformLocation('studio'), 1 if self.studio else 0)
            for i, name in enumerate(('baseMap', 'roughMap', 'aoMap', 'normalMap')):
                f.glUniform1i(p.uniformLocation(name), i)
            for r in sorted(self.records, key=lambda r: r['alpha'] == 'BLEND'):
                if r['mesh'] in self.hidden:
                    continue
                f.glUniform1i(p.uniformLocation('alphaMode'),
                              {'OPAQUE': 0, 'MASK': 1, 'BLEND': 2}[r['alpha']])
                f.glUniform1f(p.uniformLocation('alphaFactor'), float(r['alpha_factor']))
                f.glUniform1i(p.uniformLocation('hair'), int(r.get('hair', 0)))
                if r['alpha'] == 'BLEND':
                    f.glEnable(0x0BE2)
                    f.glBlendFunc(0x0302, 0x0303)
                else:
                    f.glDisable(0x0BE2)
                f.glUniform3f(p.uniformLocation('baseFactor'), *[float(c) for c in r['factor'][:3]])
                f.glUniform1f(p.uniformLocation('roughFactor'), float(r['roughness']))
                f.glUniform1i(p.uniformLocation('hasNormal'),
                              int(bool(r['normal']) and self.show_textures))
                for i, tex in enumerate(r['textures']):
                    tex.bind(i)
                r['vbo'].bind()
                for i, (offset, count) in enumerate(((0, 3), (12, 3), (24, 2))):
                    p.enableAttributeArray(i)
                    p.setAttributeBuffer(i, 0x1406, offset, count, 32)
                f.glDrawArrays(0x0004, 0, r['count'])
                r['vbo'].release()
            p.release()
            if self.show_bones and self.bones and self.bone_vbo is not None:
                lp = self.line_program
                lp.bind()
                lp.setUniformValue(lp.uniformLocation('mvp'), projection * view)
                lp.setUniformValue(lp.uniformLocation('color'), QVector3D(0.95, 0.72, 0.25))
                f.glDisable(0x0B71)
                self.bone_vbo.bind()
                lp.enableAttributeArray(0)
                lp.setAttributeBuffer(0, 0x1406, 0, 3, 12)
                f.glDrawArrays(0x0001, 0, len(self.bones) * 2)
                self.bone_vbo.release()
                lp.release()
                f.glEnable(0x0B71)
            self.owner.status['frames'] = self.owner.status.get('frames', 0) + 1
        except Exception as ex:
            self.owner.failed(str(ex))

    def mousePressEvent(self, e):
        self.last = e.position()
        self.setFocus()

    def mouseMoveEvent(self, e):
        if self.last is None:
            return
        d = e.position() - self.last
        self.last = e.position()
        pan = bool(e.buttons() & Qt.MiddleButton) or bool(e.modifiers() & Qt.ShiftModifier)
        if pan:
            yaw = math.radians(self.yaw)
            scale = self.distance / max(1, self.height())
            self.pan += QVector3D(-d.x() * math.cos(yaw), d.y(), d.x() * math.sin(yaw)) * scale
        elif e.buttons() & Qt.LeftButton:
            # Drag right turns the model right (the camera orbits the other way).
            self.yaw -= d.x() * .5
            self.pitch = max(-89, min(89, self.pitch - d.y() * .5))
        elif e.buttons() & Qt.RightButton:
            yaw = math.radians(self.yaw)
            scale = self.distance / max(1, self.height())
            self.pan += QVector3D(-d.x() * math.cos(yaw), d.y(), d.x() * math.sin(yaw)) * scale
        self.update()

    def zoom(self, delta_y):
        """Zoom by wheel-like delta; shared by the wheel and the +/- keys."""
        self.distance = max(self.radius * .1, min(self.radius * 50,
                                                  self.distance * math.exp(-delta_y / 1000)))
        self.update()

    def wheelEvent(self, e):
        self.zoom(e.angleDelta().y())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self.reset_view()


class ModelViewer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.status = {'ready': False, 'loaded': False}
        self.jobs = {}
        self.latest = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Canvas(self)
        self.label = QLabel('Offline 3D · Loading…')
        self.label.setWordWrap(True)
        self.label.setObjectName('hint')
        self.loading = QProgressBar()
        self.loading.setRange(0, 0)
        self.loading.setTextVisible(True)
        self.loading.setFormat('loading the model…')
        self.loading.setMaximumHeight(12)
        self.loading.setVisible(False)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.loading)
        layout.addWidget(self.label)

    def describe(self):
        self.loading.setVisible(False)
        st = self.status
        extra = ''
        if st.get('meshes') and not st.get('textured'):
            extra += ' · no textures in this GLB (flat materials)'
        if st.get('bones'):
            extra += f" · {st['bones']} bones"
        if st.get('missing_images'):
            extra += f" · {st['missing_images']} texture(s) not embedded"
        self.label.setText(f"{st.get('meshes', 0)} meshes · LMB rotate · MMB/Shift pan · "
                           f"wheel zoom · double-click reset{extra}")

    def failed(self, error):
        self.status.update(error=error, ready=False)
        self.loading.setVisible(False)
        self.label.setText('3D unavailable: ' + error)

    def load_glb(self, path):
        for j in self.jobs.values():
            j.cancel()
        self.status['loaded'] = False
        self.label.setText('Preparing model…')
        self.loading.setVisible(True)
        self.canvas.clear_requested = True
        self.canvas.update()
        j = Job(read_scene, path)
        self.latest = j.job_id
        self.jobs[j.job_id] = j
        j.signals.finished.connect(self.loaded, Qt.QueuedConnection)
        j.start()

    @Slot(dict)
    def loaded(self, result):
        self.jobs.pop(result.get('job_id'), None)
        if result.get('job_id') != self.latest or result.get('cancelled'):
            return
        if result.get('errors'):
            self.failed(result['errors'][0])
            return
        self.canvas.pending = result
        self.canvas.update()

    def set_textures(self, on):
        self.canvas.set_textures(on)

    def set_studio(self, on):
        self.canvas.set_studio(on)

    def set_bones(self, on):
        self.canvas.set_bones(on)

    def set_filter(self, names):
        self.canvas.set_filter(names)

    def reset_view(self):
        self.canvas.reset_view()

    def busy(self):
        return bool(self.jobs)

    def shutdown(self):
        for j in self.jobs.values():
            j.cancel()
