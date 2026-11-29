"""Run: .codex-venv/bin/python -B -m unittest misc.test_score_viewer_release"""

import datetime
import unittest

from src.classes import average_release, clear_lamp, detect_mode, difficulty, play_style
from src.result import OneBestData, OneResult, PlayOption
from src.score_viewer import format_average_release


class ScoreViewerReleaseTests(unittest.TestCase):
    def test_last_played_uses_newer_official_csv_date(self):
        imported_at = int(datetime.datetime(2026, 11, 29, 12, 34).timestamp())
        best = OneBestData()
        best.last_result = OneResult(
            title="TEST SONG",
            play_style=play_style.sp,
            difficulty=difficulty.another,
            lamp=clear_lamp.hard,
            timestamp=int(datetime.datetime(2026, 11, 28, 12, 34).timestamp()),
            playspeed=None,
            option=PlayOption(),
            detect_mode=detect_mode.select,
            score=1800,
            bp=20,
            registered_at=imported_at,
        )

        self.assertEqual(best.last_play_date, "2026-11-29 12:34")

    def test_formats_summary_and_ten_second_timeline(self):
        summary, detail = format_average_release(
            average_release([25.0, 40.0, None], interval_seconds=10.0)
        )

        self.assertEqual(summary, "32.5 / 3区間")
        self.assertIn("0–10秒: 25.0 ms", detail)
        self.assertIn("10–20秒: 40.0 ms", detail)
        self.assertIn("20–30秒: ---", detail)

    def test_uses_saved_interval_for_timeline(self):
        summary, detail = format_average_release(
            average_release([25.0, 30.0], interval_seconds=5.0)
        )

        self.assertEqual(summary, "27.5 / 2区間")
        self.assertIn("記録区間: 2（1区間5秒）", detail)
        self.assertIn("0–5秒: 25.0 ms", detail)
        self.assertIn("5–10秒: 30.0 ms", detail)

    def test_uses_release_sample_counts_for_overall_average(self):
        summary, detail = format_average_release(
            average_release(
                [20.0, 40.0],
                interval_seconds=10.0,
                release_sample_counts=[3, 1],
            )
        )

        self.assertEqual(summary, "25.0 / 2区間")
        self.assertIn("平均: 25.0 ms", detail)

    def test_returns_empty_text_without_release_data(self):
        self.assertEqual(format_average_release(None), ("", ""))
        self.assertEqual(
            format_average_release(average_release([], interval_seconds=10.0)),
            ("", ""),
        )


if __name__ == "__main__":
    unittest.main()
