"""Fixed-origin GET-only reader for the existing dual-arm Runtime. No write transport."""
import contextlib
import hashlib
import http.client
import json
import math
import re
import threading
import time
from urllib.parse import urlencode

ROLES = ('global','left_wrist','right_wrist')
ARMS = ('left','right')
ARX = 'arx_x5_2023_dual'
MAX_JSON = 8*1024*1024
MAX_IMAGE = 2*1024*1024
RESOURCES = frozenset(('session','state','previews','experiment/state','experiment/records','calibration/status'))
# UI/API contract only. No target URL, dispatcher, credentials or unlock setting.
ACTIONS = {
 'access': {'request':'Request control','release':'Release control'},
 'experiment': {'start':'Start experiment','pause':'Pause experiment','end':'End experiment','reset-only':'Reset only','reset-continue':'Reset and continue','retry-model':'Retry model request','retry-review':'Retry review','retry-initial':'Retry initial capture','replay':'Execute saved version'},
 'hardware': {'connect':'Connect hardware','save-pose':'Save fixed pose','return-pose':'Return to fixed pose','guide':'Guide arm','hold':'Hold arm','open-gripper':'Open gripper','close-gripper':'Close gripper','move-joints':'Move joints','move-pose':'Move to pose','recover':'Recover hardware','restart-owner':'Restart hardware control','disconnect':'Disconnect hardware','bind-camera':'Bind camera role','calibrate-gripper':'Calibrate gripper'},
 'calibration':{'new-batch':'New calibration batch','capture':'Capture sample','auto-capture':'Start automatic capture','cancel-capture':'Cancel capture','solve':'Solve calibration','activate':'Activate calibration','restore':'Restore calibration','prepare':'Prepare arm','park':'Confirm arm parked','recheck-hold':'Recheck arm hold'},
 'safety':{'software-stop':'Software stop','release-stop':'Clear software stop'}}
def permissions():
    return {'mode':'read-only','can_control':False,'commands':[{'group':g,'label':label,'method':'POST','path':f'/api/live/commands/{g}/{k}','allowed':False} for g,actions in ACTIONS.items() for k,label in actions.items()]}
class Unavailable(Exception): pass
def mapping(v):return v if isinstance(v,dict) else {}
def num(v):return v if type(v) in (float,int) and math.isfinite(v) else None
def string(v,n=250):return v[:n] if isinstance(v,str) else None
def boolean(v):return v if type(v) is bool else None
def vec(v):
    return v if isinstance(v,list) and len(v)==6 and all(num(x) is not None for x in v) else None
def pick(o,names):
    return {k:o[k] for k in names if k in o and isinstance(o[k],(str,int,float,bool)) and (not isinstance(o[k],str) or len(o[k])<=2000)}
class ReadPort:
    @contextlib.contextmanager
    def _get(self,resource,query=None):
        if resource not in RESOURCES and resource not in ('previews/frame','stream'):raise Unavailable()
        # No cookies, authorization, console write headers, redirects or caller-supplied paths.
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1',8773,timeout=2.5)) as c:
            c.request('GET','/api/hardware/'+resource+('?' + urlencode(query) if query else ''))
            r=c.getresponse()
            if r.status!=200:raise Unavailable()
            yield r
    def obj(self,name):
        if name not in RESOURCES:raise Unavailable()
        with self._get(name) as r:
            if r.headers.get_content_type()!='application/json':raise Unavailable()
            raw=r.read(MAX_JSON+1)
            if len(raw)>MAX_JSON:raise Unavailable()
            d=json.loads(raw)
            if not isinstance(d,dict):raise Unavailable()
            return d
    def image(self,role,source,depth):
        if role not in ROLES or not re.fullmatch(r'serial/[A-Za-z0-9_-]{1,64}/04',source):raise Unavailable()
        if depth:
            with self._get('stream',{'camera':role,'depth':'1'}) as r:
                if r.headers.get_content_type()!='multipart/x-mixed-replace' or r.readline(128).strip()!=b'--frame':raise Unavailable()
                headers={}
                for _ in range(6):
                    line=r.readline(256).strip()
                    if not line:break
                    k,v=line.split(b':',1);headers[k.lower()]=v.strip()
                size=int(headers.get(b'content-length',b'0'))
                if headers.get(b'content-type')!=b'image/jpeg' or not 4<=size<=MAX_IMAGE:raise Unavailable()
                data=r.read(size)
                if len(data)!=size:raise Unavailable()
        else:
            with self._get('previews/frame',{'role':role,'source':source}) as r:
                if r.headers.get_content_type()!='image/jpeg':raise Unavailable()
                data=r.read(MAX_IMAGE+1)
        if len(data)>MAX_IMAGE or not (data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9')):raise Unavailable()
        return data
def public_id(sid):return hashlib.sha256(sid.encode()).hexdigest()[:16]
def physical(s):return s.get('backend')==ARX and s.get('closed') is False and isinstance(s.get('session_id'),str) and bool(s['session_id'])
FAILURES=(Unavailable,OSError,http.client.HTTPException,ValueError,TypeError,KeyError)
class Live:
    def __init__(self,source=None):
        self.src=source or ReadPort();self.lock=threading.Lock();self.cached=None;self.until=0;self.aux={}
        self.frame_locks={k:threading.Lock() for k in ROLES};self.frames={}
    def slow(self,sid,key):
        now=time.monotonic();ts,old,prev=self.aux.get(key,(0,None,None))
        if old==sid and now<ts:return prev
        try: val=self.src.obj(key)
        except FAILURES:val=None
        self.aux[key]=(now+4,sid,val);return val
    def snapshot(self):
        with self.lock:
            if time.monotonic()<self.until:return self.cached
            try:out=self._snapshot()
            except FAILURES:
                self.aux.clear()
                out={'online':False,'mode':'live-read-only','reason':'Physical ARX runtime unavailable or identity not confirmed.','observed_at':time.time()}
            self.cached=out;self.until=time.monotonic()+0.8;return out
    def _snapshot(self):
        sess=self.src.obj('session')
        if not physical(sess):raise Unavailable()
        sid=sess['session_id'];raw=self.src.obj('state');c=mapping(raw.get('capabilities'))
        if raw.get('session_id')!=sid or c.get('robot_backend')!=ARX or c.get('synthetic') is not False:raise Unavailable()
        h=mapping(raw.get('health'));robot=mapping(h.get('robot'));conn=mapping(raw.get('connection'));pose=mapping(conn.get('robot_state'));t=time.time()
        cameras={};arms={}
        bindings=mapping((self.slow(sid,'previews') or {}).get('roles'))
        for role in ROLES:
            row=mapping(mapping(h.get('cameras')).get(role));sn=string(row.get('serial'),64);stamp=num(row.get('last_frame_s'))
            ok=bool(sn and bindings.get(role)==f'serial/{sn}/04' and re.fullmatch('[A-Za-z0-9_-]+',sn))
            fresh=bool(stamp and -.5<=t-stamp<=3)
            cameras[role]={'serial':sn,'phase':string(row.get('phase')),'last_frame_s':stamp,'binding_ok':ok,'available':ok and fresh and row.get('available') is True and row.get('phase')=='ready'}
        for arm in ARMS:
            row=mapping(mapping(robot.get('arms')).get(arm));stamp=num(row.get('checked_at_s'))
            arms[arm]={'port':string(mapping(c.get('can_ports')).get(arm)),'available':bool(stamp and -.5<=t-stamp<=5 and robot.get('stale') is False and row.get('available') is True and row.get('stale') is False),'mode':string(row.get('mode')),'state':string(row.get('state')),'measured_at':stamp,'positions_rad':vec(mapping(pose.get('joint_positions')).get(arm)),'pose_at':num(pose.get('timestamp_s')),'gripper':num(mapping(pose.get('gripper_positions')).get(arm))}
            motors=[mapping(v) for v in mapping(row.get('motors')).values()]
            temps=[v['temperature'] for v in motors if num(v.get('temperature')) is not None and num(v.get('feedback_s')) is not None and -.5<=t-v['feedback_s']<=5]
            arms[arm]['peak_temperature_c']=max(temps) if temps and arms[arm]['available'] else None
        e=self.slow(sid,'experiment/state');hist=self.slow(sid,'experiment/records');cal=self.slow(sid,'calibration/status')
        batch=mapping((cal or {}).get('session'))
        batch_info=None if cal is None else {'id':string(batch.get('id')),'board':pick(mapping(batch.get('board')),('cols','rows','square_mm','marker_mm','dictionary','legacy_pattern')),'samples':len(batch.get('samples',[])) if isinstance(batch.get('samples'),list) else None,'has_report':bool(batch.get('report'))}
        records=None if hist is None or not isinstance(hist.get('records'),list) else [pick(row,('session_id','status','goal','attempts','versions','updated_s','physical_task_success','outcome')) for row in hist['records'] if isinstance(row,dict) and row.get('synthetic') is False][:80]
        reported=pick(e,('status','goal','criteria','attempts','maximum_attempts','busy','session_id')) if e is not None else None
        end=self.src.obj('session')
        if not physical(end) or end['session_id']!=sid:raise Unavailable()
        return {'online':True,'mode':'live-read-only','observed_at':t,'session':public_id(sid),'arms':arms,'cameras':cameras,'calibration':{'loaded':boolean(c.get('camera_extrinsics_calibrated')),'session':string(c.get('calibration_session')),'batch':batch_info},'busy':boolean(sess.get('busy')),'paused':boolean(c.get('paused')),'faulted':boolean(c.get('faulted')),'stop_latched':boolean(mapping(c.get('software_stop')).get('latched')),'motion_enabled':boolean(c.get('motion_enabled')),'experiment':reported,'records':records}
    def frame(self,role,kind):
        if role not in ROLES or kind not in ('rgb','depth'):raise Unavailable()
        with self.frame_locks[role]:
            s=self.snapshot();row=s.get('cameras',{}).get(role,{})
            if not s['online'] or not row.get('available'):raise Unavailable()
            key=(role,kind);stamp,sid,sn,data=self.frames.get(key,(0,None,None,None))
            if sid==s['session'] and sn==row['serial'] and time.monotonic()-stamp<.32:return data
            data=self.src.image(role,'serial/'+row['serial']+'/04',kind=='depth')
            end=self.src.obj('session')
            if not physical(end) or public_id(end['session_id'])!=s['session']:raise Unavailable()
            self.frames[key]=(time.monotonic(),s['session'],row['serial'],data)
            return data
