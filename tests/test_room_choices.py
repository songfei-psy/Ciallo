"""Synthetic rooms. No network, campus credentials, or live reservations."""
from contextlib import nullcontext
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from ccnn import automation as a, portal, rooms
from ccnn.notice import InputError
from test_automation import Backend, term, now, plan
from test_rooms import CFG, DAYS
from worker import handle


class Directory(TestCase):
    def test_room_numbers(self):
        for wrong in ("", None, "1701&resid=35", 1701, "17 01","１７０１","1701/10", "1701\n2"):
            with self.subTest(wrong=wrong), self.assertRaises(InputError):
                rooms.slots(dict(CFG,room=wrong))
        self.assertEqual(rooms.slots(dict(CFG,room=" 1312a "))[0].room,"1312A")

    def test_portal_links(self):
        url=portal.week_url
        pairs=[("1701",url("35")),("王克桢楼 1312 会议室（20人）",url("40")),
               ("1312","?co=res&ac=view&resid=40"),("楼层","?co=res&ac=view&resid=42"),
               ("1354",url("52")),("1354",url("53")),("1301",url("68")),("1501",url("68")),
               ("1610","https://example.invalid/?co=res&ac=view&resid=1"),
               ("1611",url("55")+"&resid=35"),("1612","?co=res&ac=save&resid=35"),
               ("1613","javascript:go(35)")]
        catalog,seen=portal.room_catalog(pairs)
        self.assertEqual(catalog,{"1701":"35","1312":"40"})
        self.assertIn("1354",seen)
        with patch.object(portal,"site",return_value=nullcontext(Mock())), patch.object(portal,"directory_entries",return_value=pairs):
            self.assertEqual(handle(dict(operation="room_list")),dict(rooms=["1312","1701"],classrooms=[]))

    def test_no_default_fallback_for_other_rooms(self):
        with patch.object(portal,"directory_entries",return_value=[("1312",portal.week_url("40")),("1701",portal.WEEK_URL)]):
            site=portal.Portal(Mock())
            self.assertEqual(site._target("1312"),portal.week_url("40"))
            site.horizon=date(2027,1,1)
            self.assertEqual(site._target("1701"),portal.WEEK_URL)
            self.assertIsNone(site.horizon)
            with self.assertRaises(InputError):
                site._target("1512")
        with patch.object(portal,"directory_entries",return_value=[("1701",portal.week_url("35")),("1701",portal.week_url("40"))]):
            with self.assertRaises(InputError):
                portal.Portal(Mock())._target("1701")

    def test_real_card_layout_and_special_rooms(self):
        page=Mock(url=portal.STATUS_URL)
        page.locator.return_value.evaluate_all.return_value=[
            ("1701","35"),("1710","36"),("王克桢楼1805教室","42"),("王克桢楼1816","79"),
            ("哲学楼105","62"),("1314眼动实验室","16"),("王克桢楼1111机房","30"),
            ("1701","-2"),("1804","33&x=99")]
        with patch.object(portal,"site",return_value=nullcontext(page)),patch.object(portal,"authenticated",return_value=True):
            out=portal.list_rooms()
        self.assertEqual(out,dict(rooms=["1701","1710","1805","1816"],classrooms=["1805"]))
        self.assertTrue(portal.room_heading("王克桢楼1805教室 使用情况","1805","使用情况"))
        page.locator.assert_called_once_with(".res-box[resid]:visible")

    def test_disappeared_legacy_room_does_not_use_an_old_link(self):
        with patch.object(portal,"directory_entries",return_value=[("1710",portal.week_url("36"))]):
            with self.assertRaises(InputError):
                portal.Portal(Mock())._target("1701")

    def test_login_is_required(self):
        p=Mock(url=portal.STATUS_URL)
        with patch.object(portal,"authenticated",return_value=False),self.assertRaisesRegex(InputError,"登录"):
            portal.directory_entries(p)
        p.locator.assert_not_called()

    def test_calendar_mismatch_before_interaction(self):
        for href,heading in [(portal.WEEK_URL,"1312 使用情况"),(portal.week_url("40"),"1701 使用情况")]:
            p=Mock(url=href)
            p.locator.return_value.inner_text.return_value=heading
            with patch.object(portal,"authenticated",return_value=True),patch.object(portal,"directory_entries",return_value=[("1312",portal.week_url("40"))]):
                with self.assertRaises(InputError):
                    portal.Portal(p).inspect(rooms.slots(dict(CFG,room="1312"))[0])
            p.locator.return_value.fill.assert_not_called()
            p.locator.return_value.click.assert_not_called()

    def test_title_whole_room_only(self):
        for label in ["11701 预约申请","1701A 预约申请","1701-2 预约申请","1801 预约申请 1701 预约申请"]:
            self.assertFalse(portal.room_heading(label,"1701","预约申请"))
        self.assertTrue(portal.room_heading("王克桢楼 1312 预约申请 "+portal.RULE,"1312","预约申请"))


class RoomPlans(TestCase):
    def test_old_plan_and_new_semester(self):
        old=term()
        old.pop("roomNumber")
        new=term(begin=DAYS[2],roomNumber="1312",watch=True)
        es=a.events([old,new])
        self.assertEqual([x.slot("room").room for x in es],["1701","1701","1312","1312"])
        self.assertEqual(es[0].identity,a.events([term()])[0].identity)
        self.assertEqual(a.meeting_config("room",new,es[2].day)["room"],"1312")
        self.assertTrue(all("1312" in line for line in a.preview(new,now("2026-12-31"))["dates"]))
        self.assertNotIn("room",a.meeting_config("video",new,es[2].day))

    def test_changed_room_requires_fresh_grant(self):
        new=term(roomNumber="1312")
        with self.assertRaises(InputError):
            a.events([new])
        new["agreement"]=a.room_agreement("1312")
        self.assertEqual(a.events([new])[0].slot("room").room,"1312")
        with self.assertRaises(InputError):
            a.events([dict(new,roomNumber="1412")])

    def test_separate_receipts_and_tickets(self):
        other=dict(CFG,room="1312")
        with TemporaryDirectory() as temp:
            j=rooms.Journal(Path(temp))
            j.record(rooms.slots(CFG)[0],"ours","已预约")
            self.assertIsNone(j.lookup(rooms.slots(other)[0]))
            token=j.ticket(CFG,DAYS)
            with self.assertRaises(InputError):
                j.consume(other,token,DAYS)
            j.consume(CFG,token,DAYS)

    def test_due_notice_and_replacement(self):
        with TemporaryDirectory() as temp:
            base=Path(temp)
            s=a.Store(base)
            service=Backend()
            service.verified=Mock(return_value=("123456789",True))
            service.checked=Mock(return_value="ours")
            stamp=now("2027-01-04")
            for n in ("1701","1312"):
                t=term(begin=DAYS[0],end=DAYS[0],roomNumber=n,watch=True)
                (base/"plan.json").write_text(json.dumps(dict(terms=[t],enabled=True)))
                if n=="1312":
                    self.assertEqual(a.dashboard(base,stamp)["drafts"][0]["text"],"")
                out=a.Cycle(s,service,stamp,reader=plan).run([t])
                draft=a.dashboard(base,stamp)["drafts"][0]
                self.assertIn("王克桢楼"+n,draft["text"])
                self.assertIn(n+" 已订至 21:00",draft["note"])
                self.assertIn("线下会议室 "+n," ".join(out["lines"]))
                self.assertFalse(any(action for _,action in service.connected))

    def test_simulated_submission_and_duplicate_guard(self):
        with TemporaryDirectory() as tmp,patch.object(portal,"data_dir",return_value=Path(tmp)),patch.object(rooms,"beijing",return_value=now("2027-01-04")):
            s=Backend()
            t=term(roomNumber="1312",video=False)
            t["agreement"]=a.room_agreement("1312")
            e=a.events([t])[0]
            page=s.pages["room"]
            self.assertEqual(s.checked(page,"room",e,True),"ours")
            self.assertEqual(s.checked(page,"room",e,True),"ours")
            self.assertEqual(page.writes,[("1312",DAYS[0],"19:00","21:00")])
