import json
from unittest.mock import patch
from test_automation import JAN, now, term, a, InputError, ID


import test_automation as fixture
import unittest

class Dashboard(unittest.TestCase):
    setUp = fixture.Integration.setUp
    cycle = fixture.Integration.cycle
    draft = fixture.Integration.draft
    def test_mixed_writes_only_selected_platform(self):
        for write, other in (("video", "room"), ("room", "video")):
            with self.subTest(write):
                day="2027-01-06" if write=="video" else "2027-01-13"
                t=term(**{other:False}, monitor=[other], begin=day, end=day)
                e=a.events([t])[0]
                self.assertFalse(a.writes(t,other))
                self.assertTrue(a.checks(t,other))
                self.assertTrue(a.writes(t,write))
                self.assertEqual(self.service.checked(self.service.pages[other],other,e,True),"free")
                self.assertFalse(self.service.pages[other].writes)
                self.cycle("2026-12-31",[t])
                self.assertEqual(len(self.service.pages[write].writes),1)
                self.assertFalse(self.service.pages[other].writes)
                self.assertIn((other,False), self.service.connected)
                self.service.pages[write].writes.clear()

    def test_mixed_invalid(self):
        for bad in ("video",None,["room"],[1],["bad"]):
            with self.assertRaises(InputError):
                a.spec(dict(JAN,monitor=bad))
        self.assertTrue(a.events([a.spec(dict(JAN,room=False,monitor=["room"]))]))
        self.assertFalse(a.writes(dict(JAN,watch=True),"room"))

    def test_mixed_read_still_used_in_notice(self):
        t=term(room=False,monitor=["room"],end="2027-01-06")
        self.room.items[self.events[0].slot("room").key]="ours"
        self.cycle("2027-01-04",[t])
        self.assertIn("王克桢楼1701", self.draft()["text"])
        self.assertIn(ID,self.draft()["text"])
        self.assertFalse(self.room.writes)
        self.assertEqual(len(self.video.writes),1)

    def test_existing_trial_and_sessions(self):
        t=term(begin="2027-01-06",end="2027-01-06",watch=True)
        (self.base/"plan.json").write_text(json.dumps(dict(enabled=True,terms=[t])))
        self.service.trouble={"video","room"}
        self.cycle("2026-12-31",[t])
        with patch.object(a.Live,"connect",side_effect=AssertionError):
            out=a.dashboard(self.base,now("2026-12-31"))
        self.assertEqual(out["activeDays"],["2027-01-06"])
        self.assertEqual(out["upcoming"][0]["noticeDay"],"2027-01-04")
        self.assertEqual(out["sessions"]["video"]["state"],"login")
        self.assertEqual(out["sessions"]["room"]["state"],"login")
        self.reader.assert_not_called()
        self.cycle("2027-01-04",[t])
        d=a.dashboard(self.base,now("2027-01-04"))["drafts"][0]
        self.assertFalse(d["paper"])
        self.assertIn("个人进展",d["text"])
        self.assertTrue(d["plan"])
        self.assertFalse(self.video.writes or self.room.writes)
        t["start"]="18:00"
        (self.base/"plan.json").write_text(json.dumps(dict(enabled=True,terms=[t])))
        self.assertFalse(a.dashboard(self.base,now("2027-01-04"))["drafts"][0]["text"])

    def test_generate_one_is_always_read_only_and_date_bound(self):
        (self.base/"plan.json").write_text(a.encode(dict(enabled=True,revision="test",hour=9,terms=[self.month])))
        request = dict(operation="auto_generate", revision="test", day="2027-01-06",confirmed=True)
        def cycle(*args):
            return a.Cycle(*args,reader=self.reader,fetch=self.fetch)
        def run(day):
            self.time=now(day)
            return a.tick(request,self.base,self.time,factory=lambda *_:self.service,runner=cycle)
        with self.assertRaises(InputError):
            run("2027-01-03")
        self.assertFalse(self.reader.called)
        run("2027-01-04")
        self.assertEqual(self.reader.call_count,1)
        self.assertEqual(len(self.video.inspections),1)
        self.assertEqual(len(self.room.inspections),1)
        self.assertFalse(self.video.writes or self.room.writes or self.video.fills or self.room.fills)
        self.assertTrue(self.draft()["text"])
        self.assertFalse(self.store.get("daily:test")[1])
        with self.assertRaises(InputError):
            run("2027-01-07")

    def test_all_permission_pairs(self):
        import itertools
        for v,r in itertools.product(range(3),repeat=2):
            with self.subTest(video=v,room=r):
                watch=2 not in (v,r)
                auth=1 if watch else 2
                monitor=[k for k,mode in zip(("video","room"),(v,r)) if mode==1 and not watch]
                t=term(video=v==auth,room=r==auth,watch=watch,monitor=monitor)
                normalized=a.events([t])[0].term
                for k,mode in zip(("video","room"),(v,r)):
                    self.assertEqual(a.checks(normalized,k),mode>0)
                    self.assertEqual(a.writes(normalized,k),mode==2)
                    if mode!=2:
                        self.assertFalse(normalized[k] and not normalized["watch"])

    def test_login_banner_handles_previous_client(self):
        self.store.report("2026-12-31 14:09","有事项待核对",[
            "云视频  交大登录未完成或已失效，请点「登录交大」重新认证。",
            "1701  请在会议室预约窗口重新登录。"])
        out=a.dashboard(self.base,now("2026-12-31"))
        self.assertEqual({k:v["state"] for k,v in out["sessions"].items()},dict(video="login",room="login"))
        self.store.report("2027-01-04 09:00","有事项待核对",[
            "2027-01-06  1701  已核实",
            "2027-01-06  待核对  登录或网络异常，仅使用本机上次核实的号码，请复核 · 1701 已订至 21:00"])
        new=a.dashboard(self.base,now("2027-01-04"))
        self.assertEqual(new["sessions"]["room"]["state"],"checked")
        self.assertEqual(new["sessions"]["video"]["state"],"login")

    def test_cached_password_is_hidden_in_disconnected_manual_draft(self):
        from worker import handle
        self.cycle("2026-12-31",[self.short])
        args=dict(operation="read",day="2027-01-06",time="晚上 19:00-22:00",room="1701")
        with patch("worker.online",side_effect=lambda day, **kw: self.reader(day)):
            self.assertIn("会议密码：270106",handle(args)["text"])
            self.assertNotIn("会议密码",handle(dict(args,uncertain=True))["text"])
