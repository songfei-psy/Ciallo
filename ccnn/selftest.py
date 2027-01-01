"""Offline health check for the copied Mac worker. No live session or ledger."""
from . import webkit
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import json
import os
import sys
import tempfile

from . import automation as a, rooms, sheet


class Offline:
    def __init__(self, number):
        self.number=number
        self.checks=[]

    def active(self):
        return True

    @contextmanager
    def connect(self, key, writing):
        if writing:
            raise RuntimeError("unexpected booking mode")
        yield key

    def checked(self, provider, key, event, allow):
        if allow or key!=provider or not event.term["watch"]:
            raise RuntimeError("unexpected booking")
        self.checks.append((event.iso,key))
        return "ours"

    def verified(self, event):
        return self.number,True


def simulation():
    """Exercise the actual due-date, daily gate, SQLite and notification code."""
    with tempfile.TemporaryDirectory(prefix="ccnn-dry-") as directory:
        base=Path(directory)
        plan,number=sheet.example()
        day=plan.current.day
        raw=dict(begin=day.isoformat(),end=day.isoformat(),weekday=day.weekday(),video=True,room=True,
                 watch=True,start="19:00",roomStart="19:00",roomEnd="21:00",purpose="ccnn 组会")
        cfg=dict(terms=[a.spec(raw)],enabled=True,revision="local-demo",hour=9)
        (base/"plan.json").write_text(json.dumps(cfg),encoding="utf-8")
        provider=Offline(number)
        reads=[]
        def example(target):
            reads.append(target)
            return plan
        def offline_cycle(store,service,now,folder,pdf):
            if pdf or folder:
                raise RuntimeError("unexpected download")
            return a.Cycle(store,service,now,reader=example)
        def run(delta,hour):
            t=datetime.combine(day-delta*a.DAY,datetime.min.time(),tzinfo=rooms.CHINA).replace(hour=hour)
            return a.tick(dict(operation="auto_tick",revision="local-demo"),base=base,now=t,
                          factory=lambda *_:provider,runner=offline_cycle)
        if not run(3,8).get("skipped") or provider.checks:
            return False
        run(3,10)
        if reads or len(provider.checks)!=2:
            return False
        due=run(2,9)
        if due.get("warnings") or not due.get("changed") or not run(2,11).get("skipped"):
            return False
        result=a.Store(base).inbox()
        if len(result["drafts"])!=1 or len(result["runs"])!=2 or reads!=[day] or len(provider.checks)!=4:
            return False
        text=result["drafts"][0]["text"]
        return all(x in text for x in (plan.current.name,plan.title,number,"王克桢楼1701","19:00-22:00",day.strftime("%y%m%d")))


def check(launch=False):
    if sys.version_info < (3,10):
        return {"code":11}
    packaged=os.environ.get("CIALLO_EMBEDDED")=="1"
    if packaged:
        try:
            import ssl
            if not ssl.create_default_context().get_ca_certs():
                return {"code":16}
        except Exception:
            return {"code":16}
    if packaged or webkit.enabled():
        if launch:
            if not webkit.enabled():
                return {"code":12}
            try:
                from .wkcheck import exercise
                exercise()
            except Exception:
                if os.environ.get("CIALLO_CHECK_DEBUG") == "1":
                    import traceback
                    traceback.print_exc()
                return {"code":13}
        try:
            return {"code":0 if simulation() else 15}
        except Exception:
            return {"code":15}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as driver:
            if not os.access(driver.firefox.executable_path,os.X_OK):
                return {"code":13}
            if launch:
                # Use local HTML and disposable profiles only, never a school account.
                for browser,code in ((driver.firefox,13),(driver.chromium,14)):
                    try:
                        with tempfile.TemporaryDirectory() as folder:
                            if code==13:
                                b=browser.launch_persistent_context(folder,headless=True,timeout=25000)
                            else:
                                b=browser.launch(headless=True,timeout=25000)
                            try:
                                page=b.new_page()
                                page.set_content("<h1>Ciallo</h1>",timeout=6000)
                                if page.locator("h1").inner_text(timeout=4000)!="Ciallo":
                                    return {"code":code}
                            finally:
                                b.close()
                    except Exception:
                        return {"code":code}
    except Exception:
        return {"code":12}
    try:
        return {"code":0 if simulation() else 15}
    except Exception:
        return {"code":15}
