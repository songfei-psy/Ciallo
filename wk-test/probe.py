"""Read one preselected case through the native macOS adapter. No content in logs."""
import hashlib
import json
import os
import re
import select
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from contextlib import closing

folder = Path(__file__).resolve().parent
base = Path(os.environ.get("CIALLO_RESOURCES", folder.parent)).resolve()
sys.path.insert(0, str(base))
from ccnn import sheet, notice

class Problem(Exception):
    pass

class Grid:
    def __init__(self, url):
        self.count = 0
        self.moves = 0
        self.start = time.monotonic()
        self.opened = None
        self.url = url
        self.proc = subprocess.Popen([str(folder / 'wk-read'), str(folder / 'grid.js')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            env={k:v for k,v in os.environ.items() if k in ('HOME','PATH','TMPDIR','LANG','LC_ALL','USER','LOGNAME','__CF_USER_TEXT_ENCODING')})
    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=2.5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
    def call(self, op, arg):
        if time.monotonic()-self.start > 105:
            raise Problem('time-limit')
        payload = json.dumps(dict(op=op, arg=arg)).encode()+b'\n'
        if len(payload) > 2048:
            raise Problem('invalid-request')
        self.proc.stdin.write(payload)
        if not select.select([self.proc.stdout], [], [], 12)[0]:
            raise Problem('renderer-timeout')
        raw = self.proc.stdout.readline(32768)
        if not raw:
            raise Problem('renderer-exited')
        response = json.loads(raw)
        if 'error' in response:
            raise Problem(response['error'])
        return response
    def select(self, tab):
        limit = time.monotonic() + 58
        while True:
            status = self.call('probe', tab)
            if status.get('tab'):
                self.call('select', tab)
                break
            if time.monotonic() > limit:
                if status.get('login'): raise Problem('login-required')
                if status.get('tabs'): raise Problem('missing-tab')
                if status.get('pending'): raise Problem('no-response')
                if status.get('ready'): raise Problem('tab-not-ready')
                raise Problem('sheet-not-ready')
            time.sleep(.32)
        time.sleep(.55)
        while not self.call('probe', tab).get('ready'):
            if time.monotonic() > limit: raise Problem('toolbar-timeout')
            time.sleep(.14)
        if self.opened is None: self.opened = round(time.monotonic()-self.start,2)
    def has_tab(self, tab):
        return self.call('probe', tab).get('tab',False)
    def cell(self, addr):
        for attempt in range(2):
            self.moves += 1
            self.call('enter',addr)
            limit = time.monotonic()+2.5
            time.sleep(.075+.04*attempt)
            first = self.call('read',addr)
            while not first.get('selected') and time.monotonic()<limit:
                time.sleep(.055)
                first = self.call('read',addr)
            if not first.get('selected'):
                if first.get('focused'): raise Problem('enter-not-accepted')
                raise Problem('address-mismatch')
            time.sleep(.075+.05*attempt)
            second = self.call('read',addr)
            if second.get('selected') and first['value']==second['value']:
                self.count += 1
                return notice.clean(first['value'])
        raise Problem('unstable-cell')

def check(plan, target, reference):
    t=plan.current
    titles=[p.title for p in plan.papers]
    if t.day!=target or not t.paper or t.cancelled: raise Problem('day-or-kind')
    if len(titles)!=2: raise Problem('paper-count')
    data='\n'.join([t.day.isoformat(), t.name, t.kind, *titles]).encode()
    if hashlib.sha256(data).hexdigest()!=reference: raise Problem('content-mismatch')
    numbered='\n\n'.join(f'{n}. {p}' for n,p in enumerate(titles,1))
    if numbered not in notice.notice(plan): raise Problem('preview-mismatch')

def run_case(url,target,reference,native=Grid):
    start=time.monotonic()
    result={'result':'internal-error'}
    grid=None
    try:
        with closing(native(url)) as grid:
            grid.call('open',url)
            plan=sheet.read_grid(grid,target)
            check(plan,target,reference)
            result.update(result='match',papers=2,preview=True)
    except Problem as exc:
        msg=str(exc)
        result['result']=msg if re.fullmatch('[a-z-]{1,32}',msg) else 'reader-error'
    except (notice.InputError,ValueError): result['result']='invalid-schedule'
    except (OSError,EOFError): result['result']='process-error'
    except Exception: result['result']='unexpected-error'
    if grid is not None:
        result.update(cells=grid.count,extra_moves=grid.moves-grid.count,ready_s=grid.opened)
    result['elapsed_s']=round(time.monotonic()-start,2)
    return result

def main(case, rounds=5):
    url=notice.sheet_url(case['url'])
    target=date.fromisoformat(case['day'])
    ref=case['check']
    if not re.fullmatch('[0-9a-f]{64}',ref):return 3
    durations=[]
    for i in range(rounds):
        result=run_case(url,target,ref)
        print('WK-CHECK '+json.dumps(dict(round=i+1,**result)),flush=True)
        if result['result']=='match':durations.append(result['elapsed_s'])
        if i+1<rounds:time.sleep(2.0)
    print('WK-SUMMARY '+json.dumps(dict(rounds=rounds,matched=len(durations),
        median_s=round(statistics.median(durations),2) if durations else None)),flush=True)
    return 0 if len(durations)==rounds else 1

if __name__=='__main__':
    try: sys.exit(main(json.load(sys.stdin)))
    except KeyboardInterrupt: sys.exit(130)
    except Exception: sys.exit(3)
