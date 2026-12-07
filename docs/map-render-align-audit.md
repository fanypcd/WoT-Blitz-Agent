# 3D 回放地图渲染 × 客户端：差异总账与对齐清单

> 全量对照总账（本仓导出物 + WotbTools 现役渲染 + 客户端 36 图实测普查）：
> 逐项列"客户端怎么做 / 我们怎么做 / 后果 / 对齐收益 / 现役状态 / 归类"。
> 原 `map-lighting-plan.md`（光照专项设计）与 `map-quality-enhancement-plan.md`（画质增强候选项）已完成主体落地并归档删文，其未落地候选项与实测证据表已收编于本文 §四，未定口径统一收编于本文 §五；可行性报告（含 36 图参数表）可经 `tools/export_map_lighting.py` 从客户端重导。
> 2026-11-29 的水面与天空实现更新见 [11.22.0 极致水面与天空动画](game-data-sources.md#11220-极致水面与天空动画)，流水、烟云与滚动图层更新见 [11.22.0 地表和效果层动画](game-data-sources.md#11220-地表和效果层动画)，地图骨骼动作、事件切换与动态雾见 [地图动作、事件和动态雾](game-data-sources.md#地图动作事件和动态雾)，常驻粒子契约见 [§5.6c](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)。

---

## 结论（TL;DR）

三方对照共 **40 条**（§三逐条列出，另 1 条 D1 为已对齐基线），按性质分四类（现役状态以 §三各行为准）：

- **错误 15 条**：烘焙光照图（A3）、线性曝光与出屏归一（A2，固定归一曝光已落地、自动曝光放弃）、逐图太阳/环境色/IBL（A1）、软混合/光图判据/裁切判据（B6/B7/B8）、原生分辨率贴图（C1）、GLB 各向异性（C2）、地面采样空间核实（C3，已对齐）、地形相位/贴地 LOD/岸线量化/水下件/贴地贴花（D3/D4/D7/D6/D8）、关闭 `flatShading`（I4）——**15 条均已修复或核实对齐**。
- **缺失 14 条**：天空穹与云层动画（E1，已修复）、Mesh 水面 MEDIUM/HIGH 反射/太阳高光/ULTRA 折射（F1，已落地）、水体主体 `WaterRenderObject`（F2，导出 + `waterMerge.ts` 消费已落地）、单级太阳阴影与接地/轮廓阴影（G1，部分落地；CSM 与 `SHADOW_RECEIVER` 批次接收仍缺）、`DETAIL` 细节层（B1，已修复）、`ENVIRONMENT_MAPPING` 环境反射（B2，已修复）、软透明与滚动/流向效果层（B5，已修复）、`TILED_DECAL_MASK`（B4，本版零对象）、岸线淡化（D5，已实现）、地面碾压痕（D2，已落地；弹坑/血迹不做）、状态切换器 + 骨骼网格（P3，已修复）、草系统（H1，28 图 500 档几何 + 逆 CDF 采样 + 60k 实例已修复）、静态 Flora 簇（H3，4 图已修复）、投影贴花（B9，plant 490 数据随包、消费端待真投影）、动态光源（A5，6 图 142 数据随包、消费端待接）。
- **画质档/取舍差异 7 条**：均衡档俯视烘焙底图与 `QUALITY_FEATURES` 分档（I1，P1 档位语义表已落地）、战场静帧贴花（B3，本版无铺展对象）、树逐实例风相位（H2）、只导 LOD0（I2）、全场景 `DoubleSide`（I3）、ULTRA 档 PBR 路径（A4）、**场景动画（I6，部分接入：诺曼底/矿山/荷兰进场、开战与破坏骨骼动作及状态切换已落地，其余 `AnimationComponent`/`RotationControllerComponent` 仍停于初始姿态）**。
- **雾与粒子 2 条（部分接入）**：雾（E2，荒原按 `dynamic_fog.yaml` 线性距离曲线已接入，粒子按 `enableFog`/`mapFog` 门控；其余地图常规雾与半空间/大气雾暂不接，`lighting.json.fog` 留档）；FX 粒子系统（J1，全图统一按动作事件区分进场常驻、开战与状态激活导出已支持子集，含诺曼底空爆嵌套子发射器/频率风火星/扬尘火光、矿山炮口火焰、荷兰软深度发光/网格流图与矿山/荷兰船毁尘土/背景光晕；其余未支持粒子与通用战斗事件 FX 仍 fail-closed 或归属 WotbTools `battleFx`）。地图边界（I5）已从非目标移出并落地（33 图按变体分组）。

---

## 一、客户端地图渲染的构成（实测普查：36 图、约 9.3 万个渲染批次）

按批次所属材质的 shader 族统计（`tools/export_map_glb.py::collect_renderables` 同源口径，逐批次沿 `parentMaterialKey` 链解析材质文件）：

| shader 族 | 批次 | 客户端行为 |
|---|---:|---|
| `materials` + `MATERIAL_LIGHTMAP`（烘焙路径） | **55,082** | albedo × 烘焙光照图(UV1) × 2 + 动态阴影混合 |
| `speedtree-materials`（叶卡/树） | 28,411 | SH/顶点色染色 + billboard 叶卡 + 风摆 |
| `pbr`（UBER 档） | 6,361 | PBR + IBL + `pbrLightmap`(RG: 方向阴影/AO) |
| `lit-materials`（`BlinnPhongAllQualities`，含 spherical-lit） | 2,378 | 动态受光（太阳 + 阴影），无烘焙光图 |
| `materials` 无光图（unlit textured） | 114 | albedo × 动态阴影 |
| `water-*` | 40 | 逐档水面着色（反射/折射/浪/泡沫；另含 WRO 水体主体 20 批） |
| `skyobject` | 36 | 天穹 unlit + flowmap 云动画 |

**两个必须记住的陷阱**：

1. **`Standard*AllQualities` 是"按画质档切 shader"的模板**：`StandardLightmapAllQualities` = ULTRA→`PBR.material`、其余→`Textured.material`；`StandardAllQualities` = ULTRA→PBR、其余→`BlinnPhongAllQualities`；`StandardSpeedTreeAllQualities` = ULTRA→`PBRSpeedTree`、其余→`SpeedTree.SphericalLit`；`StandardLandscapeAllQualities` = ULTRA→`PBRLandscape`、其余→`TileMaskAllQualities`。用它的 5 张图（02/03/13/15 等）在不同画质档下对应两套着色路径与两套光图资产（`lightmapAtlases/` vs `pbrLightmapAtlases/`）。
2. **光照图绑定在材质链上**：批次 → 叶子 NMaterial（`textures.lightmap` + `uvScale/uvOffset`）→ 父级材质（albedo）。特征计数：绑定光照图 **42,651**、`envReflectionMask` **535**、`detail` **437**、`decal` **273**、天空 `flowmap` **54**、`TILED_DECAL_MASK` 零启用。

---

## 二、审计基线摘要

初版基线（2026-10 审计起点）：`scenery.glb` 仅含几何与封顶 1024² 的嵌入 albedo，无 UV1/光照图/IBL/天空/WRO 水体/草/动态光/贴花；消费端（WotbTools）全场景降级为 `MeshLambertMaterial(flatShading, DoubleSide)` + 硬编码双光 + `SCENERY_LAMBERT_EXPOSURE=0.75` + `ACESFilmic@1.15`，天穹隐藏且无阴影。
现役状态已全部迁至 §三各行与 §四候选项表，不再在正文重复基线过程。

---

## 三、差异总账（40 条；D 区为追加审计顺序，编号非排列序）

标注：**〔错误〕** = 口径不一致且有偏差；**〔缺失〕** = 客户端有我方无；**〔画质〕** = 档位/取舍差异。

### A. 光照与色调

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| A1 | 逐图太阳（色/强度/方向/环境色）+ 逐图雾 + IBL | **已落地**：`tools/export_map_lighting.py` 导出逐图 `lighting.json`、`ibl.webp` 与天空，太阳方向/色/强度 + 环境色 + IBL 已接线；雾（E2）仅荒原接入线性动态雾、其余留档；烘焙光照图见 A3 | ★★★ | 〔错误→已修复〕 |
| A2 | 出屏 = 线性 × 运行时自动曝光（发布版 filmic 注释掉） | **已落地（固定归一曝光）**：`LinearToneMapping`，不留出屏旋钮；因无自动曝光且 36 图太阳 intensity 跨 3–14，消费端按 **`toneMappingExposure = DEFAULT_SUN_INTENSITY / sun.intensity`（钳 `0.05–4`）**把整图亮度归一到基准档，保留夜图/冷图色相与太阳:环境:IBL 比例。2026-11-17 曾试 L2 64px 均值自动曝光（被天空主导致诺曼底发黑）并按用户裁示撤回；若重试需改直方图分位数/中心加权。legacy 材质 raw 出屏与客户端同构（见 C3） | ★★★ | 〔错误→已修复（自动曝光缺口）〕 |
| A3 | 静态几何用烘焙光照图（42.6k 批次，`albedo × lightmap × 2`） | **已落地**：原始 UV1 随导 + 逐节点 extras `{atlas, scale, offset}` + `InstancedBufferAttribute aLm` + 外部 2048² 图集 WebP + 前端 unlit 材质（替代假光与 0.75 压暗）；动态阴影混合（`LMGateFactor`）与 ULTRA `pbrLightmap`（RG）未做 | ★★★ | 〔错误→已修复〕 |
| A4 | 5 张 `*AllQualities` 图在 ULTRA 走 PBR + `pbrLightmap`(RG) | 无 ULTRA PBR 地图路径（6,361 批次走非 PBR 近似链） | ★ | 〔画质〕 |
| A5 | `LightComponent` 动态光源（142 个 / 6 图：faust 61、iceworld 71、plant/rift/forgecity 各 3、neptune 1） | **数据已随包（2026-11-17）**：`lighting.json` 新增 `dynamicLights[]`（type/flags/color/ambColor/intensity/radius/falloffExponent + 客户端世界位姿）；`type` 观测全 2（推断为方向光源，需画面 A/B 定版）；**消费端（WotbTools）待接** | ★★ | 〔缺失→数据已随包；消费端待接〕 |

### B. 静态场景材质

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| B1 | `MATERIAL_DETAIL`：detail 纹理按 `detailTileCoordScale` 平铺 ×2（453 实例 / 10 图） | **已修复**：导出 `extras.detail = {texture, scale}`，前端 `makeLightmappedMaterial` 与 Lambert 补丁双路接入（10 图 scenery 增量 +2.2 MB） | ★★ | 〔缺失→已修复〕 |
| B2 | `ENVIRONMENT_MAPPING`：`envReflectionMask` + cubemap 反射（535 批次 / 5 图） | **已修复**：绑两槽判据 + 遮罩成图 + 天空等距柱状图 + `ENV_REFLECTION`（含 BlinnPhong 高光）+ 着色器编译门禁 | ★★ | 〔缺失→已修复〕 |
| B3 | `Decal.material`（UV1 贴花）+ `decal-spreading` 动态铺展 | **本版无铺展对象**：`spreadingProgress` 全内容零启用；333 个静态 `decal` 槽烘焙进 albedo 视觉等价 | ★ | 〔画质→无对象〕 |
| B4 | `TILED_DECAL_MASK` + `decalTileColor` | **本版无对象**：76 个材质文件与全量实例零启用（fail-closed 不实现；源码公式在 `materials-fp.sl:344-348`） | ★ | 〔缺失→无对象（本版）〕 |
| B5 | `ALPHABLEND`/`ALPHAMASK` 效果层 + `TEXTURE0_ANIMATION_SHIFT` 滚动 + `Textured.material` `FlowMap` 预设 | **已修复**：`FP_A8` 掩码通道独立成图 + `TEXCOORD_1` + `extras.blendLayer` 双采样器材质按回放时钟滚动；2026-11-29 补齐 `extras.surfaceFlow` 表面流向动画（见 [game-data-sources.md](game-data-sources.md#11220-地表和效果层动画)） | ★★ | 〔缺失→已修复〕 |
| B6 | `enabledPresets.AlphaBlend` + `BLEND_BY_ANGLE` 视角淡出软混合（48 实例 / 2 图：medvedkovo 1、idle 47） | **已修复**：导出器读 `enabledPresets` + `angleBlendBounds/Power/Inversion` → `alphaMode=BLEND` + `extras.alphaBlend/blendByAngle`；前端 `makeBlendByAngleMaterial` 按客户端公式复刻并绕过伪透明裁切 | ★★ | 〔错误→已修复〕 |
| B7 | 光照图仅在 `MATERIAL_LIGHTMAP` define 下采样 | **已修复**：`lightmap_capable` 判据（材质顶层 define / `LightMap` 预设 / `*LightmapAllQualities*` 模板族），修复 111 实例 / 7 图（如 medvedkovo 群山误乘暗光图） | ★★ | 〔错误→已修复〕 |
| B8 | alpha 裁切仅在声明 `ALPHATEST` 时启用 | **已修复**：`alpha_test_capable` 门禁（SpeedTree 豁免），修复 plant `walls.sc2` 等 `Detail.material` 不透明墙板被误裁 | ★★ | 〔错误→已修复〕 |
| B9 | `DeferredDecalComponent` 投影贴花（490 实例 / 仅 plant）：单位盒深度反投影，贴图绑 `atlasInfo`（`decals/atlas0.tex`），blending = 1 AlphaBlend×64 / 2 Additive×66 / 5 Multiplicative×360 | **数据已随包（2026-11-17）**：导出 `<space>.decals.json` + `<space>.decal_*.webp`（2048² 无损）→ 包内 `map/<key>/decals.json` + `decal_*.webp`（`atlas` 无实体 fail-closed 丢弃）。消费端真投影（深度重建）待接（见 §四 D1；淡出字段 D2 实测全 0 无对象） | ★★ | 〔缺失→数据已随包；消费端待接〕 |

### C. 贴图与采样

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| C1 | 场景贴图 1024–2048² 原生 mip | **已修复**：取消 `decode_dds/decode_pvr3` 的 1024 上限（`max_dim=0`）、地面 2048→原生、立方图 512→1024，全量原生分辨率入包 | ★★ | 〔错误→已修复〕 |
| C2 | 贴图各向异性按画质档（ultra=8） | **已修复**：GLB 场景纹理同步启用 `applyMaterialTextureAnisotropy` | ★★ | 〔错误→已修复〕 |
| C3 | PBR 类 DXGI `*_UNORM_SRGB` 走线性 + `LinearToSRGB`；legacy DXT 无 sRGB 变体走显示空间 raw 写出 | **已核实对齐（零改动）**：两类材质并存——自定义地图材质全 `NoColorSpace`，坦克 PBR 走 sRGB；新增采样空间白名单守卫 | ★★ | 〔错误→已核实对齐〕 |

### D. 地面与结构

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| D1 | Landscape 网格 + `tilemask-fp.sl`（GLOBAL_TINT/SEPARATE_LM/SCALED_TILES/HEIGHT_BLEND） | **已对齐基线**：分层 shader + 3D 地形 + 各向异性 | — | ✅ |
| D3 | 高度图程序化网格：顶点在 texel 原位（`i/size·span`），`GetHeightClamp` | **已修复**：客户端同构补片级自适应 LOD（8×8 内部网格 + 三判据 + 两通道 morph + 最粗相邻边界对齐，最大缝 0.655→1.8e-6 m）+ `sampleHeight` 改除 `n`。共面接缝不做人工补偿，已撤除 `?poff`/`?seamfix` | ★★ | 〔错误→已修复〕 |
| D4 | 贴地薄结构净空 + `SubdivisionPatch` 三判据（屏幕半径/高度/绝对 3m） | **已修复（纯客户端口径）**：补片级细分 + 三判据 + 单向滞回（拉近立即细化、拉远 ≥40% 变粗）；历史自研折中方案（让位掩码与贴地脚印判据）已彻底撤销，禁止复活 | ★★ | 〔错误→已修复〕 |
| D5 | 水面片元按相对深度差做 `coastLine` 淡化（`RETRIEVE_FRAG_DEPTH_AVAILABLE`） | **已实现**：按 `coastLine = saturate(dNdcZ / (2·uDepthUlp))` 反推深度抢胜带，深水任意角度满反射；禁止复活"单元格上界"或"相机高分母"废弃口径 | ★ | 〔缺失→已实现〕 |
| D7 | 岸线特征解析（纯三判据 LOD） | **已对齐客户端**：撤除自研第四条 `shores` 判据（负向守卫锁死），保留根补片 2 的幂步长修复 | ★★ | 〔错误→已修复〕 |
| D6 | 水下静态件在 `ReflectionRefraction` 通道无漫反射（`VIEW_DIFFUSE=0` → `color = albedo`） | **已修复**：纯几何包围盒判据（落在水面内 0.5m 余量且低于标高 5cm）→ 走不受光 `MeshBasicMaterial`，修复 malinovka 26 / italy 1 未烘焙黑冰面；如实保留作者逐件染色 | ★★ | 〔错误→已修复〕 |
| D8 | `Decal.material`（`MATERIAL_DECAL`）不受光：`albedo(UV0) × colormap(UV1) × 2` | **已修复**：`decal_capable` + `extras.decal/decalLmAdjust/decalSeparateLm` + UV1 随导 + `makeDecalMaterial`（含 GLOBAL_TINT 与 FLATALBEDO 修复） | ★★ | 〔错误→已修复〕 |
| D2 | 地面动态贴花（碾压痕 / 弹坑 / 血迹） | **碾压痕已落地**：88/764 yaml `treadParameters` + 13 张 `*_tread` 贴图随包 `tread/`，WotbTools 几何贴花消费；**弹坑/血迹不做**（geo-decal 贴图不在数据面） | ★ | 〔碾压痕已落地；弹坑/血迹不做〕 |
| P3 | `StateSwitcherComponent` + `SkinnedMesh`（如 forgecity 61 盏信号灯灯头/悬臂） | **已修复**：白名单纳入 `SkinnedMesh`，按静止绑定姿态导出激活态 `State 0`（335/335 切换器均 `activeState=0`）；损毁态与破坏物理不导 | ★★ | 〔缺失→已修复〕 |

### E. 天空与雾

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| E1 | 天穹网格 unlit（35/36 图在 GLB）+ 方向投影 `w=0` + `FlowMap` 双相位云动画 | **已修复**：`makeSkyMaterial` 无限远方向投影 + 11.22.0 `extras.skyFlow` 流向贴图云动画（27 基础场景，回放时钟驱动、地图预览取首帧；`40_moon_mn` 见 §五 #7） | ★★★ | 〔缺失→已修复〕 |
| E2 | 逐图距离雾、半空间雾和大气散射 | **部分接入（荒原动态雾）**：荒原（`26_holmeisk_hk/blitz/dynamic_fog.yaml`）已按客户端线性视空间距离公式（`vp-fog-math.slh`）与开战时间曲线动态更新（支持地形/布景/光照图/树/草，粒子遵循 `enableFog`/`mapFog` 开关，荒原 46 层进场粒子均关闭雾采样）；其余地图常规雾与半空间/大气散射暂不接入（`lighting.json.fog` 随包留档；详见 [地图动作、事件和动态雾](game-data-sources.md#地图动作事件和动态雾)） | ★ | 〔部分接入〕 |

### F. 水

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| F1 | 四档水面着色：LOW（无） / MEDIUM（`PIXEL_LIT,FRESNEL_TO_ALPHA`） / HIGH（`+REAL_REFLECTION`+高光） / ULTRA（`+REAL_REFRACTION` 场景色+深度） | **全活跃档位已对齐**：① **MEDIUM**（均衡及以下）：`WaterPerPixelCubemapAlphablend`（双层滚动法线 + UDN + 菲涅尔 alpha + 逐图 cubemap；正俯视工具视角取 `max(fresnel, 0.32)×coastLine` 可见性下限，LOW 档已弃用）；② **HIGH**（2026-11-17）：`waterReflection.ts` 镜像相机 + 斜裁剪 + 半分辨率 RT（按 `QUALITY_FEATURES.water` 控比例与隔帧，反射 pass 剔除草/特效/标注，正俯视/水下 fail-closed 回退 cubemap）+ 客户端 BlinnPhong 太阳高光；③ **ULTRA**（2026-11-29）：`REAL_REFRACTION` 已落地——导出 `refractionDistortion`/`refractionTintColor`/`specular`（23 基础图 28 折射材质），消费端主相机捕获场景色与深度并调节近岸折射与混合（[详见 §5.6b](game-data-sources.md#11220-极致水面与天空动画)）。涟漪/泡沫/细分全 36 图零启用（不做） | ★★★ | 〔缺失→MEDIUM/HIGH/ULTRA 折射均已落地〕 |
| F2 | `WaterRenderObject`（水体主体，13 图 14 实例 / 20 批）：`WATER_RENDER_OBJECT` 分支按 `dot(localPosition.xy, texCoordTransform0.xz/.yw)` 程序化推导 UV，法线恒 `(0,0,1)` | **导出与消费合并均已落地（2026-11-17）**：白名单纳入 WRO，`wro_uv_basis` 下发 `extras.water.{texCoordTransform0,inputTangent}`（仅 WRO 下发，缺项 fail-closed，14/14 齐备 0 dropped，全库 `water_surface` 40→60 批）。**双 batch 闪烁根因**：6 张多 batch 图（rudniki/holland/pliego/lagoon/lumber/neptune）的 WRO 各有 2 个材质全等 batch = 同一水面的两套三角化（被包含块落超集外 ≤0.01%），导出按客户端原样保留，消费端 WotbTools `waterMerge.ts` 按精确几何包含判据仅渲染覆盖超集、合并互不包含的同材质水面并固定 `renderOrder`；客户端运行时近景细分（`cellSize 40 / quadSize 0.15`）保持静态网格取舍 | ★★★ | 〔缺失→已修复〕 |

### G. 动态阴影

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| G1 | 4 级 CSM（`DirectionalShadowComponent.shadowConfigHigh`，20/40/64/84 m）+ `SHADOW_RECEIVER` 批次接收 + `LMGateFactor` 光图混合 | **部分落地（2026-11-30）**：独立 `sunShadow` 模块接入**单级太阳阴影**（64/84 m 跟焦框，场景/地形投射、坦克接收；地图表面不采样以防与烘焙二次压暗；注意 three r185 PCF 使用 `sampler2DShadow` + `shadow.map.depthTexture`），接地/轮廓阴影默认开启；**4 级 CSM 与 `SHADOW_RECEIVER` 批次接收仍未实现**（见 §四 L1） | ★★ | 〔部分落地；CSM/SHADOW_RECEIVER 缺失〕 |

### H. 植被

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| H1 | Grass 系统（`VegetationRenderObject`）：60k/120k/500k 三档 VRO + 风摆 + `albedo × vegetationColor × 2.0` | **已修复（2026-11-17）**：28 图导出内嵌 500 档作者原型几何（38/39/26/5 顶点，修复低档三角形草）+ 按 `vro.lightmap` alpha 逐像素逆 CDF 分层采样（60k 实例/图，~0.7 MB，修复道路/水边误撒草）+ 逐实例 `vegetationColor` RGB（`grass-vp.sl:113-117` UV）；消费端按 128m 分块 InstancedMesh + `QUALITY_FEATURES.grass.instances`（低/均衡 0、高清/极致 60k）+ 风摆；余 8 图原生无 Grass 实体。120k/500k 更大实例包（≈6 MB/图）与草 LOD/Bend 见 §四 | ★★ | 〔缺失→已修复〕 |
| H2 | SpeedTree：SH/顶点色 + 叶卡风摆 + 逐档 LOD | 染色（`0.282094×SH×shOcclusionMult`）与叶卡已对齐；逐实例风相位未做（现统一相位） | ★ | 〔画质〕 |
| H3 | `FloraRenderObject` 静态花草簇（4 图 × 4 批：desert_train/erlenberg/pliego/lagoon） | **已修复（2026-11-17）**：纳入导出白名单走 Mesh 路径（材质族 PBR 走非 PBR 近似链，见 A4） | ★ | 〔缺失→已修复〕 |

### I. 性能与档位

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| I1 | 低档降采样/减 LOD | **档位契约已统一（2026-11-17 P1 落地）**：WotbTools `playback/quality.ts` 的 `QUALITY_FEATURES` 作为唯一跨模块档位表控制低/均衡/高清/极致的水面、草预算、阴影与贴花特性；低/均衡档维持无场景 + 俯视烘焙底图的移动端性能取舍 | ★★ | 〔画质〕 |
| I2 | `LodComponent` 按距离切 LOD | 仅导 LOD0（SpeedTree 取顶点量最大组） | 性能向 | 〔画质〕 |
| I3 | `cullMode: FACE_BACK` 为主 | 全场景 `DoubleSide`（按材质 `cullMode` 恢复单面属性能候选，见 §四） | 性能向 | 〔画质〕 |
| I4 | authored 顶点法线 | **已修复**：关闭 `flatShading`，同步至俯视烘焙页 | ★★ | 〔错误→已修复〕 |
| I5 | `MapBorderRenderObject`（51 可见实例 / 33 图，引擎内置材质 id=0） | **已修复（2026-11-17）**：按 `LabelComponent` 变体分组导出 scg 三角形带几何 + `MapBorderComponent` 视觉参数（`extras.mapBorder`：颜色/垂直区间/边缘淡出/距离淡出），消费端复刻不受光半透明红带 | ★ | 〔已修复〕 |
| I6 | 场景骨骼动作（`MotionComponent`/`StateSwitcherComponent`）、`AnimationComponent`（472 个 / 16 空间）与 `RotationControllerComponent`（14 个 / 1 图） | **部分接入**：诺曼底与矿山单根硬绑定进场飞机、诺曼底双机开战飞行与坠机残骸切换、矿山矿塔开战倒塌与碎片切换、荷兰三风车骨骼/破损切换与飞艇进场十关节蒙皮（残骸状态 2 缺目标 `Entity` 暂未触发），以及矿山/荷兰 11 对船体与残骸循环骨骼动作（随回放破坏事件切换、支持倒带）均已接入 `mapMotions`/`mapVisibility`；通用多关节、`AnimationComponent` 场景曲线与 `RotationControllerComponent` 仍未实现（详见 [地图动作、事件和动态雾](game-data-sources.md#地图动作事件和动态雾)） | ★ | 〔部分接入〕 |

### J. 效果系统

| # | 客户端 | 现役实现与关键结论 | 收益 | 类 |
|---|---|---|---|---|
| J1 | **FX 粒子系统**（`ParticleEffectComponent`，25,361 实例 / 31 图）：烟/火/水花/探照灯体等，按作者动作事件触发（进场 `act.event=1` / 开战 `onBattleStart` / 状态激活 `act.event=11`）；**岸边浪花勘误（2026-11-29 实证，推翻旧“孤儿材质”误判）**：诺曼底 `all_wawes.sc2` 下实有 **24 个可见 `Dec_nt_wawes.sc2` 平面**（`Decoration Objects=ON`），叶材质 `59086–59109` 继承父材质 `59110` 的 `waves_nt.tex` 与 `wavesMask_nt.tex`（`AlphaBlend`/`AlphaMask`/`TEXTURE0_ANIMATION_SHIFT`，滚动 `[0, 0.035]`，浪花高 z=14.570m vs 水面 z=14.551m），浪花贴片本身已随 GLB 正常导出 | **部分接入（进场 + 已覆盖开战/破坏粒子全图统一格式）**：按客户端动作事件区分进场、开战与状态激活粒子（原祖先链统计仅定位动作来源），统一导出 `extras.ambientSprites`、`extras.ambientParticles`（含 `birthWindow`、`layerLoop`、速度拉伸与原生 Fresnel、59×59 噪声表频率风与 `nestedSource` 嵌套子发射器）与 `extras.ambientMeshParticles`（SCG 网格流图）。已覆盖全图进场常驻粒子、诺曼底开战双触发空爆（16 轨 + 12 子发射器）/地面扬尘碎屑/频率风火星/地面火光、矿山 20 层开战粒子（含 2.19 s 炮口火焰）与 18 条船毁尘土、荷兰 8 层软深度发光/5 层网格流图/2 条船毁尘土，以及矿山/荷兰 `BG_Glow` 循环背景光晕（契约与缺口见 [地图动作、事件和动态雾](game-data-sources.md#地图动作事件和动态雾) 与 [§5.6c](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)）；曲线湍流、粒子条带、飞艇骨骼挂点发射、船毁金属碎片（缺 `destroyDirection`/`destroySpeed`）及通用战斗事件 FX 继续 fail-closed 或归属 WotbTools `battleFx` | ★ | 〔部分接入〕 |

---

## 四、画质增强实测证据与未落地候选项

本节收编原 `map-quality-enhancement-plan.md` 的客户端实测证据与未落地候选项（W1 动态反射、W2 极致折射、W3 反射档位、L3 云层动画、G1 草 500 档几何与逆 CDF 采样、P1 `QUALITY_FEATURES` 档位表均已落地并记入 §三；L2 均值自动曝光已撤回）。

### 4.1 客户端系统实测证据总览（shader / 材质逐字核对）

| 系统 | 客户端依据 | 关键事实 |
|---|---|---|
| 水面四档与旗标 | `Materials/Water*.material` + `water-{vp,fp}.sl` + 36 图 `.sc2` | ULTRA=`PIXEL_LIT,REAL_REFLECTION,REAL_REFRACTION`；HIGH=`PIXEL_LIT,REAL_REFLECTION,FRESNEL_TO_ALPHA`；MEDIUM=`PIXEL_LIT,FRESNEL_TO_ALPHA`；LOW=无。36 图实例旗标仅见 `SPECULAR/VERTEX_FOG/FOG_*/FLATCOLOR/WATER_RENDER_OBJECT/SHADOW_RECEIVER/SOFT_COASTLINE`；**`WATER_RIPPLES`/`WATER_TESSELLATION`/`WATER_DEFORMATION` 零实例启用（W5 无对象不做）** |
| 动态阴影 | `DirectionalShadowComponent.shadowConfigHigh` | 4 级 `ranges=20/40/64/84m`、`filterRadius=5/3/1/1`、bias、`cascadesBlendWidth`、`fadeOutWidth`、`LMGateFactor=0.5–1.5`、`landscapeLMGateFactor`、`shadowColor`、`litDiffuseSpecAmbientMult`（逐图不同） |
| 风场 | `WindComponent` | `quaternion`（风向）+ `wc.windSpeed` / `wc.windForce`（逐图） |
| 后期调色 | `ColorGrading.material` / `ExposureTonemapping.material` | 仅全局材质，**无逐图 LUT 资源**（Data 内仅 UI `grade_booster.sc2` 与坦克 `*_grade` 贴图） |
| 坦克泥污 / 履带印 | `MapDirtCoverageSettingsComponent` / `MapTreadSettingsComponent` | 逐图 `dirtColor`/`dirt_height`/`dust_normal`/覆盖清洗时间；逐图 `mtsc.color`/`treadBlending`/`shadowReceiver` |

### 4.2 未落地候选项（开工前须单独确认；渲染实现属 WotbTools）

| 编号 | 候选内容 | 依据与边界 | 收益 / 成本 |
|---|---|---|---|
| **W4** | 水面贴图精度 | cubemap 等距柱状 1024 → 原生、法线图 mip/各向异性按档 | ★ / 低 |
| **L1** | 逐图 4 级 CSM 动态阴影 | 导出 `shadowConfigHigh` 进 `lighting.json.shadow`，消费端接多级 CSM 与 `SHADOW_RECEIVER` + `LMGateFactor` 光图混合（当前 G1 仅单级太阳阴影） | ★★★ / 高 |
| **L4** | 逐图风场联动 | 导出 `WindComponent` 进 `lighting.json.wind`，草与树风摆方向/强度改读该场 | ★ / 低 |
| **G2** | 草 LOD1/2 | `cgd` 每变体 3 级 LOD（现仅导 lod0），按距离切网格；另 120k/500k 更大实例包属体积决策 | 性能向 / 低-中 |
| **G3** | 草 `VEGETATION_BEND` | `grassBendWeight` 相机贴近压低草；需核实材质属性是否全内容缺省（全 0 则无对象） | ★ / 低 |
| **D1 / D3** | 投影贴花真投影 & 地形贴合 | 补齐 B9：现 `<space>.decals.json` 数据随包，消费端由盒中心贴片升级为深度反投影或高度场细分贴合 | ★★ / 中 |
| **D2** | 贴花淡出参数（**实测无对象，不做**） | 全量 `<space>.decals.json`（plant 490 条）中 `fadeDistance`/`verticalFadeWidth`/`backSideFade` 恒为 `0 / 0 / false`，且 shader 无直接映射证据；字段保留契约，出现非零实例再实现 | — |
| **P2** | 坦克动态泥污 | `MapDirtCoverageSettingsComponent` 逐地形覆盖/清洗，需与坦克材质路径联动 | ★ / 中 |
| **P3** | 履带印逐图参数对齐 | `MapTreadSettingsComponent`（`color`/`treadBlending`/`shadowReceiver`）对齐现有 `treadMarks` | ★ / 低 |
| 其余 | 树逐实例风相位（H2）、场景多 LOD（I2）、材质 `cullMode` 单面剔除（I3）、ULTRA PBR 路径（A4）、其余场景动画（I6，通用多关节/`AnimationComponent`/`RotationControllerComponent`）、其余雾分支（E2，半空间/大气雾）与未覆盖粒子（J1） | 见 §三对应行 | 见 §三 |

---

## 五、未定口径

1. **客户端画质档默认值**：决定 §一陷阱 1 的 5 张图走 PBR（ULTRA）还是 Textured/lit。
2. **exposure 数值**：`ExposureTonemapping` 的 `[auto][a]` 属性随包 YAML 内未见；客户端为运行时自动曝光，无静态值可抄（现采用 `DEFAULT_SUN_INTENSITY / sun.intensity` 固定归一曝光，见 A2）。
3. **`materialLightmapAdjustment` 缺省语义**：场景光照图材质 2497/2497 无该属性 ⇒ 应为恒等；需一次实测确认后才能在复刻式里省掉该项。
4. **太阳方向约定缺一次画面 A/B**：`光源局部 −Y 轴`为唯一自洽解（36/36 图仰角 21.5°–65.7°，其余 5 个候选轴在 8–12 张图上算出"太阳在地下"，已穷举排除），但缺一次与客户端画面的 A/B 对照。约定正文与换算在 `tools/export_map_lighting.py` docstring（`sun_direction_from_quaternion` / `CONVENTION`）；若证伪只需改该文件，消费端字段名不变。
5. **光照图采样余项**：`textureSampleStates` 的 wrap/filter 位、mip 选择与 `×2` 的相对顺序未逐位 A/B 定版（采样空间一项已定案，见 C3）。
6. **`ibl.environmentMultiplier` / `environmentGroundFactor` 的作用点**：随图取值 0.8–4.0 / 0.4–0.8，未出现在旧式 IBL 生成着色器里；**车库管线新进展**：已从客户端 `cubemap-mipmap-copy-fp.sl` 实证 `SRGBToLinear → pow(sample, environmentGamma) × saturate(N.z + environmentGroundFactor * 2)` 并由 `tools/wotbtools/wotb_cube.py::apply_ibl_response` 烘进车库全景图、`environmentMultiplier` 留待运行时线性相乘（见 [tank-garage-client-re.md](tank-garage-client-re.md#车库光照)）。地图侧 `tools/export_map_ibl.py` 当前仍经 `scene.environmentIntensity` 施加 multiplier，是否同步该响应曲线待一次地图画面 A/B 确认。
7. **`40_moon_mn` 天空实体**：无天穹节点（其天空走 `objects/images/spacedome.tex`），该图天空仍走纯色背景兜底。

---

## 六、附录：普查数据与复现

- **批次家族普查**（36 图，同源 `tools/export_map_glb.py::collect_renderables`）：绑定光照图 **42,651** 批次、`speedtree` **28,411**、`pbr` **6,361**、`lit` **2,378**、`unlit textured` **114**、`water`（Mesh 类）**40**、`sky` **36**；`envReflectionMask` **535**、`detail` **437**、`decal` **273**、天空 `flowmap` **54**。
- **渲染类与组件全量普查**（36 图 `.sc2` 全量解析）：`Mesh` 47,103 / `SpeedTreeObject` 6,138 / `SkinnedMesh` 342 / **`WaterRenderObject` 14（13 图 / 20 批，合并 Mesh 后 `water_surface` = 60 批，0 fallback / 0 dropped）** / `DeferredDecal` 490（仅 plant） / `VegetationRenderObject` 71（草层导出 28 图 × 60,000 实例，4 变体 38/39/26/5 顶点 500 档原型；8 图原生无草） / `MapBorderRenderObject` 51（33 图三角形带，desert_train 4,086 顶点） / `FloraRenderObject` 4（4 图 × 4 批）；组件面 `ParticleEffectComponent` 25,361（31 图；进场、开战与状态激活粒子按支持子集全图统一导出）、`LightComponent` 142（6 图）。
- **客户端贴图规格抽样**：地面 colormap 2048² **DXT3**（alpha 通道即光照图）、光照图图集 2048² DXT1 + 12 mip、建筑 albedo 1024² DXT1、`00_global_content` 抽样 400 张中 DXT1 351 / DXT5 29 / DXGI-BC1_UNORM 15 / DXT3 5。
