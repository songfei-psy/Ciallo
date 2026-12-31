"""Scheduling must stop on a reverted date, even when both times look correct."""
from datetime import date
from unittest import TestCase
from unittest.mock import Mock,patch
from ccnn import pku, rooms
from ccnn.notice import InputError


def field(value):
    item=Mock()
    item.input_value.return_value=value
    return item


class ScheduleTest(TestCase):
    def setUp(self):
        self.slot=rooms.Slot(date(2027,1,20),"19:00","22:00","PKU","ccnn 组会")
        self.page=Mock(url=pku.SCHEDULE)
        self.page.context.pages=[self.page]
        self.dates=[field("2027/01/20"),field("2027/01/20")]
        self.times=[[field("19"),field("00")],[field("22"),field("00")]]
        self.pwd=field("270120")
        p=patch.object(pku,"meeting_fields",return_value=(field(self.slot.purpose),self.dates,self.times,self.pwd))
        p.start()
        self.addCleanup(p.stop)
        self.action=Mock()
        self.page.get_by_role.return_value.all.return_value=[self.action]

    def test_exact_fields(self):
        self.assertIs(pku.verify_meeting(self.page,self.slot),self.action)
        self.action.click.assert_not_called()

    def test_start_or_end_reverts(self):
        for target in self.dates:
            target.input_value.return_value="2026/12/31"
            with self.assertRaises(InputError):
                pku.verify_meeting(self.page,self.slot)
            target.input_value.return_value="2027/01/20"
        self.action.click.assert_not_called()

    def test_time_or_password_changes(self):
        self.times[1][1].input_value.return_value="30"
        with self.assertRaises(InputError):
            pku.verify_meeting(self.page,self.slot)
        self.times[1][1].input_value.return_value="00"
        self.pwd.input_value.return_value="261231"
        with self.assertRaises(InputError):
            pku.verify_meeting(self.page,self.slot)
        self.action.click.assert_not_called()

    def test_cross_year_calendar_click(self):
        control=field("2026/12/31")
        self.page.locator.return_value.all_inner_texts.side_effect=[
            ["2026年","12月"],["2027年","1月"],["2027年","1月"],[str(i) for i in range(1,32)]]
        nav=Mock()
        self.page.locator.return_value.all.return_value=[nav]
        cell=Mock()
        cell.get_attribute.return_value=None
        cell.click.side_effect=lambda:setattr(control.input_value,"return_value","2027/01/20")
        self.page.locator.return_value.nth.return_value=cell
        pku.set_date(self.page,control,self.slot.day)
        self.page.locator.assert_any_call(".met-pagination__next-monthbtn:visible")
        nav.click.assert_called_once()
        self.page.locator.return_value.nth.assert_called_once_with(19)
        cell.click.assert_called_once()
        control.fill.assert_not_called()

    def test_adjacent_month_duplicate_numbers(self):
        labels=["29","30","31"]+[str(i) for i in range(1,32)]+["1","2"]
        self.assertEqual(pku.date_index(labels,date(2027,1,1)),3)
        self.assertEqual(pku.date_index(labels,date(2027,1,31)),33)
        self.assertIsNone(pku.date_index(labels+labels,self.slot.day))
        self.assertIsNone(pku.date_index(["20"],self.slot.day))

    def test_disabled_date_stops_before_click(self):
        self.page.locator.return_value.all_inner_texts.side_effect=[
            ["2027 年","01月"],["2027年","1 月"],[str(i) for i in range(1,32)]]
        cell=self.page.locator.return_value.nth.return_value
        cell.get_attribute.return_value="met-calendar__cell is-disabled"
        with self.assertRaisesRegex(InputError,"不可选"):
            pku.set_date(self.page,field("2027/01/06"),self.slot.day)
        cell.click.assert_not_called()

    def test_timeout_reports_stage_without_private_values(self):
        self.page.goto.side_effect=TimeoutError("private form contents")
        with self.assertRaisesRegex(InputError,"打开腾讯会议页面超时") as outcome:
            pku.visit(self.page,pku.SCHEDULE)
        self.assertNotIn("private",str(outcome.exception))
        with self.assertRaisesRegex(InputError,"未保留"):
            with pku.check_step("选择腾讯会议开始日期"):
                raise InputError("未保留所选日期")

    def test_time_field_recovers_after_first_edit_reverts(self):
        box=field("18")
        box.press_sequentially.side_effect=lambda value,**opts:setattr(box.input_value,"return_value",value)
        pku.put_schedule(self.page,box,"19","开始时间")
        box.fill.assert_called_once_with("19")
        box.press_sequentially.assert_called_once_with("19",delay=70)
        self.assertEqual(box.input_value(),"19")

    def test_repeated_time_reversion_stops(self):
        with self.assertRaisesRegex(InputError,"未保留结束时间"):
            pku.put_schedule(self.page,field("18"),"22","结束时间")
