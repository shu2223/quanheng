"""``quanheng serve``: start the local service and open the interface in a browser."""

import os
import secrets
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from quanheng import zh
from quanheng.llm.settings import read_env
from quanheng.server.app import Settings, create_app
from quanheng.server.store import default_data_dir

HOST = "127.0.0.1"  # never listen on other interfaces (design, section 4)
DEFAULT_PORT = 8765
DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


def bind(port: int) -> socket.socket:
    """A listening socket on 127.0.0.1; port 0 lets the system pick a free one."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name != "nt":  # on Windows SO_REUSEADDR would let two servers share a port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    return sock


def origins(port: int, *, dev: bool) -> frozenset[str]:
    own = {f"http://{HOST}:{port}", f"http://localhost:{port}"}
    return frozenset(own | set(DEV_ORIGINS) if dev else own)


def _open_when_ready(server: uvicorn.Server, url: str) -> None:
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if server.started:
        webbrowser.open(url)


def serve(*, port: int | None, open_browser: bool, dev: bool) -> int:
    if dev:
        token = os.environ.get("QUANHENG_TOKEN", "")
        if not token:
            print(zh.SERVE_DEV_NEEDS_TOKEN, file=sys.stderr)
            return 2
    else:
        token = secrets.token_urlsafe(32)
    try:
        sock = bind(DEFAULT_PORT if port is None else port)
    except OSError:
        if port is not None:
            print(zh.SERVE_PORT_BUSY.format(port=port), file=sys.stderr)
            return 2
        sock = bind(0)
    actual = int(sock.getsockname()[1])
    settings = Settings(
        data_dir=default_data_dir(),
        token=token,
        allowed_origins=origins(actual, dev=dev),
        llm_env=read_env(os.environ),
    )
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), log_level="warning", access_log=False)
    )
    url = f"http://{HOST}:{actual}/"
    if dev:
        print(zh.SERVE_DEV_STARTED.format(url=url, origins="、".join(DEV_ORIGINS)), flush=True)
    else:
        print(zh.SERVE_STARTED.format(url=url), flush=True)
    if open_browser and not dev:
        threading.Thread(target=_open_when_ready, args=(server, url), daemon=True).start()
    server.run(sockets=[sock])
    return 0
