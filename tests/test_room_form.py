"""Simulated form controls. No browser or network needed."""
from unittest import TestCase
from unittest.mock import MagicMock, patch
from datetime import date
from ccnn import portal
from ccnn.rooms import Slot
from ccnn.notice import InputError


class Form(TestCase):
    def setUp(self):
        self.slot=Slot(date(2027,1,27),"19:00","21:00","1701","ccnn 组会")
        self.data=dict(contact="模拟联系人",card="0"*10,phone="0"*11,
                       email="demo@example.invalid",detail="仅测试")
        self.page=MagicMock(url=portal.WEEK_URL)
        self.fields={}
        self.page.locator.side_effect=self.field
        self.field(".modal:visible").count.return_value=1
        self.field(".modal:visible").inner_text.return_value="1701 预约申请 "+portal.RULE
        self.field("#inputDate").input_value.return_value=self.slot.day.isoformat()
        self.field("#inputStart").input_value.return_value=self.slot.start
        self.field("#inputEnd").input_value.return_value=self.slot.end
        self.field("#inputUsername").input_value.return_value="模拟用户"
        self.check=self.field("#ckb_agree")
        self.check.is_checked.return_value=False
        self.save=self.field("#smtBtn")
        self.save.is_enabled.return_value=False
        self.check.check.side_effect=self.accept
        self.site=portal.Portal(self.page,self.data)
        self.site.prepared=self.slot
        self.site.current_room=self.slot.room
        self.site.current_resource=portal.DEFAULT_RESOURCE
        auth=patch.object(portal,"authenticated",return_value=True)
        auth.start()
        self.addCleanup(auth.stop)

    def field(self,key):
        if key not in self.fields:
            control=MagicMock()
            def fill(value):
                control.input_value.return_value=value
            control.fill.side_effect=fill
            control.evaluate.side_effect=lambda code: True if "validity.valid" in code else []
            control.get_attribute.return_value=None
            self.fields[key]=control
        return self.fields[key]

    def accept(self):
        self.check.is_checked.return_value=True
        self.save.is_enabled.return_value=True

    def authorize_mock(self):
        self.data.update(confirmed=True,agreement=portal.RULE)

    def test_only_prefill_twice_read(self):
        self.assertIn("未保存",self.site.prefill(self.slot))
        self.assertGreaterEqual(self.field("#inputCardID").input_value.call_count,2)
        self.check.check.assert_not_called()
        self.save.click.assert_not_called()

    def test_unexpected_enabled(self):
        self.save.is_enabled.return_value=True
        with self.assertRaisesRegex(InputError,"保存按钮"):
            self.site.prefill(self.slot)
        self.save.click.assert_not_called()

    def test_changed_field_in_second_read(self):
        self.field("#inputPhone").input_value.side_effect=[self.data["phone"],"x"]
        with self.assertRaisesRegex(InputError,"联系电话") as ctx:
            self.site.prefill(self.slot)
        self.assertNotIn(self.data["phone"],str(ctx.exception))
        self.check.check.assert_not_called()
        self.save.click.assert_not_called()

    def test_invalid_format(self):
        self.field("#inputEmail").evaluate.side_effect=lambda code: ["patternMismatch"]
        with self.assertRaisesRegex(InputError,"电子邮件格式不符"):
            self.site.prefill(self.slot)
        self.check.check.assert_not_called()
        self.save.click.assert_not_called()

    def test_wrong_room_before_or_after_prefill(self):
        self.authorize_mock()
        modal=self.field(".modal:visible")
        modal.inner_text.return_value="1710 预约申请 "+portal.RULE
        with self.assertRaises(InputError):
            self.site.prefill(self.slot)
        self.field("#inputUname").fill.assert_not_called()
        modal.inner_text.return_value="1701 预约申请 "+portal.RULE
        self.site.prefill(self.slot)
        self.page.url=portal.week_url("36")
        with self.assertRaises(InputError):
            self.site.submit(self.slot)
        self.check.check.assert_not_called()
        self.save.click.assert_not_called()

    def test_other_room_mock_roundtrip(self):
        from dataclasses import replace
        slot=replace(self.slot,room="1710")
        self.authorize_mock()
        self.site.prepared=slot
        self.site.current_room=slot.room
        self.site.current_resource="36"
        self.page.url=portal.week_url("36")
        self.field(".modal:visible").inner_text.return_value="1710 预约申请 "+portal.RULE
        self.site.prefill(slot)
        self.site.submit(slot)
        self.save.click.assert_called_once()

    def test_no_agreement(self):
        self.site.prefill(self.slot)
        with self.assertRaisesRegex(InputError,"尚未确认"):
            self.site.submit(self.slot)
        self.check.check.assert_not_called()
        self.save.click.assert_not_called()

    def test_page_mutation_after_confirmation(self):
        self.authorize_mock()
        self.site.prefill(self.slot)
        def changed():
            self.accept()
            self.field("#inputEnd").input_value.return_value="22:00"
        self.check.check.side_effect=changed
        with self.assertRaisesRegex(InputError,"时段"):
            self.site.submit(self.slot)
        self.save.click.assert_not_called()

    def test_successful_mock_only_once(self):
        self.authorize_mock()
        self.site.prefill(self.slot)
        self.site.submit(self.slot)
        with self.assertRaises(InputError):
            self.site.submit(self.slot)
        self.check.check.assert_called_once()
        self.save.click.assert_called_once()
