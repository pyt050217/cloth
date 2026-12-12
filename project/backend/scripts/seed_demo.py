"""演示数据（T7.1）：可重复执行的幂等 seed。

    cd project/backend && .venv/bin/python scripts/seed_demo.py [--username demo] [--password ...]

红线（AGENTS.md / 本阶段任务书）：

- **只写 `DATABASE_URL` 指向的演示库**。脚本启动先校验
  `current_database()`，名字不是 `ai_wardrobe_demo` 就立即退出（退出码 2），
  不对正式库 `ai_wardrobe` 或测试库动手。
- 幂等：用户、地点、衣物都按「用户名/名称/照片 sha256」判重；重复执行不会
  产生第二份用户、第二份地点或重复照片。
- 每件演示衣物带 1 张真实照片（Wikimedia Commons，CC 授权，见
  `var/demo_assets/ATTRIBUTION.json`）。照片字节经 `storage.images.normalize_image`
  与正式上传同一路径处理：剥 EXIF、重新编码、校验尺寸。**不伪造**任何标记为
  「AI 已识别」的属性；衣物属性是预设演示值，脚本不调用任何模型。
- 密码从命令行或环境变量 `DEMO_PASSWORD` 读取；不写进仓库、不打印。
  默认值只用于本地演示，同时写进 `project/docs/demo.md` 的交付说明。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

import psycopg

# 允许 `python scripts/seed_demo.py` 直接运行（src 布局未安装时）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.api.security import hash_password  # noqa: E402
from app.db.connect import connect  # noqa: E402
from app.db.garment_photos import insert_photo, list_photos  # noqa: E402
from app.db.garments import create_garment, update_garment  # noqa: E402
from app.db.locations import create_location, list_locations  # noqa: E402
from app.db.users import create_user, find_by_username  # noqa: E402
from app.settings import load_database_url  # noqa: E402
from app.storage.images import normalize_image  # noqa: E402
from app.storage.photos import PhotoStorage  # noqa: E402

REQUIRED_DATABASE = "ai_wardrobe_demo"
DEFAULT_USERNAME = "demo"
DEFAULT_PASSWORD = "demo-pass-2026"
ASSET_DIR = Path(__file__).resolve().parents[1] / "demo_assets"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_UNSAFE_DB = 2


@dataclass(frozen=True)
class DemoGarment:
    key: str
    name: str
    category: str
    wash_status: str
    color: str
    style_tags: tuple[str, ...]
    warmth_level: int
    price_cents: int | None
    asset: str


#: 演示衣橱：覆盖正常/待洗、上装/下装/连衣裙/鞋，足够生成 1–3 套组合。
#: 名称与颜色**必须**和 demo_assets 里的真实照片一致（见 ATTRIBUTION.json），
#: 不得为了让数据好看而写与图片不符的属性。
DEMO_GARMENTS: tuple[DemoGarment, ...] = (
    DemoGarment(
        key="top-grey-tee",
        name="深灰色圆领短袖",
        category="top",
        wash_status="available",
        color="深灰",
        style_tags=("圆领", "短袖", "字母印花"),
        warmth_level=1,
        price_cents=8900,
        asset="top.jpg",
    ),
    DemoGarment(
        key="top-knit-sweater",
        name="浅蓝色针织毛衣",
        category="top",
        wash_status="available",
        color="浅蓝",
        style_tags=("针织", "圆领", "罗纹"),
        warmth_level=3,
        price_cents=29900,
        asset="sweater.jpg",
    ),
    DemoGarment(
        key="bottom-chinos",
        name="米色直筒长裤",
        category="bottom",
        wash_status="available",
        color="米色",
        style_tags=("直筒", "长裤", "休闲"),
        warmth_level=2,
        price_cents=39900,
        asset="bottom.jpg",
    ),
    DemoGarment(
        key="shoes-sneakers",
        name="白色帆布鞋",
        category="shoes",
        wash_status="available",
        color="白色",
        style_tags=("帆布", "低帮", "休闲"),
        warmth_level=2,
        price_cents=45900,
        asset="shoes.jpg",
    ),
    DemoGarment(
        key="dress-black",
        name="黑色亮片吊带连衣裙",
        category="dress",
        wash_status="needs_wash",
        color="黑色",
        style_tags=("连衣裙", "吊带", "亮片"),
        warmth_level=1,
        price_cents=69900,
        asset="dress.jpg",
    ),
)

DEMO_LOCATION = {
    "name": "上海家",
    "city": "上海",
    "latitude": 31.2304,
    "longitude": 121.4737,
}


def _asset_bytes(relative: str) -> bytes:
    path = ASSET_DIR / relative
    if not path.is_file():
        raise SystemExit(f"缺少演示照片素材：{path}")
    return path.read_bytes()


def _check_database(conn: psycopg.Connection) -> str:
    """写前校验实际库名；不是演示库就不允许继续。"""
    with conn.cursor() as cur:
        cur.execute("select current_database(), current_user")
        name, user = cur.fetchone()
    if name != REQUIRED_DATABASE:
        print(
            f"拒绝写入：当前库是 {name!r}，演示 seed 只允许 {REQUIRED_DATABASE!r}。",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_UNSAFE_DB)
    print(f"目标库：{name}（用户 {user}）")
    return str(name)


def _ensure_user(conn: psycopg.Connection, username: str, password: str):
    existing = find_by_username(conn, username)
    if existing is not None:
        print(f"用户已存在，跳过创建：{username}")
        return existing
    password_hash, salt, iterations = hash_password(password)
    user = create_user(
        conn,
        username=username,
        password_hash=password_hash,
        salt=salt,
        iterations=iterations,
    )
    print(f"已创建用户：{username}")
    return user


def _ensure_location(conn: psycopg.Connection, user_id: str):
    for location in list_locations(conn, user_id=user_id):
        if location.name == DEMO_LOCATION["name"]:
            print(f"地点已存在，跳过创建：{location.name}")
            return location
    location = create_location(conn, user_id=user_id, **DEMO_LOCATION)
    print(
        f"已创建地点：{location.name}"
        f"（{'当前地点' if location.is_current else '非当前'}）"
    )
    return location


def _photo_paths(storage: PhotoStorage, user_id: str, garment_id: str):
    return storage.garment_photo_path(
        user_id=user_id,
        garment_id=garment_id,
        photo_id=str(uuid.uuid4()),
        extension="jpg",
    )


def _find_by_photo_sha(
    conn: psycopg.Connection, *, user_id: str, digest: bytes
) -> str | None:
    """按照片内容找演示衣物：照片 sha256 是稳定的幂等键。

    名字会随文案调整而变，照片字节不会；用内容判重才能既改名又不重复。
    """
    with conn.cursor() as cur:
        cur.execute(
            "select g.id from garment_photos p "
            "join garments g on g.id = p.garment_id "
            "where p.user_id = %s and g.deleted_at is null and p.sha256 = %s "
            "order by p.created_at limit 1",
            (user_id, digest),
        )
        row = cur.fetchone()
    return None if row is None else str(row[0])


def _sync_attributes(
    conn: psycopg.Connection, *, user_id: str, garment_id: str, spec: DemoGarment
):
    """把已存在的演示衣物对齐到当前定义（属性/名称/洗涤状态）。"""
    return update_garment(
        conn,
        user_id=user_id,
        garment_id=garment_id,
        changes={
            "name": spec.name,
            "category": spec.category,
            "wash_status": spec.wash_status,
            "color": spec.color,
            "style_tags": list(spec.style_tags),
            "warmth_level": spec.warmth_level,
            "price_cents": spec.price_cents,
        },
    )


def _ensure_garment(
    conn: psycopg.Connection,
    storage: PhotoStorage,
    user_id: str,
    location_id: str,
    spec: DemoGarment,
):
    normalized = normalize_image(_asset_bytes(spec.asset))
    digest = hashlib.sha256(normalized.data).digest()

    existing_id = _find_by_photo_sha(conn, user_id=user_id, digest=digest)
    if existing_id is not None:
        _sync_attributes(
            conn, user_id=user_id, garment_id=existing_id, spec=spec
        )
        photos = list_photos(conn, user_id=user_id, garment_id=existing_id)
        print(f"衣物已存在，已对齐属性：{spec.name}（照片 {len(photos)} 张）")
        return existing_id, photos

    garment = create_garment(
        conn,
        user_id=user_id,
        name=spec.name,
        category=spec.category,
        location_id=location_id,
        wash_status=spec.wash_status,
        color=spec.color,
        style_tags=spec.style_tags,
        warmth_level=spec.warmth_level,
        price_cents=spec.price_cents,
    )
    relative = _photo_paths(storage, user_id, garment.id)
    storage.write_bytes(relative, normalized.data)
    photo = insert_photo(
        conn,
        user_id=user_id,
        garment_id=garment.id,
        photo_path=relative,
        source_type="direct_upload",
        width=normalized.width,
        height=normalized.height,
        byte_size=normalized.byte_size,
        sha256=hashlib.sha256(normalized.data).digest(),
        position=1,
    )
    print(f"已创建衣物：{spec.name}（{spec.category}，照片 1 张）")
    return garment, [photo]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Wardrobe 演示数据（幂等）")
    parser.add_argument("--username", default=DEFAULT_USERNAME)
    parser.add_argument(
        "--password",
        default=os.environ.get("DEMO_PASSWORD") or DEFAULT_PASSWORD,
        help="演示账号密码；也可用环境变量 DEMO_PASSWORD",
    )
    args = parser.parse_args(argv)

    dsn = load_database_url()
    # 照片与正式上传走同一 UPLOAD_ROOT；默认 backend/var/uploads（已被 .gitignore 覆盖）。
    from app.settings import load_upload_root

    storage = PhotoStorage(root=load_upload_root())

    with connect(dsn) as conn:
        _check_database(conn)
        user = _ensure_user(conn, args.username, args.password)
        location = _ensure_location(conn, user.id)
        # 演示账号的当前地点固定为上海家，推荐流程直接可用。
        if not location.is_current:
            from app.db.locations import set_current_location

            location = set_current_location(
                conn, user_id=user.id, location_id=location.id
            )
            print(f"已切换当前地点：{location.name}")

        for spec in DEMO_GARMENTS:
            _ensure_garment(conn, storage, user.id, location.id, spec)
        conn.commit()

    print("演示数据准备完成。")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
