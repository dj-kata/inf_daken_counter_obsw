"""Run with QT_QPA_PLATFORM=offscreen for headless tests."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from src.classes import play_style
from src.result import OneBestData
from src.score_viewer import ScoreViewer


def make_score(title, style=play_style.sp, level=10):
    score = OneBestData()
    score.title = title
    score.style = style
    if level is not None:
        score.songinfo = SimpleNamespace(level=level)
    return score


class ScoreViewerFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.config = SimpleNamespace(
            score_viewer_geometry=[], score_viewer_style="SP",
            score_viewer_levels=list(range(1, 13)), score_viewer_challenge_mode=False,
            score_viewer_sort_column=3, score_viewer_sort_order=0, save_config=Mock(),
        )
        self.db = Mock()
        self.db.search.return_value = []
        self.db.get_all_best_results.return_value = {}
        self.viewer = ScoreViewer(self.config, self.db)
        self.addCleanup(self.viewer.deleteLater)
        self.load(make_score("Alpha"), make_score("Beta"))

    def load(self, *scores):
        self.db.get_all_best_results.return_value = {
            (s.title, s.style, s.difficulty, s.is_battle): s for s in scores
        }
        self.viewer.refresh_data()

    def test_typing_updates_once_without_saving(self):
        viewer = self.viewer
        timeout = QSignalSpy(viewer._search_timer.timeout)
        with patch.object(viewer, "update_table", wraps=viewer.update_table) as update:
            QTest.keyClicks(viewer.search_box, "ALP")
            update.assert_not_called()
            self.assertTrue(timeout.wait(1000))
            update.assert_called_once()
        self.assertEqual(viewer.table.rowCount(), 1)
        self.assertEqual(viewer.table.item(0, 3).text(), "Alpha")
        self.config.save_config.assert_not_called()

    def test_enter_and_clear_apply_immediately(self):
        viewer = self.viewer
        viewer.search_box.setText("bet")
        QTest.keyClick(viewer.search_box, Qt.Key_Return)
        self.assertEqual(viewer.table.rowCount(), 1)
        self.assertFalse(viewer._search_timer.isActive())
        viewer.search_box.setText("other")
        viewer.search_box.clear()
        self.assertEqual(viewer.table.rowCount(), 2)
        self.assertFalse(viewer._search_timer.isActive())
        self.config.save_config.assert_not_called()

    def test_style_change_applies_pending_search_and_saves_once(self):
        viewer = self.viewer
        self.load(make_score("Alpha", play_style.dp), make_score("Beta", play_style.dp))
        viewer.search_box.setText("bet")
        viewer.style_buttons["DP"].click()
        self.assertFalse(viewer._search_timer.isActive())
        self.assertEqual(viewer.table.rowCount(), 1)
        self.assertEqual(self.config.score_viewer_style, "DP")
        self.config.save_config.assert_called_once()

    def test_unknown_level_is_only_shown_with_all_levels(self):
        viewer = self.viewer
        self.load(make_score("Alpha", play_style.dp, None), make_score("Beta", play_style.dp))
        viewer.style_buttons["DP"].click()
        self.assertEqual(viewer.table.item(0, 1).text(), "☆?")
        self.assertEqual(viewer.table.item(1, 3).text(), "Beta")
        self.assertTrue(viewer.table.isSortingEnabled())
        viewer.level_checkboxes[1].click()
        self.assertEqual(viewer.table.rowCount(), 1)
        self.assertEqual(viewer.table.item(0, 3).text(), "Beta")

    def test_unknown_difficulty_does_not_leave_following_rows_blank(self):
        unknown = make_score("Alpha", level=12)
        unknown.difficulty = None
        self.load(unknown, make_score("Beta", level=12))

        self.assertEqual(self.viewer.table.rowCount(), 2)
        rows = {
            self.viewer.table.item(row, 3).text(): self.viewer.table.item(row, 4).text()
            for row in range(self.viewer.table.rowCount())
        }
        self.assertEqual(rows, {"Alpha": "?", "Beta": "SPH"})

    def test_bad_row_does_not_prevent_other_rows_from_displaying(self):
        self.load(make_score("Alpha"), make_score("Beta"))
        fill_row = self.viewer._fill_table_row

        def fail_alpha(row, score, show_bpi):
            if score.title == "Alpha":
                raise ValueError("broken row")
            fill_row(row, score, show_bpi)

        with patch.object(self.viewer, "_fill_table_row", side_effect=fail_alpha):
            self.viewer.update_table()

        self.assertEqual(self.viewer.table.rowCount(), 1)
        self.assertEqual(self.viewer.table.item(0, 3).text(), "Beta")
        self.assertIn("表示できないデータ: 1件", self.viewer.statusBar().currentMessage())

    def test_refresh_keeps_battle_separate_and_clears_deleted_details(self):
        viewer = self.viewer
        normal = make_score("Alpha", play_style.dp)
        battle = make_score("Alpha", play_style.dp)
        battle.last_result = SimpleNamespace(option=SimpleNamespace(battle=True), timestamp=0)
        viewer.current_selected_score = make_score("Alpha", play_style.dp)
        viewer.current_selected_score.last_result = battle.last_result
        self.load(normal, battle)
        self.assertIs(viewer.current_selected_score, battle)
        self.assertTrue(self.db.search.call_args.kwargs["battle"])
        self.assertTrue(viewer.playlog_title_label.text())
        self.load(normal)
        self.assertIsNone(viewer.current_selected_score)
        self.assertEqual(viewer.playlog_title_label.text(), "")
        self.assertEqual(viewer.rival_table.rowCount(), 0)
