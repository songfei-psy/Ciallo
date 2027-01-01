"""Small macOS client for the app-owned WKWebViews.

One JSON line per request/response over this worker's private stdio. No listening
socket, no WebKit script message handler and no access to cookies or passwords.
Only the controls used by our four adapters are implemented here.
"""
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from types import SimpleNamespace

from .notice import InputError


def enabled():
    return os.environ.get("CIALLO_WEBKIT") == "1"


class Error(Exception):
    pass


class TimeoutError(Error):
    pass


def call(command, **kwargs):
    try:
        print(json.dumps({"wk": command, **kwargs}, ensure_ascii=False), flush=True)
        reply = json.loads(sys.stdin.readline())
        if "result" in reply:
            return reply["result"]
    except (ValueError, OSError, TypeError):
        raise Error("网页组件通信中断") from None
    code = reply.get("error")
    if code == "closed":
        raise InputError("登录窗口已关闭，请重新登录。")
    if code == "blocked":
        raise InputError("网页跳转超出当前平台范围，已停止。")
    if code == "login":
        raise InputError("当前会话需要验证，请先登录对应平台。")
    if code == "timeout":
        raise TimeoutError()
    raise Error("网页组件未能完成操作")


@contextmanager
def context(service, visible=False):
    call("begin", service=service, visible=visible)
    try:
        yield Context()
    finally:
        call("end")


class Context:
    def __init__(self):
        self.handles = {}

    def _page(self, handle):
        if handle not in self.handles:
            self.handles[handle] = Page(self, handle)
        return self.handles[handle]

    def new_page(self):
        return self._page(call("new"))

    @property
    def pages(self):
        return [self._page(i) for i in call("pages")]


def match(value, exact=False):
    if isinstance(value, re.Pattern):
        return {"regex": value.pattern, "ignoreCase": bool(value.flags & re.I)}
    return {"string": value, "exact": exact}


class Locator:
    def __init__(self, page, steps):
        self.page, self.steps = page, steps

    def _add(self, **step):
        return Locator(self.page, self.steps + [step])

    def locator(self, selector):
        return self._add(css=selector)

    def get_by_text(self, value, exact=False):
        return self._add(text=match(value, exact))

    def get_by_placeholder(self, value):
        return self._add(placeholder=match(value))

    def get_by_role(self, role, name, exact=False):
        return self._add(role=role, name=match(name, exact))

    def filter(self, *, has=None, has_text=None):
        if has is not None:
            return self._add(has=has.steps)
        return self._add(contains=match(has_text))

    def nth(self, i):
        return self._add(index=i)

    first = property(lambda self: self.nth(0))
    last = property(lambda self: self.nth(-1))

    def _run(self, action, timeout=None, **data):
        # A missing node may appear during rendering. Never repeat a dispatched
        # action on an ambiguous result, navigation or transport failure.
        deadline = time.monotonic() + (self.page.timeout if timeout is None else timeout) / 1000
        while True:
            r = call("dom", page=self.page.handle, data=dict(steps=self.steps, action=action, **data))
            if r.get("ok"):
                return r.get("value")
            if not r.get("wait"):
                raise Error("网页控件不唯一或已变化")
            if time.monotonic() >= deadline:
                raise TimeoutError()
            time.sleep(.1)

    def count(self): return self._run("count")
    def all(self): return [self.nth(i) for i in range(self.count())]
    def all_inner_texts(self): return self._run("texts")
    def inner_text(self, timeout=None): return self._run("text", timeout)
    def input_value(self): return self._run("value")
    def get_attribute(self, name): return self._run("attr", name=name)
    def is_visible(self): return self._run("visible")
    def is_enabled(self): return self._run("enabled")
    def is_disabled(self): return not self.is_enabled()
    def is_editable(self): return self._run("editable")
    def is_checked(self): return self._run("checked")
    def bounding_box(self): return self._run("box")
    def blur(self): self._run("blur")
    def check(self): self._run("check")
    def select_text(self): self._run("selectText")
    def fill(self, value): self._run("fill", value=value)
    def select_option(self, *, value): self._run("select", value=value)
    def press(self, key): self._run("key", key=key)

    def press_sequentially(self, value, delay):
        for char in value:
            self._run("type", value=char)
            time.sleep(delay / 1000)

    def click(self, *, trial=False, position=None, timeout=None):
        self._run("trial" if trial else "click", timeout, position=position)

    def wait_for(self, state="visible", timeout=None):
        self._run("wait", timeout, state=state)

    # Only the application's constant expressions in portal.py are sent as
    # functions. All selectors and field values travel as typed arguments.
    def evaluate_all(self, expression): return self._run("map", expression=expression)
    def evaluate(self, expression): return self._run("eval", expression=expression)


class Page(Locator):
    def __init__(self, ctx, handle):
        super().__init__(self, [])
        self.context, self.handle, self.timeout = ctx, handle, 6500

    @property
    def url(self): return call("url", page=self.handle)

    def goto(self, url, *, wait_until, timeout):
        return SimpleNamespace(ok=call("goto", page=self.handle, url=url, timeout=timeout, wait=wait_until))

    def wait_for_timeout(self, ms): time.sleep(ms / 1000)
    def bring_to_front(self): call("focus", page=self.handle)
    def close(self): call("close", page=self.handle)
    def is_closed(self): return self not in self.context.pages


class Grid:
    """Select addresses using only Tencent's visible toolbar, never edit cells."""
    def __init__(self, page):
        self.page = page

    def action(self, op, arg):
        r = call("sheet", page=self.page.handle, data={"op": op, "arg": arg})
        if r.get("error") or r.get("invalid"):
            raise InputError("未能安全选中腾讯文档地址栏，请重新读取。")
        return r

    def has_tab(self, tab):
        return self.action("probe", tab)["tab"]

    def select(self, tab):
        limit = time.monotonic() + 25
        while not self.has_tab(tab):
            if time.monotonic() >= limit:
                raise InputError(f"找不到「{tab}」，请检查工作表名称和免登录查看权限。")
            time.sleep(.25)
        self.action("select", tab)
        time.sleep(.55)
        while not self.action("probe", tab)["ready"]:
            if time.monotonic() >= limit:
                raise TimeoutError()
            time.sleep(.15)

    def cell(self, addr):
        from .notice import clean
        for attempt in range(2):
            self.action("enter", addr)
            limit = time.monotonic()+2.5
            time.sleep(.075+.04*attempt)
            first = self.action("read", addr)
            while not first["selected"] and time.monotonic()<limit:
                time.sleep(.055)
                first = self.action("read", addr)
            if not first["selected"]:
                raise InputError("文档未选中指定单元格，读取已停止。")
            time.sleep(.075+.05*attempt)
            second = self.action("read", addr)
            if second["selected"] and first["value"]==second["value"]:
                return clean(first["value"])
        raise InputError("单元格内容仍在变化，请稍后重读。")


def visit_sheet(url, read):
    from .sheet import same_sheet
    for attempt in range(2):
        try:
            with context("sheet") as ctx:
                page = ctx.new_page()
                resp = page.goto(url, wait_until="domcontentloaded", timeout=35000)
                if not resp.ok or not same_sheet(page.url, url):
                    raise InputError("未能打开指定腾讯表格，请检查链接和免登录权限。")
                result = read(Grid(page))
                if not same_sheet(page.url, url):
                    raise InputError("文档地址变化，已停止。")
                return result
        except Error:
            if attempt:
                raise InputError("无法读取腾讯文档，请核对网络和免登录查看权限。") from None
