"""独立版数据目录与版本信息。"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
VERSION = "1.2.1"


def _data_dir() -> Path:
    configured = os.environ.get("MIGU_BOOK_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return PROJECT_ROOT / "data"


DATA_DIR = _data_dir()
