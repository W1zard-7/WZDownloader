import os, socket, sys, tempfile, threading, time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
base=root/'build'/'verify'
base.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(root))
tmp=tempfile.TemporaryDirectory(dir=base)
config=Path(tmp.name)
out=config/'defaults'; out.mkdir()
custom=config/'custom'; custom.mkdir()
os.environ['APPDATA']=os.environ['LOCALAPPDATA']=str(config)
import core_daemon as c
current_version=c.APP_VERSION
c.Manager._clipboard_loop=lambda self:None
m=c.Manager()
m.settings.update(proxy_mode='none',cookie_source='none',save_dir=str(out),use_last_dir=True,last_download_dir=str(custom),check_updates=False,check_ytdlp_updates=False,clipboard_monitor=False)
m.schedule=lambda:None
m.aria2.get_version=lambda:'test'
c.api_server.find_browser_exe=lambda:('Edge',None)
c.api_server.export_extension_files=lambda:''
with socket.socket() as s:
    s.bind(('127.0.0.1',0)); c.LOCAL_PORT=s.getsockname()[1]
# All server routes are the local project, all metadata and worker scheduling are isolated stubs.
m.request_focus=lambda:None
requests=[]
def parse(url):
    requests.append(url.split('/')[-1])
    if 'slow' in url:time.sleep(1.5)
    info={'title':'Example','url':url,'options':[dict(value='v:1080',label='1080P'),dict(value='v:720',label='720P')]}
    m.parsed[url]=info
    return info
m.parse=parse
def ydl(url,opts,action):
    assert 'youtube.com' in url
    return {'title':'playlist','entries':[{'id':'11111111111'},{'id':'22222222222'}]}
m.run_ydl=ydl
def release(version, proxy):
    time.sleep(.08)
    return dict(ok=True, updated=True, version="3.3.0", text="test", incremental=True)
c.api_server.latest_release=release
def update(action, version):
    assert version == "3.3.0"
    state = {"plan":"ready", "install":"preparing", "status":"done", "cancel":"cancelled"}[action]
    return dict(ok=True, state=state, components=["桌面程序"], total=4567, version=version,
                msg="test", path=str(custom/"WZDownloader.exe"))
m.updates.action=update
m.updates.tools.action=lambda action,key:dict(ok=True, msg=action, tools=[dict(
    key="aria2",title="aria2",current="1.37.0",version="1.38.0" if action=="check" else "",size=20000)])
def check_core():
    time.sleep(.25)
    return dict(ok=True, update_available=True, version="2026.12.25")
m.check_ytdlp_core=check_core
threading.Thread(target=c.run_daemon_server,args=(m,),daemon=True).start()
for _ in range(120):
    try:
        with socket.create_connection(('127.0.0.1',c.LOCAL_PORT),.2):break
    except OSError:time.sleep(.05)
else:raise RuntimeError("local test startup")
print('http://127.0.0.1:'+str(c.LOCAL_PORT),flush=True)
try:
    for line in sys.stdin:
        action=line.strip()
        reply='ok'
        if action=='events':
            m.pending_parse_url="https://x.com/test/status/sent"
            m.toast("from extension");m._push_notification('done','complete')
        if action=='old':c.api_server.APP_VERSION='2.0.0'
        if action=='current':c.api_server.APP_VERSION=current_version
        if action=='pending':
            m.pending_parse_url="https://x.com/test/status/extension-after-slow"
        if action=='eventstate':
            reply='waiting' if m.pending_parse_url else 'consumed'
        if action=='clearevents':
            m.parse_inbox.clear()
            m.event_batch=None
            requests.clear()
        if action=='pause':
            m.pause_all()
        if action=='tasks':
            reply=",".join([Path(t['out_dir']).name+' '+t["choice"] for t in m.tasks]) or "none"
        if action=='calls':reply=','.join(requests) or 'none'
        if action=='stop':break
        print(reply,flush=True)
finally:
    m.stopping=True
    tmp.cleanup()
