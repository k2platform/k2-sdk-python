"""``urlopen``, following redirects only where the credential may go.

``urllib``'s own redirect handling re-sends every header, so ``Authorization`` and
``X-API-Token`` were handed to whatever host a redirect named.

Followed: the same scheme, host and port, or http to https on the same host. Anything else is
raised to the caller as the ``HTTPError`` it is.
"""

from __future__ import annotations

import functools
import urllib.parse
import urllib.request

REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_DEFAULT_PORTS = {"http": 80, "https": 443}


def may_follow(source: str, target: str) -> bool:
    try:
        a, b = urllib.parse.urlsplit(source), urllib.parse.urlsplit(target)
        a_port = a.port or _DEFAULT_PORTS.get(a.scheme)
        b_port = b.port or _DEFAULT_PORTS.get(b.scheme)
    except ValueError:
        return False
    # Userinfo is refused outright: it is where URL parsers disagree about which host is meant.
    if "@" in b.netloc or not b.hostname or a.hostname != b.hostname:
        return False
    if a.scheme == b.scheme:
        return a_port == b_port
    return a.scheme == "http" and b.scheme == "https"


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: PLR0913
        if not may_follow(req.full_url, newurl):
            return None  # urllib then raises the 3xx as an HTTPError
        return urllib.request.Request(
            newurl,
            data=req.data,
            headers=req.headers,
            method=req.get_method(),
            origin_req_host=req.origin_req_host,
            unverifiable=True,
        )

    # Python 3.9 and 3.10 have no 308 handler of their own.
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


@functools.lru_cache(maxsize=1)
def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_SafeRedirectHandler)


def urlopen(request: urllib.request.Request, timeout: float):
    return _opener().open(request, timeout=timeout)
