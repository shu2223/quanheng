import json
from pathlib import Path

import pytest

from quanheng.cli import main
from quanheng.server import run
from quanheng.server.store import default_data_dir

EXAMPLE = Path(__file__).parent.parent / "examples" / "rent-a-or-b.json"
BUNDLED = (
    Path(__file__).parent.parent / "src" / "quanheng" / "server" / "examples" / "rent-a-or-b.json"
)


def test_bundled_example_matches_the_repository_example() -> None:
    assert json.loads(BUNDLED.read_text("utf-8")) == json.loads(EXAMPLE.read_text("utf-8"))


def test_busy_port_given_explicitly_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    sock = run.bind(0)
    try:
        port = sock.getsockname()[1]
        assert run.serve(port=port, open_browser=False, dev=False) == 2
        assert f"端口 {port} 已被占用" in capsys.readouterr().err
    finally:
        sock.close()


def test_dev_mode_needs_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUANHENG_TOKEN", raising=False)
    assert run.serve(port=None, open_browser=False, dev=True) == 2


def test_listens_only_on_loopback() -> None:
    sock = run.bind(0)
    try:
        assert sock.getsockname()[0] == "127.0.0.1"
    finally:
        sock.close()


def test_origins() -> None:
    assert run.origins(9000, dev=False) == {"http://127.0.0.1:9000", "http://localhost:9000"}
    assert "http://localhost:5173" in run.origins(9000, dev=True)


def test_data_dir_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("QUANHENG_DATA_DIR", str(tmp_path))
    assert default_data_dir() == tmp_path
    monkeypatch.delenv("QUANHENG_DATA_DIR")
    assert default_data_dir().name == "quanheng"


@pytest.mark.parametrize("port", ["0", "70000", "abc"])
def test_serve_rejects_bad_ports(port: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["serve", "--port", port])
    assert exc.value.code == 2
    assert "端口必须在 1 到 65535 之间" in capsys.readouterr().err
