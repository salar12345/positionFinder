"""Maps a source key ("remoteok") to its adapter class."""

from __future__ import annotations

from .base import JobSource

_ADAPTERS: dict[str, type[JobSource]] = {}


def register(cls: type[JobSource]) -> type[JobSource]:
    if cls.key in _ADAPTERS:
        raise ValueError(f"Duplicate source adapter key: {cls.key}")
    _ADAPTERS[cls.key] = cls
    return cls


def adapter_keys() -> list[str]:
    _load()
    return sorted(_ADAPTERS)


def get_adapter(key: str, config: dict | None = None) -> JobSource:
    _load()
    try:
        return _ADAPTERS[key](config)
    except KeyError:
        raise KeyError(f"No adapter registered for source '{key}'") from None


def _load():
    # Importing the package registers every adapter module.
    from . import adapters  # noqa: F401
