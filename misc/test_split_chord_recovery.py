"""Exercise split-chord recovery using synthetic pixels and known placements."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np

from src import random_lane_analysis as lane


WIDTH, HEIGHT = 196, 20
PERMUTATION = (3, 5, 1, 7, 2, 4, 6)
PREFIX = ((3,), (4,), (5,), (6,))
SPLIT_CHART = PREFIX + ((1, 2), (7,), (1,))


def chart_events(events):
    return [{"event_no": i, "event_lanes": list(keys)} for i, keys in enumerate(events, 1)]


def frame(*, on=(), weak=(), faint=()):
    """Paint a small real detector band, with values chosen independently of issue traces."""
    rgb = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)

    def paint(keys, rows, pixels):
        for original in keys:
            target = PERMUTATION[original - 1]
            left, right = (round(WIDTH * ratio)
                           for ratio in lane.LANE_BOUNDARIES_RATIO[target - 1:target + 1])
            x = (left + right - pixels) // 2
            rgb[:rows, x:x + pixels] = 255

    paint(on, 4, 9)
    paint(weak, 1, 9)
    paint(faint, 1, 5)
    return rgb


class SplitChordRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.analysis = lane.RandomLaneAnalysis(
            enabled=True, db_path=Path(directory.name) / "charts.sqlite3", state_callback=Mock(),
        )
        self.analysis.template_error = None
        self.analysis.template_recognizer = Mock()
        self.analysis.detectors["1P"] = lane.NoteDetector((0, 0, WIDTH, HEIGHT), band=(0, HEIGHT))

    def save(self, title, events):
        analyzer = self.analysis
        key = analyzer._chart_key(title, "sp", "ANOTHER", "1P")
        analyzer._save_chart(key, {"title": title, "style": "sp", "difficulty": "ANOTHER", "level": 12},
                             chart_events(events))

    def start(self, title="test", events=SPLIT_CHART, option="RANDOM"):
        self.save(title, events)
        self.analysis.start_play(
            title=title, style="sp", difficulty="ANOTHER", level=12, play_mode="sp_1p",
        )
        self.analysis.template_recognizer.observe.return_value = option
        self.analysis.process_frame(frame())

    def capture(self, **kwargs):
        self.analysis.process_frame(frame(**kwargs))

    def event(self, *keys):
        self.capture()
        self.capture(on=keys)

    def prefix(self):
        for keys in PREFIX:
            self.event(*keys)
        self.capture()

    def split(self):
        self.capture(on=(1,), weak=(2,))
        self.capture(on=(1, 2))

    def assert_no_full_layout(self):
        result = self.analysis.get_result_lane_layout()
        self.assertTrue(not result or not result.isdecimal(), result)

    def test_split_cannot_cross_receiver_generation_or_missing_sample(self):
        for generation, sequence in ((2, 11), (1, 12)):
            self.start(option="R-RANDOM")
            self.prefix()
            self.analysis.process_frame(frame(on=(1,), weak=(2,)), 1, 10)
            self.assertTrue(self.analysis.analyzer.waiting_for_split_frame)
            self.analysis.process_frame(frame(on=(1, 2)), generation, sequence)
            self.event(7)
            self.event(1)
            self.assert_no_full_layout()
            self.assertIsNone(self.analysis._play_context)
            self.assertIsNone(self.analysis.mode)

    def test_repair_uses_exact_suffix_before_publishing_known_layout(self):
        self.start(option="R-RANDOM")
        self.prefix()
        previous = self.analysis.get_result_lane_layout()
        self.capture(on=(1,), weak=(2,))
        self.assertEqual(self.analysis.analyzer.pair_index, len(PREFIX))
        self.assertEqual(self.analysis.get_result_lane_layout(), previous)
        self.capture(on=(1, 2))
        self.event(7)  # This is a strict match but still leaves two candidates.
        self.assertEqual(self.analysis.get_result_lane_layout(), previous)
        self.assert_no_full_layout()
        self.event(1)
        self.assertEqual(self.analysis._last_state["phase"], "confirmed")
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_adjacent_actual_single_notes_stay_separate(self):
        self.start(events=PREFIX + ((1,), (2,), (7,)))
        self.prefix()
        self.capture(on=(1,), weak=(2,))
        self.assertEqual(self.analysis.analyzer.pair_index, len(PREFIX) + 1)
        self.capture(on=(1, 2))
        self.assertEqual(self.analysis._last_state["phase"], "confirmed")
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_exact_chord_path_is_unchanged(self):
        self.start()
        self.prefix()
        self.capture(on=(1, 2))
        self.assertEqual(self.analysis.analyzer.pair_index, len(PREFIX) + 1)
        self.event(7)
        self.event(1)
        self.assertEqual(self.analysis._last_state["phase"], "confirmed")
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_missing_or_ambiguous_weak_evidence_does_not_stage_a_repair(self):
        for evidence in ({}, {"faint": (2,)}, {"weak": (2, 7)}):
            with self.subTest(evidence=evidence):
                self.start()
                self.prefix()
                self.capture(on=(1,), **evidence)
                self.assertEqual(self.analysis._last_state["phase"], "failed")
                self.assert_no_full_layout()

    def test_stale_highlight_does_not_stage_repair(self):
        self.start()
        self.prefix()
        self.capture(weak=(2,))
        self.capture(on=(1,), weak=(2,))
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.assert_no_full_layout()

    def test_late_repeated_mixed_or_released_onsets_are_rejected(self):
        for case, second in (
            ("no next rise", {"on": (1,), "weak": (2,)}),
            ("leading key released", {"on": (2,)}),
            ("unexpected additional key", {"on": (1, 2, 7)}),
        ):
            with self.subTest(case=case):
                self.start()
                self.prefix()
                self.capture(on=(1,), weak=(2,))
                self.capture(**second)
                self.assertEqual(self.analysis._last_state["phase"], "failed")
                self.capture(on=(2,))
                self.capture()
                self.capture(on=(1,))  # A release/re-strike cannot rescue the previous chord.
                self.assert_no_full_layout()

    def test_later_contradiction_rejects_repair_and_preserves_old_partial(self):
        self.start()
        self.prefix()
        previous = self.analysis.get_result_lane_layout()
        self.split()
        self.event(7)
        self.event(3)  # The true following event cannot come from the split chord.
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.assertEqual(self.analysis.get_result_lane_layout(), previous)
        self.event(1)
        self.assertEqual(self.analysis.get_result_lane_layout(), previous)

    def test_two_tentative_repairs_cannot_accumulate(self):
        self.start(events=PREFIX + ((1, 2), (2, 7), (1,)))
        self.prefix()
        self.split()
        self.capture()
        self.capture(on=(2,), weak=(7,))
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.assert_no_full_layout()

    def test_pending_repair_cannot_survive_end_or_reset(self):
        for complete_second_frame in (False, True):
            with self.subTest(complete_second_frame=complete_second_frame):
                self.start()
                self.prefix()
                previous = self.analysis.get_result_lane_layout()
                self.capture(on=(1,), weak=(2,))
                if complete_second_frame:
                    self.capture(on=(1, 2))
                self.analysis.end_play()
                self.assertEqual(self.analysis.get_result_lane_layout(), previous)
                self.start()
                self.assertIsNone(self.analysis.get_result_lane_layout())
                for keys in SPLIT_CHART:
                    self.event(*keys)
                self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_no_recovery_at_end_of_reference_without_an_exact_follow_up(self):
        self.start(events=PREFIX + ((7,), (1, 2)))
        self.prefix()
        self.event(7)
        self.capture()
        self.split()
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.assert_no_full_layout()

    def test_corrected_chart_can_recover_from_unmerged_observations(self):
        self.start(title="wrong", events=PREFIX + ((3,), (1,), (2,)))
        self.save("correct", SPLIT_CHART)
        self.prefix()
        self.split()
        self.event(7)
        self.event(1)
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.analysis.end_play()
        self.assertTrue(self.analysis.correct_result_chart(
            title="correct", style="sp", difficulty="ANOTHER", level=12,
        ))
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_corrected_chart_never_reuses_previous_chart_merge(self):
        self.start(title="wrong")
        self.save("correct", PREFIX + ((1,), (2,), (7,)))
        self.prefix()
        self.split()
        self.event(7)
        self.event(3)  # This makes the tentative repair fail against the wrong chart.
        self.assertEqual(self.analysis._last_state["phase"], "failed")
        self.analysis.end_play()
        self.assertTrue(self.analysis.correct_result_chart(
            title="correct", style="sp", difficulty="ANOTHER", level=12,
        ))
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(PERMUTATION))

    def test_normal_recorder_still_records_two_rising_edges(self):
        self.start(option="REGULAR")
        self.prefix()
        self.split()
        self.assertEqual(self.analysis.recorder.events[-2]["event_lanes"], [PERMUTATION[0]])
        self.assertEqual(self.analysis.recorder.events[-1]["event_lanes"], [PERMUTATION[1]])
