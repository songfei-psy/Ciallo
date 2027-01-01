"""Ciallo Qt client, desktop only. The two buttons for the historical example and live sheet
are deliberately separate. A live read failure never falls back to the example."""
from datetime import date, timedelta
from pathlib import Path
from html import escape
import json
import sys

try:
    from PySide6 import QtCore as C, QtWidgets as W, QtGui as G
    Signal = C.Signal
except ImportError:
    from PyQt5 import QtCore as C, QtWidgets as W, QtGui as G
    Signal = C.pyqtSignal

from .notice import SHEET, InputError, notice, day_text, meeting_id, WEEKDAYS
from .sheet import example, online, verify, sheet_url
from .papers import collect, download, doi

VERSION = "1.1.0"
APP_TITLE = "Ciallo ～(∠・ω< )⌒★!"
ARTWORK = Path(__file__).resolve().parent.parent / "mac" / "art" / "Ciallo.png"

CSS = """
QWidget { background: #f2f5f6; color: #1b3339; font-size: 14px; }
QLabel {background: transparent;}
QLabel#brand { font-size: 25px; font-weight: 600; }
QLabel#small { font-size: 12px; color: #586d73; }
QLabel#caption { color: #536970; font-size: 13px; font-weight: 500; }
QLabel#heading { font-size: 17px; font-weight: 600; }
QLabel#tag { font-size: 12px; color: #226156; background: #e6f4ef; border-radius: 6px; padding: 5px 9px; }
QLabel#warning {font-size: 12px; color: #985526; background: #fff1db; border-radius: 6px; padding: 5px 9px;}
QFrame#panel{background: #fff; border: 1px solid #dfe6e6; border-radius: 15px;}
QFrame#rule{background: #e7eded; max-height:1px; min-height:1px;}
QLineEdit, QDateEdit { background: #f9fbfc; border: 1px solid #d6e0e2; border-radius: 7px; font-size: 14px; color: #19353a; padding: 7px 9px; min-height: 21px; selection-background-color: #176959; }
QLineEdit:focus, QDateEdit:focus {border: 1px solid #328879; background: #fff;}
QDateEdit::drop-down {width:26px;}
QTextEdit { border: none; background: white; padding: 0px; selection-background-color: #29826e; }
QPushButton {padding: 8px 13px; border-radius: 7px; background: #fff; border: 1px solid #d8e2e2; color:#294c51; font-weight:500; min-height:20px;}
QPushButton:hover {background:#f1f7f7; border-color:#8eb8ad;}
QPushButton:pressed {background:#dcebe7;}
QPushButton#primary {background: #116559; color:white; border:1px solid #116559;}
QPushButton#primary:hover {background: #0c5147;}
QPushButton#link {background: transparent; color: #13695e; padding: 3px 5px; border:none; font-size: 13px;}
QPushButton#link:hover {background:#f2f7f6;}
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#link:disabled {background:#edf1f1; color:#829695; border:none;}
QCheckBox { background: transparent; font-size: 13px; color:#385c5d; spacing:6px;}
QPushButton#mark {background:#116559; color:white; border-radius:11px; padding:0; font-weight:600; font-size:21px;}
QCalendarWidget QWidget {color:#26433e; background:white;}
QCalendarWidget QToolButton {background:#176959; color:white;}
QCalendarWidget QAbstractItemView {selection-background-color: #116559; selection-color:#ffffff;}
QCalendarWidget QSpinBox {background:#fff; color:#152523;}
"""

def label(s, name="", wrap=False):
    l = W.QLabel(s)
    l.setTextFormat(C.Qt.PlainText)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def button(s, fn, name=""):
    b = W.QPushButton(s)
    b.setCursor(C.Qt.PointingHandCursor)
    b.clicked.connect(fn)
    if name:
        b.setObjectName(name)
    return b


def line():
    f = W.QFrame()
    f.setObjectName("rule")
    return f


def row(*items):
    box = W.QHBoxLayout()
    box.setSpacing(8)
    box.setContentsMargins(0, 0, 0, 0)
    for x in items:
        if x is None:
            box.addStretch(1)
        elif isinstance(x, W.QLayout):
            box.addLayout(x)
        else:
            box.addWidget(x)
    return box


def panel():
    frame = W.QFrame()
    frame.setObjectName("panel")
    box = W.QVBoxLayout(frame)
    box.setSpacing(10)
    box.setContentsMargins(23, 22, 23, 22)
    return frame, box


class Task(C.QThread):
    status = Signal(str)
    success = Signal(object)
    failure = Signal(str)

    def __init__(self, work, parent):
        super().__init__(parent)
        self.work = work

    def run(self):
        try:
            result = self.work(self.status.emit)
            self.success.emit(result)
        except InputError as error:
            self.failure.emit(str(error))
        except OSError:
            self.failure.emit("操作未完成，请检查文件夹权限和网络连接。")
        except Exception as exc:
            self.failure.emit(f"操作未完成（{type(exc).__name__}），请稍后重试。")


class Window(W.QWidget):
    def __init__(self, settings=None):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(G.QIcon(str(ARTWORK)))
        self.resize(962, 743)
        self.setMinimumSize(876, 675)
        self.settings = settings if settings is not None else C.QSettings("CCNN", "MeetingAssistant")
        self.folder = self.settings.value("folder", str(Path.home() / "Downloads" / "CCNN组会文献"))
        self.plan = self.task = self.saved = None
        self.mode = ""
        self.current_text = ""
        self.close_when_done = False
        self.busy = ""
        self.setStyleSheet(CSS)
        root = W.QVBoxLayout(self)
        root.setSpacing(17)
        root.setContentsMargins(25, 21, 25, 17)
        mark = button("", self.open_sheet, "mark")
        mark.setIcon(self.windowIcon())
        mark.setIconSize(C.QSize(42, 42))
        mark.setAccessibleName("打开腾讯文档")
        mark.setToolTip("打开腾讯文档")
        mark.setFixedSize(42,42)
        self.demo = button("回放 12 月 23 日", self.load_example)
        about = W.QPushButton("V" + VERSION)
        about.setObjectName("link")
        about.setToolTip("关于 Ciallo · 开发者")
        about.setAccessibleName("关于 Ciallo，版本 " + VERSION)
        about.setCursor(C.Qt.PointingHandCursor)
        about.setCheckable(True)
        root.addLayout(row(mark, label(APP_TITLE, "brand"), about,
                           None, button("打开腾讯文档 ↗", self.open_sheet, "link"), self.demo))
        credits, details = panel()
        people = json.loads(Path(__file__).with_name("credits.json").read_text(encoding="utf-8"))
        close = button("关闭", lambda: about.setChecked(False), "link")
        details.addLayout(row(label("开发者", "tag"), None, close))
        for person in people:
            details.addLayout(row(label(person["name"]), None, label(person["role"], "caption")))
        credits.hide()
        about.toggled.connect(credits.setVisible)
        root.addWidget(credits)
        try:
            self.url = sheet_url(self.settings.value("sheetURL", SHEET))
        except InputError:
            self.url = ""
        self.link = W.QLineEdit(self.url)
        self.link.setPlaceholderText("https://docs.qq.com/sheet/…")
        self.save_link = button("验证并保存", self.verify_sheet)
        self.template = button("下载模板", self.export_template)
        root.addLayout(row(label("腾讯文档链接","caption"), self.link, self.save_link, self.template))
        main = W.QHBoxLayout()
        main.setSpacing(17)
        root.addLayout(main, 1)
        left, s = panel()
        left.setFixedWidth(337)
        main.addWidget(left)
        right, p = panel()
        main.addWidget(right, 1)
        s.addWidget(label("组会设置", "heading"))
        s.addSpacing(2)
        self.day = W.QDateEdit()
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("yyyy.MM.dd")
        self.day.setKeyboardTracking(False)
        self.set_day(date.today() + timedelta(days=(2-date.today().weekday()) % 7))
        self.week = label("", "tag")
        self.day.setMinimumWidth(190)
        s.addWidget(label("组会日期", "caption"))
        s.addLayout(row(self.day, self.week))
        self.time = W.QLineEdit(str(self.settings.value("time", "晚上 19:00-22:00")))
        self.room = W.QComboBox()
        self.room.setEditable(True)
        known = self.settings.value("roomHistory", [])
        current = str(self.settings.value("room", "王克桢楼1701"))
        self.room.addItems(list(dict.fromkeys([current, "王克桢楼1701"] + (known if isinstance(known,list) else []))))
        self.num = W.QLineEdit()
        self.num.setPlaceholderText("待补充，可先生成草稿")
        self.num.setMaxLength(16)
        for text, widget in [("时间", self.time), ("线下地点", self.room), ("腾讯会议号", self.num)]:
            s.addWidget(label(text, "caption"))
            s.addWidget(widget)
            (widget.currentTextChanged if widget is self.room else widget.textChanged).connect(self.render)
        self.read = button("读取腾讯文档并生成", self.sync, "primary")
        s.addSpacing(2)
        s.addWidget(self.read)
        s.addSpacing(5)
        s.addWidget(line())
        self.auto = W.QCheckBox("文献汇报自动下载 PDF")
        self.auto.setChecked(str(self.settings.value("auto", "true")).lower() == "true")
        self.auto.toggled.connect(lambda val: self.settings.setValue("auto", val))
        self.choose = button("更改", self.set_folder, "link")
        s.addLayout(row(self.auto, None, self.choose))
        self.path = label("", "small")
        self.path.setFixedWidth(286)
        s.addWidget(self.path)
        self.show_path()
        self.download_btn = button("下载 PDF", self.get_paper, "link")
        self.open_btn = button("打开文件夹", self.open_folder, "link")
        self.original = button("原文 ↗", self.open_article, "link")
        s.addLayout(row(self.download_btn, self.original, None, self.open_btn))
        self.pdf_msg = label("个人进展不需要题目或 PDF。", "small", True)
        self.pdf_msg.setMinimumHeight(34)
        s.addWidget(self.pdf_msg)
        s.addStretch()
        self.tag = label("等待读取", "tag")
        p.addLayout(row(label("通知预览", "heading"), None, self.tag))
        p.addSpacing(3)
        p.addWidget(line())
        self.view = W.QTextEdit()
        self.view.setReadOnly(True)
        self.view.setTextInteractionFlags(C.Qt.TextSelectableByMouse | C.Qt.TextSelectableByKeyboard)
        self.view.setFocusPolicy(C.Qt.ClickFocus)
        p.addWidget(self.view, 1)
        p.addWidget(line())
        self.hint = label("", "small", True)
        self.copy = button("复制通知", self.copy_text, "primary")
        self.copy.setMinimumWidth(115)
        p.addLayout(row(self.hint, None, self.copy))
        self.status = label("", "small", True)
        self.status.setMinimumHeight(19)
        root.addWidget(self.status)
        self.day.dateChanged.connect(self.change_day)
        self.change_day()

    def selected(self):
        d = self.day.date()
        return date(d.year(), d.month(), d.day())

    def set_day(self, d):
        self.day.setDate(C.QDate(d.year, d.month, d.day))

    def show_path(self):
        full = str(self.folder)
        pretty = full.replace(str(Path.home()), "~", 1)
        self.path.setText(self.path.fontMetrics().elidedText(pretty, C.Qt.ElideMiddle, 283))
        self.path.setToolTip(full)

    def set_folder(self):
        path = W.QFileDialog.getExistingDirectory(self, "选择 PDF 下载文件夹",
                   self.folder if Path(self.folder).is_dir() else str(Path.home()))
        if path:
            self.folder = path
            self.settings.setValue("folder", path)
            self.show_path()
            self.saved = None
            self.pdf_msg.setText("已更改下载目录。")
            self.update_controls()

    def open_folder(self):
        try:
            Path(self.folder).mkdir(parents=True, exist_ok=True)
            G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(self.folder))
        except OSError:
            self.pdf_msg.setText("无法打开，请更改目录。")

    def open_sheet(self):
        if self.url:
            G.QDesktopServices.openUrl(C.QUrl(self.url))
        else:
            self.status.setText("请重新验证并保存腾讯文档链接。")

    def export_template(self):
        dest, _ = W.QFileDialog.getSaveFileName(
            self, "保存排期模板", str(Path.home() / "Ciallo-组会排期模板.xlsx"), "Excel (*.xlsx)")
        if not dest:
            return
        src = Path(__file__).resolve().parents[1]/"templates"/"ccnn-schedule.xlsx"
        try:
            if Path(dest).resolve() == src or not dest.lower().endswith(".xlsx"):
                raise OSError
            data = src.read_bytes()
            output = C.QSaveFile(dest)
            if not output.open(C.QIODevice.WriteOnly) or output.write(data) != len(data) or not output.commit():
                raise OSError
            self.status.setText("模板已保存到 " + dest)
        except OSError:
            self.status.setText("模板未保存，请检查 .xlsx 扩展名和目录权限。")

    def verify_sheet(self):
        value = self.link.text()
        self.status.setText("正在检查「汇报名单」的表头…")
        self.run_task("verify", lambda progress: verify(value, progress), self.save_sheet,
                      lambda error: self.status.setText(error + " 链接未变更。"))

    def save_sheet(self, result):
        url = result["url"]
        if self.url != url:
            self.settings.setValue("sheetURL", url)
            self.settings.sync()
            if self.settings.status() != C.QSettings.NoError:
                self.settings.setValue("sheetURL", self.url)
                self.status.setText("未能保存，请检查本机设置权限。")
                return
            self.url = url
            self.change_day()
        self.link.setText(url)
        self.status.setText("已验证并保存链接。")

    def open_article(self):
        if self.plan and self.plan.can_download:
            code = doi(self.plan.link)
            if code:
                G.QDesktopServices.openUrl(C.QUrl("https://doi.org/" + code))

    def set_tag(self, title, warn=False):
        self.tag.setObjectName("warning" if warn else "tag")
        self.tag.setText(title)
        self.tag.style().unpolish(self.tag)
        self.tag.style().polish(self.tag)

    def change_day(self):
        self.week.setText("周" + WEEKDAYS[self.selected().weekday()])
        self.plan = self.saved = None
        self.mode = ""
        self.num.clear()
        self.set_tag("等待读取")
        self.status.setText("选定日期后读取最新排期，或回放历史样例。软件不会发送消息。")
        self.pdf_msg.setText("个人进展不需要题目或 PDF。")
        self.render()

    def update_controls(self):
        locked = bool(self.busy)
        for w in [self.demo, self.day, self.read, self.choose, self.auto, self.link, self.template, self.save_link]:
            w.setEnabled(not locked)
        paper = bool(self.plan and self.plan.can_download)
        self.download_btn.setEnabled(paper and not locked)
        self.original.setEnabled(paper and bool(doi(self.plan.link)))
        self.copy.setEnabled(bool(self.current_text))
        self.read.setText("正在读取…" if self.busy == "sheet" else "读取腾讯文档并生成")
        self.download_btn.setText("下载中…" if self.busy == "pdf" else "打开 PDF" if self.saved else "下载 PDF")

    def render(self):
        self.current_text = ""
        self.hint.setText("仅复制文字，不自动发布")
        if not self.plan:
            self.view.setHtml('<p style="margin-top:112px;font-size:20px;color:#2a4a48" align="center"><b>选择一场组会</b></p>'
                 '<p style="color:#5c7674;font-size:14px" align="center">读取汇报名单和文献题目，生成可复制的通知。</p>'
                 '<p style="color:#5c7674;font-size:13px" align="center">点击右上角「回放 12 月 23 日」查看示例。</p>')
        elif self.plan.current.cancelled:
            self.view.setPlainText(day_text(self.plan.current.day) + " 已停会，无需生成通知。")
        else:
            try:
                self.current_text = notice(self.plan, self.num.text(), self.time.text(), self.room.currentText(), url=self.url)
            except InputError as err:
                self.view.setPlainText(str(err))
            if self.current_text:
                blocks = self.current_text.split("\n\n")
                parts = []
                for i, block in enumerate(blocks):
                    if block == "---":
                        parts.append('<p style="color:#82a49d;margin:7px 0">────────────</p>')
                        continue
                    size = 21 if i == 0 else 17 if i == 2 else 13 if block == self.url else 15
                    color = "#12695d" if block == self.url or i == 2 else "#19333a"
                    weight = 600 if i in (0,2) or block == "下次组会安排：" else 400
                    val = escape(block).replace("\n","<br>")
                    parts.append(f'<p style="font-size:{size}px;color:{color};font-weight:{weight};margin:10px 0">{val}</p>')
                self.view.setHtml("".join(parts))
                self.hint.setText("历史样例 · 含示例会议号" if self.mode == "example" else
                                  "会议号待补充 · 当前为草稿" if not self.num.text().strip() else "按微信纯文本格式复制")
        self.update_controls()

    def load_example(self):
        plan, number = example()
        self.set_day(plan.current.day)
        self.mode = "example"
        self.plan = plan
        self.saved = None
        self.num.setText(number)
        self.set_tag("历史样例 · 离线", True)
        self.status.setText("12 月 23 日的名单与题目取自腾讯文档，会议号来自历史通知。此回放不会提交预约。")
        self.pdf_msg.setText("样例默认不联网。可点击「下载 PDF」测试。")
        self.render()

    def run_task(self, kind, func, on_success, on_error):
        if self.busy:
            return
        self.busy = kind
        self.update_controls()
        job = Task(func, self)
        self.task = job
        job.status.connect(self.status.setText if kind in {"sheet","verify"} else self.pdf_msg.setText)
        job.success.connect(on_success)
        job.failure.connect(on_error)
        job.finished.connect(self.finish_task)
        job.start()

    def finish_task(self):
        old = self.busy
        self.busy = ""
        self.task.deleteLater()
        self.task = None
        self.update_controls()
        if self.close_when_done:
            self.close()
        elif old == "sheet" and self.plan and self.plan.can_download and self.auto.isChecked():
            self.get_paper()

    def sync(self):
        target = self.selected()
        if self.mode == "example":
            self.num.clear()
        self.mode = "online"
        self.plan = self.saved = None
        self.render()
        self.set_tag("正在读取")
        self.pdf_msg.setText("正在等待匹配结果…")
        self.status.setText("连接腾讯文档中…")
        self.run_task("sheet", lambda progress: online(target, progress, url=self.url), self.show_result, self.show_error)

    def show_result(self, plan):
        self.plan = plan
        self.set_tag("腾讯文档 · " + C.QTime.currentTime().toString("HH:mm"))
        self.status.setText("已读取最新排期。" + ("本次停会。" if plan.current.cancelled else "通知仅供复制。"))
        self.pdf_msg.setText("已匹配题目。" if plan.can_download else "本次无需下载 PDF。")
        self.render()

    def show_error(self, msg):
        self.set_tag("读取未完成", True)
        self.status.setText(msg)
        self.pdf_msg.setText("尚未获取汇报信息。")
        self.plan = None
        self.render()
        self.view.setPlainText(msg)

    def get_paper(self):
        if not self.plan or not self.plan.can_download or self.busy:
            return
        if self.saved and self.saved.is_file():
            G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(self.saved)))
            return
        plan, directory = self.plan, self.folder
        if plan.additional:
            self.run_task("pdf", lambda progress: collect(plan, lambda one: download(one, directory, progress)),
                          self.papers_done, self.pdf_msg.setText)
            return
        self.run_task("pdf", lambda progress: download(plan, directory, progress),
                      self.paper_done, self.pdf_msg.setText)

    def papers_done(self, rows):
        saved = sum(bool(row["file"]) for row in rows)
        self.pdf_msg.setText(f"已保存 {saved}/{len(rows)} 篇，请打开目录查看。")
        self.pdf_msg.setToolTip("\n".join(row["title"] + " · " + (row["error"] or row["kind"]) for row in rows))

    def paper_done(self, result):
        self.saved, kind = result
        self.pdf_msg.setText(kind + " · 已保存在指定目录。")
        self.pdf_msg.setToolTip(str(self.saved))

    def copy_text(self):
        if self.current_text:
            W.QApplication.clipboard().setText(self.current_text)
            self.status.setText("通知已复制。" + ("当前为历史样例。" if self.mode == "example" else
                                "请在发送前补充会议号。" if not self.num.text().strip() else ""))

    def closeEvent(self, event):
        if self.busy:
            self.close_when_done = True
            self.status.setText("正在完成当前操作，完成后将自动退出。")
            event.ignore()
            return
        if self.time.text().strip():
            self.settings.setValue("time", self.time.text().strip())
        place = self.room.currentText().strip()
        if place:
            self.settings.setValue("room", place)
            history = [place] + [self.room.itemText(i) for i in range(self.room.count())]
            self.settings.setValue("roomHistory", list(dict.fromkeys(history))[:30])
        self.settings.sync()
        event.accept()


def main():
    app = W.QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setWindowIcon(G.QIcon(str(ARTWORK)))
    app.setStyle("Fusion")
    win = Window()
    win.show()
    win.raise_()
    win.activateWindow()
    return app.exec() if hasattr(app, "exec") else app.exec_()
