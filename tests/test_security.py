"""OtterLight reads untrusted content from the internet. These tests prove the guardrails hold."""

import os

import pytest
import requests
from conftest import FIXTURES

from otterlight.fetch import Fetcher, FetchError
from otterlight.report import to_markdown
from otterlight.runner import RunResult, check_config, replay_getter, run_one
from otterlight.watchers.base import safe_xml


class FakeResponse:
    def __init__(self, status=200, body=b"ok", headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self.text = body.decode(errors="ignore")
        self.content = body

    @property
    def is_redirect(self):
        return self.status_code in (301, 302, 303, 307, 308)

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        pass


class FakeSession(requests.Session):
    def __init__(self, routes):
        super().__init__()
        self.routes = routes
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return FakeResponse(404)
        return self.routes[url]


def fetcher(routes, **kw):
    return Fetcher(allowed_hosts={"good.example"}, user_agent="test", session=FakeSession(routes),
                   **kw)


def test_rejects_plain_http():
    with pytest.raises(FetchError, match="non-HTTPS"):
        fetcher({}).get("http://good.example/x")


def test_rejects_host_not_on_allowlist():
    with pytest.raises(FetchError, match="allowlist"):
        fetcher({}).get("https://evil.example/x")


def test_rejects_redirect_to_another_host():
    f = fetcher({"https://good.example/x": FakeResponse(302, headers={
        "Location": "https://evil.example/steal"})})
    with pytest.raises(FetchError, match="allowlist"):
        f.get("https://good.example/x")


def test_follows_redirect_within_allowlist():
    f = fetcher({
        "https://good.example/x": FakeResponse(301, headers={"Location": "/y"}),
        "https://good.example/y": FakeResponse(200, b"hello"),
    })
    assert f.get("https://good.example/x").body == b"hello"


def test_size_cap_is_enforced_while_streaming():
    f = fetcher({"https://good.example/big": FakeResponse(200, b"x" * 2000)}, max_bytes=1000)
    with pytest.raises(FetchError, match="larger than"):
        f.get("https://good.example/big")


def test_rejects_embedded_credentials():
    with pytest.raises(FetchError, match="credentials"):
        fetcher({}).get("https://user:pw@good.example/x")


def test_robots_txt_disallow_is_respected():
    session = FakeSession({})
    session.get = lambda url, **kw: (
        FakeResponse(200, b"User-agent: *\nDisallow: /private") if url.endswith("robots.txt")
        else FakeResponse(200, b"secret"))
    f = Fetcher(allowed_hosts={"good.example"}, user_agent="test", session=session)
    with pytest.raises(FetchError, match="robots"):
        f.get("https://good.example/private/page")


def test_xml_external_entities_are_not_resolved():
    root = safe_xml((FIXTURES / "hostile" / "xxe.xml").read_bytes())
    text = "".join(root.itertext())
    assert "root:" not in text


def test_replay_blocks_path_traversal(tmp_path):
    get = replay_getter(tmp_path)
    with pytest.raises(ValueError, match="unsafe"):
        get("../../etc/passwd", "https://x")


def test_hostile_text_cannot_inject_markdown(config, store, tmp_path):
    hostile = tmp_path / "nist-800-53-r5"
    hostile.mkdir()
    (hostile / "catalog.json").write_bytes(
        (FIXTURES / "hostile" / "injection-catalog.json").read_bytes())
    run_one("nist-800-53-r5", config, store,
            replay_getter(FIXTURES / "before" / "nist-800-53-r5"), "2026-01-01T00:00:00Z")
    result = run_one("nist-800-53-r5", config, store, replay_getter(hostile),
                     "2026-12-15T00:00:00Z")
    md = to_markdown([result])
    assert "<img" not in md
    assert "[click](https://evil.example)" not in md


def test_config_rejects_urls_off_the_allowlist(config):
    config["sources"]["nist-800-53-r5"]["catalog"] = "https://evil.example/catalog.json"
    assert any("allowlist" in p for p in check_config(config))


def test_snapshot_tampering_is_detected(config, store):
    for phase in ("before", "after"):
        run_one("nist-800-53-r5", config, store,
                replay_getter(FIXTURES / phase / "nist-800-53-r5"), f"2026-0{1 if phase == 'before' else 2}-01T00:00:00Z")
    assert store.verify("nist-800-53-r5") == []

    first = sorted((store.root / "nist-800-53-r5").glob("*.json"))[0]
    os.chmod(first, 0o644)
    first.write_text(first.read_text().replace("5.1.1", "5.1.2"))
    problems = store.verify("nist-800-53-r5")
    assert any("contents changed" in p for p in problems)
    assert any("prev_hash" in p for p in problems)


def test_snapshot_deletion_is_detected(config, store):
    for i, phase in enumerate(("before", "after")):
        run_one("nist-800-53-r5", config, store,
                replay_getter(FIXTURES / phase / "nist-800-53-r5"), f"2026-0{i + 1}-01T00:00:00Z")
    first = sorted((store.root / "nist-800-53-r5").glob("*.json"))[0]
    os.chmod(first, 0o644)
    first.unlink()
    assert any("missing" in p for p in store.verify("nist-800-53-r5"))


def test_unsafe_framework_names_are_refused(store):
    with pytest.raises(ValueError):
        store.latest("../etc")


def test_built_in_config_is_clean(config):
    assert check_config(config) == []
    assert isinstance(RunResult, type)


def test_run_refuses_tampered_history(config, store):
    get = replay_getter(FIXTURES / "before" / "nist-800-53-r5")
    run_one("nist-800-53-r5", config, store, get, "2026-01-01T00:00:00Z")
    snap = next((store.root / "nist-800-53-r5").glob("*.json"))
    os.chmod(snap, 0o644)
    snap.write_text(snap.read_text().replace("5.1.1", "5.0.0"))
    with pytest.raises(RuntimeError, match="verification"):
        run_one("nist-800-53-r5", config, store, get, "2026-01-08T00:00:00Z")
