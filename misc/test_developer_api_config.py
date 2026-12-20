import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.config import Config


class DeveloperApiConfigTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'config.json'

    def test_legacy_and_untyped_values_do_not_enable_listener(self):
        for prior in ({}, {'enable_developer_api': 'false', 'developer_api_port': 0},
                      {'enable_developer_api': 1, 'developer_api_port': True},
                      {'developer_api_port': 65536}, {'developer_api_port': '9000'}):
            with self.subTest(prior=prior):
                self.path.write_text(json.dumps(prior), encoding='utf-8')
                config = Config(str(self.path))
                self.assertIs(config.enable_developer_api, False)
                self.assertEqual(config.developer_api_port, 8769)

    def test_round_trip_preserves_other_ports(self):
        self.path.write_text('{}')
        config = Config(str(self.path))
        ports = (config.websocket_data_port, config.obs_template_port, config.mobile_score_server_port)
        config.enable_developer_api, config.developer_api_port = True, 43210
        config.save_config()
        loaded = Config(str(self.path))
        self.assertIs(loaded.enable_developer_api, True)
        self.assertEqual(loaded.developer_api_port, 43210)
        self.assertEqual((loaded.websocket_data_port, loaded.obs_template_port,
                          loaded.mobile_score_server_port), ports)
