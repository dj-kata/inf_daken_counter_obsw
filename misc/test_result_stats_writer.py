"""Run: .codex-venv/bin/python -B -m unittest misc.test_result_stats_writer"""

import unittest

from PIL import Image, ImageDraw

from src.classes import average_release, clear_lamp, difficulty, play_style
from src.result_stats_writer import ResultStatsWriter
from src.songinfo import OneSongInfo


class ResultStatsWriterReleaseGraphTests(unittest.TestCase):
    def setUp(self):
        self.writer = ResultStatsWriter()
        self.release = average_release(
            [55.0, 61.0, None, 78.0],
            interval_seconds=10.0,
            key_counts_cumulative=[0, 10, 25, 25, 40],
            other_counts_cumulative=[0, 2, 5, 6, 10],
            release_sample_counts=[9, 14, 0, 13],
        )

    def test_converts_cumulative_counts_to_interval_counts(self):
        data = self.writer._release_graph_data(self.release)

        self.assertEqual(data["values"], [55.0, 61.0, None, 78.0])
        self.assertEqual(data["key_counts"], [10, 15, 0, 15])
        self.assertEqual(data["other_counts"], [2, 3, 1, 4])
        self.assertEqual(data["average"], self.release.total)

    def test_axis_labels_are_multiples_of_ten_only(self):
        _, _, ticks = self.writer._release_axis_range_and_ticks(
            [55.0, 61.0, 78.0], self.release.total
        )

        self.assertEqual(ticks, [60, 70, 80])
        self.assertTrue(all(tick % 10 == 0 for tick in ticks))

    def test_draws_release_average_and_stacked_bar_colors(self):
        image = Image.new("RGBA", (790, 190), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        self.writer._draw_release_graph(
            draw,
            0,
            0,
            790,
            190,
            self.writer._release_graph_data(self.release),
        )

        colors = set(image.get_flattened_data())
        self.assertIn((65, 225, 255, 255), colors)
        self.assertIn((255, 220, 75, 255), colors)
        self.assertIn((55, 145, 255, 230), colors)
        self.assertIn((255, 105, 75, 230), colors)

    def test_release_graph_is_drawn_automatically_when_data_exists(self):
        image = self.writer.write_statistics(
            Image.new("RGB", (1920, 1080), (0, 0, 0)),
            title="PROMISE FOR LIFE",
            level=8,
            play_style=play_style.sp,
            difficulty=difficulty.another,
            ex_score=175,
            bp=757,
            max_notes=875,
            lamp=clear_lamp.failed,
            average_release=self.release,
        )

        self.assertIn((65, 225, 255), set(image.get_flattened_data()))

    def test_release_graph_is_not_drawn_without_data(self):
        image = self.writer.write_statistics(
            Image.new("RGB", (1920, 1080), (0, 0, 0)),
            title="PROMISE FOR LIFE",
            level=8,
            play_style=play_style.sp,
            difficulty=difficulty.another,
            ex_score=175,
            bp=757,
            max_notes=875,
            lamp=clear_lamp.failed,
            average_release=None,
        )

        self.assertNotIn((65, 225, 255), set(image.get_flattened_data()))

    def test_sp11_difficulty_respects_display_setting(self):
        song = OneSongInfo(
            "Alpha", play_style.sp, difficulty.another, 11,
            sp11_clear="地力B", sp11_hard="個人差A",
        )
        self.assertEqual(
            self.writer._format_extra_level_text(
                play_style.sp, song, None, None, enable_sp11=True
            ),
            "(地力B/個人差A)",
        )
        self.assertEqual(
            self.writer._format_extra_level_text(
                play_style.sp, song, None, None, enable_sp11=False
            ),
            "",
        )
        self.assertEqual(
            self.writer._format_sp11_extra_parts(
                play_style.sp, song, None, None, enable_sp11=True
            ),
            [
                ("(地力B", (182, 255, 112)),
                ("/", (235, 245, 255)),
                ("個人差A)", (255, 176, 96)),
            ],
        )


if __name__ == "__main__":
    unittest.main()
