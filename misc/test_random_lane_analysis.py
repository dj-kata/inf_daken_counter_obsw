"""Run: .codex-venv/bin/python -B -m unittest misc.test_random_lane_analysis."""

import ast
from contextlib import closing
import itertools
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from src.config import Config
from src.classes import difficulty, play_style
from src import random_lane_analysis as lane


class RandomLaneIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.analysis = lane.RandomLaneAnalysis(
            enabled=True, db_path=root / 'charts.sqlite3', state_callback=Mock()
        )
        self.events = [
            {'event_no': i + 1, 'event_lanes': [i % 7 + 1]}
            for i in range(7)
        ]

    def start(self, arrange='REGULAR', side='1P', title='test song'):
        from unittest.mock import Mock
        self.analysis.template_error = None
        self.analysis.template_recognizer = Mock()
        self.analysis.start_play(
            title=title, style='sp', difficulty='ANOTHER', level=12,
            play_mode=f'sp_{side.lower()}',
        )
        self.analysis._start_arrangement(arrange)

    def save_chart(self):
        self.start()
        self.analysis._save_chart(
            self.analysis.chart_key, self.analysis.chart_meta, self.events
        )

    def test_failed_registration_closes_session_once(self):
        import sqlite3
        self.start()
        self.analysis.recorder.events = self.events
        self.analysis._play_context["recording_identified"] = True
        with patch.object(self.analysis, "_save_chart", side_effect=sqlite3.OperationalError) as save, \
                patch.object(lane.logger, "warning") as warning:
            self.analysis.end_play()
            self.analysis.end_play()
            save.assert_called_once()
            warning.assert_called_once()
        self.assertIsNone(self.analysis.mode)
        self.assertFalse(self.analysis._play_context.get("registered_key"))

    def test_gap_prevents_overwrite_and_observe_reanalysis(self):
        self.save_chart()
        for option in ("REGULAR", "RANDOM"):
            self.start(option)
            key = self.analysis.chart_key
            if option == "REGULAR":
                self.analysis.recorder.events = self.events[:-1]
                self.analysis._play_context["recording_identified"] = True
            else:
                self.analysis.mode = "observe"
                self.analysis.analyzer = Mock(layout="7654321")
                self.analysis.result_layout = "7654321"
            with patch.object(self.analysis, "_process_frame"):
                self.analysis.process_frame(None, 1, 1)
                self.analysis.process_frame(None, 2, 2)
            self.analysis.end_play()
            self.assertFalse(self.analysis.correct_result_chart(
                title="other", style="sp", difficulty="ANOTHER"))
            self.assertEqual(self.analysis._load_chart(key), self.events)
            if option == "RANDOM":
                self.assertEqual(self.analysis.result_layout, "7654321")

    def test_analysis_error_discards_recording_until_next_play(self):
        self.start()
        with patch.object(self.analysis, '_process_frame', side_effect=ValueError), \
                patch.object(self.analysis, '_save_chart') as save:
            with self.assertRaises(ValueError):
                self.analysis.process_frame(None)
            self.analysis.end_play()
            save.assert_not_called()
        self.assertIsNone(self.analysis.get_result_lane_layout())
        self.assertIsNone(self.analysis._play_context)
        self.start()
        self.assertEqual(self.analysis.mode, 'record')

    def test_registered_chart_lookup_uses_chart_metadata(self):
        self.assertFalse(self.analysis.has_registered_chart('test song', 'sp', 'ANOTHER'))
        self.save_chart()
        self.assertTrue(self.analysis.has_registered_chart('test song', 'sp', 'ANOTHER'))
        self.assertFalse(self.analysis.has_registered_chart('test song', 'sp', 'HYPER'))

    def test_r_random_uses_recorded_chart_and_confirms_first_unique_mapping(self):
        self.save_chart()
        self.start('R-RANDOM')
        self.assertEqual(self.analysis.mode, 'analyze')
        self.assertIn('R-RANDOM', self.analysis._last_state['message'])
        permutation = (3, 4, 5, 6, 7, 1, 2)
        for event in self.events:
            self.analysis.analyzer.add([permutation[n - 1] for n in event['event_lanes']])
            if self.analysis.analyzer.layout:
                break
        self.assertEqual(self.analysis.analyzer.pair_index, 6)
        self.assertEqual(self.analysis.analyzer.layout, lane._layout_text(permutation))

    def test_contradiction_eliminates_candidates_immediately(self):
        analyzer = lane.RandomMappingAnalyzer(self.events)
        analyzer.add([1, 2])
        self.assertTrue(analyzer.failed)
        self.assertEqual(analyzer.candidates, [])
        self.assertIsNone(analyzer.layout)

    def test_exhausted_ambiguous_chart_fails(self):
        analyzer = lane.RandomMappingAnalyzer([{'event_lanes': [1]}])
        analyzer.add([2])
        self.assertFalse(analyzer.failed)
        analyzer.add([3])
        self.assertTrue(analyzer.failed)
        self.assertIsNone(analyzer.layout)

    def test_partial_colors_and_digits_follow_all_remaining_candidates(self):
        analyzer = lane.RandomMappingAnalyzer([
            {'event_lanes': [1, 3, 5, 7]},
            {'event_lanes': [1]},
            {'event_lanes': [5]},
        ])
        self.assertIsNone(analyzer.get_partial_layout())
        analyzer.add([2, 3, 5, 6])
        self.assertIsNone(analyzer.layout)
        self.assertEqual(analyzer.get_partial_layout(), 'BWWBWWB')
        analyzer.add([2])
        self.assertEqual(analyzer.get_partial_layout(), 'B1WBWWB')
        analyzer.add([3])
        self.assertEqual(analyzer.get_partial_layout(), 'B15BWWB')

    def test_single_known_lane_is_shown_without_guessing_other_colors(self):
        analyzer = lane.RandomMappingAnalyzer([{'event_lanes': [1]}])
        analyzer.add([4])
        self.assertEqual(analyzer.get_partial_layout(), '???1???')

    def test_partial_layout_survives_play_end_and_resets_for_next_play(self):
        self.save_chart()
        self.start('RANDOM')
        self.analysis.detectors['1P'].detect = lambda image: (1, [4])
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis._last_state['phase'], 'partial')
        self.assertEqual(self.analysis._last_state['layout'], '???1???')
        self.assertEqual(self.analysis._last_state['option'], 'RANDOM')
        self.analysis.end_play()
        self.assertEqual(self.analysis.get_result_lane_layout(), '???1???')
        self.start('RANDOM')
        self.assertIsNone(self.analysis.get_result_lane_layout())

    def test_contradiction_preserves_previously_displayed_partial_layout(self):
        self.save_chart()
        self.start('RANDOM')
        self.analysis.detectors['1P'].detect = lambda image: (1, [4])
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis.get_result_lane_layout(), '???1???')
        # A second original lane cannot occupy the same position as lane 1.
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis._last_state['phase'], 'failed')
        self.assertEqual(self.analysis._last_state['layout'], '???1???')
        self.assertEqual(self.analysis.get_result_lane_layout(), '???1???')
        self.analysis.end_play()
        self.assertEqual(self.analysis.get_result_lane_layout(), '???1???')

    def test_repeated_plays_publish_states_without_writing_display_files(self):
        self.save_chart()
        callback = self.analysis.state_callback
        callback.reset_mock()
        frame = np.zeros((1, 1, 3), dtype=np.uint8)
        with patch.object(Path, 'write_text', side_effect=AssertionError('display file IO')), \
                patch.object(Path, 'replace', side_effect=AssertionError('display file IO')):
            for play in range(2):
                with self.subTest(play=play):
                    self.start('RANDOM')
                    events = iter([[n] for n in (4, 1, 7, 2, 6, 3)])
                    self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
                    for _ in range(6):
                        self.analysis.process_frame(frame)
                    self.assertEqual(callback.call_args.args[0]['phase'], 'confirmed')
                    self.assertEqual(callback.call_args.args[0]['layout'],
                                     lane._layout_text((4, 1, 7, 2, 6, 3, 5)))
                    self.analysis.end_play()
                    self.assertEqual(callback.call_args.args[0]['phase'], 'waiting')
        phases = [call.args[0]['phase'] for call in callback.call_args_list]
        self.assertEqual(phases.count('confirmed'), 2)
        self.assertIn('partial', phases)
        self.assertIn('analyzing', phases)

    def test_delivery_failure_does_not_interrupt_analysis(self):
        self.save_chart()
        self.analysis.state_callback.side_effect = RuntimeError('server unavailable')
        self.start('RANDOM')
        self.analysis.detectors['1P'].detect = lambda image: (1, [4])
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis.mode, 'analyze')
        self.assertEqual(self.analysis.get_result_lane_layout(), '???1???')
        self.assertEqual(self.analysis._last_state['phase'], 'partial')

    def test_band_change_isolates_charts_and_restores_defaults(self):
        self.save_chart()
        original_key = self.analysis.chart_key
        self.analysis.set_detection_bands({'1P': [55, 95]})
        self.assertIsNone(self.analysis.mode)
        self.start('RANDOM')
        self.assertEqual(self.analysis._last_state['phase'], 'needs_normal')
        self.assertNotEqual(self.analysis.chart_key, original_key)
        self.analysis.set_detection_bands()
        self.start('RANDOM')
        self.assertEqual(self.analysis.chart_key, original_key)
        self.assertEqual(self.analysis.mode, 'analyze')

    def test_unchanged_bands_do_not_cancel_a_play(self):
        self.start()
        recorder = self.analysis.recorder
        self.analysis.set_detection_bands({'1P': [55, 75], '2P': [55, 75]})
        self.assertIs(self.analysis.recorder, recorder)

    def test_bands_are_independent_and_roi_expands(self):
        self.analysis.set_detection_bands({'2P': [696, 996]})
        self.assertEqual(self.analysis.detectors['1P'].band, lane.DEFAULT_BAND)
        detector = self.analysis.detectors['2P']
        self.assertEqual(detector.roi[3], 996)
        image = np.zeros((1080, 1920, 3), dtype=np.uint8)
        x, y, _, _ = detector.roi
        image[y + 700:y + 720, x + 10:x + 40] = 255
        self.assertEqual(detector.detect(image), (1, [1]))

    def test_invalid_band_update_is_atomic(self):
        with self.assertRaises(ValueError):
            self.analysis.set_detection_bands({'1P': [55, 100], '2P': [900, 1000]})
        self.assertEqual(self.analysis.detectors['1P'].band, lane.DEFAULT_BAND)

    def test_mirror_recording_and_result_persistence(self):
        self.start('MIRROR')
        self.assertTrue(self.analysis.record_mirror)
        self.analysis.detectors['1P'].detect = lambda image: (1, [7])
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis.recorder.events[0]['event_lanes'], [1])
        self.analysis.end_play()
        self.assertEqual(self.analysis.get_result_lane_layout(), lane.MIRROR_LAYOUT)
        self.assertIsNone(self.analysis._load_chart('test song\x1fsp\x1fANOTHER'))

    def test_mirror_registration_can_analyze_random_on_either_side(self):
        for side, arrange in (('1P', 'RANDOM'), ('2P', 'R-RANDOM')):
            with self.subTest(side=side, arrange=arrange):
                self.start('MIRROR', side)
                if self.analysis.mode == 'record':
                    events = iter([[8 - n] for n in lane.LANES])
                    self.analysis.detectors[side].detect = lambda image: (1, next(events))
                    for _ in lane.LANES:
                        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
                    expected_phase = 'ready' if side == '2P' else 'recording'
                    self.assertEqual(self.analysis._last_state['phase'], expected_phase)
                self.assertEqual(self.analysis.get_result_lane_layout(), lane.MIRROR_LAYOUT)
                chart_key = self.analysis.chart_key
                self.analysis.end_play()
                saved = self.analysis._load_chart(chart_key)
                self.assertEqual([e['event_lanes'] for e in saved], [[n] for n in lane.LANES])
                self.start(arrange, side)
                permutation = (4, 1, 7, 2, 6, 3, 5)
                events = iter([[n] for n in permutation])
                self.analysis.detectors[side].detect = lambda image: (1, next(events))
                for _ in lane.LANES:
                    self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
                self.assertEqual(self.analysis._last_state['phase'], 'confirmed')
                self.analysis.end_play()
                self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(permutation))

    def test_result_title_correction_moves_newly_registered_normal_chart(self):
        self.start('REGULAR')
        wrong_key = self.analysis.chart_key
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.assertEqual(self.analysis._last_state['phase'], 'recording')
        self.analysis.end_play()
        recorded_events = self.analysis._load_chart(wrong_key)

        self.assertTrue(self.analysis.correct_result_chart(
            title='correct song', style='sp', difficulty='ANOTHER', level=12,
        ))
        correct_key = 'correct song\x1fsp\x1fANOTHER'
        self.assertIsNone(self.analysis._load_chart(wrong_key))
        self.assertEqual(self.analysis._load_chart(correct_key), recorded_events)
        self.assertEqual(self.analysis.get_result_lane_layout(), lane.REGULAR_LAYOUT)

    def test_longer_regular_play_replaces_incomplete_registered_chart(self):
        self.analysis._save_chart('test song\x1fsp\x1fANOTHER', {
            'title': 'test song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, self.events[:6])
        self.start('REGULAR')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()
        self.assertEqual(self.analysis._load_chart('test song\x1fsp\x1fANOTHER'), self.events)

    def test_shorter_regular_play_does_not_replace_registered_chart(self):
        self.save_chart()
        original = self.analysis._load_chart(self.analysis.chart_key)
        self.start('MIRROR')
        self.analysis.detectors['1P'].detect = lambda image: (1, [7])
        self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()
        self.assertEqual(self.analysis._load_chart('test song\x1fsp\x1fANOTHER'), original)

    def test_registered_chart_reacquisition_does_not_publish_recording(self):
        self.save_chart()
        callback = self.analysis.state_callback
        callback.reset_mock()
        self.start('REGULAR')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))

        phases = [call.args[0]['phase'] for call in callback.call_args_list]
        self.assertIn('ready', phases)
        self.assertNotIn('recording', phases)

    def test_normal_chart_stops_recording_after_unique_identification(self):
        self.start('REGULAR')
        events = iter([[n] for n in lane.LANES] + [[1], [2], [3]])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in range(10):
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))

        self.assertEqual(self.analysis.recorder.events, self.events)
        self.analysis.end_play()
        self.assertEqual(
            self.analysis._load_chart('test song\x1fsp\x1fANOTHER'), self.events,
        )

    def test_reacquisition_compares_only_required_event_prefix(self):
        legacy_events = self.events + [
            {'event_no': 8, 'event_lanes': [1]},
            {'event_no': 9, 'event_lanes': [2]},
        ]
        self.analysis._save_chart('test song\x1fsp\x1fANOTHER', {
            'title': 'test song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, legacy_events)
        self.start('REGULAR')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()

        self.assertEqual(
            self.analysis._load_chart('test song\x1fsp\x1fANOTHER'), self.events,
        )

    def test_required_event_difference_updates_same_length_chart(self):
        different_events = [dict(event) for event in self.events]
        different_events[0] = {'event_no': 1, 'event_lanes': [1, 2]}
        self.analysis._save_chart('test song\x1fsp\x1fANOTHER', {
            'title': 'test song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, different_events)
        self.start('REGULAR')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()

        self.assertEqual(
            self.analysis._load_chart('test song\x1fsp\x1fANOTHER'), self.events,
        )

    def test_result_title_correction_preserves_existing_destination_chart(self):
        destination_events = self.events + [{'event_no': 8, 'event_lanes': [1, 2]}]
        self.analysis._save_chart('correct song\x1fsp\x1fANOTHER', {
            'title': 'correct song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, destination_events)
        self.start('REGULAR', title='wrong song')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()

        self.assertTrue(self.analysis.correct_result_chart(
            title='correct song', style='sp', difficulty='ANOTHER', level=12,
        ))
        self.assertIsNone(self.analysis._load_chart('wrong song\x1fsp\x1fANOTHER'))
        self.assertEqual(
            self.analysis._load_chart('correct song\x1fsp\x1fANOTHER'),
            destination_events,
        )

    def test_result_title_correction_restores_preexisting_source_chart(self):
        source_events = self.events[:6]
        self.analysis._save_chart('wrong song\x1fsp\x1fANOTHER', {
            'title': 'wrong song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, source_events)
        self.start('REGULAR', title='wrong song')
        events = iter([[n] for n in lane.LANES])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        self.analysis.end_play()
        self.assertEqual(
            self.analysis._load_chart('wrong song\x1fsp\x1fANOTHER'), self.events,
        )

        self.assertTrue(self.analysis.correct_result_chart(
            title='correct song', style='sp', difficulty='ANOTHER', level=12,
        ))
        self.assertEqual(
            self.analysis._load_chart('wrong song\x1fsp\x1fANOTHER'), source_events,
        )
        self.assertEqual(
            self.analysis._load_chart('correct song\x1fsp\x1fANOTHER'), self.events,
        )

    def test_result_correction_reanalyzes_random_events_for_correct_chart(self):
        # The misidentified chart fails immediately, but event capture continues
        # so the result-side correction can still analyze the actual chart.
        wrong_events = [{'event_no': 1, 'event_lanes': [1, 2]}] + self.events[1:]
        self.analysis._save_chart('wrong song\x1fsp\x1fANOTHER', {
            'title': 'wrong song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, wrong_events)
        self.analysis._save_chart('correct song\x1fsp\x1fANOTHER', {
            'title': 'correct song', 'style': 'sp', 'difficulty': 'ANOTHER', 'level': 12,
        }, self.events)
        self.start('RANDOM', title='wrong song')
        permutation = (4, 1, 7, 2, 6, 3, 5)
        events = iter([[n] for n in permutation])
        self.analysis.detectors['1P'].detect = lambda image: (1, next(events))
        for _ in lane.LANES:
            self.analysis.process_frame(np.zeros((1, 1, 3), dtype=np.uint8))
        wrong_layout = self.analysis.get_result_lane_layout()
        self.analysis.end_play()

        self.analysis.correct_result_chart(
            title='correct song', style='sp', difficulty='ANOTHER', level=12,
        )
        self.assertNotEqual(wrong_layout, lane._layout_text(permutation))
        self.assertEqual(self.analysis.get_result_lane_layout(), lane._layout_text(permutation))

    def test_events_use_immediate_rising_edges_without_frame_merging(self):
        detector = lane.NoteDetector(lane.DEFAULT_ROI_1P)
        black = np.zeros((1080, 1920, 3), dtype=np.uint8)
        first = black.copy()
        first[139:159, 180:205] = 255
        second = first.copy()
        second[139:159, 230:250] = 255
        self.assertEqual(detector.detect(first), (1, [1]))
        self.assertEqual(detector.detect(second), (2, [2]))
        self.assertEqual(detector.detect(second), (None, []))
        self.assertEqual(detector.detect(black), (None, []))
        self.assertEqual(detector.detect(first), (3, [1]))
        detector.reset()
        self.assertEqual(detector.detect(first), (1, [1]))

    def test_recording_stops_when_identity_is_unique_without_minimum_count(self):
        recorder = lane.NormalChartRecorder()
        self.assertFalse(recorder.add(lane.LANES))
        for n in lane.LANES[:-2]:
            self.assertFalse(recorder.add([n]))
        self.assertTrue(recorder.add([6]))
        self.assertEqual(len(recorder.events), 7)
        self.assertTrue(recorder.add([7]))
        self.assertEqual(len(recorder.events), 7)

    def test_old_event_sequences_are_preserved_but_require_reregistration(self):
        import sqlite3
        self.save_chart()
        key = self.analysis.chart_key
        with closing(sqlite3.connect(self.analysis.db_path)) as conn, conn:
            conn.execute('UPDATE normal_charts SET data_version=5 WHERE chart_key=?', (key,))
        self.assertIsNone(self.analysis._load_chart(key))
        self.start('MIRROR')
        self.assertEqual(self.analysis.mode, 'record')
        with closing(sqlite3.connect(self.analysis.db_path)) as conn, conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM normal_charts').fetchone()[0], 1)

    def test_config_round_trip_and_invalid_side_fallback(self):
        path = Path(self.temp.name) / 'config.json'
        config = Config(str(path))
        config.random_lane_detection_bands = {'1P': [55, 95], '2P': [900, 996]}
        config.save_config()
        self.assertEqual(Config(str(path)).random_lane_detection_bands,
                         config.random_lane_detection_bands)
        self.assertEqual(Config._load_random_lane_detection_bands(
            {'1P': [3, 20], '2P': [900, 1000]}), {'1P': [3, 20], '2P': [55, 75]})
        for invalid in (None, [], {'1P': ['55', '75']}, {'1P': [True, 20]},
                        {'1P': [0, 301]}, {'1P': [55, 55]}):
            self.assertEqual(Config._load_random_lane_detection_bands(invalid)['1P'], [55, 75])

    def test_note_masks_match_updated_upstream_for_both_sides(self):
        source = Path('RandomLaneAnalysis_OCR/iidx_main.py')
        if not source.exists():
            self.skipTest('Optional upstream checkout is absent')
        # Load just the pure detector, without starting upstream Windows/Spout/UI code.
        tree = ast.parse(source.read_text(encoding='utf-8-sig'))
        detector_class = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                              and n.name == 'RealtimeV5NoteDetector')
        names = {'LANE_BOUNDARIES_RATIO', 'MIN_ACTIVE_PIXELS', 'MIN_ACTIVE_RATIO',
                 'WHITE_LANE_DETECTION_MARGIN_RATIO', 'BLACK_LANE_DETECTION_MARGIN_RATIO',
                 'MORPH_KERNEL'}
        names.update(f'{color}_HSV_{bound}' for color in ('BLUE', 'WHITE', 'ORANGE', 'PURPLE')
                     for bound in ('LOW', 'HIGH'))
        constants = [n for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
        scope = {'cv2': cv2}
        exec(compile(ast.Module(body=constants + [detector_class], type_ignores=[]),
                     str(source), 'exec'), scope)
        rng = np.random.default_rng(20261020)
        for roi, band in itertools.product((lane.DEFAULT_ROI_1P, lane.DEFAULT_ROI_2P),
                                           ((55, 75), (55, 95))):
            roi = (*roi[:3], max(roi[3], band[1]))
            ours = lane.NoteDetector(roi, band)
            upstream = scope['RealtimeV5NoteDetector'](roi, band)
            for _ in range(10):
                rgb = np.zeros((1080, 1920, 3), dtype=np.uint8)
                x, y, w, h = roi
                for index in range(7):
                    if rng.random() < 0.5:
                        left = round(lane.LANE_BOUNDARIES_RATIO[index] * w) + 10
                        color = ((255, 255, 255), (0, 100, 255), (255, 100, 0),
                                 (190, 0, 255))[index % 4]
                        rgb[y + band[0]:y + band[0] + 5, x + left:x + left + 20] = color
                actual = ours.detect(rgb)
                expected = upstream.detect_lanes(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
                self.assertEqual(ours.last_lane_state, expected)
                self.assertEqual(actual, upstream.register_events(expected))


class ResultChartReconciliationTests(unittest.TestCase):
    def test_result_identity_is_retained_for_quick_restart(self):
        tree = ast.parse(Path('notes_counter.pyw').read_text(encoding='utf-8'))
        window = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                      and node.name == 'MainWindow')
        method = next(node for node in window.body if isinstance(node, ast.FunctionDef)
                      and node.name == '_reconcile_lane_chart_with_result')
        namespace = {}
        exec(compile(ast.Module(body=[method], type_ignores=[]),
                     'notes_counter.pyw', 'exec'), namespace)
        reconcile = namespace['_reconcile_lane_chart_with_result']
        owner = SimpleNamespace(
            screen_reader=SimpleNamespace(
                last_select_title='wrong song',
                last_select_style=play_style.dp,
                last_select_difficulty=difficulty.hyper,
            ),
            random_lane_analysis=Mock(),
        )
        detail = SimpleNamespace(
            result=SimpleNamespace(
                title='correct song', play_style=play_style.sp,
                difficulty=difficulty.another,
            ),
            level=12,
        )

        reconcile(owner, detail)

        self.assertEqual(owner.screen_reader.last_select_title, 'correct song')
        self.assertEqual(owner.screen_reader.last_select_style, play_style.sp)
        self.assertEqual(owner.screen_reader.last_select_difficulty, difficulty.another)
        owner.random_lane_analysis.correct_result_chart.assert_called_once_with(
            title='correct song', style='sp', difficulty='ANOTHER', level=12,
        )


if __name__ == '__main__':
    unittest.main()
