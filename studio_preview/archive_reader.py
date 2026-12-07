"""Local evidence not exposed individually by the installed Runtime.
Only registered physical runs reach this module. No directory listing API."""
from pathlib import Path
import os,stat,json,re,contextlib
ROOT=Path.home()/'RoboL2L_ARX'/'.franka-player'/'panel'/'experiments'
ID=re.compile('[0-9a-f]{32}')
@contextlib.contextmanager
def directory(name,parent=None):
    fd=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
    try:yield fd
    finally:os.close(fd)
@contextlib.contextmanager
def file_at(folder,name,limit):
    fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=folder)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size>limit:raise ValueError('Invalid evidence file')
        yield f
def access(rid,kind,name=None):
    if not ID.fullmatch(rid):raise ValueError('Invalid run')
    with directory(ROOT) as base,directory(rid,base) as run:
        if kind=='image':
            if not re.fullmatch('[A-Za-z0-9_-]+[.]jpg',name or ''):raise ValueError('Invalid image')
            with file_at(run,name,4*1024*1024) as f:return f.read()
        try:
            with directory('model-requests',run) as requests:
                if kind=='index':return sorted(p[:-5] for p in os.listdir(requests) if re.fullmatch('[0-9a-f]{32}[.]json',p))
                if kind!='request' or not ID.fullmatch(name or ''):raise ValueError('Invalid request')
                with file_at(requests,name+'.json',32*1024*1024) as f:return json.load(f)
        except FileNotFoundError:
            if kind=='index':return []
            raise
