"""A redirect must never carry the SDK token to a host the operator did not configure."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from keykosh import K2Client, K2Error
from keykosh._http import may_follow


@pytest.fixture
def serve():
    servers = []

    def start(respond):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                respond(self)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_port

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _client(port):
    return K2Client(
        base_url=f"http://127.0.0.1:{port}", token="SENTINEL", env="prod",
        offline_cache=False, hot_reload=True, logger=lambda line: None,
    )


def _redirect(handler, code, location):
    handler.send_response(code)
    handler.send_header("Location", location)
    handler.send_header("Content-Length", "0")
    handler.end_headers()


def test_reads_and_streams_never_follow_a_redirect_to_another_host(serve):
    other_hits = []
    stream_tried = threading.Event()

    def other(h):
        other_hits.append(h.path)
        h.send_error(404)

    other_port = serve(other)

    def k2(h):
        _redirect(h, 302, f"http://localhost:{other_port}/stolen")
        if h.path.endswith("/stream"):
            stream_tried.set()

    client = _client(serve(k2))
    with pytest.raises(K2Error) as err:
        client.get_configuration("prod")
    assert err.value.code == "K2_REQUEST_FAILED"
    assert "redirect" in str(err.value)

    stop = client.watch("prod", lambda cfg: None)
    assert stream_tried.wait(5), "stream was never attempted"
    time.sleep(0.3)  # long enough for a followed redirect to land
    stop()
    assert other_hits == [], "the token must not reach another host"


@pytest.mark.parametrize("code", [301, 302, 307, 308])
def test_follows_a_redirect_on_the_same_host(serve, code):
    def k2(h):
        if h.path != "/moved":
            return _redirect(h, code, "/moved")
        assert h.headers["X-API-Token"] == "SENTINEL"
        body = b'{"environment":"prod","properties":{"a":"b"}}'
        h.send_response(200)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    assert _client(serve(k2)).get_configuration("prod").get_string("a") == "b"


@pytest.mark.parametrize(
    ("source", "target", "expected"),
    [
        ("http://k2.acme.com/a", "https://k2.acme.com/a", True),
        ("https://k2.acme.com/a", "https://K2.acme.com:443/b", True),
        ("https://k2.acme.com/a", "http://k2.acme.com/a", False),
        ("https://k2.acme.com/a", "https://k2.acme.com:8443/a", False),
        ("https://k2.acme.com/a", "https://k2.acme.com.evil.test/a", False),
        ("https://k2.acme.com/a", "https://k2.acme.com@evil.test/a", False),
        ("https://k2.acme.com/a", "https://evil.test\\@k2.acme.com/a", False),
    ],
)
def test_only_same_origin_or_an_https_upgrade_may_be_followed(source, target, expected):
    assert may_follow(source, target) is expected
