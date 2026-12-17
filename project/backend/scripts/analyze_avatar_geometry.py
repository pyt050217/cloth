"""从 v9 人体 GLB 里量出身形分段数据，供前端试穿服装建模使用。

只读资产，不进运行时；前端读取本脚本写出的 JSON。

为什么需要它：三维试穿要把衣服贴着人体做出来，必须有：
- 每个身高比例处的躯干左右边界、前后边界（半宽/前伸/后伸）；
- 手臂的起点、长度、粗细（袖子要包住手臂，不能悬空）；
- 腿的左右中心、长度、粗细（裤子同理）；
- 每个形态键（morph）在这些截面上的实际位移，用来推服装的放量。

口径：v9 基础网格（未应用任何 morph）的量测值，单位米，Y 轴向上、-Z 朝前。
GLB 的 morph target 是顶点位移量（additive），这里直接读顶点位置。

用法（项目根）：
    project/backend/.venv/bin/python project/backend/scripts/analyze_avatar_geometry.py \
        project/frontend/public/avatar/v9/avatar_v9_main.glb \
        project/frontend/src/avatar/bodyProfile.json
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

COMPONENT = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

#: 与 parametrics.ts 的 morph 顺序一致（GLB 里的 targetNames）。
MORPH_NAMES = [
    "shoulder_inc", "shoulder_dec", "bust_inc", "bust_dec",
    "waist_inc", "waist_dec", "hip_inc", "hip_dec",
    "height_inc", "height_dec",
]


def load_glb(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    magic, _version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise SystemExit(f"{path} 不是 GLB 文件")
    offset = 12
    gltf: dict | None = None
    binary = b""
    while offset < length:
        (chunk_len,) = struct.unpack_from("<I", data, offset)
        (chunk_type,) = struct.unpack_from("<I", data, offset + 4)
        chunk = data[offset + 8 : offset + 8 + chunk_len]
        if chunk_type == 0x4E4F534A:
            gltf = json.loads(chunk.decode("utf-8"))
        elif chunk_type == 0x004E4942:
            binary = chunk
        offset += 8 + chunk_len + ((4 - chunk_len % 4) % 4)
    if gltf is None:
        raise SystemExit(f"{path} 缺少 JSON 块")
    return gltf, binary


def _read_view(
    gltf: dict, binary: bytes, view_index: int, count: int,
    component: int, ncomp: int, byte_offset: int = 0,
) -> list[tuple[float, ...]]:
    view = gltf["bufferViews"][view_index]
    fmt, size = COMPONENT[component]
    stride = view.get("byteStride") or size * ncomp
    base = view.get("byteOffset", 0) + byte_offset
    return [
        struct.unpack_from("<" + fmt * ncomp, binary, base + i * stride)
        for i in range(count)
    ]


def read_accessor(gltf: dict, binary: bytes, index: int) -> list[tuple[float, ...]]:
    """读 accessor。

    ⚠️ Blender 导出的 morph target 大量使用 **sparse accessor**
    （只存变化的顶点，其余为 0）。只读 bufferView 会直接 KeyError，
    这里按 glTF 规范先铺零再覆盖稀疏项。

    注意 morph 的稀疏值是「相对基础网格的位移」，三种形态键里
    bust/waist/hip 的 sparse 数远小于顶点数，按 0 处理是正确的。
    """
    acc = gltf["accessors"][index]
    ncomp = NCOMP[acc["type"]]
    count = acc["count"]
    if "bufferView" in acc:
        out = _read_view(
            gltf, binary, acc["bufferView"], count, acc["componentType"], ncomp,
            acc.get("byteOffset", 0),
        )
    else:
        out = [(0.0,) * ncomp for _ in range(count)]
    sparse = acc.get("sparse")
    if sparse:
        idx_info = sparse["indices"]
        val_info = sparse["values"]
        idx_fmt, idx_size = COMPONENT[idx_info["componentType"]]
        idx_view = gltf["bufferViews"][idx_info["bufferView"]]
        idx_base = idx_view.get("byteOffset", 0) + idx_info.get("byteOffset", 0)
        # ⚠️ 值的步长必须用**值分量**的字节宽度，不是索引的字节宽度。
        # 曾误写成 idx_size * ncomp（u16 → 6 字节），MORPH 位移读出来是 1e37 级垃圾，
        # 而 base mesh 的普通 accessor 正常，所以一开始只表现为「形态键数据离谱」。
        val_fmt, val_size = COMPONENT[acc["componentType"]]
        val_view = gltf["bufferViews"][val_info["bufferView"]]
        val_stride = val_view.get("byteStride") or val_size * ncomp
        val_base = val_view.get("byteOffset", 0) + val_info.get("byteOffset", 0)
        for k in range(sparse["count"]):
            (target,) = struct.unpack_from("<" + idx_fmt, binary, idx_base + k * idx_size)
            if target >= count:
                continue
            out[target] = struct.unpack_from(
                "<" + val_fmt * ncomp, binary, val_base + k * val_stride)
    return out


def mesh_by_name(gltf: dict, name: str) -> dict:
    for mesh in gltf["meshes"]:
        if mesh["name"] == name:
            return mesh
    raise SystemExit(f"找不到网格 {name}")


def bbox(points: list[tuple[float, ...]]) -> dict:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return {"x": [min(xs), max(xs)], "y": [min(ys), max(ys)], "z": [min(zs), max(zs)]}


def body_profile(pos: list[tuple[float, ...]], height: float) -> dict:
    """按身高比例采样躯干/腿的截面。

    手臂在 y≈0.83 处才与躯干分离，判定用 |x|：躯干采样时排除 |x|>0.18 的上臂段。
    """
    rows = []
    for f in [round(0.02 + 0.01 * i, 2) for i in range(0, 92)]:
        y = f * height
        band = 0.008
        torso = [p for p in pos if abs(p[1] - y) < band and abs(p[0]) < 0.18]
        if not torso:
            continue
        # 分左右腿：x<0 / x>0
        left = [p for p in torso if p[0] < -0.02]
        right = [p for p in torso if p[0] > 0.02]
        rows.append({
            "f": f,
            "y": round(y, 4),
            "halfWidth": round(max(abs(p[0]) for p in torso), 4),
            "zFront": round(min(p[2] for p in torso), 4),
            "zBack": round(max(p[2] for p in torso), 4),
            "legGap": round(min(p[0] for p in right) - max(p[0] for p in left), 4)
            if left and right else 0.0,
        })
    return {"height": height, "rows": rows}


def arm_profile(pos: list[tuple[float, ...]], height: float) -> dict:
    """上臂/前臂：|x| 从 0.18 到最大，按 y 采样每段的外径范围与 z 中心。"""
    rows = []
    for f in [round(0.50 + 0.01 * i, 2) for i in range(0, 21)]:
        y = f * height
        band = 0.008
        arm = [p for p in pos if abs(p[1] - y) < band and abs(p[0]) > 0.18]
        if not arm:
            continue
        zs = [p[2] for p in arm]
        rows.append({
            "f": f,
            "y": round(y, 4),
            "reach": round(max(abs(p[0]) for p in arm), 4),
            "zCenter": round((min(zs) + max(zs)) / 2, 4),
            "zSpan": round(max(zs) - min(zs), 4),
        })
    return rows


def leg_profile(pos: list[tuple[float, ...]], height: float) -> dict:
    rows = []
    for f in [round(0.03 + 0.01 * i, 2) for i in range(0, 46)]:
        y = f * height
        band = 0.008
        left = [p for p in pos if abs(p[1] - y) < band and p[0] < -0.02]
        right = [p for p in pos if abs(p[1] - y) < band and p[0] > 0.02]
        if not left or not right:
            continue
        rows.append({
            "f": f,
            "y": round(y, 4),
            "left": {"centerX": round((min(p[0] for p in left) + max(p[0] for p in left)) / 2, 4),
                     "halfWidth": round((max(p[0] for p in left) - min(p[0] for p in left)) / 2, 4),
                     "zFront": round(min(p[2] for p in left), 4),
                     "zBack": round(max(p[2] for p in left), 4)},
            "right": {"centerX": round((min(p[0] for p in right) + max(p[0] for p in right)) / 2, 4),
                      "halfWidth": round((max(p[0] for p in right) - min(p[0] for p in right)) / 2, 4),
                      "zFront": round(min(p[2] for p in right), 4),
                      "zBack": round(max(p[2] for p in right), 4)},
        })
    return rows


def morph_growth(gltf: dict, binary: bytes, mesh: dict, base: list[tuple[float, ...]], height: float) -> dict:
    """每个 morph 在各截面上的水平/垂直扩张量（米，端点 weight=1 时）。"""
    prim = mesh["primitives"][0]
    targets = prim.get("targets") or []
    out: dict[str, dict] = {}
    for idx, name in enumerate(MORPH_NAMES):
        if idx >= len(targets):
            continue
        deltas = read_accessor(gltf, binary, targets[idx]["POSITION"])
        if len(deltas) != len(base):
            continue
        moved = [tuple(base[i][c] + deltas[i][c] for c in range(3)) for i in range(len(base))]
        out[name] = {
            "bbox": {k: [round(v[0], 4), round(v[1], 4)] for k, v in bbox(moved).items()},
            "heightDelta": round(
                max(p[1] for p in moved) - max(p[1] for p in base), 4),
            "halfWidthDelta": round(
                max(abs(p[0]) for p in moved if abs(p[0]) < 0.30)
                - max(abs(p[0]) for p in base if abs(p[0]) < 0.30), 4),
        }
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    glb_path, out_path = Path(argv[1]), Path(argv[2])
    gltf, binary = load_glb(glb_path)
    body = mesh_by_name(gltf, "BodyClean")
    pos = read_accessor(gltf, binary, body["primitives"][0]["attributes"]["POSITION"])
    box = bbox(pos)
    height = box["y"][1] - box["y"][0]
    suit = mesh_by_name(gltf, "female_sportsuit01")
    suit_box = bbox(read_accessor(gltf, binary, suit["primitives"][0]["attributes"]["POSITION"]))

    result = {
        "source": glb_path.name,
        "note": "单位米；Y 向上，-Z 朝前；基础形态（未应用 morph）。由 scripts/analyze_avatar_geometry.py 生成。",
        "baseHeight": round(height, 4),
        "bbox": {k: [round(v[0], 4), round(v[1], 4)] for k, v in box.items()},
        "existingCloth": {
            "name": "female_sportsuit01",
            "bbox": {k: [round(v[0], 4), round(v[1], 4)] for k, v in suit_box.items()},
        },
        "torso": body_profile(pos, height),
        "arms": arm_profile(pos, height),
        "legs": leg_profile(pos, height),
        "morphGrowth": morph_growth(gltf, binary, body, pos, height),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"写入 {out_path}（{out_path.stat().st_size} 字节），人体高 {height:.3f} m")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
