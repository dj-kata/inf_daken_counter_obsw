from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QUrlQuery
from PySide6.QtWidgets import QApplication, QMessageBox

from src.config import Config
from src.html_catalog import (
    HTML_VIEWS,
    HtmlCatalogWindow,
    HtmlDragLabel,
    build_obs_source_url,
    thumbnail_path,
)


class HtmlCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_recommended_views_are_first(self):
        self.assertEqual(
            [view.filename for view in HTML_VIEWS[:4]],
            [
                "whole_layout.html",
                "history_cursong.html",
                "today_receipt.html",
                "today_result.html",
            ],
        )

    def test_obs_urls_have_prefixed_names_and_recommended_sizes(self):
        for view in HTML_VIEWS:
            with self.subTest(view=view.filename):
                url = build_obs_source_url(view, 8768)
                query = QUrlQuery(url)

                self.assertEqual(url.scheme(), "http")
                self.assertEqual(url.host(), "127.0.0.1")
                self.assertEqual(url.port(), 8768)
                self.assertEqual(url.path(), f"/template/{view.filename}")
                self.assertEqual(query.queryItemValue("layer-name"), view.source_name)
                self.assertEqual(query.queryItemValue("layer-width"), str(view.width))
                self.assertEqual(query.queryItemValue("layer-height"), str(view.height))

    def test_all_source_names_are_unique_and_prefixed(self):
        names = [view.source_name for view in HTML_VIEWS]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(name.startswith("infdc_") for name in names))

    def test_random_lane_url_defaults_to_always_visible(self):
        view = next(view for view in HTML_VIEWS if view.filename == "random_lane.html")
        default_query = QUrlQuery(build_obs_source_url(view, 8768))
        play_only_query = QUrlQuery(
            build_obs_source_url(view, 8768, show_when_idle=False)
        )

        self.assertEqual((view.width, view.height), (500, 115))
        self.assertEqual(default_query.queryItemValue("layer-width"), "500")
        self.assertEqual(default_query.queryItemValue("layer-height"), "115")
        self.assertEqual(default_query.queryItemValue("show_when_idle"), "1")
        self.assertEqual(play_only_query.queryItemValue("show_when_idle"), "0")

    def test_whole_layout_url_defaults_to_no_oiv(self):
        view = next(view for view in HTML_VIEWS if view.filename == "whole_layout.html")
        default_query = QUrlQuery(build_obs_source_url(view, 8768))
        one_player_query = QUrlQuery(
            build_obs_source_url(view, 8768, oiv_layout="1p")
        )

        self.assertEqual(default_query.queryItemValue("oiv"), "none")
        self.assertEqual(one_player_query.queryItemValue("oiv"), "1p")
        self.assertEqual(default_query.queryItemValue("show_lane_numbers"), "0")

    def test_whole_layout_url_can_enable_lane_numbers(self):
        view = next(view for view in HTML_VIEWS if view.filename == "whole_layout.html")
        query = QUrlQuery(
            build_obs_source_url(view, 8768, show_lane_numbers=True)
        )

        self.assertEqual(query.queryItemValue("show_lane_numbers"), "1")

    def test_catalog_files_and_thumbnails_exist(self):
        template_dir = Path(__file__).resolve().parents[1] / "template"
        for view in HTML_VIEWS:
            with self.subTest(view=view.filename):
                self.assertTrue((template_dir / view.filename).is_file())
                preview_path = thumbnail_path(view, template_dir)
                if view.thumbnail_filename:
                    self.assertIsNotNone(preview_path)
                    self.assertTrue(preview_path.is_file())

        oiv_files = (
            "iidx_1p_color.html",
            "iidx_2p_color.html",
            "property.css",
            "statistics_panel.css",
            "statistics_panel.js",
            "iidx.css",
            "scratch.css",
            "iidx_color.css",
            "websocket.css",
            "DSEG14Classic-Bold.woff2",
            "iidx_1p_color_graph.png",
            "iidx_2p_color_graph.png",
        )
        for filename in oiv_files:
            self.assertTrue((template_dir / "oiv" / filename).is_file(), filename)

    def test_template_port_defaults_and_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            config = Config(str(config_path))
            self.assertEqual(config.obs_template_port, 8768)

            config.obs_template_port = 9876
            config.save_config()
            self.assertEqual(Config(str(config_path)).obs_template_port, 9876)

    def test_applying_port_enables_all_drag_urls(self):
        requested = []
        window = HtmlCatalogWindow(
            8768,
            server_running=False,
            port_change_callback=lambda port: requested.append(port) or True,
        )
        self.addCleanup(window.deleteLater)
        labels = window.findChildren(HtmlDragLabel)
        self.assertTrue(labels)
        self.assertTrue(all(not label.isEnabled() for label in labels))

        window.port_spin.setValue(9876)
        window.apply_port()

        self.assertEqual(requested, [9876])
        self.assertTrue(all(label.isEnabled() for label in labels))
        self.assertTrue(all(label.source_url.port() == 9876 for label in labels))

    def test_random_lane_card_switches_idle_display_query(self):
        window = HtmlCatalogWindow(8768)
        self.addCleanup(window.deleteLater)
        card = next(
            card for card in window.cards if card.view.filename == "random_lane.html"
        )

        self.assertTrue(card.always_radio.isChecked())
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("show_when_idle"),
            "1",
        )
        card.play_only_radio.setChecked(True)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("show_when_idle"),
            "0",
        )
        card.set_server(9876, True)
        updated_url = card.drag_label.source_url
        self.assertEqual(updated_url.port(), 9876)
        self.assertEqual(
            QUrlQuery(updated_url).queryItemValue("show_when_idle"),
            "0",
        )

    def test_whole_layout_card_switches_oiv_query(self):
        window = HtmlCatalogWindow(8768)
        self.addCleanup(window.deleteLater)
        card = next(
            card for card in window.cards if card.view.filename == "whole_layout.html"
        )

        self.assertTrue(card.oiv_none_radio.isChecked())
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("oiv"),
            "none",
        )
        card.oiv_1p_radio.setChecked(True)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("oiv"),
            "1p",
        )
        card.oiv_2p_radio.setChecked(True)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("oiv"),
            "2p",
        )
        card.set_server(9876, True)
        self.assertEqual(card.drag_label.source_url.port(), 9876)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("oiv"),
            "2p",
        )

    def test_whole_layout_card_switches_lane_number_query(self):
        window = HtmlCatalogWindow(8768)
        self.addCleanup(window.deleteLater)
        card = next(
            card for card in window.cards if card.view.filename == "whole_layout.html"
        )

        self.assertTrue(card.lane_option_radio.isChecked())
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("show_lane_numbers"),
            "0",
        )
        card.lane_numbers_radio.setChecked(True)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("show_lane_numbers"),
            "1",
        )
        card.set_server(9876, True)
        self.assertEqual(card.drag_label.source_url.port(), 9876)
        self.assertEqual(
            QUrlQuery(card.drag_label.source_url).queryItemValue("show_lane_numbers"),
            "1",
        )

    def test_catalog_radio_selection_has_distinct_checked_style(self):
        window = HtmlCatalogWindow(8768)
        self.addCleanup(window.deleteLater)
        card = next(
            card for card in window.cards if card.view.filename == "whole_layout.html"
        )

        style = card.styleSheet()
        self.assertIn("QRadioButton:checked", style)
        self.assertIn("background: #164a78", style)
        self.assertIn("border-color: #65b5ff", style)
        self.assertIn("QRadioButton::indicator:checked", style)

    def test_whole_layout_preview_follows_oiv_selection(self):
        window = HtmlCatalogWindow(8768)
        self.addCleanup(window.deleteLater)
        card = next(
            card for card in window.cards if card.view.filename == "whole_layout.html"
        )

        no_oiv = card.preview_pixmap.toImage()
        card.oiv_1p_radio.setChecked(True)
        one_player = card.preview_pixmap.toImage()
        card.oiv_2p_radio.setChecked(True)
        two_player = card.preview_pixmap.toImage()
        card.oiv_none_radio.setChecked(True)

        self.assertNotEqual(no_oiv, one_player)
        self.assertNotEqual(one_player, two_player)
        self.assertEqual(card.preview_pixmap.toImage(), no_oiv)
        self.assertEqual(
            card.drag_label.drag_pixmap.toImage(),
            card.preview_pixmap.toImage(),
        )

    def test_whole_layout_embeds_fixed_graph_oiv_views(self):
        template_dir = Path(__file__).resolve().parents[1] / "template"
        source = (template_dir / "whole_layout.html").read_text(encoding="utf-8")

        self.assertIn("parameters.get('oiv')", source)
        self.assertIn("parameters.has('show_lane_numbers')", source)
        self.assertIn("iidx_${mode}_color.html?stats-view=graph", source)
        self.assertIn("setupScaledIframe('oiv-iframe', 'oiv-area', 580, 370", source)
        self.assertIn(
            '<div class="lower-section">\n            <div class="bottom-section">',
            source,
        )
        self.assertIn(
            '<div class="oiv-slot">\n                <div class="oiv-area" id="oiv-area">',
            source,
        )
        oiv_slot_css = source[
            source.index(".oiv-slot {"):
            source.index(".oiv-area {")
        ]
        self.assertIn("padding: 0;", oiv_slot_css)
        oiv_area_css = source[
            source.index(".oiv-area {"):
            source.index(".oiv-area.active")
        ]
        self.assertNotIn("border:", oiv_area_css)
        self.assertNotIn("border-radius:", oiv_area_css)
        comment_section = source[
            source.index('<div class="comment-area">'):
            source.index('<!-- 下段 -->')
        ]
        self.assertNotIn('id="oiv-area"', comment_section)
        oiv_color_css = (template_dir / "oiv" / "iidx_color.css").read_text(
            encoding="utf-8"
        )
        self.assertIn("padding-top: 8px", oiv_color_css)

    def test_rejected_port_keeps_current_server(self):
        window = HtmlCatalogWindow(
            8768,
            server_running=True,
            port_change_callback=lambda port: False,
        )
        self.addCleanup(window.deleteLater)
        window.port_spin.setValue(9876)
        with patch.object(QMessageBox, "warning") as warning:
            window.apply_port()

        self.assertEqual(window.port_spin.value(), 8768)
        self.assertEqual(window.server_port, 8768)
        self.assertTrue(all(
            label.source_url.port() == 8768
            for label in window.findChildren(HtmlDragLabel)
        ))
        warning.assert_called_once()


if __name__ == "__main__":
    unittest.main()
