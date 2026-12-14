"""Run: python3 -B -m unittest misc.test_update_sp11_difficulty"""

import unittest

from misc.update_sp11_difficulty import (
    parse_chart_title,
    parse_difficulty_html,
    update_song_database,
)
from src.classes import difficulty, play_style
from src.songinfo import OneSongInfo


class FakeSongDatabase:
    def __init__(self, songs):
        self.songs = {song.chart_id: song for song in songs}

    def search(self, title=None, play_style=None, difficulty=None):
        return next(
            (
                song for song in self.songs.values()
                if song.title == title
                and song.play_style == play_style
                and song.difficulty == difficulty
            ),
            None,
        )


class Sp11DifficultyTests(unittest.TestCase):
    def test_parses_rank_headings_and_chart_suffixes(self):
        html = """
        <html><body><h2>☆11 難易度表</h2>
        <h4>地力A (2曲)</h4><table>
          <tr><th>ver</th><th>曲名</th></tr>
          <tr><td>1</td><td><a>Alpha</a></td></tr>
          <tr><td>2</td><td>Beta(H)</td></tr>
        </table>
        <h4>個人差B (1曲)</h4><table>
          <tr><td>3</td><td>Gamma(L)</td></tr>
        </table></body></html>
        """
        table, conflicts = parse_difficulty_html(html)
        self.assertEqual(table[("Alpha", play_style.sp, difficulty.another)], "地力A")
        self.assertEqual(table[("Beta", play_style.sp, difficulty.hyper)], "地力A")
        self.assertEqual(table[("Gamma", play_style.sp, difficulty.leggendaria)], "個人差B")
        self.assertEqual(conflicts, [])

    def test_chart_suffix_defaults_to_another(self):
        self.assertEqual(parse_chart_title("Alpha"), ("Alpha", difficulty.another))
        self.assertEqual(parse_chart_title("Alpha(L)"), ("Alpha", difficulty.leggendaria))

    def test_updates_only_sp_level_11_charts(self):
        song11 = OneSongInfo("Alpha", play_style.sp, difficulty.another, 11)
        song12 = OneSongInfo("Beta", play_style.sp, difficulty.another, 12)
        sdb = FakeSongDatabase([song11, song12])
        tables = {
            "clear": {
                ("Alpha", play_style.sp, difficulty.another): "地力B",
                ("Beta", play_style.sp, difficulty.another): "地力A",
            },
            "hard": {("Alpha", play_style.sp, difficulty.another): "個人差C"},
        }
        updated, cleared, unmatched = update_song_database(sdb, tables)
        self.assertEqual(song11.sp11_clear, "地力B")
        self.assertEqual(song11.sp11_hard, "個人差C")
        self.assertIsNone(song12.sp11_clear)
        self.assertEqual(len(updated), 2)
        self.assertEqual(cleared, [])
        self.assertEqual(len(unmatched), 1)


if __name__ == "__main__":
    unittest.main()
