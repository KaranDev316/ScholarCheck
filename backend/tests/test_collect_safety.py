"""Source fetching must not be steerable to internal services."""
import socket

import pytest

from app.collect import safety, snapshot
from app.collect.safety import HostPacer, UnsafeAddress, check_url, is_public_address, public_connection


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.org/a", "http://user:pw@example.org/",
    "http://example.org:8080/", "https://example.org:22/", "https:///nohost", "http://[bad/",
])
def test_unsafe_urls_are_refused(url):
    with pytest.raises(UnsafeAddress):
        check_url(url)


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.8", "192.168.1.1", "172.16.0.1", "169.254.169.254", "0.0.0.0",
    "::1", "fd00::1", "fe80::1%en0", "::ffff:127.0.0.1", "224.0.0.1", "100.64.0.1",
])
def test_internal_addresses_are_not_public(address):
    assert not is_public_address(address)


def test_public_addresses_are_allowed():
    assert is_public_address("8.8.8.8") and is_public_address("2606:4700:4700::1111")


def test_a_name_with_any_internal_address_is_never_connected(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 80))])
    monkeypatch.setattr(socket, "socket", lambda *a: pytest.fail("a connection was attempted"))
    with pytest.raises(UnsafeAddress):
        public_connection(("rebind.example", 80))


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/"])
def test_the_real_fetcher_refuses_internal_targets(url):
    with pytest.raises(snapshot.FetchRefused):
        snapshot.fetch_page(url)


def _answer(url, status=200, body=b"", location=None):
    return snapshot.Fetched(request_url=url, url=url, status=status, content_type="text/plain",
                            charset="utf-8", payload=body, retrieved_at=snapshot.datetime.now(snapshot.UTC),
                            location=location)


def test_robots_redirects_are_followed_through_the_checked_fetcher(monkeypatch):
    seen = []
    def fetch(url, *, user_agent):
        seen.append(url)
        if len(seen) == 1:
            return _answer(url, 301, location="https://www.example.org/robots.txt")
        return _answer(url, body=b"User-agent: *\nDisallow: /private")
    monkeypatch.setattr(snapshot, "fetch_page", fetch)
    assert snapshot.read_robots("https://example.org/private/a").allowed is False
    assert seen[-1] == "https://www.example.org/robots.txt"


def test_unreadable_access_rules_stop_the_fetch(monkeypatch):
    def down(url, *, user_agent):
        raise snapshot.FetchFailed("timed out", kind="unavailable")
    monkeypatch.setattr(snapshot, "fetch_page", down)
    with pytest.raises(snapshot.FetchFailed) as error:
        snapshot.read_robots("https://example.org/a")
    assert error.value.kind == "unavailable"


@pytest.mark.parametrize("status,kind", [(404, "not_found"), (410, "not_found"), (403, "blocked"),
                                         (429, "rate_limited"), (503, "unavailable")])
def test_failures_are_named(status, kind):
    assert snapshot._status_kind(status) == kind


def test_the_pacer_spaces_requests_to_one_host_only():
    slept = []
    pacer = HostPacer(2, clock=lambda: 100.0, sleep=slept.append)
    for url in ("https://a.org/1", "https://b.org/1", "https://a.org/2", "https://a.org/3"):
        pacer.wait(url)
    assert slept == [2.0, 4.0]
