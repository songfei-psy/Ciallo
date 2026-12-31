"""Local semester plans, unattended reservations and the two-day notice inbox.

The foreground app grants a bounded set of dates. No scheduler is registered
by importing this module, reading a preview or running tests.
"""
from calendar import monthrange
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
import json
import os
import sqlite3
from . import papers, portal, rooms, sheet, sjtu, video, pku
from .notice import InputError, Plan, WEEKDAYS, notice, parse_day

DAY = timedelta(days=1)
SERVICES = {"video":"云视频", "room":"线下会议室"}
LABELS = {"profile":"未提交，请在「设置 → 登录与资料」中将有效联系人存入钥匙串或解锁钥匙串",
          "ours":"已核实","free":"未见冲突","busy":"时段冲突","review":"需核对",
          "unknown":"结果不明，请人工核对","pending":"待审批或回执","unavailable":"暂未开放",
          "past":"已过期","new":"未处理","locked":"待核对","login":"请重新登录","offline":"请检查网络"}


LABELS.update(unverified="会议已创建，申请回执未确认，已暂停",resource="已创建，需申请资源",submitted="已提交，锁定待确认",rejected="资源锁定失败",other="另一个腾讯会议账号有同一时段的记录，未重复预约")


def channel(k,t):
    return "pkuVideo" if k=="video" and video.provider(t)=="pku" else k


def service_name(k,t):
    return "北大云视频" if channel(k,t)=="pkuVideo" else SERVICES[k]


def root():
    return portal.data_dir().parent / "automation"


def problem(exc):
    return str(exc)[:160] if isinstance(exc, InputError) else "操作未完成，请核对网络或登录状态"


def next_end(today):
    first=(today.replace(day=28)+4*DAY).replace(day=1)
    return first.replace(day=monthrange(first.year,first.month)[1])


def allowed_days(raw):
    a,b=parse_day(raw.get("begin")),parse_day(raw.get("end"))
    if a>b or b-a>366*DAY or not (2000<=a.year<=b.year<=2099):
        raise InputError("请按学期选择开始和结束日期，最长一年。")
    week=raw.get("weekday")
    if type(week)!=int or not 0<=week<7:
        raise InputError("请选择星期。")
    first=a+DAY*((week-a.weekday())%7)
    if first>b:
        raise InputError("日期范围内没有选定的星期。")
    return [first+i*DAY for i in range(0,(b-first).days+1,7)]


def checks(term, k):
    # In mixed mode only the writable platform retains its legacy true flag.
    # Older clients never gain write permission for a newly monitored service.
    return term[k] or k in term.get("monitor", [])


def writes(term, k):
    return term[k] is True and term["watch"] is False and k not in term.get("monitor", [])


def spec(raw):
    days=allowed_days(raw)
    item={k:raw.get(k) for k in ("weekday","start","roomStart","roomEnd","purpose","video","room")}
    # Original 0.4.0 plans had explicit per-platform authorizations and no watch flag.
    item["roomNumber"]=portal.room_number(raw.get("roomNumber",portal.DEFAULT_ROOM))
    item["watch"]=raw.get("watch",False)
    if type(item["watch"]) is not bool or not all(type(item[k]) is bool for k in SERVICES):
        raise InputError("请分别选择是否自动预约两个平台。")
    item["videoProvider"]=video.provider(raw)
    monitor = raw.get("monitor", [])
    if isinstance(monitor,list) and item["videoProvider"]=="pku":
        # Legacy clients reject an unknown monitor instead of scheduling via SJTU.
        monitor=[k for k in monitor if k!="pkuVideo"]
    if not isinstance(monitor, list) or any(not isinstance(k, str) or k not in SERVICES or item[k] for k in monitor):
        raise InputError("平台只读与补订范围冲突，请重新选择。")
    if item["videoProvider"]=="pku":
        monitor=monitor+["pkuVideo"]
    if monitor:
        item["monitor"] = sorted(set(monitor))
    if any(not isinstance(item[k],str) for k in ("start","roomStart","roomEnd","purpose")):
        raise InputError("请检查线上和线下时段、会议主题。")
    item.update(begin=parse_day(raw["begin"]).isoformat(),end=parse_day(raw["end"]).isoformat())
    item["purpose"]=item["purpose"].strip()
    item["dates"]=[x.isoformat() for x in days]
    for service in SERVICES:
        cfg=meeting_config(service,item,days[0])
        (rooms.slots if service=="room" else video.slots)(cfg)
    return item


def meeting_config(service,term,d):
    cfg=dict(month=d.strftime("%Y-%m"),weekday=term["weekday"],purpose=term["purpose"])
    if service=="video":
        cfg.update(start=term["start"],videoProvider=video.provider(term))
    else:
        cfg.update(start=term["roomStart"],end=term["roomEnd"],room=term.get("roomNumber",portal.DEFAULT_ROOM))
    return cfg


@dataclass(frozen=True)
class Event:
    day: date
    term: dict

    @property
    def iso(self):
        return self.day.isoformat()

    def slot(self,k):
        t=self.term
        start,end=video.span(t["start"]) if k=="video" else (t["roomStart"],t["roomEnd"])
        return rooms.Slot(self.day,start,end,video.provider(t).upper() if k=="video" else t.get("roomNumber",portal.DEFAULT_ROOM),t["purpose"])

    @property
    def time(self):
        s=self.slot("video")
        return ("晚上 " if s.start>="18:00" else "")+s.start+"-"+s.end

    @property
    def identity(self):
        # Preserve the original 1701 inbox and gate keys on upgrade.
        fields=[self.iso,self.term["start"],self.term["roomStart"],self.term["roomEnd"],self.term["purpose"]]
        number=self.slot("room").room
        if number!=portal.DEFAULT_ROOM:
            fields.append(number)
        if video.provider(self.term)=="pku":
            fields.append("PKU")
        return json.dumps(fields,ensure_ascii=False)

    def due(self,now):
        return self.day-2*DAY<=now.date() and not self.slot("video").expired(now)

    def in_window(self,k,today):
        # Cloud bookings open by calendar month; campus calendar exposes 30 days including today.
        limit=next_end(today) if k=="video" else min(next_end(today),today+29*DAY)
        return today<=self.day<=limit


def room_agreement(number):
    # Legacy agents must not interpret a newly authorized room as 1701.
    return portal.RULE if number==portal.DEFAULT_ROOM else portal.RULE+" · "+number


def events(terms):
    # A newer semester takes over on its start day. Earlier reservations remain intact.
    result={}
    for raw in terms:
        t=spec(raw)
        if raw.get("dates")!=t["dates"]:
            raise InputError("自动化日期与确认清单不一致，请重新启用。")
        if writes(t, "room") and raw.get("agreement")!=room_agreement(t["roomNumber"]):
            raise InputError("会议室号或校内须知发生变化，尚未确认，请重新启用。")
        if writes(t,"video") and video.provider(t)=="pku" and "pkuVideo" not in raw.get("monitor",[]):
            raise InputError("请重新确认北京大学视频预约和资源申请。")
        result={d:e for d,e in result.items() if d<t["begin"]}
        for d in t["dates"]:
            result[d]=Event(date.fromisoformat(d),t)
    return list(result.values())


def preview(raw,now):
    t=spec(raw)
    days=[date.fromisoformat(d) for d in t["dates"]]
    lines=[]
    for d in days:
        e=Event(d,t)
        when=d-2*DAY
        state="已过期" if e.slot("video").expired(now) else "通知 "+when.strftime("%m.%d")
        if not e.slot("video").expired(now):
            if checks(t,"video"):
                first=d.replace(day=1)-DAY
                state+="    线上 "+first.strftime("%m.01")
            if checks(t,"room"):
                state+="    "+e.slot("room").room+" "+(d-29*DAY).strftime("%m.%d")
        lines.append(f"{d:%Y.%m.%d}  周{WEEKDAYS[d.weekday()]}    {state}")
    future=[x for x in days if not Event(x,t).slot("video").expired(now)]
    return dict(term=t,dates=lines,count=len(future),next=(future[0]-2*DAY).isoformat() if future else "")


@contextmanager
def exclusive(folder):
    """A crash releases this OS lock. Each booking also has its own atomic claim."""
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with open(folder/"run.lock","a+b") as lock:
        try:
            if os.name=="nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise InputError("已有自动化任务正在运行，请稍后刷新。")
        yield


def encode(x):
    return json.dumps(x,ensure_ascii=False,default=str)


class Store:
    def __init__(self,base=None):
        self.base=Path(base or root())
        self.base.mkdir(parents=True,mode=0o700,exist_ok=True)
        self.file=self.base/"tasks.sqlite3"
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                  task TEXT PRIMARY KEY, stamp TEXT, code TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS drafts (
                  day TEXT PRIMARY KEY, stamp TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS runs (
                  id INTEGER PRIMARY KEY, stamp TEXT, summary TEXT, details TEXT);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.file,timeout=8)) as db:
            with db:
                yield db

    def get(self,name):
        with self.db() as db:
            row=db.execute("SELECT stamp,code,payload FROM tasks WHERE task=?",(name,)).fetchone()
        return (row[0],row[1],json.loads(row[2])) if row else ("","",{})

    def put(self,name,stamp,code,payload=None):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?,?,?)",
                       (name,stamp,code,encode(payload or {})))

    def draft(self,day,stamp,payload):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?)",(day,stamp,encode(payload)))

    def has_draft(self,day,payload):
        with self.db() as db:
            row=db.execute("SELECT payload FROM drafts WHERE day=?",(day,)).fetchone()
        return bool(row and json.loads(row[0])==payload)

    def report(self,stamp,summary,lines):
        with self.db() as db:
            db.execute("INSERT INTO runs(stamp,summary,details) VALUES(?,?,?)",
                       (stamp,summary,"\n".join(lines)))
            db.execute("DELETE FROM runs WHERE id <= (SELECT MAX(id)-120 FROM runs)")

    def inbox(self):
        with self.db() as db:
            recent=db.execute("SELECT day,stamp,payload FROM drafts ORDER BY day DESC LIMIT 36").fetchall()
            history=db.execute("SELECT stamp,summary,details FROM runs ORDER BY id DESC LIMIT 30").fetchall()
        return dict(drafts=[dict(day=d,stamp=t,**json.loads(v)) for d,t,v in recent],
                    runs=[dict(stamp=t,summary=s,details=d) for t,s,d in history])


class Live:
    """Use the same submitter, review ticket and claim ledger as manual bookings."""
    def __init__(self,profile,active):
        self.pku_contact=None
        self.profile=profile
        self.active=active

    @contextmanager
    def connect(self,k,writing):
        if k=="pkuVideo":
            with pku.session(self.pku_contact if writing else None,active=self.active) as cloud:
                yield cloud
        elif k=="video":
            with sjtu.session() as page:
                yield sjtu.Cloud(page)
        else:
            contact=None
            if writing and self.profile:
                try:
                    contact=dict(portal.contact_fields(self.profile),agreement=portal.RULE,confirmed=True)
                except InputError:
                    pass  # Existing reservations can be checked without a contact.
            with portal.site() as page:
                if not portal.authenticated(page):
                    raise InputError("请重新登录北大会议室。")
                provider=portal.Portal(page,contact)
                provider.contact_missing=not contact
                yield provider

    def checked(self,provider,k,e,allow):
        cfg=meeting_config(k,e.term,e.day)
        s=e.slot(k)
        if k=="video":
            journal=video.log_for(e.term)
            row=video.inspect(s,provider,journal)
        else:
            journal=rooms.Journal()
            row=rooms.reconcile(s,provider,journal)
        if row["code"] not in ("free","resource") or not allow or not writes(e.term,k):
            return row["code"]
        if k=="video" and (row.get("peer") or row.get("peerUnclear")):
            return "other" if row.get("peer") else "review"
        if k=="room" and getattr(provider,"contact_missing",False):
            return "profile"
        if not self.active() or not e.term[k] or e.iso not in e.term["dates"]:
            raise InputError("授权已暂停或变更，未提交。")
        token=journal.ticket(cfg,[e.iso],[row]) if k=="video" else journal.ticket(cfg,[e.iso])
        cfg.update(confirmed=True,selected=[e.iso],token=token)
        guarded=SubmitGuard(provider,self.active)
        if k=="video":
            cfg["operation"]="video_book"
            cfg["background"]=True
            result=video.run(cfg,guarded,log=journal)
        else:
            cfg["agreement"]=portal.RULE
            result=rooms.process(cfg,guarded,book=True,journal=journal)
        return next(r["code"] for r in result["rows"] if r["day"]==e.iso)

    def verified(self,e):
        log=video.log_for(e.term)
        num=log.match(e.day,e.time,e.term["purpose"])
        return num,log.date_password(e.day,e.time,num)


class SubmitGuard:
    def __init__(self,provider,active):
        self.provider,self.active=provider,active

    def __getattr__(self,name):
        return getattr(self.provider,name)

    def submit(self,slot):
        if not self.active():
            raise InputError("计划已停用，取消提交。")
        self.provider.submit(slot)


def audit(raw,now,service):
    t=spec(raw)
    es=[Event(date.fromisoformat(d),t) for d in t["dates"]]
    lines=[]
    for k in SERVICES:
        label=service_name(k,t)
        if k=="room":
            label+=" "+t["roomNumber"]
        if not checks(t,k):
            continue
        candidates=[e for e in es if e.in_window(k,now.date()) and not e.slot(k).expired(now)]
        if not candidates:
            lines.append(label+"   尚未进入预约窗口")
            continue
        try:
            with service.connect(channel(k,t),False) as browser:
                for e in candidates:
                    result=browser.inspect(e.slot(k))
                    code=result[0]
                    detail=LABELS.get(code,"请核对")
                    if k=="video":
                        if code=="ours":
                            detail+="    会议号 "+result[2]
                        # Cache a matched number locally without claiming a booking or issuing a ticket.
                        video.log_for(t).update(e.slot(k),*result,dated=getattr(browser,"date_verified",False),audit=True)
                    lines.append(e.iso+"    "+label+"    "+detail)
        except Exception as exc:
            lines.append(label+"    "+problem(exc))
    return dict(lines=lines or ["未勾选预约平台。仅生成通知时无需预订。"])


class Cycle:
    def __init__(self,store,service,now,folder="",pdf=False,reader=None,fetch=papers.download):
        self.store,self.service,self.now=store,service,now
        self.source=sheet.source(store.base)
        self.folder,self.pdf,self.fetch=folder,pdf,fetch
        self.reader=reader or (lambda day: sheet.online(day,url=self.source.url))
        self.today=now.date()
        self.stamp=now.strftime("%Y-%m-%d %H:%M")
        self.lines=[]
        self.warnings=0
        self.changed=False
        self.plans={}
        self.results={}
        self.needs_login=set()
        self.refreshing=False

    def note(self,line,warn=False):
        self.lines.append(line)
        self.warnings+=int(warn)

    def read(self,e):
        identity=self.source.key(e.identity)
        name="sheet:"+identity
        _,code,item=self.store.get(name)
        if code=="ok" and not self.refreshing:
            plan=Plan.from_dict(item)
        else:
            try:
                plan=self.reader(e.day)
                if plan.current.day!=e.day:
                    raise InputError("文档日期与目标不一致。")
                plan.current.validate()
                if plan.current.paper and not plan.current.cancelled and not plan.title:
                    raise InputError("缺少文献题目，请核对「汇报名单」的备注。")
                self.store.put(name,self.stamp,"ok",asdict(plan))
            except Exception as exc:
                msg=problem(exc)
                self.store.put(name,self.stamp,"failed")
                self.store.put("draft:"+identity,self.stamp,"invalid")
                self.note(e.iso+"  文档未能核对  "+msg,True)
                self.store.draft(e.iso,self.stamp,dict(text="",status="排期待核对",note=msg,source=self.source.revision))
                return
        self.plans[e.iso]=plan
        if plan.current.cancelled:
            self.changed |= code!="ok" or self.refreshing
            self.store.put("draft:"+identity,self.stamp,"cancelled")
            self.note(e.iso+"  本周无组会，已跳过通知与下载，已有预约保留。")
            self.store.draft(e.iso,self.stamp,dict(text="",status="停会",note="不生成通知，已订资源保持不变。",source=self.source.revision))

    def pending(self,es,k):
        for e in es:
            if not checks(e.term,k) or not e.in_window(k,self.today) or e.slot(k).expired(self.now):
                continue
            due=e.due(self.now)
            if due and (e.iso not in self.plans or self.plans[e.iso].current.cancelled):
                continue
            task="book:"+encode(e.slot(k).key+(e.term["purpose"],))
            _,prior,meta=self.store.get(task)
            # Revalidate once at notice time even if a previous run found a receipt.
            if prior=="ours" and not self.refreshing and (not due or meta.get("final")):
                self.results[(k,e.iso)]="ours"
                continue
            allow=writes(e.term,k) and not self.refreshing and e.day>self.today and prior not in {"ours","pending","unknown","locked","submitted","rejected","unverified"}
            yield e,task,allow,due

    def bookings(self,es,k):
        groups={}
        for job in self.pending(es,k):
            groups.setdefault(channel(k,job[0].term),[]).append(job)
        for account,work in groups.items():
            self.batch(work,k,account)

    def batch(self,work,k,account):
        if not work:
            return
        label=service_name(k,work[0][0].term)
        try:
            with self.service.connect(account,any(v[2] for v in work)) as provider:
                for e,task,allow,due in work:
                    if not self.service.active():
                        raise InputError("计划已暂停或替换。")
                    label=service_name(k,e.term)+(" "+e.slot(k).room if k=="room" else "")
                    code=self.service.checked(provider,k,e,allow)
                    self.results[(k,e.iso)]=code
                    self.store.put(task,self.stamp,code,dict(final=due and code=="ours"))
                    if code=="login":
                        self.needs_login.add(account)
                    if code=="free" and (self.refreshing or not writes(e.term,k)):
                        self.note(e.iso+"  "+label+"  未查到预约，已按只读设置跳过",due)
                    else:
                        self.note(e.iso+"  "+label+"  "+LABELS.get(code,"待核对"),code!="ours")
                    if code in ("unknown","locked","offline","login","unverified") or (allow and code in ("resource","rejected")):
                        self.note(label+"  已暂停本批后续申请，请先核对平台。",True)
                        break
        except Exception as exc:
            detail=problem(exc)
            if any(marker in detail for marker in ("重新登录","登录已过期","登录未完成","请先登录","请点「登录交大」")):
                self.needs_login.add(account)
                detail+="  请到「设置 → 登录与资料」重新登录。"
            self.note(label+"  "+detail,True)

    def compose(self,e):
        plan=self.plans.get(e.iso)
        if not plan or plan.current.cancelled:
            return
        warnings=[]
        num,dated="",False
        status=self.results.get(("video",e.iso))
        if checks(e.term,"video") and status not in (None,"ours"):
            warnings.append("北大资源尚未锁定，请复核" if status in ("resource","submitted","rejected","unverified") else "未能确认云视频，请补充会议号")
        else:
            try:
                num,dated=self.service.verified(e)
            except Exception:
                pass
            if not num:
                warnings.append("会议号待补充")
            elif status is None:
                prefix="登录或网络异常" if checks(e.term,"video") else "未启用线上核对"
                warnings.append(prefix+"，仅使用本机上次核实的号码，请复核")
                dated=False
            elif not dated:
                warnings.append("未核实日期密码，请核对入会方式")
        number=e.slot("room").room
        place="王克桢楼"+number
        if checks(e.term,"room") and self.results.get(("room",e.iso))!="ours":
            place="待确认"
            warnings.append(number+" 尚未核实")
        text=notice(plan,num,e.time,place,dated=dated,url=self.source.url)
        extra=[]
        if not checks(e.term,"room"):
            extra.append("线下由管理员确认")
        elif self.results.get(("room",e.iso))=="ours" and e.slot("room").end!=e.slot("video").end:
            extra.append(number+" 已订至 "+e.slot("room").end)
        info=dict(text=text,status="待核对" if warnings else "通知已生成",note=" · ".join(warnings+extra),pdf="",source=self.source.revision,
                  videoProvider=video.provider(e.term), papers=papers.entries(plan))
        key="draft:"+self.source.key(e.identity)
        _,previous,old=self.store.get(key)
        # Persist text before looking up the paper. A failed PDF never removes the draft.
        if not previous or old.get("text")!=text:
            self.store.draft(e.iso,self.stamp,info)
        if self.pdf and plan.can_download:
            def fetch_one(single):
                job = "pdf:" + self.source.key(e.identity) + encode([single.title, self.folder])
                _, done, payload = self.store.get(job)
                if done == "ok" and payload.get("file") and Path(payload["file"]).is_file():
                    return payload["file"], payload.get("label", "PDF · 已保存").removeprefix("PDF · ")
                path, kind = self.fetch(single, self.folder)
                if path:
                    self.store.put(job, self.stamp, "ok", dict(file=str(path), label="PDF · " + kind))
                return path, kind

            files = info["papers"] = papers.collect(plan, fetch_one)
            info["pdf"] = files[0]["file"]
            self.warnings += sum(bool(row["error"]) for row in files)
            if len(files) > 1:
                saved = sum(bool(row["file"]) for row in files)
                extra.append(f"PDF 已保存 {saved}/{len(files)} 篇")
            elif files[0]["error"]:
                extra.append("PDF 未下载，" + files[0]["error"])
            else:
                extra.append("PDF · " + files[0]["kind"])
        info["note"]=" · ".join(warnings+extra)
        # Re-selecting an account can restore an unchanged cached result while the
        # day-indexed inbox still contains the other account's most recent draft.
        if old!=info or self.refreshing or not previous or not self.store.has_draft(e.iso,info):
            self.changed=True
            self.store.draft(e.iso,self.stamp,info)
            self.store.put(key,self.stamp,"ok",info)
        self.note(e.iso+"  "+info["status"]+"  "+info["note"],bool(warnings))

    def refresh(self,terms,day,*,initial=False):
        # A manual re-read never performs the other tasks of the daily cycle.
        if not initial and not any(item["day"]==day for item in self.store.inbox()["drafts"]):
            raise InputError("请在通知箱选择已生成的场次。")
        matches=[e for e in events(terms) if e.iso==day and e.due(self.now)]
        if len(matches)!=1:
            raise InputError("仅可重读当前计划中会前两天至开会前的通知。")
        self.refreshing=True
        e=matches[0]
        return self.process([Event(e.day,dict(e.term,watch=True))])

    def run(self,terms):
        return self.process(events(terms))

    def process(self,es):
        for e in es:
            if e.due(self.now):
                self.read(e)
        for k in SERVICES:
            self.bookings(es,k)
        for e in es:
            if e.due(self.now):
                try:
                    self.compose(e)
                except Exception as exc:
                    self.note(e.iso+"  通知未完成  "+problem(exc),True)
        if not self.lines:
            self.note("今天没有新增任务。" if any(not e.slot("video").expired(self.now) for e in es)
                      else "本期已结束，需新增下一学期。")
        summary="有事项待核对" if self.warnings else "检查完成"
        self.store.report(self.stamp,summary,self.lines)
        return dict(summary=summary,lines=self.lines,warnings=self.warnings,changed=self.changed,
                    needs_login=sorted(self.needs_login))


def read_config(base):
    try:
        cfg=json.loads((base/"plan.json").read_text(encoding="utf-8"))
        if isinstance(cfg,dict):
            return cfg
    except (ValueError,OSError):
        pass
    return {}


def tick(data,base=None,now=None,factory=Live,runner=Cycle):
    """The saved plan is the only authority for real writes, never command-line dates."""
    base=Path(base or root())
    revision=data.get("revision")
    def active():
        c=read_config(base)
        return bool(revision) and c.get("enabled") is True and c.get("revision")==revision and c==config
    with exclusive(base):
        config=read_config(base)
        if not active():
            return dict(skipped=True,summary="未启用，或计划已更改。")
        now=now or rooms.beijing()
        today=now.date().isoformat()
        hour=config.get("hour")
        if type(hour)!=int or not 0<=hour<=23 or not config.get("terms"):
            raise InputError("自动运行设置不完整，请重新确认。")
        store=Store(base)
        daily="daily:"+revision
        stamp,code,_=store.get(daily)
        if data.get("operation") in ("auto_refresh","auto_generate"):
            service=factory(None,active)
            return runner(store,service,now,data.get("folder",""),data.get("paper") is True).refresh(
                config["terms"],data.get("day"),initial=data["operation"]=="auto_generate")
        manual=data.get("operation")=="auto_run" and data.get("confirmed") is True
        if not manual and (now.hour<hour or (stamp==today and code=="done")):
            return dict(skipped=True,summary="未到时间或今天已运行。")
        events(config["terms"])
        service=factory(data.get("profile"),active)
        if isinstance(service,Live):
            service.pku_contact=data.get("pkuContact")
        report=runner(store,service,now,data.get("folder",""),data.get("paper") is True).run(config["terms"])
        store.put(daily,today,"done")
        return report


def dispatch(data):
    op=data["operation"]
    if op=="auto_dashboard":
        return dashboard()
    if op=="auto_selftest":
        from .selftest import check
        return check(launch=data.get("browsers") is True)
    if op=="auto_preview":
        return preview(data["term"],rooms.beijing())
    if op=="auto_audit":
        return audit(data["term"],rooms.beijing(),Live(None,lambda:False))
    if op=="auto_inbox":
        return Store().inbox()
    if op=="auto_check_profile":
        portal.contact_fields(data.get("profile") or {})
        return dict(ok=True)
    if op=="auto_run" and data.get("confirmed") is not True:
        raise InputError("请先确认执行已启用的计划。")
    if op in ("auto_run","auto_tick","auto_refresh","auto_generate"):
        return tick(data)
    raise InputError("未知的自动化操作。")


def dashboard(base=None, now=None):
    """Read local schedule, last known session signals and the existing inbox only."""
    base = Path(base or root())
    now = now or rooms.beijing()
    cfg = read_config(base)
    store = Store(base)
    result = store.inbox()
    result.update(sessions={}, upcoming=[], activeDays=[])
    try:
        src = sheet.source(base)
        result.update(sheetURL=src.url, source=src.revision)
    except InputError as exc:
        src = None
        result["issue"] = str(exc)
    # Retain past notices as written. Never show an old future notice or a
    # stale cancellation as if it came from the newly selected spreadsheet.
    for item in result["drafts"]:
        if item["day"] >= now.date().isoformat() and (src is None or item.get("source", "") != src.revision):
            item.update(text="", pdf="", papers=[], status="排期待核对", note="通知来源已更换，请重读文档。")
    for k, name in dict(SERVICES,pkuVideo="北大云视频").items():
        for run in result["runs"]:
            lines = [s for s in run["details"].splitlines()
                     if (s.startswith(name+" ") or ("  "+name+" ") in s or
                         (k=="room" and (s.startswith("1701 ") or "  1701  " in s)))
                     and "通知已生成" not in s and "登录或网络异常" not in s]
            if not lines:
                continue
            if any("登录" in s for s in lines):
                status = "login"
            elif any(("已核实" in s or "未查到预约" in s) for s in lines):
                status = "checked"
            else:
                status = "unknown"
            result["sessions"][k] = dict(state=status, stamp=run["stamp"])
            break
    if cfg.get("enabled") is not True:
        return result
    try:
        scheduled = events(cfg.get("terms", []))
    except InputError as exc:
        result["issue"] = str(exc)
        return result
    known = {d["day"]: d for d in result["drafts"]}
    for e in scheduled:
        result["activeDays"].append(e.iso)
        v = e.slot("video")
        if not v.expired(now):
            result["upcoming"].append(dict(day=e.iso, term={k:v for k,v in e.term.items() if k!="dates"},
                                          due=e.due(now), noticeDay=(e.day-2*DAY).isoformat()))
        draft = known.get(e.iso)
        if draft and draft["text"] and src and draft.get("source", "") == src.revision:
            identity = src.key(e.identity)
            _, state, sheet_data = store.get("sheet:"+identity)
            _, saved, payload = store.get("draft:"+identity)
            if (state == "ok" and saved == "ok" and payload.get("text") == draft["text"]
                    and draft.get("videoProvider", video.provider(e.term)) == video.provider(e.term)):
                plan = Plan.from_dict(sheet_data)
                draft.update(plan=sheet_data, paper=plan.can_download, doi=papers.doi(plan.link),
                             videoProvider=video.provider(e.term))
            elif not v.expired(now):
                # A different time or subject on the same date must not inherit a stale notice.
                draft.update(text="", pdf="", papers=[], status="排期待核对", note="计划已更换或尚未写完，请刷新或重读文档。")
    return result
