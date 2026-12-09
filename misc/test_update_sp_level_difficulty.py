"""Run: .codex-venv/bin/python -B -m unittest misc.test_update_sp_level_difficulty"""

import unittest

from misc.update_sp_level_difficulty import (
    parse_chart_title,
    parse_difficulty_rows,
    update_song_database,
)
from src.classes import difficulty, play_style
from src.songinfo import OneSongInfo
from src.result_database import _extract_songinfo_fields


class FakeSongDatabase:
    def __init__(self, songs):
        self.songs = {song.chart_id: song for song in songs}

    def search(self, title=None, play_style=None, difficulty=None):
        return next(
            (
                song
                for song in self.songs.values()
                if song.title == title
                and song.play_style == play_style
                and song.difficulty == difficulty
            ),
            None,
        )


class SpLevelDifficultyTests(unittest.TestCase):
    def test_parse_chart_title_removes_annotations(self):
        self.assertEqual(parse_chart_title("Example [H] ※"), ("Example", difficulty.hyper))
        self.assertEqual(parse_chart_title("Example [L]"), ("Example", difficulty.leggendaria))
        self.assertEqual(parse_chart_title("Example"), ("Example", None))

    def test_parse_rows_uses_rank_columns(self):
        rows = [
            ["beatmaniaⅡDX ☆10ノマゲ\"以下\"クリア難易度表"],
            ["補足", "A+", "A", "B+", "B", "C", "D", "E", "F", "F-", "超個人差"],
            ["地力譜面", "Alpha", "Beta [H]", "", "", "", "", "", "", "", "Gamma [L]"],
        ]
        parsed, conflicts = parse_difficulty_rows(rows, 10)
        self.assertEqual(conflicts, [])
        self.assertEqual(parsed[("Alpha", play_style.sp, None)], "A+")
        self.assertEqual(parsed[("Beta", play_style.sp, difficulty.hyper)], "A")
        self.assertEqual(parsed[("Gamma", play_style.sp, difficulty.leggendaria)], "超個人差")

    def test_update_only_writes_matching_level(self):
        song9 = OneSongInfo("Alpha", play_style.sp, difficulty.another, 9)
        wrong_level = OneSongInfo("Beta", play_style.sp, difficulty.another, 8)
        sdb = FakeSongDatabase([song9, wrong_level])
        tables = {
            9: {
                ("Alpha", play_style.sp, difficulty.another): "B+",
                ("Beta", play_style.sp, difficulty.another): "A",
            }
        }
        updated, cleared, unmatched = update_song_database(sdb, tables)
        self.assertEqual(song9.sp9_clear, "B+")
        self.assertIsNone(wrong_level.sp9_clear)
        self.assertEqual(len(updated), 1)
        self.assertEqual(cleared, [])
        self.assertEqual(len(unmatched), 1)

    def test_unmarked_chart_is_inferred_from_target_level(self):
        hyper9 = OneSongInfo("DXY!", play_style.sp, difficulty.hyper, 9)
        another10 = OneSongInfo("DXY!", play_style.sp, difficulty.another, 10)
        sdb = FakeSongDatabase([hyper9, another10])
        tables = {
            9: {("DXY!", play_style.sp, None): "A"},
            10: {("DXY!", play_style.sp, None): "A+"},
        }
        updated, _cleared, unmatched = update_song_database(sdb, tables)
        self.assertEqual(hyper9.sp9_clear, "A")
        self.assertEqual(another10.sp10_clear, "A+")
        self.assertEqual(len(updated), 2)
        self.assertEqual(unmatched, [])

    def test_songinfo_field_is_serialized_for_html(self):
        song = OneSongInfo(
            "Alpha", play_style.sp, difficulty.another, 10, sp10_clear="A+"
        )
        self.assertEqual(_extract_songinfo_fields(song)["sp_level_clear"], "A+")


if __name__ == "__main__":
    unittest.main()
