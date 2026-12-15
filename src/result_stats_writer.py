from PIL import Image, ImageDraw, ImageFont
import os
from src.classes import *
from src.funcs import *

# 難易度ごとの色マッピング: (fill, glow_color)
_DIFFICULTY_COLORS = {
    difficulty.another:     ((250, 100, 100), (150, 0, 0)),
    difficulty.leggendaria: ((250, 100, 250), (80, 0, 80)),
    difficulty.hyper:       ((250, 250, 100), (80, 80, 0)),
    difficulty.normal:      ((100, 100, 250), (0, 0, 80)),
    difficulty.beginner:    ((100, 250, 100), (0, 80, 0)),
}

# クリアランプごとの表示: (display_text, fill, glow_color)
_LAMP_DISPLAY = {
    clear_lamp.assist: ('A-CLEAR',   (255, 155, 250), (80, 0, 80)),
    clear_lamp.easy:   ('E-CLEAR',   (100, 255, 100), (80, 150, 80)),
    clear_lamp.clear:  (None,        (100, 190, 255), (80, 100, 150)),  # None = lamp.name.upper()を使用
    clear_lamp.hard:   ('H-CLEAR',   (255, 50, 100),  (150, 30, 50)),
    clear_lamp.exh:    ('EXH-CLEAR', (255, 255, 100), (150, 150, 50)),
    clear_lamp.fc:     ('F-COMBO',   (255, 170, 250), (200, 50, 150)),
}

_ARENA_RANK_COLORS = {
    'A1': (255, 213, 79),
    'A2': (100, 216, 255),
    'A3': (105, 240, 174),
    'A4': (255, 183, 77),
    'A5': (255, 138, 128),
}

class ResultStatsWriter:
    """リザルト画像に統計情報を埋め込むためのクラス"""
    
    def __init__(self, font_dir="fonts"):
        """
        Args:
            font_dir: フォントファイルを保存するディレクトリ（未使用）
        """
        # フォント読み込み
        self.title_font = self._load_font(size=55, bold=True)
        self.main_font = self._load_font(size=34, bold=True)
        self.sub_font = self._load_font(size=28)
        self.label_font = self._load_font(size=21, bold=True)
        self.small_font = self._load_font(size=22)
        self.graph_font = self._load_font(size=15, bold=True)
        self.graph_small_font = self._load_font(size=13)
    
    def _load_font(self, size=28, bold=False):
        """システムフォントを読み込む"""
        # Windowsフォント
        windows_fonts = [
            "C:/Windows/Fonts/meiryob.ttc" if bold else "C:/Windows/Fonts/meiryo.ttc",  # メイリオ
            "C:/Windows/Fonts/YuGothB.ttc" if bold else "C:/Windows/Fonts/YuGothM.ttc",  # 游ゴシック
            "C:/Windows/Fonts/msgothic.ttc",  # MSゴシック
        ]
        
        for font_path in windows_fonts:
            if os.path.exists(font_path):
                try:
                    return ImageFont.truetype(font_path, size)
                except:
                    pass
        
        return ImageFont.load_default()
    
    def write_statistics(
        self,
        img,
        title,
        level,
        play_style:play_style,
        difficulty:difficulty,
        ex_score,
        bp,
        max_notes,
        lamp:clear_lamp,
        bpi=None,
        bpi_label='BPI',
        bpi_arena_average_text=None,
        bpi_arena_averages=None,
        sp12_clear:clear_lamp=None,
        sp12_hard:clear_lamp=None,
        songinfo=None,
        enable_katate_difficulty_display=False,
        enable_sp11_difficulty_display=False,
        lane_layout=None,
        average_release=None,
        position=(600, 405),  # (x, y) 座標で指定
        box_width=790,     # ボックス幅（Noneで画像幅）
        box_height=430,
        box_alpha=230       # 背景の透明度 (0-255)
    ):
        """
        リザルト画像に統計情報を書き込む。
        
        Args:
            position: 描画位置 (x, y) のタプル。"top"/"bottom"も可
            box_width: ボックス幅（Noneで画像幅いっぱい）
            box_alpha: 背景の透明度 (0=完全透明, 255=不透明)
        """
        # 画像を開く
        max_score = max_notes * 2
        lane_layout_text = str(lane_layout).strip() if lane_layout else ""
        release_graph_data = self._release_graph_data(average_release)
        arena_text = self._format_arena_average_text(
            bpi_arena_averages, bpi_arena_average_text
        )
        ereter_items = self._format_ereter_items(play_style, songinfo, lamp)
        
        # RGBA変換（透明度サポート）
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
        
        # 半透明レイヤーを作成
        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        
        # 位置を解決（文字列または座標）
        if position == "top":
            x, y = 40, 10
        elif position == "bottom":
            x, y = 40, img.height - 220
        else:
            x, y = position
        
        # ボックス幅のデフォルト値
        if box_width is None:
            box_width = img.width - x * 2
        
        padding_x = 28
        content_x = x
        content_w = box_width - padding_x * 2
        panel_left = x - padding_x
        panel_top = y - 12
        panel_right = panel_left + box_width
        panel_bottom = y + box_height + (50 if lane_layout_text else 0)
        if release_graph_data:
            # 下部の曲名・譜面情報に被らない範囲まで統計パネルを広げる。
            panel_bottom = max(panel_bottom, img.height - 125)

        # 背景ボックスを描画（半透明、透明度を指定可能）
        self._draw_rounded_rectangle(
            draw, 
            (panel_left, panel_top, panel_right, panel_bottom),
            radius=8,
            fill=(0, 0, 0, box_alpha)
        )

        # ゲーム画面側の直線的なUIに寄せた細いアクセント。
        draw.rectangle((panel_left + 8, panel_top + 8, panel_right - 8, panel_top + 11), fill=(60, 220, 255, 180))
        draw.rectangle((panel_left + 8, panel_bottom - 11, panel_right - 8, panel_bottom - 8), fill=(255, 235, 80, 150))

        y += 18
        title_text = self._truncate_text(draw, title, self.title_font, content_w)
        self._draw_text_with_glow(draw, (content_x, y), title_text, self.title_font,
                                  fill=(255, 255, 255), glow_color=(30, 30, 30))
        y += 76

        chart_text = get_chart_name(play_style, difficulty)
        level_text = self._format_level_text(level, play_style, songinfo, enable_katate_difficulty_display)
        diff_fill, diff_glow = _DIFFICULTY_COLORS.get(difficulty, ((255, 255, 255), (50, 50, 50)))
        self._draw_text_with_glow(draw, (content_x, y), chart_text, self.sub_font,
                                  fill=diff_fill, glow_color=diff_glow)
        self._draw_text_with_glow(draw, (content_x + 92, y), level_text, self.sub_font,
                                  fill=(120, 245, 255), glow_color=(0, 100, 120))

        extra_level_text = self._format_extra_level_text(
            play_style, songinfo, sp12_clear, sp12_hard,
            enable_sp11_difficulty_display,
        )
        if extra_level_text:
            extra_parts = self._format_sp_extra_parts(
                play_style, songinfo, sp12_clear, sp12_hard,
                enable_sp11_difficulty_display,
            )
            if extra_parts:
                extra_x = content_x + 215
                for text, fill in extra_parts:
                    self._draw_text_with_glow(
                        draw, (extra_x, y + 4), text, self.small_font,
                        fill=fill, glow_color=(35, 35, 45),
                    )
                    extra_x += draw.textlength(text, font=self.small_font)
            else:
                extra = self._truncate_text(draw, extra_level_text, self.small_font, content_w - 215)
                self._draw_text_with_glow(draw, (content_x + 215, y + 4), extra, self.small_font,
                                          fill=(235, 245, 255), glow_color=(35, 35, 45))
        y += 45

        if lamp in _LAMP_DISPLAY:
            lamp_text, lamp_fill, lamp_glow = _LAMP_DISPLAY[lamp]
            if lamp_text is None:
                lamp_text = lamp.name.upper()
            lamp_text = self._truncate_text(draw, lamp_text, self.main_font, content_w)
            self._draw_text_with_glow(draw, (content_x, y), lamp_text, self.main_font,
                                      fill=lamp_fill, glow_color=lamp_glow)
        y += 58

        rate = ex_score / max_score*100
        col_gap = 28
        col_w = (content_w - col_gap) // 2
        row_h = 50
        self._draw_metric(draw, content_x, y, col_w, "SCORE", f"{ex_score} / {max_score}", (115, 255, 135))
        self._draw_metric(draw, content_x + col_w + col_gap, y, col_w, "BP", f"{bp} / {max_notes}", (115, 255, 135))
        y += row_h

        bpi_text = f"{bpi:.2f}" if bpi is not None else "--"
        self._draw_metric(draw, content_x, y, col_w, "RATE", f"{rate:.2f}%", (255, 245, 90))
        self._draw_metric(draw, content_x + col_w + col_gap, y, col_w, bpi_label, bpi_text, (255, 245, 90))
        y += row_h + 3

        if arena_text:
            self._draw_arena_average(draw, content_x, y, content_w, bpi_arena_averages, arena_text, ex_score)
            y += 58

        if ereter_items:
            self._draw_ereter_items(draw, content_x, y, content_w, ereter_items)
            y += 55

        if lane_layout_text:
            self._draw_lane_layout(draw, content_x, y, content_w, lane_layout_text)
            y += row_h

        if release_graph_data:
            graph_y = y + 4
            graph_height = min(190, panel_bottom - 18 - graph_y)
            if graph_height >= 110:
                self._draw_release_graph(
                    draw,
                    content_x,
                    graph_y,
                    content_w,
                    graph_height,
                    release_graph_data,
                )
        
        # オーバーレイを合成
        img = Image.alpha_composite(img, overlay)
        
        # RGB変換して保存
        if img.mode == 'RGBA':
            img = img.convert('RGB')
        
        return img

    def _format_level_text(self, level, play_style_value, songinfo, enable_katate):
        level_text = f"☆{level}"
        if not (enable_katate and play_style_value == play_style.sp and songinfo):
            return level_text
        try:
            lv = int(getattr(songinfo, "level", level) or level)
        except (TypeError, ValueError):
            lv = None
        band = None
        if lv == 12:
            band = getattr(songinfo, "katate_12", None)
        elif lv == 11:
            band = getattr(songinfo, "katate_11", None)
        mark = self._katate_mark(band)
        return f"☆{level}-{mark}" if mark else level_text

    def _katate_mark(self, band):
        marks = ["", "①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩"]
        try:
            value = int(band)
        except (TypeError, ValueError):
            return ""
        return marks[value] if 1 <= value < len(marks) else ""

    def _format_extra_level_text(
            self, play_style_value, songinfo, sp12_clear, sp12_hard,
            enable_sp11=False):
        if play_style_value == play_style.dp and songinfo:
            dp_unofficial = getattr(songinfo, "dp_unofficial", None)
            if dp_unofficial:
                return f"({dp_unofficial})"
        if sp12_clear or sp12_hard:
            return f"({sp12_clear or '?'}/{sp12_hard or '?'})"
        if enable_sp11 and songinfo:
            sp11_clear = getattr(songinfo, "sp11_clear", None)
            sp11_hard = getattr(songinfo, "sp11_hard", None)
            if sp11_clear or sp11_hard:
                return f"({sp11_clear or '?'}/{sp11_hard or '?'})"
        return ""

    def _format_sp_extra_parts(
            self, play_style_value, songinfo, sp12_clear, sp12_hard,
            enable_sp11=False):
        """Return normal/hard fragments in the same colors as history_cursong."""
        if play_style_value != play_style.sp:
            return []
        if sp12_clear or sp12_hard:
            clear, hard = sp12_clear, sp12_hard
            clear_fill, hard_fill = (158, 231, 255), (255, 134, 180)
        elif enable_sp11 and songinfo:
            clear = getattr(songinfo, "sp11_clear", None)
            hard = getattr(songinfo, "sp11_hard", None)
            clear_fill, hard_fill = (182, 255, 112), (255, 176, 96)
        else:
            return []
        if not (clear or hard):
            return []
        return [
            (f"({clear or '?'}", clear_fill),
            ("/", (235, 245, 255)),
            (f"{hard or '?'})", hard_fill),
        ]

    def _format_arena_average_text(self, averages, fallback_text):
        if averages:
            return "   ".join(f"{rank} {score}" for rank, score in self._arena_averages_for_display(averages))
        if fallback_text:
            return fallback_text.replace(" avg ", " ")
        return ""

    def _arena_averages_for_display(self, averages):
        ranks = ['A5', 'A4', 'A3', 'A2', 'A1']
        score_by_rank = {str(avg.rank): str(avg.avg_ex_score) for avg in averages}
        return [(rank, score_by_rank.get(rank, "--")) for rank in ranks]

    def _format_ereter_items(self, play_style_value, songinfo, lamp):
        if play_style_value != play_style.dp or not songinfo:
            return []
        items = [
            ("EC", getattr(songinfo, "dp_ereter_easy", None), clear_lamp.easy),
            ("HC", getattr(songinfo, "dp_ereter_hard", None), clear_lamp.hard),
            ("EXH", getattr(songinfo, "dp_ereter_exh", None), clear_lamp.exh),
        ]
        return [(label, str(value), lamp.value >= target.value) for label, value, target in items if value]

    def _release_graph_data(self, release):
        """保存済みリリース情報を描画用データへ変換する。"""
        histogram = getattr(release, "histogram", None)
        if not isinstance(histogram, list) or not histogram:
            return None
        values = [
            float(value) if isinstance(value, (int, float)) else None
            for value in histogram
        ]
        valid_values = [value for value in values if value is not None]
        if not valid_values:
            return None

        key_cumulative = getattr(release, "key_counts_cumulative", None)
        other_cumulative = getattr(release, "other_counts_cumulative", None)
        key_counts = None
        other_counts = None
        expected_count = len(values) + 1
        if (
            isinstance(key_cumulative, list)
            and isinstance(other_cumulative, list)
            and len(key_cumulative) == expected_count
            and len(other_cumulative) == expected_count
        ):
            try:
                key_counts = [
                    max(0, int(key_cumulative[index + 1]) - int(key_cumulative[index]))
                    for index in range(len(values))
                ]
                other_counts = [
                    max(0, int(other_cumulative[index + 1]) - int(other_cumulative[index]))
                    for index in range(len(values))
                ]
            except (TypeError, ValueError):
                key_counts = None
                other_counts = None

        return {
            "values": values,
            "average": getattr(
                release,
                "total",
                sum(valid_values) / len(valid_values),
            ),
            "key_counts": key_counts,
            "other_counts": other_counts,
        }

    @staticmethod
    def _release_axis_range_and_ticks(values, average):
        """余白付きY軸範囲と、10の倍数だけのラベル位置を返す。"""
        all_values = [*values, average]
        value_min = min(all_values)
        value_max = max(all_values)
        spread = value_max - value_min
        padding = max(3.0, spread * 0.12)
        axis_min = value_min - padding
        axis_max = value_max + padding
        if axis_max - axis_min < 12:
            center = (axis_min + axis_max) / 2
            axis_min = center - 6
            axis_max = center + 6
        first_tick = int((axis_min + 9.999999) // 10) * 10
        last_tick = int(axis_max // 10) * 10
        ticks = list(range(first_tick, last_tick + 1, 10))
        return axis_min, axis_max, ticks

    def _draw_release_graph(self, draw, x, y, width, height, data):
        """リリース推移と区間打鍵数を黒基調の複合グラフとして描く。"""
        background = (5, 10, 17, 235)
        border = (65, 95, 115, 230)
        grid = (65, 85, 100, 150)
        release_color = (65, 225, 255, 255)
        average_color = (255, 220, 75, 255)
        key_color = (55, 145, 255, 230)
        scratch_color = (255, 105, 75, 230)

        draw.rounded_rectangle(
            (x, y, x + width, y + height),
            radius=7,
            fill=background,
            outline=border,
            width=1,
        )

        header_y = y + 7
        draw.text((x + 10, header_y), "RELEASE", font=self.graph_font, fill=(190, 215, 230))
        legend_x = x + width - 306
        self._draw_legend_line(draw, legend_x, header_y + 8, release_color, dotted=False)
        draw.text((legend_x + 28, header_y), "RELEASE", font=self.graph_small_font, fill=(190, 215, 230))
        legend_x += 96
        self._draw_legend_line(draw, legend_x, header_y + 8, average_color, dotted=True)
        draw.text((legend_x + 28, header_y), "AVG", font=self.graph_small_font, fill=(190, 215, 230))
        legend_x += 67
        draw.rectangle((legend_x, header_y + 3, legend_x + 10, header_y + 13), fill=key_color)
        draw.text((legend_x + 15, header_y), "KEY", font=self.graph_small_font, fill=(190, 215, 230))
        legend_x += 58
        draw.rectangle((legend_x, header_y + 3, legend_x + 10, header_y + 13), fill=scratch_color)
        draw.text((legend_x + 15, header_y), "SCR", font=self.graph_small_font, fill=(190, 215, 230))

        values = data["values"]
        valid_values = [value for value in values if value is not None]
        average = data["average"]
        axis_min, axis_max, ticks = self._release_axis_range_and_ticks(valid_values, average)

        plot_left = x + 38
        plot_right = x + width - 10
        plot_width = plot_right - plot_left
        plot_top = y + 31
        bar_bottom = y + height - 8
        bar_height = max(24, min(42, int(height * 0.24)))
        bar_top = bar_bottom - bar_height
        line_bottom = bar_top - 7
        line_height = max(35, line_bottom - plot_top)

        def value_y(value):
            return plot_top + (axis_max - value) / (axis_max - axis_min) * line_height

        for tick in ticks:
            tick_y = value_y(tick)
            draw.line((plot_left, tick_y, plot_right, tick_y), fill=grid, width=1)
            label = str(tick)
            bbox = draw.textbbox((0, 0), label, font=self.graph_small_font)
            draw.text(
                (plot_left - 7 - (bbox[2] - bbox[0]), tick_y - 7),
                label,
                font=self.graph_small_font,
                fill=(145, 170, 185),
            )

        average_y = value_y(average)
        dash_x = plot_left
        while dash_x < plot_right:
            draw.line(
                (dash_x, average_y, min(dash_x + 7, plot_right), average_y),
                fill=average_color,
                width=2,
            )
            dash_x += 12

        bucket_width = plot_width / len(values)
        line_segments = []
        current_segment = []
        for index, value in enumerate(values):
            if value is None:
                if current_segment:
                    line_segments.append(current_segment)
                    current_segment = []
                continue
            point_x = plot_left + (index + 0.5) * bucket_width
            current_segment.append((point_x, value_y(value)))
        if current_segment:
            line_segments.append(current_segment)

        for segment in line_segments:
            if len(segment) > 1:
                draw.line(segment, fill=release_color, width=3, joint="curve")
            for point_x, point_y in segment:
                draw.ellipse(
                    (point_x - 2.5, point_y - 2.5, point_x + 2.5, point_y + 2.5),
                    fill=release_color,
                )

        key_counts = data["key_counts"]
        other_counts = data["other_counts"]
        if key_counts is not None and other_counts is not None:
            max_count = max(
                1,
                max(key + other for key, other in zip(key_counts, other_counts)),
            )
            bar_w = max(2, int(bucket_width * 0.58))
            for index, (key_count, other_count) in enumerate(zip(key_counts, other_counts)):
                center_x = plot_left + (index + 0.5) * bucket_width
                key_h = bar_height * key_count / max_count
                other_h = bar_height * other_count / max_count
                if key_h > 0:
                    draw.rectangle(
                        (center_x - bar_w / 2, bar_bottom - key_h, center_x + bar_w / 2, bar_bottom),
                        fill=key_color,
                    )
                if other_h > 0:
                    draw.rectangle(
                        (
                            center_x - bar_w / 2,
                            bar_bottom - key_h - other_h,
                            center_x + bar_w / 2,
                            bar_bottom - key_h,
                        ),
                        fill=scratch_color,
                    )
        draw.line((plot_left, bar_bottom, plot_right, bar_bottom), fill=border, width=1)

    @staticmethod
    def _draw_legend_line(draw, x, y, fill, dotted=False):
        if not dotted:
            draw.line((x, y, x + 21, y), fill=fill, width=2)
            return
        for offset in (0, 8, 16):
            draw.line((x + offset, y, x + offset + 4, y), fill=fill, width=2)

    def _draw_metric(self, draw, x, y, width, label, value, value_fill, compact=False):
        label_bbox = draw.textbbox((0, 0), label, font=self.label_font)
        measured_label_w = label_bbox[2] - label_bbox[0]
        label_w = max(122 if compact else 92, measured_label_w + 18)
        draw.text((x, y + 6), label, font=self.label_font, fill=(170, 190, 205))
        value_x = x + label_w
        value_text = self._truncate_text(draw, value, self.main_font if not compact else self.sub_font, width - label_w)
        self._draw_text_with_glow(draw, (value_x, y), value_text, self.main_font if not compact else self.sub_font,
                                  fill=value_fill, glow_color=(25, 45, 25))

    def _draw_lane_layout(self, draw, x, y, width, layout):
        """HTMLのレーン表示と同じ配色で配置を描画する。"""
        label = "LANE"
        label_bbox = draw.textbbox((0, 0), label, font=self.label_font)
        measured_label_w = label_bbox[2] - label_bbox[0]
        label_w = max(92, measured_label_w + 18)
        draw.text((x, y + 6), label, font=self.label_font, fill=(170, 190, 205))

        cursor_x = x + label_w
        max_x = x + width
        key_w = 34
        key_h = 40
        key_gap = 2
        group_gap = 12

        for character in layout:
            if character == "/":
                slash_bbox = draw.textbbox((0, 0), character, font=self.sub_font)
                slash_w = slash_bbox[2] - slash_bbox[0]
                if cursor_x + slash_w + group_gap > max_x:
                    break
                self._draw_text_with_glow(
                    draw,
                    (cursor_x + group_gap // 2, y + 3),
                    character,
                    self.sub_font,
                    fill=(210, 220, 230),
                    glow_color=(20, 20, 20),
                )
                cursor_x += slash_w + group_gap
                continue

            if character not in "1234567" or cursor_x + key_w > max_x:
                break
            if character == "1":
                background = (255, 255, 255)
                foreground = (208, 0, 0)
            elif int(character) % 2 == 0:
                background = (0, 102, 204)
                foreground = (255, 255, 0)
            else:
                background = (255, 255, 255)
                foreground = (0, 0, 0)

            draw.rectangle(
                (cursor_x, y, cursor_x + key_w, y + key_h),
                fill=background,
                outline=(0, 0, 0),
                width=2,
            )
            number_bbox = draw.textbbox((0, 0), character, font=self.main_font)
            number_w = number_bbox[2] - number_bbox[0]
            number_h = number_bbox[3] - number_bbox[1]
            number_x = cursor_x + (key_w - number_w) / 2 - number_bbox[0]
            number_y = y + (key_h - number_h) / 2 - number_bbox[1]
            draw.text((number_x, number_y), character, font=self.main_font, fill=foreground)
            cursor_x += key_w + key_gap

    def _draw_arena_average(self, draw, x, y, width, averages, fallback_text, ex_score):
        value_x = x
        max_x = x + width
        if not averages:
            value_text = self._truncate_text(draw, fallback_text, self.sub_font, max_x - value_x)
            self._draw_text_with_glow(draw, (value_x, y), value_text, self.sub_font,
                                      fill=(255, 245, 90), glow_color=(25, 45, 25))
            return

        cursor_x = value_x
        display_averages = self._arena_averages_for_display(averages)
        gap = self._arena_average_gap(draw, display_averages, self.sub_font, width)
        for index, (rank, score) in enumerate(display_averages):
            if index:
                cursor_x += gap
            rank_fill = _ARENA_RANK_COLORS.get(rank, (255, 245, 90))
            rank_bbox = draw.textbbox((0, 0), rank, font=self.sub_font)
            score_bbox = draw.textbbox((0, 0), f" {score}", font=self.sub_font)
            self._draw_text_with_glow(draw, (cursor_x, y), rank, self.sub_font,
                                      fill=rank_fill, glow_color=(35, 35, 45))
            cursor_x += rank_bbox[2] - rank_bbox[0]
            self._draw_text_with_glow(draw, (cursor_x, y), f" {score}", self.sub_font,
                                      fill=(255, 245, 90), glow_color=(25, 45, 25))
            cursor_x += score_bbox[2] - score_bbox[0]
            diff_text, diff_fill = self._arena_average_diff(score, ex_score)
            diff_bbox = draw.textbbox((0, 0), diff_text, font=self.small_font)
            diff_w = diff_bbox[2] - diff_bbox[0]
            diff_x = cursor_x - diff_w
            self._draw_text_with_glow(draw, (diff_x, y + 28), diff_text, self.small_font,
                                      fill=diff_fill, glow_color=(35, 35, 45))

    def _arena_average_diff(self, average_score, ex_score):
        try:
            diff = int(ex_score) - int(average_score)
        except (TypeError, ValueError):
            return "--", (170, 190, 205)
        if diff > 0:
            return f"+{diff}", (115, 255, 155)
        if diff < 0:
            return str(diff), (255, 120, 120)
        return "±0", (255, 245, 90)

    def _arena_average_gap(self, draw, averages, font, width):
        if len(averages) <= 1:
            return 0
        total_item_w = 0
        for rank, score in averages:
            rank_bbox = draw.textbbox((0, 0), rank, font=font)
            score_bbox = draw.textbbox((0, 0), f" {score}", font=font)
            total_item_w += (rank_bbox[2] - rank_bbox[0]) + (score_bbox[2] - score_bbox[0])
        return max(8, min(20, (width - total_item_w) // (len(averages) - 1)))

    def _draw_ereter_items(self, draw, x, y, width, items):
        draw.text((x, y + 8), "ERETER", font=self.label_font, fill=(170, 190, 205))
        item_w = (width - 118) // max(1, len(items))
        item_x = x + 118
        for label, value, achieved in items:
            fill = (115, 255, 155) if achieved else (190, 200, 210)
            prefix = "✓ " if achieved else "- "
            text = self._truncate_text(draw, f"{prefix}{label} {value}", self.small_font, item_w - 4)
            self._draw_text_with_glow(draw, (item_x, y + 4), text, self.small_font,
                                      fill=fill, glow_color=(20, 45, 25) if achieved else (35, 35, 45))
            item_x += item_w

    def _truncate_title_with_difficulty(self, draw, title, difficulty_part, font, max_width):
        """
        曲名を省略するが、難易度部分は必ず表示する
        
        Args:
            draw: ImageDrawオブジェクト
            title: 曲名（難易度なし）
            difficulty_part: 難易度部分（例: " (SPA)"）
            font: フォント
            max_width: 最大幅
        
        Returns:
            str: 省略された曲名 + 難易度
        """
        # 難易度部分の幅を計算
        difficulty_bbox = draw.textbbox((0, 0), difficulty_part, font=font)
        difficulty_width = difficulty_bbox[2] - difficulty_bbox[0]
        
        # 曲名に使える幅
        available_width = max_width - difficulty_width
        
        # 曲名全体が収まるかチェック
        title_bbox = draw.textbbox((0, 0), title, font=font)
        title_width = title_bbox[2] - title_bbox[0]
        
        if title_width <= available_width:
            # 収まる場合はそのまま
            return title + difficulty_part
        
        # 収まらない場合、曲名を省略
        ellipsis = "..."
        ellipsis_bbox = draw.textbbox((0, 0), ellipsis, font=font)
        ellipsis_width = ellipsis_bbox[2] - ellipsis_bbox[0]
        
        # 曲名 + "..." の幅が収まるように調整
        available_for_title = available_width - ellipsis_width
        
        for i in range(len(title), 0, -1):
            truncated_title = title[:i]
            bbox = draw.textbbox((0, 0), truncated_title, font=font)
            truncated_width = bbox[2] - bbox[0]
            
            if truncated_width <= available_for_title:
                return truncated_title + ellipsis + difficulty_part
        
        return ellipsis + difficulty_part
    
    def _truncate_text(self, draw, text, font, max_width):
        """
        テキストが長すぎる場合、省略記号を付けて切り詰める
        
        Args:
            draw: ImageDrawオブジェクト
            text: 元のテキスト
            font: フォント
            max_width: 最大幅
        
        Returns:
            str: 切り詰められたテキスト
        """
        # テキストの幅を取得
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        
        if text_width <= max_width:
            return text
        
        # 省略記号を追加して切り詰め
        ellipsis = "..."
        ellipsis_bbox = draw.textbbox((0, 0), ellipsis, font=font)
        ellipsis_width = ellipsis_bbox[2] - ellipsis_bbox[0]
        
        # 1文字ずつ削りながら幅をチェック
        for i in range(len(text), 0, -1):
            truncated = text[:i] + ellipsis
            bbox = draw.textbbox((0, 0), truncated, font=font)
            truncated_width = bbox[2] - bbox[0]
            
            if truncated_width <= max_width:
                return truncated
        
        return ellipsis
    
    def _draw_rounded_rectangle(self, draw, coords, radius=10, fill=(0, 0, 0, 180)):
        """角丸矩形を描画"""
        x1, y1, x2, y2 = coords
        
        # 矩形本体
        draw.rectangle([x1 + radius, y1, x2 - radius, y2], fill=fill)
        draw.rectangle([x1, y1 + radius, x2, y2 - radius], fill=fill)
        
        # 四隅の円
        draw.ellipse([x1, y1, x1 + radius * 2, y1 + radius * 2], fill=fill)
        draw.ellipse([x2 - radius * 2, y1, x2, y1 + radius * 2], fill=fill)
        draw.ellipse([x1, y2 - radius * 2, x1 + radius * 2, y2], fill=fill)
        draw.ellipse([x2 - radius * 2, y2 - radius * 2, x2, y2], fill=fill)
    
    def _draw_text_with_glow(self, draw, position, text, font, fill=(255, 255, 255), glow_color=(0, 0, 0)):
        """光彩付きテキストを描画（多重影で光彩効果）"""
        x, y = position
        
        # 光彩効果（複数の影を重ねる）
        for offset in [(3, 3), (3, -3), (-3, 3), (-3, -3), (0, 3), (3, 0), (0, -3), (-3, 0)]:
            draw.text((x + offset[0], y + offset[1]), text, font=font, fill=glow_color)
        
        # 本体
        draw.text((x, y), text, font=font, fill=fill)


if __name__ == "__main__":
    writer = ResultStatsWriter()
    
    img = Image.open('test.png')

    img = writer.write_statistics(
        img,
        title="Colors",
        level=12,
        play_style=play_style.sp,
        difficulty=difficulty.another,
        ex_score=2128,
        bp=15,
        max_notes=1258,
        lamp=clear_lamp.fc,
        bpi=1.22,
        sp12_clear=unofficial_difficulty.jiriki_d,
        sp12_hard=unofficial_difficulty.jiriki_e
    )
    img = img.crop((560,0,1920,1080))
    img.save('test_result_custom.png')
