from unittest import TestCase
from unittest.mock import patch

from stream_helper_core import network_info as shared_network

from src import network_info as net


class MobileURLTests(TestCase):
    def test_public_enumerators_reexport_the_core_implementation(self):
        self.assertIs(net.NetworkInterface, shared_network.NetworkInterface)
        self.assertIs(net.get_local_ipv4_interfaces, shared_network.get_local_ipv4_interfaces)
        self.assertIs(net.get_local_ipv4_addresses, shared_network.get_local_ipv4_addresses)

    def test_auto_saved_missing_and_empty(self):
        with patch.object(net, "get_local_ipv4_interfaces", return_value=[
            net.NetworkInterface("A", "10.0.0.1"), net.NetworkInterface("B", "10.0.0.2"),
        ]) as interfaces:
            self.assertEqual(net.get_mobile_score_url(8787), "http://10.0.0.1:8787/")
            self.assertEqual(net.get_mobile_score_url(9999, "B"), "http://10.0.0.2:9999/")
            self.assertIsNone(net.get_mobile_score_url(8787, "missing"))
            interfaces.return_value = []
            self.assertIsNone(net.get_mobile_score_url(8787))

    def test_all_urls_preserve_order(self):
        with patch.object(net, "get_local_ipv4_addresses", return_value=["10.0.0.2", "10.0.0.1"]):
            self.assertEqual(net.get_mobile_score_urls(8787), [
                "http://10.0.0.2:8787/", "http://10.0.0.1:8787/",
            ])
