"""スマホ閲覧用のURLを組み立てる。"""

from collections.abc import Callable, Sequence
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic

from stream_helper_core.network_info import (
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


def _collect_interfaces(
    enumerate_interfaces: Callable[[], list[NetworkInterface]],
    output: SimpleQueue[tuple[NetworkInterface, ...]],
) -> None:
    # Keep the worker independent of the GUI and of the discovery object's lifetime.
    try:
        interfaces = tuple(enumerate_interfaces())
    except Exception:
        interfaces = ()
    output.put(interfaces)


class MobileScoreDiscovery:
    """Single-flight IPv4 discovery; poll and close on the GUI thread."""

    def __init__(
        self, *,
        clock: Callable[[], float] = monotonic,
        enumerate_interfaces: Callable[[], list[NetworkInterface]] = get_local_ipv4_interfaces,
    ):
        self._clock = clock
        self._enumerate = enumerate_interfaces
        self._settings = None
        self._generation = 0
        self._interfaces = ()
        self._next_refresh = 0.0
        self._job = None
        self._closed = False

    def poll(self, enabled: bool, port: int | str | None, interface_name: str) -> str | None:
        if self._closed:
            return None

        settings = (normalize_mobile_score_port(port), interface_name) if enabled else None
        if settings != self._settings:
            self._settings = settings
            self._generation += 1
            self._interfaces = ()
            self._next_refresh = 0.0

        if self._job is not None:
            generation, worker, output = self._job
            if not worker.is_alive():
                self._job = None
                if enabled and generation == self._generation:
                    try:
                        self._interfaces = output.get_nowait()
                    except Empty:
                        self._interfaces = ()

        if settings is None:
            return None

        now = self._clock()
        if self._job is None and now >= self._next_refresh:
            self._next_refresh = now + 5.0
            output = SimpleQueue()
            worker = Thread(
                target=_collect_interfaces, args=(self._enumerate, output),
                name="mobile-ipv4-discovery", daemon=True,
            )
            try:
                worker.start()
            except RuntimeError:
                # An unavailable worker retries at the same rate as an empty lookup.
                self._interfaces = ()
            else:
                self._job = (self._generation, worker, output)

        return _mobile_score_url(self._interfaces, *settings)

    def close(self) -> None:
        # An OS lookup already in progress may finish, but has no UI callback
        # and cannot hold up app exit or start another lookup.
        self._closed = True
        self._interfaces = ()
        self._job = None
