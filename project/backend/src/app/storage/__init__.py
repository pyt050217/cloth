"""图片存储层（唯一碰文件系统的模块）。"""

from __future__ import annotations

from app.storage.photos import (
    ALLOWED_EXTENSIONS,
    GARMENTS_DIR,
    STAGING_DIR,
    PhotoStorage,
    UnsafePath,
)

__all__ = [
    "ALLOWED_EXTENSIONS",
    "GARMENTS_DIR",
    "STAGING_DIR",
    "PhotoStorage",
    "UnsafePath",
]
