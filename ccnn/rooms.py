"""Calendar planning, live reconciliation and transaction journal for offline rooms."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone, timedelta
from calendar import monthrange
import sqlite3
import re
import uuid
import time
import json
from pathlib import Path
from .notice import InputError, WEEKDAYS
from . import portal

CHINA = timezone(timedelta(hours=8))
STATUS={
    "new":"待核对", "past":"已过期", "free":"可预约", "ours":"已预约",
    "busy":"时段冲突", "review":"需核实", "unavailable":"暂不可预约",
    "pending":"待审批", "unknown":"结果待核实", "failed":"未提交", "locked":"处理中",
    "offline":"待联网", "login":"请登录", "rejected":"未通过"
}

def beijing():
    return datetime.now(CHINA)


def clock(s):
    if not isinstance(s,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",s):
        raise InputError("时间请用 24 小时制 HH:mm 格式，例如 19:00。")
    h,m=map(int,s.split(":"))
    return h*60+m


@dataclass(frozen=True)
class Slot:
    day: date
    start: str
    end: str
    room: str
    purpose: str

    @property
    def key(self):
        return (self.room, self.day.isoformat(), self.start, self.end)

    def expired(self,now):
        return self.day<now.date() or (self.day==now.date() and clock(self.start)<=now.hour*60+now.minute)

    def row(self,state,detail=""):
        return {"day":self.day.isoformat(), "weekday":"周"+WEEKDAYS[self.day.weekday()],
                "start":self.start,"end":self.end,"room":self.room,
                "code":state,"state":STATUS[state],"detail":detail}


def slots(cfg):
    try:
        year,month=map(int,cfg['month'].split('-'))
        if not (2000<=year<=2099 and 1<=month<=12):
            raise ValueError
        weekday=int(cfg["weekday"])
        if not 0<=weekday<7:
            raise ValueError
    except (KeyError,TypeError,ValueError,AttributeError):
        raise InputError("请检查预约月份和星期。")
    start,end=cfg.get("start","").strip(),cfg.get("end","").strip()
    if clock(end)<=clock(start):
        raise InputError("结束时间应晚于开始时间，暂不支持跨天。")
    if clock(start)<480 or clock(start)>1260 or clock(end)>1320 or clock(end)<540 or clock(start)%30 or clock(end)%30:
        raise InputError("平台从 08:00 至 22:00 开放，请选择整点或半点。")
    room=portal.room_number(cfg.get("room",portal.DEFAULT_ROOM))
    purpose=cfg.get("purpose","CCNN 组会").strip()
    if not purpose or len(purpose)>50 or any(ord(c)<32 for c in purpose):
        raise InputError("请填写 1 至 50 个字的预约用途。")
    days=[date(year,month,d) for d in range(1,monthrange(year,month)[1]+1)]
    return [Slot(d,start,end,room,purpose) for d in days if d.weekday()==weekday]


def fingerprint(cfg):
    return json.dumps([s.key+(s.purpose,) for s in slots(cfg)],ensure_ascii=False)


class Journal:
    signature = staticmethod(fingerprint)

    def __init__(self,root=None):
        root=Path(root) if root else portal.data_dir()
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path=root/"bookings.sqlite3"
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS receipts (
              room TEXT, day TEXT, start TEXT, end TEXT, purpose TEXT,
              code TEXT, detail TEXT, updated INTEGER,
              PRIMARY KEY(room,day,start,end));
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY, room TEXT, day TEXT, start TEXT, end TEXT,
              code TEXT, detail TEXT, updated INTEGER);
            CREATE TABLE IF NOT EXISTS reviews (
              token TEXT PRIMARY KEY, signature TEXT, allowed TEXT, expiry INTEGER);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=6)) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db

    def lookup(self,slot):
        with self.db() as db:
            return db.execute("SELECT code,detail,updated FROM receipts WHERE room=? AND day=? AND start=? AND end=?",slot.key).fetchone()

    def record(self,slot,code,detail):
        with self.db() as db:
            self._write(db,slot,code,detail)

    @staticmethod
    def _write(db,slot,code,detail):
        stamp=int(time.time())
        db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?,?,?,?,?,?)",
                   slot.key+(slot.purpose,code,detail[:180],stamp))
        db.execute("INSERT INTO events(room,day,start,end,code,detail,updated) VALUES(?,?,?,?,?,?,?)",
                   slot.key+(code,detail[:180],stamp))

    def claim(self,slot):
        with self.db() as db:
            result=db.execute("""SELECT code FROM receipts WHERE room=? AND day=? AND start=? AND end=?
                  AND code IN ('locked','unknown','ours','pending')""",slot.key).fetchone()
            if result:
                return False
            self._write(db,slot,"locked","正在提交。如意外中断请重新核对。")
        return True

    def ticket(self,cfg,allowed):
        if not allowed:
            return ""
        tok=uuid.uuid4().hex
        with self.db() as db:
            db.execute("DELETE FROM reviews WHERE expiry<=?",(time.time(),))
            db.execute("INSERT INTO reviews VALUES(?,?,?,?)",(tok,self.signature(cfg),json.dumps(allowed),int(time.time())+600))
        return tok

    def consume(self,cfg,tok,selected):
        if not isinstance(selected,list) or not selected or len(set(selected))!=len(selected):
            raise InputError("请先勾选可预约的日期。")
        with self.db() as db:
            row=db.execute("SELECT signature,allowed,expiry FROM reviews WHERE token=?",(tok,)).fetchone()
            if not row or row[0]!=self.signature(cfg) or not set(selected).issubset(json.loads(row[1])) or row[2]<=time.time():
                raise InputError("预约条件已变化，或核对已过期，请重新核对。")
            db.execute("DELETE FROM reviews WHERE token=?",(tok,))


def local(slot,journal,now):
    if slot.expired(now):
        return slot.row("past","不会提交")
    saved=journal.lookup(slot)
    if saved:
        code,detail,ts=saved
        if code == 'locked':
            return slot.row("unknown","上次提交未完成，需核对平台")
        if code in ('ours','pending','unknown'):
            return slot.row(code, "本机记录 · "+datetime.fromtimestamp(ts,CHINA).strftime("%m-%d %H:%M"))
    return slot.row("new","尚未查询校内平台")


def reconcile(slot,provider,journal):
    state,detail=provider.inspect(slot)
    prev=journal.lookup(slot)
    if state=="free" and prev and prev[0] in {"ours","pending","unknown","locked"}:
        return slot.row("review","与上次提交记录不一致，请人工核对")
    if state in {"ours","pending"}:
        journal.record(slot,state,detail)
    return slot.row(state,detail)


def process(cfg,provider=None,book=False,journal=None,now=None):
    batch=slots(cfg)
    now=now or beijing()
    journal=journal or Journal()
    if book:
        if provider is None or cfg.get("confirmed") is not True or cfg.get("agreement")!=portal.RULE:
            raise InputError("未确认预约，不会提交。")
        journal.consume(cfg,cfg.get('token',''),cfg.get('selected'))
    rows=[]
    blocked=False
    for slot in batch:
        if slot.expired(now) or not provider or (book and slot.day.isoformat() not in cfg["selected"]):
            rows.append(local(slot,journal,now))
            continue
        if blocked:
            rows.append(slot.row("new","本批已暂停，请重新核对"))
            continue
        try:
            row=reconcile(slot,provider,journal)
            if book and row["code"]=="free":
                # A failed prefill is safe to correct. Claim only when the form is valid.
                provider.prefill(slot)
            if row["code"] in {"login","offline"}:
                blocked=True
        except Exception as err:
            row=slot.row("review",str(err) if isinstance(err,InputError) else "校内页面未能核对")
            blocked=True
        if book and row["code"]=="free":
            if slot.expired(beijing()) or not journal.claim(slot):
                row=slot.row("review","已过期或存在提交记录，已跳过")
            else:
                try:
                    provider.submit(slot)
                    code,detail=provider.inspect(slot)
                    if code not in ("ours","pending"):
                        code,detail="unknown","未找到匹配回执，请在平台核对"
                except Exception:
                    code,detail="unknown","提交结果不明，已暂停，禁止自动重试"
                journal.record(slot,code,detail)
                row=slot.row(code,detail)
                blocked=(code=="unknown")
        rows.append(row)
    allowed=[r["day"] for r in rows if r["code"]=="free"]
    token=journal.ticket(cfg,allowed) if provider is not None and not book else ""
    return {"rows":rows, "token":token}


def dispatch(data):
    op=data["operation"]
    if op=="room_list":
        return portal.list_rooms()
    if op=="room_connect":
        return portal.connect()
    if op=="room_login":
        return portal.open_portal()
    if op=="room_plan":
        return process(data)
    if op not in ("room_check","room_book","room_prefill"):
        raise InputError("不支持的会议室操作。")
    if not any(not x.expired(beijing()) for x in slots(data)):
        return process(data)
    if op in {"room_prefill","room_book"}:
        portal.contact_fields(data)
    if op=="room_book" and (data.get("agreement")!=portal.RULE or data.get("confirmed") is not True):
        raise InputError("请确认预约须知与所选时段。")
    with portal.site() as page:
        if not portal.authenticated(page):
            raise InputError("请先登录校内平台，登录后重新核对。")
        provider=portal.Portal(page,data)
        if op=="room_prefill":
            selected=data.get("selected",[])
            slot=next((s for s in slots(data) if [s.day.isoformat()]==selected and not s.expired(beijing())),None)
            if not slot:
                raise InputError("请仅选择一个未来日期进行预填。")
            row=reconcile(slot,provider,Journal())
            if row["code"]!="free":
                raise InputError(row["state"]+" · "+row["detail"])
            return {"message":slot.room+"  "+slot.day.isoformat()+"  "+slot.start+"–"+slot.end+"  ·  "+provider.prefill(slot)}
        return process(data,provider,book=op=="room_book")
