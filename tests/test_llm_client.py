import http.server
import json
import socket
import ssl
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from quanheng.llm.chat import Message
from quanheng.llm.client import MAX_RESPONSE_BYTES, OpenAIClient
from quanheng.llm.errors import BadAnswer, Refused, Unreachable
from quanheng.llm.settings import LlmConfig
from quanheng.llm.zh import transport as zh


@contextmanager
def _serve(
    handler_cls: type[http.server.BaseHTTPRequestHandler],
) -> Iterator[tuple[str, int]]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        yield str(host), int(port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_request_shape_headers_body_and_success() -> None:
    seen: list[dict[str, Any]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            seen.append(
                {
                    "path": self.path,
                    "content_type": self.headers.get("Content-Type"),
                    "authorization": self.headers.get("Authorization"),
                    "user_agent": self.headers.get("User-Agent"),
                    "body": json.loads(raw.decode("utf-8")),
                }
            )
            reply = json.dumps({"choices": [{"message": {"content": "好"}}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(Handler) as (host, port):
        # With api_key
        cfg = LlmConfig(f"http://{host}:{port}/v1", "test-model", "sk-secret-1234")
        client = OpenAIClient(cfg, user_agent="quanheng/test")
        out = client.complete(
            [Message("system", "sys"), Message("user", zh.TEST_PROMPT)], deadline=5
        )
        assert out == "好"

        # Without api_key -> no Authorization header
        cfg_nokey = LlmConfig(f"http://{host}:{port}/v1", "test-model", "")
        out2 = OpenAIClient(cfg_nokey, user_agent="quanheng/test").complete(
            [Message("user", "hi")], deadline=5
        )
        assert out2 == "好"

    assert len(seen) == 2
    assert seen[0]["path"] == "/v1/chat/completions"
    assert seen[0]["content_type"] == "application/json"
    assert seen[0]["authorization"] == "Bearer sk-secret-1234"
    assert seen[0]["user_agent"] == "quanheng/test"
    assert set(seen[0]["body"].keys()) == {"model", "messages"}
    assert seen[0]["body"] == {
        "model": "test-model",
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": zh.TEST_PROMPT},
        ],
    }
    assert seen[1]["authorization"] is None


@pytest.mark.parametrize("code", [300, 301, 302, 307, 308])
def test_redirects_are_refused_without_following(code: int) -> None:
    target_hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self.path.startswith("/target"):
                target_hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"x"}}]}')
                return
            self.send_response(code)
            self.send_header("Location", "/target")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            target_hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(Handler) as (host, port):
        client = OpenAIClient(LlmConfig(f"http://{host}:{port}", "m", "sk-1234"))
        with pytest.raises(Unreachable) as exc:
            client.complete([Message("user", "hi")], deadline=5)
        assert exc.value.kind == "redirect"
    assert target_hits == []


def test_loopback_bypasses_system_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    proxy_hits: list[str] = []

    class LlmHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            reply = b'{"choices":[{"message":{"content":"ok"}}]}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, format: str, *args: Any) -> None:
            return

    class ProxyHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            proxy_hits.append(self.path)
            self.send_response(500)
            self.end_headers()

        def do_CONNECT(self) -> None:
            proxy_hits.append(self.path)
            self.send_response(500)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(LlmHandler) as (host, port), _serve(ProxyHandler) as (phost, pport):
        proxy_url = f"http://{phost}:{pport}"
        for var in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
            monkeypatch.setenv(var, proxy_url)

        for target_host in (host, "localhost"):
            client = OpenAIClient(LlmConfig(f"http://{target_host}:{port}", "m", "sk-secret"))
            assert client.complete([Message("user", "hi")], deadline=5) == "ok"

    assert proxy_hits == []


def test_non_local_http_rejected_by_client_and_peer_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = OpenAIClient(LlmConfig("http://example.com/v1", "m", "sk-1234"))
    with pytest.raises(Unreachable) as exc:
        client.complete([Message("user", "hi")], deadline=5)
    assert exc.value.kind == "not_local"

    # Simulate localhost resolving to a public IP after socket connect.
    received_bytes: list[bytes] = []

    class RecordingHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            received_bytes.append(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    real_getpeername = socket.socket.getpeername

    def fake_getpeername(self: socket.socket) -> Any:
        addr = real_getpeername(self)
        if isinstance(addr, tuple) and len(addr) >= 2:
            return ("93.184.216.34", addr[1])
        return addr

    with _serve(RecordingHandler) as (_host, port):
        monkeypatch.setattr(socket.socket, "getpeername", fake_getpeername)
        local_client = OpenAIClient(LlmConfig(f"http://localhost:{port}", "m", "sk-1234"))
        with pytest.raises(Unreachable) as peer_exc:
            local_client.complete([Message("user", "hi")], deadline=5)
        assert peer_exc.value.kind == "not_local"
    assert received_bytes == []


def test_total_deadline_cuts_off_slow_drip_server() -> None:
    stop = threading.Event()

    class DripHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                self.wfile.write(b'{"choices":[{"message":{"content":"')
                self.wfile.flush()
                while not stop.is_set():
                    time.sleep(0.05)
                    self.wfile.write(b"a")
                    self.wfile.flush()
            except OSError:
                return

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(DripHandler) as (host, port):
        try:
            client = OpenAIClient(LlmConfig(f"http://{host}:{port}", "m", ""))
            started = time.monotonic()
            with pytest.raises(Unreachable) as exc:
                client.complete([Message("user", "hi")], deadline=0.25)
            elapsed = time.monotonic() - started
            assert exc.value.kind == "timeout"
            assert elapsed < 1.5
        finally:
            stop.set()


def test_non_positive_deadline_raises_timeout() -> None:
    client = OpenAIClient(LlmConfig("http://127.0.0.1:1", "m", ""))
    with pytest.raises(Unreachable) as exc:
        client.complete([Message("user", "hi")], deadline=0.0)
    assert exc.value.kind == "timeout"


def test_response_too_large_raises_bad_answer() -> None:
    class HugeHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = b"x" * (MAX_RESPONSE_BYTES + 128)
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                return

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(HugeHandler) as (host, port):
        client = OpenAIClient(LlmConfig(f"http://{host}:{port}", "m", ""))
        with pytest.raises(BadAnswer) as exc:
            client.complete([Message("user", "hi")], deadline=5)
        assert exc.value.what == zh.BAD_ANSWER_TOO_LARGE


@pytest.mark.parametrize(
    ("body", "expected_what"),
    [
        (b"not json", zh.BAD_ANSWER_NOT_JSON),
        (b"\xff\xfe", zh.BAD_ANSWER_NOT_JSON),
        (b"{}", zh.BAD_ANSWER_NO_CONTENT),
        (b'{"choices": []}', zh.BAD_ANSWER_NO_CONTENT),
        (b'{"choices": [{"message": {}}]}', zh.BAD_ANSWER_NO_CONTENT),
        (b'{"choices": [{"message": {"content": null}}]}', zh.BAD_ANSWER_NO_CONTENT),
        (b'{"choices": [{"message": {"content": ""}}]}', zh.BAD_ANSWER_NO_CONTENT),
    ],
)
def test_bad_200_responses_raise_bad_answer(body: bytes, expected_what: str) -> None:
    class BadHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(BadHandler) as (host, port):
        client = OpenAIClient(LlmConfig(f"http://{host}:{port}", "m", ""))
        with pytest.raises(BadAnswer) as exc:
            client.complete([Message("user", "hi")], deadline=5)
        assert exc.value.what == expected_what


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_http_errors_raise_refused_and_scrub_api_key(status: int) -> None:
    api_key = "sk-proj-alpha9876-secret"
    # Echo full key, prefix, middle, suffix, newlines, control chars, and long tail.
    raw_error = (
        f"Invalid API key: {api_key}\n"
        f"prefix={api_key[:5]} mid={api_key[8:13]} tail={api_key[-4:]}\x00\x07 " + ("z" * 400)
    ).encode()

    class ErrorHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw_error)))
            self.end_headers()
            self.wfile.write(raw_error)

        def log_message(self, format: str, *args: Any) -> None:
            return

    with _serve(ErrorHandler) as (host, port):
        client = OpenAIClient(LlmConfig(f"http://{host}:{port}", "m", api_key))
        with pytest.raises(Refused) as exc:
            client.complete([Message("user", "hi")], deadline=5)
        assert exc.value.http_status == status
        assert exc.value.said is not None
        assert len(exc.value.said) <= 300
        assert "\n" not in exc.value.said
        assert "\x00" not in exc.value.said
        assert "***" in exc.value.said
        for start in range(len(api_key) - 3):
            fragment = api_key[start : start + 4]
            assert fragment not in exc.value.said
            assert fragment not in exc.value.message


def test_connection_refused_maps_to_unreachable_refused() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    client = OpenAIClient(LlmConfig(f"http://127.0.0.1:{port}", "m", ""))
    with pytest.raises(Unreachable) as exc:
        client.complete([Message("user", "hi")], deadline=5)
    assert exc.value.kind == "refused"


@pytest.mark.parametrize(
    ("exc_factory", "expected_kind"),
    [
        (lambda: urllib.error.URLError(socket.gaierror(-2, "name unknown")), "dns"),
        (lambda: urllib.error.URLError(ssl.SSLError("bad cert")), "tls"),
        (lambda: urllib.error.URLError(TimeoutError("timed out")), "timeout"),
        (lambda: ssl.SSLError("tls handshake failed"), "tls"),
        (lambda: OSError("unexpected socket error"), "other"),
    ],
)
def test_transport_exceptions_never_leak_raw_oserror(
    monkeypatch: pytest.MonkeyPatch,
    exc_factory: Callable[[], BaseException],
    expected_kind: str,
) -> None:
    class FakeOpener:
        def open(self, *_args: Any, **_kwargs: Any) -> Any:
            raise exc_factory()

    monkeypatch.setattr("urllib.request.build_opener", lambda *_args: FakeOpener())
    client = OpenAIClient(LlmConfig("https://api.example.com/v1", "m", "sk-1234"))
    with pytest.raises(Unreachable) as exc:
        client.complete([Message("user", "hi")], deadline=5)
    assert exc.value.kind == expected_kind


def test_corrupt_http_wire_bytes_map_to_unreachable_other() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve_garbage() -> None:
            conn, _ = srv.accept()
            with conn:
                conn.recv(4096)
                conn.sendall(b"NOT-HTTP\r\n\r\n")

        t = threading.Thread(target=serve_garbage, daemon=True)
        t.start()
        client = OpenAIClient(LlmConfig(f"http://127.0.0.1:{port}", "m", ""))
        with pytest.raises(Unreachable) as exc:
            client.complete([Message("user", "hi")], deadline=2)
        assert exc.value.kind == "other"
        t.join(timeout=2)


def test_non_ascii_url_does_not_leak_unicode_encode_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        client = OpenAIClient(LlmConfig(f"http://127.0.0.1:{port}/路径", "m", ""))
        with pytest.raises(Unreachable) as exc:
            client.complete([Message("user", "hi")], deadline=2)
        assert exc.value.kind == "other"


# ---------- peers, dead addresses and short keys ----------


class _FakeSocket:
    def __init__(self, peer: tuple[Any, ...]) -> None:
        self._peer = peer
        self.timeout: float | None = None

    def getpeername(self) -> tuple[Any, ...]:
        return self._peer

    def settimeout(self, value: float | None) -> None:
        self.timeout = value

    def close(self) -> None:
        pass


def _connect_to(
    monkeypatch: pytest.MonkeyPatch, cls: type, peer: tuple[Any, ...]
) -> tuple[Any, list[float | None]]:
    """`cls(...).connect()` where the connection step ends at `peer`; the timeouts it was given."""
    import http.client

    seen: list[float | None] = []

    def connect(self: http.client.HTTPConnection) -> None:
        seen.append(self.timeout)  # type: ignore[arg-type]
        self.sock = _FakeSocket(peer)  # type: ignore[assignment]

    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    monkeypatch.setattr(http.client.HTTPSConnection, "connect", connect)
    return cls("example.test", timeout=240.0), seen


def test_an_ipv4_peer_in_ipv6_dress_is_loopback_all_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quanheng.llm.client import _LoopbackHTTPConnection, _NotLocalError

    conn, _ = _connect_to(monkeypatch, _LoopbackHTTPConnection, ("::ffff:127.0.0.1", 80, 0, 0))
    conn.connect()
    conn, _ = _connect_to(monkeypatch, _LoopbackHTTPConnection, ("::ffff:93.184.216.34", 80, 0, 0))
    with pytest.raises(_NotLocalError):
        conn.connect()


def test_a_link_local_peer_is_refused_over_https_and_an_ordinary_one_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quanheng.llm.client import _NotLocalError, _SafeHTTPSConnection

    for peer in (
        ("169.254.169.254", 443),
        ("fe80::1%12", 443, 0, 0),
        ("::ffff:169.254.169.254", 443, 0, 0),
    ):
        conn, _ = _connect_to(monkeypatch, _SafeHTTPSConnection, peer)
        with pytest.raises(_NotLocalError):
            conn.connect()
    conn, _ = _connect_to(monkeypatch, _SafeHTTPSConnection, ("93.184.216.34", 443))
    conn.connect()


def test_one_address_gets_a_short_time_to_answer_and_the_socket_the_whole_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from quanheng.llm.client import _CONNECT_TIMEOUT, _SafeHTTPSConnection

    conn, seen = _connect_to(monkeypatch, _SafeHTTPSConnection, ("93.184.216.34", 443))
    conn.connect()
    assert seen == [_CONNECT_TIMEOUT]
    assert conn.timeout == 240.0
    assert conn.sock.timeout == 240.0  # type: ignore[union-attr]


def test_a_key_too_short_to_match_in_pieces_is_masked_where_it_stands_whole() -> None:
    from quanheng.llm.client import _scrub_key

    assert _scrub_key("Authorization: Bearer sk rejected", "sk") == (
        "Authorization: Bearer *** rejected"
    )
    assert _scrub_key('{"key": "sk"}', "sk") == '{"key": ***}'
    assert _scrub_key("nothing here", "sk") == "nothing here"
    assert _scrub_key("Bearer x", "") == "Bearer x"


def test_lone_surrogate_in_completion_raises_bad_answer() -> None:
    from quanheng.llm.client import _parse_completion

    raw = b'{"choices": [{"message": {"content": "\\ud800"}}]}'
    with pytest.raises(BadAnswer) as exc:
        _parse_completion(raw)
    assert exc.value.what == zh.BAD_ANSWER_NOT_JSON
