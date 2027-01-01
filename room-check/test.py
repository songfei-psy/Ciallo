"""Local, in-memory, synthetic server for WKWebView. No school accounts or user data."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from datetime import date
import json, subprocess, threading, sys
from pathlib import Path

binary=sys.argv[1]
target=dict(day="2030-04-10",room="4057",topic="Demo")
def invoke(mode):
    proc=subprocess.run([binary,mode],input=json.dumps(target),text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=108)
    assert proc.returncode==0, (mode,proc.returncode)
    result=proc.stdout.strip()
    assert result and all(ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ_|" for ch in result)
    print("ROOM",mode,result,flush=True)
    return result
if '--anonymous' in sys.argv:
    # The deliverable's anonymous mode only looks for the login screen. No profile or calendar.
    try:
        state=invoke('--anonymous')
        assert state in {'LOGIN','SIGNED','HTTP','NETWORK','REDIRECT','TIMEOUT','LAYOUT','BLOCKED'}
    except subprocess.TimeoutExpired:
        print('ANONYMOUS TIMEOUT')
    raise SystemExit(0)

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from ccnn.portal import week_labels
title,headers=week_labels(date.fromisoformat(target['day']))
idx=date.fromisoformat(target['day']).weekday()
heading='<div>实验室教室使用情况</div>'
directory=heading+'<div class="res-box" resid="71">4057会议室<br>其他文字</div>'
def calendar(case):
    text='Another' if case=='busy' else target['topic']
    badge='<span>未审核</span>' if case=='pending' else ''
    event='<div class="event-box"><b class="event-title">19:00 - 21:00</b><span class="event-body">'+text+'</span>'+badge+'</div>'
    if case=='bad': event='<div class="event-box">不可识别</div>'
    if case=='empty': event=''
    if case=='duplicate': event=event+event
    resource='4058' if case=='wrong' else '4057'
    body='<div id="calendar">'+('invalid' if case=='week' else title)+'<div id="cal-header">'
    body+=''.join('<div class="weekday-box">'+d+'</div>' for d in headers)+'</div><div id="cal-body">'
    body+=''.join(f'<div class="time-box">{h}:00</div>' for h in range(8,22))
    body+=''.join('<div class="cal-day-box">'+(event if d==idx else 'Other')+'</div>' for d in range(7))+'</div></div>'
    return heading+'<h2>'+resource+' 使用情况</h2><input id="inputDatetoSearch"><button id="btnSearch">查询</button><div id="calendar">Loading</div>'+"""
    <script>
    document.querySelector('#btnSearch').onclick = () => {
        if(document.getElementById('inputDatetoSearch').value==='2030-04-10')
            setTimeout(()=>{document.querySelector('#calendar').outerHTML = BODY;}, 200)
    };
    document.addEventListener('click', e=>{if(e.target.closest('.event-box,.cal-day-box'))fetch('/forbidden')});
    </script>""".replace('BODY',json.dumps(body))
class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        # WKWebView may drop an unused, speculative loopback connection at teardown.
        try: super().handle_one_request()
        except ConnectionResetError:
            if getattr(self, "raw_requestline", b""): raise
    def log_message(self,*args): pass
    def do_POST(self):
        violations.append('post');self.send_error(405)
    def do_GET(self):
        url=urlsplit(self.path); q=parse_qs(url.query)
        if url.path=='/favicon.ico':
            self.send_response(204);self.end_headers();return
        bad=False
        if url.path!='/':bad=True
        kind=q.get('fixture',[''])[0]
        authenticated='lab=ok' in self.headers.get('Cookie','') and scenario!='expired'
        if kind in ('keep','session'):page=directory
        elif q=={'co':['res'],'ac':['status']}:
            counts['status']+=1
            page=directory if authenticated else '<input type="password">'
            if scenario=='interface' and not authenticated:
                page+='<script>setTimeout(()=>location.href="?fixture=keep",1800)</script>' 
        elif q=={'co':['res'],'ac':['view'],'resid':['71']} and authenticated:
            counts['week']+=1
            page=calendar(scenario)
        else:
            page='Rejected';bad=True
        if bad: violations.append('unknown');self.send_error(404);return
        body=('<!doctype html><meta charset="utf-8"><body>'+page+'</body>').encode()
        self.send_response(200)
        if kind:
            self.send_header('Set-Cookie','lab=ok; HttpOnly; SameSite=Lax; Path=/'+('; Max-Age=1800' if kind=='keep' else ''))
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
violations=[]
counts={'status':0,'week':0}
scenario='normal'
with ThreadingHTTPServer(('127.0.0.1',18726),Handler) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    assert invoke('--clean')=='CLEARED'
    assert invoke('--silent')=='LOGIN|SILENT'
    assert invoke('--test-keep')=='NEW|MATCH|MATCH|MATCH|SILENT'
    for scenario,expected in [('normal','MATCH'),('normal','MATCH'),('pending','PENDING'),('busy','BUSY'),('empty','NOT_SEEN'),('duplicate','AMBIGUOUS'),('wrong','HEADING'),('bad','BAD_EVENT'),('week','WEEK'),('expired','LOGIN')]:
        assert invoke('--silent')==expected+'|SILENT',scenario
    assert invoke('--clean')=='CLEARED'
    scenario='normal'
    assert invoke('--silent')=='LOGIN|SILENT'
    assert invoke('--test-session')=='NEW|MATCH|MATCH|MATCH|SILENT'
    outcome=invoke('--silent')
    assert outcome in ['LOGIN|SILENT','MATCH|SILENT']
    print('SESSION_ONLY_NEW_PROCESS',outcome,flush=True)
    assert invoke('--clean')=='CLEARED'
    scenario='interface'
    assert invoke('--ui-fixture')=='OK'
    assert invoke('--clean')=='CLEARED'
    server.shutdown()
assert not violations,violations
print('FIXTURE_OK',counts,'blocked_or_unexpected_requests',len(violations))
