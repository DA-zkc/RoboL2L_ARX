"""Standalone design-review state. No production or hardware imports."""
import copy
import math
import time
import uuid

CAMERAS = ('global', 'left', 'right')
TASKS = [
    {'name':'Block transfer', 'goal':'Move the amber block into the target tray.', 'criterion':'The block rests inside the tray and both grippers are open.'},
    {'name':'Bimanual handoff', 'goal':'Pass the part from the left gripper to the right.', 'criterion':'The right gripper holds the part after the left releases it.'},
    {'name':'Tray placement', 'goal':'Place the part in the center of the fixture.', 'criterion':'The part is stable within the marked area.'}]
STEPS = ('Return to saved pose','Capture initial scene','Generate and check program','Execute version','Review outcome')
PROFILES = {'General': [2.0, 3.0, 1.0], 'Fine': [1.0, 1.0, 0.3]}
class Invalid(ValueError): pass
def check(test, msg):
    if not test: raise Invalid(msg)
def short(value, limit):
    check(isinstance(value,str) and 0<len(value.strip())<=limit,'Enter a value of the required length.')
    return value.strip()
def number(v, lower, upper, integer=False):
    check(type(v) in (float,int) and math.isfinite(v) and lower<=v<=upper and (not integer or int(v)==v),'Check the numeric settings.')
    return int(v) if integer else float(v)
def ident(prefix): return prefix+'-'+uuid.uuid4().hex[:8]
def now(): return time.time()
def initial():
    t=now(); board={'name':'Desktop ChArUco','columns':14,'rows':9,'square':20,'marker':15,'dictionary':'DICT_5X5_100','legacy':False}
    base={'id':'CAL-001','board':board,'limits':PROFILES['General'],'profile':'General','observed':[0.84,0.72,0.19],'passed':True,'samples':{'left':8,'right':8},'created':t,'fixture':True}
    return {'rev':0,'devices':{'left':True,'right':True,**{'cam_'+k:True for k in CAMERAS}},'stopped':False,'run':None,'history':[],'calibrations':[base],'active_cal':base['id'],'batch':None,'tasks':TASKS,'boards':[board],'profiles':PROFILES,'draft':dict(TASKS[0]),'scenario':'normal'}
def ready(s):return all(s['devices'].values()) and not s['stopped'] and bool(s['active_cal'])
def event(r,msg):r['events'].append({'at':now(),'label':msg,'version':r['version']})
def finish(s,status,msg):
    r=s['run']; event(r,msg);r.update(status=status,ended=now());s['history'].insert(0,r);s['run']=None
def interrupt(s,why):
    if s['run'] and s['run']['status']=='running':
        r=s['run'];r.update(status='interrupted');event(r,why)
def tick(s):
    r=s['run']
    if not r or r['status']!='running' or now()-r['changed']<3: return False
    if r['step']<len(STEPS)-1:
        r['step']+=1;r['changed']=now();event(r,STEPS[r['step']])
    elif r['version']==0:
        r['status']='waiting';event(r,'Operator scene reset requested')
    else:finish(s,'completed','Fixture review completed')
    return True
def start(s,a):
    check(not s['run'] and ready(s),'Resolve the workstation status before starting.')
    check(not s['batch'], 'Finish or discard the open calibration batch first.')
    draft={k:short(a[k],120 if k=='name' else 700) for k in ('name','goal','criterion')}
    check(a.get('confirmed') is True,'Confirm the simulated return and start.')
    s['draft']=draft.copy()
    r={**draft,'id':ident('RUN'),'version':0,'step':0,'changed':now(),'started':now(),'status':'running','events':[],'calibration':s['active_cal'],'scenario':'simulation'}
    s['run']=r;event(r,STEPS[0])
def apply(s,action,a):
    r=s['run']; b=s['batch']
    if action=='start':start(s,a)
    elif action=='end':
        check(r and a.get('confirmed') is True,'Confirm the current run before ending it.');finish(s,'ended','Run ended by operator')
    elif action=='continue':
        check(r and r['status']=='waiting' and ready(s) and a.get('confirmed') is True,'A reset must be explicitly authorized.')
        check(r['version']<7,'Version limit reached.')
        r.update(status='running',step=0,version=r['version']+1,changed=now());event(r,'Reset authorized for next version')
    elif action=='stop':
        s['stopped']=True;interrupt(s,'Software stop requested')
    elif action=='clear_stop':
        check(a.get('confirmed') is True,'Confirm clearing the simulated stop.');s['stopped']=False
    elif action=='device':
        key=a.get('device');value=a.get('available')
        check(key in s['devices'] and type(value) is bool,'Unknown simulated device.')
        s['devices'][key]=value
        if not value:interrupt(s,'Workstation feedback lost')
    elif action=='cal_begin':
        check(not r and not b,'End the current run or calibration first.')
        check(ready(s),'Restore workstation feedback first.')
        board={k:short(a['board'][k],64) for k in ('name','dictionary')}
        check(board['dictionary'] in ('DICT_5X5_100','DICT_4X4_50','DICT_6X6_250'),'Choose a supported dictionary.')
        for k in ('columns','rows'):board[k]=number(a['board'][k],3,40,True)
        for k in ('square','marker'):board[k]=number(a['board'][k],1,300)
        check(board['marker']<board['square'],'Marker size must be smaller than square size.')
        check(type(a['board'].get('legacy')) is bool,'Select a board layout.');board['legacy']=a['board']['legacy']
        profile=short(a['profile'],48);lim=a['limits'];check(isinstance(lim,list) and len(lim)==3,'Provide three validation limits.')
        limits=[number(i,0.001,1000) for i in lim]
        if board not in s['boards']:s['boards'].append(copy.deepcopy(board))
        s['batch']={'id':ident('CAL'),'board':board,'limits':limits,'profile':profile,'created':now(),'fixture':True,'samples':{'left':0,'right':0},'observed':None,'passed':False}
    elif action=='cal_sample':
        check(b and not r and ready(s) and b['observed'] is None,'Sampling unavailable.')
        side=a.get('side');check(side in ('left','right'),'Choose an arm.');check(b['samples'][side]<32,'Sample limit reached.');b['samples'][side]+=1
    elif action=='cal_solve':
        check(b and ready(s) and not r and min(b['samples'].values())>=4 and b['observed'] is None,'Collect at least four fixtures per arm.')
        b['observed']=[0.86,1.24,0.32];b['passed']=all(x<=y for x,y in zip(b['observed'],b['limits']))
    elif action=='cal_save':
        check(b and b['observed'] is not None,'Validate the batch first.');s['calibrations'].insert(0,b);s['batch']=None
    elif action=='cal_discard':
        check(b and a.get('confirmed') is True,'Confirm discarding this batch.');s['batch']=None
    elif action=='cal_activate':
        c=next((x for x in s['calibrations'] if x['id']==a.get('id')),None)
        check(not r and not b and c and c['passed'] and a.get('confirmed') is True,'Only a validated profile can be activated while idle.');s['active_cal']=c['id']
    else:raise Invalid('Unknown preview action.')
