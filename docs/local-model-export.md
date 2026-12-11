# 坦克模型的本机自产管线与两来源对照

> 坦克模型本机自产管线的实现记录与两来源对照。**现役口径**：`data/cache/models/`
> 整体为本机导出（与 `local_models/` 逐辆逐字节一致），随 Alibaba asset origin 发布——现状与接线见
> [data-inventory.md](data-inventory.md) §一 #8 与 §三。以下全量对照基准为 **2026-10 初始 735 辆语料**
> （现役 11.22.0 正式版已扩至 **742 辆**）。

## 0. 结论

在 2026-10 全量 735 辆对照语料上，本机客户端自产的 GLB 与 BlitzKit 产物在**逐属性原始字节与节点顺序**口径下等价
（2026-10-10 起有 **23 辆有意分歧**；2026-10-17 `hide_elements` 状态过滤扩至 **111 辆**，见 §5）：

| 产物 | 等价（2026-10 735 辆基准） | 说明 |
|---|---|---|
| `collision.glb` | **735 / 735** | 节点集合/顺序 + POSITION/NORMAL/索引原始字节全等 |
| `model.glb` | **623 / 735** | 同上，另含 TEXCOORD_0/1/2；差异 = 1 辆 BK 侧独有行为（21281，§5）+ **111 辆本管线有意修正**（§5.1，静态变换烘焙 / 状态过滤；12849 同时属 BK 侧行为，按并集计一次） |

并排渲染（同一相机/同一光照，**认 `alphaMode: MASK` 镂空**）大多逐辆轮廓 IoU = 1.000，像素 MAD 0.1–1.6（0–255 量纲）；少数含履带镂空的车 IoU 0.966–0.998，成因与 §4.2 的 PVR3 baseColor 相位残差同源。25 辆跨九系抽样 + 8 辆定点抽样 + 老式车（BT-2/StuG III/RenaultFT/PzIV）结果一致。贴图**槽位集合**与 BlitzKit 全部对齐（731/735 图片数完全相同、无一辆缺槽位），逐槽位像素一致度见 §4.2。

> 口径提醒：早期不认 alpha 的 IoU=1.000 只覆盖实体轮廓；按 glTF 语义丢弃 `alpha < alphaCutoff` 的顶点后暴露的 0.966–0.998 为既有 PVR3 残差，非新引入。

## 1. 工具

```bash
# 导出（并行；进度原子写入 <out>/_export_status.json，与 export_map_glb.py 同约定）
python tools/export_tank_glb.py --all                        # 全量 → data/cache/local_models/<id>/
python tools/export_tank_glb.py --tank 9489 --tank 7169
python tools/export_tank_glb.py --all --texture-mode none    # 只比几何，最快
python tools/export_tank_glb.py --game-data <Data 目录>       # 缺省按常见 Steam 路径探测
python tools/export_tank_glb.py --list                       # tank_id → 游戏模型名
```

输出布局与现役缓存平行（均落在 `data/cache/`，`.gitignore` 已覆盖）：

```
data/cache/models/<tank_id>/{model,collision}.glb        ← 现役源（2026-10-07 起 = 本机自产，同步自 local_models）
data/cache/local_models/<tank_id>/{model,collision}.glb  ← 本机导出落点（与上者逐辆一致）
```

## 2. tank_id → 游戏模型名

导出器直接从 `data/tanks.pb`（field1 = `tank_id`、field11 = `nation`、**field32 = 游戏模型名**；field2 为 slug 不可用于定位）派生映射，并按 `3d/Tanks/Parameters/<nation>/<模型名>.yaml` 的 `resourcesPath.{blitzModelPath,collisionMesh}` 解析权威资产路径。路径缺失、冲突或模型文件读取失败时报告车型和源文件。完整桥表见 [game-data-sources.md](game-data-sources.md) §2.4 与 §三。

`dump-tank-data` 从视觉 GLB 的默认场景递归收集部件名，兼容多根和包装节点。视觉与装甲查看统一按 `models.pb` 提供的客户端部件号匹配，完整配置契约见 [game-data-sources.md](game-data-sources.md#23-modelspb-的内容--游戏-xml--几何)。

旧包配置可用 `wotb-agent dump-tank-data --from-pack <pack> --out <new-tank-dir>` 刷新。
该命令按包内 `data/models.pb` 的模块 ID 联表，补充 `turret_node`、`gun_node` 和 `model_has_turret`。已部署的客户端仍读取旧排序字段，因此存量包补件保留其值。全量导出继续生成新排序索引。
验证完整包后才写入新目录。缺少车型、配置或有效视觉部件时汇总错误。需发布时把变更文件原子替换到未 stamp 的候选包，再重算并校验 manifest。

碰撞侧仅使用客户端场景中存在的装甲渲染批次。11.22.0_1 的 742 辆车中，115 辆共 149 个配置部件号没有同号碰撞网格。逐项复查客户端 SC2 后确认这些编号没有可导出的对应批次，包含固定战斗室及只提供视觉网格的炮管。部件缺省时不能借用其他变体的装甲板。

## 3. 实现铁律（违反任一条都会静默出错）

1. **UV 偏移随 `vertexFormat` 变化，不能硬编码 floats 6:8。** 顶点流 UV0 偏移由 `vertexFormat` 位掩码确定：`bits{0,1}` → 24 B（floats 6:8，如 E-100）；`bits{0,1,2}` → 28 B（floats 7:9，中间 4 字节实测为 NaN，如 P44_Pantera）。按 6:8 硬读会整列错位（影响 59 辆）。实现见 `Geometry.uvs()`；偏移由格式位确定性给出，只防整列非有限值，**不要**加数值幅度上限（UV 平铺可合法超过 1，实测 89.9），也不要求全有限（含 NaN 交由 `canon_nan` 规范化）。
2. **每个部件要导出所有通过筛选的批次，而不是只取一个。** 批次激活规则与地图一致（`lodIndex ∈ {0, -1}` 且 `switchIndex ∈ {activeState, -1}`），但同一部件可有 `0000`/`0001` 两个 LOD0 批次（`SU-152_exp`/`PzVI_Tiger_P`/`Cruiser_Mk_II` 等），只取一个会漏几何。`Shadow_Material` 批次丢弃。
3. **实体必须有 `LodComponent`。** 主体部件全部具备；游离对象（`Object117`/`polySurface2`）、动画骨持有节点（`hull_anim_bore`）、引用子场景（`EagleSpirit2.sc2`）均不具备，BlitzKit 同样不含。
4. **不要按"动画骨骼"排除 `_anim_*`。** 骨架子树（`gun_03_mask_anim_tower`/`umbrella_anim`/`..._fish_anim`/`hull_panels_anim_1` 等）必须保留，按名字排除会丢 5 辆几何；应排除的是烘焙 LOD 变体实体（`_lod\d`，如 `chassis_track_R_lod2`）。
5. **坦克不做实体可见位过滤；StateSwitcher 的默认 scene 只挂激活态。** 进场隐藏且不在 StateSwitcher 内的 `visibility=2` 子树（如 `hull_hide_elements_skin3`）保留——这与地图导出规则相反，切勿混用。`*_hide_elements_switch` 的状态子实体遵循铁律 15，非激活 `_nc_skin` 等放备用 scene `wotb_inactive_states`（默认不显示）。
6. **老式车贴图内联槽名为 `albedo` / `normalmap`**（非 `baseColorMap`/`baseNormalMap`，且无 RM/MISC）；缺内联时走命名约定 `3d/Tanks/<Nation>/images/<材质名去 _mtr>`（后缀 `_NM`/`_RM`/`_MISC`/`_MASK`），覆盖率 734/735。⚠️ 材质名到文件名的还原须**按 stem 前缀**处理（材质名把 `-` 写成 `_`），禁止全局 `_`→`-`（会改坏 `M6E2BP_grill` 等真实下划线）。
7. **NaN 规范化到 `0x7fc00000`，索引按最大索引自适应 uint16。** 客户端源含 `0xffc00000`（E-100.scg 54 处），规范化后才能与 BlitzKit 逐字节等价。
8. **碰撞按装甲板号切连续 run**，命名 `<part>_armor_<N>`，与客户端三角序一致（735/735）。
9. **`.tex` 路径按 base 目录相对解析（`../` 必须归一化，不能剥前缀）。** 跨目录复用贴图写作 `../German/images/Hetzer_GuP.tex`；剥掉 `../` 会拼出不存在路径（曾致 196 辆丢槽位、`G09_Hetzer_GuP` 零贴图）。
10. **扩展名回退链必须包含 `.dx11.pvr.dvpl`。** 部分槽位 PC 包内仅有 pvr 无 dds（如 `BT-2_track`），影响 160 辆。解码复用 `export_map_glb.py` 的 `decode_pvr3()`。⚠️ **保留 PVR3 的垂直翻转**：坦克侧 DDS 不翻、PVR3 翻（13/13 实测翻转后更接近，545 `T1_track` MAD 43.6→23.1），切勿"对齐 DDS"去掉翻转。
11. **`alphaTest` 材质判据是"`alphatestThreshold` 属性存在且色贴图 alpha 真有变化"。** `alphaCutoff` 直接取该属性值（0.3/0.05/0.5/0.03 逐值一致）；仅凭属性存在会误判 24%（169 例），加 alpha 变化判据后 **1561/1575（99.1%）** 一致。⚠️ 早期曾误用 `attenuationBoxPosition` 致 407 个 MASK 变不透明，且 `_encode_webp` 强转 RGB 丢掉 1088 个 alpha，导致履带渲染为实心板——修正后 alpha 缺失归零。
12. **UV 集要把 `vertexFormat` 里出现过的全部导出（bit3/4/5 = UV0/UV1/UV2，各 8 字节）。** 实测 139 辆有 UV1、18 辆有 UV2（客户端用 UV1 采样镂空/贴花层），偏移确定性为 `low`/`low+8`/`low+16`，导成 `TEXCOORD_0/1/2`（733 辆原始字节全等、存在性零相反）。
13. **`doubleSided` 与 `alphaMode` 无关，判据是客户端 `customCullMode == 0`**（DAVA cull mode NONE = 不剔除 ⇒ 双面）。全量 **1598/1598 零反例**（810 双面、786 缺省 + 2 个 `=2` 单面）。⚠️ 该字段可能仅存在于皮肤变体 `configArchive_N`（如 `F34_ARL_V39_BP_flag_R_mtr`/`It115_Rinoceronte_mtr`），`_flatten()` 必须一并带出；严禁与 MASK 绑死（旧绑定致 29 个材质出错）。
14. **静态变换：非姿态节点的累计局部 TRS 烘进顶点，姿态节点与场景根不烘**（2026-10-10）。姿态节点 = `hull`/`turret_NN`/`gun_NN`/`gun_NN_mask`/`chassis_*`（运行期被矩阵覆盖，烘了会错位，如 Pershing `gun_01` 作者残值 `+0.478z` 会让炮管穿炮盾顶）；场景根是视觉/碰撞/`models.pb` 共用原点（如 M-5-Y 根 `+0.8207y`），不能烘。判据用**局部 TRS 累乘**（父在前子在后）而非 `tc.world*`（含姿态祖先残值；正例 28689 `gun_01_mask_cap` 偏移 `[0,1.855,2.278]` 不烘即贴地）。`IDENTITY_EPS = 1e-5`（低于噪声 1e-6 与最小有效作者值 2 mm 之间）及累计抵消对（`matrix_is_identity`）走字节不变快路径；法线走逆转置 + 归一化，纯平移不碰 NORMAL 段。
15. **StateSwitcher 容器：默认 scene 只挂激活态；`hide_elements` 非激活态保留在备用 scene**（2026-10-10；2026-10-17 修订）。`ssc.state{N}` 按 `activeState` 挂载激活子实体，越界（`-1`）默认关闭整个容器；非状态子实体（FX 等）保留，激活索引格式错误、激活名缺失或重名时，停止导出该车型并报告源节点。`*_hide_elements*` 的非激活形态写入备用 glTF scene **`wotb_inactive_states`**（scene index 1，节点带 `extras.wotb.hideElementsState`/`defaultVisible=false`，容器带 `extras.wotb.stateSwitch`），默认 scene（index 0）不引用，防止双护盾（22385）或双炮塔（10625）同屏。碰撞 `.sc2` 不带 StateSwitcher，不做状态过滤（6 辆在案，见 §5.1）。

## 4. 贴图：移交语义口径，不提供"复刻 BlitzKit 指派"

`--texture-mode` 只有 `semantic`（缺省）/`none`。**刻意不提供**复刻 BlitzKit 指派的口径：其指派
在 PBR 语义上不成立（详见 §4.2 的逐通道实测），且 `occlusion` 的 R/B 两通道没有客户端来源，
复刻不可能逐字节一致，留着只会误导。要看 BlitzKit 的实际贴图，直接查看其原始产物即可。

语义口径装配：

| glTF 槽 | 客户端来源 | 通道处理 |
|---|---|---|
| `baseColorTexture` | `baseColorMap` /（老式车）`albedo` | 保留 alpha（是否真用由"alpha 是否有变化"决定） |
| `normalTexture` | `baseNormalMap` /（老式车）`normalmap` | BC5 双通道按 glTF 约定重建 z |
| `metallicRoughnessTexture` | `baseRMMap` | §4.1 的通道搬迁（**必须搬**，不能原样返回） |
| `occlusionTexture` | `miscMap.R` | R → 三通道灰度 |

BC1/2/3/5 解码自写（含 DAVA 把 BC5 装在 DXT5 fourcc 里的情形，`pfFlags` bit31 置位），
PVR3 复用地图导出器的解码器。

### 4.1 `baseRMMap` 的通道语义与摆放（实测）

客户端 `baseRMMap` 是 BC5 双通道（解码后落在 R/G 位、B 位补零）。**哪个通道是粗糙度**用分布
特征判别（金属度图是物理二值量，粗糙度是连续量）：

| 车 | ch0 极值(<0.1 或 >0.9)占比 | ch1 极值占比 | ch1 的极值里 0/1 占比 | 结论 |
|---|---|---|---|---|
| E-100 | 0.156 | 0.692 | **1.00** | ch1 二值 → **ch1 = 金属度**、ch0 = 粗糙度 |
| IS-7 | 0.164 | 0.615 | 1.00 | 同上 |
| Progetto | 0.179 | 0.705 | 1.00 | 同上 |

glTF 规定 `metallicRoughnessTexture` **G=粗糙度、B=金属度**，所以必须**搬通道**
（ch0→G、ch1→B）。⚠️ 早期实现原样返回 `(ch0, ch1)`，导致 glTF 采到 G=ch1（把金属度当粗糙度）、
且 R 位（glTF 不采样）白占——全量实测**我们的 G 与 BlitzKit 在 1011/1011 上都不一致**；
搬通道后 **G 一致 1010/1011**。三通道来源（老式车的 `images/<T>_RM`）通道语义未证实，仍原样保留。

### 4.2 与 BlitzKit 的贴图一致度（全量实测）

**槽位集合完全对齐**：731/735 图片数相同，其余 4 辆只差 1–2 个图片条目（我们把同一文件的
多个引用折叠成一个 image，BlitzKit 保留重复/未引用的条目），**无一辆缺槽位**。

按**解码后像素**逐槽位比对（缩到 64²、MAD<8 判为一致）：

| 槽位 | 一致 | 接近 | 不同 | 说明 |
|---|---|---|---|---|
| `baseColorTexture` | **1414 / 1575**（89.8%） | 46 | 115 | 主要同源；残差见下 |
| `occlusionTexture` | **1011 / 1011**（100%） | 0 | 0 | 两边都取 `miscMap.R` 灰度（单点 MAD 0.16–0.42） |
| `normalTexture` | 554 / 1568 | 2 | **1012** | **按设计不同**：BlitzKit 取**旧法线图** `images/<T>_NM`（DXT1），我们取 PBR `images_pbr/<T>_NM`（BC5 + 重建 z） |
| `metallicRoughnessTexture` | G 通道 **1010/1011** / B 通道 0/1011 | — | — | G（粗糙度位）两边都取 ch0 ✅；**B（金属度位）只有我们取到真值**（ch1），BlitzKit 的 B 对不上客户端任一张贴图任一通道（最接近也差 26+） |

**逐通道实测**（E-100 / `E_100_mtr`，把 BK 每个输出通道与客户端各贴图各通道逐一比对）：

| BK 的槽 | 实测来源 |
|---|---|
| `baseColor` | `E_100_BC` 三通道（R/G/B MAD 0.17/0.21/0.20）✅ |
| `normal` | **legacy `images/E-100_NM`（DXT1 旧法线）三通道**（0.34/0.40/0.74） |
| `MR` | G = `E_100_RM` 的 **ch0**（0.48）✅；R ≈ 常量 5；**B 对不上任何通道**（最接近 27.7） |
| `occlusion` | `E_100_MISC` 的 R 通道灰度（0.42）✅ |

`normal` 那 554 个"一致"有确定解释：**551/554 是老式车**——老式车没有 PBR 法线槽，
BlitzKit 与我们都退到 legacy `normalmap` 同一份文件，所以一致。

**baseColor 残差全部来自 PVR3 来源的色贴图**（157 个"不同/接近"），且**成因已定**：同一张图，
我们与 BlitzKit 相差一次垂直翻转（已知）加**一个 8 像素的 U 向流位移（16 字节）**。修复该位移后
MAD 从 27–49 降到 4.6–9.5。

谁是地面真值？**残差在 BlitzKit 侧**，三条证据：

1. **分来源一刀切**：1414 个 DDS 来源的 baseColor **原样即吻合**（0 个需要位移），而 158 个
   PVR3 来源的全部存在该 16 字节偏移。
2. **用客户端自己的数据判定相位**：同材质的**法线贴图是 DDS**（两侧已逐像素一致），做色↔法归一化互相关取最佳水平位移：**7 例中 6 例我们更对齐**（另一例双方 NCC ≈ 0），且我们的最佳位移 ≈ **+1 px**（不是 8）。
3. **容器长度算术支持我们的起点**：`len(payload) − mip链长 = 83`，正落在 `PVR\x03CRC_ len crc`
   这 16 字节块之后；按 BlitzKit 起点（83+16）则 mip 链比文件短 16 字节。

故保留本管线解码（跟随容器布局、且与客户端法线自洽），不复刻该偏移。
alpha 相关口径修好后（见 §3 第 11 条）：**alphaMode 与 BlitzKit 一致 1561/1575（99.1%）**、
**色贴图 alpha 缺失归零**；应用 cutoff 后的不透明像素占比与 BlitzKit 逐位相同（BT-2 0.887、StuG III 0.897、VK2801 0.903）。

### 4.3 坦克 PBR 因子口径（无 MR 贴图时写显式因子）

glTF 的 `metallicFactor` / `roughnessFactor` **默认值为 1.0/1.0**（全金属 + 全粗糙）。早期导出器在无 `metallicRoughnessTexture` 时省略两因子，导致金属无漫反射、在逐图 IBL 下整体发白（实测影响 **278/735 辆**，其中 270 辆为无 MR 贴图的老式车）。

客户端口径（40 辆 / 2996 材质实测）：这批车无 `_RM`/`_MISC` 文件（0/2996），作者属性为 `inGlossiness`（0.5/0.4/0.3）与 `inSpecularity 0.5`、无金属度属性（0/2996），按**涂装钢铁（电介质）**渲染。故导出器在无 MR 贴图时显式写入 `metallicFactor = 0`（若确有 `metallic`/`metalness`/`metalAmount` 则照用）、`roughnessFactor = 1 − inGlossiness`（缺省 0.5）。单测 `tools/test_export_tank_material.py`。

## 5. 残余差异（均为 BlitzKit 侧行为，不建议复刻）

**几何（2 辆）**

| 车 | 现象 | 判断 |
|---|---|---|
| `Ch52_WZ_122_6_F3`（12849） | BlitzKit 把 `hull_nc`/`turret_01_nc` 提升为 `hull`/`turret_01` 直接子节点并丢弃 `*_hide_elements_switch` 及 `_nc_skin`；本管线保留容器与激活态，非激活 `_nc_skin` 保留在备用 scene `wotb_inactive_states`（默认不显示） | BK 侧装配重写，几何内容相同（渲染 MAD 0.2），不复刻 |
| `М4А3Е8_ВР`（21281） | 两侧节点树完全对应，仅名字编码不同：BK 为 UTF-8 误按 latin1 解出的 mojibake，本管线为正确西里尔文 | BK 侧编码缺陷，不应复刻 |

**贴图（158 个槽位）**：PVR3 来源的 baseColor，BK 相对容器布局偏 16 字节（8 像素），判定见 §4.2，不复刻。

### 5.1 有意分歧：静态变换烘焙 + StateSwitcher 状态过滤（111 辆）

两条均为依据客户端数据超出 BlitzKit 契约的修正（§3 铁律 14/15）：2026-10-10 静态变换 + 状态过滤批影响 23 辆，2026-10-17 `hide_elements` 策略修订新增 92 辆（173 个多状态容器，重叠 4 辆），并集共 **111 辆**；在 735 辆基准上其余 643 辆 `model.glb` 与全部 735 辆 `collision.glb` 逐字节不变。

| 类别 | 代表车辆 | 件与量级 | 症状 / 依据 |
|---|---|---|---|
| 烘焙（米级） | 28689 `G125_Spz_57_Rh`、21249 `KV-1s-BP`、28961 `M4A3E8TUR` | 炮盾顶盖 `gun_01_mask_cap` +`[0,1.855,2.278]`；机枪子场景 +2.48 m / +2.71 m + 28.2° | BK 写 identity 导致顶盖贴地、机枪藏进车体 |
| 烘焙（厘米~毫米级） | 10881 `Semovente_mod_64`、17265 `Souleater`、10625、3921、5969、10753、16001、20081、22033 | `turret_0N_hide_elements`、`hull_cloth_01`（26 cm+scale 1.09）、`*_nc`/`*_skin`（2 mm–2.5 cm） | 拆件/布幔/变体件按客户端局部 TRS 落位 |
| 状态过滤（`hide_elements`） | **92 辆**（173 容器；代表 10625/385/2593/2817/3137/12849/29473…） | 非激活 `*_nc_skin*` / `*_hide_elements*` 子件 | 默认 scene 仅挂激活态，非激活态保留在 `wotb_inactive_states`（`extras.wotb.defaultVisible=false`）。以 **10625** 为例：`turret_01_nc_skin` 有 1003/1021 三角与 `turret_01_nc` 重合，脚本 `ScenarioSkinSwitch_turret_01` 激活时对主体施加 −6.5°/位移，同屏会出现双炮塔；分 scene 后默认 `turret_01` z 上限 3.898，备用 scene 仍留 4.167 |
| 状态过滤（`state_entity` / 配件） | 8305/9073/12657/17777/22385/24945；17217/20817/24145/26145/29457 | `state_entity_NN`（`activeState=-1` 或非激活态护盾/蒸汽）与非激活无人机/雷达/伞等变体 | 防止开/闭双形态叠影（22385 护盾实测双份）；21281 的 `Empty` 子件无网格，字节不变 |

- **未做（在案）**：碰撞 `.sc2` 不带 `StateSwitcher`，6 辆（8305/9073/12657/17777/22385/24945）的碰撞 `*_state_NN` 变体（编号与视觉容器对不上）不做状态过滤。
- **发布防线与单测**：**顶点烘焙只改内容、不改文件尺寸**，旧式按 `Content-Length` 判跳过会静默漏传，必须以 `manifest.json` 逐文件 sha256 作为变更权威（重导后跑 `--refresh-manifest`，发布见 [asset-publishing.md](asset-publishing.md)）。回归单测 `tools/test_export_tank_static_transform.py`（16/16：姿态判据、四元数/非均匀缩放烘焙、状态规则分支及 28689/22385/10625 集成断言）。

## 6. 历史对照口径说明

§0 / §4.2 / §5 的 2026-10 全量 735 辆对照已随客户端自产转正收口，离线对照脚本随之退役；历史数值口径为逐节点几何/索引原始字节与顺序比对，渲染对照以 glTF `alphaCutoff` 遮罩下的轮廓 IoU 与像素 MAD 评估（`ink` 排除双空假 1.0）。

## 7. 复跑与同步

```bash
python tools/export_tank_glb.py --all --texture-mode semantic --jobs 8   # → data/cache/local_models/
```

`export_tank_glb.py` 默认写 `data/cache/local_models/`；更新现役资产时须同步到 `data/cache/models/`（两目录保持逐辆逐字节一致），再按 [asset-publishing.md](asset-publishing.md) 打包与发布。
