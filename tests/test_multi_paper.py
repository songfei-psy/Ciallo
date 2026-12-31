"""Offline multi-title roster, PDF lookup and scheduler regression tests."""
import json
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from ccnn import automation as a, papers, sheet
from ccnn.notice import InputError, Plan, notice
from test_assistant import PDF
from test_automation import Backend, now, term
from test_single_sheet import DAY, ROSTER, single
from worker import handle

ONE = "First synthetic title"
TWO = "Second synthetic title"
THREE = "Third synthetic title"


def roster(*titles):
    grid = single(titles[0])
    grid.data[ROSTER]["F3"] = "列1"
    for i, title in enumerate(titles[1:], 6):
        grid.data[ROSTER][sheet.column_name(i) + "6"] = title
    return grid


class MultiPaper(TestCase):
    def test_contiguous_titles_and_individual_links(self):
        grid = roster(ONE + " DOI: 10.1234/first", TWO + "\nhttps://example.org/second.pdf",
                      "题目：" + THREE, "  ", "Private notes")
        grid.cell = Mock(wraps=grid.cell)
        plan = sheet.read_grid(grid, DAY)
        self.assertEqual([p.title for p in plan.papers], [ONE, TWO, THREE])
        self.assertEqual([p.link for p in plan.papers], ["10.1234/first", "https://example.org/second.pdf", ""])
        text = notice(plan)
        self.assertIn(f"1. {ONE}\n\n2. {TWO}\n\n3. {THREE}\n\n线下参会地点", text)
        for private in ("10.1234", "https://", "Private notes"):
            self.assertNotIn(private, text)
        self.assertNotIn("I6", [c.args[0] for c in grid.cell.call_args_list])
        self.assertEqual(text.count("下次组会安排"), 1)

    def test_first_gap_and_single_title_preserve_old_format(self):
        grid = roster(ONE, "", TWO)
        self.assertEqual(sheet.read_grid(grid, DAY), sheet.read_grid(single(ONE), DAY))
        self.assertNotIn("1. " + ONE, notice(sheet.read_grid(grid, DAY)))

    def test_dedup_order_left_shift_and_late_columns(self):
        grid = roster(ONE, TWO, ONE.upper() + " 10.1234/better", THREE)
        grid.data[ROSTER] = {chr(ord(k[0])-1) + k[1:]:v for k,v in grid.data[ROSTER].items()}
        plan = sheet.read_grid(grid, DAY)
        self.assertEqual([p.title for p in plan.papers], [ONE, TWO, THREE])
        self.assertEqual(plan.link, "10.1234/better")
        titles = ["Synthetic title " + str(i) for i in range(25)]
        grid = roster(*titles)
        self.assertEqual(grid.data[ROSTER]["AA6"], titles[22])
        self.assertEqual([p.title for p in sheet.read_grid(grid, DAY).papers], titles)

    def test_invalid_title_identifies_cell(self):
        with self.assertRaisesRegex(InputError, "F6"):
            sheet.read_grid(roster(ONE, "待定"), DAY)

    def test_no_titles_read_on_progress_or_missing_date(self):
        grid = roster(ONE, TWO)
        grid.data[ROSTER]["D6"] = "个人进展"
        grid.cell = Mock(wraps=grid.cell)
        for day in (DAY, DAY.replace(day=13)):
            plan = sheet.read_grid(grid, day)
            self.assertFalse(plan.papers)
            self.assertEqual(papers.collect(plan, lambda _: self.fail()), [])
        self.assertTrue({"E6", "F6"}.isdisjoint(c.args[0] for c in grid.cell.call_args_list))

    def test_old_json_and_manual_regeneration(self):
        plan = sheet.read_grid(roster(ONE, TWO + " 10.1234/second"), DAY)
        data = json.loads(a.encode(asdict(plan)))
        with patch("worker.source", return_value=sheet.Source()):
            out = handle(dict(operation="render", plan=data, time="12:00-15:00", room="Room", sample=True))
        self.assertEqual(out["papers"][1]["doi"], "10.1234/second")
        self.assertIn("2. " + TWO, out["text"])
        self.assertIn("12:00-15:00", out["text"])
        del data["additional"]
        self.assertEqual(Plan.from_dict(data), plan.for_paper(0))

    def test_downloads_use_distinct_queries_and_files(self):
        plan = sheet.read_grid(roster(ONE, TWO), DAY)
        queries = []
        def network(url, limit):
            if url.startswith("https://example.org/"):
                return PDF
            query = parse_qs(urlsplit(url).query)["filter"][0].removeprefix("title.search:")
            queries.append(query)
            return json.dumps({"results":[{"title":query, "locations":[
                {"is_oa":True, "pdf_url":f"https://example.org/{len(queries)}.pdf"}]}]}).encode()
        with TemporaryDirectory() as folder:
            def fetch(item):
                return papers.download(item, folder, request=network)
            rows = papers.collect(plan, fetch)
            self.assertEqual(queries, [ONE, TWO])
            self.assertEqual(len({row["file"] for row in rows}), 2)
            for row in rows:
                self.assertEqual(Path(row["file"]).read_bytes(), PDF)
            self.assertEqual([p["kind"] for p in papers.collect(plan, fetch)], ["已存在"] * 2)
            self.assertEqual(queries, [ONE, TWO])
            for prefix, endings in [("题" * 100, ("A","B")), ("Title", (":", "/"))]:
                paths = [papers.file_path(folder, replace(plan, title=prefix+end)) for end in endings]
                self.assertNotEqual(*paths)

    def test_separate_failure_and_manual_retry(self):
        plan = sheet.read_grid(roster(ONE, TWO), DAY)
        req = dict(operation="pdf", plan=asdict(plan), folder="offline")
        with patch("worker.source", return_value=sheet.Source()), patch("worker.download") as get:
            get.side_effect = [InputError("暂无全文"), ("second.pdf","模拟"), ("first.pdf","模拟")]
            rows = handle(req)["papers"]
            self.assertEqual(rows[0]["error"], "暂无全文")
            self.assertEqual(rows[1]["file"], "second.pdf")
            self.assertEqual(handle(dict(req, paperIndex=0))["file"], "first.pdf")
            self.assertEqual([c.args[0].title for c in get.call_args_list], [ONE, TWO, ONE])
            for index in (-1, 2, True):
                with self.assertRaises(InputError):
                    handle(dict(req, paperIndex=index))

    def test_scheduled_retry_and_changed_roster(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            store = a.Store(base)
            terms = [term(begin=DAY.isoformat(), end=DAY.isoformat(), watch=True)]
            config = dict(terms=terms, enabled=True, revision="offline", hour=9)
            (base/"plan.json").write_text(json.dumps(config))
            backend = Backend()
            backend.checked = Mock(return_value="ours")
            backend.verified = Mock(return_value=("000000000", True))
            reader = Mock(return_value=sheet.read_grid(roster(ONE, TWO), DAY))
            first, second = base/"first.pdf", base/"second.pdf"
            first.write_bytes(PDF)
            second.write_bytes(PDF)
            fetch = Mock(side_effect=[InputError("无全文"), (second,"模拟"), (first,"模拟")])
            def cycle(day):
                return a.Cycle(store, backend, now(day), folder, True, reader=reader, fetch=fetch)
            cycle("2027-01-04").run(terms)
            draft = a.dashboard(base, now("2027-01-04"))["drafts"][0]
            self.assertIn("2. " + TWO, draft["text"])
            self.assertEqual(draft["papers"][1]["file"], str(second))
            self.assertIn("1/2", draft["note"])
            cycle("2027-01-05").run(terms)
            draft = a.dashboard(base, now("2027-01-05"))["drafts"][0]
            self.assertEqual([r["file"] for r in draft["papers"]], [str(first), str(second)])
            self.assertIn("2/2", draft["note"])
            reader.assert_called_once()
            self.assertEqual([c.args[0].title for c in fetch.call_args_list], [ONE, TWO, ONE])
            reader.return_value = sheet.read_grid(single(TWO), DAY)
            cycle("2027-01-05").refresh(terms, DAY.isoformat())
            draft = store.inbox()["drafts"][0]
            self.assertEqual(draft["pdf"], str(second))
            self.assertNotIn(ONE, draft["text"])
            self.assertEqual(len(draft["papers"]), 1)
            self.assertEqual(fetch.call_count, 3)
            self.assertFalse(any(write for _, write in backend.connected))
