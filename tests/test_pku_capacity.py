"""PKU capacity checks against a simulated, asynchronously rendered portal menu."""
from itertools import count
from unittest import TestCase
from unittest.mock import Mock, patch
from ccnn import pku
from ccnn.notice import InputError


class CapacityTest(TestCase):
    def setUp(self):
        self.page=Mock(url="https://process-443.w.pku.edu.cn/v2/matter/start?demo=1")
        self.page.context.pages=[self.page]
        self.field=Mock()
        self.field.input_value.return_value=""
        timer=patch.object(pku.time,"monotonic",side_effect=count(0,0.5))
        timer.start()
        self.addCleanup(timer.stop)

    def option(self,title,**attrs):
        item=Mock()
        item.is_visible.return_value=True
        item.inner_text.return_value=title
        item.is_enabled.return_value=True
        item.get_attribute.side_effect=attrs.get
        return item

    def check(self):
        return pku.choose_capacity(self.page,self.field)

    def test_parsing(self):
        for value in ["50人"," 50 人\n","５０\u3000人","50\xa0人"]:
            self.assertEqual(pku.capacity(value),50)
        for value in ["150人","50人以上","剩余50人","50 人（已满）","50",None,""]:
            self.assertNotEqual(pku.capacity(value),50)

    def test_late_render_late_selection(self):
        right=self.option("50 人")
        other=self.option("150人")
        self.page.locator.return_value.all.side_effect=[[],[other],[other,right]]
        self.page.get_by_text.return_value.all.return_value=[]
        self.field.input_value.side_effect=["请选择","", "50 人"]
        self.check()
        self.field.click.assert_called_once()
        right.click.assert_called_once()
        other.click.assert_not_called()

    def test_visible_fallback_and_hidden_duplicates(self):
        old=self.option("50人")
        old.is_visible.return_value=False
        current=self.option("５０人")
        self.page.locator.return_value.all.return_value=[old]
        self.page.get_by_text.return_value.all.return_value=[current]
        self.field.input_value.side_effect=["100人","50人"]
        self.check()
        current.click.assert_called_once()
        old.click.assert_not_called()

    def test_selected(self):
        self.field.input_value.return_value="50 人"
        self.page.locator.return_value.all.return_value=[self.option("50 人")]
        self.assertEqual(self.check(),50)
        self.field.click.assert_called_once()

    def test_other_or_unidentified_options(self):
        self.page.locator.return_value.all.return_value=[]
        self.page.get_by_text.return_value.all.return_value=[]
        with self.assertRaisesRegex(InputError,"未读到.*尚未确认"):
            self.check()
        options=[self.option("300 人"),self.option("100人")]
        self.page.locator.return_value.all.return_value=options
        self.field.input_value.return_value="100人"
        self.assertEqual(self.check(),100)
        options[1].click.assert_called_once()
        options[0].click.assert_not_called()

    def test_disabled_and_unresponsive_choices(self):
        disabled=self.option("50人",disabled="")
        wrong=self.option("100人")
        good=self.option("300人")
        self.page.locator.return_value.all.return_value=[disabled,good,wrong]
        wrong.click.side_effect=TimeoutError("click failed")
        self.field.input_value.return_value="300人"
        self.assertEqual(self.check(),300)
        disabled.click.assert_not_called()
        wrong.click.assert_called_once()
        good.click.assert_called_once()

    def test_choose_alternative_if_50_does_not_stick(self):
        first,second=self.option("50人"),self.option("100人")
        self.page.locator.return_value.all.return_value=[first,second]
        second.click.side_effect=lambda **kwargs:setattr(self.field.input_value,"return_value","100 人")
        self.assertEqual(self.check(),100)
        first.click.assert_called_once()
        second.click.assert_called_once()

    def test_only_smaller_capacities(self):
        small,bigger=self.option("20 人"),self.option("30 人")
        self.page.locator.return_value.all.return_value=[small,bigger]
        self.field.input_value.return_value="30 人"
        self.assertEqual(self.check(),30)
        small.click.assert_not_called()
        bigger.click.assert_called_once()

    def test_disabled_duplicate(self):
        for attrs in [{"disabled":""},{"aria-disabled":"true"},{"class":"is-disabled"}]:
            item=self.option("50人",**attrs)
            self.page.locator.return_value.all.return_value=[item]
            with self.assertRaisesRegex(InputError,"不可选"):
                self.check()
            item.click.assert_not_called()
        self.page.locator.return_value.all.return_value=[self.option("50人"),self.option("50 人")]
        with self.assertRaisesRegex(InputError,"多个"):
            self.check()

    def test_did_not_stick(self):
        self.page.locator.return_value.all.return_value=[self.option("50人")]
        self.field.input_value.return_value="100人"
        with self.assertRaisesRegex(InputError,"未保留"):
            self.check()

    def test_wrong_form(self):
        self.page.url="https://process.pku.edu.cn/v2/matter/history"
        with self.assertRaisesRegex(InputError,"申请表"):
            self.check()
        self.field.click.assert_not_called()

    def test_actual_prefill_and_recheck(self):
        mailbox,mid,note=Mock(),Mock(),Mock()
        contact=dict(email="demo@example.org",reason="例行学术组会，预计参会人数不超过五十人。")
        mailbox.input_value.return_value=contact["email"]
        mid.input_value.return_value=""
        note.input_value.return_value=contact["reason"]
        self.field.input_value.side_effect=["","50 人","５０人","100人"]
        item=self.option("50 人")
        self.page.locator.return_value.all.return_value=[item]
        submit=Mock()
        self.page.get_by_role.return_value.all.return_value=[submit]
        with patch.object(pku,"school_fields",return_value=(mailbox,mid,self.field,note)):
            pku.fill_school(self.page,contact)
            item.click.assert_called_once()
            with self.assertRaisesRegex(InputError,"计划不符"):
                pku.verify_school(self.page,contact,"",50)
        submit.click.assert_not_called()

    def test_check_cannot_pass_if_capacity_missing(self):
        cloud=Mock()
        mid=Mock()
        mid.input_value.return_value=""
        with patch.object(pku,"session") as session,patch.object(pku,"visit"),\
             patch.object(pku,"until"),patch.object(pku,"meeting_fields"),patch.object(pku,"single"),\
             patch.object(pku,"school_form",return_value=self.page),\
             patch.object(pku,"school_fields",return_value=(None,mid,self.field,None)),\
             patch.object(pku,"choose_capacity",side_effect=InputError("未能选择人数")) as choose:
            session.return_value.__enter__.return_value=cloud
            with self.assertRaisesRegex(InputError,"未能选择人数"):
                pku.probe()
            choose.assert_called_once_with(self.page,self.field)
        cloud.submit.assert_not_called()


class SchoolFormTest(TestCase):
    def test_continue_is_limited_to_info(self):
        body=pku.LABEL+"请先使用腾讯会议教育版创建会议"
        self.assertTrue(pku.can_continue(body,1))
        self.assertTrue(pku.can_continue(pku.LABEL+"已记录您在上次填写过内容,重新开始还是继续填写?",1))
        self.assertFalse(pku.can_continue(body,2))
        self.assertFalse(pku.can_continue("其他业务",1))
        for text in ("我同意","已有草稿","我已阅读","确认承诺"):
            self.assertFalse(pku.can_continue(body+text,1))

    def test_notice_before_and_after_fields(self):
        for before_mount in (True,False):
            ctx=Mock()
            hall=Mock(url="https://process.pku.edu.cn/v2/site/index")
            start=Mock(url="https://process.pku.edu.cn/v2/matter/start")
            ctx.new_page.return_value=start
            ctx.pages=[hall,start]
            link,tip=Mock(),Mock()
            ready=pku.LABEL+"会议最大人数 申请理由"
            info=pku.LABEL+"请先使用腾讯会议教育版创建会议"
            texts=[pku.LABEL,info if before_mount else ready,ready if before_mount else ready+info,ready]
            tip_states=[[tip],[],[]] if before_mount else [[],[tip],[]]
            def exact(page,title):
                nodes=Mock()
                nodes.all.return_value=[link] if title==pku.LABEL else tip_states.pop(0)
                return nodes
            with patch.object(pku,"visit"),patch.object(pku,"exact",side_effect=exact),\
                 patch.object(pku,"read",side_effect=texts):
                self.assertIs(pku.school_form(ctx,hall),start)
            tip.click.assert_called_once()
            link.click.assert_called_once()

    def test_different_saved_meeting_kept(self):
        m,n,c,r=Mock(),Mock(),Mock(),Mock()
        n.input_value.return_value="123456789"
        fields={"email":"demo@example.org","reason":"例行学术组会，预计参会人数不超过五十人。"}
        with patch.object(pku,"school_fields",return_value=(m,n,c,r)):
            with self.assertRaisesRegex(InputError,"不同会议号"):
                pku.fill_school(Mock(),fields,"")
        c.click.assert_not_called()
        for item in (m,n,r):
            item.fill.assert_not_called()
