"""The only code in OtterLight that talks to the internet.

Rules it enforces, so no watcher has to remember them:
  * HTTPS only.
  * Only hosts on the allowlist in sources.toml, including every redirect hop.
  * A hard size cap per document, checked while streaming, not after.
  * robots.txt is respected.
  * An honest User-Agent that says who we are.
"""

from __future__ import annotations

import hashlib
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import requests

MAX_REDIRECTS = 3


class FetchError(Exception):
    """Raised for anything the fetcher refuses or can't complete."""


@dataclass
class Fetched:
    url: str
    body: bytes
    sha256: str


@dataclass
class Fetcher:
    allowed_hosts: set[str]
    user_agent: str
    timeout_seconds: int = 30
    max_bytes: int = 50 * 1024 * 1024
    respect_robots_txt: bool = True
    session: requests.Session = field(default_factory=requests.Session)
    _robots: dict[str, urllib.robotparser.RobotFileParser] = field(default_factory=dict)

    def check_url(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise FetchError(f"refusing non-HTTPS URL: {url}")
        if parts.hostname not in self.allowed_hosts:
            raise FetchError(f"host not on allowlist: {parts.hostname}")
        if parts.username or parts.password:
            raise FetchError("refusing URL with embedded credentials")

    def get(self, url: str) -> Fetched:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            self.check_url(current)
            if self.respect_robots_txt and not self._robots_allows(current):
                raise FetchError(f"robots.txt disallows {current}")
            resp = self.session.get(
                current,
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout_seconds,
                allow_redirects=False,   # we follow redirects ourselves, checking each hop
                stream=True,
            )
            if resp.is_redirect:
                location = resp.headers.get("Location", "")
                resp.close()
                current = urljoin(current, location)
                continue
            if resp.status_code != 200:
                resp.close()
                raise FetchError(f"HTTP {resp.status_code} for {current}")
            body = self._read_capped(resp)
            return Fetched(url=current, body=body, sha256=hashlib.sha256(body).hexdigest())
        raise FetchError(f"too many redirects starting at {url}")

    def _read_capped(self, resp: requests.Response) -> bytes:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            resp.close()
            raise FetchError(f"document larger than {self.max_bytes} bytes")
        chunks, total = [], 0
        for chunk in resp.iter_content(chunk_size=65536):
            total += len(chunk)
            if total > self.max_bytes:
                resp.close()
                raise FetchError(f"document larger than {self.max_bytes} bytes")
            chunks.append(chunk)
        return b"".join(chunks)

    def _robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.hostname or ""
        parser = self._robots.get(host)
        if parser is None:
            parser = urllib.robotparser.RobotFileParser()
            try:
                resp = self.session.get(
                    f"https://{host}/robots.txt",
                    headers={"User-Agent": self.user_agent},
                    timeout=self.timeout_seconds,
                    allow_redirects=False,
                    stream=True,
                )
                # No robots.txt (4xx) means everything is allowed. Anything else we can't
                # read (5xx, redirects) means stay out, which is the polite default.
                if resp.status_code == 200:
                    body = b""
                    for chunk in resp.iter_content(chunk_size=65536):
                        body += chunk
                        if len(body) > 500_000:      # robots.txt files are tiny; cap it
                            break
                    resp.close()
                    parser.parse(body[:500_000].decode("utf-8", "ignore").splitlines())
                elif 400 <= resp.status_code < 500:
                    parser.parse([])
                else:
                    parser.parse(["User-agent: *", "Disallow: /"])
            except requests.RequestException:
                parser.parse(["User-agent: *", "Disallow: /"])
            self._robots[host] = parser
        return parser.can_fetch(self.user_agent, url)
