"""スマホ閲覧用のURLを組み立てる。"""

from collections.abc import Callable, Sequence
from time import monotonic

from stream_helper_core.network_info import (
    IPv4Discovery,
    NetworkInterface,
    get_local_ipv4_addresses,
    get_local_ipv4_interfaces,
)

DEFAULT_MOBILE_SCORE_PORT = 8787


__all__ = [
    "NetworkInterface", "get_local_ipv4_addresses", "get_local_ipv4_interfaces",
    "get_mobile_score_url", "get_mobile_score_urls",
]


def normalize_mobile_score_port(value: object) -> int:
    """Use the same configured port for the HTTP listener and displayed URL."""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_MOBILE_SCORE_PORT


def get_mobile_score_url(port: int, interface_name: str = "") -> str | None:
    return _mobile_score_url(get_local_ipv4_interfaces(), port, interface_name)


def _mobile_score_url(
    interfaces: Sequence[NetworkInterface], port: int, interface_name: str,
) -> str | None:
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


class MobileScoreDiscovery:
    """Keep the mobile URL policy in the app, and poll from the GUI thread."""

    def __init__(
        self, *,
        clock: Callable[[], float] = monotonic,
        enumerate_interfaces: Callable[[], list[NetworkInterface]] = get_local_ipv4_interfaces,
    ):
        self._discovery = IPv4Discovery(clock=clock, enumerate_interfaces=enumerate_interfaces)
        self._settings: tuple[int, str] | None = None
        self._interfaces: tuple[NetworkInterface, ...] = ()
        self._url: str | None = None

    def poll(self, enabled: bool, port: int | str | None, interface_name: str) -> str | None:
        previous_settings = self._settings
        if not enabled and previous_settings is None:
            return None
        settings = (normalize_mobile_score_port(port), interface_name) if enabled else None
        changed = settings != previous_settings
        refresh = enabled and previous_settings is not None and changed
        interfaces = self._discovery.poll(enabled, refresh=refresh)
        # sh_core retains the same immutable tuple while its contents are unchanged.
        if changed or interfaces is not self._interfaces:
            self._settings, self._interfaces = settings, interfaces
            self._url = _mobile_score_url(interfaces, *settings) if settings else None
        return self._url

    def close(self) -> None:
        self._discovery.close()
        self._settings, self._interfaces, self._url = None, (), None
