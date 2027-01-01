"""Read visible cell values through the normal Tencent Docs name box and formula bar.
No cookies, internal document APIs, edits or clipboard operations.
"""
from . import webkit
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
import json
import os
import re
from uuid import UUID
from .notice import SHEET, Paper, Talk, choose, attach_paper, clean, parse_day, InputError, key, sheet_url

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "2026-12-23.json"
ROSTER = "汇报名单"
PAPERS = "文献汇报列表"
NAMES = {"姓名", "报告人", "汇报人"}
HEADERS = {
    ROSTER: (17, {"汇报", "汇报类型", "类型", "报告类型"}),
    PAPERS: (3, {"文献题目", "题目", "标题"}),
}


@dataclass(frozen=True)
class Source:
    url: str = SHEET
    revision: str = ""

    def key(self, identity):
        # Old installs had no source id. Keep their original cache until the first switch.
        return identity + ("@" + self.revision if self.revision else "")


def source(base):
    """The main app and its private scheduled copy read one per-user setting."""
    try:
        item = json.loads((Path(base) / "sheet.json").read_text(encoding="utf-8"))
        if not isinstance(item, dict) or not isinstance(item.get("revision"), str):
            raise ValueError
        return Source(sheet_url(item.get("url")), str(UUID(item["revision"])))
    except FileNotFoundError:
        return Source()
    except (ValueError, OSError):
        raise InputError("已保存的腾讯文档设置无法读取，请到「通知与文献」重新保存链接。") from None


def example():
    record = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    first = choose(date(2026, 12, 23), record["roster"])
    return attach_paper(first, record["papers"]), record["example_meeting_id"]


class Grid:
    def __init__(self, page):
        self.page = page
        self.box = page.locator("input.bar-label")
        self.formula = page.locator("#alloy-simple-text-editor")

    def has_tab(self, tab):
        return self.page.get_by_role("tab", name=tab, exact=True).count() > 0

    def select(self, tab):
        button = self.page.get_by_role("tab", name=tab, exact=True)
        from playwright.sync_api import TimeoutError as WaitTimeout
        try:
            button.wait_for(state="visible", timeout=20000)
        except WaitTimeout:
            raise InputError(f"找不到「{tab}」。请检查工作表名称，以及分享链接能否在未登录时查看。") from None
        button.click()
        self.box.wait_for(state="visible")
        self.formula.wait_for(state="visible")
        # The sheet canvas can be painted slightly after its toolbar.
        self.page.wait_for_timeout(400)

    def cell(self, addr):
        # The address field is the only element we type into, never a grid cell.
        for attempt in range(2):
            self.box.click()
            self.box.fill(addr)
            if self.box.input_value().upper() != addr:
                raise InputError("没有选中地址栏，读取已停止。")
            self.box.press("Enter")
            self.page.wait_for_function(
                """a => { const b = document.querySelector('input.bar-label');
                return b && b !== document.activeElement && b.value.toUpperCase() === a; }""",
                arg=addr, timeout=2500)
            self.page.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
            text = clean(self.formula.inner_text())
            self.page.wait_for_timeout(45 + 50 * attempt)
            if self.box.input_value().upper() == addr and text == clean(self.formula.inner_text()):
                return text
        raise InputError("单元格内容仍在变化，请稍后重读。")


@dataclass(frozen=True)
class Layout:
    row: int
    columns: str
    label: str = ""

    @property
    def inline(self):
        name = key(self.label)
        return (name.startswith("备注") or name in
                {"文献题目","论文题目","题目","文献标题","论文标题","标题","文献名称","汇报题目"}
                or name.startswith(("文献题目(", "文献题目/", "文献题目或")))


def header(grid, row, wanted):
    # The first roster table is a member directory, not the weekly schedule.
    for i in dict.fromkeys([3, row, *range(1, 46)]):
        second = key(grid.cell(f"B{i}"))
        columns = "ABCD" if second in NAMES else "BCDE"
        first = key(grid.cell(f"A{i}")) if columns == "ABCD" else second
        if first in {"日期", "时间", "组会日期", "汇报时间", "汇报日期"}:
            if (key(grid.cell(f"{columns[1]}{i}")) in NAMES
                    and key(grid.cell(f"{columns[2]}{i}")) in wanted):
                return Layout(i, columns, clean(grid.cell(f"{columns[3]}{i}")))
    raise InputError("工作表表头有变化，无法确认排期或文献列。")


def select_header(grid, tab):
    grid.select(tab)
    try:
        return header(grid, *HEADERS[tab])
    except InputError as exc:
        label = "汇报类型" if tab == ROSTER else "文献题目"
        raise InputError(f"请核对「{tab}」的日期、姓名和{label}列。{exc}") from exc


def inline_layout(grid, layout):
    # Old workbooks may contain unrelated notes. Keep using their paper sheet
    # only if it exists and there is no explicit inline title heading.
    if layout.inline and key(layout.label) not in {"备注", "备注(选填)"}:
        return True
    if grid.has_tab(PAPERS):
        return False
    if not layout.inline:
        raise InputError(f"请将「{ROSTER}」{layout.columns[3]}{layout.row} 的表头写为「备注（文献题目）」。")
    return True


def inspection(grid):
    layout = select_header(grid, ROSTER)
    headers = {ROSTER:layout.row}
    if inline_layout(grid,layout):
        addr = layout.columns[3]+str(layout.row)
        summary = f"单表 · {ROSTER}第 {layout.row} 行表头 · 从 {addr}「{layout.label[:35]}」向右逐格读取文献题目"
    else:
        headers[PAPERS] = select_header(grid,PAPERS).row
        summary = f"旧版双表 · {ROSTER}第 {layout.row} 行 · {PAPERS}第 {headers[PAPERS]} 行"
    return {"headers":headers, "summary":summary}


def inspect_grid(grid):
    return inspection(grid)["headers"]


def dates(grid, start, progress, name, column="B"):
    blanks = 0
    # Scan the whole 52-entry template even across long holiday gaps.
    minimum = 52 if name == ROSTER else 0
    for i in range(start, start + 300):
        s = clean(grid.cell(column + str(i)))
        if not s:
            blanks += 1
            if blanks >= 5 and i - start + 1 >= minimum:
                return
            continue
        blanks = 0
        if (i-start) % 15 == 0:
            progress(f"正在读取{name} · 第 {i} 行")
        try:
            day = parse_day(s)
        except InputError:
            raise InputError(f"{name} {column}{i} 不是完整日期，请检查格式。")
        yield day, i
    raise InputError("当前工作表超过单次读取范围，请检查有效排期是否超过 300 行。")


def parse_paper(text, addr):
    # A trailing DOI or public link is optional. Keep it out of the notice.
    link = ""
    ref = re.search(r"(?:^|\s)(?:DOI\s*[:：]?\s*)?(https?://\S+|10\.\d{4,9}/\S+)$", text, re.I)
    if ref:
        text,link = text[:ref.start()].strip(),ref.group(1)
    text = re.sub(r"^(?:文献题目|论文题目|题目|标题)\s*[:：]\s*", "", text)
    if key(text) in {"", "待定", "待补", "待补充", "待填写", "tbd", "无", "-", "暂无", "待更新", "待确认"}:
        raise InputError(f"请在「{ROSTER}」{addr} 的备注中填写完整文献题目。")
    return Paper(text, link)


def column_name(number):
    name = ""
    while number:
        number, part = divmod(number - 1, 26)
        name = chr(65 + part) + name
    return name


def inline_papers(grid, plan, column, row):
    # Tencent assigns generic headers to added columns. Only the current row
    # defines the contiguous range, starting at the roster's title column.
    found = {}
    start = ord(column) - ord("A") + 1
    for offset in range(101):
        addr = f"{column_name(start + offset)}{row}"
        text = clean(grid.cell(addr))
        if offset and not text:
            break
        if offset == 100:
            raise InputError(f"文献题目超过 100 格，请检查「{ROSTER}」第 {row} 行。")
        paper = parse_paper(text, addr)
        identity = key(paper.title)
        if identity not in found:
            found[identity] = paper
        elif paper.link and not found[identity].link:
            found[identity] = replace(found[identity], link=paper.link)
    first, *others = found.values()
    return replace(plan, title=first.title, link=first.link, additional=tuple(others))


def read_grid(grid, target, progress=lambda s: None):
    progress("正在核对汇报名单…")
    first = select_header(grid, ROSTER)
    date_col, name_col, kind_col, title_col = first.columns
    indexes = sorted(dates(grid, first.row+1, progress, ROSTER, date_col))
    if not any(d == target for d, _ in indexes):
        # Only a successful read of the correct sheet can imply a week off.
        # An empty editor or changed layout during a page reload is not one.
        if header(grid, *HEADERS[ROSTER]) != first:
            raise InputError("汇报名单在读取期间发生变化，请重读文档。")
        return choose(target, ([d, grid.cell(name_col+str(i)), grid.cell(kind_col+str(i))]
                               for d,i in indexes if d.isocalendar()[:2] == target.isocalendar()[:2]))
    rows = []
    next_date = None
    for day, i in indexes:
        if day < target:
            continue
        if next_date and day > next_date:
            break
        name, kind = grid.cell(name_col + str(i)), grid.cell(kind_col + str(i))
        rows.append([day, name, kind])
        if day > target and not Talk(day, name, kind).cancelled:
            next_date = day
    plan = choose(target, rows)
    if plan.current.cancelled or not plan.current.paper:
        return plan
    if inline_layout(grid,first):
        entries = [i for day,i in indexes if day == target]
        if len(entries)!=1:
            raise InputError("同一天有多行文献汇报，请在汇报名单中只保留一行。")
        progress("正在读取本场备注中的文献题目…")
        return inline_papers(grid, plan, title_col, entries[0])
    progress("正在匹配文献题目和网址…")
    first = select_header(grid, PAPERS)
    matches = []
    for day, i in dates(grid, first.row+1, progress, PAPERS, first.columns[0]):
        if day == target:
            matches.append([day] + [grid.cell(col + str(i)) for col in first.columns[1:]])
    return attach_paper(plan, matches)


def visit(url, read, progress):
    url = sheet_url(url)
    if webkit.enabled():
        progress("正在连接腾讯文档…")
        return webkit.visit_sheet(url, read)
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise InputError("文档读取组件缺失，请检查应用安装。")
    progress("正在连接腾讯文档…")
    with sync_playwright() as p:
        browser = None
        channels=(None,) if os.environ.get("CIALLO_EMBEDDED")=="1" else ("chrome", "msedge", None)
        for channel in channels:
            try:
                browser = p.chromium.launch(channel=channel, headless=True, timeout=14000)
                break
            except Error:
                continue
        if browser is None:
            raise InputError("腾讯文档浏览器无法启动，请在设置中运行本机自检。")
        with closing(browser):
            return read_page(browser, url, read, progress, Error)


def read_page(browser, url, read, progress, browser_error):
    # Retry one transient page failure using a fresh isolated session. A content
    # error, a missing title or a different document must never trigger a retry.
    for attempt in range(2):
        try:
            with closing(browser.new_page(locale="zh-CN", timezone_id="Asia/Shanghai",
                                          accept_downloads=False)) as page:
                page.set_default_timeout(8000)
                resp = page.goto(url, wait_until="domcontentloaded", timeout=35000)
                if not resp or not resp.ok or not same_sheet(page.url, url):
                    raise InputError("未能打开这份腾讯表格，请检查链接和免登录查看权限。")
                result = read(Grid(page))
                if not same_sheet(page.url, url):
                    raise InputError("页面跳转到了其他文档，请核对链接。")
                return result
        except browser_error as exc:
            if attempt:
                raise InputError("重试后仍无法读取腾讯文档，请核对网络和免登录查看权限。") from exc
            progress("页面加载中断，正在重新打开腾讯表格…")


def same_sheet(location, url):
    try:
        return sheet_url(location) == url
    except InputError:
        return False


def verify(url, progress=lambda s: None):
    url = sheet_url(url)
    return {"url": url, **visit(url, inspection, progress)}


def online(target, progress=lambda s: None, *, url=SHEET):
    if not url:
        raise InputError("请先到「设置 → 通知与文献」填写腾讯文档链接，点击「验证并保存」。")
    return visit(url, lambda grid: read_grid(grid, target, progress), progress)
