"""Точка входа для запуска интерактивного CLI через ``python -m anicli_api2``."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
