"""Change document sources in a temporary account, without browser or booking traffic."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from ccnn import automation as a, sheet
from ccnn.notice import SHEET, InputError, Plan, Talk, notice, sheet_url
from worker import handle
from test_assistant import FakeGrid
from test_automation import Backend, now, term

A = "https://docs.qq.com/sheet/DA_abc-829"
B = "https://docs.qq.com/sheet/DBabc9786"
DAY = "2027-01-06"


class Links(unittest.TestCase):
    def test_canonical(self):
        for value in [A, " "+A+"/ ", A+"?tab=xy&source=share#123", A+"#tab=123",
                      A.replace("docs.qq.com","DOCS.QQ.COM")]:
            self.assertEqual(sheet_url(value), A)
            self.assertTrue(sheet.same_sheet(value,A))
        self.assertFalse(sheet.same_sheet(B,A))

    def test_invalid_links_never_open_browser(self):
        with patch.object(sheet,"visit",side_effect=AssertionError) as browser:
            for u in ["",None,7,"http://docs.qq.com/sheet/id","file:///tmp/doc",
                      "https://docs.qq.com.attacker.invalid/sheet/x",
                      "https://docs.qq.com@bad.invalid/sheet/id", "https://u@docs.qq.com/sheet/id",
                      "https://docs.qq.com:999/sheet/xyz","https://docs.qq.com/doc/file",
                      "https://docs.qq.com/sheet/","https://docs.qq.com/sheet/id/foo",
                      A+"%2f../xyz", A+"\nextra", A+"\\evil", A+"?x=1\nmore"]:
                with self.subTest(url=u),self.assertRaises(InputError):
                    handle({"operation":"sheet_verify","url":u})
            browser.assert_not_called()

    def test_headers_only_and_no_side_effects(self):
        grid=FakeGrid()
        def inspect(url,read,progress):
            self.assertEqual(url,A)
            return read(grid)
        with patch.object(sheet,"visit",side_effect=inspect), patch.object(a,"tick",side_effect=AssertionError), \
             patch("worker.download",side_effect=AssertionError), patch("worker.source",side_effect=AssertionError):
            result=handle(dict(operation="sheet_verify",url=A+"?tab=1"))
            self.assertEqual(result["headers"],{"汇报名单":17,"文献汇报列表":3})
            self.assertEqual(result["url"],A)
            self.assertIn("旧版双表",result["summary"])
            grid.data["文献汇报列表"]["D3"]="无效列"
            with self.assertRaisesRegex(InputError,"文献汇报列表"):
                handle(dict(operation="sheet_verify",url=A))
            grid.data["汇报名单"]["C17"]="错列"
            with self.assertRaisesRegex(InputError,"汇报名单"):
                sheet.inspect_grid(grid)

    def test_shipped_template(self):
        ns="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        grid=FakeGrid()
        file=Path(__file__).resolve().parents[1]/"templates"/"ccnn-schedule.xlsx"
        with ZipFile(file) as z:
            self.assertIsNone(z.testzip())
            def read(path):
                return ET.fromstring(z.read("xl/"+path+".xml"))
            tabs=[s.attrib["name"] for s in read("workbook").iter(ns+"sheet")]
            self.assertEqual(tabs,["汇报名单"])
            grid.data.clear()
            strings=["".join(i.itertext()) for i in read("sharedStrings").iter(ns+"si")]
            for i,tab in enumerate(tabs[:2],1):
                grid.data[tab]={}
                xml=read("worksheets/sheet"+str(i))
                for c in xml.iter(ns+"c"):
                    v=c.findtext(ns+"v")
                    if v is not None:
                        key=c.attrib["r"]
                        self.assertLess(int(key[1:]),4)
                        grid.data[tab][key]=strings[int(v)] if c.get("t")=="s" else v
                if i==1:
                    validations=list(xml.iter(ns+"dataValidation"))
                    self.assertEqual(len(validations),1)
                    self.assertEqual(validations[0].get("sqref"),"D4:D55")
                    self.assertEqual(validations[0].findtext(ns+"formula1"),'"文献汇报,个人进展"')
                    self.assertNotIn("停会","".join(xml.itertext()))
        self.assertEqual(sheet.inspect_grid(grid),{sheet.ROSTER:3})
        grid.set_rows(sheet.ROSTER,4,[[DAY,"甲","文献汇报","Example Paper"],["2027.01.20","乙","个人进展"]])
        plan=sheet.read_grid(grid,date.fromisoformat(DAY))
        self.assertTrue(plan.can_download)
        self.assertEqual(plan.following.name,"乙")
        self.assertEqual(plan.following.day,date(2027,1,20))
        self.assertTrue(sheet.read_grid(grid,date(2027,1,13)).current.cancelled)
        self.assertTrue(notice(plan,url=A+"?tab=abc").endswith(A))


class PublicDefaults(unittest.TestCase):
    def test_no_default_remote_workbook(self):
        with tempfile.TemporaryDirectory() as home, patch.object(sheet, "visit") as visit:
            self.assertEqual(sheet.source(home).url, "")
            with self.assertRaisesRegex(InputError, "验证并保存"):
                sheet.online(date.fromisoformat(DAY))
            visit.assert_not_called()
            self.assertNotIn("docs.qq.com", notice(*sheet.example()))


class Switching(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.now=now("2027-01-04")
        config=dict(enabled=True,revision="test",hour=9,terms=[term(begin=DAY,end=DAY,watch=True)])
        self.plan=self.base/"plan.json"
        self.plan.write_text(json.dumps(config))
        self.source=self.base/"sheet.json"
        self.live=Backend()
        self.calls=[]
        def read(day, *, url):
            self.calls.append(url)
            return Plan(Talk(day,"新同学" if url==B else "原同学","个人进展"),None)
        for p in [patch.object(a,"root",return_value=self.base),patch.object(sheet,"online",side_effect=read),
                  patch("worker.online",side_effect=read),patch("ccnn.video.VideoLog",side_effect=OSError)]:
            p.start()
            self.addCleanup(p.stop)
        self.live.verified=Mock(return_value=("",False))
        self.live.checked=Mock(return_value="ours")
    def switch(self,url):
        token=str(uuid4())
        self.source.write_text(json.dumps(dict(url=url,revision=token)))
        return token
    def board(self):
        return a.dashboard(self.base,self.now)
    def run_cycle(self,op="auto_tick"):
        return a.tick(dict(operation=op,day=DAY,revision="test",confirmed=op=="auto_run"),
                      self.base,self.now,factory=lambda *_:self.live)

    def test_manual_preview_and_edit(self):
        self.assertEqual(self.board()["sheetURL"],SHEET)
        revision=self.switch(B)
        req=dict(operation="read",day=DAY,time="晚上 19:00-22:00",room="1701",source=revision)
        result=handle(req)
        self.assertEqual(self.calls,[B])
        self.assertTrue(result["text"].endswith(B))
        edit=dict(req,operation="render",plan=result["plan"],number="123456789")
        self.assertTrue(handle(edit)["text"].endswith(B))
        self.switch(A)
        with self.assertRaisesRegex(InputError,"已更换"):
            handle(edit)
        self.assertTrue(handle(dict(req,operation="example",source=self.board()["source"]))["text"].endswith(A))

    def test_trial_switch_back_never_reuses_stale_draft_or_runs_bookings(self):
        before=self.plan.read_bytes()
        self.switch(A)
        self.run_cycle()
        self.assertTrue(self.board()["drafts"][0]["text"].endswith(A))
        self.switch(B)
        hidden=self.board()["drafts"][0]
        self.assertFalse(hidden["text"] or hidden.get("plan"))
        self.assertEqual(hidden["status"],"排期待核对")
        self.assertTrue(self.run_cycle()["skipped"])
        self.run_cycle("auto_refresh")
        self.assertIn("新同学",self.board()["drafts"][0]["text"])
        self.assertTrue(self.board()["drafts"][0]["text"].endswith(B))
        self.run_cycle("auto_run")
        self.switch(A)
        self.run_cycle("auto_run")
        self.assertEqual(self.calls,[A,B,A])
        self.assertEqual(self.plan.read_bytes(),before)
        self.assertTrue(all(not writing for k,writing in self.live.connected))
        self.assertTrue(all(not call.args[-1] for call in self.live.checked.call_args_list))

    def test_broken_settings_never_fall_back(self):
        for data in ["{","[]",json.dumps(dict(url=A,revision="bad")),json.dumps(dict(url="file:///",revision=str(uuid4())))]:
            self.source.write_text(data)
            self.assertIn("issue",self.board())
            with self.assertRaises(InputError):
                self.run_cycle()
        self.assertFalse(self.live.connected or self.calls)

    def test_stop_and_history(self):
        self.switch(A)
        with patch.object(sheet,"online",return_value=Plan(Talk(date.fromisoformat(DAY),"","停会"),None)):
            self.run_cycle()
        self.assertEqual(self.board()["drafts"][0]["status"],"停会")
        self.switch(B)
        self.assertEqual(self.board()["drafts"][0]["status"],"排期待核对")
        self.run_cycle("auto_run")
        self.assertTrue(self.board()["drafts"][0]["text"].endswith(B))
        self.now=now("2027-01-10")
        self.switch(A)
        self.assertTrue(self.board()["drafts"][0]["text"].endswith(B))
