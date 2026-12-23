"""Outbound-request safety for source collection.

Source addresses come from a curated register, but redirects come from the
pages themselves, so every connection is checked: web schemes on their default
ports only, no credentials in the address, and only globally routable
destinations. The check runs on the address actually connected to, not on an
earlier lookup, so a name that resolves differently a moment later (DNS
rebinding) cannot reach an internal service. Environment proxies are ignored
for the same reason.
"""

import http.client
import ipaddress
import socket
import threading
import time
import urllib.request
from collections.abc import Callable
from urllib.parse import urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443}


class UnsafeAddress(Exception):
    """Raised when a URL or the address behind it must not be contacted."""


def check_url(url: str) -> None:
    """Refuse anything but a plain http(s) address on its default port."""

    try:
        split = urlsplit(url)
        port = split.port
    except ValueError as error:
        raise UnsafeAddress(f"{url!r} is not a valid address") from error
    if split.scheme not in DEFAULT_PORTS:
        raise UnsafeAddress(f"{url!r} is not a web address")
    if not split.hostname:
        raise UnsafeAddress(f"{url!r} names no host")
    if split.username is not None or split.password is not None:
        raise UnsafeAddress("an address carrying credentials is not fetched")
    if port not in (None, DEFAULT_PORTS[split.scheme]):
        raise UnsafeAddress(f"port {port} is not a public web port")


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    ip = mapped or ip
    return ip.is_global and not ip.is_multicast


def public_connection(address, timeout=None, source_address=None):
    """``socket.create_connection`` that only ever connects to public addresses."""

    host, port = address
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not infos or not all(is_public_address(info[4][0]) for info in infos):
        raise UnsafeAddress(f"{host} does not resolve to a public address")
    last: OSError | None = None
    for family, kind, protocol, _, target in infos:
        sock = socket.socket(family, kind, protocol)
        try:
            if timeout is not None:
                sock.settimeout(timeout)
            sock.connect(target)
            return sock
        except OSError as error:
            last = error
            sock.close()
    raise last or OSError(f"{host} could not be reached")


class _SafeHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = public_connection


class _SafeHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = public_connection


class SafeHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_SafeHTTPConnection, req)


class SafeHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_SafeHTTPSConnection, req)


def safe_opener(*handlers) -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), SafeHTTPHandler(), SafeHTTPSHandler(), *handlers
    )


class HostPacer:
    """Leave a minimum gap between two requests to one host."""

    def __init__(self, interval: float = 1.0, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.interval, self.clock, self.sleep = interval, clock, sleep
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, url: str) -> None:
        host = urlsplit(url).hostname or ""
        with self._lock:
            now = self.clock()
            at = max(now, self._next.get(host, now))
            self._next[host] = at + self.interval
        if at > now:
            self.sleep(at - now)


__all__ = ["HostPacer", "UnsafeAddress", "check_url", "is_public_address",
           "public_connection", "safe_opener"]
