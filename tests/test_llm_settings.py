import dataclasses
import os
import sys
import threading
from pathlib import Path

import pytest

from quanheng.llm.errors import EnvManaged, NotConfigured
from quanheng.llm.settings import (
    API_KEY_MAX_LEN,
    BASE_URL_MAX_LEN,
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    MODEL_MAX_LEN,
    LlmConfig,
    SettingsProblem,
    SettingsStore,
    checked,
    read_env,
)


def test_autouse_fixture_clears_llm_env() -> None:
    for name in (ENV_BASE_URL, ENV_MODEL, ENV_API_KEY):
        assert name not in os.environ


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("  https://API.Example.com/v1/  ", "https://api.example.com/v1"),
        ("https://api.example.com/V1/", "https://api.example.com/V1"),
        ("http://localhost:11434/", "http://localhost:11434"),
        ("http://LOCALHOST:11434/v1/", "http://localhost:11434/v1"),
        ("http://127.0.0.1:8080/v1/", "http://127.0.0.1:8080/v1"),
        ("http://127.0.1.5:8080", "http://127.0.1.5:8080"),
        ("http://[::1]:11434/v1/", "http://[::1]:11434/v1"),
        ("https://api.example.com:8443", "https://api.example.com:8443"),
    ],
)
def test_checked_normalizes_valid_urls(raw_url: str, expected: str) -> None:
    cfg = checked(raw_url, "  gpt-4o-mini  ", "sk-test_123")
    assert cfg == LlmConfig(base_url=expected, model="gpt-4o-mini", api_key="sk-test_123")


def test_checked_allows_empty_api_key() -> None:
    cfg = checked("http://localhost:11434", "llama3", "")
    assert cfg.api_key == ""


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "https://" + "a" * BASE_URL_MAX_LEN,
        "https://api.example.com/v 1",
        "https://api.example.com/\tv1",
        "https://api.example.com/\nv1",
        "https://api.example.com/\x00v1",
        "ftp://localhost:11434/v1",
        "api.example.com/v1",
        "https:///v1",
        "https://user@api.example.com/v1",
        "https://user:pass@api.example.com/v1",
        "https://@api.example.com/v1",
        "https://api.example.com/v1?x=1",
        "https://api.example.com/v1?",
        "https://api.example.com/v1#frag",
        "https://api.example.com/v1#",
        "https://api.example.com:99999/v1",
        "https://api.example.com:abc/v1",
        "https://api.example.com:/v1",
        "https://api.example.com:0/v1",
        "http://api.example.com/v1",
        "http://192.168.1.20:11434/v1",
        "http://0.0.0.0:11434/v1",
        "http://[::]:11434/v1",
        "http://localhost.example.com:11434/v1",
    ],
)
def test_checked_rejects_bad_base_url(bad_url: str) -> None:
    with pytest.raises(SettingsProblem) as exc:
        checked(bad_url, "gpt-4o", "")
    assert exc.value.field == "base_url"
    assert exc.value.message


@pytest.mark.parametrize(
    "bad_model",
    [
        "",
        "   ",
        "m" * (MODEL_MAX_LEN + 1),
        "gpt\ud800",
        "gpt\n4o",
        "gpt\r4o",
        "gpt\x004o",
        "gpt\u200b4o",
    ],
)
def test_checked_rejects_bad_model(bad_model: str) -> None:
    with pytest.raises(SettingsProblem) as exc:
        checked("https://api.example.com/v1", bad_model, "")
    assert exc.value.field == "model"
    assert exc.value.message


@pytest.mark.parametrize(
    "bad_key",
    [
        "k" * (API_KEY_MAX_LEN + 1),
        " sk-123",
        "sk-123 ",
        "sk 123",
        "sk\t123",
        "sk\n123",
        "sk\r123",
        "sk\x00123",
        "sk\x7f123",
        "sk-密钥",
    ],
)
def test_checked_rejects_bad_api_key(bad_key: str) -> None:
    with pytest.raises(SettingsProblem) as exc:
        checked("https://api.example.com/v1", "gpt-4o", bad_key)
    assert exc.value.field == "api_key"
    assert exc.value.message


def test_read_env_ignores_model_and_key_when_base_url_missing_or_blank() -> None:
    assert read_env({}) is None
    assert read_env({ENV_MODEL: "gpt-4o", ENV_API_KEY: "sk-123"}) is None
    assert read_env({ENV_BASE_URL: "   ", ENV_MODEL: "gpt-4o", ENV_API_KEY: "sk-123"}) is None


def test_read_env_returns_config_or_problem() -> None:
    cfg = read_env({ENV_BASE_URL: "https://api.example.com/v1/", ENV_MODEL: "gpt-4o"})
    assert cfg == LlmConfig("https://api.example.com/v1", "gpt-4o", "")

    problem = read_env({ENV_BASE_URL: "http://example.com/v1", ENV_MODEL: "gpt-4o"})
    assert isinstance(problem, SettingsProblem)
    assert problem.field == "base_url"


def test_store_unconfigured_and_remember_to_disk(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    view = store.view()
    assert view.configured is False
    assert view.source == "none"
    assert view.key_set is False
    assert view.remembered is False
    assert view.problem is None
    with pytest.raises(NotConfigured):
        store.current()

    secret = "sk-super-secret-value-9876"
    saved = store.replace(
        base_url="https://API.Example.com/v1/",
        model="gpt-4o",
        api_key=secret,
        remember=True,
    )
    assert saved.configured is True
    assert saved.source == "file"
    assert saved.base_url == "https://api.example.com/v1"
    assert saved.model == "gpt-4o"
    assert saved.key_set is True
    assert saved.remembered is True
    assert saved.problem is None
    # View never exposes the API key or any 4+ char fragment of it.
    serialized_view = repr(dataclasses.asdict(saved))
    assert secret not in serialized_view
    assert "super" not in serialized_view
    assert "9876" not in serialized_view

    llm_file = tmp_path / "llm.json"
    assert llm_file.is_file()
    if sys.platform != "win32":
        assert (llm_file.stat().st_mode & 0o777) == 0o600

    reloaded = SettingsStore(tmp_path)
    assert reloaded.current() == LlmConfig("https://api.example.com/v1", "gpt-4o", secret)


def test_store_key_retention_and_clearing_rules(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    store.replace(
        base_url="https://api.example.com/v1/",
        model="gpt-4o",
        api_key="sk-keep-me",
        remember=True,
    )

    # Same URL (ignoring trailing slash and scheme/host case): api_key=None retains key.
    same_url = store.replace(
        base_url="HTTPS://API.EXAMPLE.COM/v1",
        model="gpt-4.1",
        api_key=None,
        remember=True,
    )
    assert same_url.key_set is True
    assert store.current().api_key == "sk-keep-me"

    # Bad URL with api_key=None fails without dropping existing valid config.
    with pytest.raises(SettingsProblem):
        store.replace(
            base_url="http://example.com/v1", model="gpt-4.1", api_key=None, remember=True
        )
    assert store.current().api_key == "sk-keep-me"

    # Changed URL with api_key=None invalidates the old key.
    changed_url = store.replace(
        base_url="https://other.example.com/v1",
        model="gpt-4.1",
        api_key=None,
        remember=True,
    )
    assert changed_url.key_set is False
    assert store.current().api_key == ""

    # Explicit empty string clears the key even on the same URL.
    store.replace(
        base_url="https://other.example.com/v1",
        model="gpt-4.1",
        api_key="sk-temp",
        remember=True,
    )
    cleared = store.replace(
        base_url="https://other.example.com/v1",
        model="gpt-4.1",
        api_key="",
        remember=True,
    )
    assert cleared.key_set is False
    assert store.current().api_key == ""


def test_store_memory_only_deletes_disk_file_and_forget_clears(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    llm_file = tmp_path / "llm.json"
    store.replace(
        base_url="http://localhost:11434",
        model="qwen2.5",
        api_key="sk-local",
        remember=True,
    )
    assert llm_file.exists()

    mem = store.replace(
        base_url="http://localhost:11434",
        model="qwen2.5",
        api_key=None,
        remember=False,
    )
    assert mem.configured is True
    assert mem.source == "memory"
    assert mem.remembered is False
    assert mem.key_set is True
    assert not llm_file.exists()

    store.forget()
    view = store.view()
    assert view.configured is False
    assert view.source == "none"
    assert view.key_set is False
    with pytest.raises(NotConfigured):
        store.current()


@pytest.mark.parametrize(
    "raw_bytes",
    [
        b"\xff\xfe\x00",
        b"{not json",
        b"[]",
        b'{"base_url": "https://api.example.com/v1"}',
        b'{"base_url": "https://api.example.com/v1", "model": 123, "api_key": ""}',
        b'{"base_url": "http://example.com/v1", "model": "gpt-4o", "api_key": ""}',
        b'{"base_url": "https://api.example.com/v1", "model": "gpt-4o", "api_key": "bad\\nkey"}',
    ],
)
def test_store_corrupt_or_invalid_file_reports_problem_without_crashing(
    tmp_path: Path, raw_bytes: bytes
) -> None:
    (tmp_path / "llm.json").write_bytes(raw_bytes)
    store = SettingsStore(tmp_path)
    view = store.view()
    assert view.configured is False
    assert view.source == "file"
    assert view.remembered is True
    assert view.problem
    with pytest.raises(NotConfigured) as exc:
        store.current()
    assert exc.value.problem == view.problem


def test_store_env_managed_blocks_mutations_and_handles_invalid_env(tmp_path: Path) -> None:
    # Even if llm.json exists, env takes precedence.
    (tmp_path / "llm.json").write_text(
        '{"base_url": "http://localhost:11434", "model": "m", "api_key": ""}',
        encoding="utf-8",
    )
    env_cfg = LlmConfig("https://api.example.com/v1", "gpt-4o", "sk-env")
    store = SettingsStore(tmp_path, env=env_cfg)
    view = store.view()
    assert view.configured is True
    assert view.source == "env"
    assert view.remembered is False
    assert view.key_set is True
    assert store.current() == env_cfg
    with pytest.raises(EnvManaged):
        store.replace(base_url="http://localhost:11434", model="m", api_key="", remember=False)
    with pytest.raises(EnvManaged):
        store.forget()

    bad_env = read_env({ENV_BASE_URL: "http://example.com/v1", ENV_MODEL: "gpt-4o"})
    assert isinstance(bad_env, SettingsProblem)
    bad_store = SettingsStore(tmp_path, env=bad_env)
    bad_view = bad_store.view()
    assert bad_view.configured is False
    assert bad_view.source == "env"
    assert bad_view.problem == bad_env.message
    with pytest.raises(NotConfigured) as exc:
        bad_store.current()
    assert exc.value.problem == bad_env.message
    with pytest.raises(EnvManaged):
        bad_store.forget()


def test_store_concurrent_reads_and_writes(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path)
    errors: list[BaseException] = []

    def writer(i: int) -> None:
        try:
            store.replace(
                base_url="http://localhost:11434",
                model=f"model-{i}",
                api_key="",
                remember=(i % 2 == 0),
            )
        except BaseException as exc:
            errors.append(exc)

    def reader() -> None:
        try:
            for _ in range(10):
                store.view()
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
    threads += [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_base_url_rejects_non_ascii_characters() -> None:
    with pytest.raises(SettingsProblem) as exc:
        checked("https://api.example.com/路径", "gpt-4o", "")
    assert exc.value.field == "base_url"
