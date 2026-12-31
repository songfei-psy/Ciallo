"""Real legacy and single-tab layout shapes. No private rows or live requests."""
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from ccnn import automation as a, sheet
from ccnn.notice import InputError, notice
from test_assistant import FakeGrid
from test_automation import now, term, Backend
from worker import handle

DAY = date(2027,1,6)
TITLE = "Example paper about planning"
ROSTER = sheet.ROSTER


def single(title=TITLE, header="备注（选填）"):
    grid = FakeGrid()
    grid.data={ROSTER:{}}
    grid.set_rows(ROSTER,3,[
        ["日期","姓名","汇报类型",header],
        ["2027.01.20","乙","个人进展","内部备注"],
        ["","","",""],
        ["2027.01.06","甲","文献汇报",title],
        ["2027.01.27","丙","文献汇报","待定"]])
    return grid


class SingleSheet(TestCase):
    def test_gap_preview_uses_no_booking_or_paper(self):
        grid=single()
        grid.data[ROSTER]["B3"]="汇报时间"
        with patch("worker.online",side_effect=lambda day,**kw:sheet.read_grid(grid,day)), \
                patch("ccnn.video.VideoLog") as log, patch("worker.download") as fetch:
            r=handle(dict(operation="read",day="2027-01-13"))
            self.assertTrue(r["cancelled"])
            self.assertFalse(r["paper"] or r["text"] or r.get("error"))
            fetch.assert_not_called()
            log.assert_not_called()

    def test_no_weekly_placeholder_and_long_blank_gap(self):
        grid=single()
        grid.data[ROSTER].update(B4="",B7="",C7="原名单")
        grid.set_rows(ROSTER,55,[["2027.02.24","乙","个人进展"]])
        plan=sheet.read_grid(grid,DAY)
        self.assertEqual(plan.following.day,date(2027,2,24))
        self.assertIn("2027.02.24",notice(plan))
        self.assertTrue(sheet.read_grid(grid,DAY.replace(day=27)).current.cancelled)

    def test_same_week_reschedule_is_not_a_cancellation(self):
        for target,actual in [(DAY,"2027.01.05"),(DAY,"2027.01.08"),(date(2027,1,1),"2026.12.31")]:
            grid=single()
            grid.data[ROSTER]["B6"]=actual
            with self.subTest(actual=actual),self.assertRaisesRegex(InputError,actual):
                sheet.read_grid(grid,target)

    def test_dated_row_and_parse_failures_are_not_cancellations(self):
        for value,expected in [("2027.01.13","汇报人"),("2027.01.32","B5")]:
            grid=single()
            grid.data[ROSTER]["B5"]=value
            with self.subTest(value=value), self.assertRaisesRegex(InputError,expected):
                sheet.read_grid(grid,DAY.replace(day=13))
        grid=single()
        get=grid.cell
        def interrupted(addr):
            if addr=="B12":
                raise InputError("读取中断")
            return get(addr)
        grid.cell=interrupted
        with self.assertRaisesRegex(InputError,"读取中断"):
            sheet.read_grid(grid,DAY.replace(day=13))

    def test_due_gap_without_network_actions_and_manual_restore(self):
        grid=single()
        backend=Backend()
        backend.verified=Mock(return_value=("123456789",True))
        backend.checked=Mock(return_value="ours")
        fetch=Mock()
        with TemporaryDirectory() as temp:
            store=a.Store(Path(temp))
            terms=[term(begin="2027-01-13",end="2027-01-13",watch=True)]
            def cycle():
                return a.Cycle(store,backend,now("2027-01-11"),temp,True,
                               reader=lambda d:sheet.read_grid(grid,d),fetch=fetch)
            info=cycle().run(terms)
            self.assertFalse(info["warnings"] or backend.connected)
            self.assertEqual(store.inbox()["drafts"][0]["status"],"停会")
            self.assertFalse(store.inbox()["drafts"][0]["text"])
            backend.verified.assert_not_called()
            grid.set_rows(ROSTER,5,[["2027.01.13","丁","个人进展"]])
            cycle().refresh(terms,"2027-01-13")
            self.assertIn("丁 个人进展",store.inbox()["drafts"][0]["text"])
            grid.data[ROSTER]["B5"]=""
            cycle().refresh(terms,"2027-01-13")
            self.assertEqual(store.inbox()["drafts"][0]["text"],"")
            self.assertEqual(store.inbox()["drafts"][0]["status"],"停会")
            self.assertFalse(any(write for _,write in backend.connected))
            fetch.assert_not_called()

    def test_actual_heading_and_sorted_followup(self):
        grid=single()
        summary=sheet.inspection(grid)
        self.assertIn("E3「备注（选填）」",summary["summary"])
        self.assertEqual(summary["headers"],{ROSTER:3})
        result=sheet.read_grid(grid,DAY)
        self.assertEqual(result.title,TITLE)
        self.assertEqual(result.following.name,"乙")
        self.assertEqual(grid.tabs,[ROSTER,ROSTER])
        text=notice(result)
        self.assertIn("甲 文献汇报\n\n"+TITLE,text)
        self.assertIn("2027.01.20\n\n乙 个人进展",text)
        self.assertNotIn("内部备注",text)
        self.assertNotIn("放假",text)

    def test_single_header_options_and_no_lookup_in_other_tab(self):
        for header in ("备注","备注（选填）","备注(文献题目)","论文题目","文献题目","备注/题目"):
            with self.subTest(header=header):
                grid=single(header=header)
                self.assertEqual(sheet.read_grid(grid,DAY).title,TITLE)
                self.assertEqual(grid.tabs,[ROSTER])

    def test_moved_one_column_left(self):
        grid=single()
        grid.data[ROSTER]={chr(ord(col[0])-1)+col[1:]:v for col,v in grid.data[ROSTER].items()}
        self.assertEqual(sheet.read_grid(grid,DAY).title,TITLE)
        self.assertIn("D3",sheet.inspection(grid)["summary"])

    def test_title_required_on_exact_row(self):
        for title in ("", "待定", "-", "待补充","题目：待填写","https://doi.org/10.1234/sample"):
            with self.subTest(title=title),self.assertRaisesRegex(InputError,"E6"):
                sheet.read_grid(single(title),DAY)

    def test_no_notes_for_progress_or_cancellation(self):
        for day in (13,20):
            grid=single()
            get=grid.cell
            def safe(addr):
                if addr.startswith("E") and addr != "E3":
                    self.fail("unexpected note read")
                return get(addr)
            grid.cell=safe
            plan=sheet.read_grid(grid,DAY.replace(day=day))
            self.assertFalse(plan.title or plan.link or plan.can_download)
            if day==13:
                with self.assertRaises(InputError):
                    notice(plan)
            else:
                self.assertNotIn("内部备注",notice(plan))
                self.assertIn("丙 文献汇报",notice(plan))

    def test_doi_and_pdf_are_not_part_of_title(self):
        for extra,link in [("DOI：10.1234/sample","10.1234/sample"),("https://example.org/a.pdf","https://example.org/a.pdf")]:
            plan=sheet.read_grid(single("题目："+TITLE+"\n"+extra),DAY)
            self.assertEqual((plan.title,plan.link),(TITLE,link))
            self.assertNotIn(link,notice(plan))

    def test_legacy_remarks_not_treated_as_titles(self):
        grid=FakeGrid()
        grid.data[ROSTER].update(E17="备注（选填）",E18="仅供组内协调")
        self.assertEqual(sheet.read_grid(grid,date(2026,12,23)),sheet.example()[0])
        self.assertIn(sheet.PAPERS,grid.tabs)

    def test_no_fallback_from_explicit_inline_heading(self):
        grid=single("",header="备注（文献题目）")
        grid.data[sheet.PAPERS]={}
        with self.assertRaisesRegex(InputError,"E6"):
            sheet.read_grid(grid,DAY)
        self.assertEqual(grid.tabs,[ROSTER])

    def test_reject_wrong_heading_and_duplicate(self):
        with self.assertRaisesRegex(InputError,"E3"):
            sheet.inspection(single(header="电话"))
        grid=single()
        grid.set_rows(ROSTER,8,[[DAY.isoformat(),"甲","文献汇报","Other"]])
        with self.assertRaises(InputError):
            sheet.read_grid(grid,DAY)

    def test_retry_transient_only(self):
        browser=Mock()
        first,second=Mock(),Mock()
        first.goto.side_effect=TimeoutError()
        second.url="https://docs.qq.com/sheet/SampleOffline"
        browser.new_page.side_effect=[first,second]
        self.assertEqual(sheet.read_page(browser,second.url,lambda _: "OK",lambda _:None,TimeoutError),"OK")
        self.assertTrue(first.close.called and second.close.called)
        browser.new_page.side_effect=[second]
        bad=Mock(side_effect=InputError("E6"))
        with self.assertRaisesRegex(InputError,"E6"):
            sheet.read_page(browser,second.url,bad,lambda _:None,TimeoutError)
        bad.assert_called_once()

    def test_foreground_and_due_cycle(self):
        def read(day,**kwargs):
            return sheet.read_grid(single(),day)
        with TemporaryDirectory() as temp:
            base=Path(temp)
            t=term(begin=DAY.isoformat(),end=DAY.isoformat(),watch=True)
            cfg=dict(terms=[t],enabled=True,revision="local-trial",hour=9)
            (base/"plan.json").write_text(json.dumps(cfg))
            backend=Backend()
            backend.checked=Mock(return_value="ours")
            backend.verified=Mock(return_value=("123456789",True))
            with patch.object(a,"root",return_value=base),patch("worker.online",side_effect=read), \
                    patch("ccnn.video.VideoLog",side_effect=OSError),patch.object(sheet,"online",side_effect=read) as reader:
                preview=handle(dict(operation="read",day=DAY.isoformat(),time="19:00-22:00",room="1701"))
                self.assertTrue(preview["paper"] and TITLE in preview["text"])
                def tick(hour):
                    return a.tick(dict(operation="auto_tick",revision="local-trial"),base,now("2027-01-04",hour),factory=lambda *_:backend)
                self.assertTrue(tick(8)["skipped"])
                self.assertTrue(tick(9)["changed"])
                self.assertTrue(tick(10)["skipped"])
                reader.assert_called_once()
                draft=a.dashboard(base,now("2027-01-04"))["drafts"][0]
                self.assertIn(TITLE,draft["text"])
                self.assertEqual(draft["plan"]["title"],TITLE)
                self.assertTrue(all(not args.args[-1] for args in backend.checked.call_args_list))
