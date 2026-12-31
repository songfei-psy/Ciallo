"""The rules used by both the macOS and Windows front ends."""
from dataclasses import dataclass, replace
from datetime import date, datetime
import html
import re
from typing import Optional, Iterable
from unicodedata import normalize

SHEET = ""
WEEKDAYS = "一二三四五六日"
SKIP = {"停会", "取消", "休会", "本周停会", "暂停", "放假", "本次取消", "不开会", "暂停一次"}
PROGRESS = {"进展", "个人进展", "个人进展汇报", "进展汇报", "工作汇报", "工作进展", "工作进展汇报", "科研进展", "项目进展"}
PAPER = {"文献", "文献汇报", "文献分享", "论文汇报"}


class InputError(ValueError):
    pass


def sheet_url(value):
    """Keep just the canonical workbook, never the share/query parameters."""
    if isinstance(value, str) and len(value) <= 4096:
        match = re.fullmatch(
            r"(?i:https://docs\.qq\.com)/sheet/([A-Za-z0-9_-]{1,160})/?(?:[?#][^\s\\\x00-\x1f\x7f]*)?",
            value.strip(), flags=re.ASCII)
        if match:
            return "https://docs.qq.com/sheet/" + match[1]
    raise InputError("请粘贴腾讯在线表格链接（https://docs.qq.com/sheet/…）。")


def clean(value):
    return " ".join(str(value or "").replace("\u200b", "").split())


def key(value):
    return "".join(normalize("NFKC", clean(value)).split()).casefold()


def parse_day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = normalize("NFKC", clean(value))
    m = re.fullmatch(r"(\d{4})[./年-](\d{1,2})[./月-](\d{1,2})日?(?:\s*\(?(?:周|星期)[一二三四五六日天]\)?)?(?: 00:00:00)?", value)
    if m:
        try:
            return date(*map(int, m.groups()))
        except ValueError:
            pass
    raise InputError("日期无法识别，请核对表格中的日期。")


def day_text(day):
    return day.strftime("%Y.%m.%d")


@dataclass(frozen=True)
class Talk:
    day: date
    name: str
    kind: str

    @property
    def paper(self):
        return key(self.kind) in PAPER

    @property
    def cancelled(self):
        return key(self.kind) in SKIP or key(self.name) in SKIP

    def validate(self):
        if self.cancelled:
            return
        if not self.name or key(self.name) in {"待定", "tbd", "无", "-"}:
            raise InputError(day_text(self.day) + " 还未确定汇报人。")
        if not (self.paper or key(self.kind) in PROGRESS):
            raise InputError(day_text(self.day) + " 汇报类型未填或无法识别，请核对汇报名单。")


@dataclass(frozen=True)
class Paper:
    title: str
    link: str = ""


@dataclass(frozen=True)
class Plan:
    current: Talk
    following: Optional[Talk]
    title: str = ""
    link: str = ""
    # Keep the first title and link in their original slots for existing drafts.
    additional: tuple[Paper, ...] = ()

    @property
    def can_download(self):
        return self.current.paper and not self.current.cancelled and bool(self.title)

    @property
    def papers(self):
        return (Paper(self.title, self.link), *self.additional) if self.can_download else ()

    def for_paper(self, index):
        paper = self.papers[index]
        return replace(self, title=paper.title, link=paper.link, additional=())

    @classmethod
    def from_dict(cls, data):
        def talk(row):
            return Talk(parse_day(row["day"]), row["name"], row["kind"]) if row else None
        return cls(talk(data["current"]), talk(data["following"]), data["title"], data["link"],
                   tuple(Paper(**p) for p in data.get("additional", ())))


def choose(day: date, rows: Iterable):
    by_day = {}
    week = day.isocalendar()[:2]
    for row in rows:
        if not row or not clean(row[0]):
            continue
        d = parse_day(row[0])
        if d < day and d.isocalendar()[:2] != week:
            continue
        talk = Talk(d, clean(row[1]), clean(row[2]))
        if d in by_day and by_day[d] != talk:
            raise InputError(day_text(d) + " 有不同的排期记录，请先核对。")
        by_day[d] = talk
    if day not in by_day:
        # The roster lists actual meetings only. Never use another day's
        # booking or password if this week's meeting appears to have moved.
        alternate = next((d for d in sorted(by_day)
                          if d.isocalendar()[:2] == week and not by_day[d].cancelled), None)
        if alternate:
            raise InputError(f"本周汇报日期为 {day_text(alternate)}，与所选的 {day_text(day)} 不同，请核对日期和预约。")
        return Plan(Talk(day, "", "停会"), None)
    current = by_day[day]
    current.validate()
    if current.cancelled:
        return Plan(current, None)
    following = next((by_day[d] for d in sorted(by_day)
                      if d > day and not by_day[d].cancelled), None)
    if following:
        try:
            following.validate()
        except InputError:
            # A placeholder for the next speaker must not hide this week's talk.
            following = None
    return Plan(current, following)


def attach_paper(plan, rows):
    if not plan.current.paper or plan.current.cancelled:
        return plan
    found = set()
    for row in rows:
        if not row or not clean(row[0]):
            continue
        if parse_day(row[0]) != plan.current.day or key(row[1]) != key(plan.current.name):
            continue
        title = clean(row[2])
        if key(title) not in {"", "待定", "tbd", "待补充", "-"}:
            found.add((title, clean(row[3]) if len(row) > 3 else ""))
    if len(found) > 1:
        raise InputError("同一天、同一人有多篇不同文献，请先核对题目。")
    if not found:
        raise InputError("文献汇报列表中未找到同一天、同一人的题目。请补齐后重新读取。")
    title, link = found.pop()
    return replace(plan, title=title, link=link)


def meeting_id(number):
    n = re.sub(r"[\s-]", "", normalize("NFKC", number))
    if n and not re.fullmatch(r"[0-9]{9,11}", n):
        raise InputError("请输入 9 至 11 位的腾讯会议号，或暂时留空。")
    return n


def notice(plan, number="", time_text="晚上 19:00-22:00", room="王克桢楼1701", dated=False, *, url=SHEET):
    t, nxt = plan.current, plan.following
    t.validate()
    if t.cancelled:
        raise InputError("本次停会，无需生成通知。")
    number = meeting_id(number)
    if not clean(room) or not clean(time_text):
        raise InputError("请补全时间和线下地点。")
    blocks = [f"{day_text(t.day)}（周{WEEKDAYS[t.day.weekday()]}）",
              clean(time_text), f"🌟 {t.name} {t.kind}"]
    if t.paper:
        if not plan.title:
            raise InputError("请补全文献题目。")
        if plan.additional:
            blocks.extend(f"{i}. {p.title}" for i, p in enumerate(plan.papers, 1))
        else:
            blocks.append(plan.title)
    suffix="\n\n会议密码："+t.day.strftime("%y%m%d") if number and dated else ""
    blocks += ["线下参会地点：" + clean(room),
               "线上腾讯会议：\n#腾讯会议：" + (number or "待补充")+suffix,
               "---", "下次组会安排："]
    if nxt:
        blocks += [day_text(nxt.day), f"{nxt.name} {nxt.kind}"]
    else:
        blocks.append("待定")
    if url:
        blocks.append(sheet_url(url))
    return "\n\n".join(blocks)
