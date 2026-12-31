"""Provider-scoped monthly plans, selected-date confirmation and verified Tencent numbers."""
from calendar import monthrange
from datetime import date
import json
import re
import time
from . import sjtu, pku
from .notice import InputError, clean, key, meeting_id, parse_day
from .rooms import Journal, Slot, clock, beijing

DURATION=180
SERVICE="SJTU"
STATES={"new":"待核对","past":"已过期","free":"可预填","ours":"已有会议",
        "pending":"待回执","busy":"时段冲突","review":"需复核","unknown":"结果待核实",
        "locked":"处理中","unavailable":"暂不可约"}


STATES.update(unverified="待查回执",resource="待申请资源",submitted="待锁定",rejected="锁定失败")


def provider(cfg):
    name=cfg.get("videoProvider","sjtu")
    if name not in ("sjtu","pku"):
        raise InputError("请选择交我办或北京大学的腾讯会议账号。")
    return name


def log_for(cfg):
    return VideoLog(pku.root()) if provider(cfg)=="pku" else VideoLog()


def span(start):
    minutes=clock(start)
    if minutes%30 or minutes+DURATION>=24*60:
        raise InputError("请选整点或半点，三小时会议不能跨日。")
    return start,"%02d:%02d" % divmod(minutes+DURATION,60)


def slots(cfg):
    try:
        month=cfg["month"]
        wd=cfg["weekday"]
        if not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])",month) or type(wd)!=int or not 0<=wd<7:
            raise ValueError
        y,m=map(int,month.split("-"))
    except (KeyError,ValueError,TypeError):
        raise InputError("请检查预约月份和星期。")
    title=cfg.get("purpose","ccnn 组会")
    if not isinstance(title,str) or not title.strip() or len(title)>50 or any(ord(c)<32 for c in title):
        raise InputError("请填写 1 至 50 字的会议主题。")
    start,end=span(cfg.get("start","19:00"))
    days=[date(y,m,i+1) for i in range(monthrange(y,m)[1])]
    return [Slot(d,start,end,provider(cfg).upper(),title.strip()) for d in days if d.weekday()==wd]


def signature(cfg):
    return json.dumps([s.key+(s.purpose,) for s in slots(cfg)],ensure_ascii=False)


def row(slot,state,detail="",number=""):
    label="资源已锁定" if slot.room=="PKU" and state=="ours" else STATES[state]
    return dict(day=slot.day.isoformat(),start=slot.start,end=slot.end,code=state,videoProvider=slot.room.lower(),
                state=label,detail=detail,number=meeting_id(number) if state in ("ours","resource","submitted","rejected","unverified") else "")


class VideoLog(Journal):
    signature=staticmethod(signature)

    def __init__(self,folder=None):
        super().__init__(folder or sjtu.root())
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS intents (token TEXT PRIMARY KEY, actions TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS steps (
                day TEXT, start TEXT, end TEXT, purpose TEXT, number TEXT, state TEXT, detail TEXT,
                PRIMARY KEY(day,start,end))""")
            db.execute("""CREATE TABLE IF NOT EXISTS numbers (
                day TEXT, start TEXT, end TEXT, purpose TEXT, number TEXT, updated INTEGER,
                PRIMARY KEY(day,start,end))""")

            db.execute("""CREATE TABLE IF NOT EXISTS dated (
                day TEXT, start TEXT, end TEXT, number TEXT,
                PRIMARY KEY(day,start,end))""")

    def ticket(self,cfg,allowed,rows=None):
        token=super().ticket(cfg,allowed)
        if token and provider(cfg)=="pku":
            # Bind the two different approvals: create then apply, or apply for this exact ID.
            records={r["day"]:r.get("number","") for r in (rows or []) if r["day"] in allowed}
            with self.db() as db:
                db.execute("DELETE FROM intents WHERE token NOT IN (SELECT token FROM reviews)")
                db.execute("INSERT INTO intents VALUES(?,?)",(token,json.dumps(records)))
        return token

    def consume(self,cfg,tok,selected):
        super().consume(cfg,tok,selected)
        if provider(cfg)!="pku":
            return {}
        with self.db() as db:
            item=db.execute("SELECT actions FROM intents WHERE token=?",(tok,)).fetchone()
            db.execute("DELETE FROM intents WHERE token=?",(tok,))
        expected=json.loads(item[0]) if item else {}
        if not set(selected)<=set(expected):
            raise InputError("北大会议申请内容不完整，请重新核对。")
        return expected

    def update(self,slot,state,detail,number="",dated=False,*,audit=False):
        interim=meeting_id(number) if slot.room=="PKU" and state in ("resource","submitted","rejected","unverified") else ""
        number=meeting_id(number) if state=="ours" else ""
        if state=="ours" and not number:
            raise InputError("未读到有效会议号。")
        with self.db() as db:
            if audit and state!="ours":
                # A one-off search for another subject must not invalidate its cache.
                cached=db.execute("SELECT purpose FROM numbers WHERE day=? AND start=? AND end=?",slot.key[1:]).fetchone()
                if not cached or key(cached[0])!=key(slot.purpose):
                    return
            if slot.room=="PKU" and (interim or number):
                db.execute("INSERT OR REPLACE INTO steps VALUES(?,?,?,?,?,?,?)",
                           slot.key[1:]+(slot.purpose,interim or number,state,detail[:180]))
            db.execute("DELETE FROM numbers WHERE day=? AND start=? AND end=?",slot.key[1:])
            db.execute("DELETE FROM dated WHERE day=? AND start=? AND end=?",slot.key[1:])
            if number and dated is True:
                db.execute("INSERT INTO dated VALUES(?,?,?,?)",slot.key[1:]+(number,))
            if number:
                db.execute("INSERT INTO numbers VALUES(?,?,?,?,?,?)",
                           slot.key[1:]+(slot.purpose,number,int(time.time())))
            if not audit and state in ("ours","pending","unknown","resource","rejected","submitted","unverified"):
                self._write(db,slot,state,detail)

    def claim(self,slot,*,resume_only=False):
        if slot.room!="PKU":
            return super().claim(slot)
        with self.db() as db:
            prev=db.execute("SELECT code FROM receipts WHERE room=? AND day=? AND start=? AND end=?",slot.key).fetchone()
            if resume_only:
                if not prev or prev[0]!="unknown":
                    return False
                if db.execute("SELECT 1 FROM steps WHERE day=? AND start=? AND end=?",slot.key[1:]).fetchone():
                    return False
            elif prev and prev[0]!="resource":
                return False
            self._write(db,slot,"locked","北大会议创建或申请中，请勿重复提交。")
            return True

    def step(self,slot):
        with self.db() as db:
            saved=db.execute("SELECT purpose,number,state,detail FROM steps WHERE day=? AND start=? AND end=?",slot.key[1:]).fetchone()
        return saved if saved and key(saved[0])==key(slot.purpose) else None

    def find(self,day,start,end,purpose=None):
        with self.db() as db:
            item=db.execute("SELECT purpose,number FROM numbers WHERE day=? AND start=? AND end=?",
                            (day.isoformat(),start,end)).fetchone()
        if not item or (purpose and key(item[0])!=key(purpose)):
            return ""
        return meeting_id(item[1])

    def date_password(self,day,times,number):
        if not number:
            return False
        pair=self.interval(times)
        if not pair:
            return False
        with self.db() as db:
            return db.execute("SELECT 1 FROM dated WHERE day=? AND start=? AND end=? AND number=?",
                              (parse_day(day).isoformat(),*pair,meeting_id(number))).fetchone() is not None

    @staticmethod
    def interval(times):
        found=re.findall(r"(?<!\d)([0-2]?\d:[0-5]\d)(?!\d)",str(times).replace("：",":"))
        if len(found)!=2:
            return ""
        start,end=[t.zfill(5) for t in found]
        if clock(end)-clock(start)!=DURATION:
            return ""
        return start,end

    def match(self,day,times,purpose):
        pair=self.interval(times)
        return self.find(parse_day(day),*pair,purpose) if pair else ""


def other_account(s,log):
    # A peer check must never create, migrate or update another provider's ledger.
    from contextlib import closing
    import sqlite3
    peer="sjtu" if s.room=="PKU" else "pku"
    folder=sjtu.root() if peer=="sjtu" else pku.root()
    if folder.parent!=log.path.parent.parent:
        return False
    path=folder/"bookings.sqlite3"
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
            num=db.execute("SELECT 1 FROM numbers WHERE day=? AND start=? AND end=?",s.key[1:]).fetchone()
            prev=db.execute("SELECT code FROM receipts WHERE room=? AND day=? AND start=? AND end=?",(peer.upper(),)+s.key[1:]).fetchone()
            return bool(num or (prev and prev[0] in {"ours","pending","unknown","locked","resource","submitted","rejected","unverified"}))
    except sqlite3.Error as exc:
        raise InputError("另一个腾讯会议账号的本机记录无法核对，已暂停补订。") from exc


def local(s,log,now):
    if s.expired(now):
        return row(s,"past","本次跳过")
    num=log.find(s.day,s.start,s.end,s.purpose)
    if num:
        return row(s,"ours","本机上次核对",num)
    existing=log.lookup(s)
    if existing and existing[0] in ("ours","locked","unknown","pending"):
        return row(s,"review","需重新联网核对")
    if existing and existing[0] in ("resource","submitted","rejected","unverified"):
        saved=log.step(s)
        if saved and saved[2]==existing[0]:
            return row(s,existing[0],existing[1],saved[1])
        return row(s,"review","另有一笔同一时段的记录，请核对。")
    return row(s,"new","尚未核对")


def inspect(s,portal,log,*,manual=False):
    state,detail,num=portal.inspect(s)
    last=log.lookup(s)
    resume=bool(manual and s.room=="PKU" and state=="resource" and num and last and last[0]=="unknown"
                and getattr(portal,"no_applications_for","")==num and not log.step(s))
    if resume:
        detail="已核实腾讯会议号与完整时段。门户尚无申请，复核后只补资源申请，不重复建会。"
    elif s.room=="PKU" and state=="resource" and last and last[0] in ("submitted","unknown","ours","locked","rejected","unverified"):
        state,detail,num="review","上次已尝试申请，请核对门户回执，避免再次提交。",""
    if state=="free" and last and last[0] in ("ours","locked","unknown","pending","resource","rejected","submitted","unverified"):
        state,detail="review","与本机记录不一致"
    # A read-only recovery must not re-enable background writes or clear the unknown receipt.
    if not resume:
        log.update(s,state,detail,num,getattr(portal,"date_verified",False))
    result=row(s,state,detail,num)
    if resume:
        result["resumeOnly"]=True
    # The main status describes only the current account. A separate flag is
    # used to guard unattended booking and the explicit dual-account consent.
    if state in ("free","resource"):
        try:
            result["peer"]=other_account(s,log)
        except InputError:
            result["peerUnclear"]=True
    return result


def run(data,portal=None,log=None,now=None):
    op=data["operation"]
    batch=slots(data)
    now=now or beijing()
    log=log or log_for(data)
    selected=data.get("selected",[])
    book=op=="video_book"
    preview=op=="video_prefill"
    if book or preview:
        if not isinstance(selected,list) or not selected or any(type(x)!=str for x in selected):
            raise InputError("请先选择日期。")
        if not set(selected)<={s.day.isoformat() for s in batch if not s.expired(now)}:
            raise InputError("所选日期不在当前计划或已过期。")
        if portal is None:
            raise InputError("请先联网核对。")
        if book:
            if data.get("confirmed") is not True:
                raise InputError("请先确认所选云会议。")
            expected=log.consume(data,data.get("token",""),selected)
        elif len(selected)!=1:
            raise InputError("预填一次只可选一场。")
    overlap=data.get("keepOtherDates",[])
    if book and (not isinstance(overlap,list) or any(not isinstance(d,str) or d not in selected for d in overlap)):
        raise InputError("请重新确认跨账号保留的日期。")
    output=[]
    paused=False
    for s in batch:
        day=s.day.isoformat()
        if not portal or s.expired(now) or ((preview or book) and day not in selected):
            output.append(local(s,log,now))
            continue
        if paused:
            output.append(row(s,"new","本批已暂停"))
            continue
        try:
            result=inspect(s,portal,log,manual=not data.get("background",False))
            if preview:
                if result["code"] not in ("free","resource"):
                    raise InputError(result["state"]+" · "+result["detail"])
                return {"message":day+"  "+s.start+"–"+s.end+"  ·  "+portal.prefill(s)}
            if book and result["code"] in ("free","resource"):
                if result.get("peerUnclear"):
                    raise InputError("无法核对另一账号的本机记录，未提交。")
                if result.get("peer") and day not in overlap:
                    raise InputError("另一账号已有同一时段的本机记录。请复核后确认是否另订。")
                if s.room=="PKU" and expected.get(day)!=result["number"]:
                    raise InputError("已建会议或会议号发生变化，请重新核对后确认。")
                portal.prefill(s)
                resume=bool(result.get("resumeOnly"))
                if resume and (not result["number"] or getattr(portal,"no_applications_for","")!=result["number"]):
                    raise InputError("已办事项已变动，请重新核对。")
                if s.expired(beijing()) or not (log.claim(s,resume_only=True) if resume else log.claim(s)):
                    result=row(s,"review","已过期或已有记录")
                    paused=True
                else:
                    try:
                        portal.submit(s)
                        state,detail,num=portal.inspect(s)
                        if state not in {"ours","pending","submitted","resource","rejected","unverified"}:
                            state,detail,num="unknown","未查到明确回执",""
                        log.update(s,state,detail,num,getattr(portal,"date_verified",False))
                        result=row(s,state,detail,num)
                    except Exception:
                        log.update(s,"unknown","平台回执待核实")
                        result=row(s,"unknown","未确认，请勿重订")
                    paused=result["code"] in ("unknown","resource","rejected","unverified")
        except Exception as exc:
            info=str(exc) if isinstance(exc,InputError) else "云视频网页核对失败"
            if preview:
                raise InputError(info)
            result=row(s,"review",info)
            paused=True
        output.append(result)
    free=[r["day"] for r in output if r["code"] in ("free","resource")]
    token=log.ticket(data,free,output) if op=="video_check" else ""
    return dict(rows=output,token=token,videoProvider=provider(data))


def dispatch(data):
    op=data["operation"]
    use_pku=provider(data)=="pku"
    if op=="video_probe" and use_pku:
        return pku.probe()
    if op=="video_profile" and use_pku:
        pku.contact(data.get("pkuContact"))
        return {"ok":True}
    if op=="video_login" and use_pku:
        return pku.login()
    if op=="video_login":
        return sjtu.login()
    if op=="video_lookup":
        return {"number":log_for(data).match(data["day"],data["time"],data.get("purpose","ccnn 组会"))}
    if op=="video_plan":
        return run(data)
    if op not in {"video_check","video_book","video_prefill"}:
        raise InputError("不支持的云会议操作。")
    if op=="video_book" and data.get("confirmed") is not True:
        raise InputError("请先确认所选云会议。")
    if all(s.expired(beijing()) for s in slots(data)):
        return run(dict(data,operation="video_plan"))
    if use_pku:
        with pku.session(data.get("pkuContact")) as cloud:
            return run(data,cloud)
    with sjtu.session() as page:
        return run(data,sjtu.Cloud(page))
