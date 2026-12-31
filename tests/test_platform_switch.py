"""One event, two existing numbers. Local files and a simulated calendar only."""
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ccnn import automation as a, pku, rooms, sjtu, video
from ccnn.notice import Plan, Talk

DAY = "2027-01-06"
MORNING = datetime(2027, 1, 4, 9, tzinfo=rooms.CHINA)
TERM = dict(begin=DAY, end=DAY, weekday=2, start="19:00", roomStart="19:00",
            roomEnd="21:00", purpose="ccnn 组会", video=True, room=True, watch=True)
NUMBERS = {"sjtu": "111222333", "pku": "444555666"}


class Offline(a.Live):
    def __init__(self, profile, active):
        super().__init__(profile, active)
        self.opened = []
        self.checked_slots = []

    @contextmanager
    def connect(self, channel, writing):
        self.opened.append((channel, writing))
        yield channel

    def checked(self, channel, key, event, allow):
        self.checked_slots.append((channel, allow))
        return "ours"


def simulated(store, service, now, folder, pdf):
    return a.Cycle(store, service, now, reader=lambda d: Plan(Talk(d, "示例", "个人进展"), None))


class TestPlatformSwitch(TestCase):
    def test_notice_follows_settings_and_rejects_previous_draft(self):
        with TemporaryDirectory() as temp, patch.object(sjtu, "root", return_value=Path(temp)/"sjtu"), \
                patch.object(pku, "root", return_value=Path(temp)/"pku"):
            base = Path(temp)/"scheduler"
            base.mkdir()
            def choose(name):
                term = a.spec(dict(TERM, videoProvider=name))
                config = dict(revision="one", selectedVideo=name, enabled=True, hour=9, terms=[term])
                (base/"plan.json").write_text(json.dumps(config), encoding="utf-8")
                return term

            for name, number in NUMBERS.items():
                term = choose(name)
                s = a.events([term])[0].slot("video")
                video.log_for(term).update(s, "ours", "demo", number, True)

            backend = Offline(None, lambda: True)
            def run(op):
                a.tick(dict(operation=op, revision="one", day=DAY), base=base, now=MORNING,
                       factory=lambda *_: backend, runner=simulated)
                return a.dashboard(base, MORNING)["drafts"][0]["text"]

            self.assertEqual(a.dashboard(base, MORNING)["upcoming"][0]["noticeDay"], "2027-01-04")
            text = run("auto_tick")
            self.assertIn(NUMBERS["pku"], text)
            self.assertNotIn(NUMBERS["sjtu"], text)
            self.assertCountEqual(backend.opened, [("pkuVideo", False), ("room", False)])
            self.assertCountEqual(backend.checked_slots, backend.opened)
            for name, channel in [("sjtu", "video"), ("pku", "pkuVideo")]:
                choose(name)
                backend.opened.clear()
                self.assertFalse(run("auto_tick"))  # Existing daily gate, no stale text.
                self.assertFalse(backend.opened)
                self.assertIn(NUMBERS[name], run("auto_refresh"))
                self.assertCountEqual(backend.opened, [(channel, False), ("room", False)])
            # Yesterday's PKU draft must not obscure an unchanged SJTU draft
            # when the daily job runs again after switching back to SJTU.
            choose("sjtu")
            a.tick(dict(operation="auto_tick", revision="one"), base=base,
                   now=MORNING.replace(day=5), factory=lambda *_: backend, runner=simulated)
            restored = a.dashboard(base, MORNING.replace(day=5))["drafts"][0]
            self.assertEqual(restored["videoProvider"], "sjtu")
            self.assertIn(NUMBERS["sjtu"], restored["text"])
