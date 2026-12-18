"""Run with .codex-venv/bin/python -B -m unittest misc.test_result_rival_images"""

import ast
import base64
import json
import os
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PIL import Image, ImageDraw
from PySide6.QtWidgets import QApplication, QFileDialog

from src.classes import detect_mode, result_side
from src.config import Config
from src.funcs import mosaic_rival_area
from src.game_overlay import GameOverlay, OverlayWindow
from src.image_save_settings import ImageSaveSettings
from src.result_database import ResultDatabase
from src.result_rival_images import (
    Placement, RivalImage, icon_png, match_rival_images, paste_rival_images, rival_rows,
)
from src.rival_image_dialog import RivalImageDialog
from src.ui_en import UIText as English
from src.ui_jp import UIText as Japanese
from src.websocket_server import DataWebSocketServer


def result_frame(names, x=1340, border='#36c9ff'):
    """Synthetic panel. No personal result files or installed fonts required."""
    image = Image.new('RGB', (1920, 1080), 'black')
    draw = ImageDraw.Draw(image)
    draw.rectangle((x+20, 89, x+559, 224), outline=border, width=4)
    for row, name in enumerate(names):
        if not name:
            continue
        y = 289 + 106 * row
        for index, letter in enumerate(name):
            left = x + 157 + index * 13
            if letter == '.':
                draw.rectangle((left, y+13, left+2, y+15), 'white')
            else:
                draw.rectangle((left, y, left+2, y+15), 'white')
                offset = 4 * (ord(letter) - ord('A'))
                draw.rectangle((left, y+offset, left+8, y+offset+2), 'white')
        for pos in (105, 447):
            draw.rectangle((x+pos, y+38, x+pos+4, y+50), 'white')
    return image


class RivalImageTests(unittest.TestCase):
    def setUp(self):
        self.image = result_frame(['A', 'B', 'AAAAB.'])
        self.icons = [icon_png(Image.new('RGBA', (80, 40), color))
                      for color in ('red', 'green', 'blue')]
        self.entries = [RivalImage(mask, icon) for (_, _, mask), icon in
                        zip(rival_rows(self.image), self.icons)]

    def test_reordered_names_both_sides_unknown_blank_and_sixth_row(self):
        self.assertEqual(len(self.entries), 3)
        for side, x in ((result_side._1p, 1340), (result_side._2p, 0)):
            image = result_frame(['B', None, 'AAAAB', 'C', 'AAAAB.', 'A'], x)
            image.putpixel((x+158, 290), (60, 60, 60))  # light capture noise
            found = match_rival_images(image, self.entries, side)
            self.assertEqual(found, [
                (x+461, 239, self.icons[1]), (x+461, 663, self.icons[2]),
                (x+461, 769, self.icons[0]),
            ])
            self.assertEqual(found, match_rival_images(image, self.entries))
            output = paste_rival_images(image, found)
            self.assertEqual(output.getpixel((x+528, 842)), (255, 0, 0))
            self.assertEqual(output.getpixel((x+528, 792)), (0, 0, 0))  # transparent padding
            self.assertEqual(image.getpixel((x+528, 842)), (0, 0, 0))

    def test_previous_icons_keep_assignments_and_visible_content_fills_the_height(self):
        for size in ((72, 88), (104, 104)):
            with self.subTest(size=size):
                icon = Image.new('RGBA', size)
                ImageDraw.Draw(icon).rectangle((19, 15, 50, 67), fill='red')
                buffer = BytesIO()
                icon.save(buffer, 'PNG')
                entry = RivalImage(self.entries[0].mask, buffer.getvalue())
                loaded = RivalImage.load_all({'result_rival_images': [entry.to_config()]})
                placements = match_rival_images(self.image, loaded)
                self.assertEqual(len(placements), 1)
                with Image.open(BytesIO(placements[0].png)) as expanded:
                    self.assertEqual(expanded.size, (116, 128))
                    self.assertEqual(expanded.getbbox()[1::2], (0, 128))
                    self.assertEqual(expanded.getpixel((0, 0))[3], 0)

    def test_new_art_trims_transparent_margins_without_distorting(self):
        image = Image.new('RGBA', (240, 240))
        ImageDraw.Draw(image).rectangle((88, 56, 151, 183), fill='red')
        with Image.open(BytesIO(icon_png(image))) as icon:
            self.assertEqual(icon.size, (116, 128))
            self.assertEqual(icon.getbbox(), (26, 0, 90, 128))

    def test_larger_icons_keep_the_name_and_score_area_with_infinitas_row_positions(self):
        icon = icon_png(Image.new('RGBA', (40, 40), 'red'))
        entries = [RivalImage(self.entries[0].mask, icon)]
        for origin in (0, 1340):
            image = result_frame(['A', 'A'], x=origin)
            placements = match_rival_images(image, entries)
            self.assertEqual(len(placements), 2)
            first, second = placements
            self.assertEqual(second.y - first.y, 106)
            self.assertEqual(first.y, 239)
            self.assertGreater(first.y + 128, second.y)
            output = paste_rival_images(image, placements)
            self.assertEqual(output.crop((origin, 239, origin+461, 473)).tobytes(),
                             image.crop((origin, 239, origin+461, 473)).tobytes())
            self.assertEqual(output.getpixel((origin+576, first.y + 15)), (255, 0, 0))
            self.assertEqual(output.getpixel((origin+577, first.y + 15)), (0, 0, 0))

    def test_absent_radar_cut_mosaic_wrong_side_unassigned_and_ambiguous(self):
        for image in (None, result_frame([]), result_frame(['A'], border='#602abc'),
                      self.image.crop((0, 0, 1360, 1080)),
                      mosaic_rival_area(self.image, result_side._1p)):
            self.assertEqual(list(rival_rows(image)), [])
        self.assertFalse(match_rival_images(self.image, self.entries, result_side._2p))
        self.assertFalse(match_rival_images(self.image, [RivalImage(self.entries[0].mask)]))
        self.assertFalse(match_rival_images(self.image, [self.entries[0]] * 2))


class RivalSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = Config(str(self.root / 'config.json'))

    def test_files_and_live_capture_merge_and_keep_assignments_per_account(self):
        for ui in (Japanese, English):
            with self.subTest(ui=ui):
                self.config.selected_account['result_rival_images'] = []
                live = Mock(return_value=None)
                widget = ImageSaveSettings(ui, live_result=live)
                self.addCleanup(widget.deleteLater)
                widget.load_config_values(self.config)
                widget.rivalarea_cut_radio.setChecked(True)
                self.assertFalse(widget.save_rival_images_check.isEnabled())
                dialog = RivalImageDialog(ui, widget.rival_images, live)
                self.addCleanup(dialog.deleteLater)
                dialog.capture_button.click()
                self.assertEqual(dialog.status.text(), ui.rival_images.no_panel)
                live.return_value = result_frame(['A', 'B'])
                dialog.capture_button.click()
                self.assertEqual(dialog.table.rowCount(), 2)
                icon = self.root / '自分.png'
                Image.new('RGBA', (50, 50), 'red').save(icon)
                with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(icon), '')):
                    dialog.choose_image(0)
                original = dialog.entries[0]
                files = []
                for index, names in enumerate((['C', 'A'], ['B', 'D'])):
                    path = self.root / f'{index}.png'
                    result_frame(names, x=0).save(path)
                    files.append(str(path))
                with patch.object(QFileDialog, 'getOpenFileNames', return_value=(files, '')):
                    dialog.add_files()
                self.assertEqual(dialog.table.rowCount(), 4)
                self.assertIs(dialog.entries[0], original)
                self.assertEqual(widget.rival_images, [])
                widget.rival_images = dialog.entries
                widget.broadcast_rival_images_check.setChecked(True)
                widget.apply_to_config(self.config)
                self.config.save_config()
                loaded = Config(self.config.config_file)
                self.assertTrue(loaded.broadcast_rival_images)
                entries = RivalImage.load_all(loaded.selected_account)
                self.assertEqual(len(entries), 4)
                self.assertEqual(match_rival_images(result_frame(['B', 'A']), entries),
                                 [(1801, 345, original.png)])
                loaded.accounts.append({'id': 'second', 'name': 'Second'})
                loaded.select_account('second')
                self.assertEqual(RivalImage.load_all(loaded.selected_account), [])
                cancelled = RivalImageDialog(ui, entries, live)
                self.addCleanup(cancelled.deleteLater)
                cancelled.remove_entry(0)
                cancelled.reject()
                self.assertEqual(len(entries), 4)

    @patch('src.game_overlay._USE_COLOR_KEY', False)
    def test_native_overlay_coexists_with_history_and_hides_when_not_visible(self):
        self.config.enable_game_overlay = True
        overlay = GameOverlay(self.config)
        self.addCleanup(overlay.close)
        png = icon_png(Image.new('RGB', (116, 128), 'red'))
        items = [Placement(461, 239, png), Placement(461, 769, png)]
        with patch.object(overlay, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay') as history:
            overlay.update(detect_mode.result, {}, 8767, rival_images=items)
            history.return_value.present.assert_called_once_with((581, 360, 764, 585))
            panel = overlay.rival_image_window
            self.assertEqual(panel._desktop_rect, (461, 239, 116, 658))
            image = panel.grab().toImage()
            self.assertEqual(image.pixelColor(15, 570).name(), '#ff0000')
            self.assertEqual(image.pixelColor(15, 200).alpha(), 0)
            overlay.update(detect_mode.result, {}, 8767, rival_images=[])
            self.assertFalse(panel.isVisible())
            overlay.update(detect_mode.result, {}, 8767, rival_images=items, capture_ready=False)
            self.assertFalse(panel.isVisible())
            overlay.update(detect_mode.select, {}, 8767, rival_images=items)
            self.assertFalse(panel.isVisible())

    def test_color_key_native_overlay_fills_empty_area_with_key_color(self):
        self.config.enable_game_overlay = True
        overlay = GameOverlay(self.config)
        self.addCleanup(overlay.close)
        png = icon_png(Image.new('RGB', (116, 128), 'red'))
        items = [Placement(461, 239, png), Placement(461, 769, png)]
        with patch('src.game_overlay._USE_COLOR_KEY', True), \
                patch.object(overlay, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay'):
            overlay.update(detect_mode.result, {}, 8767, rival_images=items)
            image = overlay.rival_image_window.grab().toImage()
        self.assertEqual(image.pixelColor(15, 570).name(), '#ff0000')
        self.assertEqual(image.pixelColor(15, 200), OverlayWindow.COLOR_KEY)

    def test_color_key_keeps_key_colored_rival_image_visible(self):
        self.config.enable_game_overlay = True
        overlay = GameOverlay(self.config)
        self.addCleanup(overlay.close)
        png = icon_png(Image.new('RGB', (116, 128), '#ff00ff'))
        with patch('src.game_overlay._USE_COLOR_KEY', True), \
                patch.object(overlay, '_target_bbox', return_value=(0, 0, 1920, 1080)), \
                patch('src.game_overlay.HtmlLogOverlay'):
            overlay.update(detect_mode.result, {}, 8767, rival_images=[Placement(461, 239, png)])
            image = overlay.rival_image_window.grab().toImage()
        self.assertEqual(image.pixelColor(15, 60).name(), '#ff00fe')

    def test_latest_raw_frame_change_and_clear_even_after_result_is_saved(self):
        tree = ast.parse(Path('notes_counter.pyw').read_text(encoding='utf-8'))
        methods = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                   and node.name in ('current_result_image', 'update_game_overlay')]
        scope = dict(detect_mode=detect_mode, match_rival_images=match_rival_images)
        exec(compile(ast.Module(body=methods, type_ignores=[]), 'notes_counter.pyw', 'exec'), scope)
        raw = result_frame(['A'])
        mask = next(rival_rows(raw))[2]
        source = SimpleNamespace(screen=SimpleNamespace(original=raw), is_capture_ready=lambda: True)
        window = SimpleNamespace(
            config=self.config, obs_manager=source, current_mode=detect_mode.result,
            _result_screen_handled=True, result_database=Mock(), game_overlay=Mock(),
            rival_images=[RivalImage(mask, b'icon')], _broadcast_rival_images=[],
            _select_overlay_data={}, play_count=1, today_judge=SimpleNamespace(notes=1, score_rate=1),
        )
        current, update = scope['current_result_image'], scope['update_game_overlay']
        self.assertIs(current(window), raw)
        update(window)
        broadcast = window.result_database.broadcast_rival_images
        broadcast.assert_not_called()
        self.config.broadcast_rival_images = True
        update(window)
        update(window)
        broadcast.assert_called_once_with([(1801, 239, b'icon')])
        source.screen.original = result_frame(['B', 'A'])
        update(window)
        broadcast.assert_called_with([(1801, 345, b'icon')])
        source.screen.original = result_frame(['A'], border='purple')
        update(window)
        broadcast.assert_called_with([])
        window.current_mode = detect_mode.select
        self.assertIsNone(current(window))


class RivalWebSocketTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_coordinates_and_icon_are_sent_and_clear_replaces_snapshot(self):
        db = ResultDatabase.__new__(ResultDatabase)
        db.ws_server = Mock()
        db.broadcast_rival_images([Placement(461, 239, b'png')])
        data = db.ws_server.update_rival_images.call_args.args[0]
        self.assertEqual(data, {'items': [
            {'x': 461, 'y': 239, 'png': base64.b64encode(b'png').decode('ascii')},
        ]})
        server = DataWebSocketServer()
        await server.broadcast_rival_images(data)
        send = AsyncMock()
        client = Mock(send=send)
        await server.register_client(client)
        self.assertEqual(json.loads(send.call_args.args[0]), {'type': 'rival_images', 'data': data})
        await server.broadcast_rival_images({'items': []})
        self.assertEqual(json.loads(send.call_args.args[0])['data']['items'], [])
        await server.send_latest_data(client)
        self.assertEqual(json.loads(send.call_args.args[0])['data']['items'], [])
