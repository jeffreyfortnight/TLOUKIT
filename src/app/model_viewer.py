"""Offline Qt/OpenGL inspection of exported GLB in its neutral pose."""
import math
import numpy as np
from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QImage, QMatrix4x4, QVector3D, QSurfaceFormat
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtOpenGL import QOpenGLShaderProgram, QOpenGLShader, QOpenGLBuffer, QOpenGLTexture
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
void main() {
 vec3 n=normalize(N); if (!gl_FrontFacing) n=-n;
 if (hasNormal==1) {
   vec3 q1=dFdx(P), q2=dFdy(P); vec2 st1=dFdx(T), st2=dFdy(T);
   float det=st1.x*st2.y-st1.y*st2.x;
   if (abs(det)>0.00000001) {
     vec3 tangent=normalize((q1*st2.y-q2*st1.y)/det);
     tangent=normalize(tangent-n*dot(n,tangent));
     vec3 bitangent=normalize(cross(n,tangent))*sign(det);
     n=normalize(mat3(tangent,bitangent,n)*(texture2D(normalMap,T).xyz*2.0-1.0));
   }
 }
 float alpha=texture2D(baseMap,T).a*alphaFactor;
 if (alphaMode==1 && alpha<0.5) discard;
 vec3 color=pow(texture2D(baseMap,T).rgb,vec3(2.2))*baseFactor;
 float rough=clamp(texture2D(roughMap,T).g*roughFactor,0.04,1.0);
 float ao=texture2D(aoMap,T).r;
 vec3 light=normalize(vec3(0.4,0.7,1.0));
 float diffuse=max(dot(n,light),0.0);
 float spec=pow(max(dot(n,normalize(light+normalize(eye-P))),0.0),mix(96.0,3.0,rough));
 color=color*(0.3*ao+0.8*diffuse)+vec3(spec*(1.0-rough)*0.12);
 gl_FragColor=vec4(pow(max(color,vec3(0.0)),vec3(1.0/2.2)),alphaMode==2 ? alpha : 1.0);
}
'''


def read_scene(path, progress=None, cancel=None, log=None):
    """CPU parsing is a worker job; GPU objects are created only by the UI thread."""
    r=GlbReader(path);g=r.g;records=[];bounds=[]
    parents={c:i for i,n in enumerate(g.get('nodes',[])) for c in n.get('children',[])}
    def world(i):
        n=g['nodes'][i]
        if 'matrix' in n:m=np.array(n['matrix'],dtype=float).reshape(4,4).T
        else:
            x,y,z,w=n.get('rotation',[0,0,0,1]);m=np.eye(4)
            m[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])@np.diag(n.get('scale',[1,1,1]))
            m[:3,3]=n.get('translation',[0,0,0])
        return world(parents[i])@m if i in parents else m
    def texture(info):
        if not info:return None
        im=g['images'][g['textures'][info['index']]['source']]
        if 'bufferView' not in im:raise ValueError('Preview requires embedded images')
        v=g['bufferViews'][im['bufferView']];o=v.get('byteOffset',0)
        return r.bin[o:o+v['byteLength']]
    for ni,node in enumerate(g.get('nodes',[])):
        if 'mesh' not in node:continue
        m=world(ni)
        for p in g['meshes'][node['mesh']]['primitives']:
            if cancel and cancel():return dict(cancelled=True)
            if p.get('mode',4)!=4:raise ValueError('Preview supports triangles only')
            a=p['attributes'];pos=r.array(a['POSITION']).astype(float);pos=pos@m[:3,:3].T+m[:3,3]
            normal=r.array(a['NORMAL']).astype(float) if 'NORMAL' in a else np.tile([0,1,0],(len(pos),1))
            normal=normal@np.linalg.inv(m[:3,:3]);normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-12)
            uv=r.array(a['TEXCOORD_0']) if 'TEXCOORD_0' in a else np.zeros((len(pos),2))
            indices=r.array(p['indices']).astype('<u4').reshape(-1)
            if len(indices) and indices.max()>=len(pos):raise ValueError('Preview index outside vertices')
            mat=g.get('materials',[])[p['material']] if 'material' in p else {};pbr=mat.get('pbrMetallicRoughness',{})
            records.append(dict(vertices=np.column_stack((pos,normal,uv))[indices].astype('<f4').tobytes(),indices=indices.tobytes(),count=len(indices),
                base=texture(pbr.get('baseColorTexture')),rough=texture(pbr.get('metallicRoughnessTexture')),ao=texture(mat.get('occlusionTexture')),
                normal=texture(mat.get('normalTexture')),factor=pbr.get('baseColorFactor',[1,1,1,1])[:3],roughness=pbr.get('roughnessFactor',1),alpha=mat.get('alphaMode','OPAQUE'),alpha_factor=pbr.get('baseColorFactor',[1,1,1,1])[3]))
            bounds.extend((pos.min(axis=0),pos.max(axis=0)))
    if not bounds:raise ValueError('This GLB has no mesh (skeleton-only resource)')
    points=np.asarray(bounds);lo=points.min(axis=0);hi=points.max(axis=0)
    return dict(records=records,center=((lo+hi)*.5).tolist(),radius=float(np.linalg.norm(hi-lo)*.5))


class Canvas(QOpenGLWidget):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.records=[];self.pending=None;self.program=None
        fmt=QSurfaceFormat();fmt.setVersion(2,1);fmt.setProfile(QSurfaceFormat.CompatibilityProfile);fmt.setDepthBufferSize(24);self.setFormat(fmt)
        self.setMinimumHeight(220);self.center=QVector3D();self.radius=1.;self.distance=3.;self.yaw=0.;self.pitch=0.;self.pan=QVector3D();self.last=None
    def initializeGL(self):
        try:
            self.f=self.context().functions();self.f.initializeOpenGLFunctions();self.program=QOpenGLShaderProgram(self)
            for kind,source in ((QOpenGLShader.Vertex,VERT),(QOpenGLShader.Fragment,FRAG)):
                if not self.program.addShaderFromSourceCode(kind,source):raise RuntimeError(self.program.log())
            for i,name in enumerate(('position','normal','uv')):self.program.bindAttributeLocation(name,i)
            if not self.program.link():raise RuntimeError(self.program.log())
            self.context().aboutToBeDestroyed.connect(self.cleanup,Qt.DirectConnection)
            fmt=self.context().format();self.owner.status.update(ready=True,opengl=f'{fmt.majorVersion()}.{fmt.minorVersion()}')
        except Exception as ex:self.owner.failed(str(ex))
    def clear_records(self):
        for r in self.records:
            r['vbo'].destroy()
            for t in r['textures']:t.destroy()
        self.records=[]
    def cleanup(self):
        self.makeCurrent();self.clear_records();self.program=None;self.doneCurrent()
    def upload(self):
        data=self.pending;self.pending=None;self.clear_records()
        for cpu in data['records']:
            r=dict(cpu);r['vbo']=QOpenGLBuffer(QOpenGLBuffer.VertexBuffer);r['vbo'].create();r['vbo'].bind();r['vbo'].allocate(cpu['vertices'],len(cpu['vertices']));r['vbo'].release()
            r['textures']=[]
            for key in ('base','rough','ao','normal'):
                im=QImage.fromData(cpu[key]) if cpu[key] else QImage(1,1,QImage.Format_RGBA8888)
                if not cpu[key]:im.fill(Qt.white)
                if im.isNull():raise ValueError('Embedded PNG cannot be read')
                tex=QOpenGLTexture(im);tex.setMinMagFilters(QOpenGLTexture.LinearMipMapLinear,QOpenGLTexture.Linear);tex.setWrapMode(QOpenGLTexture.Repeat);r['textures'].append(tex)
            self.records.append(r)
        self.center=QVector3D(*data['center']);self.radius=max(data['radius'],.001);self.reset_view()
        self.owner.status.update(loaded=True,meshes=len(self.records),triangles=sum(r['count']//3 for r in self.records))
        self.owner.label.setText(f"{len(self.records)} meshes · Neutral pose · LMB: rotate · RMB: pan · wheel: zoom")
    def reset_view(self):self.distance=self.radius*3.;self.yaw=0.;self.pitch=0.;self.pan=QVector3D();self.update()
    def paintGL(self):
        if not self.program or not self.owner.status.get('ready'):return
        try:
            f=self.f;f.glClearColor(.075,.085,.10,1);f.glClear(0x4000|0x0100);f.glEnable(0x0B71);f.glDisable(0x0B44)
            if self.pending:self.upload()
            if not self.records:return
            yaw=math.radians(self.yaw);pitch=math.radians(self.pitch);target=self.center+self.pan
            eye=target+QVector3D(math.sin(yaw)*math.cos(pitch),math.sin(pitch),math.cos(yaw)*math.cos(pitch))*self.distance
            view=QMatrix4x4();view.lookAt(eye,target,QVector3D(0,1,0));projection=QMatrix4x4()
            projection.perspective(45.,max(1,self.width())/max(1,self.height()),self.radius*.005,self.radius*100)
            p=self.program;p.bind();p.setUniformValue(p.uniformLocation('mvp'),projection*view);p.setUniformValue(p.uniformLocation('eye'),eye)
            for i,name in enumerate(('baseMap','roughMap','aoMap','normalMap')):p.setUniformValue(p.uniformLocation(name),i)
            for r in sorted(self.records,key=lambda r:r['alpha']=='BLEND'):
                p.setUniformValue(p.uniformLocation('alphaMode'),{'OPAQUE':0,'MASK':1,'BLEND':2}[r['alpha']]);p.setUniformValue(p.uniformLocation('alphaFactor'),float(r['alpha_factor']))
                if r['alpha']=='BLEND':f.glEnable(0x0BE2);f.glBlendFunc(0x0302,0x0303)
                else:f.glDisable(0x0BE2)
                p.setUniformValue(p.uniformLocation('baseFactor'),QVector3D(*r['factor']));p.setUniformValue(p.uniformLocation('roughFactor'),float(r['roughness']));p.setUniformValue(p.uniformLocation('hasNormal'),int(bool(r['normal'])))
                for i,tex in enumerate(r['textures']):tex.bind(i)
                r['vbo'].bind()
                for i,(offset,count) in enumerate(((0,3),(12,3),(24,2))):p.enableAttributeArray(i);p.setAttributeBuffer(i,0x1406,offset,count,32)
                f.glDrawArrays(0x0004,0,r['count']);r['vbo'].release()
            p.release();self.owner.status['frames']=self.owner.status.get('frames',0)+1
        except Exception as ex:self.owner.failed(str(ex))
    def mousePressEvent(self,e):self.last=e.position()
    def mouseMoveEvent(self,e):
        if self.last is None:return
        d=e.position()-self.last;self.last=e.position()
        if e.buttons()&Qt.LeftButton:self.yaw+=d.x()*.5;self.pitch=max(-89,min(89,self.pitch+d.y()*.5))
        elif e.buttons()&Qt.RightButton:
            yaw=math.radians(self.yaw);self.pan+=QVector3D(-d.x()*math.cos(yaw),d.y(),d.x()*math.sin(yaw))*(self.distance/max(1,self.height()))
        self.update()
    def wheelEvent(self,e):self.distance=max(self.radius*.1,min(self.radius*50,self.distance*math.exp(-e.angleDelta().y()/1000)));self.update();e.accept()
    def mouseDoubleClickEvent(self,e):self.reset_view()


class ModelViewer(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.status={'ready':False,'loaded':False};self.jobs={};self.latest=None
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);self.canvas=Canvas(self);self.label=QLabel('Offline 3D · Loading…');self.label.setWordWrap(True)
        layout.addWidget(self.canvas,1);layout.addWidget(self.label)
    def failed(self,error):self.status.update(error=error,ready=False);self.label.setText('3D unavailable: '+error)
    def load_glb(self,path):
        for j in self.jobs.values():j.cancel()
        self.status['loaded']=False;self.label.setText('Preparing model…')
        j=Job(read_scene,path);self.latest=j.job_id;self.jobs[j.job_id]=j;j.signals.finished.connect(self.loaded,Qt.QueuedConnection);j.start()
    @Slot(dict)
    def loaded(self,result):
        self.jobs.pop(result.get('job_id'),None)
        if result.get('job_id')!=self.latest or result.get('cancelled'):return
        if result.get('errors'):self.failed(result['errors'][0]);return
        self.canvas.pending=result;self.canvas.update()
    def busy(self):return bool(self.jobs)
    def shutdown(self):
        for j in self.jobs.values():j.cancel()
