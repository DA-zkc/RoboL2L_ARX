"""Generate illustrative (not calibrated) camera fixtures. Does not access devices."""
from pathlib import Path
import math
import numpy as np
from PIL import Image
import pybullet as p
p.connect(p.DIRECT)
out=Path(__file__).resolve().parents[1]/'static/assets'
def rgb(h): return [int(h[i:i+2],16)/255 for i in (0,2,4)]+[1]
def obj(shape,xyz,color,orn=(0,0,0,1),**kw):
    v=p.createVisualShape(shape,rgbaColor=rgb(color),specularColor=[.18]*3,**kw)
    return p.createMultiBody(baseMass=0,baseVisualShapeIndex=v,basePosition=xyz,baseOrientation=orn)
def box(pos,size,color,angle=0):
    return obj(p.GEOM_BOX,pos,color,p.getQuaternionFromEuler([0,0,angle]),halfExtents=np.array(size)/2)
def orient(vec):
    v=np.array(vec,dtype=float); v/=np.linalg.norm(v)
    if v[2]<-.99999:return [1,0,0,0]
    q=np.r_[np.cross([0,0,1],v),1+v[2]];return q/np.linalg.norm(q)
def rod(a,b,r,c):
    a,b=np.array(a),np.array(b);return obj(p.GEOM_CYLINDER,(a+b)/2,c,orient(b-a),radius=r,length=np.linalg.norm(b-a))
def beam(a,b,r1,r2,c):
    a,b=np.array(a),np.array(b);length=np.linalg.norm(b-a);v=[];ix=[];N=12
    for z,r in [(-length/2,r1*.8),(-length/2+.026,r1),(length/2-.035,r2),(length/2,r2*.82)]:
        for t in range(N):
            w=2*math.pi*t/N;v.append([r*math.cos(w),r*.83*math.sin(w),z])
    for j in range(3):
        for t in range(N):
            u=j*N+t;k=j*N+(t+1)%N;ix.extend([u,k,k+N,u,k+N,u+N])
    for t in range(1,N-1):ix.extend([0,t+1,t,3*N,3*N+t,3*N+t+1])
    return obj(p.GEOM_MESH,(a+b)/2,c,orient(b-a),vertices=v,indices=ix)
body='cedbd6';dark='233638';midt='5c7471';accent='6fa79a'
def stage():
    box([0,0,-.12],[40,40,.18],'bccbc1')
    box([0,0,-.035],[1.83,1.19,.065],'697d77');box([0,0,.001],[1.84,1.20,.018],'dce4da')
    for x in np.arange(-.84,.88,.12): box([x,0,.011],[.0018,1.18,.001],'c5cfc5')
    for y in np.arange(-.53,.59,.12): box([0,y,.011],[1.82,.0018,.001],'c5cfc5')
    for x in [-.84,.84]:
        for y in [-.52,.52]: rod([x,y,.010],[x,y,.016],.014,'6d827c')
    # Small assembly fixture and part used by the mock experiment.
    box([.10,-.19,.026],[.37,.26,.03],'9bac9e')
    box([.10,-.19,.044],[.275,.176,.01],'c6d1c0')
    for x in [-.03,.23]:
        for y in [-.27,-.11]:rod([x,y,.05],[x,y,.059],.014,midt)
    box([-.17,-.23,.052],[.094,.094,.084],'d99448',.13)
def arm(s):
    x=s*.59; y=.22
    box([x,y,.03],[.246,.23,.038],dark)
    rod([x,y,.045],[x,y,.116],.113,midt);rod([x,y,.111],[x,y,.141],.096,dark)
    pts=np.array([[x,y,.138],[x,y,.237],[s*.68,.12,.50],[s*.37,.055,.61 if s<0 else .53],[s*.25,-.045,.446 if s<0 else .39],[s*.21,-.09,.357 if s<0 else .31]])
    for i,(a,b) in enumerate(zip(pts,pts[1:])):beam(a,b,[.082,.074,.077,.062,.044][i],[.078,.069,.058,.049,.035][i],body if i!=4 else midt)
    for i,r in [(1,.084),(2,.074),(3,.059),(4,.047)]:
        x0,y0,z0=pts[i]
        rod([x0,y0-r*.90,z0],[x0,y0+r*.90,z0],r,dark)
        rod([x0,y0-r*.99,z0],[x0,y0-r*.88,z0],r*.83,midt)
        rod([x0,y0-r,z0],[x0,y0-r*.98,z0],r*.44,accent)
        for a in (0,120,240):
            ang=math.radians(a);xx=x0+math.cos(ang)*r*.63;zz=z0+math.sin(ang)*r*.63
            rod([xx,y0-r*1.01,zz],[xx,y0-r*.98,zz],r*.07,dark)
    x0,y0,z0=pts[-1];rod([x0,y0,z0-.045],[x0,y0,z0],.045,dark)
    box([x0,y0,z0-.058],[.105,.068,.042],midt)
    for d in (-1,1):
        box([x0+d*.045,y0,z0-.103],[.019,.040,.063],dark)
        box([x0+d*.036,y0,z0-.13],[.026,.04,.015],dark)
stage();arm(-1);arm(1)
for name,eye,target,fov in [('global',[1.10,-2.24,1.22],[0,.04,.26],33),('left',[-.52,-.51,.75],[.06,-.16,.028],42),('right',[.54,-.51,.69],[-.10,-.17,.035],45)]:
    w,h=1320,800;view=p.computeViewMatrix(eye,target,[0,0,1]);proj=p.computeProjectionMatrixFOV(fov,w/h,.01,20)
    _,_,px,_,_=p.getCameraImage(w,h,view,proj,shadow=1,lightDirection=[-2,-3,5],lightColor=[1,.99,.96],lightAmbientCoeff=.65,lightDiffuseCoeff=.50,lightSpecularCoeff=.1,renderer=p.ER_TINY_RENDERER)
    Image.fromarray(np.array(px,dtype=np.uint8).reshape(h,w,4)[:,:,:3]).resize((990,600),Image.Resampling.LANCZOS).save(out/(name+'.webp'),quality=89)
p.disconnect()
