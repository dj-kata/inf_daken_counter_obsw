"""スマホ閲覧用のURLを組み立てる。"""

from stream_helper_core.network_info import (
    NetworkInterface,
    get_local_ipv4_addresses,
    get_local_ipv4_interfaces,
)

__all__ = [
    "NetworkInterface", "get_local_ipv4_addresses", "get_local_ipv4_interfaces",
    "get_mobile_score_url", "get_mobile_score_urls",
]


def get_mobile_score_url(port: int, interface_name: str = "") -> str | None:
    interfaces = get_local_ipv4_interfaces()
    if not interfaces:
        return None

    if interface_name:
        for interface in interfaces:
            if interface.name == interface_name:
                return f"http://{interface.address}:{int(port)}/"
        return None

    return f"http://{interfaces[0].address}:{int(port)}/"


def get_mobile_score_urls(port: int) -> list[str]:
    return [f"http://{address}:{int(port)}/" for address in get_local_ipv4_addresses()]
