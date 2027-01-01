"""Interactive login and day checks on the dedicated campus portal profile."""
from . import webkit
from contextlib import contextmanager
import json
import time
import tempfile
import os
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit, parse_qs
from .notice import InputError, clean, key
from datetime import timedelta, date

URL = "http://222.29.101.3/"
HOST = urlsplit(URL).hostname

def data_dir():
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
    else:
        base = Path.home() / ".local/share"
    return base / "CCNN" / "rooms"


def campus_url(url):
    try:
        u = urlsplit(url)
        return u.scheme in ("http","https") and u.netloc == HOST and "\\" not in url and all(ord(c) >= 32 for c in url)
    except ValueError:
        return False


def checked(href,base=URL):
    url=urljoin(base,href)
    if not campus_url(url):
        raise InputError("页面跳转与校内平台地址不符，已停止。")
    return url


def restore(context, directory):
    path = directory / "session.json"
    try:
        cookies=json.loads(path.read_text(encoding="utf-8"))
        cookies=[c for c in cookies if c.get("domain")==HOST and c.get("expires",-1)<0]
        if cookies:
            context.add_cookies(cookies)
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def remember(context,directory):
    # Retain only first-party session cookies in a private application directory.
    cookies=[c for c in context.cookies() if c.get("domain")==HOST and c.get("expires",-1)<0]
    path=directory / "session.json"
    fd,tmp=tempfile.mkstemp(dir=str(directory),prefix=".session-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(cookies,f)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


@contextmanager
def site(visible=False):
    if webkit.enabled():
        try:
            with webkit.context("room",visible) as ctx:
                page=ctx.new_page()
                response=page.goto(STATUS_URL,wait_until="load",timeout=16500)
                if visible and not authenticated(page) and not login_needed(page):
                    response=page.goto(URL,wait_until="load",timeout=14000)
                if not response.ok or not campus_url(page.url):
                    raise InputError("未到达指定的校内预约页，请检查校园网连接。")
                page.wait_for_timeout(400)
                yield page
        except webkit.Error as exc:
            raise InputError("校内页面暂不可用，请确认校园网或重新登录。") from exc
        return
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise InputError("预约组件缺失，请检查应用安装。")
    directory = data_dir() / 'firefox'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sync_playwright() as driver:
        try:
            context = driver.firefox.launch_persistent_context(str(directory),
                headless=not visible, locale="zh-CN", timezone_id="Asia/Shanghai",
                firefox_user_prefs={"network.proxy.type":0,"signon.rememberSignons":False,
                                       "browser.formfill.enable":False, "browser.sessionstore.privacy_level":2},
                accept_downloads=False, viewport={"width":1190,"height":780}, timeout=18000)
        except Error as exc:
            raise InputError("预约专用浏览器无法启动，请关闭旧窗口，或在设置中运行本机自检。") from exc
        try:
            restore(context,directory)
            context.route("**/*", lambda r: r.continue_() if campus_url(r.request.url) else r.abort())
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(6000)
            response = page.goto(STATUS_URL, wait_until="load",timeout=16500)
            if visible and not page.locator("#inputDatetoSearch").count() and not login_needed(page):
                response = page.goto(URL,wait_until="load",timeout=14000)
            if not response or not response.ok or not campus_url(page.url):
                raise InputError("未到达指定的校内预约页，请检查校园网连接。")
            page.wait_for_timeout(400)
            yield page
            if not page.is_closed() and campus_url(page.url) and authenticated(page):
                remember(context,directory)
        except Error as exc:
            raise InputError("校内页面暂不可用，请确认校园网或重新登录。") from exc
        finally:
            try: context.close()
            except Error: pass


def login_needed(page):
    return bool(page.locator('input[type=password]:visible').count())


def authenticated(page):
    return not login_needed(page) and bool(page.get_by_text("实验室教室使用情况", exact=True).count())


def open_portal():
    if webkit.enabled():
        Error=webkit.Error
    else:
        from playwright.sync_api import Error
    with site(visible=True) as page:
        page.bring_to_front()
        deadline=time.monotonic()+900
        try:
            while time.monotonic()<deadline and not page.is_closed():
                page.wait_for_timeout(600)
                if not campus_url(page.url):
                    raise InputError("登录地址已变化，操作已停止。")
                if authenticated(page):
                    page.wait_for_timeout(800)
                    if authenticated(page) and campus_url(page.url):
                        if not webkit.enabled():
                            remember(page.context,data_dir()/"firefox")
                        return {"message":"已登录。请核对计划中各日期的可用情况。"}
        except Error:
            pass
    return {"message":"登录窗口已关闭，请重新核对。"}



DEFAULT_ROOM = "1701"
DEFAULT_RESOURCE = "35"
ROOM_PATTERN = r"[0-9]{3,5}[A-Z]?(?:-[0-9A-Z]{1,3})?"
STATUS_URL = checked("?co=res&ac=status")


def room_number(value):
    if not isinstance(value,str) or not re.fullmatch(ROOM_PATTERN,value.strip().upper(),re.ASCII):
        raise InputError("请选择会议室号，例如 1701。")
    return value.strip().upper()


def week_url(resource):
    if not isinstance(resource,str) or not re.fullmatch(r"[1-9][0-9]{0,8}",resource):
        raise InputError("校内会议室编号无效，请刷新会议室列表。")
    return checked("?co=res&ac=view&resid="+resource)


WEEK_URL=week_url(DEFAULT_RESOURCE)


def resource_id(href):
    if not isinstance(href,str) or not href:
        return None
    try:
        u=urlsplit(checked(href))
        q=parse_qs(u.query,keep_blank_values=True)
        if u.path not in ("/","/index.php") or q.get("co")!=["res"] or q.get("ac")!=["view"]:
            return None
        rid,=q.get("resid",[])
        week_url(rid)
        return rid
    except (InputError, ValueError):
        return None


def room_catalog(links):
    # Match complete displayed room names, never a number from an arbitrary
    # URL, booking entry, capacity or date. Ambiguous mappings are not offered.
    candidates={}
    for text,href in links:
        rid=resource_id(href)
        if not rid:
            continue
        name=clean(text).upper()
        match=re.fullmatch(r"(?:王克桢楼|王克楨楼)?\s*(?:会议室\s*)?("+ROOM_PATTERN+
                           r")\s*(?:会议室|教室|室)?(?:\s*[（(]\s*[0-9]+\s*人\s*[)）])?",name)
        if match:
            candidates.setdefault(match.group(1),set()).add(rid)
    pairs={n:next(iter(ids)) for n,ids in candidates.items() if len(ids)==1}
    return {n:i for n,i in pairs.items() if sum(i in ids for ids in candidates.values())==1},set(candidates)


def directory_entries(page):
    if not campus_url(page.url) or not authenticated(page):
        raise InputError("请在「登录与资料」登录北大，再刷新会议室列表。")
    # The status page uses resource cards. Read only the displayed heading
    # and its resource identifier, never timetable text or an arbitrary URL.
    cards=page.locator(".res-box[resid]:visible")
    cards.first.wait_for(state="visible",timeout=5000)
    pairs=cards.evaluate_all(r"""boxes=>boxes.map(box=>[
        box.innerText.trim().split(/\n/)[0].trim(),box.getAttribute('resid')])""")
    return [(label,week_url(rid)) for label,rid in pairs
            if isinstance(rid,str) and re.fullmatch(r"[1-9][0-9]{0,8}",rid)]


def list_rooms():
    with site() as page:
        entries=directory_entries(page)
        catalog,_=room_catalog(entries)
        if not catalog:
            raise InputError("未识别到校内会议室列表。请检查校内日历入口。")
        classrooms={resource_id(href) for name,href in entries if "教室" in name}
        return {"rooms":sorted(catalog),"classrooms":sorted(n for n,rid in catalog.items() if rid in classrooms)}


def room_heading(text,number,suffix):
    pattern=r"(?<![0-9A-Z-])("+ROOM_PATTERN+r")\s*(?:会议室|教室|室)?\s*"+re.escape(suffix)
    return set(re.findall(pattern,clean(text).upper(),re.ASCII))=={room_number(number)}

RULE="不得在会议室、实验室内组织、开展违反国家法律法规以及违反党和国家意识形态规定的各类活动"
FIELDS={"contact":"inputUname","card":"inputCardID","phone":"inputPhone","email":"inputEmail","detail":"inputDetail"}
MONTHS="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
WEEKNAMES="Mon Tue Wed Thu Fri Sat Sun".split()


def connect():
    with site() as page:
        if not authenticated(page):
            return {"message":"需要登录，请点击「登录」完成验证码。"}
        return {"message":"已连接北大心理学系预约平台，登录有效。"}


def contact_fields(data):
    fields={k:str(data.get(k) or '').strip() for k in FIELDS}
    if not fields["contact"] or len(fields["contact"])>40:
        raise InputError("请填写预约联系人。")
    if not re.fullmatch(r'[0-9]{6,18}',fields["card"]):
        raise InputError("请检查校园卡号。")
    if not re.fullmatch(r'[0-9()+ -]{7,22}',fields["phone"]):
        raise InputError("请检查联系电话。")
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',fields["email"]):
        raise InputError("请检查电子邮件地址。")
    if len(fields["detail"])>250 or any(any(ord(ch)<32 for ch in value) for value in fields.values()):
        raise InputError("请检查预约信息的长度和换行。")
    return fields


def week_labels(day):
    monday=day-timedelta(days=day.weekday())
    days=[monday+timedelta(days=i) for i in range(7)]
    def date_str(d):
        return f"{d.year} {MONTHS[d.month-1]} {d.day}"
    return (date_str(days[0])+" ~ "+date_str(days[-1]),
            [f"{MONTHS[d.month-1]} {d.day}, {WEEKNAMES[i]}" for i,d in enumerate(days)])


def classify(slot,events):
    from .rooms import clock
    for event in events:
        times=re.fullmatch(r"(\d{1,2}:\d{2})\s*[-–~至]\s*(\d{1,2}:\d{2})",event["time"])
        if not times:
            return "review","时段无法识别"
        a,b=map(lambda x: x.zfill(5),times.groups())
        if clock(a)>=clock(b):
            return "review","日历时段异常"
        if b<=slot.start or a>=slot.end:
            continue
        same=key(slot.purpose)==key(event["title"])
        hours=a+"–"+b
        if same and a==slot.start and b==slot.end:
            if event.get("pending"):
                return "pending",hours+" 同主题待审核"
            return "ours",hours+" 同主题记录"
        if same:
            return "busy",hours+" 同主题时段重叠"
        return "busy",hours+" 已被占用"
    return "free","日历未见冲突"


class Portal:
    """Resolve the room by its displayed name and date, never by pixels alone."""
    def __init__(self,page,fields=None):
        self.page=page
        self.contact=fields
        self.prepared=None
        self.horizon=None
        self.events=[]
        self.catalog=None
        self.current_room=None
        self.current_resource=None

    def _target(self,number):
        number=room_number(number)
        if self.catalog is None:
            self.catalog,_=room_catalog(directory_entries(self.page))
        rid=self.catalog.get(number)
        if not rid:
            raise InputError(f"校内列表中无法唯一确认 {number}，请刷新列表并重新选择。")
        if number!=self.current_room:
            self.horizon=None
            self.current_room=number
        self.current_resource=rid
        return week_url(rid)

    def _calendar(self,slot):
        p=self.page
        self.prepared=None
        target=self._target(slot.room)
        response=p.goto(target,wait_until="load",timeout=14000)
        if not authenticated(p):
            raise InputError("登录已过期，请重新登录。")
        if not response or not response.ok or resource_id(p.url)!=resource_id(target):
            raise InputError("日历地址有变化，已停止。")
        if not room_heading(p.locator("body").inner_text(),slot.room,"使用情况"):
            raise InputError(f"日历与所选会议室 {slot.room} 不一致，已停止。")
        title,headers=week_labels(slot.day)
        p.locator("#inputDatetoSearch").fill(slot.day.isoformat())
        p.locator("#btnSearch").click()
        limit=time.monotonic()+6
        valid=False
        while time.monotonic()<limit:
            p.wait_for_timeout(200)
            t=clean(p.locator("#calendar").inner_text())
            hs=[clean(h) for h in p.locator("#cal-header .weekday-box").all_inner_texts()]
            if title in t and hs==headers and p.locator("#cal-body .cal-day-box").count()==7:
                valid=True
                break
        if not valid:
            raise InputError("未能核对周历日期，已停止。")
        p.wait_for_timeout(550)
        actual=[clean(x) for x in p.locator("#cal-body .time-box").all_inner_texts()]
        if actual!=[str(h)+":00" for h in range(8,22)]:
            raise InputError("日历时间轴有变化，已停止。")
        if (resource_id(p.url)!=resource_id(target) or
                not room_heading(p.locator("body").inner_text(),slot.room,"使用情况") or
                title not in clean(p.locator("#calendar").inner_text())):
            raise InputError("周历正在切换，请重试。")
        col=p.locator("#cal-body .cal-day-box").nth(slot.day.weekday())
        events=[]
        for node in col.locator(".event-box").all():
            if node.locator('.event-title').count()!=1 or node.locator('.event-body').count()!=1:
                raise InputError("日历中的预约记录无法识别。")
            events.append(dict(time=clean(node.locator(".event-title").inner_text()),
                               title=clean(node.locator(".event-body").inner_text()),
                               pending="未审核" in node.inner_text()))
        self.events=events
        return col

    def inspect(self,slot):
        from .rooms import beijing,clock
        col=self._calendar(slot)
        p=self.page
        result=classify(slot,self.events)
        if result[0]!="free":
            return result
        if self.horizon and slot.day>self.horizon:
            return "unavailable","超出当前开放日期"
        if slot.day>beijing().date()+timedelta(days=29):
            return "unavailable","距今超过 29 天，稍后补订"
        box=col.bounding_box()
        if not box or box["height"]<140:
            return "review","无法识别周历网格"
        fraction=(clock(slot.start)-8*60+9)/(14*60)
        col.click(position={"x":int(box["width"]*0.4),"y":int(box["height"]*fraction)})
        try:
            p.locator("#inputTitle:visible").wait_for(timeout=3200)
        except Exception:
            return "review","未能打开新预约表单"
        modal=p.locator(".modal:visible")
        if modal.count()!=1 or not room_heading(modal.inner_text(),slot.room,"预约申请"):
            return "review","弹窗与新预约不符"
        options=p.locator('#inputDate option').evaluate_all("opts=>opts.map(o=>o.value)")
        if not options or slot.day.isoformat() not in options:
            return "unavailable","不在平台开放日期中"
        self.horizon=max(date.fromisoformat(d) for d in options)
        if p.locator("#inputDate").input_value()!=slot.day.isoformat():
            return "review","弹窗日期不一致"
        for key,val in [("inputStart",slot.start),("inputEnd",slot.end)]:
            sel=p.locator("#"+key)
            if val not in sel.locator("option").evaluate_all("opts=>opts.filter(o=>!o.disabled).map(o=>o.value)"):
                return "unavailable","平台不支持该时段"
            sel.select_option(value=val)
        if not self._correct(slot):
            return "review","平台日期、时段或须知有变化"
        self.prepared=slot
        return "free","已核对日历和表单"

    def _correct(self, slot, agreed=False):
        p=self.page
        modal=p.locator(".modal:visible")
        if modal.count()!=1 or not campus_url(p.url) or not authenticated(p):
            return False
        t=clean(modal.inner_text())
        return (room_heading(t,slot.room,"预约申请") and RULE in t and
                self.current_room==slot.room and self.current_resource is not None and
                resource_id(p.url)==self.current_resource and
                p.locator("#inputDate").input_value()==slot.day.isoformat() and
                p.locator("#inputStart").input_value()==slot.start and
                p.locator("#inputEnd").input_value()==slot.end and
                p.locator("#inputUsername").input_value().strip()!="" and
                p.locator("#ckb_agree").is_checked()==agreed)

    def prefill(self,slot):
        if self.prepared!=slot or not self._correct(slot):
            raise InputError("当前不是刚刚核对过的新预约。")
        fields=contact_fields(self.contact or {})
        values={"inputTitle":slot.purpose, **{FIELDS[k]:v for k,v in fields.items()}}
        # Wait for the modal to finish animating before the first text input.
        self.page.locator("#inputTitle").click(trial=True)
        for field,value in values.items():
            self.page.locator("#"+field).fill(value)
        self.page.locator("#inputDetail").blur()
        self._verify(slot,values)
        self.page.wait_for_timeout(350)
        self._verify(slot,values)
        return "主题、说明、日期、起止时间及四项联系信息均已回读。未勾选同意，未保存。"

    def _verify(self,slot,values,agreed=False):
        if not self._correct(slot,agreed):
            raise InputError("填写后会议室、日期、时段或须知发生变化，未保存。")
        labels={"inputTitle":"主题", "inputUname":"联系人", "inputCardID":"校园卡号",
                "inputPhone":"联系电话","inputEmail":"电子邮件","inputDetail":"说明"}
        problems=[]
        for field,text in values.items():
            element=self.page.locator('#'+field)
            if element.input_value()!=text:
                length=element.get_attribute('maxlength')
                why=("网页限 "+length+" 个字符") if length and length.isdigit() and len(text)>int(length) else "与输入不一致"
            else:
                flags=element.evaluate("""el => {
                  const v=el.validity;
                  return ['typeMismatch','patternMismatch','valueMissing','badInput','tooLong',
                          'tooShort','rangeOverflow','rangeUnderflow','stepMismatch','customError']
                          .filter(k=>v[k])
                }""")
                if not flags and element.evaluate("el=>el.validity.valid"):
                    continue
                why={"patternMismatch":"格式不符","typeMismatch":"类型不符","badInput":"格式有误",
                     "customError":"未通过平台校验","tooLong":"过长","tooShort":"过短",
                     "valueMissing":"为空"}.get(flags[0] if flags else "", "未通过校验")
            problems.append(labels[field]+why)
        if problems:
            raise InputError("、".join(problems)+"，未保存。")
        if self.page.locator("#smtBtn").is_enabled()!=agreed:
            raise InputError("保存按钮状态异常，已停止。")

    def submit(self,slot):
        if not self.contact or self.contact.get("agreement")!=RULE or self.contact.get("confirmed") is not True:
            raise InputError("尚未确认预约须知。")
        if slot!=self.prepared:
            raise InputError("请重新核对所选时段。")
        values={"inputTitle":slot.purpose, **{FIELDS[k]:v for k,v in contact_fields(self.contact).items()}}
        self.prepared=None
        self._verify(slot,values)
        p=self.page
        p.locator("#ckb_agree").check()
        self._verify(slot,values,agreed=True)
        p.locator("#smtBtn").click()
        p.locator('#inputTitle:visible').wait_for(state="hidden",timeout=8500)
        p.wait_for_timeout(750)
