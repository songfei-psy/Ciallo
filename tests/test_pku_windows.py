"""Exercise the Firefox launch boundary without real accounts or live bookings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch
from types import ModuleType
import sys
from ccnn import automation,pku,video
from ccnn.notice import InputError


class BrowserModeTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ctx=Mock()
        self.ctx.pages=[Mock()]
        fake=ModuleType("playwright.sync_api")
        fake.Error=type("BrowserError",(Exception,),{})
        fake.sync_playwright=Mock()
        manager=fake.sync_playwright.return_value
        manager.__enter__=Mock(return_value=Mock())
        manager.__exit__=Mock(return_value=False)
        self.launch=manager.__enter__.return_value.firefox.launch_persistent_context
        self.launch.return_value=self.ctx
        for p in (patch.dict(sys.modules,{"playwright.sync_api":fake}),
                  patch.object(pku,"root",return_value=Path(tmp.name)),
                  patch.object(pku,"visit"),patch.object(pku,"until"),
                  patch.object(pku,"open_hall"),patch.object(pku,"keep_session"),
                  patch.object(video,"slots",return_value=[Mock(expired=Mock(return_value=False))])):
            p.start()
            self.addCleanup(p.stop)

    def check_modes(self,*headless):
        self.assertEqual([c.kwargs["headless"] for c in self.launch.call_args_list],list(headless))
        self.assertEqual(self.ctx.close.call_count,len(headless))

    def test_check_prefill_and_authorized_booking_never_show_pages(self):
        with patch.object(video,"run",return_value={}) as run:
            for op in ("video_check","video_prefill","video_book"):
                video.dispatch(dict(operation=op,videoProvider="pku",confirmed=True,visible=True))
            self.assertEqual(run.call_count,3)
        self.check_modes(True,True,True)
        self.ctx.pages[0].bring_to_front.assert_not_called()

    def test_expiry_does_not_open_interactive_login(self):
        with patch.object(pku,"until",side_effect=InputError("请重新登录北大视频")),\
             patch.object(pku,"login") as login,patch.object(video,"run") as book:
            with self.assertRaisesRegex(InputError,"请重新登录"):
                video.dispatch(dict(operation="video_book",videoProvider="pku",confirmed=True))
            login.assert_not_called()
            book.assert_not_called()
        self.check_modes(True)

    def test_background_and_probe_are_headless(self):
        service=automation.Live(None,lambda:True)
        for writing in (False,True):
            with service.connect("pkuVideo",writing):
                pass
        with patch.object(pku,"meeting_fields",side_effect=InputError("stop")):
            with self.assertRaisesRegex(InputError,"stop"):
                video.dispatch(dict(operation="video_probe",videoProvider="pku"))
        self.check_modes(True,True,True)

    def test_login_can_still_open_a_window(self):
        with patch.object(pku,"visit",side_effect=InputError("stop")):
            with self.assertRaisesRegex(InputError,"stop"):
                video.dispatch(dict(operation="video_login",videoProvider="pku"))
        self.check_modes(False)

    def test_unconfirmed_book_never_opens_browser(self):
        with self.assertRaisesRegex(InputError,"确认"):
            video.dispatch(dict(operation="video_book",videoProvider="pku"))
        self.check_modes()
