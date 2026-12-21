import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from src.developer_api_state import DeveloperApiState, JUDGMENTS


def chart(title="A", style="sp", difficulty="another"):
    return NS(title=title, play_style=NS(name=style), difficulty=NS(name=difficulty),
              notes=500, judge=judgment(0), score=10, bp=0, lamp=NS(name="fc"),
              pre_score=0, pre_bp=99999999, pre_lamp=NS(name="noplay"), dead=False,
              option=NS(arrange="RANDOM", battle=False, assist=None, flip=None,
                        allscratch=False, regularspeed=False))


def judgment(pg):
    return NS(**dict.fromkeys(JUDGMENTS, 0) | {"pg": pg})


class Sink:
    start_error = None

    def __init__(self):
        self.messages = []

    def submit(self, topic, message, **options):
        self.messages.append((topic, message, options))

    def last(self, topic):
        return next(message for name, message, _ in reversed(self.messages) if name == topic)


class DeveloperApiStateTests(unittest.TestCase):
    def setUp(self):
        self.sink = Sink()
        self.state = DeveloperApiState(self.sink)
        self.state.seed()

    def change(self, mode, sequence=1, layout="sp_1p_l_new"):
        self.state.transition(mode, layout, sequence)

    def test_select_clears_and_does_not_reuse_recognition_failure(self):
        self.change("select")
        self.state.select(chart(), NS(level=9, notes=400))
        self.assertEqual(self.sink.last("select")["data"]["music"]["title"], "A")
        self.state.select()
        self.change("init")
        self.change("play")
        self.assertIsNone(self.sink.last("play")["data"]["music"])

    def test_layout_zero_failure_recovery_reused_frame_and_play_end(self):
        self.change("play")
        self.assertIsNone(self.sink.last("play")["data"]["judge"])
        with patch("src.developer_api_state.monotonic", side_effect=(2., 2., 2.1, 3.1, 3.2, 3.2)):
            self.assertTrue(self.state.frame(True, (1, 1)))
            zero = judgment(0)
            self.state.judge(zero)
            self.assertEqual(self.sink.last("play")["data"]["judge"]["pg"], 0)
            self.assertFalse(self.state.frame(True, (1, 1)))
            observed = self.sink.last("play")["data"]["observed_at_ms"]
            self.assertFalse(self.state.frame(True, (1, 1)))
            self.assertFalse(self.sink.last("screen")["data"]["capture_ready"])
            self.assertFalse(self.sink.last("play")["data"]["valid"])
            self.assertEqual(self.sink.last("play")["data"]["observed_at_ms"], observed)
            self.assertTrue(self.state.frame(True, (1, 2)))
            self.state.judge(zero)
            self.assertTrue(self.sink.last("play")["data"]["valid"])
        self.change("init")
        zero.pg = 99
        end = self.sink.last("play")
        self.assertFalse(end["data"]["active"])
        self.assertEqual(end["data"]["judge"]["pg"], 0)
        self.assertEqual(end["data"]["layout"], "sp_1p_l_new")

    def test_late_confirmation_follows_its_original_play_without_replacing_current(self):
        self.change("select")
        self.state.select(chart("Provisional"), NS(level=9))
        self.change("play")
        one = self.sink.last("play")["play_id"]
        self.state.judge(judgment(9))
        self.change("init")
        self.change("result")
        self.assertEqual(self.sink.last("result")["play_id"], one)
        row = chart("Official")
        detail = NS(songinfo=NS(level=10), level=10)
        self.state.track_result(row)
        self.change("init")
        self.change("play", 2)
        two = self.sink.last("play")["play_id"]
        self.assertNotEqual(one, two)
        self.change("result")
        self.assertEqual(self.sink.last("result")["play_id"], two)
        self.state.result_status(row, detail, "saved")
        event = self.sink.last("result")
        self.assertEqual(event["play_id"], one)
        self.assertTrue(event["data"]["chart_changed"])
        self.assertTrue(self.sink.messages[-1][2]["event_only"])
        self.state.result_status(row, detail, "saved")
        self.assertEqual(sum(m["data"].get("status") == "confirmed" for _, m, _ in self.sink.messages), 1)

    def test_dp_result_correction_is_used_on_quick_restart(self):
        self.change("result")
        row = chart(style="dp")
        self.state.track_result(row)
        self.state.result_status(row, NS(songinfo=None, level=11), "saved")
        self.assertIsNone(self.sink.last("result")["play_id"])
        self.change("play", 2, "dp_r_new")
        self.assertEqual(self.sink.last("play")["data"]["music"]["source"], "result")
        self.assertEqual(self.sink.last("play")["data"]["music"]["level"], 11)

    def test_result_bridge_expires_or_clears_on_capture_loss(self):
        for lost in (False, True):
            with self.subTest(lost=lost), patch("src.developer_api_state.monotonic") as clock:
                clock.return_value = 2.
                self.change("play")
                self.change("init")
                if lost:
                    self.state.frame(False)
                    clock.return_value = 3.
                else:
                    clock.return_value = 20.
                self.change("result")
                self.assertIsNone(self.sink.last("result")["play_id"])
                self.change("select")


    def test_result_resume_does_not_cross_incompatible_boundaries(self):
        for boundary in ("timeout", "capture_loss", "select", "play"):
            with self.subTest(boundary=boundary), patch("src.developer_api_state.monotonic") as clock:
                clock.return_value = 10.
                self.state = DeveloperApiState(self.sink)
                self.state.frame(True)
                self.change("play")
                self.change("result")
                row = chart()
                self.state.track_result(row)
                self.state.result_status(row, NS(songinfo=None, level=10), "saved")
                confirmed = self.sink.last("result")
                self.change("init")
                if boundary == "timeout":
                    clock.return_value += 1.1
                elif boundary == "capture_loss":
                    self.state.frame(False)
                elif boundary in ("select", "play"):
                    self.change(boundary, sequence=2)
                self.state.frame(True)
                self.state.transition("result", None, 2, result_handled=boundary in ("timeout", "capture_loss"))
                current = self.sink.last("result")
                self.assertNotEqual(current["play_id"], confirmed["play_id"])
                self.assertIsNone(current["data"]["confirmation_sequence"])
                self.assertEqual(current["data"]["status"],
                                 "unavailable" if boundary in ("timeout", "capture_loss") else "pending")

    def test_capture_gap_on_result_invalidates_even_without_mode_change(self):
        with patch("src.developer_api_state.monotonic", return_value=10.) as clock:
            self.state.frame(True, (1, 1))
            self.change("play")
            self.change("result")
            row = chart()
            self.state.track_result(row)
            self.state.result_status(row, NS(songinfo=None, level=10), "saved")
            self.assertEqual(self.sink.last("result")["data"]["status"], "confirmed")
            clock.return_value += 2.1
            self.assertFalse(self.state.frame(True, (1, 1)))
            self.assertEqual(self.sink.last("result")["data"]["status"], "unavailable")
            self.assertTrue(self.state.frame(True, (1, 2)))
            self.state.transition("result", None, 1, result_handled=True)
            self.assertEqual(self.sink.last("result")["data"]["status"], "unavailable")
            self.assertIsNone(self.sink.last("result")["play_id"])


    def test_result_context_only_confirms_first_successful_row(self):
        self.change("play")
        self.change("result")
        first, duplicate = chart("First"), chart("Late")
        detail = NS(songinfo=None, level=10)
        self.state.track_result(duplicate)
        self.change("init")
        self.change("result")
        self.state.track_result(first)
        self.state.result_status(first, detail, "saved")
        confirmed = self.sink.last("result")
        self.state.result_status(duplicate, detail, "saved")
        self.assertFalse(self.state._records)
        self.assertEqual(self.sink.last("result"), confirmed)
        self.change("init")
        self.change("result")
        restored = self.sink.last("result")
        self.assertEqual(restored["data"], confirmed["data"])
        self.assertEqual(restored["play_id"], confirmed["play_id"])
