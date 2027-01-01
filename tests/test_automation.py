"""Local scheduler integration, with synthetic pages and clocks only."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from unittest.mock import Mock,patch
from ccnn import automation as a,portal,rooms,video,sjtu
from ccnn.notice import InputError,Plan,Talk
from worker import handle

JAN=dict(begin="2027-01-01",end="2027-01-31",weekday=2,start="19:00",roomStart="19:00",
         roomEnd="21:00",purpose="ccnn 组会",room=True,video=True)
ID="001234567"

def term(**kw):
    t=a.spec(dict(JAN,**kw))
    if t["room"]:
        t["agreement"]=portal.RULE
    return t

def now(iso,hour=9):
    return datetime.fromisoformat(iso).replace(hour=hour,tzinfo=rooms.CHINA)

def plan(day):
    return Plan(Talk(day,"演示同学","个人进展"),None)


class Timing(unittest.TestCase):
    def test_new_year(self):
        out=a.preview(JAN,now("2026-12-30"))
        self.assertEqual(out["count"],4)
        self.assertEqual(out["next"],"2027-01-04")
        self.assertIn("12.08",out["dates"][0])
        self.assertIn("12.01",out["dates"][0])
        self.assertEqual(a.next_end(date(2027,12,31)),date(2028,1,31))
        self.assertEqual(a.next_end(date(2028,1,31)),date(2028,2,29))

    def test_different_horizon(self):
        e=a.events([term()])[-1]
        self.assertTrue(e.in_window("video",date(2026,12,1)))
        self.assertFalse(e.in_window("video",date(2026,11,30)))
        self.assertTrue(e.in_window("room",date(2026,12,29)))
        self.assertFalse(e.in_window("room",date(2026,12,28)))

    def test_partial_month(self):
        es=a.events([term(begin="2027-01-07",end="2027-01-20")])
        self.assertEqual([e.day.day for e in es],[13,20])

    def test_validation(self):
        for invalid in [dict(room=1),dict(weekday=9),dict(weekday=True),dict(start="24:00"),
                        dict(roomEnd="19:00"),dict(purpose=""),dict(end="2026-11-30"),
                        dict(end="2030-12-31"),dict(end="2027-01-03")]:
            with self.subTest(invalid=invalid), self.assertRaises(InputError):
                term(**invalid)

    def test_freeze_dates(self):
        cfg=term()
        cfg["dates"].append("2027-01-29")
        with self.assertRaises(InputError):
            a.events([cfg])
        with self.assertRaises(InputError):
            a.events([a.spec(JAN)])
        with self.assertRaises(InputError):
            a.events([dict(term(),agreement="旧版")])

    def test_new_semester(self):
        new=term(begin="2027-01-17",weekday=3,start="15:30",roomStart="14:30",roomEnd="17:00")
        es=a.events([term(),new])
        self.assertEqual([x.day.day for x in es],[6,13,21,28])
        self.assertEqual(es[1].time,"晚上 19:00-22:00")
        self.assertEqual(es[2].time,"15:30-18:30")
        self.assertEqual(es[2].slot("room").end,"17:00")
        self.assertEqual(es[2].slot("video").end,"18:30")

    def test_manual_authorization(self):
        with self.assertRaises(InputError):
            handle({"operation":"auto_run"})
        with self.assertRaises(InputError):
            handle({"operation":"auto_check_profile","profile":{}})

    def test_no_early_sheet(self):
        e=a.events([term()])[0]
        self.assertFalse(e.due(now("2027-01-03",23)))
        self.assertTrue(e.due(now("2027-01-04")))
        self.assertTrue(e.due(now("2027-01-06",18)))
        self.assertFalse(e.due(now("2027-01-06",19)))


class Page:
    def __init__(self,k):
        self.k=k
        self.items={}
        self.inspections=[]
        self.fills=[]
        self.writes=[]
        self.date_verified=True
        self.fail=False

    def inspect(self,s):
        self.inspections.append(s.key)
        state=self.items.get(s.key,"free")
        if self.k=="room":
            return state,"模拟结果"
        return state,"模拟结果",ID if state=="ours" else ""

    def prefill(self,s):
        self.fills.append(s.key)
        return "模拟预填"

    def submit(self,s):
        self.writes.append(s.key)
        if self.fail:
            raise TimeoutError
        self.items[s.key]="ours"


class Backend(a.Live):
    def __init__(self):
        super().__init__({},lambda:True)
        self.pages={k:Page(k) for k in a.SERVICES}
        self.trouble=set()
        self.connected=[]

    @contextmanager
    def connect(self,k,writing):
        self.connected.append((k,writing))
        if k in self.trouble:
            raise InputError("请重新登录")
        yield self.pages[k]


class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.store=a.Store(self.base)
        self.service=Backend()
        self.video=self.service.pages["video"]
        self.room=self.service.pages["room"]
        self.reader=Mock(side_effect=plan)
        self.fetch=Mock()
        self.fetch.side_effect=AssertionError("个人进展不能下载")
        self.month=term()
        self.short=term(end="2027-01-06")
        self.events=a.events([self.month])
        self.time=now("2026-12-30")
        for p in [patch.object(portal,"data_dir",return_value=self.base/"rooms"),
                  patch.object(sjtu,"root",return_value=self.base/"video"),
                  patch.object(rooms,"beijing",side_effect=lambda:self.time),
                  patch.object(video,"beijing",side_effect=lambda:self.time),
                  patch.object(portal,"site",side_effect=AssertionError("live campus")),
                  patch.object(sjtu,"session",side_effect=AssertionError("live cloud"))]:
            p.start()
            self.addCleanup(p.stop)

    def cycle(self,day,terms=None,hour=9):
        self.time=now(day,hour)
        worker=a.Cycle(self.store,self.service,self.time,str(self.base),True,self.reader,self.fetch)
        return worker.run(terms or [self.month])

    def draft(self):
        return self.store.inbox()["drafts"][0]

    def test_month_rollover_and_top_up(self):
        self.cycle("2026-11-30")
        self.assertFalse(self.service.connected)
        self.cycle("2026-12-01")
        self.assertEqual(len(self.video.writes),4)
        self.assertEqual(self.room.writes,[])
        self.cycle("2026-12-08")
        self.assertEqual(len(self.room.writes),1)
        self.cycle("2026-12-29")
        self.cycle("2026-12-30")
        self.assertEqual(len(self.video.writes),4)
        self.assertEqual(len(self.room.writes),4)
        self.assertFalse(self.reader.called)
        self.assertFalse(self.store.inbox()["drafts"])

    def test_existing_and_time_conflict(self):
        for e in self.events[:2]:
            self.video.items[e.slot("video").key]="ours"
        for e in self.events[:3]:
            self.room.items[e.slot("room").key]="ours"
        self.room.items[self.events[-1].slot("room").key]="busy"
        self.cycle("2026-12-30")
        self.assertEqual([w[1] for w in self.video.writes],["2027-01-20","2027-01-27"])
        self.assertFalse(self.room.writes)
        self.assertEqual(len(self.video.fills),2)

    def test_only_fourth_video_missing_repeated_runs(self):
        # All four room reservations and the first three online events predate activation.
        for e in self.events:
            self.room.items[e.slot("room").key]="ours"
        for e in self.events[:3]:
            self.video.items[e.slot("video").key]="ours"
        result=a.audit(JAN,self.time,self.service)
        self.assertEqual(sum("已核实" in line for line in result["lines"]),7)
        self.assertFalse(self.video.writes or self.room.writes)
        for day in ["2026-12-30","2026-12-30","2026-12-31","2027-01-01","2027-01-03"]:
            self.cycle(day)
        self.reader.assert_not_called()
        self.cycle("2027-01-04")
        self.cycle("2027-01-05")
        self.reader.assert_called_once_with(date(2027,1,6))
        self.assertEqual(self.video.writes,[self.events[-1].slot("video").key])
        self.assertFalse(self.room.writes or self.room.fills)
        self.assertIn(ID,self.draft()["text"])

    def test_two_days_and_wait(self):
        self.cycle("2026-12-30")
        self.cycle("2027-01-03")
        self.reader.assert_not_called()
        self.cycle("2027-01-04")
        self.cycle("2027-01-05")
        self.reader.assert_called_once_with(date(2027,1,6))
        draft=self.draft()
        self.assertIn("演示同学 个人进展",draft["text"])
        self.assertIn("会议密码：270106",draft["text"])
        self.assertIn("#腾讯会议："+ID,draft["text"])
        self.assertIn("19:00-22:00",draft["text"])
        self.assertIn("21:00",draft["note"])
        self.assertEqual(len(self.video.writes),4)
        self.fetch.assert_not_called()

    def test_reorder_at_read(self):
        self.cycle("2026-12-30")
        self.reader.side_effect=lambda d: Plan(Talk(d,"换人后","个人进展"),Talk(date(2027,1,20),"下次","文献汇报"))
        self.cycle("2027-01-04")
        self.assertIn("换人后",self.draft()["text"])
        self.assertIn("2027.01.20",self.draft()["text"])

    def test_stop_does_not_book_or_publish(self):
        self.reader.side_effect=lambda d: Plan(Talk(d,"","停会"),None)
        self.cycle("2027-01-04",[self.short])
        self.cycle("2027-01-05",[self.short])
        self.assertFalse(self.video.writes or self.room.writes or self.fetch.called)
        self.assertFalse(self.draft()["text"])
        self.assertEqual(self.draft()["status"],"停会")
        self.assertEqual(self.reader.call_count,1)

    def test_failed_read_no_bad_booking(self):
        self.reader.side_effect=InputError("缺少排期")
        self.cycle("2027-01-04",[self.short])
        self.assertFalse(self.video.writes or self.room.writes)
        self.assertEqual(self.draft()["text"],"")
        self.reader.side_effect=plan
        self.cycle("2027-01-05",[self.short])
        self.assertTrue(self.draft()["text"])
        self.assertEqual(self.reader.call_count,2)

    def test_pdf_failure_then_success(self):
        self.reader.side_effect=lambda d:Plan(Talk(d,"演示","文献汇报"),None,"Example Paper")
        self.fetch.side_effect=InputError("公开全文暂缺")
        self.cycle("2027-01-04",[self.short])
        self.assertIn("Example Paper",self.draft()["text"])
        self.assertIn("暂缺",self.draft()["note"])
        path=self.base/"stub.pdf"
        path.write_bytes(b"placeholder")
        self.fetch.side_effect=None
        self.fetch.return_value=(path,"模拟")
        self.cycle("2027-01-05",[self.short])
        self.cycle("2027-01-06",[self.short])
        self.assertEqual(self.reader.call_count,1)
        self.assertEqual(self.fetch.call_count,2)
        self.assertEqual(self.draft()["pdf"],str(path))

    def test_failed_room_does_not_stop_video(self):
        self.service.trouble.add("room")
        self.cycle("2027-01-04",[self.short])
        self.assertEqual(len(self.video.writes),1)
        self.assertIn("线下参会地点：待确认",self.draft()["text"])
        self.assertEqual(self.draft()["status"],"待核对")
        self.assertIn("请重新登录",self.store.inbox()["runs"][0]["details"])
        self.service.trouble.clear()
        self.cycle("2027-01-05",[self.short])
        self.assertIn("王克桢楼1701",self.draft()["text"])
        self.assertEqual(self.reader.call_count,1)

    def test_unknown_receipt_never_reposts(self):
        self.video.fail=True
        self.cycle("2026-12-30")
        self.assertEqual(len(self.video.writes),1)
        self.video.fail=False
        self.cycle("2026-12-31")
        self.cycle("2027-01-01")
        self.assertEqual(self.video.writes.count(self.events[0].slot("video").key),1)
        self.assertEqual(len(self.room.writes),4)

    def test_manual_and_auto_share_guard(self):
        first=self.events[0]
        self.assertTrue(rooms.Journal().claim(first.slot("room")))
        self.assertTrue(video.VideoLog().claim(first.slot("video")))
        self.cycle("2026-12-30",[self.short])
        self.assertFalse(self.room.writes or self.video.writes)

    def test_notice_only(self):
        self.cycle("2027-01-04",[term(room=False,video=False)])
        self.assertFalse(self.service.connected)
        self.assertIn("待补充",self.draft()["text"])

    def test_today_is_read_only_and_catches_up(self):
        self.cycle("2027-01-06",[self.short],hour=16)
        self.assertTrue(self.draft()["text"])
        self.assertFalse(self.video.writes or self.room.writes)
        self.cycle("2027-01-06",[self.short],hour=19)
        self.assertEqual(self.reader.call_count,1)

    def test_audit_is_read_only(self):
        out=a.audit(JAN,self.time,self.service)
        self.assertEqual(len(out["lines"]),8)
        self.assertFalse(self.video.writes or self.room.writes or self.video.fills or self.room.fills)
        self.assertTrue(all(not write for _,write in self.service.connected))

    def test_audit_lists_only_matched_meeting_numbers(self):
        self.video.items[self.events[0].slot("video").key]="ours"
        self.video.items[self.events[1].slot("video").key]="pending"
        lines=a.audit(JAN,self.time,self.service)["lines"]
        self.assertIn("会议号 "+ID,lines[0])
        self.assertFalse(any("会议号" in row for row in lines[1:]))
        self.assertFalse(self.video.writes or self.room.writes)

    def test_missing_room_does_not_claim_a_reserved_end_time(self):
        self.service.trouble.add("room")
        self.cycle("2027-01-04",[self.short])
        self.assertIn("1701 尚未核实",self.draft()["note"])
        self.assertNotIn("已订至",self.draft()["note"])

    def test_pause_before_submit(self):
        active=Mock(side_effect=[True,True,False])
        self.service.active=active
        self.cycle("2026-12-30",[term(room=False,end="2027-01-06")])
        self.assertFalse(self.video.writes)

    def test_interrupted_configuration(self):
        g=a.SubmitGuard(self.video,lambda:False)
        with self.assertRaises(InputError):
            g.submit(self.events[0].slot("video"))
        self.assertFalse(self.video.writes)

    def test_process_lock(self):
        with a.exclusive(self.base):
            with self.assertRaises(InputError):
                with a.exclusive(self.base):
                    self.fail("two simultaneous runs")

    def test_webkit_tick_respects_each_platform_authorization(self):
        # Run the real ledger and scheduler against simulated pages only.
        cfg=dict(enabled=True,revision="active",hour=9,
                 terms=[term(room=False,video=True,monitor=["room"])])
        (self.base/"plan.json").write_text(a.encode(cfg))
        with patch.dict("os.environ",CIALLO_WEBKIT="1"):
            def tick(revision):
                return a.tick(dict(operation="auto_tick",revision=revision),self.base,self.time,
                              factory=lambda *_:self.service)
            self.assertTrue(tick("stale")["skipped"])
            self.assertFalse(self.service.connected)
            self.assertIn("lines",tick("active"))
            self.assertTrue(tick("active")["skipped"])
        self.assertIn(("room",False),self.service.connected)
        self.assertFalse(self.room.writes)
        self.assertEqual(len(self.video.writes),4)

    def test_tick_gate_and_single_daily_run(self):
        data={"operation":"auto_tick","revision":"test"}
        cfg={"enabled":True,"revision":"test","hour":9,"terms":[self.month]}
        path=self.base/"plan.json"
        def run(hour,req=data):
            self.time=now("2026-12-30",hour)
            return a.tick(req,self.base,self.time,factory=lambda *_:self.service)
        self.assertTrue(run(10)["skipped"])
        path.write_text(a.encode(cfg))
        self.assertTrue(run(8)["skipped"])
        self.assertTrue(run(9,dict(data,revision="old"))["skipped"])
        self.assertFalse(self.service.connected)
        self.assertIn("lines",run(10))
        self.assertTrue(run(12)["skipped"])
        self.assertIn("lines",run(13,dict(data,operation="auto_run",confirmed=True)))
        self.assertEqual(len(self.video.writes),4)
        cfg["enabled"]=False
        path.write_text(a.encode(cfg))
        self.assertTrue(run(14)["skipped"])
        self.assertEqual(len(self.store.inbox()["runs"]),2)

    def test_cached_number_offline_flagged_not_mistaken_for_posted(self):
        self.cycle("2026-12-30",[self.short])
        self.service.trouble.add("video")
        report=self.cycle("2027-01-04",[self.short])
        self.assertTrue(report["warnings"])
        self.assertTrue(report["changed"])
        self.assertIn("上次核实",self.draft()["note"])
        self.assertIn(ID,self.draft()["text"])
        self.assertNotIn("会议密码",self.draft()["text"])
        self.service.trouble.clear()
        self.cycle("2027-01-05",[self.short])
        self.assertIn("会议密码：270106",self.draft()["text"])
        self.assertNotIn("上次核实",self.draft()["note"])

    def test_one_notification_after_successful_run(self):
        a1=self.cycle("2027-01-04",[self.short])
        a2=self.cycle("2027-01-05",[self.short])
        self.assertTrue(a1["changed"])
        self.assertFalse(a2["changed"])

    def test_login_failure_contains_no_contact_or_session_dump(self):
        self.service.checked=Mock(side_effect=RuntimeError("simulated private field"))
        self.cycle("2027-01-04",[self.short])
        self.assertNotIn("simulated private field",a.encode(self.store.inbox()))

    def test_december_example(self):
        from ccnn.sheet import example
        actual,_=example()
        self.reader.side_effect=lambda d:actual
        self.fetch.side_effect=InputError("模拟网络不可用")
        self.cycle("2026-12-21",[term(begin="2026-12-23",end="2026-12-23")])
        self.assertIn("2026.12.23（周三）",self.draft()["text"])
        self.assertIn("Meta–decision-making in hierarchical planning",self.draft()["text"])
        self.assertIn("示例同学乙 文献汇报",self.draft()["text"])
        self.assertIn("会议密码：261223",self.draft()["text"])
        self.assertEqual(self.fetch.call_count,1)

    def test_watch_does_not_require_agreement_or_contact(self):
        t=a.spec(dict(JAN,watch=True))
        self.assertTrue(a.events([t])[0].term["watch"])
        with self.assertRaises(InputError):
            a.spec(dict(JAN,watch="yes"))
        self.service.profile=None
        self.cycle("2026-12-30",[t])
        self.assertEqual(len(self.video.inspections),4)
        self.assertEqual(len(self.room.inspections),4)
        self.assertTrue(all(not write for _,write in self.service.connected))
        self.assertFalse(self.video.writes or self.video.fills or self.room.writes or self.room.fills)
        self.reader.assert_not_called()

    def test_read_only_is_checked_again_at_point_of_booking(self):
        e=a.events([term(watch=True)])[0]
        for k,p in self.service.pages.items():
            self.assertEqual(self.service.checked(p,k,e,True),"free")
            self.assertFalse(p.writes or p.fills)

    def test_watch_checks_new_external_bookings_and_password(self):
        t=a.spec(dict(JAN,watch=True))
        self.cycle("2026-12-30",[t])
        for k,p in self.service.pages.items():
            p.items[self.events[0].slot(k).key]="ours"
        self.cycle("2027-01-04",[t])
        self.assertIn(ID,self.draft()["text"])
        self.assertIn("270106",self.draft()["text"])
        self.assertIn("王克桢楼1701",self.draft()["text"])
        self.assertFalse(self.room.writes or self.video.writes)
        self.assertFalse(self.room.fills or self.video.fills)

    def test_watch_missing_slot_is_not_auto_reserved(self):
        self.cycle("2027-01-04",[term(watch=True)])
        self.assertFalse(self.room.writes or self.video.writes)
        self.assertEqual(self.draft()["status"],"待核对")
        self.assertIn("待确认",self.draft()["text"])
        self.assertNotIn("会议密码",self.draft()["text"])
        self.assertNotIn("已订至",self.draft()["note"])

    def test_matching_preexisting_room_without_unlocked_keychain(self):
        with patch.object(portal,"site") as site,patch.object(portal,"authenticated",return_value=True),patch.object(portal,"Portal",return_value=self.room):
            site.return_value.__enter__.return_value=object()
            real=a.Live(None,lambda:True)
            self.room.items[self.events[0].slot("room").key]="ours"
            job=a.Cycle(self.store,real,self.time,reader=self.reader)
            job.run([term(video=False)])
            self.assertEqual(job.results[("room","2027-01-06")],"ours")
            self.assertFalse(self.room.fills or self.room.writes)
            self.assertIn("钥匙串","".join(job.lines))

    def test_watch_login_failure_is_specific(self):
        self.service.trouble={"room","video"}
        output=self.cycle("2027-01-04",[term(watch=True)])
        self.assertEqual(set(output["needs_login"]),{"video","room"})
        self.assertTrue(self.draft()["text"])
        self.assertFalse(self.room.writes or self.video.writes)

    def refresh(self,day="2027-01-06",revision="test",hour=9,when="2027-01-04"):
        self.time=now(when,hour)
        def runner(*args):
            return a.Cycle(*args,reader=self.reader,fetch=self.fetch)
        return a.tick(dict(operation="auto_refresh",revision=revision,day=day),self.base,self.time,
                      factory=lambda *_:self.service,runner=runner)

    def save_plan(self):
        (self.base/"plan.json").write_text(a.encode(dict(enabled=True,revision="test",hour=9,terms=[self.month])))

    def test_recheck_changes_speaker_then_cancellation_without_submit(self):
        self.save_plan()
        self.cycle("2027-01-04",[term(watch=True)])
        self.reader.side_effect=lambda d:Plan(Talk(d,"改后同学","个人进展"),None)
        self.refresh()
        self.assertIn("改后同学",self.draft()["text"])
        self.reader.side_effect=lambda d:Plan(Talk(d,"","停会"),None)
        self.refresh()
        self.assertEqual(self.draft()["status"],"停会")
        self.assertFalse(self.draft()["text"])
        self.assertFalse(self.room.writes or self.video.writes or self.room.fills or self.video.fills)
        self.cycle("2027-01-05",[term(watch=True)])
        self.assertEqual(self.reader.call_count,3)

    def test_manual_refresh_recovery_and_no_early_read(self):
        self.save_plan()
        for args in [dict(day="2027-01-13"),dict(day="2027-01-07"),dict(when="2027-01-06",hour=19)]:
            with self.assertRaises(InputError):self.refresh(**args)
        self.reader.assert_not_called()
        self.cycle("2027-01-04",[term(watch=True)])
        old=self.draft()["text"]
        self.reader.side_effect=InputError("网络暂时不可用")
        self.refresh()
        self.assertFalse(self.draft()["text"])
        self.reader.side_effect=plan
        self.refresh()
        self.assertEqual(self.draft()["text"],old)
        self.assertFalse(self.room.writes or self.video.writes)

    def test_refresh_cannot_enable_or_consume_daily_run(self):
        self.save_plan()
        self.assertTrue(self.refresh(revision="stale")["skipped"])
        self.assertFalse(self.service.connected)
        self.cycle("2027-01-04",[term(watch=True)])
        self.refresh()
        self.assertFalse(self.store.get("daily:test")[1])
        self.assertFalse(self.room.writes or self.video.writes)

    def test_pending_slot_not_rebooked_when_free_again(self):
        s=self.events[0].slot("video")
        self.video.items[s.key]="pending"
        t=term(room=False)
        self.cycle("2026-12-30",[t])
        self.video.items.pop(s.key)
        self.cycle("2026-12-31",[t])
        self.cycle("2027-01-01",[t])
        self.assertNotIn(s.key,self.video.writes)

    def test_unverified_cache_is_not_described_as_live(self):
        self.cycle("2026-12-30")
        self.cycle("2027-01-04",[term(room=False,video=False)])
        self.assertEqual(self.draft()["status"],"待核对")
        self.assertIn("本机",self.draft()["note"])
        self.assertNotIn("会议密码",self.draft()["text"])

    def test_audit_caches_verified_id_without_issuing_a_ticket(self):
        e=self.events[0]
        key=e.slot("video").key
        self.video.items[key]="ours"
        a.audit(JAN,self.time,self.service)
        self.assertEqual(self.service.verified(e),(ID,True))
        log=video.VideoLog()
        self.assertFalse(log.lookup(e.slot("video")))
        with log.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM reviews").fetchone()[0],0)
        self.service.trouble.add("video")
        self.cycle("2027-01-04",[term(watch=True)])
        self.assertIn(ID,self.draft()["text"])
        self.assertIn("本机",self.draft()["note"])
        self.assertNotIn("会议密码",self.draft()["text"])
        self.service.trouble.clear()
        self.video.items.clear()
        a.audit(JAN,self.time,self.service)
        self.assertEqual(self.service.verified(e),("",False))

    def test_failed_refresh_can_recover_automatically(self):
        self.save_plan()
        self.cycle("2027-01-04",[term(watch=True)])
        old=self.draft()["text"]
        self.reader.side_effect=InputError("临时失败")
        self.refresh()
        self.reader.side_effect=plan
        self.cycle("2027-01-05",[term(watch=True)])
        self.assertEqual(self.draft()["text"],old)
        self.assertFalse(self.video.writes or self.room.writes)

    def test_downloaded_paper_does_not_trigger_another_notice(self):
        self.reader.side_effect=lambda d:Plan(Talk(d,"同学","文献汇报"),None,"A paper")
        path=self.base/"paper.pdf"
        path.write_bytes(b"example")
        self.fetch.side_effect=None
        self.fetch.return_value=(path,"公开全文")
        self.assertTrue(self.cycle("2027-01-04",[self.short])["changed"])
        self.assertFalse(self.cycle("2027-01-05",[self.short])["changed"])
        self.assertEqual(self.fetch.call_count,1)

    def test_recheck_progress_after_paper_does_not_retain_attachment(self):
        self.save_plan()
        self.reader.side_effect=lambda d:Plan(Talk(d,"同学","文献汇报"),None,"Old paper")
        path=self.base/"paper.pdf"
        path.write_bytes(b"example")
        self.fetch.side_effect=None
        self.fetch.return_value=(path,"公开全文")
        self.cycle("2027-01-04",[term(watch=True)])
        self.reader.side_effect=plan
        self.refresh()
        self.assertEqual(self.draft()["pdf"],"")
        self.assertNotIn("Old paper",self.draft()["text"])
        self.assertEqual(self.fetch.call_count,1)
        self.assertTrue(path.exists())

    def test_offline_diagnostic_does_not_access_live_services(self):
        from ccnn.selftest import simulation
        with patch.object(a.Live,"connect",side_effect=AssertionError("live")):
            self.assertTrue(simulation())
        self.assertFalse(self.store.inbox()["runs"])
