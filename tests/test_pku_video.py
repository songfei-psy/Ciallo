"""Isolated, offline PKU and provider routing tests. No real profiles or network."""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, Mock
from ccnn import automation as a, pku, rooms, video, sjtu
from ccnn.notice import Plan, Talk, InputError
from worker import handle

CFG=dict(videoProvider="pku",month="2027-01",weekday=2,start="19:00",purpose="ccnn 组会")
TERM=dict(CFG,begin="2027-01-06",end="2027-01-27",roomStart="19:00",roomEnd="21:00",room=False,video=True,watch=True)
S=video.slots(CFG)[0]
DAY=S.day.isoformat()
NOW=datetime(2026,12,31,16,tzinfo=rooms.CHINA)
ID="001234567"
FIELDS={"email":"office@example.edu","reason":"研究小组学术交流，预计三十人参加。"}


class Portal:
    def __init__(self,code="free",after="submitted"):
        self.code=code
        self.after=after
        self.calls=[]
        self.date_verified=True

    def inspect(self,s):
        if s.day!=S.day:
            return "free","other",""
        return self.code,"demo",ID if self.code in ("resource","submitted","rejected","ours") else ""

    def prefill(self,s):
        self.calls.append(("fill",self.code))
        return "未提交"

    def submit(self,s):
        self.calls.append(("write",self.code))
        self.code=self.after


class Tests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        for target in [patch.object(sjtu,"root",return_value=self.base/"sjtu"),
                       patch.object(pku,"root",return_value=self.base/"pku"),
                       patch.object(video,"beijing",return_value=NOW),patch.object(a,"root",return_value=self.base/"jobs")]:
            target.start()
            self.addCleanup(target.stop)
        self.log=video.log_for(CFG)

    def test_legacy_keys_and_signup(self):
        for bad in ("",None,False,"x","PKU"):
            with self.assertRaises(InputError):
                video.slots(dict(CFG,videoProvider=bad))
        old=dict(TERM)
        del old["videoProvider"]
        default=a.spec(old)
        prior=a.events([default])[0]
        e=a.events([a.spec(TERM)])[0]
        self.assertEqual(prior.slot("video").room,"SJTU")
        self.assertEqual(e.slot("video").room,"PKU")
        self.assertNotEqual(e.identity,prior.identity)
        self.assertEqual(e.slot("room"),prior.slot("room"))
        self.assertFalse(a.writes(e.term,"video"))
        self.assertEqual(e.identity,a.events([a.spec(e.term)])[0].identity)
        for invalid in (dict(e.term,videoProvider="sjtu"),dict(e.term,watch=False,monitor=[])):
            with self.assertRaises(InputError):
                a.events([invalid])

    def test_isolated_numbers_and_passwords(self):
        sj=video.log_for({})
        original=video.slots(dict(CFG,videoProvider="sjtu"))[0]
        sj.update(original,"ours","交大","123123123",True)
        self.assertEqual(video.local(S,self.log,NOW)["code"],"new")
        row=video.inspect(S,Portal(),self.log)
        self.assertEqual(row["code"],"free")
        self.assertTrue(row["peer"])
        self.assertEqual(row["number"],"")
        self.assertFalse(self.log.find(S.day,S.start,S.end))
        self.log.update(S,"submitted","等待",ID)
        req=dict(day=DAY,time="晚上 19:00-22:00",room="1701",operation="read")
        with patch("worker.online",return_value=Plan(Talk(S.day,"演示","个人进展"),None)):
            self.assertEqual(handle(req)["number"],"123123123")
            self.assertFalse(handle(dict(req,videoProvider="pku"))["number"])
            self.log.update(S,"ours","锁定",ID,True)
            result=handle(dict(req,videoProvider="pku"))
            self.assertEqual(result["number"],ID)
            self.assertIn("270106",result["text"])
            self.assertNotIn("123123123",result["text"])
            self.assertEqual(handle(req)["number"],"123123123")

    def test_token_cannot_follow_provider(self):
        ticket=self.log.ticket(CFG,[DAY])
        with self.assertRaises(InputError):
            self.log.consume(dict(CFG,videoProvider="sjtu"),ticket,[DAY])
        with self.assertRaises(InputError):
            video.log_for({}).consume(CFG,ticket,[DAY])

    def test_request_and_followup(self):
        portal=Portal("resource")
        review=video.run(dict(CFG,operation="video_check"),portal)
        self.assertEqual(review["rows"][0]["code"],"resource")
        self.assertFalse(portal.calls)
        self.assertTrue(review["token"])
        result=video.run(dict(CFG,operation="video_book",confirmed=True,token=review["token"],selected=[DAY]),portal)
        self.assertEqual(portal.calls,[("fill","resource"),("write","resource")])
        self.assertEqual(result["rows"][0]["code"],"submitted")
        self.assertEqual(video.local(S,self.log,NOW)["number"],ID)
        self.assertFalse(self.log.match(DAY,"19:00-22:00",CFG["purpose"]))
        portal.code="resource"
        self.assertEqual(video.inspect(S,portal,self.log)["code"],"review")
        portal.code="ours"
        self.assertEqual(video.inspect(S,portal,self.log)["code"],"ours")
        self.assertEqual(self.log.match(DAY,"19:00-22:00",CFG["purpose"]),ID)

    def test_no_submission_on_preview_or_uncertainty(self):
        portal=Portal(after="unknown")
        video.run(dict(CFG,operation="video_prefill",selected=[DAY]),portal)
        self.assertEqual(portal.calls,[("fill","free")])
        ticket=video.run(dict(CFG,operation="video_check"),portal)["token"]
        result=video.run(dict(CFG,operation="video_book",confirmed=True,selected=[DAY,"2027-01-13"],token=ticket),portal)
        self.assertEqual(result["rows"][0]["code"],"unknown")
        self.assertEqual(len(portal.calls),3)
        self.assertFalse(self.log.find(S.day,S.start,S.end))

    def test_schedule_switching(self):
        calls=[]
        class Mixed(a.Live):
            @contextmanager
            def connect(self,k,writing):
                calls.append((k,writing))
                yield Portal()
        tasks=[a.spec(dict(TERM,videoProvider="sjtu")),a.spec(dict(TERM,begin="2027-01-15"))]
        service=Mixed(None,lambda:True)
        a.Cycle(a.Store(self.base),service,NOW).run(tasks)
        self.assertEqual(calls,[("video",False),("pkuVideo",False)])
        self.assertTrue(any("北大云视频" in s for s in a.audit(TERM,NOW,service)["lines"]))

    def test_contact_and_hosts(self):
        self.assertTrue(handle(dict(CFG,operation="video_profile",pkuContact=FIELDS))["ok"])
        for invalid in [{},dict(FIELDS,email="a@b"),dict(FIELDS,reason="短"),dict(FIELDS,reason="a"*301)]:
            with self.assertRaises(InputError):
                pku.contact(invalid)
        for url in ("http://process.pku.edu.cn/","https://evil.pku.edu.cn/","https://process.pku.edu.cn.example.com/","https://process.pku.edu.cn@evil.example.com/"):
            self.assertFalse(pku.school(SimpleNamespace(url=url),True))
        self.assertTrue(pku.school(SimpleNamespace(url="https://process-443.w.pku.edu.cn/v2/matter/start"),True))
        for d in ("pku.edu.cn","iaaa.pku.edu.cn","idp.pku.edu.cn","qq.com","example.com"):
            self.assertFalse(pku.allowed_cookie(dict(domain=d,secure=True,expires=-1)))

    def test_results(self):
        for label,state in [("预定成功，系统将在会后回收资源","ours"),("资源锁定成功","ours"),("已提交审批","submitted"),("已通过","submitted"),
                            ("资源不足","rejected"),("申请失败","rejected"),("未预约成功","rejected"),("已取消","rejected")]:
            self.assertEqual(pku.resource_result("腾讯会议号 001-234-567 "+label,ID)[0],state)
        self.assertEqual(pku.resource_result("123456789 锁定成功",ID)[0],"review")

    def test_calendar(self):
        rows=[["2027/01/06 周三 19:00 - 22:00","CCNN组会","001 234 567","详情"]]
        events=pku.parse_list(rows)
        self.assertEqual(pku.classify(S,events)[0],"resource")
        self.assertEqual(pku.classify(S,events+events)[0],"review")
        self.assertEqual(pku.classify(S,pku.parse_list([],True))[0],"free")
        rows[0][0]="2027/01/06 19:30-22:30"
        self.assertEqual(pku.classify(S,pku.parse_list(rows))[0],"busy")
        rows[0][0]="2027/01/06 19:00"
        self.assertEqual(pku.classify(S,pku.parse_list(rows))[0],"review")
        for bad in ([],[["invalid"]],[["明天","CCNN","123"]]):
            with self.assertRaises(InputError):
                pku.parse_list(bad)

    def test_login_and_audit_never_fall_back(self):
        with patch.object(pku,"login",return_value={"message":"已登录"}),patch.object(sjtu,"login",side_effect=AssertionError):
            self.assertTrue(handle(dict(CFG,operation="video_login")))
        with patch.object(pku,"session",side_effect=InputError("请重新登录北大视频")),patch.object(sjtu,"session",side_effect=AssertionError):
            res=a.Cycle(a.Store(self.base),a.Live(None,lambda:True),NOW).run([a.spec(TERM)])
            self.assertEqual(res["needs_login"],["pkuVideo"])
            self.assertEqual(list(a.dashboard(self.base,NOW)["sessions"]),["pkuVideo"])

    def test_detail_has_to_match_same_id_date_and_start(self):
        text="会议号 001-234-567\n2027/01/06 19:00 - 22:00"
        self.assertEqual(pku.time_in_detail(text,S.day,"19:00",ID),"22:00")
        for bad in [text.replace("567","111"),text.replace("19:00","19:30"),text.replace("/06","/08"),text.replace("- 22:00","")]:
            self.assertFalse(pku.time_in_detail(bad,S.day,S.start,ID))

    def cloud(self):
        obj=pku.Cloud(Mock(),Mock(),Mock(),FIELDS,lambda:True)
        stubs={}
        for name,value in [("edu",True),("school_form",Mock()),("fill_school",100),("fill_meeting",None),
                           ("verify_school",Mock()),("verify_meeting",Mock()),("history",None),("list_page",[])]:
            ctx=patch.object(pku,name,return_value=value)
            stubs[name]=ctx.start()
            self.addCleanup(ctx.stop)
        mid=Mock()
        mid.input_value.return_value=""
        mid.fill.side_effect=lambda x:setattr(mid.input_value,"return_value",x)
        mapping=patch.object(pku,"school_fields",return_value=(None,mid,None,None))
        mapping.start()
        self.addCleanup(mapping.stop)
        stubs["mid"]=mid
        obj.list=Mock()
        obj.records=Mock()
        return obj,stubs

    def test_two_step_integration(self):
        obj,stub=self.cloud()
        events=[(S.day,S.start,S.end,S.purpose,ID)]
        stub["list_page"].side_effect=[[],[],[],events]
        stub["history"].side_effect=[None,("ours","资源锁定成功",ID)]
        with patch.object(rooms,"beijing",return_value=NOW):
            self.assertEqual(obj.inspect(S)[0],"free")
            self.assertIn("100 人",obj.prefill(S))
            stub["verify_school"].return_value.click.assert_not_called()
            stub["verify_meeting"].return_value.click.assert_not_called()
            obj.submit(S)
            self.assertEqual(obj.inspect(S)[0],"ours")
            self.assertTrue(obj.date_verified)
            stub["verify_meeting"].return_value.click.assert_called_once()
            stub["verify_school"].return_value.click.assert_called_once()
            stub["fill_school"].assert_called_once_with(stub["school_form"].return_value,FIELDS,"")
            stub["mid"].fill.assert_called_once_with(ID)
            stub["verify_school"].assert_called_with(stub["school_form"].return_value,FIELDS,ID,100)
            self.assertIn("100 人",obj.inspect(S)[1])
            with self.assertRaises(InputError):
                obj.submit(S)

    def test_existing_education_meeting_does_not_create_another(self):
        obj,stub=self.cloud()
        stub["list_page"].return_value=[(S.day,S.start,S.end,S.purpose,ID)]
        with patch.object(rooms,"beijing",return_value=NOW):
            self.assertEqual(obj.inspect(S)[0],"resource")
            obj.prefill(S)
            obj.submit(S)
        stub["fill_meeting"].assert_not_called()
        stub["verify_meeting"].assert_not_called()
        stub["verify_school"].return_value.click.assert_called_once()
        self.assertEqual(obj.inspect(S)[0],"unverified")
        self.assertFalse(obj.date_verified)

    def test_no_submit_if_changed_during_prefill(self):
        obj,stub=self.cloud()
        obj.inspect(S)
        stub["list_page"].return_value=[(S.day,S.start,S.end,S.purpose,ID)]
        with self.assertRaises(InputError):
            obj.prefill(S)
        stub["fill_school"].assert_not_called()

    def test_stop_between_stages(self):
        obj,stub=self.cloud()
        stub["list_page"].side_effect=[[],[],[],[(S.day,S.start,S.end,S.purpose,ID)]]
        obj.active=Mock(side_effect=[True,True,False])
        with patch.object(rooms,"beijing",return_value=NOW):
            obj.inspect(S)
            obj.prefill(S)
            obj.submit(S)
        self.assertEqual(obj.inspect(S)[0],"resource")
        stub["verify_meeting"].return_value.click.assert_called_once()
        stub["verify_school"].return_value.click.assert_not_called()

    def test_previously_free_becomes_existing(self):
        portal=Portal()
        token=video.run(dict(CFG,operation="video_check"),portal)["token"]
        portal.code="resource"
        out=video.run(dict(CFG,operation="video_book",token=token,confirmed=True,selected=[DAY]),portal)
        self.assertEqual(out["rows"][0]["code"],"review")
        self.assertFalse(portal.calls)

    def test_auto_claim_account_separation(self):
        service=a.Live(None,lambda:True)
        e=a.events([a.spec(dict(TERM,watch=False))])[0]
        cloud=Portal("resource","ours")
        self.assertEqual(service.checked(cloud,"video",e,True),"ours")
        self.assertEqual(service.verified(e),(ID,True))
        self.assertEqual(cloud.calls,[("fill","resource"),("write","resource")])
        self.assertEqual(service.checked(cloud,"video",e,True),"ours")
        self.assertEqual(len(cloud.calls),2)

    def test_other_account_never_masks_current_account(self):
        for chosen,peer in (("pku","sjtu"),("sjtu","pku")):
            with self.subTest(chosen=chosen):
                cfg=dict(CFG,videoProvider=chosen)
                other=dict(CFG,videoProvider=peer)
                original=video.slots(other)[0]
                log=video.log_for(other)
                log.update(original,"ours","on other","123123123",True)
                self.assertEqual(handle(dict(cfg,operation="video_plan"))["rows"][0]["code"],"new")
                page=Portal(after="ours")
                read=video.run(dict(cfg,operation="video_check"),page)
                first=read["rows"][0]
                self.assertEqual(first["code"],"free")
                self.assertEqual(first["videoProvider"],chosen)
                self.assertEqual(first["number"],"")
                self.assertTrue(first["peer"])
                self.assertTrue(read["token"])
                self.assertNotIn("123123123",str(read))
                video.run(dict(cfg,operation="video_prefill",selected=[DAY]),page)
                self.assertEqual(page.calls,[("fill","free")])
                denied=video.run(dict(cfg,operation="video_book",confirmed=True,token=read["token"],selected=[DAY]),page)
                self.assertEqual(denied["rows"][0]["code"],"review")
                self.assertEqual(len(page.calls),1)
                event=a.events([a.spec(dict(TERM,videoProvider=chosen,watch=False))])[0]
                self.assertEqual(a.Live(None,lambda:True).checked(page,"video",event,True),"other")
                self.assertEqual(len(page.calls),1)
                read=video.run(dict(cfg,operation="video_check"),page)
                ok=video.run(dict(cfg,operation="video_book",confirmed=True,token=read["token"],selected=[DAY],keepOtherDates=[DAY]),page)
                self.assertEqual(ok["rows"][0]["number"],ID)
                self.assertEqual(log.find(S.day,S.start,S.end),"123123123")
                for ch in (cfg,other):
                    with video.log_for(ch).db() as db:
                        for table in ("numbers","receipts","dated","steps"):
                            db.execute("DELETE FROM "+table)

    def test_peer_cannot_hide_conflict_or_real_pku_id(self):
        original=video.slots(dict(CFG,videoProvider="sjtu"))[0]
        video.log_for({}).update(original,"ours","original","123123123")
        self.assertEqual(video.inspect(S,Portal("busy"),self.log)["code"],"busy")
        r=video.inspect(S,Portal("ours"),self.log)
        self.assertEqual((r["number"],r["code"]),(ID,"ours"))
        self.assertNotIn("peer",r)

    def test_separate_labeled_timestamps(self):
        text=("会议详情\nccnn 组会\n会议号 "+ID+"\n开始时间\n2027年01月06日 19:00\n"
              "结束时间\n2027年01月06日 22:00\n时区 (GMT+08:00) 中国标准时间")
        self.assertEqual(pku.time_in_detail(text,S.day,"19:00",ID),"22:00")
        for bad in [text.replace("06日 22","07日 22"),text.replace("开始时间","创建时间"),
                    text.replace("中国标准时间","其他时区"),text.replace(ID,"111222333"),
                    text.replace("22:00","17:00"),text.replace("19:00","19:30"),text+"\n结束时间 2027年01月06日 21:00"]:
            self.assertFalse(pku.time_in_detail(bad,S.day,"19:00",ID))

    def test_unknown_recovered_only_as_manual_resource(self):
        self.log.update(S,"unknown","之前未取得详情")
        portal=Portal("resource")
        portal.no_applications_for=ID
        self.assertEqual(video.inspect(S,portal,self.log)["code"],"review")
        checked=video.run(dict(CFG,operation="video_check"),portal)
        self.assertEqual(checked["rows"][0]["number"],ID)
        self.assertTrue(checked["rows"][0]["resumeOnly"])
        self.assertEqual(self.log.lookup(S)[0],"unknown")
        self.assertFalse(self.log.claim(S))
        self.assertFalse(portal.calls)
        res=video.run(dict(CFG,operation="video_book",confirmed=True,selected=[DAY],token=checked["token"]),portal)
        self.assertEqual(res["rows"][0]["code"],"submitted")
        self.assertEqual(portal.calls,[("fill","resource"),("write","resource")])
        self.assertEqual(video.inspect(S,portal,self.log,manual=True)["code"],"submitted")
        portal.code="resource"
        self.assertEqual(video.inspect(S,portal,self.log,manual=True)["code"],"review")

    def test_unknown_still_blocks_automatic_or_uncertain_meetings(self):
        self.log.update(S,"unknown","上次失败")
        portal=Portal("resource")
        for wrong in (None,"","123456789"):
            portal.no_applications_for=wrong
            self.assertEqual(video.inspect(S,portal,self.log,manual=True)["code"],"review")
        portal.no_applications_for=ID
        self.assertEqual(video.run(dict(CFG,operation="video_check",background=True),portal)["rows"][0]["code"],"review")
        checked=video.run(dict(CFG,operation="video_check"),portal)
        portal.code="free"
        result=video.run(dict(CFG,operation="video_book",confirmed=True,selected=[DAY],token=checked["token"]),portal)
        self.assertEqual(result["rows"][0]["code"],"review")
        self.assertFalse(portal.calls)

    def test_resume_cannot_overwrite_another_pending_receipt(self):
        self.log.update(S,"unknown","原回执未知")
        portal=Portal("resource")
        portal.no_applications_for=ID
        checked=video.run(dict(CFG,operation="video_check"),portal)
        self.log.update(S,"unverified","新的提交待核对",ID)
        self.assertFalse(self.log.claim(S,resume_only=True))
        result=video.run(dict(CFG,operation="video_book",confirmed=True,selected=[DAY],token=checked["token"]),portal)
        self.assertEqual(result["rows"][0]["code"],"review")
        self.assertFalse(portal.calls)
