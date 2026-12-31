import json
import os
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ccnn.notice import (Plan, Talk, InputError, choose, notice, parse_day,
                         meeting_id, attach_paper, SHEET)
from ccnn.sheet import read_grid, example
from ccnn.papers import download, is_pdf, write_once, file_path, validate_url
from worker import handle
TARGET=date(2026,12,23)
ID="000000000"
TITLE="Meta–decision-making in hierarchical planning"
ROWS=[["2026.12.23","示例同学甲","文献汇报"],["2026.12.30","示例同学乙","文献汇报"]]
PDF=b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\nxref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 1 >>\nstartxref\n47\n%%EOF\n"


class FakeGrid:
    def __init__(self,rows=ROWS,papers=None):
        self.tabs=[]
        self.data={"汇报名单":{},"文献汇报列表":{}}
        self.set_rows("汇报名单",17,[["时间","姓名","汇报"]]+rows)
        self.set_rows("文献汇报列表",3,[["日期","报告人","文献题目","网址/DOI"]]+(papers or [
            ["2026.12.23","示例同学甲",TITLE,"https://www.science.org/doi/10.1126/science.aeg1460"]]))

    def set_rows(self,name,first,rows):
        for i,row in enumerate(rows,first):
            for col,v in zip("BCDE",row):
                self.data[name][col+str(i)]=v
    def select(self,tab):
        self.tabs.append(tab)
    def has_tab(self,tab):
        return tab in self.data
    def cell(self,addr):
        return self.data[self.tabs[-1]].get(addr,"")


class Logic(unittest.TestCase):
    def test_example(self):
        p,n=example()
        self.assertEqual((p,n),(read_grid(FakeGrid(),TARGET),ID))
        self.assertEqual(notice(p,n),"\n\n".join(["2026.12.23（周三）","晚上 19:00-22:00",
            "🌟 示例同学甲 文献汇报",TITLE,"线下参会地点：王克桢楼1701","线上腾讯会议：\n#腾讯会议：000000000",
            "---","下次组会安排：","2026.12.30","示例同学乙 文献汇报"]))
    def test_progress(self):
        for kind in ["进展汇报", "个人进展", "个人进展汇报", "工作汇报"]:
            grid=FakeGrid([["2026-12-23","小王",kind],ROWS[1]])
            plan=read_grid(grid,TARGET)
            self.assertEqual(grid.tabs,["汇报名单"])
            self.assertFalse(plan.title or plan.can_download)
            self.assertIn(kind+"\n\n线下参会地点",notice(plan))
            self.assertEqual(download(plan,None,request=lambda *a:self.fail()),(None,"无需下载"))
    def test_skip(self):
        grid=FakeGrid([["2026-12-23","","停会"],ROWS[1]])
        p=read_grid(grid,TARGET)
        self.assertTrue(p.current.cancelled)
        self.assertEqual(grid.tabs,["汇报名单"])
        with self.assertRaises(InputError):notice(p)
    def test_skip_following(self):
        rows=[["2027年1月6日","小钱","进展汇报"],["2026/12/30","","取消"],ROWS[0]]
        self.assertIn("2027.01.06\n\n小钱",notice(read_grid(FakeGrid(rows),TARGET)))
    def test_sort(self):
        self.assertEqual(choose(TARGET,ROWS[::-1]).following.name,"示例同学乙")
    def test_missing_week_is_not_an_error(self):
        for rows in ([],[ROWS[1]],[["2026.12.16","甲","个人进展"]]):
            with self.subTest(rows=rows):
                result=read_grid(FakeGrid(rows),TARGET)
                self.assertTrue(result.current.cancelled)
                self.assertFalse(result.can_download)
                self.assertEqual(result.current.day,TARGET)
                self.assertEqual(choose(TARGET,rows),result)
    def test_mismatch(self):
        for value in [["2026.12.23","其他人",TITLE],["2026.12.23","示例同学甲","待定"]]:
            with self.assertRaises(InputError):read_grid(FakeGrid(papers=[value]),TARGET)
    def test_missing_following(self):
        self.assertIn("下次组会安排：\n\n待定",notice(read_grid(FakeGrid(ROWS[:1]),TARGET)))
    def test_next_tbd_does_not_block_current(self):
        g=FakeGrid([ROWS[0],["2026.12.30","待定",""],["2027.01.06","同学","文献汇报"]])
        out=notice(read_grid(g,TARGET))
        self.assertIn("示例同学甲 文献汇报",out)
        self.assertIn("下次组会安排：\n\n待定",out)
        self.assertNotIn("2027.01.06",out)
    def test_cancelled_with_incomplete_future(self):
        grid=FakeGrid([["2026-12-23","","停会"],["2026.12.30","",""]])
        self.assertTrue(read_grid(grid,TARGET).current.cancelled)
    def test_duplicate_day(self):
        with self.assertRaises(InputError):choose(TARGET,ROWS+[["2026.12.23","小明","进展汇报"]])
    def test_multiple_titles(self):
        with self.assertRaises(InputError):
            attach_paper(choose(TARGET,ROWS),[["2026-12-23","示例同学甲",x] for x in ("A","B")])
    def test_date(self):
        for v in ("2026.12.23","2026年12月23日","2026-12-23 (周三)","2026/12/23"):
            self.assertEqual(parse_day(v),TARGET)
        with self.assertRaises(InputError):parse_day("2026.02.31")
    def test_id(self):
        self.assertEqual(meeting_id("000 000 000"),ID)
        with self.assertRaises(InputError):meeting_id("abc")
        self.assertNotIn(ID,notice(example()[0]))
    def test_cross_platform_worker(self):
        data={"day":"2026.12.23","operation":"example","time":"晚上 19:00-22:00","room":"王克桢楼1701"}
        result=handle(data)
        again=json.loads(json.dumps(result,default=str))
        self.assertEqual(handle(dict(data,operation="render",plan=again["plan"],number=ID))["text"],result["text"])
        with patch("worker.online",return_value=example()[0]):
            self.assertNotIn(ID,handle(dict(data,operation="read"))["text"])


class Papers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"中文目录"
        self.plan=example()[0]
    def test_download(self):
        def net(url,limit):
            if "crossref" in url:
                return json.dumps({"message":{"title":[TITLE.replace("–","-")]}}).encode()
            if "semanticscholar" in url:
                return json.dumps({"title":TITLE,"openAccessPdf":{"url":"https://example.org/paper.pdf"}}).encode()
            if url=="https://example.org/paper.pdf":return PDF
            self.fail(url)
        path,kind=download(self.plan,self.root,request=net)
        self.assertEqual(kind,"公开全文")
        self.assertEqual(path.read_bytes(),PDF)
        self.assertEqual(download(self.plan,self.root,request=lambda *a:self.fail()),(path,"已存在"))
    def test_title_only(self):
        p=Plan(self.plan.current,None,TITLE)
        def net(url,limit):
            if "openalex" in url:
                return json.dumps({"results":[{"title":TITLE,"locations":[{"is_oa":True,"pdf_url":"https://example.org/paper.pdf"}]}]}).encode()
            return PDF
        self.assertTrue(download(p,self.root,request=net)[0].exists())
    def test_bad_title(self):
        with self.assertRaisesRegex(InputError,"不一致"):
            download(self.plan,self.root,request=lambda *a:b'{"message":{"title":["Not the paper"]}}')
    def test_no_html(self):
        self.assertFalse(is_pdf(b"<html>Sign in</html>"))
        with self.assertRaises(ValueError):write_once(self.root/"no.pdf",b"<html>")
        with self.assertRaises(InputError):
            download(self.plan,self.root,request=lambda *a:b'<html>Access denied</html>')
        self.assertFalse(self.root.exists())
    def test_no_overwrite(self):
        self.root.mkdir()
        file=file_path(self.root,self.plan)
        file.write_bytes(b"original")
        with self.assertRaises(InputError):download(self.plan,self.root)
        self.assertEqual(file.read_bytes(),b"original")
    def test_path_safety(self):
        p=Plan(self.plan.current,None,"../:测试\\下级"+"长"*300)
        path=file_path(self.root,p)
        self.assertEqual(path.parent,self.root)
        self.assertLess(len(path.name.encode()),245)
    def test_no_local(self):
        for url in ("https://127.0.0.1/paper.pdf","http://example.org/","file:///tmp/abc","https://[::1]/"):
            with self.assertRaises(ValueError):validate_url(url)
    def test_offline(self):
        def err(*a):raise OSError()
        with self.assertRaisesRegex(InputError,"网络"):download(self.plan,self.root,request=err)
        self.assertIn(TITLE,notice(self.plan))
    def test_preprint(self):
        def net(url,limit):
            if "crossref.org/works/" in url:
                return b'{"message":{"author":[{"family":"Teng"}]}}'
            if "crossref.org/works?" in url:
                return json.dumps({"message":{"items":[{"author":[{"family":"Teng"}],"title":[TITLE],"DOI":"10.31234/osf.io/kw9hx_v2"}]}}).encode()
            if url.startswith("https://osf.io/"):return PDF
            return b'{}'
        self.assertEqual(download(self.plan,self.root,request=net)[1],"预印本")
