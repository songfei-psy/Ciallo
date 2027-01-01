"""Offline tests for the native browser transport (no real profiles)."""
from io import StringIO
from unittest import TestCase
from unittest.mock import patch
from ccnn import webkit as wk, sheet, pku, sjtu, portal
from ccnn.notice import InputError
import json, re


class Transport(TestCase):
    def test_frame_boundaries_and_redaction(self):
        out = StringIO()
        with patch('sys.stdout',out), patch('sys.stdin',StringIO('{"result":"x"}\n{"error":"bad private url"}\n')):
            self.assertEqual(wk.call('url', page=1),'x')
            with self.assertRaises(wk.Error) as e:
                wk.call('close',page=1)
        self.assertNotIn('private', str(e.exception))
        self.assertEqual([json.loads(x)['wk'] for x in out.getvalue().splitlines()],['url','close'])

    def test_context_cleanup_and_popup_identity(self):
        replies = [True,1,[1,2],[1,2],True]
        with patch.object(wk,'call',side_effect=replies) as send:
            with self.assertRaises(InputError):
                with wk.context('pku',True) as ctx:
                    first = ctx.new_page()
                    self.assertIs(first,ctx.pages[0])
                    self.assertIs(first,ctx.pages[0])
                    raise InputError('stop')
        self.assertEqual(send.call_args_list[0].kwargs,{'service':'pku','visible':True})
        self.assertEqual(send.call_args_list[-1].args,('end',))

    def test_webkit_does_not_load_playwright_or_export_sessions(self):
        with patch.dict('os.environ',CIALLO_WEBKIT='1'), patch.object(wk,'call',return_value=True) as send:
            with pku.browser() as ctx:
                self.assertIsInstance(ctx,wk.Context)
            self.assertEqual(send.call_args_list[0].kwargs,{'service':'pku','visible':False})
            self.assertFalse(hasattr(ctx,'cookies'))

    def test_login_only_explicit(self):
        with patch.dict('os.environ',CIALLO_WEBKIT='1'),patch.object(wk,'call',side_effect=wk.Error) as send:
            for fn,service in [(sjtu.session,'sjtu'),(portal.site,'room')]:
                for flag in (False,True):
                    with self.assertRaises(InputError):
                        with fn(visible=flag):
                            self.fail()
                    self.assertEqual(send.call_args_list[-1].kwargs,{'service':service,'visible':flag})

    def test_locator_data_not_executable(self):
        ctx=wk.Context()
        page=wk.Page(ctx,1)
        private='"; throw Error("oops"); //'
        with patch.object(wk,'call',return_value={'ok':True,'value':True}) as send:
            page.get_by_text(re.compile('登录',re.I)).nth(0).fill(private)
            args=send.call_args.kwargs
            self.assertEqual(args['data']['value'],private)
            self.assertNotIn(private,str(args['data']['steps']))
            self.assertEqual(send.call_count,1)

    def test_strict_errors_do_not_retry_actions(self):
        p=wk.Page(wk.Context(),1)
        with patch.object(wk,'call',return_value={'invalid':True}) as send:
            with self.assertRaises(wk.Error):
                p.locator('button').click()
            self.assertEqual(send.call_count,1)

    def test_no_cookie_files_for_native_rooms(self):
        with patch.dict('os.environ',CIALLO_WEBKIT='1'),patch.object(wk,'call',return_value=True),\
             patch.object(wk.Context,'new_page') as new,patch.object(portal,'remember') as save:
            new.return_value.url=portal.STATUS_URL
            with portal.site():
                pass
            save.assert_not_called()


    def test_webkit_booking_still_requires_explicit_confirmation(self):
        from worker import handle
        from unittest.mock import Mock
        item=Mock()
        item.expired.return_value=False
        with patch.dict("os.environ",CIALLO_WEBKIT="1"), patch.object(wk,"call") as send, \
                patch("ccnn.rooms.slots",return_value=[item]),patch.object(portal,"contact_fields",return_value={}):
            for platform in ("sjtu","pku"):
                with self.assertRaisesRegex(InputError,"请先确认"):
                    handle(dict(operation="video_book",videoProvider=platform))
            for payload in ({"agreement":portal.RULE},{"confirmed":True}):
                with self.assertRaisesRegex(InputError,"请确认预约须知"):
                    handle(dict(operation="room_book",**payload))
            send.assert_not_called()

    def test_webkit_keeps_release_data_directories(self):
        from ccnn.automation import root
        with patch.dict("os.environ",CIALLO_WEBKIT="1"):
            base=portal.data_dir().parent
            self.assertEqual(base.name,"CCNN")
            self.assertEqual(pku.root(),base/"video-pku")
            self.assertEqual(sjtu.root(),base/"video")
            self.assertEqual(root(),base/"automation")

    def test_native_sheet_reads_several_titles_on_the_same_row(self):
        from datetime import date
        url="https://docs.qq.com/sheet/DExample123"
        cells={"A1":"日期","B1":"姓名","C1":"汇报类型","D1":"备注",
               "A2":"2027.01.06","B2":"示例","C2":"文献汇报",
               "D2":"First article","E2":"Second article"}
        def respond(cmd,**kwargs):
            if cmd=="begin":
                self.assertEqual(kwargs,dict(service="sheet",visible=False))
            if cmd=="url": return url
            if cmd=="new": return 1
            if cmd!="sheet": return True
            data=kwargs["data"]
            if data["op"]=="read":
                return {"selected":True,"value":cells.get(data["arg"],"")}
            return {"ready":True,"tab":data["arg"]=="汇报名单"}
        with patch.dict("os.environ",CIALLO_WEBKIT="1"),patch.object(wk,"call",side_effect=respond),\
                patch("ccnn.webkit.time.sleep"):
            result=sheet.online(date(2027,1,6),url=url)
        self.assertEqual(result.title,"First article")
        self.assertEqual(result.additional[0].title,"Second article")

    def test_native_rejects_wrong_sheet_on_return(self):
        url="https://docs.qq.com/sheet/DExample123"
        with patch.object(wk,"call",side_effect=[True,1,True,url,url+"changed",True]):
            with self.assertRaisesRegex(InputError,"文档地址变化"):
                wk.visit_sheet(url,lambda grid:True)

    def test_sheet_never_treats_an_unselected_address_as_a_week_off(self):
        grid=wk.Grid(wk.Page(wk.Context(),1))
        with patch.object(wk,"call",return_value={"selected":False}),patch("ccnn.webkit.time.sleep"),\
                patch("ccnn.webkit.time.monotonic",side_effect=[0,4]):
            with self.assertRaisesRegex(InputError,"未选中"):
                grid.cell("A5")

    def test_ambiguity_does_not_trigger_second_sheet_request(self):
        cases=[{"selected":True,"value":s} for s in ("A","B","C","D")]
        with patch.object(wk,"call",side_effect=[{},*cases[:2],{},*cases[2:]]),patch("ccnn.webkit.time.sleep"):
            with self.assertRaisesRegex(InputError,"内容仍在变化"):
                wk.Grid(wk.Page(wk.Context(),1)).cell("A5")
