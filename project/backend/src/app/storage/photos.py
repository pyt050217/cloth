"""图片文件存储（MVD 1.8 §13；vision-clothing-architecture.md §4/§4B）。

这是**唯一**碰文件系统的地方。设计约束：

- 文件名一律服务端生成的 UUID，绝不使用客户端提供的名字；
- 相对路径统一规范化，并断言解析后仍在 `UPLOAD_ROOT` 内——
  既防 `../` 穿越，也防**符号链接逃逸**（`resolve()` 会把链接展开）；
- 正式照片（`garments/`）与临时草稿（`staging/`）分开存放；
- 清理入队前先校验路径，**正式目录的路径永远不会被清理**。

目录布局：

```
<UPLOAD_ROOT>/
  staging/<user_id>/<batch_id>/original/<photo_id>.<ext>
  staging/<user_id>/<batch_id>/crop/<photo_id>.<ext>
  garments/<user_id>/<garment_id>/<photo_id>.<ext>
  avatars/<user_id>/photos/<photo_id>.<ext>                    # 私有形象照片
  avatars/<user_id>/<avatar_id>/<version_no>/mesh|views|realistic/<file>
  .tmp/<random>.part
```

`avatars/` 是**私有**托管：只经会话鉴权接口读取，绝不走公开静态目录；
临时清理（`ensure_cleanable` / 普通 reason）一律拒绝该目录。
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path

STAGING_DIR = "staging"
GARMENTS_DIR = "garments"
AVATARS_DIR = "avatars"
AVATAR_ASSET_SUBDIRS = frozenset({"mesh", "views", "realistic"})
AVATAR_ASSET_EXTENSIONS = frozenset({".glb", ".obj", ".png", ".jpg", ".jpeg", ".webp"})
TMP_DIR = ".tmp"

ALLOWED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})


class UnsafePath(ValueError):
    """路径越界、含非法段，或指向正式目录的清理请求。"""


@dataclass(frozen=True)
class PhotoStorage:
    """以 `root` 为边界的存储门面。"""

    root: Path

    # ---- 路径构造 ----

    def staging_original_path(
        self, *, user_id: str, batch_id: str, photo_id: str, extension: str
    ) -> str:
        return self._compose(
            STAGING_DIR, user_id, batch_id, "original", photo_id, extension
        )

    def staging_crop_path(
        self, *, user_id: str, batch_id: str, photo_id: str, extension: str
    ) -> str:
        return self._compose(
            STAGING_DIR, user_id, batch_id, "crop", photo_id, extension
        )

    def garment_photo_path(
        self, *, user_id: str, garment_id: str, photo_id: str, extension: str
    ) -> str:
        return self._compose(
            GARMENTS_DIR, user_id, garment_id, photo_id, extension
        )

    def avatar_photo_path(
        self, *, user_id: str, photo_id: str, extension: str
    ) -> str:
        return self._compose(AVATARS_DIR, user_id, "photos", photo_id, extension)

    def avatar_asset_path(
        self,
        *,
        user_id: str,
        avatar_id: str,
        version_no: int,
        subdir: str,
        filename: str,
    ) -> str:
        """资产路径：`avatars/<user>/<avatar>/<version>/(mesh|views|realistic)/<file>`。"""
        if subdir not in AVATAR_ASSET_SUBDIRS:
            raise UnsafePath(f"非法资产子目录：{subdir!r}")
        if isinstance(version_no, bool) or not isinstance(version_no, int) or version_no < 1:
            raise UnsafePath("版本号必须是正整数")
        if not filename or "." not in filename:
            raise UnsafePath("资产文件名必须带扩展名")
        stem, extension = filename.rsplit(".", 1)
        safe_stem = self._safe_segment(stem)
        safe_ext = extension.lower()
        if f".{safe_ext}" not in AVATAR_ASSET_EXTENSIONS:
            raise UnsafePath(f"不支持的资产扩展名：{extension!r}")
        checked = [
            self._safe_segment(segment)
            for segment in (AVATARS_DIR, user_id, avatar_id, str(version_no), subdir)
        ]
        return str(Path(*checked) / f"{safe_stem}.{safe_ext}")

    def _compose(self, *segments: str) -> str:
        """把目录段与最后一段「文件名 + 扩展名」拼成相对路径。

        最后一个参数是扩展名（`.jpg` 或 `jpg`），要拼到文件名上，
        不能当成独立目录段——否则会生成 `.../p1/jpg` 这种目录。
        """
        *directory, filename, extension = segments
        checked_dirs = [self._safe_segment(segment) for segment in directory]
        safe_name = self._safe_segment(filename)
        suffix = _safe_extension(extension)
        relative = Path(*checked_dirs) / f"{safe_name}.{suffix}"
        return str(relative)

    @staticmethod
    def _safe_segment(segment: str) -> str:
        """拒绝空段、`.`/`..`、以及包含分隔符或空字节的段。"""
        if not segment or segment in (".", ".."):
            raise UnsafePath(f"非法路径段：{segment!r}")
        if "/" in segment or "\\" in segment or os.sep in segment:
            raise UnsafePath(f"路径段不得包含分隔符：{segment!r}")
        if "\x00" in segment:
            raise UnsafePath("路径段不得包含空字节")
        return segment

    # ---- 边界检查 ----

    def resolve_inside(self, relative: str) -> Path:
        """把相对路径解析为绝对路径，并断言仍在 `root` 内。

        `Path.resolve()` 会展开符号链接，所以这一条同时挡住
        「路径穿越」与「符号链接逃逸」。
        """
        if not relative or "\x00" in relative:
            raise UnsafePath("路径不能为空")
        candidate = Path(relative)
        if candidate.is_absolute():
            raise UnsafePath("只接受相对 UPLOAD_ROOT 的路径")

        root = self.root.resolve()
        target = (root / candidate).resolve()
        if target != root and root not in target.parents:
            raise UnsafePath(f"路径越出上传目录：{relative}")
        return target

    def is_garment_photo(self, relative: str) -> bool:
        """正式照片路径（`garments/…`）。清理逻辑必须拒绝这类路径。"""
        normalised = Path(relative)
        return bool(normalised.parts) and normalised.parts[0] == GARMENTS_DIR

    def is_avatar_path(self, relative: str) -> bool:
        """任何 `avatars/…` 路径（私有形象照片或派生资产）。"""
        normalised = Path(relative)
        return bool(normalised.parts) and normalised.parts[0] == AVATARS_DIR

    def is_avatar_photo(self, relative: str) -> bool:
        """`avatars/<uuid>/photos/<file>`。"""
        parts = Path(relative).parts
        return (
            len(parts) == 4
            and parts[0] == AVATARS_DIR
            and parts[2] == "photos"
            and bool(parts[3])
        )

    def is_avatar_asset(self, relative: str) -> bool:
        """`avatars/<uuid>/<uuid>/<version>/(mesh|views|realistic)/<file>`。"""
        parts = Path(relative).parts
        return (
            len(parts) == 6
            and parts[0] == AVATARS_DIR
            and parts[1] != "photos"
            and parts[2] not in ("photos",)
            and parts[3].isdigit()
            and parts[4] in AVATAR_ASSET_SUBDIRS
            and bool(parts[5])
        )

    def ensure_cleanable(self, relative: str) -> Path:
        """清理前的守卫：正式照片与私有 avatars 都不允许被临时清理删除。"""
        if self.is_garment_photo(relative):
            raise UnsafePath(f"正式照片不在临时清理范围内：{relative}")
        if self.is_avatar_path(relative):
            raise UnsafePath(f"私有形象文件不在临时清理范围内：{relative}")
        return self.resolve_inside(relative)

    # ---- 读写 ----

    def write_bytes(self, relative: str, data: bytes) -> Path:
        """原子写入：先写 `.tmp`，再 `os.replace`。

        返回绝对路径。调用方负责事务边界；本函数不碰数据库。
        """
        target = self.resolve_inside(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_dir = self.root / TMP_DIR
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"{uuid.uuid4().hex}.part"
        try:
            tmp_path.write_bytes(data)
            os.replace(tmp_path, target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return target

    def move(self, source_relative: str, target_relative: str) -> Path:
        """在同一 `root` 内移动（用作「裁剪图转正」）。"""
        source = self.ensure_cleanable(source_relative)
        target = self.resolve_inside(target_relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
        return target

    def revert_garment_move(self, garment_relative: str, staging_relative: str) -> Path:
        """把刚移入 `garments/` 的文件移回 staging（事务回滚用）。

        普通 `move()` 的源路径受 `ensure_cleanable` 保护，不允许正式照片作为
        源；回滚是唯一合法的反向移动，单独开一个方法而不是放宽那条守卫。
        目标仍必须是 staging 下的相对路径。
        """
        source = self.resolve_inside(garment_relative)
        if not self.is_garment_photo(garment_relative):
            raise UnsafePath(f"只接受正式照片作为回滚源：{garment_relative}")
        target = self.resolve_inside(staging_relative)
        if self.is_garment_photo(staging_relative):
            raise UnsafePath(f"回滚目标不能是正式目录：{staging_relative}")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
        return target

    def delete(self, relative: str) -> bool:
        """删除一个临时文件；不存在视为成功（幂等）。正式照片拒绝删除。"""
        target = self.ensure_cleanable(relative)
        try:
            target.unlink()
            return True
        except FileNotFoundError:
            return True

    def delete_formal(self, relative: str) -> bool:
        """删除一张**正式**衣物照片（仅用于衣物被删除后的清理）。

        与 `delete()` 的区别只有一条：接受 `garments/` 前缀。它不会放宽
        临时清理路径的守卫——`delete()` / `ensure_cleanable()` 依旧拒绝正式
        照片。调用方必须是清理队列里 `reason='garment_deleted'` 的那一类，
        且必须先让数据库行入队再调用，保证失败可重试、不丢路径。

        仍断言路径在 `UPLOAD_ROOT` 内（同样的穿越/符号链接防护），
        且确实以 `garments/` 开头，避免被误用去删 staging 或库外文件。
        """
        if not self.is_garment_photo(relative):
            raise UnsafePath(f"只接受正式照片路径：{relative}")
        target = self.resolve_inside(relative)
        try:
            target.unlink()
            return True
        except FileNotFoundError:
            return True

    def delete_avatar_photo(self, relative: str) -> bool:
        """删除一张私有形象照片：仅 `avatars/<user>/photos/…`。

        必须由 `avatar_photo_deleted` / `avatar_photo_expired` 清理队列项调用，
        且先入队再删除；永远不会删除版本网格或写实图。
        """
        if not self.is_avatar_photo(relative):
            raise UnsafePath(f"只接受私有形象照片路径：{relative}")
        target = self.resolve_inside(relative)
        try:
            target.unlink()
            return True
        except FileNotFoundError:
            return True

    def delete_avatar_asset(self, relative: str) -> bool:
        """删除一个废弃版本的派生资产：仅 `avatars/<u>/<a>/<v>/<subdir>/…`。"""
        if not self.is_avatar_asset(relative):
            raise UnsafePath(f"只接受私有形象资产路径：{relative}")
        target = self.resolve_inside(relative)
        try:
            target.unlink()
            return True
        except FileNotFoundError:
            return True

    def exists(self, relative: str) -> bool:
        return self.resolve_inside(relative).exists()


def _safe_extension(extension: str) -> str:
    """把 `.jpg` / `jpg` 规范成 `jpg`，只允许白名单与纯字母。"""
    value = extension.lower().lstrip(".")
    if f".{value}" not in ALLOWED_EXTENSIONS:
        raise UnsafePath(f"不支持的图片扩展名：{extension!r}")
    return value


__all__ = [
    "ALLOWED_EXTENSIONS",
    "AVATARS_DIR",
    "AVATAR_ASSET_SUBDIRS",
    "GARMENTS_DIR",
    "STAGING_DIR",
    "PhotoStorage",
    "UnsafePath",
]
