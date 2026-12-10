"""Validation, reading, and storage of the active language-model settings."""

import ipaddress
import json
import os
import threading
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from quanheng.files import read_regular, write_atomic
from quanheng.llm.errors import EnvManaged, NotConfigured
from quanheng.llm.zh import transport as zh
from quanheng.problem import chars
from quanheng.problem.content import listed_bad_chars

ENV_BASE_URL = "QUANHENG_LLM_BASE_URL"
ENV_MODEL = "QUANHENG_LLM_MODEL"
ENV_API_KEY = "QUANHENG_LLM_API_KEY"

BASE_URL_MAX_LEN = 200
MODEL_MAX_LEN = 100
API_KEY_MAX_LEN = 500
SETTINGS_FILENAME = "llm.json"

SettingsSource = Literal["env", "file", "memory", "none"]


@dataclass(frozen=True)
class LlmConfig:
    """Validated and normalized settings for calling an OpenAI-compatible chat endpoint."""

    base_url: str
    model: str
    api_key: str


class SettingsProblem(Exception):
    """One field in the language-model settings broke a rule."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class SettingsView:
    """Public view of the active settings; never holds the API key or any part of it."""

    configured: bool
    source: SettingsSource
    base_url: str
    model: str
    key_set: bool
    remembered: bool
    problem: str | None


def is_loopback_host(hostname: str) -> bool:
    """Whether `hostname` is ``localhost`` or a literal loopback IP (127.0.0.0/8, ::1)."""
    host = hostname.lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _check_base_url(base_url: str) -> str:
    raw = base_url.strip()
    if not raw:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_EMPTY)
    if len(raw) > BASE_URL_MAX_LEN:
        raise SettingsProblem(
            "base_url", zh.SETTINGS_BASE_URL_TOO_LONG.format(limit=BASE_URL_MAX_LEN)
        )
    if any(not (0x21 <= ord(c) <= 0x7E) or chars.kind_of(c) is not None for c in raw):
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_BAD_CHARS)
    if "?" in raw or "#" in raw:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_QUERY_OR_FRAGMENT)
    try:
        split = urllib.parse.urlsplit(raw)
    except ValueError as exc:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_INVALID) from exc
    scheme = split.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_SCHEME)
    if split.username is not None or split.password is not None or "@" in split.netloc:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_USERINFO)
    hostname = split.hostname
    if not hostname:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_INVALID)
    try:
        port = split.port
    except ValueError as exc:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_INVALID) from exc
    if port is None and split.netloc.endswith(":"):
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_INVALID)
    if port is not None and port < 1:
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_INVALID)
    host_lower = hostname.lower()
    if scheme == "http" and not is_loopback_host(host_lower):
        raise SettingsProblem("base_url", zh.SETTINGS_BASE_URL_HTTP_NOT_LOCAL)
    host_norm = f"[{host_lower}]" if ":" in host_lower else host_lower
    netloc_norm = f"{host_norm}:{port}" if port is not None else host_norm
    path_norm = split.path.rstrip("/")
    return f"{scheme}://{netloc_norm}{path_norm}"


def _check_model(model: str) -> str:
    norm = model.strip()
    if not norm:
        raise SettingsProblem("model", zh.SETTINGS_MODEL_EMPTY)
    if len(norm) > MODEL_MAX_LEN:
        raise SettingsProblem(
            "model", zh.SETTINGS_MODEL_TOO_LONG.format(length=len(norm), limit=MODEL_MAX_LEN)
        )
    try:
        norm.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SettingsProblem("model", zh.SETTINGS_MODEL_UNREADABLE) from exc
    if "\r" in norm or "\n" in norm:
        raise SettingsProblem("model", zh.SETTINGS_MODEL_NEWLINE)
    bad = listed_bad_chars(norm)
    if bad is not None:
        raise SettingsProblem("model", zh.SETTINGS_MODEL_BAD_CHARS.format(chars=bad))
    return norm


def _check_api_key(api_key: str) -> str:
    if len(api_key) > API_KEY_MAX_LEN:
        raise SettingsProblem("api_key", zh.SETTINGS_API_KEY_TOO_LONG.format(limit=API_KEY_MAX_LEN))
    if any(not (0x21 <= ord(c) <= 0x7E) for c in api_key):
        raise SettingsProblem("api_key", zh.SETTINGS_API_KEY_BAD_CHARS)
    return api_key


def checked(base_url: str, model: str, api_key: str) -> LlmConfig:
    """Validate and normalize one complete set of settings, or raise ``SettingsProblem``."""
    return LlmConfig(
        base_url=_check_base_url(base_url),
        model=_check_model(model),
        api_key=_check_api_key(api_key),
    )


def read_env(environ: Mapping[str, str]) -> LlmConfig | SettingsProblem | None:
    """Read settings from ``environ``; None if ``QUANHENG_LLM_BASE_URL`` is unset or blank."""
    raw_url = environ.get(ENV_BASE_URL)
    if raw_url is None or raw_url.strip() == "":
        return None
    raw_model = environ.get(ENV_MODEL, "")
    raw_key = environ.get(ENV_API_KEY, "")
    try:
        return checked(raw_url, raw_model, raw_key)
    except SettingsProblem as exc:
        return exc


class SettingsStore:
    """One active set of settings, either fixed by the environment or managed here under a lock."""

    def __init__(
        self,
        data_dir: Path,
        env: LlmConfig | SettingsProblem | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._path = data_dir / SETTINGS_FILENAME
        self._env = env
        self._loaded = False
        self._config: LlmConfig | None = None
        self._source: Literal["file", "memory", "none"] = "none"
        self._remembered = False
        self._problem: str | None = None

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not os.path.lexists(self._path):
            self._config = None
            self._source = "none"
            self._remembered = False
            self._problem = None
            return
        got = read_regular(self._path, max_bytes=64_000)
        if got is None or len(got[0]) > 64_000:
            self._config = None
            self._source = "file"
            self._remembered = True
            self._problem = zh.SETTINGS_FILE_UNREADABLE
            return
        raw = got[0]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self._config = None
            self._source = "file"
            self._remembered = True
            self._problem = zh.SETTINGS_FILE_UNREADABLE
            return
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            self._config = None
            self._source = "file"
            self._remembered = True
            self._problem = zh.SETTINGS_FILE_CORRUPT
            return
        if (
            not isinstance(data, dict)
            or set(data.keys()) != {"base_url", "model", "api_key"}
            or not isinstance(data["base_url"], str)
            or not isinstance(data["model"], str)
            or not isinstance(data["api_key"], str)
        ):
            self._config = None
            self._source = "file"
            self._remembered = True
            self._problem = zh.SETTINGS_FILE_CORRUPT
            return
        try:
            cfg = checked(data["base_url"], data["model"], data["api_key"])
        except SettingsProblem as exc:
            self._config = None
            self._source = "file"
            self._remembered = True
            self._problem = exc.message
            return
        self._config = cfg
        self._source = "file"
        self._remembered = True
        self._problem = None

    def _make_view(self) -> SettingsView:
        if self._env is not None:
            if isinstance(self._env, LlmConfig):
                return SettingsView(
                    configured=True,
                    source="env",
                    base_url=self._env.base_url,
                    model=self._env.model,
                    key_set=bool(self._env.api_key),
                    remembered=False,
                    problem=None,
                )
            return SettingsView(
                configured=False,
                source="env",
                base_url="",
                model="",
                key_set=False,
                remembered=False,
                problem=self._env.message,
            )
        self._ensure_loaded()
        if self._config is None:
            return SettingsView(
                configured=False,
                source=self._source,
                base_url="",
                model="",
                key_set=False,
                remembered=self._remembered,
                problem=self._problem,
            )
        return SettingsView(
            configured=True,
            source=self._source,
            base_url=self._config.base_url,
            model=self._config.model,
            key_set=bool(self._config.api_key),
            remembered=self._remembered,
            problem=None,
        )

    def view(self) -> SettingsView:
        """Public summary of the active settings."""
        with self._lock:
            return self._make_view()

    def current(self) -> LlmConfig:
        """The active validated config, or ``NotConfigured``."""
        with self._lock:
            if self._env is not None:
                if isinstance(self._env, LlmConfig):
                    return self._env
                raise NotConfigured(self._env.message)
            self._ensure_loaded()
            if self._config is None:
                raise NotConfigured(self._problem)
            return self._config

    def replace(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None,
        remember: bool,
    ) -> SettingsView:
        """Replace active settings; keep key only when ``api_key is None`` and URL matches."""
        with self._lock:
            if self._env is not None:
                raise EnvManaged()
            self._ensure_loaded()
            url_model = checked(base_url, model, "")
            if api_key is None:
                if self._config is not None and self._config.base_url == url_model.base_url:
                    effective_key = self._config.api_key
                else:
                    effective_key = ""
            else:
                effective_key = api_key
            new_cfg = checked(base_url, model, effective_key)
            if remember:
                payload = (
                    json.dumps(
                        {
                            "base_url": new_cfg.base_url,
                            "model": new_cfg.model,
                            "api_key": new_cfg.api_key,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n"
                ).encode("utf-8")
                write_atomic(self._path, payload)
                self._source = "file"
                self._remembered = True
            else:
                self._path.unlink(missing_ok=True)
                self._source = "memory"
                self._remembered = False
            self._config = new_cfg
            self._problem = None
            return self._make_view()

    def forget(self) -> None:
        """Clear in-memory settings and remove any saved ``llm.json``."""
        with self._lock:
            if self._env is not None:
                raise EnvManaged()
            self._loaded = True
            self._config = None
            self._source = "none"
            self._remembered = False
            self._problem = None
            self._path.unlink(missing_ok=True)
