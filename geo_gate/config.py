"""Per-project settings: which rules run, how severe they are, and their limits.

Looked up from the current folder upwards (stopping at the repository root) in this
order: ``geo-gate.toml``, ``.geo-gate.toml``, then ``[tool.geo-gate]`` in
``pyproject.toml``. Every key is optional::

    ignore = ["geo.question_headings"]   # rule ids, or areas such as "geo" or "claims"
    fail-on = "error"                    # or "warn"
    min-score = 85

    [severity]                           # error, warn, info, or off
    "seo.title_length" = "error"
    "links.no_internal" = "off"

    [limits]
    title-length = [30, 60]
    description-length = [70, 160]
    min-words = 300
    answer-first-words = 80
    slug-length = 75

A single draft can also opt out of rules with a comment anywhere in it::

    <!-- geo-gate-ignore: content.length, geo.answer_first -->

Unknown keys, rule ids and severities are errors, so a typo never silently turns a
rule off.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .rules import BY_ID, SEVERITIES, expand

FILENAMES = ("geo-gate.toml", ".geo-gate.toml")
_SEVERITY_ALIASES = {"warning": "warn", "tip": "info", "note": "info"}
_TOP_KEYS = {"ignore", "fail-on", "min-score", "severity", "limits"}
_LIMIT_KEYS = {
    "title-length",
    "description-length",
    "min-words",
    "answer-first-words",
    "slug-length",
}


class ConfigError(ValueError):
    """The settings file is invalid."""


@dataclass(frozen=True)
class Settings:
    ignore: frozenset[str] = frozenset()  # expanded rule ids
    severity: Mapping[str, str] = field(default_factory=dict)  # rule id -> severity or "off"
    title_length: tuple[int, int] = (30, 60)
    description_length: tuple[int, int] = (70, 160)
    min_words: int = 300
    answer_first_words: int = 80
    slug_length: int = 75
    fail_on: str = "error"
    min_score: int | None = None
    source: str | None = None  # the file these came from, for messages

    def is_off(self, rule_id: str) -> bool:
        return rule_id in self.ignore or self.severity.get(rule_id) == "off"

    def severity_of(self, rule_id: str, default: str) -> str:
        return self.severity.get(rule_id, default)


DEFAULT = Settings()


def find(start: Path | None = None) -> Path | None:
    """The nearest settings file at or above ``start``, without leaving the repository."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        for name in FILENAMES:
            if (folder / name).is_file():
                return folder / name
        pyproject = folder / "pyproject.toml"
        if pyproject.is_file() and "geo-gate" in _read(pyproject).get("tool", {}):
            return pyproject
        if (folder / ".git").exists():
            break
    return None


def load(path: str | Path | None = None, start: Path | None = None) -> Settings:
    """Load settings from ``path``, or from the nearest settings file, or the defaults."""
    found = Path(path) if path else find(start)
    if found is None:
        return DEFAULT
    data = _read(found)
    if found.name == "pyproject.toml":
        data = data.get("tool", {}).get("geo-gate", {})
    try:
        return parse(data, source=str(found))
    except ConfigError as exc:
        raise ConfigError(f"{found}: {exc}") from exc


def _read(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Settings file {path} does not exist.") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc


def parse(data: Mapping[str, Any], source: str | None = None) -> Settings:
    unknown = set(data) - _TOP_KEYS
    if unknown:
        raise ConfigError(
            f"unknown setting(s) {', '.join(sorted(unknown))}; "
            f"expected {', '.join(sorted(_TOP_KEYS))}."
        )
    ignore: set[str] = set()
    for selector in _list_of_str(data.get("ignore", []), "ignore"):
        ignore.update(rule_ids(selector))

    severity: dict[str, str] = {}
    for selector, value in _table(data.get("severity", {}), "severity").items():
        level = normalize_severity(value)
        for rule_id in rule_ids(selector):
            severity[rule_id] = level

    limits = _table(data.get("limits", {}), "limits")
    unknown = set(limits) - _LIMIT_KEYS
    if unknown:
        raise ConfigError(
            f"unknown limit(s) {', '.join(sorted(unknown))}; "
            f"expected {', '.join(sorted(_LIMIT_KEYS))}."
        )
    fail_on = normalize_severity(data.get("fail-on", "error"))
    if fail_on not in ("error", "warn"):
        raise ConfigError("fail-on must be 'error' or 'warn'.")
    min_score = data.get("min-score")
    if min_score is not None and (
        isinstance(min_score, bool) or not isinstance(min_score, int) or not 0 <= min_score <= 100
    ):
        raise ConfigError("min-score must be a whole number from 0 to 100.")
    return Settings(
        ignore=frozenset(ignore),
        severity=severity,
        title_length=_range(limits, "title-length", DEFAULT.title_length),
        description_length=_range(limits, "description-length", DEFAULT.description_length),
        min_words=_positive(limits, "min-words", DEFAULT.min_words),
        answer_first_words=_positive(limits, "answer-first-words", DEFAULT.answer_first_words),
        slug_length=_positive(limits, "slug-length", DEFAULT.slug_length),
        fail_on=fail_on,
        min_score=min_score,
        source=source,
    )


def rule_ids(selector: str) -> list[str]:
    ids = expand(selector)
    if not ids:
        raise ConfigError(f"'{selector}' matches no rule; see `geo-gate rules`.")
    return ids


def normalize_severity(value: object) -> str:
    level = _SEVERITY_ALIASES.get(str(value).lower(), str(value).lower())
    if level not in (*SEVERITIES, "off"):
        raise ConfigError(f"'{value}' is not a severity; use error, warn, info or off.")
    return level


def _list_of_str(value: object, key: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{key} must be a list of strings.")
    return value


def _table(value: object, key: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"[{key}] must be a table.")
    return value


def _range(limits: Mapping[str, Any], key: str, default: tuple[int, int]) -> tuple[int, int]:
    value = limits.get(key)
    if value is None:
        return default
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(v, int) and v >= 0 for v in value)
        or value[0] > value[1]
    ):
        raise ConfigError(f"limits.{key} must be [min, max] with 0 <= min <= max.")
    return (value[0], value[1])


def _positive(limits: Mapping[str, Any], key: str, default: int) -> int:
    value = limits.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ConfigError(f"limits.{key} must be a whole number of at least 1.")
    return value


__all__ = ["BY_ID", "DEFAULT", "ConfigError", "Settings", "find", "load", "parse"]
