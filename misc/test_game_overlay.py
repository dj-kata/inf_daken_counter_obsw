"""Run: QT_QPA_PLATFORM=offscreen .codex-venv/bin/python -B -m unittest misc.test_game_overlay"""

import inspect
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QTime, Qt
from PySide6.QtWidgets import QApplication, QTabWidget

from src.classes import detect_mode
from src.config import Config
from src.game_overlay import (DAILY_STATS_CLOCK_HEIGHT, DAILY_STATS_SIZE, DailyStatsOverlay,
                              GameOverlay, LOG_RECTS,
                              RANDOM_PROFILES, SELECT_DIFFICULTY_RECT, OverlayWindow,
                              RandomLaneOverlay, daily_stats_rect,
                              daily_stats_period_matches, daily_stats_values, lane_colors,
                              log_display_options, scaled_rect,
                              select_difficulty_lines, select_difficulty_rows, valid_lane_layout,
                              visible_overlay)


class GameOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Config(str(Path(temp.name) / 'config.json'))
        self.state = {'phase': 'confirmed', 'side': '1P', 'layout': '3172654'}
        color_key = patch('src.game_overlay._USE_COLOR_KEY', False)
        color_key.start()
        self.addCleanup(color_key.stop)

    def test_legacy_config_defaults_and_new_settings_round_trip(self):
        Path(self.config.config_file).write_text('{}', encoding='utf-8')
        config = Config(self.config.config_file)
        self.assertFalse(config.enable_game_overlay)
        self.assertFalse(config.overlay_show_lane_numbers)
        self.assertFalse(config.overlay_daily_stats_clock)
        self.assertFalse(config.enable_sp11_difficulty_display)
        self.assertFalse(config.enable_sp_level_difficulty_display)
        for key in ('random_lane', 'song_history', 'today_results', 'missing_chart',
                    'chart_difficulty', 'chart_play_stats', 'daily_stats'):
            self.assertTrue(getattr(config, 'overlay_' + key))
        config.enable_game_overlay = True
        config.overlay_song_history = False
        config.overlay_chart_play_stats = False
        config.overlay_show_lane_numbers = True
        config.overlay_daily_stats_period = 'non_play'
        config.overlay_daily_stats_clock = True
        config.enable_sp11_difficulty_display = True
        config.enable_sp_level_difficulty_display = True
        config.save_config()
        saved = Config(config.config_file)
        self.assertTrue(saved.enable_game_overlay)
        self.assertFalse(saved.overlay_song_history)
        self.assertTrue(saved.overlay_random_lane)
        self.assertTrue(saved.overlay_today_results)
        self.assertTrue(saved.overlay_missing_chart)
        self.assertTrue(saved.overlay_chart_difficulty)
        self.assertFalse(saved.overlay_chart_play_stats)
        self.assertTrue(saved.overlay_daily_stats)
        self.assertEqual(saved.overlay_daily_stats_position, 'top_left')
        self.assertEqual(saved.overlay_daily_stats_period, 'non_play')
        self.assertTrue(saved.overlay_daily_stats_clock)
        self.assertEqual(saved.overlay_song_history_size, 'small')
        self.assertEqual(saved.overlay_today_results_size, 'small')
        self.assertTrue(saved.overlay_show_lane_numbers)
        self.assertTrue(saved.enable_sp11_difficulty_display)
        self.assertTrue(saved.enable_sp_level_difficulty_display)
        Path(self.config.config_file).write_text(
            '{"overlay_log_size": "medium", "overlay_daily_stats_period": "invalid"}',
            encoding='utf-8'
        )
        migrated = Config(self.config.config_file)
        self.assertEqual(migrated.overlay_song_history_size, 'medium')
        self.assertEqual(migrated.overlay_today_results_size, 'medium')
        self.assertEqual(migrated.overlay_daily_stats_period, 'always')

    def test_dialog_both_languages_apply_and_cancel(self):
        from src.config_dialog import ConfigDialog
        for language, label in (('ja', 'オーバーレイ'), ('en', 'Overlay')):
            with self.subTest(language=language):
                self.config.language = language
                self.config.enable_game_overlay = False
                self.config.overlay_random_lane = True
                self.config.overlay_chart_play_stats = True
                self.config.overlay_show_lane_numbers = False
                self.config.overlay_song_history_size = 'small'
                self.config.overlay_today_results_size = 'small'
                self.config.overlay_daily_stats_period = 'always'
                self.config.overlay_daily_stats_clock = False
                dialog = ConfigDialog(self.config)
                self.addCleanup(dialog.deleteLater)
                tabs = dialog.findChild(QTabWidget)
                self.assertIn(label, [tabs.tabText(i) for i in range(tabs.count())])
                self.assertFalse(dialog.overlay_items_group.isEnabled())
                self.assertFalse(dialog.overlay_log_format_group.isEnabled())
                self.assertFalse(dialog.overlay_show_lane_numbers_check.isChecked())
                self.assertFalse(dialog.overlay_daily_stats_clock_check.isChecked())
                self.assertTrue(all(check.isChecked() for check in dialog.overlay_item_checks.values()))
                original = Path(self.config.config_file).read_bytes()
                dialog.enable_game_overlay_check.setChecked(True)
                self.assertTrue(dialog.overlay_items_group.isEnabled())
                self.assertTrue(dialog.overlay_log_format_group.isEnabled())
                dialog.overlay_item_checks['daily_stats'].setChecked(False)
                self.assertFalse(dialog.overlay_daily_stats_clock_check.isEnabled())
                dialog.overlay_item_checks['daily_stats'].setChecked(True)
                self.assertTrue(dialog.overlay_daily_stats_clock_check.isEnabled())
                dialog.overlay_daily_stats_clock_check.setChecked(True)
                dialog.overlay_item_checks['random_lane'].setChecked(False)
                dialog.overlay_item_checks['chart_play_stats'].setChecked(False)
                dialog.overlay_show_lane_numbers_check.setChecked(True)
                dialog.overlay_log_size_combos['song_history'].setCurrentIndex(
                    dialog.overlay_log_size_combos['song_history'].findData('large')
                )
                dialog.overlay_log_size_combos['today_results'].setCurrentIndex(
                    dialog.overlay_log_size_combos['today_results'].findData('medium')
                )
                dialog.overlay_daily_stats_period_combo.setCurrentIndex(
                    dialog.overlay_daily_stats_period_combo.findData('result_only')
                )
                dialog.reject()
                self.assertFalse(self.config.enable_game_overlay)
                self.assertTrue(self.config.overlay_chart_play_stats)
                self.assertFalse(self.config.overlay_show_lane_numbers)
                self.assertEqual(self.config.overlay_song_history_size, 'small')
                self.assertEqual(self.config.overlay_today_results_size, 'small')
                self.assertEqual(self.config.overlay_daily_stats_period, 'always')
                self.assertFalse(self.config.overlay_daily_stats_clock)
                self.assertEqual(Path(self.config.config_file).read_bytes(), original)
                dialog.accept()
                saved = Config(self.config.config_file)
                self.assertTrue(saved.enable_game_overlay)
                self.assertFalse(saved.overlay_random_lane)
                self.assertTrue(saved.overlay_song_history)
                self.assertTrue(saved.overlay_show_lane_numbers)
                self.assertEqual(saved.overlay_song_history_size, 'large')
                self.assertEqual(saved.overlay_today_results_size, 'medium')
                self.assertEqual(saved.overlay_daily_stats_period, 'result_only')
                self.assertTrue(saved.overlay_daily_stats_clock)
                reopened = ConfigDialog(saved)
                self.addCleanup(reopened.deleteLater)
                reopened.enable_game_overlay_check.setChecked(False)
                self.assertFalse(reopened.overlay_item_checks['random_lane'].isChecked())
                self.assertFalse(reopened.overlay_item_checks['chart_play_stats'].isChecked())
                self.assertTrue(reopened.overlay_item_checks['today_results'].isChecked())
                self.assertTrue(reopened.overlay_show_lane_numbers_check.isChecked())
                self.assertFalse(reopened.overlay_log_format_group.isEnabled())

    def test_modes_and_independent_toggles(self):
        config = self.config
        self.assertIsNone(visible_overlay(config, detect_mode.result, self.state))
        config.enable_game_overlay = True
        config.enable_random_lane_analysis = True
        for mode, key in ((detect_mode.play, 'random_lane'), (detect_mode.result, 'song_history'),
                          (detect_mode.select, 'today_results')):
            with self.subTest(mode=mode):
                self.assertEqual(visible_overlay(config, mode, self.state), key)
                setattr(config, 'overlay_' + key, False)
                self.assertIsNone(visible_overlay(config, mode, self.state))
                setattr(config, 'overlay_' + key, True)
                self.assertIsNone(visible_overlay(config, mode, self.state, capture_ready=False))
        for mode in (detect_mode.init, detect_mode.option):
            self.assertIsNone(visible_overlay(config, mode, self.state))

    def test_random_rejects_stale_disabled_or_invalid_state(self):
        self.config.enable_game_overlay = True
        self.config.enable_random_lane_analysis = True
        for changes in ({'phase': 'idle'}, {'side': None}, {'layout': ''}, {'layout': '???????'}):
            self.assertIsNone(visible_overlay(self.config, detect_mode.play, self.state | changes))
        self.config.enable_random_lane_analysis = False
        self.assertIsNone(visible_overlay(self.config, detect_mode.play, self.state))

    def test_partial_layout_validation_and_app_colors(self):
        for layout in ('1234567', '7654321', '?1??B?W', 'WBWBWBW'):
            self.assertTrue(valid_lane_layout(layout), layout)
        for layout in (None, '', '???????', '123456', '12345678', '1123456', 'WWWWW??', 'BBBB???', '<img!!!'):
            self.assertFalse(valid_lane_layout(layout), layout)
        self.assertEqual(lane_colors('1'), ('#ffffff', '#d00000'))
        self.assertEqual(lane_colors('2'), ('#0066cc', '#ffff00'))
        self.assertEqual(lane_colors('3'), ('#ffffff', '#000000'))
        self.assertEqual(lane_colors('B'), lane_colors('2'))
        self.assertEqual(lane_colors('?')[0], '#777777')

    def test_geometry_scales_and_tracks_negative_monitor_origin(self):
        self.assertEqual(scaled_rect((160, 532, 348, 71), (0, 0, 1920, 1080)),
                         (160, 532, 348, 71))
        self.assertEqual(scaled_rect((160, 532, 348, 72), (-1280, -720, 0, 0)),
                         (-1173, -365, 232, 48))

    def test_daily_stats_positions_are_inside_all_four_corners(self):
        width, height = DAILY_STATS_SIZE
        self.assertEqual(DAILY_STATS_SIZE, (390, 58))
        self.assertEqual(daily_stats_rect('top_left'), (18, 18, width, height))
        self.assertEqual(daily_stats_rect('top_right'), (1920 - 18 - width, 18, width, height))
        self.assertEqual(daily_stats_rect('bottom_left'), (18, 1080 - 18 - height, width, height))
        self.assertEqual(daily_stats_rect('bottom_right'),
                         (1920 - 18 - width, 1080 - 18 - height, width, height))
        clock_height = height + DAILY_STATS_CLOCK_HEIGHT
        self.assertEqual(
            daily_stats_rect('bottom_right', True),
            (1920 - 18 - width, 1080 - 18 - clock_height, width, clock_height),
        )

    def test_daily_stats_values_never_use_commas(self):
        self.assertEqual(daily_stats_values({
            'playcount': 1234,
            'notes': 567890,
            'score_rate': '9,876.54%',
        }), (
            ('PLAY', '1234'),
            ('NOTES', '567890'),
            ('RATE', '9876.54%'),
        ))

    def test_daily_stats_has_no_today_heading(self):
        self.assertNotIn("'TODAY'", inspect.getsource(DailyStatsOverlay.paint_content))

    def test_daily_stats_periods(self):
        modes = tuple(detect_mode)
        self.assertTrue(all(daily_stats_period_matches('always', mode) for mode in modes))
        self.assertEqual(
            [mode for mode in modes if daily_stats_period_matches('non_play', mode)],
            [mode for mode in modes if mode != detect_mode.play],
        )
        self.assertEqual(
            [mode for mode in modes if daily_stats_period_matches('result_only', mode)],
            [detect_mode.result],
        )
        self.assertTrue(daily_stats_period_matches('unknown', detect_mode.play))

    def test_visible_native_overlay_periodically_reasserts_topmost(self):
        window = OverlayWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        set_window_pos = Mock(return_value=True)
        user32 = Mock(SetWindowPos=set_window_pos)
        with patch('src.game_overlay.sys.platform', 'win32'), \
                patch('src.game_overlay.ctypes.windll', create=True) as windll, \
                patch('src.game_overlay.time.monotonic', side_effect=(1.0, 1.5, 2.0)):
            windll.user32 = user32
            window.present((10, 20, 300, 80))
            window.present((10, 20, 300, 80))
            window.present((10, 20, 300, 80))
        self.assertEqual(set_window_pos.call_count, 2)

    def test_selection_difficulty_uses_existing_chart_metadata(self):
        self.assertEqual(select_difficulty_lines({
            'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
            'sp12_clear': '地力A', 'sp12_hard': '個人差A+',
            'katate_enabled': True, 'katate_band': 7,
        }), [
            '☆12 SPA  ノマゲ 地力A  /  ハード 個人差A+',
            '片手難易度  ☆12-7',
        ])
        self.assertEqual(select_difficulty_lines({
            'style': 'dp', 'difficulty': 'ANOTHER', 'level': 12, 'dp_unofficial': 12.4,
            'dp_ereter_easy': 11.8, 'dp_ereter_hard': 12.1, 'dp_ereter_exh': 12.6,
        }), [
            '☆12 DPA  DP非公式難易度  12.4',
            'ereter.net  EC 11.8  /  HC 12.1  /  EXH 12.6',
        ])
        rows = select_difficulty_rows({
            'style': 'sp', 'difficulty': 'HYPER', 'level': 11,
            'sp11_clear': '地力C', 'sp11_hard': '地力B',
            'sp11_enabled': True,
        })
        self.assertIn(('☆11', '#ffeb3b'), rows[0])
        self.assertIn((' SPH', '#ffff44'), rows[0])
        self.assertIn(('地力C', '#b6ff70'), rows[0])
        self.assertIn(('地力B', '#ffb060'), rows[0])
        self.assertEqual(select_difficulty_rows({
            'style': 'sp', 'difficulty': 'HYPER', 'level': 11,
            'sp11_clear': '地力C', 'sp11_hard': '地力B',
            'sp11_enabled': False,
        }), [])
        ereter_row = select_difficulty_rows({
            'style': 'dp', 'difficulty': 'ANOTHER', 'level': 12,
            'dp_ereter_easy': 11.8, 'dp_ereter_hard': 12.1, 'dp_ereter_exh': 12.6,
        })[0]
        self.assertIn(('ereter.net  ', '#e1bee7'), ereter_row)
        self.assertIn(('EC ', '#ce93d8'), ereter_row)
        self.assertIn(('11.8', '#96ff6e'), ereter_row)
        self.assertIn(('12.1', '#ff5069'), ereter_row)
        self.assertIn(('12.6', '#ffeb46'), ereter_row)
        self.assertEqual(select_difficulty_lines({
            'style': 'sp', 'difficulty': 'ANOTHER', 'level': 10,
            'sp_level_enabled': True, 'sp_level_clear': 'A+',
        }), ['☆10 SPA  ノマゲ以下難易度  A+'])

    def test_log_size_changes_inner_scale_without_changing_viewport(self):
        self.assertEqual(log_display_options('song_history', 'small'), (1.0, None))
        self.assertEqual(log_display_options('song_history', 'medium'), (1.25, 16))
        self.assertEqual(log_display_options('song_history', 'large'), (1.5, 13))
        self.assertEqual(log_display_options('today_results', 'small'), (1.0, None))
        self.assertEqual(log_display_options('today_results', 'medium'), (1.25, 5))
        self.assertEqual(log_display_options('today_results', 'large'), (1.5, 4))

    def test_compact_today_log_hides_bpi_and_keeps_text_options(self):
        script = (Path(__file__).resolve().parents[1] / 'template' / 'game_overlay.js').read_text(
            encoding='utf-8'
        )
        template = (Path(__file__).resolve().parents[1] / 'template' / 'today_result.html').read_text(
            encoding='utf-8'
        )
        self.assertIn('td.col-bpi { display: none !important; }', script)
        self.assertIn('.lane-option-original { display: inline !important; }', script)
        self.assertIn('.lane-option-numbers { display: none !important; }', script)
        self.assertIn('td.col-level .normal-level-display', script)
        self.assertIn('td.col-level .overlay-official-level', script)
        self.assertIn('<span class="overlay-official-level">☆', template)
        self.assertIn('<span class="normal-level-display">', template)

    def test_sized_history_changes_only_result_row_fonts(self):
        script = (Path(__file__).resolve().parents[1] / 'template' / 'game_overlay.js').read_text(
            encoding='utf-8'
        )
        self.assertIn('sizedHistoryRows = !isTodayResults && textScale > 1', script)
        self.assertIn('.game-overlay-history-rows #result td {', script)
        self.assertIn('font-size: ${24 * textScale}px !important;', script)
        self.assertIn('overflow: visible !important; text-overflow: clip !important;', script)
        self.assertIn('.game-overlay-history-rows #result td:nth-child(1) {', script)
        self.assertIn('width: ${200 * textScale}px !important;', script)
        self.assertIn('width: ${40 * textScale}px !important;', script)
        self.assertIn('width: ${180 * textScale}px !important;', script)
        self.assertNotIn(
            '.game-overlay-history-rows #result td {\n'
            '            overflow: hidden', script
        )
        self.assertNotIn(
            '.game-overlay-history-rows #result .option-text {\n'
            '            display: block !important; overflow: hidden', script
        )
        self.assertNotIn('.game-overlay-history-rows .title-card', script)
        self.assertNotIn('.game-overlay-history-rows .best-section', script)

    def test_log_rectangles_stay_inside_marked_screen_areas(self):
        for item, safe in (('song_history', (559, 353, 1352, 952)),
                           ('today_results', (18, 611, 590, 799))):
            with self.subTest(item=item):
                x, y, width, height = LOG_RECTS[item]
                self.assertGreaterEqual(x, safe[0])
                self.assertGreaterEqual(y, safe[1])
                self.assertLessEqual(x + width, safe[2])
                self.assertLessEqual(y + height, safe[3])

    def test_difficulty_panel_matches_marked_area_without_overlap(self):
        _, warning_y, _, warning_h = (925, 407, 305, 80)
        difficulty_x, difficulty_y, difficulty_w, difficulty_h = SELECT_DIFFICULTY_RECT
        today_x, _, today_w, _ = LOG_RECTS['today_results']
        self.assertEqual(SELECT_DIFFICULTY_RECT, (628, 667, 620, 80))
        self.assertGreaterEqual(difficulty_y, warning_y + warning_h + 8)
        self.assertLessEqual(today_x + today_w, difficulty_x)
        self.assertLessEqual(difficulty_x + difficulty_w, 1248)
        self.assertLessEqual(difficulty_y + difficulty_h, 747)

    def test_random_panels_stay_beside_scratch_below_note_field(self):
        # Full HD keyboard interiors measured from both 1P layouts and 2P.
        # These remain below the note field even when LIFT is disabled.
        safe_areas = {'1P': (168, 730, 507, 826), '2P': (1413, 730, 1752, 826)}
        for side, (x, y, scale) in RANDOM_PROFILES.items():
            for bbox in ((0, 0, 1920, 1080), (0, 0, 2560, 1440),
                         (-2560, -1440, 0, 0)):
                with self.subTest(side=side, bbox=bbox):
                    left, top, right, bottom = safe_areas[side]
                    safe_x, safe_y, safe_w, safe_h = scaled_rect(
                        (left, top, right - left, bottom - top), bbox)
                    px, py, width, height = scaled_rect(
                        (x, y, 470 * scale, 96 * scale), bbox)
                    self.assertGreaterEqual(px, safe_x)
                    self.assertGreaterEqual(py, safe_y)
                    self.assertLessEqual(px + width, safe_x + safe_w)
                    self.assertLessEqual(py + height, safe_y + safe_h)

    def test_color_key_fallback_keys_out_only_empty_pixels(self):
        with patch('src.game_overlay._USE_COLOR_KEY', True):
            panel = DailyStatsOverlay()
        self.addCleanup(panel.deleteLater)
        panel.set_data({'playcount': 1, 'notes': 2, 'score_rate': '3.00%'})
        panel.resize(*DAILY_STATS_SIZE)
        image = panel.grab().toImage()
        self.assertEqual(image.pixelColor(0, 0), OverlayWindow.COLOR_KEY)
        center = image.pixelColor(DAILY_STATS_SIZE[0] // 2, DAILY_STATS_SIZE[1] // 2)
        self.assertNotEqual(center, OverlayWindow.COLOR_KEY)
        self.assertEqual(center.alpha(), 255)

    def test_native_panel_draws_colors_without_accepting_input(self):
        window = RandomLaneOverlay()
        self.addCleanup(window.close)
        window.set_layout('1234567')
        window.resize(470, 96)
        image = window.grab().toImage()
        self.assertEqual(image.pixelColor(20, 20).name(), '#ffffff')
        self.assertEqual(image.pixelColor(80, 20).name(), '#0066cc')
        self.assertTrue(window.windowFlags() & Qt.WindowTransparentForInput)
        self.assertTrue(window.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        self.assertTrue(window.testAttribute(Qt.WA_ShowWithoutActivating))

    def test_controller_switches_hides_disables_and_releases_windows(self):
        self.config.enable_game_overlay = True
        self.config.enable_random_lane_analysis = True
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay') as html_class:
            manager.update(detect_mode.play, self.state, 9876)
            self.assertTrue(manager.random_window.isVisible())
            self.assertEqual(manager.random_window._desktop_rect, (170, 755, 329, 67))
            html_class.assert_not_called()
            manager.update(detect_mode.result, self.state, 9876)
            self.assertFalse(manager.random_window.isVisible())
            html_class.return_value.set_source.assert_called_with(
                'song_history', 9876, show_lane_numbers=False, max_rows=None, text_scale=1.0
            )
            html_class.return_value.present.assert_called_with(LOG_RECTS['song_history'])
            manager.update(detect_mode.select, self.state, 9876)
            html_class.return_value.set_source.assert_called_with(
                'today_results', 9876, show_lane_numbers=False, max_rows=None, text_scale=1.0
            )
            html_class.return_value.present.assert_called_with(LOG_RECTS['today_results'])
            manager.update(detect_mode.option, self.state, 9876)
            html_class.return_value.hide.assert_called()
            self.config.enable_game_overlay = False
            manager.set_config(self.config)
            self.assertIsNone(manager.random_window)
            self.assertIsNone(manager.log_window)
            html_class.return_value.close.assert_called_once()
            html_class.return_value.deleteLater.assert_called_once()

    def test_daily_stats_stays_visible_when_capture_is_temporarily_unavailable(self):
        self.config.enable_game_overlay = True
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)):
            manager.update(detect_mode.init, {}, 8767, capture_ready=False, daily_stats={
                'playcount': 12, 'notes': 3456, 'score_rate': '78.90%',
            })
        self.assertTrue(manager.daily_stats_window.isVisible())
        self.assertEqual(manager.daily_stats_window._desktop_rect, daily_stats_rect('top_left'))

    def test_daily_stats_period_is_applied(self):
        self.config.enable_game_overlay = True
        self.config.overlay_daily_stats_period = 'non_play'
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay'):
            manager.update(detect_mode.select, {}, 8767)
            self.assertTrue(manager.daily_stats_window.isVisible())
            manager.update(detect_mode.play, {}, 8767)
            self.assertFalse(manager.daily_stats_window.isVisible())
            self.config.overlay_daily_stats_period = 'result_only'
            manager.update(detect_mode.select, {}, 8767)
            self.assertFalse(manager.daily_stats_window.isVisible())
            manager.update(detect_mode.result, {}, 8767)
            self.assertTrue(manager.daily_stats_window.isVisible())

    def test_clock_uses_local_24_hour_time_with_no_seconds(self):
        panel = DailyStatsOverlay()
        self.addCleanup(panel.deleteLater)
        with patch('src.game_overlay.QTime') as times, patch.object(panel, 'update') as repaint:
            times.currentTime.return_value = QTime(9, 5, 0)
            panel.set_data({}, show_clock=True)
            self.assertEqual(panel.clock_text, '09:05')
            times.currentTime.return_value = QTime(9, 5, 59)
            panel.set_data({}, show_clock=True)
            repaint.assert_called_once()
            for hour, minute, expected in ((23, 59, '23:59'), (0, 0, '00:00')):
                times.currentTime.return_value = QTime(hour, minute)
                panel.set_data({}, show_clock=True)
                self.assertEqual(panel.clock_text, expected)
            self.assertEqual(repaint.call_count, 3)

    def test_clock_adds_a_row_inside_daily_stats_panel(self):
        self.config.enable_game_overlay = True
        self.config.overlay_daily_stats_position = 'bottom_right'
        self.config.overlay_daily_stats_period = 'non_play'
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        bbox = (-1920, 25, 0, 1105)
        with patch.object(manager, '_target_bbox', return_value=bbox) as target_bbox:
            manager.update(detect_mode.init, {}, 8767, capture_ready=False)
            panel = manager.daily_stats_window
            self.assertTrue(panel.isVisible())
            self.assertFalse(panel.show_clock)
            self.config.overlay_daily_stats_clock = True
            manager.update(detect_mode.init, {}, 8767, capture_ready=False)
            self.assertIs(manager.daily_stats_window, panel)
            self.assertTrue(panel.show_clock)
            self.assertEqual(
                panel._desktop_rect,
                scaled_rect(daily_stats_rect('bottom_right', True), bbox),
            )
            self.assertTrue(panel.windowFlags() & Qt.WindowTransparentForInput)
            self.assertTrue(panel.testAttribute(Qt.WA_TransparentForMouseEvents))
            moved_bbox = (-2560, -55, -1280, 665)
            target_bbox.return_value = moved_bbox
            manager.update(detect_mode.init, {}, 8767)
            self.assertEqual(
                panel._desktop_rect,
                scaled_rect(daily_stats_rect('bottom_right', True), moved_bbox),
            )
            manager.update(detect_mode.play, {}, 8767)
            self.assertFalse(panel.isVisible())
            manager.update(detect_mode.init, {}, 8767)
            self.assertTrue(panel.isVisible())
            target_bbox.return_value = None
            manager.update(detect_mode.init, {}, 8767)
            self.assertFalse(panel.isVisible())
            target_bbox.return_value = bbox
            manager.update(detect_mode.init, {}, 8767)
            self.config.overlay_daily_stats_clock = False
            manager.update(detect_mode.init, {}, 8767)
            self.assertTrue(panel.isVisible())
            self.assertFalse(panel.show_clock)
            self.assertEqual(
                panel._desktop_rect,
                scaled_rect(daily_stats_rect('bottom_right'), bbox),
            )
            self.config.overlay_daily_stats_clock = True
            self.config.overlay_daily_stats = False
            manager.update(detect_mode.init, {}, 8767)
            self.assertFalse(panel.isVisible())
            manager.set_config(self.config)
            self.assertIsNone(manager.daily_stats_window)

    def test_lane_number_setting_is_shared_by_both_log_screens(self):
        self.config.enable_game_overlay = True
        self.config.overlay_show_lane_numbers = True
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay') as html_class:
            for mode, item in ((detect_mode.result, 'song_history'), (detect_mode.select, 'today_results')):
                manager.update(mode, {}, 8767)
                html_class.return_value.set_source.assert_called_with(
                    item, 8767, show_lane_numbers=True, max_rows=None, text_scale=1.0
                )

    def test_log_size_setting_applies_to_result_and_selection_logs(self):
        self.config.enable_game_overlay = True
        self.config.overlay_song_history_size = 'large'
        self.config.overlay_today_results_size = 'medium'
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay') as html_class:
            manager.update(detect_mode.result, {}, 8767)
            html_class.return_value.set_source.assert_called_with(
                'song_history', 8767, show_lane_numbers=False, max_rows=13, text_scale=1.5
            )
            html_class.return_value.present.assert_called_with(LOG_RECTS['song_history'])
            manager.update(detect_mode.select, {}, 8767)
            html_class.return_value.set_source.assert_called_with(
                'today_results', 8767, show_lane_numbers=False, max_rows=5, text_scale=1.25
            )
            html_class.return_value.present.assert_called_with(LOG_RECTS['today_results'])

    def test_select_panels_share_the_safe_log_area(self):
        self.config.enable_game_overlay = True
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        select_data = {
            'style': 'sp', 'level': 12, 'sp12_clear': '地力A',
            'sp12_hard': '地力A+', 'missing_chart': True,
        }
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay') as html_class:
            manager.update(detect_mode.select, {}, 8767, select_data=select_data)
            self.assertTrue(manager.missing_chart_window.isVisible())
            self.assertEqual(manager.missing_chart_window._desktop_rect, (925, 407, 305, 80))
            self.assertTrue(manager.difficulty_window.isVisible())
            self.assertEqual(manager.difficulty_window._desktop_rect, SELECT_DIFFICULTY_RECT)
            html_class.return_value.set_source.assert_called_with(
                'today_results', 8767, show_lane_numbers=False, max_rows=None, text_scale=1.0
            )
            html_class.return_value.present.assert_called_with(LOG_RECTS['today_results'])

    def test_chart_play_stats_share_difficulty_panel_and_toggle_independently(self):
        self.config.enable_game_overlay = True
        self.config.overlay_today_results = False
        self.config.overlay_daily_stats = False
        manager = GameOverlay(self.config)
        self.addCleanup(manager.close)
        data = {
            'style': 'dp', 'difficulty': 'ANOTHER', 'level': 12, 'dp_unofficial': 12.4,
            'dp_ereter_easy': 11.8, 'dp_ereter_hard': 12.1, 'dp_ereter_exh': 12.6,
            'counter_play_count': 12, 'official_play_count': 37, 'last_played_at': '2026/11/28 12:34',
        }
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)):
            manager.update(detect_mode.select, {}, 8767, select_data=data)
            panel = manager.difficulty_window
            self.assertTrue(panel.isVisible())
            self.assertEqual(panel._desktop_rect, SELECT_DIFFICULTY_RECT)
            self.assertEqual(panel.rows, select_difficulty_rows(data))
            self.assertEqual(panel.play_stats, (
                [('INFDC', '12', '#b9d9ff'), ('CSV', '37', '#ffe7a3')], '2026/11/28 12:34'
            ))
            self.assertEqual(panel.grab().size().toTuple(), SELECT_DIFFICULTY_RECT[2:])
            self.config.overlay_chart_play_stats = False
            manager.update(detect_mode.select, {}, 8767, select_data=data)
            self.assertEqual(panel.rows, select_difficulty_rows(data))
            self.assertIsNone(panel.play_stats)
            self.config.overlay_chart_difficulty = False
            manager.update(detect_mode.select, {}, 8767, select_data=data)
            self.assertFalse(panel.isVisible())
            self.config.overlay_chart_play_stats = True
            manager.update(detect_mode.select, {}, 8767, select_data=data)
            self.assertTrue(panel.isVisible())
            self.assertEqual(panel.rows, [])
            self.assertEqual(len(panel.play_stats[0]), 2)
            manager.update(detect_mode.select, {}, 8767, select_data={'counter_play_count': 0})
            self.assertEqual(panel.play_stats, ([('INFDC', '0', '#b9d9ff')], '—'))
            manager.update(detect_mode.select, {}, 8767, select_data={})
            self.assertFalse(panel.isVisible())
            manager.update(detect_mode.select, {}, 8767, select_data=data, capture_ready=False)
            self.assertFalse(panel.isVisible())
            manager.update(detect_mode.option, {}, 8767, select_data=data)
            self.assertFalse(panel.isVisible())

    def test_closed_controller_cannot_reopen_during_application_shutdown(self):
        self.config.enable_game_overlay = True
        manager = GameOverlay(self.config)
        manager.close()
        with patch.object(manager, '_target_bbox') as target:
            manager.update(detect_mode.result, {}, 8767)
            target.assert_not_called()

    def test_missing_game_does_not_create_windows(self):
        self.config.enable_game_overlay = True
        manager = GameOverlay(self.config)
        with patch.object(manager, '_target_bbox', return_value=None), \
                patch('src.game_overlay.HtmlLogOverlay') as html_class:
            manager.update(detect_mode.result, {}, 8767)
            html_class.assert_not_called()

    def test_browser_failure_is_reported_once_and_retry_allowed_after_settings(self):
        self.config.enable_game_overlay = True
        callback = Mock()
        manager = GameOverlay(self.config, error_callback=callback)
        self.addCleanup(manager.close)
        with patch.object(manager, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay', side_effect=ImportError('missing browser')) as html_class, \
                patch('src.game_overlay.logger'):
            manager.update(detect_mode.result, {}, 8767)
            manager.update(detect_mode.result, {}, 8767)
            self.assertEqual(html_class.call_count, 1)
            callback.assert_called_once()
            manager.set_config(self.config)
            manager.update(detect_mode.result, {}, 8767)
            self.assertEqual(html_class.call_count, 2)


if __name__ == '__main__':
    unittest.main()
