"""Offscreen integration test with Qt WebEngine and an isolated WebSocket server.

Run with QT_QPA_PLATFORM=offscreen in an environment with Qt WebEngine's native
libraries. Container-only Chromium flags, if needed, belong in the invocation.
"""

import base64
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtWidgets import QApplication
from websockets.sync.server import serve

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
except ImportError:
    QWebEngineView = None

from src.game_overlay import HtmlLogOverlay, LOG_RECTS
from src.result_rival_images import icon_png


class HistoryTemplateLabelTests(unittest.TestCase):
    def test_play_counts_use_infdc_and_csv_in_best_row(self):
        template_dir = Path(__file__).resolve().parents[1] / 'template'
        for relative_path in ('history_cursong.html', 'v2/history_cursong.html'):
            with self.subTest(template=relative_path):
                html = (template_dir / relative_path).read_text(encoding='utf-8')
                self.assertIn('INFDC', html)
                self.assertIn('CSV', html)
                self.assertNotIn('COUNTER', html)
                self.assertNotIn('OFFICIAL', html)
                self.assertIn('PLAY COUNT', html)
                self.assertIn('best-section', html)


@unittest.skipIf(QWebEngineView is None, 'Qt WebEngine native libraries are unavailable')
class GameOverlayHtmlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait_for(self, predicate, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        self.fail('Timed out waiting for overlay HTML')

    def javascript(self, script):
        result = []
        self.window.view.page().runJavaScript(script, result.append)
        self.wait_for(lambda: len(result) > 0)
        return result[0]

    def setUp(self):
        self.connections = []
        history_item = {'date': '2026/10/25 12:34', 'lamp': 5, 'score': 1800,
                        'score_rate': .9, 'bp': 12, 'opt': 'RANDOM', 'lane_layout': '3172654'}
        today_item = dict(history_item, title='Overlay test song', difficulty='SPA', lv=12,
                          notes=1000, pre_score=1700, pre_bp=15, pre_lamp=4, bpi='15.00')
        self.history = {'music': 'Overlay test song', 'difficulty': 'SPA', 'lv': 12,
                        'notes': 1000, 'best_score': 1800, 'best_score_rate': .9,
                        'best_bp': 12, 'best_lamp': 5, 'best_bpi': '15.00',
                        'counter_play_count': 12, 'official_play_count': 37,
                        'items': [dict(history_item) for _ in range(25)]}
        self.today = {'items': [dict(today_item) for _ in range(30)]}

        def handler(connection):
            self.connections.append(connection)
            connection.send(json.dumps({'type': 'history_cursong', 'data': self.history}))
            connection.send(json.dumps({'type': 'today_updates', 'data': self.today}))
            for _ in connection:
                pass

        self.server = serve(handler, '127.0.0.1', 0)
        self.port = self.server.socket.getsockname()[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.window = HtmlLogOverlay(Path(__file__).resolve().parents[1] / 'template')
        self.loaded = []
        self.window.view.loadFinished.connect(self.loaded.append)
        self.window.present((0, 0, 1260, 900))

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        for connection in self.connections:
            connection.close()
        self.server.shutdown()
        self.thread.join(timeout=3)

    def assert_fits(self):
        size = []
        def has_fitted():
            size[:] = json.loads(self.javascript("""JSON.stringify((() => {
                const rect = document.getElementById('all').getBoundingClientRect();
                return [rect.width, rect.height, innerWidth, innerHeight];
            })())"""))
            return (size[2] > 0 and size[3] > 0
                    and size[0] <= size[2] + 1 and size[1] <= size[3] + 1)
        # Fitting is scheduled with requestAnimationFrame after data/layout changes.
        self.wait_for(has_fitted)
        self.assertGreater(size[2], 0)
        self.assertGreater(size[3], 0)
        self.assertLessEqual(size[0], size[2] + 1)
        self.assertLessEqual(size[1], size[3] + 1)

    def send_rival_images(self, *positions):
        png = base64.b64encode(icon_png(Image.new('RGB', (40, 40), 'red'))).decode('ascii')
        items = [{'x': x, 'y': y, 'png': png} for x, y in positions]
        self.connections[-1].send(json.dumps({'type': 'rival_images', 'data': {'items': items}}))

    def test_rival_images_follow_positions_and_clear_on_empty_or_disconnect(self):
        path = Path(__file__).resolve().parents[1] / 'template' / 'result_rival_images.html'
        url = QUrl.fromLocalFile(str(path))
        url.setQuery(f'websocket_host=127.0.0.1&websocket_port={self.port}')
        self.window.present((0, 0, 1920, 1080))
        self.window.view.setUrl(url)
        self.wait_for(lambda: self.loaded and self.connections)

        def bounds():
            return self.javascript("""Array.from(document.images,
                i => [i.offsetLeft, i.offsetTop, i.naturalWidth, i.naturalHeight]).join(',')""")

        self.send_rival_images((1801, 239))
        self.wait_for(lambda: bounds() == '1801,239,116,128')
        self.send_rival_images()
        self.wait_for(lambda: bounds() == '')
        self.send_rival_images((461, 769))
        self.wait_for(lambda: bounds() == '461,769,116,128')
        self.connections[-1].close()
        self.wait_for(lambda: bounds() == '')

    def test_whole_layout_fits_rival_images_inside_game_frame(self):
        # Load only the two relevant views and point them at the isolated server.
        root = Path(__file__).resolve().parents[1]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        template = Path(temp.name) / 'template'
        template.mkdir()
        css = template.parent / 'out' / 'websocket.css'
        css.parent.mkdir()
        css.write_text(f':root {{ --websocket-port: {self.port}; }}', encoding='utf-8')
        layout = template / 'whole_layout.html'
        source = (root / 'template' / layout.name).read_text(encoding='utf-8')
        layout.write_text(source.replace(
            'https://ajax.googleapis.com/ajax/libs/jquery/3.6.0/jquery.min.js',
            (root / 'export/jquery-3.6.4.min.js').as_uri()), encoding='utf-8')
        rival = template / 'result_rival_images.html'
        rival.write_bytes((root / 'template' / rival.name).read_bytes())

        self.window.present((0, 0, 1920, 1080))
        self.window.view.setUrl(QUrl.fromLocalFile(str(layout)))
        self.wait_for(lambda: self.loaded and self.connections)

        def fits(x, y):
            return self.javascript(f"""(() => {{
                const frame = document.querySelector('.game-inner iframe');
                const icon = frame.contentDocument.images[0];
                if (!icon || !icon.naturalWidth || icon.offsetLeft !== {x} || icon.offsetTop !== {y}) return false;
                const game = document.querySelector('.game-inner');
                const box = game.getBoundingClientRect();
                const rect = frame.getBoundingClientRect();
                const scale = Math.min(game.clientWidth / 1920, game.clientHeight / 1080);
                return frame.clientWidth === 1920 && frame.clientHeight === 1080 &&
                    Math.abs(rect.width - 1920 * scale) < 1 && Math.abs(rect.height - 1080 * scale) < 1 &&
                    Math.abs(rect.left + rect.width / 2 - box.left - box.width / 2) < 1 &&
                    Math.abs(rect.top + rect.height / 2 - box.top - box.height / 2) < 1;
            }})()""")

        self.send_rival_images((1801, 239))
        self.wait_for(lambda: fits(1801, 239))
        width = "document.querySelector('.game-inner iframe').getBoundingClientRect().width"
        original_width = self.javascript(width)
        self.javascript("document.documentElement.style.setProperty('--game-width', '70%')")
        self.wait_for(lambda: self.javascript(width) < original_width)
        self.send_rival_images((461, 769))
        self.wait_for(lambda: fits(461, 769))
        self.send_rival_images()
        self.wait_for(lambda: self.javascript(
            "document.querySelector('.game-inner iframe').contentDocument.images.length === 0"))

    def test_real_templates_receive_snapshots_live_updates_and_fit_all_rows(self):
        self.window.present(LOG_RECTS['song_history'])
        self.window.set_source('song_history', self.port)
        self.wait_for(lambda: bool(self.loaded))
        self.assertTrue(self.loaded[-1])
        self.wait_for(lambda: self.javascript("document.querySelectorAll('#result tbody tr').length") == 20)
        self.assertIn('Overlay test song', self.javascript('document.body.innerText'))
        self.assertIn('1800', self.javascript('document.body.innerText'))
        self.assertEqual(self.javascript("document.querySelector('.counter-play-count').textContent"), '12')
        self.assertEqual(self.javascript("document.querySelector('.official-play-count').textContent"), '37')
        self.assertTrue(self.javascript(
            "document.querySelector('.play-count-badge.counter').textContent.trim().startsWith('INFDC')"
        ))
        self.assertTrue(self.javascript(
            "document.querySelector('.play-count-badge.official').textContent.trim().startsWith('CSV')"
        ))
        self.assert_fits()
        self.history['music'] = 'Updated title'
        self.connections[-1].send(json.dumps({'type': 'history_cursong', 'data': self.history}))
        self.wait_for(lambda: self.javascript("document.querySelector('.title-name')?.textContent") == 'Updated title')
        self.assert_fits()
        self.window.present(LOG_RECTS['today_results'])
        self.window.set_source('today_results', self.port)
        self.loaded.clear()
        self.wait_for(lambda: bool(self.loaded))
        self.assertTrue(self.loaded[-1])
        self.wait_for(lambda: self.javascript("document.querySelectorAll('#results-tbody tr').length") == 6)
        self.assertIn('Overlay test song', self.javascript('document.body.innerText'))
        self.assert_fits()
        previous_width = self.javascript('innerWidth')
        x, y, width, height = LOG_RECTS['today_results']
        self.window.present((x, y, width // 2, height // 2))
        # present() uses physical desktop pixels on Windows; Chromium and Qt
        # widgets use logical pixels when display scaling is enabled.
        self.wait_for(lambda: self.javascript('innerWidth') == self.window.view.width()
                      and self.window.view.width() < previous_width)
        self.assert_fits()
        self.assertTrue(self.window.profile.isOffTheRecord())

    def test_shared_lane_number_format_switches_both_views_and_falls_back_without_layout(self):
        for data in (self.history, self.today):
            data['items'][1]['lane_layout'] = None
            data['items'][2]['lane_layout'] = '?1??B?W'
        for item, table in (('song_history', '#result tbody'), ('today_results', '#results-tbody')):
            with self.subTest(item=item):
                self.window.present(LOG_RECTS[item])
                for enabled in (False, True, False):
                    self.loaded.clear()
                    self.window.set_source(item, self.port, show_lane_numbers=enabled)
                    self.wait_for(lambda: bool(self.loaded))
                    self.assertTrue(self.loaded[-1])
                    self.wait_for(lambda: self.javascript(f'document.querySelectorAll("{table} tr").length') > 2)
                    self.assertEqual(self.javascript("document.documentElement.classList.contains('lane-numbers-enabled')"), enabled)
                    display = self.javascript(f'getComputedStyle(document.querySelector("{table} tr:first-child .lane-option-numbers")).display')
                    self.assertEqual(display != 'none', enabled)
                    if enabled:
                        digits = self.javascript(f'Array.from(document.querySelectorAll("{table} tr:first-child .lane-option-key"), key => key.textContent).join("")')
                        self.assertEqual(digits, '3172654')
                        self.assertEqual(self.javascript(f'document.querySelectorAll("{table} tr:nth-child(2) .lane-option").length'), 0)
                        fallback = self.javascript(f'document.querySelector("{table} tr:nth-child(2)").textContent')
                        self.assertIn('RAN', fallback)
                        self.assertEqual(self.javascript(f'document.querySelectorAll("{table} tr:nth-child(3) .lane-option-key").length'), 7)
                        self.assertEqual(self.javascript(f'document.querySelectorAll("{table} tr:nth-child(3) .lane-option-key-unknown").length'), 4)
                    self.assert_fits()


if __name__ == '__main__':
    unittest.main()
