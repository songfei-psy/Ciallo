"""PKU Tencent Education and PKU resource reservation. Separate from rooms and SJTU."""
from . import webkit
from contextlib import contextmanager
from urllib.parse import urlsplit
import re
import os
import json
import tempfile
import time
from .notice import InputError, key, meeting_id
from .portal import data_dir

HOME="https://meeting.tencent.com/"
PORTAL="https://portal.pku.edu.cn/"
LABEL="腾讯会议预约申请"


def root():
    return data_dir().parent/"video-pku"


def trusted(page,school=True):
    u=urlsplit(page.url)
    domain=u.netloc
    return u.scheme=="https" and (domain.endswith(".pku.edu.cn") if school else domain=="meeting.tencent.com")


def allowed_cookie(c):
    return (isinstance(c,dict) and c.get("domain","").lstrip(".") in SCHOOL_HOSTS|{"meeting.tencent.com"}
            and c.get("expires")==-1 and c.get("secure") is True)


def keep_session(ctx,folder):
    # The service sessions are local to this Firefox profile. Never copy an identity provider's cookies.
    secure=[dict(c,secure=True) for c in ctx.cookies() if c.get("domain") in SCHOOL_HOSTS|{"meeting.tencent.com"}]
    data=[c for c in secure if allowed_cookie(c)]
    fd,name=tempfile.mkstemp(dir=folder,prefix=".video-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(data,f)
        os.replace(name,folder/"video-session.json")
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def browser(*,interactive_login=False):
    if webkit.enabled():
        try:
            with webkit.context("pku",interactive_login) as ctx:
                yield ctx
        except webkit.Error as exc:
            raise InputError("北大视频页面无法读取，请检查登录状态和网络。") from exc
        return
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise InputError("预约浏览器缺失，请在设置中运行本机自检。")
    folder=root()/"firefox"
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    with sync_playwright() as pw:
        try:
            ctx=pw.firefox.launch_persistent_context(str(folder),headless=not interactive_login,
                accept_downloads=False,locale="zh-CN",timezone_id="Asia/Shanghai",
                viewport={"width":1280,"height":850},timeout=20000,firefox_user_prefs={
                    "signon.rememberSignons":False,"browser.formfill.enable":False,
                    "browser.sessionstore.privacy_level":2})
        except Error as exc:
            raise InputError("另一个窗口可能正在核对北大视频。请等它完成后重试，或检查专用 Firefox。") from exc
        try:
            try:
                saved=json.loads((folder/"video-session.json").read_text(encoding="utf-8"))
                scoped=[c for c in saved if allowed_cookie(c)]
                if scoped:
                    ctx.add_cookies(scoped)
            except (ValueError,TypeError,AttributeError,Error,OSError):
                pass
            ctx.set_default_timeout(6500)
            yield ctx
        except Error as exc:
            raise InputError("北大视频页面无法读取，请检查登录状态和网络。") from exc
        finally:
            try:
                ctx.close()
            except Error:
                pass


def contact(data):
    data=data if isinstance(data,dict) else {}
    email,reason=data.get("email"),data.get("reason")
    if not isinstance(email,str) or len(email)>100 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",email):
        raise InputError("请在「登录与资料」填写北大视频申请的回执邮箱。")
    if not isinstance(reason,str) or not 10<=len(reason.strip())<=300 or any(ord(c)<32 for c in reason):
        raise InputError("北大申请理由请填写 10 至 300 字，说明用途及预计人数。")
    return email,reason.strip()


def resource_result(text,number):
    """Only a positive lock result associated with the requested meeting is final."""
    text=key(text)
    if not number or not re.search(r"(?<!\d)"+re.escape(number)+r"(?!\d)",text.replace("-","")):
        return "review","未能对应申请与会议号，请核对北大门户。",""
    if re.search("失败|驳回|拒绝|未通过|资源不足|未锁定|已取消|已撤销|已释放|已退回|未成功|未预约成功|未锁定成功",text):
        return "rejected","北大资源申请未通过或已撤销，需人工核对。",number
    if re.search("预约成功|预定成功|预订成功|资源已锁定|锁定成功|已成功锁定|资源锁定成功",text):
        return "ours","已核实北大教育版会议和资源锁定结果。",number
    return "submitted","已找到北大申请，等待明确的资源锁定结果。",number


def exact(scope,title):
    return scope.get_by_text(title,exact=True)


def visible(nodes):
    return [x for x in nodes.all() if x.is_visible()]


def single(nodes,hint):
    found=visible(nodes)
    if len(found)!=1:
        raise InputError(hint)
    return found[0]


def until(ctx,condition,hint,seconds=25):
    end=time.monotonic()+seconds
    while ctx.pages and time.monotonic()<end:
        try:
            result=condition()
            if result:
                return result
        except InputError:
            raise
        except Exception:
            pass  # a redirect or a detached document
        ctx.pages[-1].wait_for_timeout(350)
    raise InputError(hint() if callable(hint) else hint)


@contextmanager
def check_step(label):
    """Keep portal errors actionable without exposing page contents or private URLs."""
    try:
        yield
    except InputError:
        raise
    except Exception as exc:
        reason="超时" if type(exc).__name__=="TimeoutError" else "未完成"
        raise InputError(label+reason+"，请检查网络并重新核对。") from exc


def visit(page,url):
    with check_step("打开"+("腾讯会议页面" if urlsplit(url).hostname=="meeting.tencent.com" else "北大页面")):
        page.goto(url,wait_until="domcontentloaded",timeout=45000)


def read(page):
    return page.locator("body").inner_text(timeout=3500)


SCHOOL_HOSTS={"portal.pku.edu.cn","portal.w.pku.edu.cn","process.pku.edu.cn","process-443.w.pku.edu.cn"}
FORM_HOSTS={"process.pku.edu.cn","process-443.w.pku.edu.cn"}


def school(page,forms=False):
    u=urlsplit(page.url)
    return u.scheme=="https" and u.netloc in (FORM_HOSTS if forms else SCHOOL_HOSTS)


def portal_ready(page):
    return school(page) and bool(visible(exact(page,"办事大厅")))


def error_login():
    return "请重新登录北大视频，确认腾讯会议为北京大学教育版并登录北大信息门户。"


INFO=HOME+"user-center/personal-information"
LIST=HOME+"user-center/user-meeting-list"
SCHEDULE=LIST+"/schedule?t=schedule"
HISTORY="/v2/matter/pku_index"
HALL="/v2/site/index"


def edu(page):
    if not trusted(page,False) or urlsplit(page.url).path!="/user-center/personal-information":
        return False
    return bool(re.search(r"账[号户]类型[:]?北京大学",key(read(page))) and visible(exact(page,"北京大学")))


def open_hall(ctx,home):
    if not portal_ready(home):
        raise InputError(error_login())
    links=visible(home.get_by_role("link",name="办事大厅",exact=True))
    if not links:
        raise InputError(error_login())
    links[0].click()
    def loaded():
        for p in ctx.pages:
            if school(p,True) and urlsplit(p.url).path==HALL and visible(exact(p,"已办事项")):
                return p
    return until(ctx,loaded,"请重新登录北大门户，核对办事大厅是否可用。",50)


def school_form(ctx,hall):
    if not school(hall,True):
        raise InputError(error_login())
    target=ctx.new_page()
    visit(target,"https://"+urlsplit(hall.url).netloc+HALL)
    links=until(ctx,lambda:school(target,True) and visible(exact(target,LABEL)),"办事大厅未找到腾讯会议预约申请。")
    if len(links)!=1:
        raise InputError("北大申请入口不唯一，请核对。")
    before=list(ctx.pages)
    links[0].click()
    def candidates():
        return [p for p in ctx.pages if (p==target or p not in before) and school(p,True)]
    def ready():
        for p in reversed(candidates()):
            if LABEL in key(read(p)):
                if urlsplit(p.url).path=="/v2/matter/detail" and visible(exact(p,"立即申请")):
                    return p
                if urlsplit(p.url).path=="/v2/matter/start":
                    return p
    page=until(ctx,ready,"北大未显示腾讯会议申请详情。",40)
    if urlsplit(page.url).path=="/v2/matter/detail":
        single(exact(page,"立即申请"),"请核对北大申请表入口。").click()
    continued=set()
    def form_page():
        for p in reversed(candidates()):
            path=urlsplit(p.url).path
            if path not in ("/v2/matter/start","/v2/matter/detail"):
                continue
            content=key(read(p))
            if LABEL not in content:
                continue
            # On some loads, the informational notice appears before the fields mount.
            tips=visible(exact(p,"继续填写"))
            if tips:
                resume="已记录您在上次填写过内容" in content and "重新开始还是继续填写" in content
                kind="resume" if resume else "notice"
                if not can_continue(content,len(tips)):
                    raise InputError("北大门户有待确认的提示，请本人查看。")
                if kind not in continued:
                    continued.add(kind)
                    tips[0].click()
                return None
            if path=="/v2/matter/start" and "申请理由" in content and "会议最大人数" in content:
                return p
    hint="北大申请表未加载完成，请检查门户后重试。未提交申请。"
    page=until(ctx,form_page,hint,45)
    page.wait_for_timeout(600)
    return until(ctx,form_page,hint,6)


def can_continue(content,count):
    if count!=1 or LABEL not in content or re.search("我同意|我已阅读|接受条款|确认承诺",content):
        return False
    if "已记录您在上次填写过内容" in content and "重新开始还是继续填写" in content:
        return True  # Re-open only. Never discard or reset a previously filled form.
    return ("使用腾讯会议教育版创建会议" in content and
            not re.search("继续填写上次|上次未完成|已有草稿|恢复草稿",content))


def login():
    with browser(interactive_login=True) as ctx:
        school_home=ctx.pages[0] if ctx.pages else ctx.new_page()
        visit(school_home,PORTAL)
        school_home.bring_to_front()
        until(ctx,lambda:portal_ready(school_home),"北大信息门户登录未完成。",800)
        hall=open_hall(ctx,school_home)
        tc=ctx.new_page()
        tc.bring_to_front()
        visit(tc,INFO)
        tc.wait_for_timeout(1600)
        if trusted(tc,False) and not edu(tc) and urlsplit(tc.url).path=="/" and visible(exact(tc,"登录")):
            visit(tc,HOME+"login.html")
        def signed():
            for p in reversed(ctx.pages):
                if not trusted(p,False):
                    continue
                if edu(p):
                    return True
                if urlsplit(p.url).path in ("","/","/user-center/") and visible(p.locator('img[alt="avatar"]')):
                    visit(p,INFO)
                if urlsplit(p.url).path=="/user-center/personal-information":
                    if re.search(r"账[户号]类型.{1,5}(版|公司)",key(read(p))) and "北京大学" not in read(p):
                        raise InputError("当前账号未显示北京大学。请在专用网页用 SSO 企业域名 pku 登录。")
            return False
        until(ctx,signed,"请重新登录腾讯会议网页，点击头像进入个人资料并确认账号为北京大学。",900)
        if not school(hall,True):
            raise InputError(error_login())
        if not webkit.enabled():
            keep_session(ctx,root()/"firefox")
        return dict(message="已登录北大视频及信息门户，可只读核对本月。")


def parse_list(rows,empty=False):
    """Reject ambiguous date, mixed pagination or an unrecognized list, never infer availability."""
    from datetime import datetime
    from .sjtu import number_from
    events=[]
    if not rows and not empty:
        raise InputError("未能确认腾讯会议列表是否完整。")
    for cells in rows:
        if len(cells)<3:
            raise InputError("腾讯会议列表缺少日期、主题或会议号。")
        when,subject,number=cells[:3]
        day=re.search(r"(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})",when)
        times=re.findall(r"(?<!\d)([0-2]?\d:[0-5]\d)(?!\d)",when)
        mid=number_from(number)
        if not day or not times or len(times)>2 or not mid or not subject.strip():
            raise InputError("存在无法核实的腾讯会议，已暂停补订。")
        date=datetime(*map(int,day.groups())).date()
        events.append((date,times[0].zfill(5),times[1].zfill(5) if len(times)==2 else "",subject.strip(),mid))
    return events


def classify(slot,events):
    same=[]
    for d,begin,end,title,mid in events:
        if d!=slot.day:
            continue
        if not end or end<=begin:
            return "review","已有会议的结束时间不明确，请进入腾讯会议核对。",""
        if begin>=slot.end or end<=slot.start:
            continue
        if (begin,end,key(title))!=(slot.start,slot.end,key(slot.purpose)):
            return "busy","北大腾讯会议有同一时段的其他会议。",""
        same.append(mid)
    if len(same)>1:
        return "review","匹配到多场北大会议，需人工确认。",""
    if not same:
        return "free","北大教育版未见冲突，可创建单次会议并申请资源，优先选 50 人。",""
    return "resource","已建会，只需申请北大资源。",same[0]


def time_in_detail(text,d,start,mid):
    """Use only an explicit same-day interval or an explicit duration in this exact meeting."""
    if not re.search(r"(?<!\d)"+mid+r"(?!\d)",re.sub(r"[ -]","",text)):
        return ""
    dates={tuple(map(int,row)) for row in re.findall(r"(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})",text)}
    if dates!={(d.year,d.month,d.day)}:
        return ""
    if "会议详情" in text and ("开始时间" in text or "结束时间" in text):
        if "中国标准时间" not in text and "北京时间" not in text:
            return ""
        stamp=r"\s*[:：]?\s*20\d{2}[./年-]\d{1,2}[./月-]\d{1,2}日?\s*([0-2]?\d:[0-5]\d)(?!\d)"
        starts=re.findall("开始时间"+stamp,text)
        ends=re.findall("结束时间"+stamp,text)
        if len(starts)==1 and len(ends)==1 and starts[0].zfill(5)==start:
            end=ends[0].zfill(5)
            return end if start<end<"24:00" else ""
        return ""
    hits=re.findall(r"(?<!\d)(\d{1,2}:[0-5]\d)(?::00)?\s*(?:至|到|[-—–~～])\s*(\d{1,2}:[0-5]\d)(?!\d)",text)
    if len(hits)==1 and hits[0][0].zfill(5)==start:
        return hits[0][1].zfill(5)
    return ""


def subject_detail(page,event):
    # The Tencent list uses a button without an href. Keep the original list intact.
    day,start,_,subject,mid=event
    ctx=page.context
    detail=ctx.new_page()
    opened=set(ctx.pages)
    try:
        visit(detail,LIST)
        def title_button():
            if not trusted(detail,False) or urlsplit(detail.url).path!=urlsplit(LIST).path:
                return None
            matches=[]
            for tr in visible(detail.locator("tbody tr")):
                cells=visible(tr.locator("td"))
                if len(cells)<3:
                    continue
                facts=[x.inner_text().strip() for x in cells[:3]]
                if key(facts[1])!=key(subject) or parse_list([facts])!=[event]:
                    continue
                matches.extend(btn for btn in visible(cells[1].locator(".meeting-subject-btn"))
                               if key(btn.inner_text())==key(subject))
            if len(matches)==1:
                return matches[0]
        button=until(ctx,title_button,"未找到唯一的北大腾讯会议标题，已停止。",12)
        button.click()
        def interval():
            for item in reversed(ctx.pages):
                if item!=detail and item in opened:
                    continue
                if not trusted(item,False) or not urlsplit(item.url).path.startswith("/user-center/"):
                    continue
                text=read(item)
                if "会议详情" in text and key(subject) in key(text):
                    end=time_in_detail(text,day,start,mid)
                    if end:
                        return end
        return until(ctx,interval,"腾讯会议详情未核实同一会议号和北京时间，请检查。",15)
    finally:
        for item in list(ctx.pages):
            if item==detail or (item not in opened and trusted(item,False)):
                item.close()


def open_details(page,cell,event):
    """Do not click a generic row operation. Only follow a meeting detail link."""
    from urllib.parse import urljoin
    d,start,end,title,mid=event
    if end:
        return event
    if visible(cell.locator(".meeting-subject-btn")):
        return d,start,subject_detail(page,event),title,mid
    for link in visible(cell.locator("a[href]")):
        href=urljoin(page.url,link.get_attribute("href") or "")
        parsed=urlsplit(href)
        if parsed.scheme!="https" or parsed.netloc!="meeting.tencent.com" or not parsed.path.startswith("/user-center/") or "detail" not in parsed.path:
            continue
        other=page.context.new_page()
        try:
            visit(other,href)
            end=until(page.context,lambda:trusted(other,False) and time_in_detail(read(other),d,start,mid),
                      "请打开北大会议详情确认时段，已暂停补订。",12)
        finally:
            other.close()
        break
    return d,start,end,title,mid


def list_page(page):
    visit(page,LIST)
    ctx=page.context
    def loaded():
        if not trusted(page,False) or "即将召开的会议" not in read(page):
            return False
        if "目前暂无会议安排" in read(page):
            return "empty"
        if visible(page.locator("tbody tr td")):
            return "table"
    mode=until(ctx,loaded,"北大会议列表无法核对，请重新登录或检查页面。")
    body=read(page)
    if "预定开始时间" not in body or "会议号" not in body or "会议主题" not in body:
        raise InputError("腾讯会议列表表头变化，请核实。")
    if mode=="empty":
        page.wait_for_timeout(650)
        if "目前暂无会议安排" in read(page):
            return []
    rows=[]
    sources=[]
    for tr in visible(page.locator("tbody tr")):
        cells=[c.inner_text().strip() for c in visible(tr.locator("td"))]
        if cells:
            rows.append(cells)
            sources.append(tr)
    if visible(page.locator('[title="下一页"]:not(.disabled):not([aria-disabled="true"]),button[aria-label="下一页"]:enabled')) or len(rows)>=10:
        raise InputError("腾讯会议列表可能有多页，无法完整核对，不会补订。")
    return [open_details(page,tr,e) for tr,e in zip(sources,parse_list(rows))]


def field_at(page,name,selector="input:visible"):
    label=single(exact(page,name),"无法定位"+name+"。")
    column=label.locator("xpath=ancestor::tr[1]")
    return single(column.locator(selector),"请检查"+name+"输入框。")


def put(field,value):
    if field.input_value()!=value:
        field.fill(value)
        field.press("Tab")
    if field.input_value()!=value:
        raise InputError("网页未保留填写值，请核对表单。")


def school_fields(page):
    if not school(page,True) or urlsplit(page.url).path!="/v2/matter/start" or LABEL not in read(page):
        raise InputError("北大表单来源与申请名称不符。")
    return (field_at(page,"邮箱"),field_at(page,"腾讯会议号"),field_at(page,"会议最大人数"),
            field_at(page,"申请理由","textarea:visible"))


CAPACITY=50
CAPTION=re.compile(r"^\s*([1-9１-９][0-9０-９]{0,3})\s*人\s*$")
MENU_ITEMS='[role="option"]:visible, .el-select-dropdown__item:visible, .ivu-select-item:visible, .ant-select-item-option:visible, .layui-form-select.layui-form-selected dd:visible'


def capacity(value):
    match=CAPTION.fullmatch(value or "")
    return int(match[1]) if match else None


def capacity_options(page):
    # The menu can be appended to the body instead of the field's table row.
    options=visible(page.locator(MENU_ITEMS))
    if not options:
        options=visible(page.get_by_text(CAPTION))
    result=[]
    for option in options:
        count=capacity(option.inner_text(timeout=900))
        if count is not None:
            result.append((count,option))
    return result


def capacity_order(n):
    # Prefer 50, then the smallest upgrade. If all available rooms are smaller, take the largest.
    return (0,n) if n>=CAPACITY else (1,-n)


def selectable(item):
    return (item.get_attribute("aria-disabled")!="true" and item.get_attribute("disabled") is None
            and "disabled" not in (item.get_attribute("class") or "").lower() and item.is_enabled())


def choose_capacity(page,field):
    def check_form():
        if not school(page,True) or urlsplit(page.url).path!="/v2/matter/start":
            raise InputError("请在北大资源申请表核对会议最大人数。")

    check_form()
    field.click()
    attempted=set()
    last=[]

    def match():
        nonlocal settle
        check_form()
        choices=capacity_options(page)
        if not choices:
            return None
        last[:]=[n for n,item in choices]
        enabled=[(n,item) for n,item in choices if n not in attempted and last.count(n)==1 and selectable(item)]
        if not enabled:
            return None
        best=min(enabled,key=lambda pair:capacity_order(pair[0]))
        # Allow time for a preferred item to appear after the menu has opened.
        if settle is None:
            settle=time.monotonic()+2
        if best[0]==CAPACITY or CAPACITY in attempted or time.monotonic()>=settle:
            return best

    def failure():
        if attempted:
            return "北大表单未保留所选人数，未找到其他可用档位。"
        if not last:
            return "未读到北大人数菜单，请重新检查表单。资源余量尚未确认。"
        if len(last)!=len(set(last)):
            return "出现多个同名人数选项，无法确认对应的菜单。"
        return "北大表单当前人数选项均不可选，请核对门户。"

    settle=None
    while True:
        n,item=until(page.context,match,failure,8)
        attempted.add(n)
        try:
            item.click(timeout=3500)
            until(page.context,lambda:capacity(field.input_value())==n,
                  "北大表单未保留所选人数。",4)
        except Exception:
            check_form()
            if capacity(field.input_value())==n:
                return n
            # When the first click fails, do not trust an old snapshot of a loading list.
            page.wait_for_timeout(350)
            if not capacity_options(page):
                field.click()
            continue
        return n


def fill_school(page,fields,number=""):
    email,reason=contact(fields)
    mailbox,mid,count,note=school_fields(page)
    prior=meeting_id(mid.input_value())
    if prior and prior!=number:
        raise InputError("北大门户保留了不同会议号，请先核对上次申请。")
    selected=choose_capacity(page,count)
    put(mailbox,email)
    if number:
        put(mid,meeting_id(number))
    put(note,reason)
    verify_school(page,fields,number,selected)
    return selected


def verify_school(page,fields,number,selected):
    email,reason=contact(fields)
    m,n,c,r=school_fields(page)
    if not selected or (m.input_value(),meeting_id(n.input_value()),capacity(c.input_value()),r.input_value())!=(email,number,selected,reason):
        raise InputError("北大申请字段与计划不符，已停止。")
    return single(page.get_by_role("button",name="提交审批",exact=True),"未定位北大提交按钮。")


def meeting_fields(page):
    if not trusted(page,False) or urlsplit(page.url).path!=urlsplit(SCHEDULE).path or "中国标准时间" not in read(page):
        raise InputError("腾讯会议表单或北京时间未核实。")
    subject=single(page.get_by_placeholder("请输入会议名称"),"会议名称不可用。")
    dates=visible(page.get_by_placeholder("选择日期"))
    pwd=single(page.get_by_placeholder(re.compile("4.*6位数字密码")),"未找到数字密码框。")
    cycle=single(page.get_by_role("checkbox",name="周期性会议"),"请核对单次会议设置。")
    if cycle.is_checked() or len(dates)!=2:
        raise InputError("仅支持一次性普通会议。")
    inputs=visible(page.locator("input:visible"))
    # Two pairs of HH and mm boxes follow the two date pickers.
    between=[]
    for x in inputs:
        if x.get_attribute("placeholder")=="选择日期":
            between.append([])
        elif between and len(between[-1])<2 and re.fullmatch(r"\d{1,2}",x.input_value()):
            between[-1].append(x)
    if len(between)!=2 or any(len(row)!=2 for row in between):
        raise InputError("腾讯会议时间控件有变，请核实。")
    return subject,dates,between,pwd


def calendar_month(page):
    labels=page.locator(".op-item:visible").all_inner_texts()
    parts=[re.sub(r"\s+","",label) for label in labels]
    years=[int(s[:-1]) for s in parts if re.fullmatch(r"20\d\d年",s)]
    months=[int(s[:-1]) for s in parts if re.fullmatch(r"(?:0?[1-9]|1[0-2])月",s)]
    if len(years)==1 and len(months)==1:
        return years[0]*12+months[0]-1


def date_index(labels,day):
    # Adjacent months can repeat a number. Anchor the grid at the unique mid-month day.
    values=[]
    for label in labels:
        found=re.match(r"^\s*(\d{1,2})(?:\D|$)",label)
        values.append(int(found[1]) if found else None)
    if values.count(15)!=1:
        return None
    index=values.index(15)+day.day-15
    if 0<=index<len(values) and values[index]==day.day:
        return index


def set_date(page,control,day):
    # Direct input can show the requested string while the site retains its previous date.
    wanted=day.strftime("%Y/%m/%d")
    if control.input_value()==wanted:
        return
    control.click()
    current=until(page.context,lambda:calendar_month(page),"无法核实腾讯会议日历的年月。",5)
    target=day.year*12+day.month-1
    if abs(target-current)>12:
        raise InputError("会议日期超出日历核对范围。")
    while current!=target:
        step=1 if current<target else -1
        direction="next" if step==1 else "prev"
        turn=single(page.locator(".met-pagination__"+direction+"-monthbtn:visible"),"未找到唯一的翻月按钮。")
        turn.click()
        current+=step
        until(page.context,lambda:calendar_month(page)==current,"日历翻月未生效，未提交。",4)

    cells=page.locator(".met-calendar__cell--date:visible")
    def find_day():
        if calendar_month(page)!=target:
            return None
        index=date_index(cells.all_inner_texts(),day)
        if index is not None:
            return cells.nth(index)
    cell=until(page.context,find_day,"未能在腾讯会议日历定位目标日期，已停止。",5)
    if ("disabled" in (cell.get_attribute("class") or "").lower() or
            cell.get_attribute("aria-disabled")=="true" or not cell.is_enabled()):
        raise InputError("腾讯会议日历中该日期暂不可选，未提交。")
    cell.click()
    until(page.context,lambda:control.input_value()==wanted,"腾讯会议未保留所选日期，未提交。",4)


def put_schedule(page,field,value,label):
    for attempt in range(2):
        if field.input_value()!=value:
            if attempt==0 or label=="主题":
                field.fill(value)
            else:
                field.click()
                field.select_text()
                field.press_sequentially(value, delay=70)
            field.press("Tab")
        page.wait_for_timeout(350)
        if field.input_value()==value:
            return
    raise InputError("腾讯会议未保留"+label+"，未提交。")


def fill_meeting(page,slot):
    from .sjtu import date_code
    visit(page,SCHEDULE)
    until(page.context,lambda:trusted(page,False) and visible(page.get_by_placeholder("选择日期")) and "中国标准时间" in read(page),
          "腾讯会议预定页未就绪，请重新登录。")
    subject,dates,times,pwd=meeting_fields(page)
    put_schedule(page,subject,slot.purpose,"主题")
    for i,clock in enumerate((slot.start,slot.end)):
        label=("开始","结束")[i]
        with check_step("选择腾讯会议"+label+"日期"):
            set_date(page,dates[i],slot.day)
        with check_step("填写腾讯会议"+label+"时间"):
            for box,value in zip(times[i],clock.split(":")):
                put_schedule(page,box,value,label+"时间")
    put_schedule(page,pwd,date_code(slot.day),"日期密码")
    page.wait_for_timeout(400)
    verify_meeting(page,slot)


def verify_meeting(page,slot):
    from .sjtu import date_code
    subject,dates,times,pwd=meeting_fields(page)
    if subject.input_value()!=slot.purpose or pwd.input_value()!=date_code(slot.day):
        raise InputError("主题或日期密码未匹配。")
    for i,clock in enumerate((slot.start,slot.end)):
        label=("开始","结束")[i]
        if dates[i].input_value()!=slot.day.strftime("%Y/%m/%d"):
            raise InputError("腾讯会议"+label+"日期与计划不符，未提交。")
        if ":".join(x.input_value() for x in times[i])!=clock:
            raise InputError("腾讯会议"+label+"时间与计划不符，未提交。")
    return single(page.get_by_role("button",name="预定会议",exact=True),"未定位唯一的预定按钮。")


def history(page,hall,number):
    """Check only the named application in My applications. Never infer a lock from a submit."""
    if not school(hall,True):
        raise InputError(error_login())
    visit(page,"https://"+urlsplit(hall.url).netloc+HISTORY)
    def loaded():
        if not school(page,True):
            return False
        text=read(page)
        if "我的申请" not in text:
            return False
        return "暂未提交过申请" in text or LABEL in text or "提交于" in text or "提交时间" in text
    until(page.context,loaded,"无法完整读取北大「我的申请」，请在已办事项中核对。")
    page.wait_for_timeout(600)
    if "暂未提交过申请" in read(page):
        return None
    links=visible(exact(page,LABEL))
    if len(links)>=10 or visible(page.get_by_text(re.compile(r"^(下一页|加载更多)$"))):
        raise InputError("北大申请有多页，请人工核对资源进度。")
    for i in range(len(links)):
        before=page.context.pages
        current=page.url
        links[i].click()
        def detail():
            for p in reversed(page.context.pages):
                if p!=page and p in before:
                    continue
                if school(p,True) and "申请结果" in read(p) and "腾讯会议号" in read(p):
                    return p
        item=until(page.context,detail,"未能读到北大申请详情。")
        mid=single(exact(item,"腾讯会议号"),"请核对北大回执会议号。").locator("xpath=ancestor::tr[1]")
        result=single(exact(item,"申请结果"),"无法确认北大资源状态。").locator("xpath=ancestor::tr[1]")
        content=mid.inner_text()+" "+" ".join(x.input_value() for x in visible(mid.locator("input")))
        matched=resource_result(content+" "+result.inner_text(),number)
        if item!=page:
            item.close()
        if matched[0]!="review":
            return matched
        if item==page:
            visit(page,current)
            until(page.context,loaded,"北大记录页未恢复。")
            links=visible(exact(page,LABEL))
    return None


def probe():
    """Check forms, including selecting and reading back capacity. Never submit."""
    with session() as cloud:
        status="腾讯会议预定页"
        try:
            page=cloud.ctx.new_page()
            visit(page,SCHEDULE)
            until(cloud.ctx,lambda:trusted(page,False) and visible(page.get_by_placeholder("选择日期")) and "中国标准时间" in read(page),
                  "未找到预定页的北京时间控件。")
            meeting_fields(page)
            single(page.get_by_role("button",name="预定会议",exact=True),"未找到唯一的预定按钮。")
            status="北大资源表"
            form=school_form(cloud.ctx,cloud.hall)
            _,mid,field,_=school_fields(form)
            if mid.input_value().strip():
                raise InputError("门户已有填写中的会议号，未改动。请先核对上次申请。")
            selected=choose_capacity(form,field)
            single(form.get_by_role("button",name="提交审批",exact=True),"未找到提交审批按钮。")
            source="https://"+urlsplit(cloud.hall.url).netloc+HISTORY
            visit(cloud.records,source)
            until(cloud.ctx,lambda:school(cloud.records,True) and "我的申请" in read(cloud.records),
                  "无法读取北大已办事项。")
            if capacity(field.input_value())!=selected:
                raise InputError("北大表单中已选人数发生变化，请重试。")
            return dict(message=f"北大表单已选中并核实 {selected} 人。预定页和已办事项可读取，未提交。")
        except InputError:
            raise
        except Exception as exc:
            raise InputError(status+"控件无法读取，未保存或提交。") from exc


class Cloud:
    def __init__(self,ctx,account,hall,fields,active):
        self.ctx,self.account,self.hall,self.fields,self.active=ctx,account,hall,fields,active
        self.list=ctx.new_page()
        self.records=ctx.new_page()
        self.cache=None
        self.ready=None
        self.last_check=None
        self.date_verified=False
        self.created={}
        self.outcomes={}

    def inspect(self,s):
        status=self._inspect(s)
        self.last_check=(s,status[0],status[2])
        return status

    def _inspect(self,s):
        self.date_verified=False
        self.no_applications_for=""
        self.ready=None
        if s.key in self.outcomes:
            value=self.outcomes[s.key]
            self.date_verified=value[0]=="ours" and self.created.get(s.key)==value[2]
            return value
        if self.cache is None:
            with check_step("核对腾讯会议列表"):
                self.cache=list_page(self.list)
        status=classify(s,self.cache)
        if status[0]!="resource":
            return status
        number=status[2]
        answer=history(self.records,self.hall,number)
        if answer:
            self.date_verified=self.created.get(s.key)==number
            return answer
        if isinstance(self.records.url,str) and school(self.records,True) and urlsplit(self.records.url).path==HISTORY:
            content=read(self.records)
            if "我的申请" in content and "暂未提交过申请" in content and LABEL not in content:
                self.no_applications_for=number
        return status

    def prefill(self,s):
        contact(self.fields)
        if s.room!="PKU" or not edu(self.account):
            raise InputError(error_login())
        self.cache=None
        prior=self.last_check
        code,why,number=self.inspect(s)
        if prior!=(s,code,number):
            raise InputError("北大会议已变化，请重新核对会议号。")
        if code not in ("free","resource"):
            raise InputError(why)
        with check_step("打开北大申请表"):
            form=school_form(self.ctx,self.hall)
        with check_step("预填北大申请表"):
            selected=fill_school(form,self.fields,number)
        schedule=None
        if not number:
            with check_step("预填腾讯会议"):
                schedule=self.ctx.new_page()
                fill_meeting(schedule,s)
        verify_school(form,self.fields,number,selected)
        self.ready=(s,number,schedule,form,selected)
        return (f"已核对北大 {selected} 人申请表，未提交。" if number else
                f"已预填单次会议、日期密码和北大 {selected} 人申请资料，会议号待建会后回填。未提交。")

    def authorize(self,s):
        from .rooms import beijing
        if not self.active() or s.expired(beijing()) or not edu(self.account):
            raise InputError("计划、账号或会议时间已变化，已停止。")

    def submit(self,s):
        if self.ready is None or self.ready[0]!=s:
            raise InputError("请先核对北大会议及资源表。")
        _,number,schedule,form,selected=self.ready
        self.ready=None
        self.authorize(s)
        verify_school(form,self.fields,number,selected)
        live=classify(s,list_page(self.list))
        if (live[0],live[2])!=(("resource",number) if number else ("free","")):
            raise InputError("北大会议列表已变动，请重新核对。")
        if not number:
            self.authorize(s)
            verify_meeting(schedule,s).click()
            self.cache=None
            for delay in (1500,2500,4000):
                self.list.wait_for_timeout(delay)
                self.cache=list_page(self.list)
                status=classify(s,self.cache)
                if status[0]=="resource":
                    number=status[2]
                    self.created[s.key]=number
                    break
            if not number:
                raise InputError("未取得可核实的新会议号，已停止。")
        try:
            answer=history(self.records,self.hall,number)
            if answer:
                self.outcomes[s.key]=answer
                return
            # Keep the already verified capacity. Only the new meeting ID can change.
            mid=school_fields(form)[1]
            if mid.input_value().strip() and meeting_id(mid.input_value())!=number:
                raise InputError("门户会议号已变化，未提交。")
            put(mid,meeting_id(number))
            self.authorize(s)
            button=verify_school(form,self.fields,number,selected)
        except Exception:
            self.outcomes[s.key]=("resource","会议已创建。未提交北大申请，请核对后仅补申请。",number)
            return
        self.outcomes[s.key]=("unverified",f"会议已创建，北大 {selected} 人申请结果待核对，请勿重复提交。",number)
        try:
            button.click()
            self.records.wait_for_timeout(2500)
            answer=history(self.records,self.hall,number)
            if answer:
                self.outcomes[s.key]=(answer[0],f"申请 {selected} 人。"+answer[1],answer[2])
        except Exception:
            self.outcomes[s.key]=("unverified",f"已尝试提交 {selected} 人申请，锁定结果未知，请在北大已办事项核查。",number)


@contextmanager
def session(fields=None,*,active=lambda:True):
    """A booking never opens UI, even if the saved login has expired."""
    with browser() as ctx:
        account=ctx.pages[0] if ctx.pages else ctx.new_page()
        visit(account,INFO)
        until(ctx,lambda:edu(account),"腾讯会议网页未确认北京大学身份，请重新登录北大视频。",20)
        home=ctx.new_page()
        visit(home,PORTAL)
        until(ctx,lambda:portal_ready(home),"北大信息门户会话已失效，请重新登录北大视频。",22)
        hall=open_hall(ctx,home)
        if not webkit.enabled():
            keep_session(ctx,root()/"firefox")
        yield Cloud(ctx,account,hall,fields,active)
