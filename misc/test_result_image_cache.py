"""Run with: .codex-venv/bin/python -B -m unittest misc.test_result_image_cache"""

import ast
import copy
import datetime
from dataclasses import dataclass
import json
import inspect
from io import BytesIO
from pathlib import Path
import tempfile
from types import MethodType, SimpleNamespace
import unittest
import weakref
from unittest.mock import Mock, patch
import urllib.request

from PIL import Image

from src import performance as perf
from src.classes import average_release, config_autosave_image, config_modify_rivalarea, detect_mode, result_side
from src.config import Config
from src.result import BpiDetail, DetailedResult
from src.mobile_http_server import MobileScoreHTTPServer
from src.result_database import ResultDatabase
from src.result_rival_images import Placement, icon_png, paste_rival_images


class ResultImageCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.db = self.new_database()
        self.image = Image.new('RGB', (1920, 1080), (30, 60, 90))

    def new_database(self):
        # Avoid loading/saving the user's playlog or starting application servers.
        with patch('src.result_database.SongDatabase'), \
                patch.object(ResultDatabase, 'load'), patch.object(ResultDatabase, 'save'):
            db = ResultDatabase(
                storage_path=self.root / "result-image-cache.db",
                legacy_pickle_path=self.root / "missing.infdc",
            )
        db.config = SimpleNamespace(result_image_cache_limit=0)
        self.addCleanup(self._shutdown_database, db)
        return db

    @staticmethod
    def _shutdown_database(db):
        db.results = []
        db.shutdown_servers()

    def result(self, timestamp):
        result = SimpleNamespace(timestamp=timestamp, detect_mode=detect_mode.result,
                                 image_path=None, title='test')
        self.db.results.append(result)
        return result

    def test_unsaved_result_can_be_listed_and_combined(self):
        result = self.result(100)
        self.db.cache_result_image(result, self.image)
        self.assertIsNone(result.image_path)
        self.assertEqual(self.db._mobile_saved_image_results(), [(0, result)])
        self.assertEqual(self.db._mobile_result_image_url(result), '/api/result-images/100')
        combined = self.db.generate_mobile_combined_result_image(['0-100', '0-100'])
        with Image.open(BytesIO(combined)) as image:
            self.assertEqual(image.size, (1920, 1080))
        self.assertIsNone(self.db._mobile_result_by_image_id('0-101'))

    def test_limit_removes_old_temporary_files_but_keeps_saved_files_available(self):
        self.db.config.result_image_cache_limit = 1
        first, second = self.result(100), self.result(200)
        saved = self.root / 'saved.png'
        self.image.save(saved)
        first.image_path = str(saved)
        self.db.cache_result_image(first, self.image)
        old_path = self.db._cached_result_image(first)
        self.db.cache_result_image(second, self.image)
        self.assertFalse(old_path.exists())
        self.assertIsNone(self.db.get_mobile_result_image_data(100))
        self.assertEqual(self.db.get_mobile_result_image_path(100), saved)
        self.assertEqual(len(self.db._mobile_saved_image_results()), 2)
        self.assertIsNotNone(self.db.generate_mobile_combined_result_image(['0-100', '1-200']))

    def assert_cache_files(self, *timestamps):
        self.assertEqual(set(self.db._result_image_cache), set(timestamps))
        directory = Path(self.db._result_image_cache_dir.name)
        self.assertEqual({p.name for p in directory.glob('*.png')},
                         {f'{timestamp}.png' for timestamp in timestamps})

    def test_unordered_limit_one(self):
        self.db.config.result_image_cache_limit = 1
        for timestamp in (101, 100):
            self.db.cache_result_image(self.result(timestamp), self.image)
        self.assert_cache_files(101)
        self.assertIsNone(self.db.get_mobile_result_image_data(100))
        self.assertIsNotNone(self.db.get_mobile_result_image_data(101))

    def test_unordered_limit_two(self):
        self.db.config.result_image_cache_limit = 2
        for timestamp in (103, 101, 102):
            self.db.cache_result_image(self.result(timestamp), self.image)
        self.assert_cache_files(102, 103)

    def test_unordered_unlimited_then_shrink(self):
        self.db.config.result_image_cache_limit = 0
        for timestamp in (105, 102, 101, 104, 103):
            self.db.cache_result_image(self.result(timestamp), self.image)
        self.assert_cache_files(101, 102, 103, 104, 105)
        self.db.config.result_image_cache_limit = 2
        self.db.trim_result_image_cache()
        self.assert_cache_files(104, 105)

    def test_unordered_same_timestamp_replaces_file(self):
        self.db.config.result_image_cache_limit = 2
        row = self.result(101)
        self.db.cache_result_image(row, self.image)
        self.db.cache_result_image(self.result(102), self.image)
        self.db.cache_result_image(row, Image.new('RGB', (1, 1), 'red'))
        self.assert_cache_files(101, 102)
        with Image.open(self.db._cached_result_image(row)) as saved:
            self.assertEqual(saved.getpixel((0, 0)), (255, 0, 0))
        self.db.cache_result_image(self.result(103), self.image)
        self.assert_cache_files(102, 103)

    def test_unordered_late_auto_file_survives_immediate_eviction(self):
        result, window, detail = self.bpi_fixture()
        window._save_current_image(detail)
        self.db.cache_result_image(self.result(101), self.image)
        self.db.config.result_image_cache_limit = 1
        self.db.trim_result_image_cache()
        window.on_bpim2_fetch_finished(result, BpiDetail(0.0, 'bpim2'), window._bpim2_fetch_key(result))
        with Image.open(result.image_path) as saved:
            self.assertEqual(saved.size, self.image.size)
        self.assert_cache_files(101)
        self.assertEqual(self.db.get_mobile_result_image_path(100), Path(result.image_path))

    def test_300_full_hd_images_can_be_retained_then_limited_to_latest_100(self):
        for timestamp in range(1, 301):
            self.db.cache_result_image(self.result(timestamp), self.image)
        cache_dir = Path(self.db._result_image_cache_dir.name)
        self.assertEqual(len(list(cache_dir.glob('*.png'))), 300)
        self.assertEqual(len(self.db._mobile_saved_image_results()), 300)
        self.db.config.result_image_cache_limit = 100
        self.db.trim_result_image_cache()
        self.assertEqual(len(list(cache_dir.glob('*.png'))), 100)
        self.assertEqual(list(self.db._result_image_cache), list(range(201, 301)))
        self.assertIsNone(self.db.get_mobile_result_image_data(200))
        self.assertIsNotNone(self.db.get_mobile_result_image_data(201))

    def test_limit_changes_immediately_and_zero_keeps_all(self):
        for timestamp in range(1, 5):
            self.db.cache_result_image(self.result(timestamp), self.image)
        self.assertEqual(len(self.db._result_image_cache), 4)
        self.db.config.result_image_cache_limit = 2
        self.db.trim_result_image_cache()
        self.assertEqual(list(self.db._result_image_cache), [3, 4])
        self.assertEqual([r.timestamp for _, r in self.db._mobile_saved_image_results()], [3, 4])

    def test_disabling_clears_temporary_images_and_prevents_new_writes(self):
        first = self.result(100)
        self.db.cache_result_image(first, self.image)
        temporary = self.db._cached_result_image(first)
        saved = self.root / 'saved.png'
        self.image.save(saved)
        first.image_path = str(saved)
        self.db.config.result_image_cache_enabled = False
        self.db.trim_result_image_cache()
        self.assertFalse(temporary.exists())
        self.assertTrue(saved.exists())
        self.assertEqual(self.db.get_mobile_result_image_path(100), saved)
        image = Mock()
        self.db.cache_result_image(self.result(200), image)
        image.save.assert_not_called()
        self.assertEqual(len(self.db._result_image_cache), 0)
        self.db.config.result_image_cache_enabled = True
        self.db.cache_result_image(self.result(300), self.image)
        self.assertIsNotNone(self.db.get_mobile_result_image_data(300))

    def test_new_session_does_not_reuse_temporary_images_and_shutdown_deletes_them(self):
        result = self.result(100)
        self.db.cache_result_image(result, self.image)
        other = self.new_database()
        other.results = [result]
        self.assertEqual(other._mobile_result_image_url(result), '')
        path = self.db._cached_result_image(result)
        self.db.shutdown_servers()
        self.assertFalse(path.exists())
        self.assertIsNone(result.image_path)

    def test_http_serves_temporary_images_then_falls_back_to_saved_file(self):
        result = self.result(100)
        self.db.cache_result_image(result, self.image)
        server = MobileScoreHTTPServer(self.db, host='127.0.0.1', port=0)
        self.assertTrue(server.start())
        self.addCleanup(server.stop)
        url = f'http://127.0.0.1:{server.httpd.server_port}/api/result-images/100'
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.headers['Content-Type'], 'image/png')
            self.assertEqual(response.read(), self.db.get_mobile_result_image_data(100))
        saved = self.root / 'saved.png'
        self.image.save(saved)
        result.image_path = str(saved)
        self.db.shutdown_servers()
        with urllib.request.urlopen(url) as response:
            self.assertEqual(response.read(), saved.read_bytes())

    def save_image_method(self):
        if hasattr(self, 'methods'):
            return self.methods['save_image']
        # Run the actual save routine without importing Windows capture or Qt.
        tree = ast.parse(Path('notes_counter.pyw').read_text(encoding='utf-8'))
        window = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                      and node.name == 'MainWindow')
        names = {'save_image', '_wait_for_image_bpi', '_write_image', '_bpim2_fetch_key', 'fetch_bpim2_async',
                 'on_bpim2_fetch_finished', '_save_current_image'}
        methods = [node for node in window.body if isinstance(node, ast.FunctionDef)
                   and node.name in names]
        namespace = dict(perf=perf, datetime=datetime, Path=Path, config_autosave_image=config_autosave_image,
                         config_modify_rivalarea=config_modify_rivalarea,
                         DetailedResult=DetailedResult, OneResult=object, logger=Mock(),
                         QTimer=Mock(), copy=copy, threading=Mock(), get_title_with_chart=Mock(),
                         get_chart_name=lambda *args: 'SPA', escape_for_filename=lambda name: name)
        import traceback
        request = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                       and node.name == 'ImageSaveRequest')
        methods.insert(0, request)
        namespace.update(average_release=average_release, traceback=traceback,
                         dataclass=dataclass, Placement=Placement)
        exec(compile(ast.Module(body=methods, type_ignores=[]), 'notes_counter.pyw', 'exec'), namespace)
        self.methods = {name: namespace[name] for name in names}
        self.timer = namespace['QTimer']
        self.thread = namespace['threading'].Thread
        return namespace['save_image']

    def save_fixture(self, updated=False):
        result = self.result(100)
        result.option = None
        result.lamp = SimpleNamespace(name='hard')
        result.score = 1000
        result.judge = SimpleNamespace(bd=1, pr=2)
        result.play_style = result.difficulty = None
        result.playspeed = None
        result.pre_score = result.pre_bp = result.pre_lamp = None
        result.is_updated = lambda: updated
        config = SimpleNamespace(autosave_image_mode=config_autosave_image.only_updates,
                                 write_statistics=False, modify_rivalarea_mode=config_modify_rivalarea.invalid,
                                 save_rival_images=True,
                                 image_save_path=str(self.root / 'results'),
                                 effective_image_save_path=str(self.root / 'results'))
        window = SimpleNamespace(config=config, result_database=self.db, rival_images=[],
                                 screen_reader=SimpleNamespace(screen=SimpleNamespace(original=self.image),
                                                               is_result=lambda: True),
                                 _apply_lane_layout_to_result=Mock(), statusBar=lambda: Mock())
        self.save_image_method()
        for name, method in self.methods.items():
            setattr(window, name, MethodType(method, window))
        window._pending_images = {}
        window._bpim2_requests = {}
        window._closing = False
        window._store_bpim2 = Mock()
        window.config.selected_account_id = 1
        window.statusBar = Mock()
        return result, window, SimpleNamespace(result=result, bpim2_query=lambda: None)

    def test_no_update_is_retained_without_permanent_file(self):
        result, window, detail = self.save_fixture()
        self.assertFalse(self.save_image_method()(window, skip_no_update=True, detailed_result=detail))
        self.assertIsNotNone(self.db.get_mobile_result_image_data(100))
        self.assertFalse(Path(window.config.image_save_path).exists())
        self.assertIsNone(result.image_path)

    def test_disabled_autosave_still_retains_image(self):
        result, window, detail = self.save_fixture()
        window.config.autosave_image_mode = config_autosave_image.invalid
        self.assertFalse(self.save_image_method()(window, detailed_result=detail, cache_only=True))
        self.assertIsNotNone(self.db.get_mobile_result_image_data(100))
        self.assertIsNone(result.image_path)
        self.assertFalse(Path(window.config.image_save_path).exists())

    def test_manual_save_and_updated_autosave_still_write_permanent_files(self):
        for updated in (False, True):
            with self.subTest(updated=updated):
                result, window, detail = self.save_fixture(updated=updated)
                with patch.object(self.db, 'save'):
                    self.assertTrue(self.save_image_method()(
                        window, detailed_result=detail, skip_no_update=updated))
                self.assertTrue(Path(result.image_path).is_file())

    def test_temporary_image_uses_the_configured_rival_area_edit(self):
        result, window, detail = self.save_fixture()
        window.config.modify_rivalarea_mode = config_modify_rivalarea.cut
        window.rival_images = [Mock()]
        detail.result_side = SimpleNamespace(name='s1p')
        edited = Image.new('RGB', (800, 1080), 'black')
        save = self.save_image_method()
        mosaic = Mock(return_value=self.image)
        cut = Mock(return_value=edited)
        match = Mock()
        inspect.unwrap(save).__globals__.update(mosaic_other_rival_names=mosaic, cut_rival_area=cut,
                                match_rival_images=match)
        self.assertFalse(save(window, detailed_result=detail, cache_only=True))
        mosaic.assert_called_once_with(self.image, detail.result_side)
        cut.assert_called_once_with(self.image, detail.result_side)
        match.assert_not_called()
        with Image.open(BytesIO(self.db.get_mobile_result_image_data(100))) as image:
            self.assertEqual(image.size, edited.size)
        self.assertIsNone(result.image_path)

    def test_autosave_recognizes_original_but_pastes_on_mosaic_before_cache_and_save(self):
        result, window, detail = self.save_fixture(updated=True)
        window.config.modify_rivalarea_mode = config_modify_rivalarea.mosaic
        window.rival_images = [Mock()]
        detail.result_side = result_side._1p
        png = icon_png(Image.new('RGB', (40, 40), 'red'))
        match = Mock(return_value=[Placement(1801, 239, png)])
        save = self.save_image_method()
        inspect.unwrap(save).__globals__.update(
            mosaic_rival_area=lambda image, side: Image.new('RGB', image.size, 'black'),
            mosaic_other_rival_names=lambda image, side: image,
            match_rival_images=match, paste_rival_images=paste_rival_images,
        )
        with patch.object(self.db, 'save'):
            self.assertTrue(save(window, skip_no_update=True, detailed_result=detail))
        match.assert_called_once_with(self.image, window.rival_images, result_side._1p)
        for path in (result.image_path, self.db._cached_result_image(result)):
            with Image.open(path) as image:
                self.assertEqual(image.getpixel((1500, 298)), (0, 0, 0))
                self.assertEqual(image.getpixel((1859, 303)), (255, 0, 0))
        self.assertEqual(self.image.getpixel((1859, 303)), (30, 60, 90))

    def test_cache_failure_does_not_prevent_permanent_save(self):
        result, window, detail = self.save_fixture()
        with patch.object(self.db, 'cache_result_image', side_effect=OSError('disk full')), \
                patch.object(self.db, 'save'):
            self.assertTrue(self.save_image_method()(window, detailed_result=detail))
        self.assertTrue(Path(result.image_path).is_file())

    def test_saved_bpim2_needs_no_fetch_for_cache_or_file(self):
        from src.classes import play_style, difficulty
        save = self.save_image_method()
        for enabled in (True, False):
            for cache_only in (True, False):
                with self.subTest(enabled=enabled, cache_only=cache_only):
                    result, window, _ = self.save_fixture()
                    result.play_style = play_style.sp
                    result.difficulty = difficulty.another
                    result.notes = 1000
                    detail = DetailedResult(None, result, level=12)
                    result.bpim2 = 12.5
                    window.config.write_statistics = enabled
                    window.config.enable_sp11_difficulty_display = False
                    window.config.enable_katate_difficulty_display = False
                    writer = Mock(return_value=self.image)
                    window.result_stats_writer = SimpleNamespace(write_statistics=writer)
                    with patch("src.result._fetch_bpim2_bpi") as fetch, patch.object(self.db, "save"):
                        self.assertEqual(save(window, detailed_result=detail, cache_only=cache_only),
                                         not cache_only)
                        fetch.assert_not_called()
                    self.thread.assert_not_called()
                    self.assertEqual(writer.call_count, int(enabled))
                    if enabled:
                        self.assertEqual(writer.call_args.kwargs['bpi'], 12.5)
                    self.assertTrue(self.db._cached_result_image(result).is_file())

    def bpi_fixture(self):
        from src.classes import play_style, difficulty
        result, window, _ = self.save_fixture(updated=True)
        result.play_style = play_style.sp
        result.difficulty = difficulty.another
        result.notes = 1000
        result.id = 1
        detail = DetailedResult(None, result, level=12)
        window.config.write_statistics = True
        window.config.enable_sp11_difficulty_display = False
        window.config.enable_katate_difficulty_display = False
        window.result_stats_writer = Mock()
        window.result_stats_writer.write_statistics.side_effect = lambda image, **kwargs: image

        def read():
            manual = copy.copy(result)
            manual.timestamp += 1
            manual.id = None
            return DetailedResult(None, manual, level=12)

        window.screen_reader.read_result_screen = read
        guard = patch.object(self.db, 'save')
        guard.start()
        self.addCleanup(guard.stop)
        return result, window, detail

    def pending_fixture(self, mode=config_modify_rivalarea.invalid):
        result, window, detail = self.bpi_fixture()
        detail.result_side = result_side._1p
        window.screen_reader.read_result_screen = lambda: detail
        window.config.modify_rivalarea_mode = mode
        from src.funcs import cut_rival_area, mosaic_other_rival_names, mosaic_rival_area
        # モザイクの対象領域に1ピクセルだけ白い点を置く。
        self.image.putpixel((1500, 400), (255, 255, 255))
        ns = inspect.unwrap(self.save_image_method()).__globals__
        ns.update(mosaic_rival_area=mosaic_rival_area, mosaic_other_rival_names=mosaic_other_rival_names,
                  cut_rival_area=cut_rival_area, paste_rival_images=paste_rival_images)
        return result, window, detail

    def finish_pending(self, window, result, answer=42.5):
        bpi = BpiDetail(answer, 'bpim2') if answer is not None else None
        window.on_bpim2_fetch_finished(result, bpi, window._bpim2_fetch_key(result))

    def test_pending_f6_keeps_mosaic_and_original_destination(self):
        result, window, _ = self.pending_fixture(config_modify_rivalarea.mosaic)
        window.save_image()
        window.config.modify_rivalarea_mode = config_modify_rivalarea.invalid
        window.config.effective_image_save_path = str(self.root / 'changed')
        self.finish_pending(window, result)
        with Image.open(result.image_path) as saved:
            self.assertNotEqual(saved.getpixel((1500, 400)), (255, 255, 255))
        self.assertEqual(Path(result.image_path).parent, self.root / 'results')
        self.assertFalse((self.root / 'changed').exists())

    def test_pending_cache_ignores_new_mosaic_on_failure(self):
        result, window, detail = self.pending_fixture()
        window.save_image(detailed_result=detail, cache_only=True)
        window.config.modify_rivalarea_mode = config_modify_rivalarea.mosaic
        self.finish_pending(window, result, None)
        with Image.open(self.db._cached_result_image(result)) as saved:
            self.assertEqual(saved.getpixel((1500, 400)), (255, 255, 255))
        self.assertIsNone(result.image_path)

    def test_pending_auto_cut_preserves_filename_and_side(self):
        result, window, detail = self.pending_fixture(config_modify_rivalarea.cut)
        window._save_current_image(detail)
        window.config.modify_rivalarea_mode = config_modify_rivalarea.mosaic
        detail.result_side = result_side._2p
        self.finish_pending(window, result)
        self.assertTrue(result.image_path.endswith('_cut1p.png'))
        for path in [result.image_path, self.db._cached_result_image(result)]:
            with Image.open(path) as saved:
                self.assertEqual(saved.size, (1360, 1080))

    def test_pending_statistics_keep_flags_and_play_data(self):
        result, window, detail = self.pending_fixture()
        window.config.enable_katate_difficulty_display = True
        result.lane_layout = '1234567'
        window._pending_average_release = [1]
        window._save_current_image(detail)
        window.config.write_statistics = False
        window.config.enable_katate_difficulty_display = False
        window.config.enable_sp11_difficulty_display = True
        result.lane_layout = '7654321'
        window._pending_average_release.append(2)
        self.finish_pending(window, result)
        writer = window.result_stats_writer.write_statistics
        writer.assert_called_once()
        kwargs = writer.call_args.kwargs
        self.assertTrue(kwargs['enable_katate_difficulty_display'])
        self.assertFalse(kwargs['enable_sp11_difficulty_display'])
        self.assertEqual(kwargs['lane_layout'], '1234567')
        self.assertEqual(kwargs['average_release'], [1])

    def test_pending_rival_uses_original_match_after_edit_and_replacement(self):
        result, window, _ = self.pending_fixture()
        red = icon_png(Image.new('RGB', (40, 40), 'red'))
        blue = icon_png(Image.new('RGB', (40, 40), 'blue'))
        entry = SimpleNamespace(png=red)
        window.rival_images = [entry]
        ns = inspect.unwrap(self.save_image_method()).__globals__
        ns['match_rival_images'] = lambda image, entries, side: [Placement(0, 0, entries[0].png)]
        window.save_image()
        entry.png = blue
        window.rival_images = []
        window.config.save_rival_images = False
        self.finish_pending(window, result)
        with Image.open(result.image_path) as saved:
            self.assertEqual(saved.getpixel((58, 64)), (255, 0, 0))

    def test_pending_timeout_keeps_settings_but_respects_cache_disable(self):
        result, window, _ = self.pending_fixture(config_modify_rivalarea.mosaic)
        window.save_image()
        window.config.modify_rivalarea_mode = config_modify_rivalarea.invalid
        window.config.effective_image_save_path = str(self.root / 'changed')
        self.db.config.result_image_cache_enabled = False
        self.timer.singleShot.call_args.args[1]()
        self.assertEqual(Path(result.image_path).parent, self.root / 'results')
        with Image.open(result.image_path) as saved:
            self.assertNotEqual(saved.getpixel((1500, 400)), (255, 255, 255))
        self.assertIsNone(self.db._cached_result_image(result))

    def test_pending_flush_uses_original_settings_and_late_timer_is_harmless(self):
        result, window, _ = self.pending_fixture(config_modify_rivalarea.cut)
        window.save_image()
        window.config.modify_rivalarea_mode = config_modify_rivalarea.invalid
        window._closing = True
        for finish in list(window._pending_images.values()):
            finish(None)
        self.assertTrue(result.image_path.endswith('_cut1p.png'))
        window.result_database = Mock()
        self.timer.singleShot.call_args.args[1]()
        window.result_database.cache_result_image.assert_not_called()
        window.result_database.save_image_path.assert_not_called()

    def test_pending_timeout_after_storage_change_never_registers_old_image(self):
        result, window, detail = self.pending_fixture()
        window._save_current_image(detail)
        window.config.selected_account_id = 2
        window.config.effective_image_save_path = str(self.root / 'new_account')
        window.result_database = Mock()
        self.timer.singleShot.call_args.args[1]()
        self.assertEqual(len(list((self.root / 'results').glob('*.png'))), 1)
        self.assertFalse((self.root / 'new_account').exists())
        window.result_database.cache_result_image.assert_not_called()
        window.result_database.save_image_path.assert_not_called()

    def test_pending_timer_releases_capture_after_response(self):
        result, window, _ = self.pending_fixture()
        refs = []
        original_copy = self.image.copy

        def capture_copy():
            image = original_copy()
            refs.append(weakref.ref(image))
            return image

        window.result_stats_writer.write_statistics = lambda image, **kwargs: image
        with patch.object(self.image, 'copy', side_effect=capture_copy):
            window.save_image()
        self.assertIsNotNone(refs[0]())
        self.finish_pending(window, result)
        self.assertIsNone(refs[0]())
        self.timer.singleShot.call_args.args[1]()

    def test_cache_and_repeated_f6_share_answer_and_keep_capture(self):
        result, window, detail = self.bpi_fixture()
        window.config.autosave_image_mode = config_autosave_image.invalid
        window.fetch_bpim2_async(detail)
        window._save_current_image(detail)
        status = window.statusBar().showMessage
        status.assert_not_called()
        window.save_image()
        window.save_image()
        self.thread.assert_called_once()
        self.assertIn('BPI取得中', status.call_args.args[0])
        self.assertIsNone(self.db._cached_result_image(result))
        self.image.paste('black', (0, 0, 1920, 1080))
        window.screen_reader.is_result = lambda: False
        answer = BpiDetail(value=42.5, source='bpim2')
        window.on_bpim2_fetch_finished(result, answer, window._bpim2_fetch_key(result))
        for call in self.timer.singleShot.call_args_list:
            call.args[1]()
        writer = window.result_stats_writer.write_statistics
        self.assertEqual(writer.call_count, 2)
        for call in writer.call_args_list:
            self.assertEqual(call.kwargs['bpi'], 42.5)
            self.assertEqual(call.kwargs['bpi_label'], 'BPIM2')
        files = list((self.root / 'results').glob('*.png'))
        self.assertEqual(len(files), 1)
        for path in [self.db._cached_result_image(result), files[0]]:
            with Image.open(path) as saved:
                self.assertEqual(saved.getpixel((0, 0)), (30, 60, 90))
        self.assertFalse(window._pending_images)
        self.assertIn('保存しました', status.call_args.args[0])

    def test_auto_file_waits_and_manual_reuses_cached_bpi(self):
        result, window, detail = self.bpi_fixture()
        window._save_current_image(detail)
        self.assertIsNone(result.image_path)
        answer = BpiDetail(value=0.0, source='bpim2')
        window.on_bpim2_fetch_finished(result, answer, window._bpim2_fetch_key(result))
        self.assertTrue(Path(result.image_path).is_file())
        with patch.dict('src.result._BPIM2_POSITIVE_CACHE', {detail.bpim2_query(): answer}):
            self.assertTrue(window.save_image())
        self.thread.assert_called_once()
        self.assertEqual([c.kwargs['bpi'] for c in
                          window.result_stats_writer.write_statistics.call_args_list], [0.0, 0.0])

    def test_f6_before_registration_does_not_lose_db_update_or_mix_scores(self):
        result, window, detail = self.bpi_fixture()
        other = copy.copy(result)
        other.id = 2
        other.score += 10
        window.fetch_bpim2_async(DetailedResult(None, other, level=12))
        window.save_image()
        window.fetch_bpim2_async(detail)
        window.on_bpim2_fetch_finished(other, BpiDetail(1, 'bpim2'), window._bpim2_fetch_key(other))
        window.result_stats_writer.write_statistics.assert_not_called()
        answer = BpiDetail(42.5, 'bpim2')
        window.on_bpim2_fetch_finished(result, answer, window._bpim2_fetch_key(result))
        self.assertEqual([c.args[0].id for c in window._store_bpim2.call_args_list],
                         [other.id, result.id])
        self.assertEqual(window.result_stats_writer.write_statistics.call_args.kwargs['bpi'], 42.5)

    def test_manual_timeout_uses_local_once_and_ignores_late_answer(self):
        result, window, detail = self.bpi_fixture()
        window.save_image()
        with patch.object(DetailedResult, '_get_local_bpi', return_value=7.5):
            self.timer.singleShot.call_args.args[1]()
        self.assertIn('代替情報', window.statusBar().showMessage.call_args.args[0])
        window.on_bpim2_fetch_finished(result, BpiDetail(42.5, 'bpim2'), window._bpim2_fetch_key(result))
        writer = window.result_stats_writer.write_statistics
        writer.assert_called_once()
        self.assertEqual(writer.call_args.kwargs['bpi'], 7.5)

    def test_manual_failed_fetch_and_statistics_disabled(self):
        result, window, detail = self.bpi_fixture()
        window.save_image()
        window.on_bpim2_fetch_finished(result, None, window._bpim2_fetch_key(result))
        self.assertIn('代替情報', window.statusBar().showMessage.call_args.args[0])
        self.assertIsNone(window.result_stats_writer.write_statistics.call_args.kwargs['bpi'])
        window.config.write_statistics = False
        self.assertTrue(window.save_image())
        self.thread.assert_called_once()

    def test_statistics_failure_falls_back_to_image_without_statistics(self):
        result, window, detail = self.save_fixture()
        result.notes = None
        detail.songinfo = None
        detail.level = 12
        detail.get_bpi_detail = Mock(return_value=SimpleNamespace(
            value=None, label='BPI', arena_average_text=None, arena_averages=None
        ))
        window.config.enable_sp11_difficulty_display = False
        window.config.write_statistics = True
        window.config.enable_katate_difficulty_display = False
        window.result_stats_writer = SimpleNamespace(
            write_statistics=Mock(side_effect=TypeError('notes unavailable'))
        )
        with patch.object(self.db, 'save'):
            self.assertTrue(self.save_image_method()(window, detailed_result=detail))
        detail.get_bpi_detail.assert_called_once_with(allow_fetch=False)
        window.result_stats_writer.write_statistics.assert_called_once()
        with Image.open(result.image_path) as saved:
            self.assertEqual(saved.getpixel((0, 0)), self.image.getpixel((0, 0)))

    def test_result_read_error_still_saves_with_generic_filename(self):
        _, window, _ = self.save_fixture()
        window.screen_reader.read_result_screen = Mock(
            side_effect=TypeError('result recognition failed')
        )
        self.assertTrue(self.save_image_method()(window))
        saved = list(Path(window.config.image_save_path).glob('inf_*.png'))
        self.assertEqual(len(saved), 1)

    def test_configuration_default_and_round_trip(self):
        path = self.root / 'config.json'
        path.write_text('{}', encoding='utf-8')
        config = Config(config_file=str(path))
        self.assertTrue(config.result_image_cache_enabled)
        self.assertEqual(config.result_image_cache_limit, 0)
        config.result_image_cache_limit = 100
        config.result_image_cache_enabled = False
        config.save_config()
        self.assertFalse(Config(config_file=str(path)).result_image_cache_enabled)
        self.assertEqual(Config(config_file=str(path)).result_image_cache_limit, 100)
        self.assertEqual(json.loads(path.read_text())['result_image_cache_limit'], 100)


class ResultImageCacheSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_choices_location_enable_state_and_round_trip_in_both_languages(self):
        from PySide6.QtWidgets import QTabWidget
        from src.config_dialog import ConfigDialog
        for language in ('ja', 'en'):
            for limit, expected in ((0, 0), (100, 1), (37, 2)):
                with self.subTest(language=language, limit=limit), tempfile.TemporaryDirectory() as directory:
                    path = Path(directory)/'config.json'
                    # Old settings without the new flag remain enabled.
                    path.write_text(json.dumps({'result_image_cache_limit': limit}), encoding='utf-8')
                    config = Config(str(path))
                    config.language = language
                    database = Mock()
                    dialog = ConfigDialog(config, result_database=database)
                    self.addCleanup(dialog.deleteLater)
                    tabs = dialog.findChild(QTabWidget)
                    additional = tabs.widget(1).widget()
                    self.assertTrue(additional.isAncestorOf(dialog.result_image_cache_enabled_check))
                    self.assertTrue(additional.isAncestorOf(dialog.result_image_cache_limit_spin))
                    self.assertTrue(dialog.result_image_cache_enabled_check.isChecked())
                    self.assertEqual(dialog.result_image_cache_group.checkedId(), expected)
                    self.assertEqual(dialog.result_image_cache_limit_spin.isEnabled(), expected == 2)
                    dialog.result_image_cache_custom_radio.setChecked(True)
                    self.assertTrue(dialog.result_image_cache_limit_spin.isEnabled())
                    dialog.result_image_cache_limit_spin.setValue(55)
                    dialog.result_image_cache_enabled_check.setChecked(False)
                    self.assertTrue(all(not b.isEnabled() for b in dialog.result_image_cache_group.buttons()))
                    self.assertFalse(dialog.result_image_cache_limit_spin.isEnabled())
                    dialog.accept()
                    database.trim_result_image_cache.assert_called_once()
                    saved = Config(str(path))
                    self.assertFalse(saved.result_image_cache_enabled)
                    self.assertEqual(saved.result_image_cache_limit, 55)
                    reopened = ConfigDialog(saved)
                    self.addCleanup(reopened.deleteLater)
                    self.assertFalse(reopened.result_image_cache_enabled_check.isChecked())
                    self.assertEqual(reopened.result_image_cache_group.checkedId(), 2)
                    self.assertEqual(reopened.result_image_cache_limit_spin.value(), 55)
                    reopened.result_image_cache_enabled_check.setChecked(True)
                    reopened.result_image_cache_100_radio.setChecked(True)
                    self.assertFalse(reopened.result_image_cache_limit_spin.isEnabled())
                    reopened.accept()
                    self.assertEqual(Config(str(path)).result_image_cache_limit, 100)
                    reopened.result_image_cache_all_radio.setChecked(True)
                    reopened.accept()
                    final = Config(str(path))
                    self.assertTrue(final.result_image_cache_enabled)
                    self.assertEqual(final.result_image_cache_limit, 0)


if __name__ == '__main__':
    unittest.main()
