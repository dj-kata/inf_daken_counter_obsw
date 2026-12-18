"""Game overlays, owned and updated exclusively by the Qt GUI thread."""

import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import time

import numpy as np
from PySide6.QtCore import (QLibraryInfo, QRectF, QTime, Qt, QtMsgType, QUrl,
                            QUrlQuery, qInstallMessageHandler)
from PySide6.QtGui import QBitmap, QColor, QFont, QImage, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QWidget, QVBoxLayout

from src.classes import detect_mode
from src.logger import get_logger
from src.result_rival_images import ICON_SIZE
from src.webengine_runtime import configure_frozen_webengine, validate_webengine_version

logger = get_logger(__name__)
_qt_message_handler = None


def install_qt_diagnostics():
    """Persist native Qt fatal messages, which aren't Python exceptions."""
    global _qt_message_handler
    if _qt_message_handler is not None:
        return

    def handler(kind, context, message):
        if kind == QtMsgType.QtFatalMsg:
            logger.critical('Qt fatal: %s', message)
        elif kind == QtMsgType.QtCriticalMsg:
            logger.error('Qt critical: %s', message)
        else:
            logger.debug('Qt: %s', message)
        if previous is not None:
            previous(kind, context, message)

    previous = qInstallMessageHandler(handler)
    _qt_message_handler = handler

# Fit beside the scratch on the keyboard panel, below the note field even
# without LIFT. Coordinates are relative to a 1920x1080 game client.
RANDOM_PROFILES = {'1P': (170, 755, .70), '2P': (1421, 755, .70)}
# Keep a small inset inside the marked safe areas of the 1920x1080 screens.
LOG_RECTS = {
    'song_history': (565, 360, 780, 585),
    'today_results': (22, 615, 564, 180),
}
MISSING_CHART_RECT = (925, 407, 305, 80)
# Between the clear-rate bar and rival-score panel on the selection screen.
SELECT_DIFFICULTY_RECT = (628, 667, 620, 80)
SELECT_PLAY_STATS_WIDTH = 268
DAILY_STATS_SIZE = (390, 58)
DAILY_STATS_CLOCK_HEIGHT = 34
LOG_TEXT_SCALES = {'small': 1.0, 'medium': 1.25, 'large': 1.5}
LOG_MAX_ROWS = {
    'song_history': {'medium': 16, 'large': 13},
    'today_results': {'medium': 5, 'large': 4},
}
ACTIVE_LANE_PHASES = {'recording', 'registered', 'ready', 'analyzing', 'partial',
                      'confirmed', 'failed', 'needs_normal'}


def visible_overlay(config, mode, state, capture_ready=True):
    """Select an item; unknown/stale game states must never retain a log."""
    if not config.enable_game_overlay or not capture_ready:
        return None
    if mode == detect_mode.result and config.overlay_song_history:
        return 'song_history'
    if mode == detect_mode.select and config.overlay_today_results:
        return 'today_results'
    if (mode == detect_mode.play and config.overlay_random_lane
            and config.enable_random_lane_analysis
            and state.get('phase') in ACTIVE_LANE_PHASES
            and state.get('side') in RANDOM_PROFILES
            and valid_lane_layout(state.get('layout'))):
        return 'random_lane'
    return None


def valid_lane_layout(layout):
    if not isinstance(layout, str) or len(layout) != 7 or layout == '???????':
        return False
    if any(ch not in '1234567WB?' for ch in layout):
        return False
    known = [ch for ch in layout if ch in '1234567']
    return (len(set(known)) == len(known)
            and sum(ch in '1357W' for ch in layout) <= 4
            and sum(ch in '246B' for ch in layout) <= 3)


def lane_colors(character):
    if character == '?':
        return '#777777', '#000000'
    if character in '246B':
        return '#0066cc', '#ffff00'
    return '#ffffff', '#d00000' if character == '1' else '#000000'


def scaled_rect(rect, game_bbox):
    x, y, width, height = rect
    left, top, right, bottom = game_bbox
    sx, sy = (right - left) / 1920, (bottom - top) / 1080
    return (round(left + x * sx), round(top + y * sy),
            max(1, round(width * sx)), max(1, round(height * sy)))


def daily_stats_rect(position, show_clock=False):
    width, height = DAILY_STATS_SIZE
    if show_clock:
        height += DAILY_STATS_CLOCK_HEIGHT
    margin = 18
    positions = {
        'top_left': (margin, margin),
        'top_right': (1920 - margin - width, margin),
        'bottom_left': (margin, 1080 - margin - height),
        'bottom_right': (1920 - margin - width, 1080 - margin - height),
    }
    x, y = positions.get(position, positions['top_left'])
    return x, y, width, height


def daily_stats_values(data):
    """Return overlay labels without thousands separators."""
    data = data or {}
    values = (
        ('PLAY', int(data.get('playcount', 0))),
        ('NOTES', int(data.get('notes', 0))),
        ('RATE', data.get('score_rate', '0.00%')),
    )
    return tuple((label, str(value).replace(',', '')) for label, value in values)


def daily_stats_period_matches(period, mode):
    if period == 'result_only':
        return mode == detect_mode.result
    if period == 'non_play':
        return mode != detect_mode.play
    return True


def log_display_options(item, size):
    """Return in-frame HTML magnification and a matching row limit."""
    normalized = size if size in LOG_TEXT_SCALES else 'small'
    return LOG_TEXT_SCALES[normalized], LOG_MAX_ROWS.get(item, {}).get(normalized)


def _display_value(value):
    if value is None or value == '':
        return ''
    return str(value)


def _chart_label(style, difficulty):
    suffixes = {
        'BEGINNER': 'B', 'NORMAL': 'N', 'HYPER': 'H',
        'ANOTHER': 'A', 'LEGGENDARIA': 'L',
    }
    return (style or '').upper() + suffixes.get(difficulty, '')


def _chart_color(difficulty):
    return {
        'ANOTHER': '#ff4444', 'BEGINNER': '#44ff44', 'NORMAL': '#4444ff',
        'HYPER': '#ffff44', 'LEGGENDARIA': '#ff44ff',
    }.get(difficulty, '#ffffff')


def _katate_color(value):
    try:
        band = int(value)
    except (TypeError, ValueError):
        return '#ffffff'
    if band == 1:
        return '#ffffff'
    if band <= 3:
        return '#99ff66'
    if band <= 5:
        return '#66aaff'
    if band <= 7:
        return '#ff6666'
    if band <= 9:
        return '#ffeb3b'
    return '#f8f2ff'


def select_difficulty_rows(data):
    """Build colored rows matching history_cursong's difficulty palette."""
    if not data:
        return []
    style = data.get('style')
    level = data.get('level')
    difficulty = data.get('difficulty')
    chart = _chart_label(style, difficulty)
    heading = [
        (f'☆{level}', '#ffeb3b'),
        (f' {chart}', _chart_color(difficulty)),
        ('  ', '#ffffff'),
    ]
    rows = []
    if (style == 'sp' and level in (11, 12)
            and (level == 12 or data.get('sp11_enabled'))):
        clear = _display_value(data.get(f'sp{level}_clear'))
        hard = _display_value(data.get(f'sp{level}_hard'))
        if clear or hard:
            clear_color = '#b6ff70' if level == 11 else '#9ee7ff'
            hard_color = '#ffb060' if level == 11 else '#ff86b4'
            rows.append(heading + [
                ('ノマゲ ', '#ffffff'), (clear or '?', clear_color),
                ('  /  ', '#888888'), ('ハード ', '#ffffff'),
                (hard or '?', hard_color),
            ])
    elif style == 'dp':
        unofficial = _display_value(data.get('dp_unofficial'))
        if unofficial:
            rows.append(heading + [('DP非公式難易度  ', '#ffffff'),
                                   (unofficial, '#ffffff')])
        if level == 12:
            ereter = [
                (label, _display_value(data.get(key)), value_color)
                for label, key, value_color in (
                    ('EC', 'dp_ereter_easy', '#96ff6e'),
                    ('HC', 'dp_ereter_hard', '#ff5069'),
                    ('EXH', 'dp_ereter_exh', '#ffeb46'),
                )
            ]
            values = [(label, value, value_color)
                      for label, value, value_color in ereter if value]
            if values:
                row = [('ereter.net  ', '#e1bee7')]
                for index, (label, value, value_color) in enumerate(values):
                    if index:
                        row.append(('  /  ', '#888888'))
                    row.extend(((f'{label} ', '#ce93d8'), (value, value_color)))
                rows.append(row)
    sp_level_clear = _display_value(data.get('sp_level_clear'))
    if (data.get('sp_level_enabled') and style == 'sp'
            and level in (9, 10) and sp_level_clear):
        rows.append(heading + [
            ('ノマゲ以下難易度  ', '#ffffff'),
            (sp_level_clear, '#9ee7ff'),
        ])
    katate = _display_value(data.get('katate_band'))
    if data.get('katate_enabled') and style == 'sp' and katate:
        rows.append([
            ('片手難易度  ', '#ffffff'), (f'☆{level}', '#ffeb3b'),
            (f'-{katate}', _katate_color(katate)),
        ])
    return rows


def select_play_stats(data):
    """単曲ログの PLAY COUNT と同じラベル・配色で回数を並べる。"""
    if data.get('counter_play_count') is None:
        return None
    counts = [('INFDC', str(data['counter_play_count']), '#b9d9ff')]
    official = data.get('official_play_count')
    if official is not None:
        counts.append(('CSV', str(official), '#ffe7a3'))
    return counts, data.get('last_played_at') or '—'


def select_difficulty_lines(data):
    return [''.join(text for text, _color in row) for row in select_difficulty_rows(data)]


# Windows 10 cannot exclude per-pixel-alpha windows from capture; use a color key there.
_USE_COLOR_KEY = sys.platform == 'win32' and sys.getwindowsversion().platform_version[2] < 22000


class OverlayWindow(QWidget):
    COLOR_KEY = QColor(255, 0, 255)

    def __init__(self, color_key_fallback=True):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self._color_key = color_key_fallback and _USE_COLOR_KEY
        if not self._color_key:
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self._desktop_rect = None
        self._next_topmost_refresh = 0
        if sys.platform == 'win32':
            if self._color_key:
                self._apply_color_key()
            affinity = ctypes.windll.user32.SetWindowDisplayAffinity
            affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
            affinity.restype = wintypes.BOOL
            # Keep overlays out of desktop/GDI captures used by OCR.
            if not affinity(int(self.winId()), 0x11):  # WDA_EXCLUDEFROMCAPTURE
                logger.warning('Could not exclude game overlay from screen capture')

    def _apply_color_key(self):
        user32 = ctypes.windll.user32
        hwnd = wintypes.HWND(int(self.winId()))
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x80000)  # WS_EX_LAYERED
        user32.SetLayeredWindowAttributes(hwnd, 0xFF00FF, 0, 0x1)  # COLOR_KEY, LWA_COLORKEY

    def paint_content(self, painter):
        pass

    def paintEvent(self, event):
        if not self._color_key:
            self.paint_content(QPainter(self))
            return
        # Draw the translucent design, flatten it on black and key out the empty pixels.
        dpr = self.devicePixelRatioF()
        layer = QImage(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)),
                       QImage.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.transparent)
        painter = QPainter(layer)
        self.paint_content(painter)
        painter.end()
        layer.setDevicePixelRatio(1)
        flat = QImage(layer.size(), QImage.Format_RGB32)
        flat.fill(Qt.black)
        painter = QPainter(flat)
        painter.drawImage(0, 0, layer)
        painter.end()
        # Keep the key color in drawn content (e.g. user rival images) from turning transparent.
        pixels = np.frombuffer(flat.bits(), np.uint32)
        pixels[pixels == 0xFFFF00FF] = 0xFFFF00FE
        painter = QPainter(flat)
        painter.setClipRegion(QRegion(flat.rect()) - QRegion(QBitmap.fromImage(layer.createAlphaMask())))
        painter.fillRect(flat.rect(), self.COLOR_KEY)
        painter.end()
        flat.setDevicePixelRatio(dpr)
        QPainter(self).drawImage(0, 0, flat)

    def present(self, rect):
        geometry_changed = self._desktop_rect != rect
        needs_show = not self.isVisible()
        if geometry_changed:
            self._desktop_rect = rect
        if sys.platform != 'win32' and geometry_changed:
            self.setGeometry(*rect)
        elif sys.platform == 'win32' and geometry_changed:
            # SetWindowPos alone can leave QWidget's cached size (and the
            # browser viewport) at 0x0. Initialize Qt's logical size as well.
            dpr = self.devicePixelRatioF()
            self.resize(max(1, round(rect[2] / dpr)), max(1, round(rect[3] / dpr)))
        if needs_show:
            self.show()
            if self._color_key:
                self._apply_color_key()
        if sys.platform == 'win32':
            now = time.monotonic()
            if not (geometry_changed or needs_show or now >= self._next_topmost_refresh):
                return
            self._next_topmost_refresh = now + 1.0
            # Native desktop pixels keep placement correct with mixed DPI and
            # monitors at negative coordinates. Reassert HWND_TOPMOST because
            # fullscreen/display-mode changes can drop only the Z-order while
            # QWidget still reports itself as visible.
            set_pos = ctypes.windll.user32.SetWindowPos
            set_pos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
            set_pos.restype = wintypes.BOOL
            if not set_pos(int(self.winId()), wintypes.HWND(-1), *rect, 0x0010):
                logger.warning('Failed to position game overlay: %s', rect)


class RivalImageOverlay(OverlayWindow):
    """ライバル欄の右端だけを覆う透過ウィンドウ。"""

    def __init__(self):
        super().__init__()
        self.placements = []
        self.pixmaps = []

    def show_images(self, placements, bbox):
        if self.placements != placements:
            self.placements = placements
            self.pixmaps = []
            for item in placements:
                pixmap = QPixmap()
                pixmap.loadFromData(item.png)
                self.pixmaps.append(pixmap)
            self.update()
        width, height = ICON_SIZE
        first = placements[0]
        self.strip_height = placements[-1].y - first.y + height
        self.present(scaled_rect((first.x, first.y, width, self.strip_height), bbox))

    def paint_content(self, painter):
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.scale(self.width() / ICON_SIZE[0], self.height() / self.strip_height)
        for item, pixmap in zip(self.placements, self.pixmaps):
            painter.drawPixmap(0, item.y - self.placements[0].y, pixmap)


class RandomLaneOverlay(OverlayWindow):
    def __init__(self):
        super().__init__()
        self.layout_text = ''
        self.setWindowTitle('INFINITAS RANDOM overlay')

    def set_layout(self, layout):
        if self.layout_text != layout:
            self.layout_text = layout
            self.update()

    def paint_content(self, painter):
        # Same panel/key geometry as the original, with this app's lane colors.
        painter.scale(self.width() / 470, self.height() / 96)
        painter.fillRect(QRectF(0, 0, 470, 96), QColor('#171717'))
        painter.setFont(QFont('Consolas', 30, QFont.Bold))
        for i, ch in enumerate(self.layout_text):
            rect = QRectF(14 + i * 64, 12, 58, 72)
            background, foreground = lane_colors(ch)
            painter.fillRect(rect, QColor(background))
            painter.setPen(QPen(QColor('#000000'), 2))
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
            if ch in '1234567':
                painter.setPen(QColor(foreground))
                painter.drawText(rect, Qt.AlignCenter, ch)


class MissingChartOverlay(OverlayWindow):
    def paint_content(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(self.width() / MISSING_CHART_RECT[2], self.height() / MISSING_CHART_RECT[3])
        rect = QRectF(2, 2, MISSING_CHART_RECT[2] - 4, MISSING_CHART_RECT[3] - 4)
        painter.setBrush(QColor(0, 0, 0, 205))
        painter.setPen(QPen(QColor('#ff3030'), 4))
        painter.drawRoundedRect(rect, 7, 7)
        painter.setPen(QColor('#fff2a8'))
        painter.setFont(QFont('Meiryo UI', 21, QFont.Bold))
        painter.drawText(rect, Qt.AlignCenter, '正規譜面未登録')


class SelectionDifficultyOverlay(OverlayWindow):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.play_stats = None

    def set_data(self, rows, play_stats):
        if rows != self.rows or play_stats != self.play_stats:
            self.rows = rows
            self.play_stats = play_stats
            self.update()

    def paint_content(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(self.width() / SELECT_DIFFICULTY_RECT[2],
                      self.height() / SELECT_DIFFICULTY_RECT[3])
        width, height = SELECT_DIFFICULTY_RECT[2:]
        difficulty_width = width - SELECT_PLAY_STATS_WIDTH if self.play_stats else width
        left = 0 if self.rows else difficulty_width
        rect = QRectF(left + 1, 1, width - left - 2, height - 2)
        painter.setBrush(QColor(8, 16, 28, 218))
        painter.setPen(QPen(QColor('#35d9ff'), 2))
        painter.drawRoundedRect(rect, 6, 6)
        if self.play_stats:
            self._draw_play_stats(painter, difficulty_width)
        if not self.rows:
            return
        font = QFont('Meiryo UI', 18, QFont.Bold)
        if self.play_stats:
            font.setPixelSize(18)
        painter.setFont(font)
        line_height = 31 if len(self.rows) > 1 else 40
        top = (height - line_height * len(self.rows)) / 2
        metrics = painter.fontMetrics()
        inset = 10 if self.play_stats else 14
        available = difficulty_width - 2 * inset
        for index, row in enumerate(self.rows):
            widths = [metrics.horizontalAdvance(text) for text, _ in row]
            painter.save()
            painter.translate(inset, top + index * line_height)
            if sum(widths) > available:
                painter.scale(available / sum(widths), 1)
            x = 0
            for (text, color), width in zip(row, widths):
                painter.setPen(QColor(color))
                painter.drawText(QRectF(x, 0, width + 3, line_height),
                                 Qt.AlignVCenter | Qt.AlignLeft, text)
                x += width
            painter.restore()

    def _draw_play_stats(self, painter, left):
        counts, last_played = self.play_stats
        count_width = 126
        date_width = SELECT_PLAY_STATS_WIDTH - count_width
        painter.save()
        painter.translate(left, 0)
        painter.setPen(QColor('#445577'))
        if self.rows:
            painter.drawLine(0, 8, 0, 72)
        painter.drawLine(count_width, 8, count_width, 72)

        def draw(text, x, y, width, size, color='#ffffff', align=Qt.AlignCenter):
            font = QFont('Arial', -1, QFont.Bold)
            font.setPixelSize(size)
            painter.setFont(font)
            text_width = painter.fontMetrics().horizontalAdvance(text)
            if text_width > width:
                font.setPixelSize(max(1, int(size * width / text_width)))
                painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(QRectF(x, y, width, 23), align | Qt.AlignVCenter, text)
            return font.pixelSize()

        draw('PLAY COUNT', 0, 3, count_width, 15, '#ce93d8')
        draw('LAST PLAYED', count_width, 3, date_width, 15, '#ce93d8')
        for index, (label, value, color) in enumerate(counts):
            y = 26 + index * 23 if len(counts) == 2 else 37
            draw(label, 11, y, 52, 15, color, Qt.AlignLeft)
            draw(value, 64, y, 51, 21, align=Qt.AlignRight)
        date, _, clock = last_played.partition(' ')
        date_size = draw(date, count_width, 26 if clock else 37, date_width, 19)
        if clock:
            draw(clock, count_width, 49, date_width, date_size)
        painter.restore()


class DailyStatsOverlay(OverlayWindow):
    def __init__(self):
        super().__init__()
        self.data = {}
        self.show_clock = False
        self.clock_text = ''

    def set_data(self, data, show_clock=False):
        data = data or {}
        changed = data != self.data or show_clock != self.show_clock
        if data != self.data:
            self.data = dict(data)
        self.show_clock = show_clock
        if show_clock:
            text = QTime.currentTime().toString('HH:mm')
            if text != self.clock_text:
                self.clock_text = text
                changed = True
        if changed:
            self.update()

    def paint_content(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        panel_width, stats_height = DAILY_STATS_SIZE
        clock_height = DAILY_STATS_CLOCK_HEIGHT if self.show_clock else 0
        height = stats_height + clock_height
        painter.scale(self.width() / panel_width, self.height() / height)
        rect = QRectF(1, 1, panel_width - 2, height - 2)
        painter.setBrush(QColor(5, 12, 22, 210))
        painter.setPen(QPen(QColor('#28cfff'), 2))
        painter.drawRoundedRect(rect, 7, 7)
        if self.show_clock:
            painter.setPen(QPen(QColor('#28cfff'), 1))
            painter.drawLine(1, clock_height, panel_width - 1, clock_height)
            painter.setPen(QColor('#ffffff'))
            painter.setFont(QFont('Consolas', 18, QFont.Bold))
            painter.drawText(
                QRectF(1, 1, panel_width - 2, clock_height - 1),
                Qt.AlignCenter,
                self.clock_text,
            )
        values = daily_stats_values(self.data)
        widths = (90, 155, 120)
        x = 12
        for (label, value), column_width in zip(values, widths):
            painter.setPen(QColor('#a9b8c8'))
            painter.setFont(QFont('Arial', 9, QFont.Bold))
            painter.drawText(
                QRectF(x, clock_height + 7, column_width, 14), Qt.AlignLeft | Qt.AlignVCenter, label
            )
            painter.setPen(QColor('#ffffff'))
            painter.setFont(QFont('Consolas', 20, QFont.Bold))
            painter.drawText(
                QRectF(x, clock_height + 20, column_width, 31), Qt.AlignLeft | Qt.AlignVCenter, value
            )
            x += column_width


class HtmlLogOverlay(OverlayWindow):
    def __init__(self, template_dir):
        install_qt_diagnostics()
        if getattr(sys, 'frozen', False) and sys.platform == 'win32':
            paths = configure_frozen_webengine(Path(sys.executable).parent)
            logger.info('Qt WebEngine runtime: %s', paths)
        validate_webengine_version(QLibraryInfo.version().toString())
        super().__init__(color_key_fallback=False)
        # Do not start Chromium or load its libraries while overlays are disabled
        # or when only the native RANDOM panel is enabled.
        from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile,
                                           QWebEngineScript, QWebEngineSettings,
                                           QWebEngineUrlRequestInterceptor, qWebEngineVersion)
        validate_webengine_version(qWebEngineVersion())
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.template_dir = Path(template_dir)
        self.view = QWebEngineView(self)
        # An off-the-record profile needs no persistent browser cache. The view
        # is the first child, so its page is destroyed before this profile.
        self.profile = QWebEngineProfile(self)
        class OfflineFonts(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info):
                # The game overlay must load while offline, too. Keep the
                # templates' local assets and loopback WebSocket available.
                if info.requestUrl().host() in ('fonts.googleapis.com', 'fonts.gstatic.com'):
                    info.block(True)
        self.font_requests = OfflineFonts(self.profile)
        self.profile.setUrlRequestInterceptor(self.font_requests)
        self.view.setPage(QWebEnginePage(self.profile, self.view))
        self.view.setFocusPolicy(Qt.NoFocus)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.view.page().setBackgroundColor(QColor(Qt.transparent))
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        script = QWebEngineScript()
        script.setName('Fit game overlay')
        script.setInjectionPoint(QWebEngineScript.DocumentReady)
        script.setWorldId(QWebEngineScript.MainWorld)
        script.setSourceCode((self.template_dir / 'game_overlay.js').read_text(encoding='utf-8'))
        self.view.page().scripts().insert(script)
        self._source = None
        self.setWindowTitle('INFINITAS log overlay')

    def set_source(self, item, port, show_lane_numbers=False, max_rows=None, text_scale=1.0):
        source = (item, port, bool(show_lane_numbers), max_rows, float(text_scale))
        if source == self._source:
            return
        self._source = source
        filename = 'history_cursong.html' if item == 'song_history' else 'today_result.html'
        path = self.template_dir / filename
        if not path.is_file():
            raise FileNotFoundError(path)
        url = QUrl.fromLocalFile(str(path.resolve()))
        query = QUrlQuery()
        query.addQueryItem('websocket_host', '127.0.0.1')
        query.addQueryItem('websocket_port', str(port))
        query.addQueryItem('show_lane_numbers', '1' if show_lane_numbers else '0')
        query.addQueryItem('overlay_text_scale', str(text_scale))
        if max_rows is not None:
            query.addQueryItem('max_rows', str(max_rows))
        elif item == 'today_results':
            query.addQueryItem('max_rows', '6')
        url.setQuery(query)
        self.view.setUrl(url)


class GameOverlay:
    def __init__(self, config, template_dir=None, error_callback=None):
        self.config = config
        base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
        self.template_dir = Path(template_dir) if template_dir else base / 'template'
        self.error_callback = error_callback
        self.random_window = None
        self.rival_image_window = None
        self.log_window = None
        self.missing_chart_window = None
        self.difficulty_window = None
        self.daily_stats_window = None
        self._log_failed = False
        self._target = None
        self._game_bbox = None
        self._next_target_check = 0
        self._daily_visibility_state = None
        self._closed = False

    def set_config(self, config):
        self.config = config
        self.close()
        self._closed = False

    def _target_bbox(self):
        if sys.platform != 'win32':
            return None
        now = time.monotonic()
        if now >= self._next_target_check:
            self._next_target_check = now + .5
            if self._target is None:
                from src.direct_window_capture import DirectWindowCapture
                self._target = DirectWindowCapture(self.config)
            self._game_bbox = self._target.get_target_bbox()
        return self._game_bbox

    def update(self, mode, state, port, capture_ready=True, select_data=None, daily_stats=None,
               rival_images=None):
        if self._closed:
            return
        item = visible_overlay(self.config, mode, state, capture_ready)
        select_data = select_data or {}
        selecting = self.config.enable_game_overlay and capture_ready and mode == detect_mode.select
        chart_rows = (select_difficulty_rows(select_data)
                      if selecting and self.config.overlay_chart_difficulty else [])
        play_stats = (select_play_stats(select_data)
                      if selecting and self.config.overlay_chart_play_stats else None)
        show_missing = (selecting and self.config.overlay_missing_chart
                        and select_data.get('missing_chart') is True)
        show_chart = bool(chart_rows or play_stats)
        daily_enabled = self.config.enable_game_overlay and self.config.overlay_daily_stats
        daily_period = getattr(self.config, 'overlay_daily_stats_period', 'always')
        period_matches = daily_stats_period_matches(daily_period, mode)
        show_daily = daily_enabled and period_matches
        show_rivals = (
            self.config.enable_game_overlay and capture_ready and mode == detect_mode.result
            and self.config.overlay_rival_images and bool(rival_images)
        )
        target_checked = bool(item or show_missing or show_chart or show_daily or show_rivals)
        bbox = self._target_bbox() if target_checked else None
        valid_bbox = bool(bbox and bbox[2] > bbox[0] and bbox[3] > bbox[1])
        if not valid_bbox:
            item = None
            show_missing = show_chart = show_daily = show_rivals = False
        show_clock = show_daily and getattr(self.config, 'overlay_daily_stats_clock', False)
        daily_visibility_state = (
            show_daily, daily_enabled, daily_period, mode, period_matches,
            valid_bbox if target_checked else None,
        )
        if daily_visibility_state != self._daily_visibility_state:
            logger.info(
                'Daily stats overlay %s (enabled=%s, period=%s, mode=%s, target=%s)',
                'shown' if show_daily else 'hidden', daily_enabled, daily_period,
                mode.name, valid_bbox if target_checked else 'not checked',
            )
            self._daily_visibility_state = daily_visibility_state
        if self.random_window is not None and item != 'random_lane':
            self.random_window.hide()
        if self.log_window is not None and item not in ('song_history', 'today_results'):
            self.log_window.hide()
        for window, visible in (
            (self.missing_chart_window, show_missing),
            (self.difficulty_window, show_chart),
            (self.daily_stats_window, show_daily),
            (self.rival_image_window, show_rivals),
        ):
            if window is not None and not visible:
                window.hide()
        if item == 'random_lane':
            if self.random_window is None:
                self.random_window = RandomLaneOverlay()
            self.random_window.set_layout(state['layout'])
            x, y, scale = RANDOM_PROFILES[state['side']]
            self.random_window.present(scaled_rect((x, y, 470 * scale, 96 * scale), bbox))
        elif item in ('song_history', 'today_results') and not self._log_failed:
            try:
                if self.log_window is None:
                    self.log_window = HtmlLogOverlay(self.template_dir)
                size = getattr(self.config, 'overlay_' + item + '_size')
                text_scale, max_rows = log_display_options(item, size)
                self.log_window.set_source(
                    item, port, show_lane_numbers=self.config.overlay_show_lane_numbers,
                    max_rows=max_rows, text_scale=text_scale,
                )
                log_rect = LOG_RECTS[item]
                if item == 'song_history' and show_rivals:
                    left, top, width, height = log_rect
                    # 2Pではライバル欄のすぐ右に履歴がある。右端を保って少し詰める。
                    rival_x = rival_images[0].x
                    if rival_x < left:
                        inset = max(0, rival_x + ICON_SIZE[0] + 4 - left)
                        log_rect = left + inset, top, width - inset, height
                self.log_window.present(scaled_rect(log_rect, bbox))
            except Exception:
                self._log_failed = True
                logger.exception('Failed to initialize game log overlay')
                if self.error_callback:
                    self.error_callback()
        if show_rivals:
            if self.rival_image_window is None:
                self.rival_image_window = RivalImageOverlay()
            self.rival_image_window.show_images(rival_images, bbox)
        if show_missing:
            if self.missing_chart_window is None:
                self.missing_chart_window = MissingChartOverlay()
            self.missing_chart_window.present(scaled_rect(MISSING_CHART_RECT, bbox))
        if show_chart:
            if self.difficulty_window is None:
                self.difficulty_window = SelectionDifficultyOverlay()
            self.difficulty_window.set_data(chart_rows, play_stats)
            self.difficulty_window.present(scaled_rect(SELECT_DIFFICULTY_RECT, bbox))
        if show_daily:
            if self.daily_stats_window is None:
                self.daily_stats_window = DailyStatsOverlay()
            self.daily_stats_window.set_data(daily_stats, show_clock=show_clock)
            self.daily_stats_window.present(scaled_rect(
                daily_stats_rect(self.config.overlay_daily_stats_position, show_clock), bbox
            ))

    def close(self):
        self._closed = True
        for window in (self.random_window, self.log_window, self.missing_chart_window,
                       self.difficulty_window, self.daily_stats_window, self.rival_image_window):
            if window is not None:
                window.close()
                window.deleteLater()
        self.random_window = self.log_window = self.missing_chart_window = None
        self.difficulty_window = self.daily_stats_window = None
        self.rival_image_window = None
        self._target = None
        self._log_failed = False
        self._game_bbox = None
        self._next_target_check = 0
        self._daily_visibility_state = None
