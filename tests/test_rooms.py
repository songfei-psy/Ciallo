"""Offline tests. Real campus pages, the user profile and contact data are never used."""
import json
import tempfile
import unittest
from contextlib import nullcontext
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch, Mock
from ccnn import portal, rooms
from ccnn.notice import InputError
from worker import handle

NOW = datetime(2026, 12, 30, 16, 0, tzinfo=rooms.CHINA)
CFG = dict(month="2027-01", weekday=2, start="19:00", end="21:00", room="1701", purpose="ccnn 组会")
PROFILE = dict(contact="测试人员", card="0"*10, phone="0"*11, email="test@example.invalid",
               detail="仅用于模拟测试")
DAYS = ["2027-01-%02d" % d for d in (6, 13, 20, 27)]


class Schedule(unittest.TestCase):
    def test_next_year(self):
        slots = rooms.slots(CFG)
        self.assertEqual([x.day.isoformat() for x in slots], DAYS)
        self.assertEqual(slots[0].key, ("1701", DAYS[0], "19:00", "21:00"))
        self.assertEqual(slots[-1].row("free")["weekday"], "周三")

    def test_leap_year(self):
        cfg = dict(CFG, month="2028-02", weekday=1, start="17:30")
        self.assertEqual([x.day.day for x in rooms.slots(cfg)], [1, 8, 15, 22, 29])

    def test_reject_invalid(self):
        for invalid in (dict(month="2027-00"),dict(month="2027-13"),dict(weekday=7),
                        dict(start="21:00"),dict(start="19:15"),dict(end="22:30"),
                        dict(start="07:30"),dict(end="08:30"),dict(end="01:00"),
                        dict(room="1702&ac=res"),dict(purpose="  "),dict(purpose="a\nb")):
            with self.subTest(invalid=invalid), self.assertRaises(InputError):
                rooms.slots(dict(CFG, **invalid))

    def test_beijing_clock(self):
        s=rooms.slots(CFG)[0]
        self.assertFalse(s.expired(NOW.replace(year=2027, month=1, day=6,hour=18,minute=59)))
        self.assertTrue(s.expired(NOW.replace(year=2027, month=1, day=6,hour=19)))
        self.assertTrue(s.expired(NOW.replace(year=2027, month=1, day=7)))

    def test_cross_year_header(self):
        label, headers = portal.week_labels(date(2027,1,1))
        self.assertEqual(label, "2026 Dec 28 ~ 2027 Jan 3")
        self.assertEqual(headers[4], "Jan 1, Fri")

    def test_event_classification(self):
        s=rooms.slots(CFG)[0]
        for time, title, pending, expected in [
            ("19:00–21:00","CCNN组会",False,"ours"),
            ("19:00 - 21:00","ccnn 组会",True,"pending"),
            ("19:00-21:00","其他组会",False,"busy"),
            ("20:00-21:30","ccnn 组会",False,"busy"),
            ("17:00-19:00","ccnn 组会",False,"free"),
            ("21:00-22:00","其他组会",False,"free"),
            ("未定","其他组会",False,"review")]:
            with self.subTest(time=time,title=title):
                self.assertEqual(portal.classify(s,[dict(time=time,title=title,pending=pending)])[0],expected)
        self.assertEqual(portal.classify(s,[])[0],"free")

    def test_origin(self):
        self.assertEqual(portal.checked("/"),portal.URL)
        for url in ["https://example.invalid", "//222.29.101.3.example.invalid/",
                    "http://222.29.101.3@example.invalid/","javascript:void(0)"]:
            with self.assertRaises(InputError):
                portal.checked(url)

    def test_contact_validation(self):
        self.assertEqual(portal.contact_fields(dict(PROFILE,detail=""))["detail"],"")
        for field in ("card","phone","email","contact"):
            with self.subTest(field=field), self.assertRaises(InputError):
                portal.contact_fields(dict(PROFILE, **{field:""}))


class FakeCampus:
    def __init__(self):
        self.calendar={}
        self.checked=[]
        self.filled=[]
        self.submitted=[]
        self.after="ours"

    def inspect(self,slot):
        self.checked.append(slot.day.isoformat())
        code=self.calendar.get(slot.day.isoformat(),"free")
        return code,"模拟核对"

    def prefill(self,slot):
        self.filled.append(slot.day.isoformat())
        return "模拟预填，未保存"

    def submit(self,slot):
        day=slot.day.isoformat()
        self.submitted.append(day)
        if self.after=="timeout":
            raise TimeoutError
        self.calendar[day]=self.after


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for mock in [patch.object(portal,"data_dir",return_value=Path(tmp.name)),
                     patch.object(rooms,"beijing",return_value=NOW)]:
            mock.start()
            self.addCleanup(mock.stop)
        self.j=rooms.Journal()
        self.p=FakeCampus()
        self.first=rooms.slots(CFG)[0]

    def reserve(self,selected,**updates):
        data=dict(CFG,confirmed=True,agreement=portal.RULE,selected=selected,
                  token=self.j.ticket(CFG,DAYS))
        data.update(updates)
        return rooms.process(data,self.p,book=True,journal=self.j)

    def test_local_plan_never_connects(self):
        with patch.object(portal,"site",side_effect=AssertionError):
            rows=handle(dict(CFG,operation="room_plan"))["rows"]
        self.assertEqual([x["code"] for x in rows],["new"]*4)

    def test_month_only_last_free(self):
        self.p.calendar={d:"ours" for d in DAYS[:3]}
        out=rooms.process(CFG,self.p,journal=self.j)
        self.assertEqual([x["code"] for x in out["rows"]],["ours"]*3+["free"])
        self.assertFalse(self.p.submitted or self.p.filled)
        with self.assertRaises(InputError):
            self.j.consume(CFG,out["token"],DAYS)
        self.j.consume(CFG,out["token"],DAYS[-1:])

    def test_past(self):
        out=rooms.process(CFG,self.p,journal=self.j,now=NOW.replace(year=2027,month=1,day=15))
        self.assertEqual(self.p.checked,DAYS[2:])
        self.assertEqual([r["code"] for r in out["rows"]][:2],["past","past"])

    def test_changed_schedule_and_replay(self):
        tok=self.j.ticket(CFG,DAYS)
        for change in [dict(end="22:00"),dict(month="2027-02"),dict(purpose="变更"),dict(weekday=1)]:
            with self.assertRaises(InputError):
                self.j.consume(dict(CFG,**change),tok,DAYS[:1])
        for selected in [[],DAYS+DAYS,["2027-01-01"]]:
            with self.assertRaises(InputError):
                self.j.consume(CFG,tok,selected)
        self.j.consume(CFG,tok,DAYS[:1])
        with self.assertRaises(InputError):
            self.j.consume(CFG,tok,DAYS[:1])

    def test_expiry(self):
        with patch("ccnn.rooms.time.time",return_value=100):
            tok=self.j.ticket(CFG,DAYS)
        with patch("ccnn.rooms.time.time",return_value=700), self.assertRaises(InputError):
            self.j.consume(CFG,tok,DAYS)

    def test_lock(self):
        self.assertTrue(self.j.claim(self.first))
        self.assertFalse(rooms.Journal().claim(self.first))
        self.assertEqual(rooms.reconcile(self.first,self.p,self.j)["code"],"review")

    def test_different_semester_time(self):
        self.j.record(self.first,"ours","模拟")
        newer=rooms.slots(dict(CFG,start="16:00",end="18:00"))[0]
        self.assertTrue(self.j.claim(newer))
        self.assertFalse(self.j.claim(self.first))

    def test_skip_conflict_after_preview(self):
        self.p.calendar[DAYS[0]]="busy"
        self.reserve(DAYS[:2])
        self.assertEqual(self.p.submitted,DAYS[1:2])
        self.assertEqual(self.p.filled,DAYS[1:2])
        self.assertEqual(self.p.checked,[DAYS[0],DAYS[1],DAYS[1]])

    def test_requires_explicit_agreement(self):
        for bad in [dict(confirmed=False),dict(confirmed=1),dict(agreement="yes")]:
            with self.assertRaises(InputError):
                self.reserve(DAYS,**bad)
        with patch.object(portal,"site",side_effect=AssertionError), self.assertRaises(InputError):
            handle(dict(CFG,**PROFILE,operation="room_book",selected=DAYS,confirmed=True))
        self.assertFalse(self.p.submitted)

    def test_ambiguous_result_blocks_retries(self):
        self.p.after="timeout"
        result=self.reserve(DAYS)
        self.assertEqual([x["code"] for x in result["rows"]],["unknown","new","new","new"])
        self.assertEqual(self.j.lookup(self.first)[0],"unknown")
        self.reserve(DAYS[:1])
        self.assertEqual(self.p.submitted,DAYS[:1])

    def test_no_receipt(self):
        self.p.after="free"
        self.reserve(DAYS)
        self.assertEqual(self.p.submitted,DAYS[:1])
        self.assertEqual(self.j.lookup(self.first)[0],"unknown")

    def test_pending_blocks_repeat(self):
        self.p.after="pending"
        self.reserve(DAYS[:1])
        self.assertEqual(self.j.lookup(self.first)[0],"pending")
        self.p.calendar.clear()
        self.reserve(DAYS[:1])
        self.assertEqual(self.p.submitted,DAYS[:1])

    def test_prefill_error_before_claim(self):
        self.p.prefill=Mock(side_effect=InputError("不符"))
        result=self.reserve(DAYS)
        self.assertEqual(result["rows"][0]["code"],"review")
        self.assertFalse(self.p.submitted)
        self.assertIsNone(self.j.lookup(self.first))

    def test_prefill_no_submit_or_contact_leak(self):
        cfg=dict(CFG,**PROFILE,operation="room_prefill",selected=DAYS[-1:])
        with patch.object(portal,"site",return_value=nullcontext(None)), \
             patch.object(portal,"authenticated",return_value=True), \
             patch.object(portal,"Portal",return_value=self.p):
            result=handle(cfg)
            with self.assertRaises(InputError):
                handle(dict(cfg,selected=DAYS))
        self.assertIn(DAYS[-1],result["message"])
        self.assertEqual(self.p.filled,DAYS[-1:])
        self.assertFalse(self.p.submitted)
        for private in PROFILE.values():
            self.assertNotIn(private.encode(), self.j.path.read_bytes())
            self.assertNotIn(private,json.dumps(result,ensure_ascii=False))

    def test_expired_login(self):
        with patch.object(portal,"site",return_value=nullcontext(None)), \
             patch.object(portal,"authenticated",return_value=False), self.assertRaisesRegex(InputError,"登录"):
            handle(dict(CFG,operation="room_check"))


if __name__ == "__main__":
    unittest.main()
