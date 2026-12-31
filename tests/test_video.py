"""Synthetic SJTU records and isolated storage, without network or real user data."""
from datetime import date,datetime
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch,Mock
from ccnn import sjtu,video
from ccnn.notice import InputError,Plan,Talk
from ccnn.rooms import CHINA
from worker import handle

NOW=datetime(2026,12,30,17,tzinfo=CHINA)
CFG=dict(month="2027-01",weekday=2,start="19:00",purpose="ccnn 组会")
SLOTS=video.slots(CFG)
DAYS=[s.day.isoformat() for s in SLOTS]
NUMBER="001234567"
EVENT=dict(when="2027-01-06 19:00",duration="3小时",title="CCNN组会",
           state="批准",group="腾讯会议（300人）",number="会议号：001 234 567")


class Parse(TestCase):
    def test_clock(self):
        self.assertEqual(video.span("19:00"),("19:00","22:00"))
        self.assertEqual(video.span("12:30"),("12:30","15:30"))
        for start in ["21:00","19:15","25:30","19"]:
            with self.assertRaises(InputError):
                video.span(start)

    def test_slots(self):
        self.assertEqual([s.day.day for s in SLOTS],[6,13,20,27])
        self.assertTrue(all(s.end=="22:00" for s in SLOTS))
        for change in [dict(month="2027-13"),dict(weekday=-1),dict(weekday=True),dict(purpose="\n")]:
            with self.assertRaises(InputError):
                video.slots(dict(CFG,**change))

    def test_number(self):
        for v in ["001-234-567","会议号：001 234 567","腾讯会议：001234567\n密码：123456","001234567\n主持密码：000000"]:
            self.assertEqual(sjtu.number_from(v),NUMBER)
        for v in ["密码：123456","123456","00012","主持密码：001234567","https://example.invalid/001234567","电话：001234567"]:
            self.assertFalse(sjtu.number_from(v))
        with self.assertRaises(InputError):
            sjtu.number_from("001234567\n123456789")

    def test_duration(self):
        for value in ["3 小时","3.0小时","180分钟","3h","03:00:00"]:
            self.assertEqual(sjtu.duration_minutes(value),180)
        self.assertEqual(sjtu.duration_minutes("2小时30分钟"),150)
        with self.assertRaises(InputError):
            sjtu.duration_minutes("不明")

    def test_range(self):
        self.assertTrue(sjtu.within_range("2027-01-06 19:00","2027-01-06 22:00",SLOTS[0]))
        self.assertFalse(sjtu.within_range("2027-01-06 00:00","2027-01-06 21:59",SLOTS[0]))

    def test_headers(self):
        columns=sjtu.index_columns(["","#","时间","时长","会议主题","主持人","会议室组","状态","会议信息","操作"])
        self.assertEqual(columns["number"],8)
        with self.assertRaises(InputError):
            sjtu.index_columns(["#","状态"])

    def test_portal_guard(self):
        self.assertTrue(sjtu.trusted(sjtu.HOME))
        for url in ["http://meeting.sjtu.edu.cn/","https://meeting.sjtu.edu.cn.example.invalid/","javascript:void(0)"]:
            self.assertFalse(sjtu.trusted(url))

    def test_classify(self):
        self.assertEqual(sjtu.classify(SLOTS[0],[EVENT])[2],NUMBER)
        for state,change in [("free",dict(state="已取消")),("pending",dict(state="审批中")),
                 ("busy",dict(duration="2小时")),("review",dict(group="其他会议")),
                 ("busy",dict(title="别的会议")),("free",dict(when="2027-01-06 16:00")),
                 ("free",dict(when="2027-01-06 22:00")),("pending",dict(number="")),
                 ("review",dict(state="未知"))]:
            r=sjtu.classify(SLOTS[0],[dict(EVENT,**change)])
            self.assertEqual(r[0],state)
            self.assertFalse(r[2])
        self.assertEqual(sjtu.classify(SLOTS[0],[EVENT,EVENT])[0],"review")


class Fake:
    def __init__(self):
        self.events={}
        self.fills=[]
        self.sent=[]
        self.next=("ours","模拟成功",NUMBER)

    def inspect(self,s):
        return self.events.get(s.day,("free","模拟可订",""))

    def prefill(self,s):
        self.fills.append(s.day)
        return "已预填，未提交"

    def submit(self,s):
        self.sent.append(s.day)
        if not self.next:
            raise TimeoutError
        self.events[s.day]=self.next


class Batch(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in [patch.object(sjtu,"root",return_value=Path(tmp.name)), patch.object(video,"beijing",return_value=NOW)]:
            p.start()
            self.addCleanup(p.stop)
        self.log=video.VideoLog()
        self.service=Fake()

    def request(self,op,**kw):
        data=dict(CFG,operation="video_"+op)
        data.update(kw)
        return video.run(data,self.service if op!="plan" else None,self.log)

    def test_preview(self):
        self.assertFalse(self.request("plan")["token"])
        self.assertTrue(self.request("check")["token"])
        out=self.request("prefill",selected=DAYS[:1])
        self.assertIn("未提交",out["message"])
        self.assertEqual(self.service.fills,[SLOTS[0].day])
        self.assertFalse(self.service.sent)
        with self.assertRaises(InputError):
            self.request("prefill",selected=DAYS)

    def test_cannot_submit_without_matching_confirmation(self):
        t=self.request("check")["token"]
        for override in [dict(start="18:30"),dict(confirmed=False),dict(purpose="其他会议"),
                         dict(token=""),dict(selected=DAYS+DAYS),dict(selected=["2027-02-03"])]:
            opts=dict(token=t,selected=DAYS,confirmed=True)
            opts.update(override)
            with self.assertRaises(InputError):
                self.request("book",**opts)
        self.assertFalse(self.service.sent)

    def test_selective_and_replay(self):
        t=self.request("check")["token"]
        self.service.events[SLOTS[0].day]=("busy","有冲突","")
        out=self.request("book",token=t,selected=DAYS[:2],confirmed=True)
        self.assertEqual(self.service.sent,[SLOTS[1].day])
        self.assertEqual(out["rows"][1]["number"],NUMBER)
        with self.assertRaises(InputError):
            self.request("book",token=t,selected=DAYS[:2],confirmed=True)
        self.assertEqual(self.request("plan")["rows"][1]["number"],NUMBER)

    def test_ambiguous_stops_batch(self):
        t=self.request("check")["token"]
        self.service.next=None
        result=self.request("book",token=t,selected=DAYS,confirmed=True)
        self.assertEqual(self.service.sent,[SLOTS[0].day])
        self.assertEqual(result["rows"][0]["code"],"unknown")
        self.assertEqual(self.request("check")["rows"][0]["code"],"review")

    def test_pending_backfill(self):
        self.service.events[SLOTS[0].day]=("pending","未批准","")
        self.assertFalse(self.request("check")["rows"][0]["number"])
        self.service.events[SLOTS[0].day]=("ours","已有",NUMBER)
        self.assertEqual(self.request("check")["rows"][0]["number"],NUMBER)
        self.assertFalse(self.service.sent)

    def test_cancel_clears_cache(self):
        self.log.update(SLOTS[0],"ours","模拟",NUMBER)
        self.assertEqual(self.request("check")["rows"][0]["code"],"review")
        self.assertFalse(self.log.find(SLOTS[0].day,"19:00","22:00"))

    def test_correct_day_and_time_only(self):
        self.log.update(SLOTS[0],"ours","模拟",NUMBER)
        self.assertEqual(self.log.match(DAYS[0],"晚上 19:00–22:00","CCNN组会"),NUMBER)
        for when,t,title in [(DAYS[0],"19:00-21:00","ccnn组会"),(DAYS[1],"19:00-22:00","ccnn组会"),
                            (DAYS[0],"19:00-22:00","别的会议"),(DAYS[0],"18:30-21:30","ccnn组会")]:
            self.assertFalse(self.log.match(when,t,title))

    def test_notice_integration(self):
        self.log.update(SLOTS[0],"ours","模拟",NUMBER)
        cfg=dict(operation="read",day=DAYS[0],time="晚上 19:00-22:00",room="1701")
        plan=Plan(Talk(SLOTS[0].day,"演示","个人进展"),None)
        with patch("worker.online",return_value=plan):
            r=handle(cfg)
            self.assertIn("#腾讯会议："+NUMBER,r["text"])
            self.assertTrue(r["auto_number"])
            self.assertFalse(r["paper"])
            self.assertEqual(handle(dict(cfg,number="123456789"))["number"],"123456789")
        with patch("worker.online",return_value=Plan(Talk(SLOTS[0].day,"","停会"),None)):
            self.assertFalse(handle(cfg)["number"])

    def test_service_cookie_scope(self):
        for name in ["jaccount.sjtu.edu.cn",".sjtu.edu.cn","example.invalid"]:
            self.assertFalse(sjtu._meeting_cookie(dict(domain=name,expires=-1)))
        self.assertTrue(sjtu._meeting_cookie(dict(domain="meeting.sjtu.edu.cn",expires=-1)))

    def test_date_password_format(self):
        self.assertEqual(sjtu.date_code(date(2026,12,30)),"261230")
        self.assertEqual(sjtu.date_code(date(2027,1,6)),"270106")
        self.assertEqual(sjtu.date_code(date(2027,1,13)),"270113")
        self.assertTrue(sjtu.matches_date_code("会议号:001234567\n密码:270113",SLOTS[1].day))
        for field in ["密码:270112","主持密码:270113","密码:2701137","密码:270113\n密码:270114","无密码"]:
            self.assertFalse(sjtu.matches_date_code(field,SLOTS[1].day))

    def test_only_verified_code_in_notice(self):
        cfg=dict(operation="read",day=DAYS[1],time="晚上 19:00-22:00",room="1701")
        plan=Plan(Talk(SLOTS[1].day,"演示","个人进展"),None)
        with patch("worker.online",return_value=plan):
            self.log.update(SLOTS[1],"ours","模拟",NUMBER,True)
            self.assertIn("会议密码：270113",handle(cfg)["text"])
            self.assertNotIn("会议密码",handle(dict(cfg,number="123456789"))["text"])
            self.assertNotIn("会议密码",handle(dict(cfg,time="18:00-21:00",number=NUMBER))["text"])
            self.log.update(SLOTS[1],"ours","模拟",NUMBER,False)
            self.assertNotIn("会议密码",handle(cfg)["text"])
