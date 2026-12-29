#!/usr/bin/env python3
"""用本机 WoT Blitz 客户端自行导出坦克 `model.glb` / `collision.glb`（现役模型数据源，替代 BlitzKit）。

产物写到 `data/cache/local_models/<tank_id>/`，更新现役资产时再同步进 `data/cache/models/<tank_id>/`
（两目录逐辆逐字节一致，`scripts/export_asset_pack.py` 读后者）。

管线（与客户端加载方式一致，依据见各函数 docstring）：

  1. tank_id → 游戏模型名：读 `data/tanks.pb` 的 field1(tank_id) / field11(nation) /
     field32(游戏模型名)。field2 是 BlitzKit 的 slug（`m4a3e2`），**不能用于文件定位**——
     2026-09 前后 BlitzKit 把模型名从 field2 挪到了 field32。
  2. 权威路径：`3d/Tanks/Parameters/<nation>/<模型名>.yaml` 的 `resourcesPath.blitzModelPath`
     / `collisionMesh`；路径缺失或冲突时报错。
  3. 几何：`.sc2`（DAVA SceneFileV2 + KeyedArchive 实体树）+ 同名 `.scg`（SCPG PolygonGroup）。
     可视化顶点流 56B = 14 floats（pos/nrm/uv/tangent/binormal）；碰撞 32B = 8 floats，
     **末尾第 8 个 float 是装甲板号**。
  4. 材质：`rb.nmatname` → `.sc2` 的 NMaterial 节点，下钻 `configArchive_N`（皮肤变体，
     取 `configName=='Default'`）后沿 `parentMaterialKey` 继承链合并；材质名取继承链**根**。
  5. 贴图：`.tex` → `.dx11.dds.dvpl`，自写 BC1/2/3/5 解码（含 DAVA 把 BC5 装在 DXT5
     fourcc 里的情形，`pfFlags` bit31 置位）；编码 `image/webp`。

BlitzKit 契约要点（对照基准）：
  * 所有节点变换为 identity（姿态由前端运行时写矩阵）；**非姿态节点的静态变换烘进顶点**，
    见下 §静态变换与状态开关（2026-10-10 修正，与 BlitzKit 的有意分歧）；
  * mesh 挂在名为批次号（`0000`/`0001`）的子节点上；mesh 名恒为 `RenderBatch`；
  * 正常模型排除 `HP_*`、`*_crash_*`、`chassis_chassis_*`、`*lod<d>ummy*`。
    左右断带节点支持独立 `track_damage.glb`，也可用 `--embed-track-damage` 与车模共享资源。
  * 每个部件的 LOD0 批次里**丢弃 `Shadow_Material` 烘焙阴影**，再取剩余候选；
  * `collision.glb` 按**装甲板号连续 run** 切节点（命名 `<part>_armor_<N>`），与客户端三角序一致；
  * NaN 规范化为 `0x7fc00000`；索引按最大索引自适应 uint16/uint32。

静态变换与状态开关（2026-10-10）——两条**超出 BlitzKit 契约**的修正，依据均来自客户端数据：

  * **静态变换烘进顶点**：客户端渲染施加每个实体的 TransformComponent（祖先累乘；`.sc2`
    里 `tc.world*` 是客户端已烘好的同值）。除**运行期姿态节点**外，把累计静态变换烘进
    POSITION/NORMAL 两段（GLB 节点仍全 identity，消费方零改动）。姿态节点 =
    `hull` / `turret_NN` / `gun_NN` / `gun_NN_mask` / `chassis_*`（tank 组件每帧写矩阵
    覆盖其作者变换）。**实证**：Pershing 的 `gun_01` 作者变换 = `[0,0,0.4779]`，而其原始
    顶点已对齐炮盾中心（碰撞 gun 盒 + gun 原点 == 视觉 bbox）——施加反而把炮管抬穿炮盾
    顶 0.46 m；Rhm.Pzw.（28689）的 `gun_01_mask_cap` 反向：自身 local=0、`world=[0,1.855,
    2.278]≠0`，不施加就贴在车底地面（用户在装甲查看器看到的正是这块）。**场景根**
    （车体锚点/scene placement）同样不烘：视觉、碰撞与 `models.pb` 原点同处"根前"空间
    （M-5-Y 根 +0.8207 y，turret 原点仍与原始炮塔 bbox 中心对齐），烘根会把三者拆散。
    判据用**局部 TRS 累乘**而非 `world*` 直取：`world*` 含姿态祖先的作者残值，而运行期
    覆盖的正是那些节点——装饰件相对的是"被覆盖后"的父帧。
  * **StateSwitcher 容器按初始态过滤**：容器（`state_entity_NN`、`*_hide_elements_switch`
    等）的 `ssc.activeState` 索引 `ssc.stateN` 名对应的子实体，**默认 scene 只挂这个激活态**；
    **越界（-1）= 默认 scene 关闭整个容器**。`hide_elements` 的非激活子实体**不丢**：它们
    构建到备用 glTF scene **`wotb_inactive_states`**（scene index 1），默认 scene 不引用，
    标准查看器只加载 `gltf.scene`（index 0）⇒ 默认不显示；数据仍完整保留在 GLB 里，供
    后续传奇涂装/状态切换使用（节点带 `extras.wotb.hideElementsState` / `defaultVisible`）。
    10625 的 `turret_01_nc_skin` 就是这套隐藏形态：`ScenarioSkinSwitch_turret_01` 脚本在
    皮肤激活时对主体 `turret_01_nc` 做 `SetRotation(-6.5°)/SetTranslation(0,-0.16,0.146)`；
    它是传奇涂装的部分组件（还缺其它部分），默认隐藏即可，不能和默认态同屏。
    不滤默认 scene 会让开/闭两套形态叠加（Oth92_JagdPantherII_Titan 的护盾），或让
    10625 出现第二座倾斜炮塔。
    碰撞场景的 `*_state_NN` 变体**不在**此列：碰撞 `.sc2` 不带 StateSwitcher，初始态不可
    判定（详见 docs/local-model-export.md §静态变换）。

贴图槽位口径（`--texture-mode`）：
  * `semantic`（缺省，推荐）：按 PBR 语义正确装配——
    baseColor←`baseColorMap`（老式车退 `albedo`）、normal←`baseNormalMap`（老式车退 `normalmap`，
    BC5 双通道重建 z）、metallicRoughness←`baseRMMap`（**搬通道**：ch0→G 粗糙度、ch1→B 金属度；
    glTF 采样 G/B，原样返回会把金属度当粗糙度）、occlusion←`miscMap.R`；
  * `none`：不导出贴图（只比几何时用，最快）。
  注：**不提供"复刻 BlitzKit 指派"的口径**——其指派在 PBR 语义上不成立，且逐通道实测与
  报告 B §3.3 的描述也**不符**（BK 的 normal 实为 legacy `normalmap`、MR.G 实为 `baseRMMap.ch0`、
  occlusion 与我们同为 `miscMap.R`），复刻只会误导；见 docs/local-model-export.md §4。`

用法：
    python tools/export_tank_glb.py --tank 9489 --tank 7169      # 指定若干 tank_id
    python tools/export_tank_glb.py --all                        # 全量 735 辆
    python tools/export_tank_glb.py --all --texture-mode none --jobs 8
    python tools/export_tank_glb.py --list                       # 列出 tank_id → 模型名

进度：原子更新 `<out>/_export_status.json`（total/done/failed/finished/results），
与 `tools/export_map_glb.py` 同一约定。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import math
import os
import pathlib
import re
import struct
import sys
import time

import numpy as np

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOLS_DIR / "wotbtools"))

from common_io import write_status  # noqa: E402
from dlc_packs import client_path  # noqa: E402
from forward_material import forward_material  # noqa: E402
from glb_buffer_views import append_view  # noqa: E402
from wotb_sc2 import Sc2ParseError, decode_dvpl, decode_bytes, read_sc2  # noqa: E402
from wotb_scg import read_scg  # noqa: E402

try:
    import imagecodecs
except ImportError:  # 贴图解码需要
    imagecodecs = None

try:
    from PIL import Image
except ImportError:
    Image = None

# 客户端 Data 目录：与 src/wargaming/game_extract.rs 的 DEFAULT_GAME_DIRS 保持同一组
GAME_DIR_CANDIDATES = [
    "D:/SteamLibrary/steamapps/common/World of Tanks Blitz/Data",
    "C:/Program Files (x86)/Steam/steamapps/common/World of Tanks Blitz/Data",
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/World of Tanks Blitz/Data",
    "/mnt/d/SteamLibrary/steamapps/common/World of Tanks Blitz/Data",
]

def default_game_data() -> pathlib.Path:
    for c in GAME_DIR_CANDIDATES:
        p = pathlib.Path(c)
        if p.is_dir():
            return p
    return pathlib.Path(GAME_DIR_CANDIDATES[0])


# ---------------------------------------------------------------------------
# protobuf：tank_id → 游戏模型名（field32）
# ---------------------------------------------------------------------------
def _pb_varint(b: bytes, i: int) -> tuple[int, int]:
    r = 0
    s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, i
        s += 7


def _pb_fields(b: bytes) -> list[tuple[int, int, object]]:
    i = 0
    out: list[tuple[int, int, object]] = []
    while i < len(b):
        key, i = _pb_varint(b, i)
        fn, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _pb_varint(b, i)
            out.append((fn, wt, v))
        elif wt == 2:
            ln, i = _pb_varint(b, i)
            out.append((fn, wt, b[i:i + ln]))
            i += ln
        elif wt == 5:
            out.append((fn, wt, struct.unpack_from("<f", b, i)[0]))
            i += 4
        elif wt == 1:
            out.append((fn, wt, b[i:i + 8]))
            i += 8
        else:
            raise ValueError(f"unsupported wire type {wt}")
    return out


def read_tank_table(pb_path: pathlib.Path) -> dict[int, dict]:
    """`data/tanks.pb` → {tank_id: {nation, stem, slug}}。stem 即游戏模型名（field32）。"""
    buf = pb_path.read_bytes()
    table: dict[int, dict] = {}
    for fn, wt, v in _pb_fields(buf):
        if fn != 1 or wt != 2:
            continue
        entry = _pb_fields(v)
        tid = next((x[2] for x in entry if x[0] == 1 and x[1] == 0), None)
        main = next((x[2] for x in entry if x[0] == 2 and x[1] == 2), None)
        if tid is None or main is None:
            continue
        nation = stem = slug = ""
        for f2, w2, v2 in _pb_fields(main):
            if f2 == 11 and w2 == 2:
                nation = v2.decode("utf-8", "replace")
            elif f2 == 32 and w2 == 2:
                stem = v2.decode("utf-8", "replace")
            elif f2 == 2 and w2 == 2:
                slug = v2.decode("utf-8", "replace")
        table[int(tid)] = {"nation": nation, "stem": stem or slug, "slug": slug}
    return table


# ---------------------------------------------------------------------------
# DAVA / DDS 解码
# ---------------------------------------------------------------------------
BC_BLOCK = {1: 8, 2: 16, 3: 16, 4: 8, 5: 16}
DXGI_TO_BCN = {70: 1, 71: 1, 72: 1, 73: 2, 74: 2, 75: 2, 76: 3, 77: 3, 78: 3,
               79: 4, 80: 4, 81: 4, 82: 5, 83: 5, 84: 5}
FOURCC_TO_BCN = {"DXT1": 1, "DXT3": 2, "DXT5": 3}


def decode_dds(d: bytes, max_dim: int = 0, *, level: int = 0):
    """DDS → (RGB/RGBA ndarray, 格式标签)。覆盖 DX10 头 / 真 DXTn / DAVA 的 DXT5-包-BC5。"""
    if Image is None or imagecodecs is None or len(d) < 128 or d[:4] != b"DDS ":
        return None, "no-decoder"
    h = struct.unpack_from("<I", d, 12)[0]
    w = struct.unpack_from("<I", d, 16)[0]
    flags, = struct.unpack_from("<I", d, 8)
    mip_count, = struct.unpack_from("<I", d, 28)
    if not w or not h or level < 0 or (level > 0 and (
            not flags & 0x20000 or level >= mip_count or level >= max(w, h).bit_length())):
        return None, "invalid-mip-level"
    pf_flags = struct.unpack_from("<I", d, 80)[0]
    fourcc = d[84:88].decode("latin1")
    off, tag = 128, fourcc
    if fourcc == "DX10":
        # DDS 头在 4 字节 magic 之后，dwFourCC 标准绝对偏移本就是 84：DX10 的 dxgiFormat
        # 落在 128、像素落在 148——全是标准偏移，无任何 DAVA 偏移（同 export_map_glb decode_dds）。
        # 保留 (124, 144) 兜底只为容忍非标准写入方。
        bcn = None
        for dxgi_off, doff in ((128, 148), (124, 144)):
            if len(d) < doff:
                continue
            val = struct.unpack_from("<I", d, dxgi_off)[0]
            if val in DXGI_TO_BCN:
                bcn, off, tag = DXGI_TO_BCN[val], doff, f"DX10/dxgi{val}"
                break
    else:
        bcn = FOURCC_TO_BCN.get(fourcc)
        if bcn == 3 and (pf_flags & 0x80000000):
            # DAVA 的双通道数据是**标准 DXT5（BC3）容器**，不是 BC5：alpha 块存第一个通道、
            # BC1 色块的 G 存第二个通道，R≡255 / B≡0 是占位。旧实现改按 BC5 解（把 BC1 块
            # 当 BC5 的绿块），ch1 得到的是索引噪声——实测 corr(BC5.ch1, 真值) ≈ −0.0x，
            # 而 corr(BC3.G, 真值) = +0.98~+0.99；法线 x²+y²≤1 占比 **0.988（BC3）vs
            # 0.673（BC5）**（1180 对 legacy/wrapped 全量实测）。
            # 故按 BC3 解，随后**重排成旧代码期望的布局**（ch0←alpha、ch1←BC1.G、B=0），
            # 使下游 `_prep_texture` 的法线重建与 RM 通道搬运无需改动；标签改名同时让那段
            # "误判该格式没有 Y 通道 → 丢弃文件数据 → 回退 legacy / 拍平 Y" 的绕行自动失效。
            tag = "DXT5nm"
    if bcn is None:
        return None, "unsupported"
    for _ in range(level):
        off += ((w + 3) // 4) * ((h + 3) // 4) * BC_BLOCK[bcn]
        w, h = max(1, w // 2), max(1, h // 2)
    padded_w, padded_h = ((w + 3) // 4) * 4, ((h + 3) // 4) * 4
    need = (padded_w // 4) * (padded_h // 4) * BC_BLOCK[bcn]
    if off + need > len(d):
        return None, "short"
    ncomp = 2 if bcn == 5 else (1 if bcn == 4 else 4)
    try:
        arr = np.asarray(imagecodecs.bcn_decode(
            d[off:off + need], bcn, shape=(padded_h, padded_w, ncomp)))
    except Exception:
        return None, "decode-fail"
    arr = arr.reshape(padded_h, padded_w, ncomp)[:h, :w]
    if tag == "DXT5nm":
        # 双通道布局重排（见上）：BC3 解出的 alpha=第一通道、G=第二通道 → 落位 ch0/ch1
        arr = np.dstack([arr[..., 3], arr[..., 1], np.zeros_like(arr[..., 0]),
                         np.full_like(arr[..., 0], 255)])
    elif ncomp == 2:  # BC5：R/G 双通道
        arr = np.dstack([arr[..., 0], arr[..., 1], np.zeros_like(arr[..., 0]),
                         np.full_like(arr[..., 0], 255)])
    elif ncomp == 1:
        arr = np.dstack([arr[..., 0]] * 3 + [np.full_like(arr[..., 0], 255)])
    out = arr.astype(np.uint8)
    if max_dim and max(w, h) > max_dim:
        img = Image.fromarray(out, "RGBA")
        img.thumbnail((max_dim, max_dim), Image.LANCZOS)
        out = np.asarray(img)
    return out, tag


# ---------------------------------------------------------------------------
# sc2 / 几何
# ---------------------------------------------------------------------------
def ka_id(v):
    """KeyedArchive 的 #id（int 或 $bytes）→ int。"""
    if isinstance(v, int):
        return v
    if isinstance(v, dict) and isinstance(v.get("$bytes"), str):
        return int.from_bytes(bytes.fromhex(v["$bytes"])[:8], "little", signed=False)
    return None


def entity_components(e: dict) -> dict:
    return {c.get("comp.typename"): c for c in (e.get("components") or {}).values()
            if isinstance(c, dict)}


def nested(container: dict) -> list[dict]:
    return [e for e in (container.get("#hierarchy") or []) if isinstance(e, dict)]


def switch_placeholder(entity: dict) -> bool:
    components = entity.get("components")
    return (entity.get("##name") == "Entity" and not entity.get("#hierarchy")
            and isinstance(components, dict) and components.get("count") == 1
            and len(components) == 2 and set(entity_components(entity)) == {"TransformComponent"})


# 顶点布局：SCG 交错顶点的 vertexFormat 位掩码 → 各功能位的字节数（7 种格式实测反推，
# bit 求和 == stride）。positions/normal 恒在 floats 0:6；**UV0 的偏移随格式变化**——
# bits{0,1} → 24B（UV 在 float 6:8，如 E-100）；bits{0,1,2} → 28B（UV 在 float 7:9，
# 中间那个 4 字节通道实测是 NaN，如 P44_Pantera）。硬编码 6:8 会整列错位。
# DAVA 顶点位表（权威来源：dava.engine RenderBase.h `EVF_*` :158-177 + `GetVertexSize`
# :213-261）。此前 bit9/10/12/13 写成 16/8/12/16（四位全错）、并缺 11/14/15/16-19。
# 与 export_map_glb.py 的同名表保持逐项一致。
VERTEX_LAYOUT_BITS = {0: 12, 1: 12, 2: 4, 3: 8, 4: 8, 5: 8, 6: 8, 7: 12, 8: 12,
                      9: 4, 10: 16, 11: 12, 12: 4, 13: 8, 14: 16, 15: 16,
                      16: 12, 17: 12, 18: 12, 19: 12}
# UV 集对应的 vertexFormat 位（0/1/2 是位置/法线/一个 4 字节通道，UV 从 bit3 起每集 8 字节）
UV_BITS = (3, 4, 5)


def vertex_offsets(vertex_format: int) -> dict[int, int] | None:
    offsets = {}
    offset = 0
    for bit in range(20):
        if not (vertex_format >> bit) & 1:
            continue
        size = VERTEX_LAYOUT_BITS.get(bit)
        if size is None:
            return None
        offsets[bit] = offset
        offset += size
    return offsets


class Geometry:
    """SCPG：datasource id → 顶点/索引/UV。"""

    def __init__(self, scg_path: pathlib.Path):
        g = read_scg(decode_dvpl(scg_path.read_bytes()))
        self.groups = {ka_id(p["#id"]): p for p in g["polygonGroups"]}

    def verts(self, ds: int) -> np.ndarray:
        p = self.groups[ds]
        raw = decode_bytes(p["vertices"])
        return np.frombuffer(raw, dtype="<f4").reshape(p["vertexCount"], -1)

    def indices(self, ds: int) -> list[int]:
        p = self.groups[ds]
        raw = decode_bytes(p["indices"])
        return list(np.frombuffer(raw, dtype="<H" if p["indexFormat"] == 0 else "<I"))

    def uv_sets(self, ds: int) -> list[np.ndarray | None]:
        """按 vertexFormat 推导出的**全部 UV 集**：[UV0, UV1, UV2]，缺失位为 None。

        偏移由格式位确定性给出（UV 集从 bit3 起、每集 8 字节），正常直接采信；唯一要防的是
        少数格式高位语义不同导致落点跑进别的通道，那时该列会整列非有限值。不要加"数值幅度
        上限"守卫——UV 平铺会合法地超过 1（实测有 89.9），也不要求全有限（实测有网格 UV0 含
        NaN，后续 canon_nan 规范化）。

        BlitzKit 会把这些集分别导成 TEXCOORD_0/1/2（实测 139 辆有 UV1、18 辆有 UV2），
        只导 UV0 会在这批车上少 accessor。
        """
        p = self.groups[ds]
        vf, vc = p.get("vertexFormat"), p.get("vertexCount")
        raw = decode_bytes(p.get("vertices"))
        if not isinstance(vf, int) or not isinstance(vc, int) or vc <= 0 or raw is None:
            return [None, None, None]
        stride, rem = divmod(len(raw), vc)
        if rem or stride < 12:
            return [None, None, None]
        low = 0
        for b in (0, 1, 2):  # 低于 UV 位的功能位累计偏移
            if vf >> b & 1:
                sz = VERTEX_LAYOUT_BITS.get(b)
                if sz is None:
                    return [None, None, None]
                low += sz
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(vc, stride).view("<f4")
        out: list[np.ndarray | None] = []
        off_bytes = low
        for i, bit in enumerate(UV_BITS):
            if not (vf >> bit) & 1:
                out.append(None)
                continue
            off = off_bytes // 4
            if (off + 2) * 4 > stride or off_bytes + 8 > stride:
                out.append(None)
            else:
                uv = arr[:, off:off + 2]
                out.append(uv if np.isfinite(uv).mean() >= 0.5 else None)
            off_bytes += VERTEX_LAYOUT_BITS[bit]
        return (out + [None, None, None])[:3]

    def skin(self, ds: int) -> tuple[np.ndarray, np.ndarray] | None:
        """SCG 逐顶点 JOINTS_0/WEIGHTS_0（硬蒙皮或 4 权重）。

        Vertex joint indices are indices into the batch's `targetsData` array
        (see RenderObject/SkinnedMesh), not direct skeleton indices; callers
        must resolve them through that batch list before writing the skin.
        """
        return decode_skin_vertices(self.groups[ds])

    def uvs(self, ds: int) -> np.ndarray | None:
        """UV0（兼容旧调用）。"""
        return self.uv_sets(ds)[0]


def decode_skin_vertices(p: dict) -> tuple[np.ndarray, np.ndarray] | None:
    """Decode a PolygonGroup joint channel and its weights in batch slot order."""
    vf, vc = p.get("vertexFormat"), p.get("vertexCount")
    raw = decode_bytes(p.get("vertices"))
    if not (isinstance(vf, int) and isinstance(vc, int) and vc > 0 and raw):
        return None
    offsets = vertex_offsets(vf)
    if offsets is None:
        return None
    stride, rem = divmod(len(raw), vc)
    if rem or stride < 4:
        return None
    hard = offsets.get(9)
    joints_off = offsets.get(14)
    weights_off = offsets.get(15)
    if hard is not None and joints_off is None:
        if hard + 4 > stride:
            return None
        arr = np.frombuffer(raw, dtype="<f4", count=vc * stride // 4).reshape(vc, stride // 4)
        index = np.rint(arr[:, hard // 4]).astype(np.int64)
        if np.any(index < 0):
            return None
        joints = np.zeros((vc, 4), dtype=np.uint16)
        weights = np.zeros((vc, 4), dtype=np.float32)
        joints[:, 0] = index
        weights[:, 0] = 1.0
        return joints, weights
    if joints_off is None or weights_off is None:
        return None
    if joints_off + 16 > stride or weights_off + 16 > stride:
        return None
    arr = np.frombuffer(raw, dtype="<f4", count=vc * stride // 4).reshape(vc, stride // 4)
    joints_f = arr[:, joints_off // 4:joints_off // 4 + 4]
    weights = arr[:, weights_off // 4:weights_off // 4 + 4].astype(np.float32)
    if not np.all(np.isfinite(joints_f)) or not np.all(np.isfinite(weights)):
        return None
    joints_i = np.rint(joints_f).astype(np.int64)
    if np.any(joints_i < 0) or np.any(joints_i > 65535):
        return None
    # SCG weights are stored as float32 and some authored vertices land
    # slightly off 1.0 (Ghost: 0.961..1.0000001, plus a few 0.5 seam
    # vertices). A non-unit sum makes the client's four additive joint
    # contributions collapse the vertex, and an unskinned fallback leaves
    # the whole batch static. Normalize positive sums uniformly; zero-sum
    # vertices remain invalid.
    if np.any(weights < 0):
        return None
    sums = weights.sum(axis=1)
    if np.any(sums <= 1e-6):
        return None
    if not np.allclose(sums, 1.0, rtol=0, atol=1e-4):
        weights = weights / sums[:, None]
    return joints_i.astype(np.uint16), weights


class MaterialLib:
    """NMaterial 库：选择命名配置后沿 parentMaterialKey 合并。"""

    def __init__(self, scene: dict, preset: str = "Default"):
        self.preset = preset
        self.by_id = {}
        for n in scene.get("#dataNodes") or []:
            if isinstance(n, dict) and n.get("##name") == "NMaterial":
                i = ka_id(n.get("#id"))
                if i is not None:
                    self.by_id[i] = n
        self._cache: dict[int, dict] = {}

    def _flatten(self, node: dict) -> dict:
        inst = dict(node)
        if inst.get("configCount"):
            cfgs = [inst.get(f"configArchive_{k}") for k in range(inst["configCount"])]
            cfgs = [c for c in cfgs if isinstance(c, dict)]
            pick = next((c for c in cfgs if c.get("configName") == self.preset), None)
            if pick is None:
                pick = next((c for c in cfgs if c.get("configName") == "Default"),
                            cfgs[0] if cfgs and self.preset == "Default" else None)
            if pick:
                inst["textures"] = pick.get("textures") or {}
                inst["properties"] = pick.get("properties") or {}
                inst["flags"] = pick.get("flags") or {}
                if "enabledPresets" in pick:
                    inst["enabledPresets"] = pick["enabledPresets"]
                if "fxName" in pick:
                    inst["fxName"] = pick["fxName"]
                # customCullMode 可能只在皮肤变体里（`F34_ARL_V39_BP_flag_R_mtr`、`It115_Rinoceronte_mtr` 等）
                if "customCullMode" in pick:
                    inst["customCullMode"] = pick["customCullMode"]
        return inst

    def resolve(self, mid: int | None) -> dict:
        if mid is None:
            return {}
        if mid in self._cache:
            return self._cache[mid]
        out = {"textures": {}, "properties": {}, "flags": {}, "uvProperties": {}, "presets": {},
               "materialName": None, "customCullMode": None}
        seen, cur = set(), mid
        while isinstance(cur, int) and cur not in seen:
            seen.add(cur)
            node = self.by_id.get(cur)
            if node is None:
                break
            inst = self._flatten(node)
            for key, value in (inst.get("flags") or {}).items():
                out["flags"].setdefault(key, value)
            for key, value in (inst.get("enabledPresets") or {}).items():
                out["presets"].setdefault(key, value)
            for key in ("texture0Shift", "tex0ShiftPerSecond", "flatColor"):
                if key in (inst.get("properties") or {}):
                    out["uvProperties"].setdefault(key, inst["properties"][key])
            if inst.get("fxName"):
                out.setdefault("fxName", inst["fxName"])
            out["textures"].update(inst.get("textures") or {})
            out["properties"].update(inst.get("properties") or {})
            if inst.get("materialName"):  # 名字取继承链根（BlitzKit 口径）
                out["materialName"] = inst["materialName"]
            # 子材质优先（继承链由近到远），只在未取值时填
            if out["customCullMode"] is None and inst.get("customCullMode") is not None:
                out["customCullMode"] = inst["customCullMode"]
            cur = node.get("parentMaterialKey") if isinstance(node.get("parentMaterialKey"), int) else None
        self._cache[mid] = out
        return out


def prop_floats(mat: dict, key: str, default=(0.0,)) -> tuple:
    v = (mat.get("properties") or {}).get(key)
    if not (isinstance(v, dict) and isinstance(v.get("$bytes"), str)):
        return tuple(default)
    b = bytes.fromhex(v["$bytes"])
    n = min(4, (len(b) - 5) // 4) if len(b) >= 9 else 0
    if n <= 0:
        return tuple(default)
    return struct.unpack_from(f"<{n}f", b, 5) + tuple(default)[n:]


def native_ambient_attenuation(material: dict) -> dict | None:
    if not (material.get("flags") or {}).get("AMBIENT_ATTENUATION_BOX"):
        return None
    dimensions = {name: list(prop_floats(material, property_name, (0.0, 0.0, 0.0))[:3])
                  for name, property_name in (("center", "attenuationBoxPosition"),
                                              ("halfSize", "attenuationBoxHalfSize"),
                                              ("smoothness", "attenuationBoxSmoothness"))}
    if not all(np.isfinite(v) for value in dimensions.values() for v in value):
        raise ValueError("Non-finite ambient attenuation box")
    return dimensions


def native_texture_scroll(material: dict) -> dict | None:
    flags = material.get("flags") or {}
    textured = material.get("fxName") == "~res:/Materials/Textured.material"
    presets = material.get("presets") or {}
    additive = textured and presets.get("AlphaBlendAdditive")
    angle = textured and (additive or presets.get("AlphaBlend")) and flags.get("BLEND_BY_ANGLE")
    if not flags.get("TEXTURE0_ANIMATION_SHIFT") and not additive and not angle:
        return None
    values = {"properties": material["uvProperties"]}
    motion = {"speed": list(prop_floats(values, "tex0ShiftPerSecond", (0.0, 0.0))[:2])
              if flags.get("TEXTURE0_ANIMATION_SHIFT") else [0.0, 0.0],
              "offset": list(prop_floats(values, "texture0Shift", (0.0, 0.0))[:2])
              if flags.get("TEXTURE0_SHIFT_ENABLED") else [0.0, 0.0]}
    if additive:
        motion["additiveTint"] = list(prop_floats(values, "flatColor", (1.0, 1.0, 1.0, 1.0))[:4]
                                      if flags.get("FLATCOLOR") else (1.0, 1.0, 1.0, 1.0))
    if angle:
        motion["angleBlend"] = [*prop_floats(material, "angleBlendBounds", (0.0, 1.0)),
                                prop_floats(material, "angleBlendInversion", (0.0,))[0],
                                prop_floats(material, "angleBlendPower", (1.0,))[0]]
    return motion


# ---------------------------------------------------------------------------
# GLB 写入
# ---------------------------------------------------------------------------
def canon_nan(a: np.ndarray) -> np.ndarray:
    """任意 NaN 位型 → 规范 quiet NaN 0x7fc00000（BlitzKit 的 JS 管线口径）。

    客户端源数据里确实存在 0xffc00000（E-100.scg 54 处），不规范化会与目标逐字节不等。
    """
    f = np.asarray(a, dtype="<f4")
    bits = f.view("<u4").copy()
    exp_full = (bits & 0x7F800000) == 0x7F800000
    mant_nonzero = (bits & 0x007FFFFF) != 0
    mask = exp_full & mant_nonzero
    if mask.any():
        bits[mask] = 0x7FC00000
    return bits.view("<f4")


class Glb:
    """最小 GLB 2.0 写入器：identity 变换、单一 buffer、可共享顶点 accessor。"""

    def __init__(self, *, share_payloads: bool = False):
        self.buf = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []
        self.meshes: list[dict] = []
        self.materials: list[dict] = []
        self.images: list[dict] = []
        self.textures: list[dict] = []
        self.samplers = [{"wrapS": 10497, "wrapT": 10497, "magFilter": 9729, "minFilter": 9987}]
        self.nodes: list[dict] = []
        self.animations: list[dict] = []
        self.skins: list[dict] = []
        self._img_key: dict = {}
        self._attr_key: dict = {}
        self._payload_views: dict | None = {} if share_payloads else None
        self._shared_rows: dict | None = {} if share_payloads else None

    def add_resource(self, entries: list[dict], entry: dict) -> int:
        if self._shared_rows is not None:
            cache = self._shared_rows.setdefault(id(entries), {})
            key = json.dumps(entry, separators=(",", ":"), sort_keys=True)
            if key in cache:
                return cache[key]
            cache[key] = len(entries)
        entries.append(entry)
        return len(entries) - 1

    def preview_scene(self, roots: list[int], extras: dict | None, first_animation: int) -> dict:
        return {**({"nodes": roots} if roots else {}), "extras": {**(extras or {}),
                "wotbPreviewAnimations": list(range(first_animation, len(self.animations)))}}

    def _view(self, payload: bytes, *, role: str = "accessor") -> int:
        return append_view(self.buf, self.views, payload, cache=self._payload_views, role=role)

    def image(self, key, data: bytes, mime: str) -> int:
        if key in self._img_key:
            return self._img_key[key]
        v = self._view(data, role="image")
        self.images.append({"bufferView": v, "mimeType": mime})
        self.textures.append({"source": len(self.images) - 1, "sampler": 0})
        self._img_key[key] = len(self.images) - 1
        return len(self.images) - 1

    def mesh(self, pos: np.ndarray, nrm, uvs, idx: list[int], material, share_key=None,
             joints=None, weights=None,
             extra_attrs: dict[str, tuple[bytes, int, str, bool]] | None = None) -> int:
        """`uvs`：UV 集列表（[UV0, UV1, UV2]，元素可为 None），按序写成 TEXCOORD_0/1/2。

        `joints/weights` 为逐顶点 4 分量蒙皮数据；写入 JOINTS_0/WEIGHTS_0。
        `extra_attrs`：`{attr_name: (bytes, componentType, type, normalized)}`；在
        `add_resource(self.meshes, ...)` 前并入 `attributes`，避免原地污染共享 mesh。
        """
        attrs = dict(self._attr_key[share_key]) if (share_key is not None and share_key in self._attr_key) else {}
        if not attrs:
            p = canon_nan(pos)
            pv = self._view(p.astype("<f4").tobytes(), role="vertex")
            attrs["POSITION"] = self.add_resource(self.accessors, {"bufferView": pv, "componentType": 5126, "count": len(p),
                                   "type": "VEC3", "min": p.min(0).tolist(), "max": p.max(0).tolist()})
            if nrm is not None:
                n = canon_nan(nrm)
                nv = self._view(n.astype("<f4").tobytes(), role="vertex")
                attrs["NORMAL"] = self.add_resource(self.accessors, {"bufferView": nv, "componentType": 5126, "count": len(n), "type": "VEC3"})
            for i, uv in enumerate(uvs or ()):
                if uv is None:
                    continue
                uv = canon_nan(np.asarray(uv, dtype="<f4"))
                vv = self._view(uv.tobytes(), role="vertex")
                attrs[f"TEXCOORD_{i}"] = self.add_resource(self.accessors, {"bufferView": vv, "componentType": 5126, "count": len(uv), "type": "VEC2"})
            if joints is not None or weights is not None:
                if joints is None or weights is None:
                    raise ValueError("Skin mesh needs both joints and weights")
                j_raw = np.asarray(joints)
                w = np.asarray(weights, dtype="<f4")
                if j_raw.shape != w.shape or j_raw.ndim != 2 or j_raw.shape[1] != 4 or len(j_raw) != len(pos):
                    raise ValueError("Invalid skin attribute shape")
                if not np.issubdtype(j_raw.dtype, np.integer) or (
                        j_raw.size and (int(j_raw.min()) < 0 or int(j_raw.max()) > 65535)):
                    raise ValueError("Skin joint index out of range")
                if j_raw.size and int(j_raw.max()) >= 256:
                    j = j_raw.astype("<u2")
                    j_ctype = 5123
                else:
                    j = j_raw.astype(np.uint8)
                    j_ctype = 5121
                jv = self._view(j.tobytes(), role="vertex")
                attrs["JOINTS_0"] = self.add_resource(self.accessors, {"bufferView": jv, "componentType": j_ctype,
                                       "count": len(j), "type": "VEC4"})
                wv = self._view(w.tobytes(), role="vertex")
                attrs["WEIGHTS_0"] = self.add_resource(self.accessors, {"bufferView": wv, "componentType": 5126,
                                       "count": len(w), "type": "VEC4"})
            if share_key is not None:
                self._attr_key[share_key] = dict(attrs)
        if extra_attrs:
            vertex_count = len(pos)
            for attr_name, (raw_bytes, comp_type, acc_type, normalized) in extra_attrs.items():
                view = self._view(raw_bytes, role="vertex")
                acc = {"bufferView": view, "componentType": comp_type,
                       "count": vertex_count, "type": acc_type}
                if normalized:
                    acc["normalized"] = True
                attrs[attr_name] = self.add_resource(self.accessors, acc)
        # 索引按最大索引自适应（BlitzKit/glTF-Transform 产 uint16）
        dtype, ctype = ("<u2", 5123) if (idx and max(idx) < 65536) else ("<u4", 5125)
        iv = self._view(np.asarray(idx, dtype=dtype).tobytes(), role="indices")
        indices = self.add_resource(self.accessors, {
            "bufferView": iv, "componentType": ctype, "count": len(idx), "type": "SCALAR"})
        prim = {"attributes": attrs, "indices": indices, "mode": 4}
        if material is not None:
            prim["material"] = material
        return self.add_resource(self.meshes, {"primitives": [prim], "name": "RenderBatch"})

    def skin(self, joints: list[int], inverse_bind, skeleton: int | None = None) -> int:
        """Create a glTF skin. inverse_bind is one column-major MAT4 per joint."""
        bind = np.asarray(inverse_bind, dtype="<f4")
        if bind.ndim != 2 or bind.shape[1] != 16 or len(bind) != len(joints):
            raise ValueError("Invalid inverse bind matrices")
        view = self._view(bind.tobytes(), role="inverse-bind")
        bind_accessor = self.add_resource(self.accessors, {"bufferView": view, "componentType": 5126,
                                          "count": len(bind), "type": "MAT4"})
        entry = {"joints": list(joints), "inverseBindMatrices": bind_accessor}
        if skeleton is not None:
            entry["skeleton"] = skeleton
        self.skins.append(entry)
        return len(self.skins) - 1

    def node(self, name: str, mesh=None, children=None) -> int:
        n = {"name": name}
        if mesh is not None:
            n["mesh"] = mesh
        if children:
            n["children"] = children
        self.nodes.append(n)
        return len(self.nodes) - 1

    def finish(self, roots: list[int], generator: str,
               alt_roots: list[int] | None = None, *, scene_extras: dict | None = None,
               preview_scenes: list[dict] | None = None) -> bytes:
        scenes = preview_scenes if preview_scenes is not None else [{"nodes": roots} if roots else {}]
        if scene_extras:
            scenes[0]["extras"] = scene_extras
        if alt_roots:
            # 非激活 hide_elements 形态的备用 scene：默认 scene（index 0）不含它们，
            # 标准查看器只加载 gltf.scene → 默认不显示；数据仍在 GLB 里。
            scenes.append({"name": "wotb_inactive_states", "nodes": alt_roots,
                           "extras": {"wotb": {"role": "inactive_hide_elements",
                                               "defaultVisible": False}}})
        gltf = {"asset": {"version": "2.0", "generator": generator}, "scene": 0, "scenes": scenes}
        for key, entries in (("nodes", self.nodes), ("meshes", self.meshes), ("accessors", self.accessors),
                             ("bufferViews", self.views)):
            if entries:
                gltf[key] = entries
        if self.buf:
            gltf["buffers"] = [{"byteLength": len(self.buf)}]
        if self.materials:
            gltf["materials"] = self.materials
            extensions = {name for material in self.materials for name in material.get("extensions", {})}
            if extensions:
                gltf["extensionsUsed"] = sorted(extensions)
        if self.animations:
            gltf["animations"] = self.animations
        if self.skins:
            gltf["skins"] = self.skins
        if self.textures:
            gltf["textures"] = self.textures
            gltf["images"] = self.images
            gltf["samplers"] = self.samplers
        js = json.dumps(gltf, separators=(",", ":")).encode()
        while len(js) % 4:
            js += b" "
        bn = bytes(self.buf)
        while len(bn) % 4:
            bn += b"\x00"
        if preview_scenes is not None and not bn:
            return struct.pack("<IIIII", 0x46546C67, 2, 20 + len(js), len(js), 0x4E4F534A) + js
        total = 12 + 8 + len(js) + 8 + len(bn)
        return (struct.pack("<III", 0x46546C67, 2, total)
                + struct.pack("<II", len(js), 0x4E4F534A) + js
                + struct.pack("<II", len(bn), 0x004E4942) + bn)


# ---------------------------------------------------------------------------
# 贴图
# ---------------------------------------------------------------------------
# 贴图槽位解析：`--texture-mode semantic` 按 PBR 语义正确装配（推荐）。
#  * 新式车（306 辆）：材质内联 `configArchive_N.textures` 有 baseColorMap / baseNormalMap /
#    baseRMMap / miscMap 四个 PBR 槽；
#  * 老式车（429 辆）：内联槽名是 **legacy 的 `albedo` / `normalmap`**（无 RM/MISC），
#    缺内联时再走命名约定 `3d/Tanks/<Nation>/images/<材质名去 _mtr>`（`T_34_mtr` → `images/T-34`、
#    `T_34_track_mtr` → `images/T-34_track`），后缀 `_NM` 法线、`_RM`/`_MISC`/`_MASK`。
#
# 关于 `--texture-mode blitzkit`（复刻 BlitzKit 现行指派）—— **已移除**：其指派在 PBR 语义上
# 不成立，且逐通道实测（E-100 / `E_100_mtr`）显示报告 B §3.3 的描述也不准：BK 的 `normal`
# 实为 **legacy `normalmap`（旧法线图 DXT1）**、`MR.G` 实为 `baseRMMap` 的 **ch0**、
# `occlusion` 与我们一样取 `miscMap.R`（全量 1011/1011 一致）；真正对不拢的是 **BK 的 MR.B
# （金属度位）**——与客户端任一张贴图的任一通道都差 26+。复刻这种指派没有意义；要看 BlitzKit
# 的实际贴图直接查看其原始产物即可。


def _legacy_base(material_name: str | None, stem: str) -> str:
    """材质名 → legacy 贴图文件名主干：去 `_mtr` 后缀，再还原模型名的 `-`/`_` 差异。

    材质名是模型名把 `-` 写成 `_` 后加子部件与 `_mtr`（`T-34` → `T_34_mtr`、
    `T-34_track` → `T_34_track_mtr`），故按 stem 前缀还原而非全局替换
    （`M6E2BP_grill` 里的 `_` 是真下划线，全局替换会错）。
    """
    mn = material_name or ""
    if mn.endswith("_mtr"):
        mn = mn[:-4]
    mangled = stem.replace("-", "_")
    if stem and mn.startswith(mangled):
        return stem + mn[len(mangled):]
    return mn


def _slot_candidates(m: dict, stem: str) -> dict[str, list[str | None]]:
    """glTF 槽 → 按序尝试的客户端贴图路径（`.tex` 约定；扩展名由 TexStore 拼）。"""
    t = m.get("textures") or {}
    base = _legacy_base(m.get("materialName"), stem)
    img = f"images/{base}" if base else ""
    return {
        # 内联 PBR 槽 → 老式内联 legacy 槽(albedo) → 命名约定 _BC → 命名约定无后缀
        "baseColorTexture": [t.get("baseColorMap"), t.get("albedo"), f"{img}_BC", img],
        "normalTexture": [t.get("baseNormalMap"), t.get("normalmap"), f"{img}_NM"],
        "metallicRoughnessTexture": [t.get("baseRMMap"), f"{img}_RM"],
        "occlusionTexture": [t.get("miscMap"), f"{img}_MISC", f"{img}_MASK"],
    }


def _declared_texture_paths(slot: str, candidates: list[str | None]) -> list[str]:
    """Return authored paths, including legacy albedo and normalmap slots."""
    declared_count = 2 if slot in ("baseColorTexture", "normalTexture") else 1
    return [path for path in candidates[:declared_count] if path]


def decode_pvr(d: bytes, max_dim: int = 0):
    """DAVA PVR3 容器 → (RGBA ndarray, 标签)。解码器**复用** `tools/export_map_glb.py` 的实现。

    为什么必须回退到它：部分槽位在 PC 包内**只有** `.dx11.pvr.dvpl` 而没有 dds 版
    （如 BT-2 的 `images/BT-2_track` 仅 pvr、而其 `_NM` 有 dds），实测 160 辆车的
    导出槽位属此列——症状是"法线解出来了、baseColor 没有"。

    ⚠️ **保留 `decode_pvr3` 的垂直翻转，不要"对齐" DDS 路径**：坦克侧 DDS 解码不翻转、
    PVR3 解码翻转，两者朝向相反。这不是笔误——本机实测 13 个 PVR 来源的 baseColor 材质
    逐个与 BlitzKit 比对，**13/13 都在翻转后更接近**（如 545 T1_track：原样 MAD 43.6 /
    翻转 23.1）。改动这里会让所有 PVR 贴图上下颠倒。
    """
    try:
        from export_map_glb import decode_pvr3
    except Exception:  # noqa: BLE001
        return None, "no-pvr-decoder"
    img = decode_pvr3(d, max_dim or 100000)
    if img is None:
        return None, "pvr-fail"
    return np.asarray(img.convert("RGBA")), "PVR3"


class TexStore:
    """客户端 `.tex` 引用 → 解码后的 RGBA。

    `roots` 是**按优先级排列的多个根**。为什么必须多根：DLC 覆盖层（`packs/`）只覆盖
    `.sc2/.scg` 本身，其引用的贴图仍住在 `Data/`——本机实测 Ferdinand 的 `.sc2/.scg`
    被 packs 覆盖，但 packs 侧没有 `images_pbr/G37_Ferdinand_BC`（只有 `_skin_` 变体）。
    单根解析会把这些贴图判成缺失（GLB 从 5.1MB 掉到 464KB、8 个槽位报 missing），
    故逐根 × 逐后缀尝试。
    """

    def __init__(self, roots, max_dim: int):
        if isinstance(roots, (str, pathlib.Path)):
            roots = [roots]
        self.roots = [pathlib.Path(r) for r in roots]
        self.max_dim, self.cache = max_dim, {}

    def candidates(self, tex_path: str) -> list[pathlib.Path]:
        """按根序展开的候选主干（不含扩展名）。

        `../` 是**相对 .sc2 所在目录**的跨目录引用（日本联动车复用德国贴图写作
        `../German/images/Hetzer_GuP.tex`），必须按各根归一化到真实目录；早期实现把
        前缀 `../` 直接剥掉，会拼出 `<Nation>/German/images/...` 这种不存在的路径，
        导致 196 辆跨目录引用贴图的车静默丢槽位。
        """
        stem = tex_path[:-4] if tex_path.lower().endswith(".tex") else tex_path
        return [pathlib.Path(os.path.normpath(os.path.join(str(r), stem.lstrip("/"))))
                for r in self.roots]

    def resolve(self, tex_path: str) -> pathlib.Path:
        """`.tex` 路径 → 首个**存在**的磁盘主干（不含扩展名）；都不存在则返回首根候选。"""
        cands = self.candidates(tex_path)
        for c in cands:
            for suf in (".dx11.dds.dvpl", ".dds.dvpl", ".dx11.pvr.dvpl"):
                if pathlib.Path(str(c) + suf).exists():
                    return c
        return cands[0]

    def load(self, tex_path: str):
        if tex_path in self.cache:
            return self.cache[tex_path]
        out = None
        # 根序优先（packs → Data），根内按扩展名回退链：
        # PC 的 BCn dds → 无前缀 dds → 移动端 PVR3（部分槽位只有它）
        for base in self.candidates(tex_path):
            for suf, dec in ((".dx11.dds.dvpl", decode_dds), (".dds.dvpl", decode_dds),
                             (".dx11.pvr.dvpl", decode_pvr)):
                p = pathlib.Path(str(base) + suf)
                if p.exists():
                    arr, tag = dec(decode_dvpl(p.read_bytes()), self.max_dim)
                    out = (arr, tag, p.name)
                    break
            if out:
                break
        self.cache[tex_path] = out or (None, "missing", "")
        return self.cache[tex_path]


def _has_varying_alpha(arr: np.ndarray) -> bool:
    """贴图是否真的带"有变化的 alpha"（=存在镂空）。恒定不透明的 alpha 不参与判定。"""
    return arr.ndim == 3 and arr.shape[2] == 4 and int(arr[:, :, 3].min()) < 255


def _encode_webp(arr: np.ndarray, keep_alpha: bool = False) -> bytes:
    """编码 webp。`keep_alpha` 时保留 RGBA，alpha 有两个消费方，都不能丢：
    ① 履带等 alphaTest 材质的镂空就在 alpha 里，丢掉会渲染成实心板；
    ② WotbTools 场景运行时把 baseColor 的 alpha 当 DAVA gloss 消费——alpha 一旦
    整列变 1.0（丢 alpha 的 RGB webp 解码即如此），PBR 粗糙度跳到 0 变纯镜面，
    没有环境反射可取，整车发黑（实测全车系变暗）。
    但 libwebp 对 a=0 的像素不保 RGB（视为不可见优化掉，实测该区 RGB 均值偏差
    39.2、不透明区仅 2~3，负重轮轮面整片 a=0 → 横向白条即此）。故保留 alpha 时
    把 alpha 钳到 ≥1/255：gloss 语义不变（1/255≈0），RGB 全图保真（实测偏差 2.2）。"""
    if keep_alpha and arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr.copy()
        arr[:, :, 3] = np.maximum(arr[:, :, 3], 1)
        img = Image.fromarray(arr, "RGBA")
    else:
        img = Image.fromarray(arr, "RGBA" if arr.ndim == 3 and arr.shape[2] == 4 else "RGB").convert("RGB")
    b = io.BytesIO()
    img.save(b, "WEBP", quality=92, method=4)
    return b.getvalue()


def _prep_texture(arr: np.ndarray, slot: str, *, packed_pair: bool | None = None) -> np.ndarray | None:
    """把客户端贴图的通道装配成 glTF 槽期望的布局（PBR 语义口径）。"""
    rgb = arr[:, :, :3]
    if slot == "baseColor":
        return arr  # 保留 alpha（是否真用由 _has_varying_alpha 决定）
    if packed_pair is None:
        packed_pair = arr.shape[2] >= 3 and arr[:, :, 2].max() == 0
    if slot == "normal" and packed_pair:
        # BC5 只存 x/y：按 glTF 约定重建 z = sqrt(1 - x² - y²)（x/y 由 [0,1] 映到 [-1,1]）
        x = rgb[:, :, 0].astype(np.float32) / 255 * 2 - 1
        y = rgb[:, :, 1].astype(np.float32) / 255 * 2 - 1
        z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
        return np.dstack([rgb[:, :, 0], rgb[:, :, 1], (z * 127.5 + 127.5).astype(np.uint8)])
    if slot == "metallicRoughness":
        # DAVA 的 `baseRMMap` 是**双通道**打包（DXT5 容器，见 decode_dds 的 DXT5nm 分支）：
        # 第一通道在 alpha 块 = 粗糙度、第二通道在 BC1.G = 金属度；解码重排后落在 ch0/ch1，
        # B 位为 0。glTF 的 `metallicRoughnessTexture` 规定 **G=粗糙度、B=金属度**。
        #
        # 2026-10-09 修正：此处原有一段"金属度不能线性搬运"的实证标定（单调 LUT + 高斯平滑），
        # 其立论前提是**当时的误解码结论**——"色块是占位常数（BC1-G 恒 ~28、无结构）"、
        # "硬件 BC5 ch1 只是索引字节噪声 p50≈78"。而该结论与法线槽是同一根因：旧实现把
        # DXT5 容器按 BC5 解，ch1 取到的是索引噪声。按 BC3 解之后 ch1 就是**真实 G 通道**，
        # 实测分布 p50=0 / p95=166~243 —— 本身就是一份形态合理的金属度图（多数像素非金属、
        # 少数高值金属），与 BlitzKit 侧 p50≈5 的低中位数特征一致。
        # 故：粗糙度照旧线性搬运（corr(本解码, BlitzKit 产物)=+0.996，未变），金属度改为
        # **直接搬运真实通道**，LUT 与高斯平滑一并移除（平滑的作用是压块级噪声，真实数据
        # 没有该噪声，继续平滑只会抹掉合法细节）。
        if packed_pair:
            out = np.zeros_like(rgb)
            out[:, :, 1] = arr[:, :, 0]  # ch0 → G（粗糙度）
            out[:, :, 2] = arr[:, :, 1]  # ch1 → B（金属度；旧为 LUT+平滑标定，见上）
            return out
        return rgb  # 三通道来源（老式车的 images/<T>_RM）：通道语义未证实，原样保留
    if slot == "occlusion":
        return np.dstack([rgb[:, :, 0]] * 3)  # AO 在 R 通道
    return rgb


def _gltf_slot_name(glsl: str) -> str:
    return {"baseColorTexture": "baseColor", "normalTexture": "normal",
            "metallicRoughnessTexture": "metallicRoughness", "occlusionTexture": "occlusion"}[glsl]


# ---------------------------------------------------------------------------
# 静态变换 / 状态开关（2026-10-10 修正，依据与口径见模块 docstring 同名小节）
# ---------------------------------------------------------------------------
# 运行期被姿态系统覆盖变换的节点：tank 组件每帧写矩阵（车体朝向、炮塔偏转、炮管俯仰、
# 炮盾跟随、行动装置），其作者变换一律无效。
POSE_NODE_RE = re.compile(r"^(?:hull|turret_\d+|gun_\d+|gun_\d+_mask|chassis_\w+)$")
# 局部变换的"视为单位"阈值：低于此只可能是浮点噪声，不烘（保住与 BlitzKit 的逐字节一致）。
# 1e-5 = 0.01 mm / 2e-5 rad——全库实测噪声量级：Oth52_Toxique 的 turret_01_nc 平移
# [-1.04e-06, -3.18e-06, 0]、旋转 1.2e-5 rad（作者工具往返的舍入残渣）；而真正要修的
# 最小作者值是 0.002 m（Caernarvon 5.5 mm）起——两档相差两个数量级，阈值落在中间。
IDENTITY_EPS = 1e-5


def is_pose_node(name: str) -> bool:
    """运行期姿态系统覆盖变换的节点（车体/炮塔/炮管/炮盾/行动装置）。"""
    return bool(POSE_NODE_RE.match(name))


def quat_mat(q) -> np.ndarray:
    """DAVA 四元数 (x, y, z, w) → 3x3 旋转矩阵（f64，与客户端同约定）。"""
    x, y, z, w = (float(v) for v in q)
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], dtype=np.float64)


def local_trs(tc: dict | None) -> np.ndarray | None:
    """实体自身局部变换（4x4）；缺组件或**视为单位**（< IDENTITY_EPS）→ None。

    None 即"无需烘焙"，让调用方走字节不变的快路径——这是与 BlitzKit 逐字节对照
    仍成立的前提（全库 735 辆里只有 19 辆视觉模型带非单位静态变换）。
    """
    if not isinstance(tc, dict):
        return None
    t = tc.get("tc.localTranslation") or (0.0, 0.0, 0.0)
    q = tc.get("tc.localRotation") or (0.0, 0.0, 0.0, 1.0)
    s = tc.get("tc.localScale") or (1.0, 1.0, 1.0)
    if (max(abs(float(v)) for v in t) < IDENTITY_EPS
            and abs(float(q[3]) - 1.0) < IDENTITY_EPS
            and max(abs(float(v)) for v in q[:3]) < IDENTITY_EPS
            and max(abs(float(v) - 1.0) for v in s) < IDENTITY_EPS):
        return None
    m = np.eye(4)
    m[:3, :3] = quat_mat(q) * np.asarray(s, dtype=np.float64)[None, :]
    m[:3, 3] = np.asarray(t, dtype=np.float64)
    return m


def compose_static(acc: np.ndarray | None, tc: dict | None) -> np.ndarray | None:
    """把实体的局部变换并入累计静态变换（None = 恒等；父在前、子在后）。"""
    local = local_trs(tc)
    if local is None:
        return acc
    return local if acc is None else acc @ local


def matrix_is_identity(m: np.ndarray) -> bool:
    """累计变换是否（在 IDENTITY_EPS 内）为恒等——抵消对会走到这里。

    典型：`*_cap_pivot`(+t) → 子件(−t)（F119_Projet_Murat 等）、`Socket_node-*` 下的
    枪痕（Van_Helsing/Oth25_HWT20_FalconFire）。乘积为恒等 ⇒ 烘了也不变字节，直接跳过，
    让 `static_baked` 统计与**真实受影响集**一致。
    """
    return (np.abs(m[:3, 3]).max() < IDENTITY_EPS
            and np.abs(m[:3, :3] - np.eye(3)).max() < IDENTITY_EPS)


def dava_joint_matrix(raw, label: str) -> np.ndarray:
    """Read a serialized DAVA Matrix4 into the exporter's column-vector convention."""
    if not (isinstance(raw, list) and len(raw) == 4
            and all(isinstance(row, list) and len(row) == 4 for row in raw)):
        raise ValueError(f"Invalid joint matrix: {label}")
    matrix = np.asarray(raw, dtype=np.float64).T
    if not np.all(np.isfinite(matrix)) or not np.array_equal(matrix[3], [0, 0, 0, 1]):
        raise ValueError(f"Invalid affine joint matrix: {label}")
    return matrix


def matrix_trs(m: np.ndarray, *, signed_scale=False) -> tuple[list[float], list[float], list[float]]:
    """Decompose a rigid/affine matrix into glTF translation/quaternion/scale."""
    m = np.asarray(m, dtype=np.float64)
    t = m[:3, 3]
    basis = m[:3, :3]
    scale = np.linalg.norm(basis, axis=0)
    if np.any(scale <= 1e-12):
        raise ValueError("Degenerate joint bind scale")
    r = basis / scale[None, :]
    if np.linalg.det(r) < 0:
        if not signed_scale:
            raise ValueError("Negative joint bind determinant")
        # DAVA joint scale is a signed scalar. Choose the equivalent basis
        # with a proper rotation and a negative scale on all three axes.
        r, scale = -r, -scale
    # Shepperd's method, with the trace branch first.
    tr = r[0, 0] + r[1, 1] + r[2, 2]
    if tr > 0:
        qw = math.sqrt(tr + 1.0) * 2
        qx = (r[2, 1] - r[1, 2]) / qw
        qy = (r[0, 2] - r[2, 0]) / qw
        qz = (r[1, 0] - r[0, 1]) / qw
        qw *= 0.25
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        qx = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        qw = (r[2, 1] - r[1, 2]) / qx
        qy = (r[0, 1] + r[1, 0]) / qx
        qz = (r[0, 2] + r[2, 0]) / qx
        qx *= 0.25
    elif r[1, 1] > r[2, 2]:
        qy = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        qw = (r[0, 2] - r[2, 0]) / qy
        qx = (r[0, 1] + r[1, 0]) / qy
        qz = (r[1, 2] + r[2, 1]) / qy
        qy *= 0.25
    else:
        qz = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        qw = (r[1, 0] - r[0, 1]) / qz
        qx = (r[0, 2] + r[2, 0]) / qz
        qy = (r[1, 2] + r[2, 1]) / qz
        qz *= 0.25
    q = np.array([qx, qy, qz, qw], dtype=np.float64)
    q /= np.linalg.norm(q)
    return t.tolist(), q.tolist(), scale.tolist()


def bake_vertices(v: np.ndarray, m: np.ndarray) -> np.ndarray:
    """把静态变换烘进交错顶点流的 POSITION(0:3)/NORMAL(3:6)，其余通道不动。

    法线走逆转置（含缩放）并归一化；**纯平移不重写 NORMAL 段**——避免只挪位置时
    给法线引入无谓的末位扰动。NaN 不必特殊处理：下游 `canon_nan` 会统一规范化。
    """
    out = np.array(v, dtype="<f4", copy=True)
    out[:, 0:3] = (out[:, 0:3].astype(np.float64) @ m[:3, :3].T + m[:3, 3]).astype("<f4")
    if not np.allclose(m[:3, :3], np.eye(3), atol=IDENTITY_EPS):
        nrm = out[:, 3:6].astype(np.float64) @ np.linalg.inv(m[:3, :3]).T
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        ln[ln == 0] = 1.0
        out[:, 3:6] = (nrm / ln).astype("<f4")
    return out


def state_keep_children(sw: dict | None,
                        child_names: list[str]) -> tuple[bool, set[str] | None]:
    """StateSwitcherComponent → (容器是否导出, 允许的子实体名集合 | None = 全保留)。

    客户端进场状态 = `ssc.activeState`（作者态；与 tools/export_map_glb.py 的
    "开关态取 StateSwitcherComponent.activeState 初始值"同一口径）。`ssc.state{N}`
    给出该状态对应的子实体名，只有那一个参与渲染；**越界（-1）= 容器整体关闭**。
    容器上的非状态子实体（FX 等）保留——只丢确定是"非激活态形态"的那些。
    激活态字段无效或子实体缺失、重复时报告错误。

    `hide_elements` 容器同样适用（2026-10-17）：默认 scene 只挂激活态；非激活子实体
    （如 10625 的传奇涂装部分组件 `_nc_skin`）由 build() 构建到备用 scene
    `wotb_inactive_states`，默认不显示，数据不丢（见模块 docstring）。
    """
    if not isinstance(sw, dict):
        return True, None
    active = sw.get("ssc.activeState")
    if type(active) is not int or active < -1:
        raise ValueError(f"invalid StateSwitcher activeState {active!r}")
    if active == -1:
        return False, None
    names = {v for k, v in sw.items() if k.startswith("ssc.state") and isinstance(v, str) and v}
    active_name = sw.get(f"ssc.state{active}")
    if not isinstance(active_name, str) or child_names.count(active_name) != 1:
        raise ValueError(f"StateSwitcher state {active} maps to {active_name!r}; children: {child_names}")
    return True, {n for n in child_names if n not in names} | {active_name}


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------
def _excluded(name: str) -> bool:
    """BlitzKit 三套产物都不含的源节点（特效锚点/烘焙占位/开关态子树）。"""
    if name.startswith("HP_"):
        return True
    if "_crash_" in name or "chassis_chassis" in name:
        return True
    low = name.lower()
    if "dummy" in low:
        return True
    # 烘焙 LOD 变体实体（chassis_track_R_lod2 / gun_01_lod_nc_lod2）：客户端按距离切换，
    # BlitzKit 产物不含。注意**不能**推广到 `_anim_*`——骨架子树（gun_03_mask_anim_tower、
    # umbrella_anim、..._fish_anim 等）BlitzKit 是保留的。
    if _LOD_SUFFIX_RE.search(name):
        return True
    # StateSwitcher 的高状态子树（损毁/变体形态）：初始态为 0，其 batch switchIndex
    # 缺省通配时会漏进来叠在完整形态上（与 tools/export_map_glb.py 同一判据）
    if _STATE_RE.search(name):
        return True
    return False


_STATE_RE = re.compile(r"State ?[1-9]")
_LOD_SUFFIX_RE = re.compile(r"_lod\d")


def missing_mr_factors(m: dict) -> tuple[float, float]:
    """**无 `metallicRoughnessTexture`** 时该写的 `(metallicFactor, roughnessFactor)`。

    ⚠️ 背景（2026-10-09 用户"真实坦克模型看起来发白"报障）：glTF 规范里这两个字段的
    **默认值是 1.0/1.0**——不写就是"全金属 + 全粗糙"，金属没有漫反射，整块只剩被 albedo
    染色的环境反射 ⇒ 在逐图 IBL 的场景里发白。而老式车（约 270 辆，内联槽名是 legacy
    `albedo`/`normalmap`）**在客户端根本没有 `_RM`/`_MISC` 文件**（40 辆 / 2996 个材质实测
    0/2996 存在），它们的作者属性是 `inGlossiness`（实测 0.5 ×2899、0.4 ×84、0.3 ×13）
    与 `inSpecularity 0.5`，**没有任何金属度属性**（0/2996）——即客户端把它们当
    **涂装钢铁（电介质）**渲染。故：金属度取 0（若确有 `metallic`/`metalness` 属性则照用），
    粗糙度取 `1 − inGlossiness`（缺省 glossiness 0.5 → 粗糙 0.5）。
    对照：有 MR 贴图的现代车那侧数据正常（粗糙均值 142–178、金属均值 22–86，仅 3–14% 像素
    >200），不受此改动影响。
    """
    props = m.get("properties") or {}
    metal = 0.0
    for k in ("metallic", "metalness", "metalAmount"):
        if k in props:
            metal = float(prop_floats(m, k, (0.0,))[0])
            break
    gloss = float(prop_floats(m, "inGlossiness", (0.5,))[0]) if "inGlossiness" in props else 0.5
    return max(0.0, min(1.0, metal)), max(0.0, min(1.0, 1.0 - gloss))


TRACK_DAMAGE_NODES = {"chassis_track_crash_L", "chassis_track_crash_R"}


def tank_material_alpha(game_data: pathlib.Path, material: dict) -> dict:
    """Translate forward-pass alpha defines, independent of texture pixel values."""
    _, defines = forward_material(game_data, material)
    if "ALPHABLEND" in defines:
        if "ALPHATEST" in defines:
            raise ValueError(f"Combined alpha blend and test are unsupported: {material.get('materialName')!r}")
        return {"alphaMode": "BLEND"}
    if "ALPHATEST" in defines:
        cutoff = (prop_floats(material, "alphatestThreshold", (0.0,))[0]
                  if "ALPHATESTVALUE" in defines else 0.5)
        if not 0 <= cutoff <= 1:
            raise ValueError(f"Invalid alpha cutoff for {material.get('materialName')!r}: {cutoff}")
        return {"alphaMode": "MASK", "alphaCutoff": cutoff}
    return {}


def export_visual(sc2_path: pathlib.Path, glb: Glb, tex: TexStore, mode: str, stem: str, *,
                  scene: dict | None = None, preset: str = "Default",
                  authored_pose: bool = False, initial_transform: np.ndarray | None = None,
                  image_format: str = "webp",
                  require_lod_component: bool = True, texture_motion: bool = False,
                  capture_phase: bool = False, skip_missing_base: bool = False,
                  attachment_skin: bool = False,
                  attachment_switches: dict[int, list] | None = None,
                  attachment_fades: dict[int, list] | None = None,
                  track_damage: bool = False,
                  scg_path: pathlib.Path | None = None,
                  geo: Geometry | None = None,
                  game_data: pathlib.Path | None = None) -> tuple[list[int], dict, list[int]]:
    if scene is None:
        scene = read_sc2(decode_dvpl(sc2_path.read_bytes()))
    mats = MaterialLib(scene, preset)
    if geo is None:
        geo = Geometry(scg_path if scg_path is not None
                       else sc2_path.with_name(sc2_path.name.replace(".sc2.dvpl", ".scg.dvpl")))
    stats = {"nodes": 0, "meshes": 0, "tris": 0, "materials": 0, "tex_fail": []}
    mat_cache = {}

    def material_for(mid):
        m = mats.resolve(mid)
        name = m.get("materialName") or "mat"
        motion = native_texture_scroll(m) if texture_motion else None
        ambient = native_ambient_attenuation(m) if attachment_skin else None
        alpha = tank_material_alpha(game_data, m) if game_data is not None else None
        alpha_blend = (alpha.get("alphaMode") == "BLEND" if alpha is not None
                       else bool(texture_motion and (m.get("presets") or {}).get("AlphaBlend")))
        unlit = alpha_blend and m.get("fxName") == "~res:/Materials/Textured.material"
        cache_key = (name, alpha_blend, unlit, tuple((alpha or {}).items()),
                     tuple((key, tuple(value)) for key, value in (motion or {}).items()),
                     tuple((key, tuple(value)) for key, value in (ambient or {}).items()))
        if cache_key in mat_cache:
            return mat_cache[cache_key]
        mat = {"name": name, "pbrMetallicRoughness": {}}
        if motion:
            mat["extras"] = {"wotbTextureScroll": motion}
        if ambient:
            mat.setdefault("extras", {})["wotbAmbientAttenuationBox"] = ambient
        pbr = mat["pbrMetallicRoughness"]
        if unlit:
            mat["extensions"] = {"KHR_materials_unlit": {}}
            if (m.get("flags") or {}).get("FLATCOLOR"):
                pbr["baseColorFactor"] = list(prop_floats({"properties": m["uvProperties"]},
                                                          "flatColor", (1.0, 1.0, 1.0, 1.0)))
        # 色贴图的 alpha 是否真有镂空（None = 未导出贴图，无从判断）
        base_alpha_varies: bool | None = None if mode == "none" else False
        if mode != "none":
            for glsl, cands in _slot_candidates(m, stem).items():
                arr = fname = None
                for cp in cands:
                    if not cp:
                        continue
                    arr, tag, fname = tex.load(cp)
                    if arr is not None:
                        break
                if arr is None:
                    if any(cands):
                        declared = _declared_texture_paths(glsl, cands)
                        stats["tex_fail"].extend(f"{glsl}:{path} (missing)" for path in declared or [None])
                        if image_format == "png":
                            if glsl == "baseColorTexture" or declared:
                                paths = ", ".join(path for path in (declared or cands) if path)
                                stats.setdefault("required_tex_fail", []).append(f"{glsl}: {paths}")
                                if glsl == "baseColorTexture":
                                    # `skip_missing_base` consumers drop every batch of a
                                    # material whose albedo is absent instead of shipping
                                    # an untextured white mesh (e.g. effect-only sets that
                                    # still carry a baked shadow plane).
                                    mat.setdefault("extras", {})["missingBaseColor"] = True
                    continue
                slot = _gltf_slot_name(glsl)
                base_key = (str(sc2_path.parent), fname, glsl, mode)
                if image_format == "png":
                    key = (*base_key, True)
                    existing = glb._img_key.get(key)
                    if existing is not None:
                        target = pbr if glsl in ("baseColorTexture", "metallicRoughnessTexture") else mat
                        target[glsl] = {"index": existing}
                        if glsl == "baseColorTexture":
                            base_alpha_varies = True
                        continue
                    packed_pair = tag in {"DXT5nm", "DX10/dxgi82", "DX10/dxgi83", "DX10/dxgi84"}
                    out = _prep_texture(arr, slot, packed_pair=packed_pair)
                    keep_alpha = True
                else:
                    existing = None
                    cached_alpha = False
                    alpha_options = (slot == "baseColor" and bool(alpha),) if alpha is not None else (False, True)
                    for cand_alpha in alpha_options:
                        hit = glb._img_key.get((*base_key, cand_alpha))
                        if hit is not None:
                            existing, cached_alpha = hit, cand_alpha
                            break
                    if existing is not None:
                        target = pbr if glsl in ("baseColorTexture", "metallicRoughnessTexture") else mat
                        target[glsl] = {"index": existing}
                        if glsl == "baseColorTexture":
                            base_alpha_varies = cached_alpha
                        continue
                    out = _prep_texture(arr, slot)
                    keep_alpha = alpha_options[0] if alpha is not None else _has_varying_alpha(out)
                if glsl == "baseColorTexture":
                    base_alpha_varies = keep_alpha
                if image_format == "png":
                    buf = io.BytesIO()
                    Image.fromarray(out).save(buf, "PNG")
                    payload, mime = buf.getvalue(), "image/png"
                else:
                    payload, mime = _encode_webp(out, keep_alpha), "image/webp"
                i = glb.image((*base_key, keep_alpha), payload, mime)
                target = pbr if glsl in ("baseColorTexture", "metallicRoughnessTexture") else mat
                target[glsl] = {"index": i}
        # 无 MR 贴图 → **必须显式写因子**：glTF 的默认值是 metal 1 / rough 1（全金属），
        # 会让这批老式车只剩环境反射（见 missing_mr_factors 的实测依据）
        if "metallicRoughnessTexture" not in pbr:
            mf, rf = missing_mr_factors(m)
            pbr["metallicFactor"] = mf
            pbr["roughnessFactor"] = rf
        # alphaTest 材质（履带/镂空）→ MASK + cutoff。判据是**两个条件同时成立**：
        #   ① 材质带 `alphatestThreshold` 属性（车体没有、履带有）；cutoff 直接取该属性值
        #      （实测与 BlitzKit 逐值相等：0.3/0.05/0.5/0.03 全对）；
        #   ② 其色贴图的 alpha 真的有变化——仅凭 ① 会把 24% 的材质误判成 MASK（实测 169 例），
        #      加上 ② 后 166/169 吻合。
        # 注：早期实现用 `attenuationBoxPosition` 判据，导致 407 个 BlitzKit 标为 MASK 的材质
        # 被输出成不透明（履带渲染成实心板）。
        props = m.get("properties") or {}
        if alpha is not None:
            mat.update(alpha)
        elif alpha_blend:
            mat["alphaMode"] = "BLEND"
        elif "alphatestThreshold" in props and base_alpha_varies is not False:
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = float(prop_floats(m, "alphatestThreshold", (0.0,))[0] or 0.0)
        # doubleSided 与 alphaMode **无关**，判据是客户端的 `customCullMode`：
        # 0 = DAVA cull mode NONE（不剔除）→ 双面。全量实测 **1598/1598 材质零反例**
        # （810 个 cullMode=0 全为双面；786 个缺省 + 2 个 =2 全为单面）。
        # 注意该字段可能在 NMaterial 顶层，也可能只在其皮肤变体 `configArchive_N` 里。
        if m.get("customCullMode") == 0:
            mat["doubleSided"] = True
        mat_cache[cache_key] = glb.add_resource(glb.materials, mat)
        stats["materials"] = len(glb.materials)
        return mat_cache[cache_key]

    inactive_roots: list[int] = []

    def build(e: dict, m_acc: np.ndarray | None, is_root: bool = False):
        comps = entity_components(e)
        name = e.get("name") or e.get("##name") or "node"
        rc = comps.get("RenderComponent")
        # 静态变换累计：场景根（车体锚点）与运行期姿态节点不贡献自身变换（见模块 docstring）
        m = (m_acc if (not authored_pose and (is_root or is_pose_node(name)))
             else compose_static(m_acc, comps.get("TransformComponent")))
        # StateSwitcher 容器：默认 scene 只放激活态；hide_elements 的非激活态不丢，
        # 而是构建到备用 scene `wotb_inactive_states`（默认不渲染，见模块 docstring）。
        sw = comps.get("StateSwitcherComponent")
        is_hide = isinstance(sw, dict) and "hide_elements" in name
        child_names = [k.get("name") for k in nested(e)]
        try:
            keep_container, keep_names = state_keep_children(sw, child_names)
        except ValueError as error:
            raise ValueError(f"{stem}/{name}: {error}") from error
        active = sw["ssc.activeState"] if isinstance(sw, dict) else 0
        state_index: dict[str, int] = {}
        active_name = None
        if is_hide:
            for k, v in sw.items():
                if k.startswith("ssc.state") and isinstance(v, str) and v:
                    try:
                        state_index[v] = int(k[len("ssc.state"):])
                    except ValueError:
                        pass
            if active is not None and active >= 0:
                active_name = sw.get(f"ssc.state{active}")
        # 只有多状态 hide_elements 才产生备用 scene/extras；单状态容器保持旧字节不变
        is_hide_multi = is_hide and len(state_index) > 1
        switch_times = (attachment_switches or {}).get(id(sw))
        dynamic_branches = {}
        if switch_times:
            # A timed switch keeps the authored sibling meshes in the same
            # GLB so their joint tracks remain available after the transition.
            names = {sw.get(f"ssc.state{index}") for _, index in switch_times if index >= 0}
            if None in names or any(child_names.count(n) != 1 for n in names):
                stats["unresolved_attachment_switch"] = True
                switch_times = None
            else:
                controlled_names = {sw.get(f"ssc.state{i}") for i in range(sw["ssc.statesCount"])}
                keep_container = True
                keep_names = (set(child_names) - controlled_names) | names
                dynamic_branches = {
                    n: [[t, sw.get(f"ssc.state{index}") == n] for t, index in switch_times]
                    for n in names
                }
        if not keep_container:
            if is_hide_multi:
                # activeState=-1：容器在默认 scene 关闭，但把各状态完整保留到备用 scene
                for k in nested(e):
                    kn = k.get("name")
                    if kn in state_index:
                        c = build(k, m)
                        if c is not None:
                            glb.nodes[c]["extras"] = {"wotb": {"hideElementsState": state_index[kn],
                                                              "defaultVisible": False}}
                            inactive_roots.append(c)
                            stats["inactive_scene_nodes"] = stats.get("inactive_scene_nodes", 0) + 1
            stats["state_containers_off"] = stats.get("state_containers_off", 0) + 1
            return None
        mesh_nodes: list[int] = []
        # DAVA uses the local bind transform for the joint and composes the
        # authored inverse bind after its animated object-space transform.
        # SCG positions are baked by m, so the GLB inverse bind also undoes m.
        motion = (comps.get("MotionComponent") or {}).get("motion.filepath")
        skeleton = comps.get("SkeletonComponent") if attachment_skin and motion else None
        skin_record = None
        skin_index = None
        skeleton_children: list[int] = []
        joint_nodes: list[int] = []
        skinned_batches = 0
        if skeleton and rc:
            raw_joints = skeleton.get("joints") or {}
            if not isinstance(raw_joints, dict) or not raw_joints:
                raise ValueError(f"Empty skeleton: {name}")
            ordered = sorted(raw_joints.items(),
                             key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else str(kv[0]))
            if len(ordered) > 255:
                raise ValueError(f"Skeleton has too many joints: {name}")
            binds: list[np.ndarray] = []
            inverse_binds: list[np.ndarray] = []
            parents: list[int] = []
            uids: list[str] = []
            for key, joint in ordered:
                label = f"{name}/{key}"
                if not isinstance(joint, dict):
                    raise ValueError(f"Invalid joint record: {label}")
                binds.append(dava_joint_matrix(joint.get("joint.bindPose"), label + "/bindPose"))
                inverse_binds.append(dava_joint_matrix(joint.get("joint.invBindPose"), label + "/invBindPose"))
                parents.append(int(joint.get("joint.parentIndex", 0xffffff)))
                uid = joint.get("joint.uid")
                if not isinstance(uid, str) or not uid:
                    raise ValueError(f"Missing joint uid: {name}/{key}")
                uids.append(uid)
            if len(set(uids)) != len(uids):
                raise ValueError(f"Duplicate joint uid: {name}")
            base = np.eye(4) if m is None else m
            for idx, (key, joint) in enumerate(ordered):
                parent = parents[idx]
                if parent != 0xffffff and (parent < 0 or parent >= idx):
                    raise ValueError(f"Invalid joint parent: {name}/{key}")
                t, q, sc = matrix_trs(binds[idx], signed_scale=True)
                ni = glb.node(f"{name}_joint_{joint.get('joint.name') or key}")
                glb.nodes[ni].update({"translation": t, "rotation": q, "scale": sc})
                joint_nodes.append(ni)
            roots: list[int] = []
            for idx, parent in enumerate(parents):
                if parent == 0xffffff:
                    roots.append(idx)
                else:
                    glb.nodes[joint_nodes[parent]].setdefault("children", []).append(joint_nodes[idx])
            if not roots:
                raise ValueError(f"Skeleton has no root joint: {name}")
            unbake = np.linalg.inv(base)
            skin_index = glb.skin(joint_nodes,
                                  np.stack([(inv @ unbake).T.ravel() for inv in inverse_binds]),
                                  skeleton=joint_nodes[roots[0]])
            # Keep the complete source order, including joints without a DVAF
            # track. A consumer can reconstruct SimpleMotion::BindSkeleton
            # independently of the emitted animation channels.
            glb.skins[skin_index]["extras"] = {"wotbJointUids": uids}
            skeleton_children = [joint_nodes[i] for i in roots]
            if not matrix_is_identity(base):
                # Animation tracks replace joint-local TRS. Keep the entity
                # and slot transforms on a separate parent so playback preserves them.
                mount = glb.node(f"{name}_joint_mount", children=skeleton_children)
                glb.nodes[mount]["matrix"] = base.T.ravel().tolist()
                skeleton_children = [mount]
            # SC2 names are display labels. Each entity owns its own skin.
            skin_record = {
                "entity": name,
                "sourceEntity": id(e),
                "joints": {uid: joint_nodes[i] for i, uid in enumerate(uids)},
                "skin": skin_index,
                "motion": motion,
                "playbackRate": comps["MotionComponent"].get("motion.playbackRate", 1.),
                "rewindOnFinish": comps["MotionComponent"].get("simpleMotion.rewindOnFinish", False),
            }
            stats.setdefault("attachmentSkins", []).append(skin_record)
            stats["attachment_skin_joints"] = stats.get("attachment_skin_joints", 0) + len(joint_nodes)
        # 注：坦克**不做**实体可见位过滤——不在 StateSwitcher 里的 visibility=2 子树
        # BlitzKit 产物里是保留的（已实证 hull_hide_elements_skin3 vis=2）。这与
        # tools/export_map_glb.py 的地图规则不同，属两套产物的目标差异。
        # StateSwitcher 的非激活态子树：默认 scene 不含；hide_elements 的进备用 scene。
        # 基础坦克模型保留既有的 LodComponent 筛选。挂件也有无 LodComponent 的绘制实体，
        # 它们仍按 RenderObject 的 lodIndex=-1 / switchIndex=-1 通配批次规则输出。
        # 少数游离对象（Object117 / polySurface2）、动画骨持有节点（hull_anim_bore）与
        # 引用的子场景（EagleSpirit2.sc2）都没有，BlitzKit 产物同样不含。
        render_node = name in TRACK_DAMAGE_NODES if track_damage else not _excluded(name)
        if rc and render_node and (not require_lod_component or comps.get("LodComponent") is not None):
            ro = rc.get("rc.renderObj") or {}
            batches = ro.get("ro.batches") or {}
            # 客户端批次激活规则（同 tools/export_map_glb.py）：lodIndex 取 LOD0 或通配(-1)、
            # switchIndex 取 activeState 或通配；**所有通过筛选的批次都导出**（同一部件可能有
            # 0000/0001 两个 LOD0 批次，只取一个会漏几何），另外丢弃 Shadow_Material 烘焙阴影。
            for bk in sorted(batches):
                b = batches[bk]
                if not isinstance(b, dict):
                    continue
                bi = int(bk)
                if ro.get(f"rb{bi}.lodIndex", -1) not in (0, -1):
                    continue
                if ro.get(f"rb{bi}.switchIndex", -1) not in (active, -1):
                    continue
                nm = ka_id(b.get("rb.nmatname"))
                if (mats.resolve(nm).get("materialName") or "") == "Shadow_Material":
                    continue
                ds = ka_id(b.get("rb.datasource"))
                if ds is None or ds not in geo.groups:
                    continue
                source_vertices = geo.verts(ds)
                v = source_vertices
                if m is not None and not matrix_is_identity(m):
                    v = bake_vertices(v, m)
                    stats["static_baked"] = stats.get("static_baked", 0) + 1
                idx = geo.indices(ds)
                material_index = material_for(nm)
                if skip_missing_base and glb.materials[material_index].get("extras", {}).get("missingBaseColor"):
                    stats["skipped_missing_base"] = stats.get("skipped_missing_base", 0) + 1
                    continue
                joints = weights = None
                if skin_index is not None:
                    sk = geo.skin(ds)
                    if sk is None:
                        stats.setdefault("skin_vertex_fail", []).append(f"{name}/{bk}")
                    else:
                        jids, weights = sk
                        raw_targets = ro.get(f"skinnedObject.batch{bi}.targetsData")
                        target_bytes = decode_bytes(raw_targets) if raw_targets is not None else None
                        if not target_bytes or len(target_bytes) % 4:
                            raise ValueError(f"Invalid skin target list: {name}/{bk}")
                        targets = np.frombuffer(target_bytes, dtype="<u4")
                        if len(targets) == 0 or int(jids.max()) >= len(targets):
                            raise ValueError(f"Skin joint index outside target list: {name}/{bk}")
                        mapped = targets[jids]
                        if int(mapped.max()) >= len(joint_nodes):
                            raise ValueError(f"Skin target outside skeleton: {name}/{bk}")
                        joints = mapped
                extra_attrs = None
                if glb.materials[material_index].get("extras", {}).get("wotbAmbientAttenuationBox"):
                    # The client shades the undeformed input vertex in source
                    # coordinates, before either entity baking or skinning.
                    points = np.ascontiguousarray(source_vertices[:, :3], dtype="<f4")
                    extra_attrs = {"_WOTB_AMBIENT_LOCAL": (points.tobytes(), 5126, "VEC3", False)}
                mesh_index = glb.mesh(v[:, 0:3], v[:, 3:6], geo.uv_sets(ds), idx, material_index,
                                      joints=joints, weights=weights, extra_attrs=extra_attrs)
                batch_node = glb.node(bk, mesh=mesh_index)
                if skin_index is not None and joints is not None:
                    glb.nodes[batch_node]["skin"] = skin_index
                    skinned_batches += 1
                if cues := (attachment_fades or {}).get(id(e)):
                    glb.nodes[batch_node].setdefault("extras", {})["wotbMaterialFade"] = {
                        "schema": 1, "cues": cues}
                mesh_nodes.append(batch_node)
                if capture_phase:
                    # The native wave reads vertex Y before static transforms
                    # are baked into the exported module's local coordinates.
                    # Keyed by the part node name: every batch of one entity
                    # shares the same baked matrix, and armor-viewer part names
                    # are unique per tank (batch nodes are all named "0000").
                    row = np.linalg.inv(m)[1].tolist() if m is not None else [0.0, 1.0, 0.0, 0.0]
                    stats.setdefault("nativeCamoPhase", {})[name] = row
                stats["meshes"] += 1
                stats["tris"] += len(idx) // 3
        if skin_record is not None and not skinned_batches:
            # Every skinned batch of this entity was filtered out (no
            # LodComponent render or a dropped missing-albedo material). The
            # skeleton has nothing to deform, so its MotionComponent clip must
            # not ship against joints the scene never shows.
            stats["attachmentSkins"].remove(skin_record)
            stats["attachment_skin_joints"] -= len(joint_nodes)
        kids = []
        placeholders = []
        for k in nested(e):
            kn = k.get("name")
            if keep_names is not None and kn not in keep_names:
                if is_hide_multi and kn in state_index:
                    # 非激活 hide_elements 状态：默认 scene 不挂，构建到备用 scene
                    c = build(k, m)
                    if c is not None:
                        glb.nodes[c]["extras"] = {"wotb": {"hideElementsState": state_index[kn],
                                                          "defaultVisible": False}}
                        inactive_roots.append(c)
                        stats["inactive_scene_nodes"] = stats.get("inactive_scene_nodes", 0) + 1
                    continue
                stats["state_nodes_dropped"] = stats.get("state_nodes_dropped", 0) + 1
                continue
            c = build(k, m)
            if c is not None:
                if is_hide_multi and kn == active_name and kn in state_index:
                    glb.nodes[c]["extras"] = {"wotb": {"hideElementsState": state_index[kn],
                                                      "defaultVisible": True}}
                if kn in dynamic_branches:
                    glb.nodes[c].setdefault("extras", {})["wotbAttachmentVisibility"] = dynamic_branches[kn]
                    if all(index >= 0 for _, index in switch_times):
                        stats.setdefault("attachmentParticleBranches", {})[id(k)] = c
                kids.append(c)
            elif kn in dynamic_branches:
                if switch_placeholder(k):
                    placeholders.append(kn)
                else:
                    stats["unresolved_attachment_switch"] = True
        # A transform-only selection hides the other branches. Preserve its
        # timeline without making an otherwise empty scene appear drawable.
        if placeholders and not kids:
            stats["unresolved_attachment_switch"] = True
        elif placeholders:
            for branch in placeholders:
                child = glb.node(branch)
                glb.nodes[child]["extras"] = {"wotbAttachmentVisibility": dynamic_branches[branch]}
                kids.append(child)
        if not mesh_nodes and not kids:
            return None
        stats["nodes"] += 1
        nidx = glb.node(name, children=mesh_nodes + kids + skeleton_children)
        if skin_record is not None:
            skin_record["node"] = nidx
        if is_hide_multi and active_name and state_index:
            glb.nodes[nidx]["extras"] = {"wotb": {"stateSwitch": {
                "activeState": active,
                "states": {str(i): nm for nm, i in sorted(state_index.items(), key=lambda kv: kv[1])},
                "inactiveScene": "wotb_inactive_states",
            }}}
        return nidx

    roots = [n for n in (build(e, initial_transform, True) for e in nested(scene)) if n is not None]
    alt_roots: list[int] = []
    if inactive_roots:
        widx = glb.node("__wotb_inactive_states", children=inactive_roots)
        glb.nodes[widx]["extras"] = {"wotb": {"role": "inactive_hide_elements",
                                             "defaultVisible": False}}
        alt_roots = [widx]
    return roots, stats, alt_roots


def export_collision(sc2_path: pathlib.Path, scg_path: pathlib.Path, glb: Glb) -> tuple[list[int], dict]:
    scene = read_sc2(decode_dvpl(sc2_path.read_bytes()))
    geo = Geometry(scg_path)
    roots, stats = [], {"plates": 0, "tris": 0}
    for e in nested(scene):
        comps = entity_components(e)
        rc = comps.get("RenderComponent")
        if not rc:
            continue
        part = e.get("name") or "part"
        # 与视觉侧同一静态变换口径：根/姿态节点不烘（碰撞模块的局部件由装甲查看器
        # 按 models.pb 原点装配、运行期按模块姿态覆盖；实测 735 辆全为姿态名 → 恒等，
        # 与现状逐字节一致）。碰撞 `*_state_NN` 变体不做状态过滤（碰撞 .sc2 不带
        # StateSwitcher，初始态不可判定——见模块 docstring）。
        m = None if is_pose_node(part) else compose_static(None, comps.get("TransformComponent"))
        for b in (rc.get("rc.renderObj") or {}).get("ro.batches", {}).values():
            ds = ka_id(b.get("rb.datasource"))
            if ds is None or ds not in geo.groups:
                continue
            v = geo.verts(ds)
            baked = m is not None and not matrix_is_identity(m)
            if baked:
                v = bake_vertices(v, m)
                stats["static_baked"] = stats.get("static_baked", 0) + 1
            pos, nrm = v[:, 0:3], v[:, 3:6]
            plate_of = np.rint(v[:, v.shape[1] - 1]).astype(int)
            idx = geo.indices(ds)
            # 按装甲板号切连续 run（客户端三角序本就按板分组 → 与 BlitzKit 逐节点一致）
            runs, cur = [], None
            for t in range(len(idx) // 3):
                a = int(plate_of[idx[3 * t]])
                if cur is None or a != cur[0]:
                    if cur:
                        runs.append(cur)
                    cur = [a, []]
                cur[1].extend(idx[3 * t:3 * t + 3])
            if cur:
                runs.append(cur)
            for plate, ridx in runs:
                mi = glb.mesh(pos, nrm, None, ridx, None,
                              share_key=("collision", part, ds, baked))
                roots.append(glb.node(f"{part}_armor_{plate}", mesh=mi))
                stats["plates"] += 1
                stats["tris"] += len(ridx) // 3
    return roots, stats


# ---------------------------------------------------------------------------
# 路径解析 / 单辆导出
# ---------------------------------------------------------------------------
def read_params_yaml(game_data: pathlib.Path, nation: str, stem: str) -> dict:
    p = client_path(game_data, f"3d/Tanks/Parameters/{nation}/{stem}.yaml.dvpl")
    txt = decode_dvpl(p.read_bytes()).decode("utf-8")
    out = {}
    section_indent = None
    for line in txt.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if stripped == "resourcesPath:":
            section_indent = indent
            continue
        if section_indent is None or indent <= section_indent:
            section_indent = None
            continue
        key, _, value = stripped.partition(":")
        if key in ("blitzModelPath", "collisionMesh"):
            rel = pathlib.PurePosixPath(value.strip().strip('"'))
            if key in out or rel.is_absolute() or ".." in rel.parts or rel.suffix != ".sc2":
                raise ValueError(f"{p}: duplicate or invalid {key}: {value.strip()}")
            out[key] = str(rel)
    missing = {"blitzModelPath", "collisionMesh"} - out.keys()
    if missing:
        raise ValueError(f"{p}: missing resourcesPath fields {sorted(missing)}")
    return out


def resolve_tank(game_data: pathlib.Path, nation: str, stem: str) -> dict:
    """权威路径：yaml 的 resourcesPath.blitzModelPath / collisionMesh。

    所有路径经 `client_path()` 解析——DLC 覆盖层（`packs/`）同名路径优先于 `Data/`。
    `.sc2` 与 `.scg` **各自独立解析**：客户端可能只覆盖其中之一。
    """
    info = read_params_yaml(game_data, nation, stem)
    res = {"nation": nation, "stem": stem, "yaml": True}
    sc2_rel = f"3d/{info['blitzModelPath']}.dvpl"
    res["model_sc2"] = client_path(game_data, sc2_rel)
    res["model_scg"] = client_path(game_data, sc2_rel.replace(".sc2.dvpl", ".scg.dvpl"))
    csc2_rel = f"3d/Tanks/{info['collisionMesh']}.dvpl"
    res["coll_sc2"] = client_path(game_data, csc2_rel)
    res["coll_scg"] = client_path(game_data, csc2_rel.replace(".sc2.dvpl", ".scg.dvpl"))
    # 贴图搜索根（按优先级）：模型目录（可能是 packs）→ 同相对路径的 Data 目录。
    # 必须多根：packs 只覆盖 .sc2/.scg，其引用的贴图仍住在 Data（见 TexStore docstring）。
    roots = [res["model_sc2"].parent]
    data_dir = game_data.joinpath(*pathlib.PurePosixPath(sc2_rel).parent.parts)
    if data_dir != roots[0]:
        roots.append(data_dir)
    res["tex_roots"] = roots
    return res


def export_vehicle_model(sc2_path: pathlib.Path, tex: TexStore, mode: str, stem: str,
                         *, embed_track_damage: bool = False,
                         scg_path: pathlib.Path | None = None,
                         game_data: pathlib.Path | None = None) -> tuple[bytes, dict, bool]:
    glb = Glb(share_payloads=embed_track_damage)
    generator = "wotb-agent local sc2 exporter"
    if not embed_track_damage:
        roots, stats, inactive = export_visual(
            sc2_path, glb, tex, mode, stem, capture_phase=True, scg_path=scg_path, game_data=game_data)
        return glb.finish(roots, generator, inactive), stats, False
    scene = read_sc2(decode_dvpl(sc2_path.read_bytes()))
    geo = Geometry(scg_path if scg_path is not None
                   else sc2_path.with_name(sc2_path.name.replace(".sc2.dvpl", ".scg.dvpl")))
    roots, stats, inactive = export_visual(
        sc2_path, glb, tex, mode, stem, scene=scene, geo=geo, capture_phase=True, game_data=game_data)
    tracks, _, _ = export_visual(
        sc2_path, glb, tex, mode, stem, scene=scene, geo=geo, track_damage=True, game_data=game_data)
    scenes = [{"nodes": roots, "extras": {"wotbTrackDamageScene": None}}]
    if inactive:
        scenes.append({"name": "wotb_inactive_states", "nodes": inactive,
                       "extras": {"wotb": {"role": "inactive_hide_elements", "defaultVisible": False}}})
    if tracks:
        scenes[0]["extras"]["wotbTrackDamageScene"] = len(scenes)
        scenes.append({"name": "wotb track damage", "nodes": tracks})
    return glb.finish([], generator, preview_scenes=scenes), stats, bool(tracks)


def export_track_damage(sc2_path: pathlib.Path, tex: TexStore, mode: str, stem: str,
                        out: pathlib.Path, *, scg_path: pathlib.Path | None = None,
                        game_data: pathlib.Path | None = None) -> int:
    glb = Glb()
    roots, _, _ = export_visual(sc2_path, glb, tex, mode, stem, track_damage=True, scg_path=scg_path, game_data=game_data)
    file = out / "track_damage.glb"
    if not roots:
        file.unlink(missing_ok=True)
        return 0
    data = glb.finish(roots, "wotb-agent local sc2 exporter")
    file.write_bytes(data)
    return len(data)


def export_tank(game_data: pathlib.Path, tank_id: int, nation: str, stem: str,
                out_root: pathlib.Path, mode: str = "semantic", max_tex: int = 0,
                track_damage_only: bool = False, embed_track_damage: bool = False) -> dict:
    """导出单辆的模型、装甲与可选断带变体。"""
    st = {"tank_id": tank_id, "nation": nation, "stem": stem}
    try:
        res = resolve_tank(game_data, nation, stem)
    except (OSError, ValueError, Sc2ParseError) as error:
        st["error"] = f"model paths: {error}"
        return st
    out = out_root / str(tank_id)
    out.mkdir(parents=True, exist_ok=True)
    st.update({"model_sc2": str(res["model_sc2"]), "yaml": res["yaml"]})
    if not res["model_sc2"].exists():
        st["error"] = "visual .sc2 missing"
        return st
    try:
        tex = TexStore(res["tex_roots"], max_tex)
        if track_damage_only:
            st["track_damage_bytes"] = export_track_damage(
                res["model_sc2"], tex, mode, stem, out, scg_path=res["model_scg"], game_data=game_data)
            return st
        data, s, tracks_embedded = export_vehicle_model(
            res["model_sc2"], tex, mode, stem,
            embed_track_damage=embed_track_damage, scg_path=res["model_scg"], game_data=game_data)
        (out / "model.glb").write_bytes(data)
        rows = s.get("nativeCamoPhase") or {}
        (out / "phase.json").write_text(
            json.dumps({"schema": 1, "batches": rows}, ensure_ascii=False) + "\n", encoding="utf-8")
        st.update({k: s[k] for k in ("nodes", "meshes", "tris", "materials")})
        # 2026-10-10 修正的足迹（静态变换烘焙/状态过滤只在少数车非零，见模块 docstring）
        for k in ("static_baked", "state_containers_off", "state_nodes_dropped", "inactive_scene_nodes"):
            if s.get(k):
                st[k] = s[k]
        st["tex_fail"] = s["tex_fail"]
        st["model_bytes"] = len(data)
    except Exception as e:  # noqa: BLE001
        st["error"] = f"visual: {type(e).__name__}: {e}"
        return st
    try:
        if embed_track_damage:
            (out / "track_damage.glb").unlink(missing_ok=True)
            st["track_damage_embedded"] = tracks_embedded
        else:
            st["track_damage_bytes"] = export_track_damage(
                res["model_sc2"], tex, mode, stem, out, scg_path=res["model_scg"], game_data=game_data)
    except Exception as e:  # noqa: BLE001
        st["error"] = f"track damage: {type(e).__name__}: {e}"
    if res["coll_sc2"].exists() and res["coll_scg"].exists():
        try:
            g2 = Glb()
            croots, cs = export_collision(res["coll_sc2"], res["coll_scg"], g2)
            cd = g2.finish(croots, "wotb-agent local sc2 exporter")
            (out / "collision.glb").write_bytes(cd)
            st["coll_plates"], st["coll_tris"], st["coll_bytes"] = cs["plates"], cs["tris"], len(cd)
        except Exception as e:  # noqa: BLE001
            st["error"] = f"collision: {type(e).__name__}: {e}"
    else:
        st["error"] = f"collision files missing: {res['coll_sc2']}, {res['coll_scg']}"
    return st


def _export_one(payload: tuple) -> dict:
    """ProcessPool 的模块级 worker（Windows spawn 下闭包不可 pickle，参数一律走可序列化值）。"""
    game_data, tank_id, nation, stem, out_root, mode, max_tex, track_damage_only, embed_track_damage = payload
    return export_tank(pathlib.Path(game_data), tank_id, nation, stem,
                       pathlib.Path(out_root), mode, max_tex, track_damage_only, embed_track_damage)


def _write_status(path: pathlib.Path, state: dict) -> None:
    state["updated_at"] = time.strftime("%H:%M:%S")
    write_status(path, state)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--game-data", type=pathlib.Path, default=None,
                    help="客户端 Data 目录（缺省按常见 Steam 路径自动探测）")
    ap.add_argument("--pb", type=pathlib.Path, default=REPO_ROOT / "data" / "tanks.pb")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/cache/local_models"))
    ap.add_argument("--tank", action="append", default=[],
                    help="tank_id（可重复）；与 --all 互斥")
    ap.add_argument("--all", action="store_true", help="导出 tank 表全部车辆")
    ap.add_argument("--texture-mode", choices=["semantic", "none"], default="semantic")
    ap.add_argument("--max-tex", type=int, default=0, help="贴图最长边上限（0=不缩放，保持客户端原始尺寸）")
    track = ap.add_mutually_exclusive_group()
    track.add_argument("--track-damage-only", action="store_true", help="只导出旧版独立断带模型")
    track.add_argument("--embed-track-damage", action="store_true", help="在车辆 GLB 内共享基础模型与断带资源")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--list", action="store_true", help="只列出 tank_id → 模型名")
    args = ap.parse_args()

    table = read_tank_table(args.pb)
    if args.list:
        for tid in sorted(table):
            t = table[tid]
            print(f"{tid}\t{t['nation']}\t{t['stem']}")
        return 0

    game_data = args.game_data or default_game_data()
    if not game_data.is_dir():
        print(f"!! 客户端 Data 目录不存在: {game_data}（用 --game-data 指定）", file=sys.stderr)
        return 2

    if args.all:
        targets = [(tid, t["nation"], t["stem"]) for tid, t in sorted(table.items())]
    elif args.tank:
        targets = []
        by_stem = {t["stem"]: tid for tid, t in table.items()}
        for s in args.tank:
            tid = int(s) if s.isdigit() else by_stem.get(s)
            if tid is None or tid not in table:
                print(f"!! 未知坦克: {s}", file=sys.stderr)
                return 2
            targets.append((tid, table[tid]["nation"], table[tid]["stem"]))
    else:
        print("!! 需要 --tank <id> 或 --all", file=sys.stderr)
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    status = args.out / "_export_status.json"
    state = {"total": len(targets), "done": 0, "failed": 0, "finished": False,
             "texture_mode": args.texture_mode, "results": [], "failures": []}
    started = time.time()
    _write_status(status, state)
    print(f"客户端: {game_data}\n输出:   {args.out}（BlitzKit 缓存 data/cache/models/ 不受影响）"
          f"\n贴图口径: {args.texture_mode}  车辆数: {len(targets)}", flush=True)

    payloads = [(str(game_data), tid, nat, stem, str(args.out), args.texture_mode, args.max_tex,
                 args.track_damage_only, args.embed_track_damage) for tid, nat, stem in targets]
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for st in pool.map(_export_one, payloads):
            if st.get("error"):
                state["failed"] += 1
                state["failures"].append(st)
                print(f"[fail] {st['tank_id']} {st['stem']}: {st['error']}", flush=True)
            else:
                state["done"] += 1
                state["results"].append(st)
            if (state["done"] + state["failed"]) % 25 == 0:
                state["elapsed_sec"] = round(time.time() - started, 1)
                _write_status(status, state)
                print(f"  {state['done'] + state['failed']}/{len(targets)}", flush=True)

    state["finished"] = True
    state["elapsed_sec"] = round(time.time() - started, 1)
    _write_status(status, state)
    print(f"完成：成功 {state['done']}，失败 {state['failed']}，耗时 {state['elapsed_sec']}s")
    return 0 if state["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
