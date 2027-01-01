"""Browser adapter for the SJTU cloud meeting service."""
from . import webkit
from contextlib import contextmanager
from urllib.parse import urlsplit
import time
import json
import os
import tempfile
import re

from .notice import InputError, clean, key
from .portal import data_dir

HOME = "https://meeting.sjtu.edu.cn/"


def root():
    return data_dir().parent / "video"


def trusted(url):
    try:
        u=urlsplit(url)
        return u.scheme=="https" and u.netloc=="meeting.sjtu.edu.cn" and "\\" not in url
    except ValueError:
        return False


def signed_in(page):
    return trusted(page.url) and bool(page.get_by_text(
        re.compile(r"^\s*(我的会议|会议列表|新建会议|我的档案|预定会议|预订会议)\s*$")
    ).count())


def _meeting_cookie(c):
    return (isinstance(c,dict) and c.get("domain","").lstrip(".")=="meeting.sjtu.edu.cn"
            and c.get("expires",-1)==-1)


def _restore(ctx,folder):
    try:
        saved=json.loads((folder/"meeting-session.json").read_text(encoding="utf-8"))
        session_cookies=[c for c in saved if _meeting_cookie(c)]
        if session_cookies:
            ctx.add_cookies(session_cookies)
    except (OSError,ValueError,TypeError):
        pass


def _remember(ctx,folder):
    # Only the meeting service's own short-lived cookies, never the jAccount SSO cookies.
    selected=[c for c in ctx.cookies([HOME]) if _meeting_cookie(c)]
    fd,name=tempfile.mkstemp(prefix=".meeting-",dir=str(folder))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(selected,f)
        os.replace(name,folder/"meeting-session.json")
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _authenticate(page,visible):
    page.goto(HOME,wait_until="domcontentloaded",timeout=26000)
    if visible:
        page.bring_to_front()
    start=time.monotonic()
    clicked=False
    while time.monotonic()-start < (900 if visible else 16):
        if page.is_closed():
            raise InputError("登录窗口已关闭，请重新核对。")
        page.wait_for_timeout(400)
        if signed_in(page):
            page.wait_for_timeout(750)
            if signed_in(page):
                break
        if trusted(page.url):
            btn=page.get_by_text(re.compile(r"^\s*jAccount\s*登录\s*$",re.I))
            if btn.count()==1 and btn.first.is_visible() and not clicked:
                clicked=True
                btn.first.click()
        if not visible and "jaccount.sjtu.edu.cn"==urlsplit(page.url).hostname and time.monotonic()-start>4:
            break
    if not signed_in(page):
        raise InputError("交大登录未完成或已失效，请点「登录交大」重新认证。")


@contextmanager
def session(visible=False):
    if webkit.enabled():
        try:
            with webkit.context("sjtu",visible) as ctx:
                page=ctx.new_page()
                _authenticate(page,visible)
                yield page
        except webkit.Error as exc:
            raise InputError("无法完成交大网页操作，请核对登录状态和网络。") from exc
        return
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise InputError("预约浏览器缺失，请在设置中运行本机自检。")
    folder=root()/"firefox"
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    with sync_playwright() as pw:
        try:
            ctx=pw.firefox.launch_persistent_context(str(folder),headless=not visible,
                accept_downloads=False, locale="zh-CN",timezone_id="Asia/Shanghai",
                viewport={"width":1280,"height":850},timeout=18000,firefox_user_prefs={
                    "signon.rememberSignons":False,"browser.formfill.enable":False,
                    "browser.sessionstore.privacy_level":2})
        except Error as exc:
            raise InputError("专用浏览器未能启动。请关闭上一次登录窗口，或检查 Playwright Firefox。") from exc
        try:
            _restore(ctx,folder)
            page=ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(6500)
            _authenticate(page,visible)
            _remember(ctx,folder)
            yield page
            if not page.is_closed() and signed_in(page):
                _remember(ctx,folder)
        except Error as exc:
            raise InputError("无法完成交大网页操作，请核对登录状态和网络。") from exc
        finally:
            try:
                ctx.close()
            except Error:
                pass


def login():
    with session(visible=True):
        return dict(message="已登录交大云视频系统。请核对本月会议。")


def compact(text):
    return re.sub(r"\s+","",clean(text))


def duration_minutes(value):
    s=compact(value).lower()
    m=re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:小时|h)(?:(\d+)(?:分钟|分|min))?",s)
    if m:
        return int(float(m[1])*60)+int(m[2] or 0)
    m=re.fullmatch(r"(\d+)(?:分钟|分|min)",s)
    if m:
        return int(m[1])
    m=re.fullmatch(r"(\d{1,2}):([0-5]\d)(?::00)?",s)
    if m:
        return int(m[1])*60+int(m[2])
    raise InputError("会议时长无法识别")


def read_time(value):
    from datetime import date
    text=clean(value).replace('：',':')
    hit=re.match(r"^(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?\s*(?:周[一二三四五六日])?\s*([01]?\d|2[0-3]):([0-5]\d)(?::00)?(?!\d)",text)
    if not hit:
        raise InputError("会议列表日期格式变化")
    y,m,d,h,t=map(int,hit.groups())
    return date(y,m,d),h*60+t


def date_code(day):
    return day.strftime("%y%m%d")


def matches_date_code(text,day):
    codes=re.findall(r"(?:^|[\s,，；;])(?:入会|会议|参会)?密码\s*[:：]\s*([0-9]{6})(?![0-9])",text)
    return codes==[date_code(day)]


def number_from(text):
    """Only accept one isolated ID from the meeting information cell."""
    from .notice import meeting_id
    s=str(text or "").replace("－","-")
    nums=set()
    for line in s.splitlines():
        if re.search("密码|口令|电话|主持码|https?://",line) and not re.search("会议号|会议ID|会议号码",line,re.I):
            continue
        line=re.split(r"密码|口令|主持码|电话|https?://",line)[0]
        match=re.fullmatch(r"\s*(?:(?:#?\s*腾讯会议(?:号|ID)?|会议号码?|会议ID|会议编码|会议代码|会议编号|ID)\s*[:：]?\s*)?([0-9][0-9 -]{7,16}[0-9])\s*",line,re.I)
        if match:
            try:
                nums.add(meeting_id(match[1]))
            except InputError:
                pass
    if len(nums)>1:
        raise InputError("同一条记录有多个会议号")
    return next(iter(nums),"") 


def classify(slot,events):
    from .rooms import clock
    matches=[]
    conflict=False
    for event in events:
        state=compact(event['state'])
        if state in {"已取消","已删除","拒绝","未通过","已拒绝","已驳回","已撤销","审批不通过"}:
            continue
        day,start=read_time(event["when"])
        minutes=duration_minutes(event["duration"])
        if not 0<minutes<=1440:
            raise InputError("会议时长异常")
        start+=(day-slot.day).days*1440
        if start+minutes<=clock(slot.start) or start>=clock(slot.end):
            continue
        exact=(key(event["title"])==key(slot.purpose) and start==clock(slot.start)
               and start+minutes==clock(slot.end))
        if not exact:
            conflict=True
            continue
        if "腾讯" not in event.get("group",""):
            return "review","同名会议类型待核实",""
        matches.append((state,event))
    if len(matches)>1:
        return "review","多场同时间同主题会议",""
    if matches:
        state,event=matches[0]
        if state in {"待审核","审核中","审批中","待审批","申请中","待批准","待分配"}:
            return "pending","平台处理中",""
        if state not in {"批准","已批准","审核通过","通过","审批通过","已通过","已预约","待开始","未开始","已预订","已预定","预约成功"}:
            return "review","请核实会议状态",""
        n=number_from(event.get("number",""))
        if not n:
            return "pending","已有记录，会议号待核对",""
        return "ours","匹配日期、时段和主题",n
    if conflict:
        return "busy","同时段另有会议",""
    return "free","列表未见冲突",""


def within_range(start,end,slot):
    from .rooms import clock
    try:
        a,x=read_time(start)
        b,y=read_time(end)
    except (InputError,ValueError):
        return False
    return (a,x)<=(slot.day,clock(slot.start)) and (b,y)>=(slot.day,clock(slot.end))


def visible_one(loc,reason):
    items=[e for e in loc.all() if e.is_visible()]
    if len(items)!=1:
        raise InputError(reason)
    return items[0]


COLS={"when":("时间","开始时间","会议时间","预约时间","会议开始时间"),
      "duration":("时长","会议时长","持续时间"),"title":("会议主题","主题","会议名称"),
      "state":("状态","会议状态","审批状态"),"group":("会议室组","会议组","会议类型","会议室类型"),
      "number":("腾讯会议号","会议号","会议ID","会议信息","会议号码")}


def index_columns(headers):
    found={}
    for k,names in COLS.items():
        for name in names:
            match=[i for i,h in enumerate(headers) if compact(h)==name]
            if len(match)==1:
                found[k]=match[0]
                break
    if not {"when","duration","title","state","group"}.issubset(found):
        raise InputError("会议列表列名发生变化")
    return found


class Cloud:
    def __init__(self,page):
        self.page=page
        self.prepared=None
        self.date_verified=False

    def _guard(self):
        if not signed_in(self.page):
            raise InputError("请重新登录交大云视频系统")

    def _settle(self):
        p=self.page
        p.wait_for_timeout(550)
        p.locator(".el-loading-mask:visible,.ant-spin-spinning:visible").first.wait_for(state="hidden",timeout=10000)
        self._guard()

    def _nav(self,where):
        self._guard()
        p=self.page
        self.prepared=None
        def visible(t):
            return [x for x in p.get_by_text(t,exact=True).all() if x.is_visible()]
        nodes=visible(where)
        if not nodes:
            parent=visible("我的会议")
            if parent:
                parent[0].click()
                p.wait_for_timeout(500)
                nodes=visible(where)
        if not nodes and where=="新建会议":
            nodes=visible("增加会议")
        if not nodes:
            raise InputError("没有找到「"+where+"」入口")
        if where=="会议列表" and self.page.locator("input.el-range-input:visible").count()==2:
            self.page.locator(".el-table__header-wrapper:visible").first.wait_for(state="visible")
            return
        nodes[0].click()
        self._settle()

    def _range(self,s):
        p=self.page
        fields=p.locator(".el-date-editor--datetimerange:visible input.el-range-input:visible, .el-date-editor--daterange:visible input.el-range-input:visible")
        if fields.count()==0:
            if p.get_by_text(re.compile(r"^(待开始的会议|全部待开始会议|全部未开始会议)$")).count():
                return
            raise InputError("未能确认会议列表的日期范围")
        if fields.count()!=2:
            raise InputError("无法核对时间筛选条件")
        def values():
            return [clean(x.input_value()) for x in fields.all()]
        def covered():
            a,b=values()
            if a and b and ":" not in a+b:
                a+=" 00:00"
                b+=" 23:59"
            return within_range(a,b,s)
        if covered():
            return
        # Use the range picker's public editable controls. Do not trust a partial list.
        from datetime import timedelta
        start=(s.day-timedelta(days=1)).isoformat()
        end=(s.day+timedelta(days=1)).isoformat()
        fields.first.click()
        p.wait_for_timeout(300)
        picker=p.locator(".el-date-range-picker:visible")
        inner=picker.locator("input:visible")
        if inner.count()==4:
            for i,value in ((0,start),(2,end),(1,"00:00:00"),(3,"23:59:00")):
                box=inner.nth(i)
                if not box.is_editable():
                    raise InputError("时间筛选暂不可编辑")
                if i%2 and len(box.input_value())==5:
                    value=value[:5]
                box.fill(value)
                box.press("Tab")
        elif all(x.is_editable() for x in fields.all()):
            with_time=any(":" in v for v in values()) or bool(p.locator(".el-date-editor--datetimerange:visible").count())
            for x,value in zip(fields.all(),[start+(" 00:00:00" if with_time else ""),end+(" 23:59:00" if with_time else "")]):
                x.fill(value)
                x.press("Tab")
        else:
            raise InputError("无法选定待核对日期")
        confirm=picker.get_by_role("button",name="确定",exact=True)
        if confirm.count() and confirm.last.is_visible():
            confirm.last.click()
        self._settle()
        if not covered():
            raise InputError("列表筛选范围未覆盖所选会议")

    def _records(self,s):
        p=self.page
        self._range(s)
        p.locator(".el-table__header-wrapper:visible th").first.wait_for(state="visible")
        if any(clean(x.input_value()) for x in p.locator('input[placeholder*="搜索"]:visible').all()):
            raise InputError("列表仍有关键词过滤，请清空筛选")
        records=[]
        seen=set()
        for page_no in range(60):
            self._settle()
            table=visible_one(p.locator(".el-table:visible"),"无法唯一确认会议列表")
            headers=table.locator(".el-table__header-wrapper thead th").all_inner_texts()
            idx=index_columns(headers)
            lines=table.locator(".el-table__body-wrapper tbody > tr.el-table__row")
            total_label=p.locator(".el-pagination:visible .el-pagination__total")
            total=re.search(r"共\s*(\d+)\s*条",total_label.first.inner_text()) if total_label.count() else None
            if page_no==0:
                expect=int(total[1]) if total else None
                marker=p.locator(".el-pagination:visible .el-pager .active")
                if marker.count() and clean(marker.first.inner_text())!="1":
                    raise InputError("未从会议列表首页开始")
            if not lines.count():
                if page_no or expect not in (0,None) or not table.locator(".el-table__empty-text:visible").count():
                    raise InputError("会议列表尚未加载")
                empty=clean(table.locator(".el-table__empty-text:visible").first.inner_text())
                if empty not in ("暂无数据","暂无记录","无数据","没有数据","暂无会议","暂无会议记录"):
                    raise InputError("空列表状态异常")
                return []
            group=[]
            for line in lines.all():
                cells=line.locator(":scope > td")
                if cells.count()<=max(idx.values()):
                    raise InputError("会议列表内容不完整")
                obj={k:clean(cells.nth(i).inner_text()) for k,i in idx.items() if k!="number"}
                if "number" in idx and key(obj["title"])==key(s.purpose) and read_time(obj["when"])[0]==s.day:
                    cell=cells.nth(idx["number"]).inner_text()
                    obj["number"]=number_from(cell)
                    obj["dated"]=matches_date_code(cell,s.day)
                group.append(obj)
            marker=tuple((x["when"],x["title"],x["duration"]) for x in group)
            if marker in seen:
                raise InputError("会议列表分页未更新")
            seen.add(marker)
            records+=group
            nxt=p.locator(".el-pagination:visible .btn-next:visible")
            if not nxt.count() or nxt.first.is_disabled() or nxt.first.get_attribute("aria-disabled")=="true":
                if expect is None or len(records)!=expect:
                    raise InputError("未能验证会议列表总数")
                return records
            nxt.first.click()
        raise InputError("会议列表过长，请缩小筛选范围")

    def inspect(self,slot):
        self.prepared=None
        self._guard()
        p=self.page
        p.goto(HOME,wait_until="domcontentloaded",timeout=22000)
        p.get_by_text("我的会议",exact=True).first.wait_for(state="attached",timeout=12000)
        self._settle()
        self._nav("会议列表")
        self.date_verified=False
        events=self._records(slot)
        result=classify(slot,events)
        if result[0]=="ours":
            self.date_verified=any(e.get("number")==result[2] and e.get("dated") for e in events)
        return result

    def _field(self,*names):
        p=self.page
        label=re.compile(r"^\s*[*＊]?\s*(?:"+"|".join(map(re.escape,names))+r")\s*[:：]?\s*$")
        blocks=p.locator(".el-form-item:visible").filter(has=p.locator("label").filter(has_text=label))
        field=visible_one(blocks,"未识别「"+names[0]+"」控件")
        return visible_one(field.locator("input:visible,textarea:visible"),"无法唯一确认「"+names[0]+"」")

    def _fields(self):
        return dict(title=self._field("主题","会议主题","会议名称"),password=self._field("密码","会议密码"),day=self._field("日期","会议日期"),
                    start=self._field("时间","开始时间","会议时间"),duration=self._field("时长","会议时长"),
                    group=self._field("会议室组","会议组","会议类型"))

    def _set(self,field,text):
        if not field.is_editable():
            raise InputError("日期或时间不可编辑，已停止")
        field.fill(text)
        field.press("Tab")
        self.page.wait_for_timeout(300)
        ok=self.page.locator(".el-picker-panel:visible, .el-time-panel:visible").get_by_role("button",name="确定",exact=True)
        if ok.count()==1 and ok.first.is_visible():
            ok.first.click()

    def _verify(self,s):
        self._guard()
        f=self._fields()
        from .notice import parse_day
        if f["title"].input_value()!=s.purpose or parse_day(f["day"].input_value())!=s.day:
            raise InputError("会议主题或日期回读不一致")
        if f["start"].input_value() not in (s.start,s.start+":00") or duration_minutes(f["duration"].input_value())!=180:
            raise InputError("开始时间或三小时时长回读不一致")
        if f["password"].input_value()!=date_code(s.day):
            raise InputError("会议密码与开会日期不一致")
        if not re.fullmatch(r"腾讯会议[（(]50人[）)]",compact(f["group"].input_value())):
            raise InputError("未识别腾讯会议 50 人组，已停止")
        p=self.page
        if p.locator(".el-form-item__error:visible,.el-message--error:visible").count():
            raise InputError("表单校验未通过")
        participants=p.locator(".el-form-item:visible").filter(has=p.locator("label").filter(has_text=re.compile(r"参会[者人]|邀请人员")))
        cohost=self._field("联席主持","联席主持人")
        if cohost.input_value().strip() or participants.locator(".el-tag:visible").count() or any(
                clean(x.input_value()) for x in participants.locator("textarea:visible,input:visible").all()):
            raise InputError("检测到其他参会人或联席主持，已停止")
        if not participants.count() and p.locator("textarea:visible").count()!=1:
            raise InputError("未能确认表单的参会人设置")
        if re.search(r"不可预[约订定]|时间冲突|可用会议室不足|没有空闲|资源不足",p.locator("body").inner_text()):
            raise InputError("平台提示当前时段不可用")
        return visible_one(p.get_by_role("button",name="提交申请",exact=True),"未识别新建会议提交按钮")

    def prefill(self,s):
        self._nav("新建会议")
        f=self._fields()
        f["title"].fill(s.purpose)
        f["password"].fill(date_code(s.day))
        self._set(f["day"],s.day.isoformat())
        self._set(f["start"],s.start)
        f["duration"].click()
        self.page.wait_for_timeout(600)
        options=self.page.locator(".el-select-dropdown__item:visible").filter(
            has_text=re.compile(r"^\s*(3(?:\.0+)?\s*小时|180\s*分钟)\s*$"))
        visible_one(options,"没有唯一的三小时选项").click()
        self._settle()
        self._verify(s)
        self.page.wait_for_timeout(400)
        if not self._verify(s).is_enabled():
            raise InputError("当前时段无法提交申请")
        self.prepared=s
        return "已核对主题、日期密码、时段和 50 人腾讯会议，无受邀人。未提交。"

    def submit(self,s):
        if s!=self.prepared:
            raise InputError("尚未核对表单")
        self.prepared=None
        button=self._verify(s)
        button.click()
        button.wait_for(state="hidden",timeout=10000)
        self.page.wait_for_timeout(1100)
