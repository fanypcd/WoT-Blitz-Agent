# 坦克涂装的客户端字段与导出准备

2026-11-28。调查使用 Steam Windows 正式版 `11.22.0.1379_7407169 release/11.22.0` 的基础 `Data/`，车辆身份按本仓 742 辆车的 `tank_id_bridge.json` 核对。涂装需要两条外观导出路径：车辆材质预设与挂件，以及可在适用车辆间共享的投影贴图。

## 注册与车辆适用范围

| 客户端文件（相对 `Data/`） | 可直接提取的字段 |
| --- | --- |
| `XML/item_defs/vehicles/common/camouflages.xml.dvpl` → `<camouflages>` | 元素名是涂装键，`id` 是整数 ID。保留 `group`、`kind`、`category`、`vehicleFilter`、`userString`、`description`、`icon`，以及存在时的 `notInShop`、`unlock*`、`isSkinNumberAllowed`。同文件的 `<groups>` 定义稀有度，`<invisibility><categories>` 定义隐蔽加成。 |
| `camouflages.yaml.dvpl` | 以 XML 元素名精确关联外观。保留 `type`、`preset`、`customEntities`、`override`、贴图和投影参数，以及 `previewWith`、`iconBig`、`userString`、`shortUserString`。XML 的名称键用于涂装文案，YAML 的名称键可用于装备涂装后的车名。 |
| `XML/item_defs/vehicles/<nation>/list.xml.dvpl` 与 `data/tank_id_bridge.json` | 客户端名册提供车辆和筛选属性，桥表把 XML 的 `nation:stem` 精确转换为包内 `tankId`。两个被涂装规则引用的教学车 `ussr:T34_85TU` 和 `china:Type_58TU` 都在客户端名册、包内桥表之外。 |
| `Strings/<locale>.yaml.dvpl` 与同版本本地化覆盖层 | 按原始键查询，基础 Strings 键包含前导 `#`。例如 T-62A 的同一涂装分别有 `#vehicle_customization:camouflage/skin3_r87_t62a/Name` 和 `#ussr_vehicles:T62A_Custom_v3`。IS-4 二号涂装名称来自客户端运行时下发的文本。 |

XML 共 1,136 项，键和 ID 各自唯一。YAML 的 1,135 项全部同名匹配，唯一的 XML 独有项是 `kind=voiceover` 的 `voiceover_test`。按 XML 的 `kind` 有 1,078 项地形涂装、56 项 `customization` 挂件和 2 项 `voiceover`。461 项 `group=legendary` 包含 438 款车专属地形涂装、21 项挂件和 2 项语音。438 款专属涂装各有一个 XML 明示的车辆名，全部接入桥表，共 303 辆。另有 3 项 `improved` 地形涂装具备车辆专用材质预设，预设写在国家及车辆覆盖项里。渲染路径应按资源声明选择，列表稀有度取 XML 的 `group`。

`previewWith` 用于预览车。实测 `skin_g_vk3502_bp` 的预览车名和 XML 的适用名不同，`set_gargoyle` 和 `set_sand_drone` 的预览车也不在其显式名单里。适用范围使用 `vehicleFilter` 的 `include/exclude` 树。1,078 项地形涂装的每个条件块都是单种条件，涵盖 `nations`、`vehicle/name`、`vehicle/tags` 与成对的 `minLevel/maxLevel`。按同侧块 OR、排除优先解释，在 742 辆名册车上共得 345,697 个候选配对，所有地形涂装均至少一辆匹配。该结果为静态规则求值。唯一单块重复 `name` 的条目属 `voiceover`，目录保留全部条件。现有物品 `parse_filter` 读取 `extendedTags`，直接复用会丢掉 `eventCamouflage_user` 排除条件。官方发布也有按单车和按国别车型限制的实例。[官方更新说明](https://na.wotblitz.com/en/news/updates/update41-camouflage/?original_host=wotblitz.com) · [Steam 客户端公告](https://store.steampowered.com/news/posts/?appgroupname=World+of+Tanks+Blitz&appids=444200&enddate=1519806023)

## 库存页名称与顺序

`CamouflagesShop.yaml` 把选中项的 `name` 传入 `CamouflageInfo.yaml`，后者对其本地化。索引中的 `names.<locale>.name` 直接解析注册 XML 的 `userString`，`localizationKeys` 记录原始键。着装后车名保存在 `vehicle` 和 `shortVehicle`。从客户端 `regions_publish.yaml` 声明的地址取得简中、英文、俄文覆盖字典。简中字典与当前安装客户端的缓存逐字节一致，SHA-256 为 `6eab6222a04758c034ea26d5e1e8317062cbd4cd7ec8502044f0c5b87c4b5394`。英文和俄文为同一地址的语言版本。

三种语言各有 1,074 款涂装及全部 56 套挂件的原生名称。IS-4 的 `skin_IS-4` 和 `skin2_is_4` 分别是「精通 / Skilled」和「风暴 / Tempest」，`set_flashlights` 三种语言均为「Blitz MP Corps」。`crash`、`anim_rank_01`、`anim_rank_02`、`skin_g_vk3502_bp_2` 无可确认的库存页译文，界面保留客户端登记键。

`CamouflageSlotList.yaml` 的全地图栏接收冬季、夏季或沙漠类型，挂件栏选择 `CUSTOM_SET`。两栏使用同一库存顺序。组按 XML `rarity` 降序，即传奇 40、史诗 30、稀有 20、普通 10，同组按数字 ID 升序。客户端 PE SHA-256 为 `1a33f2ac03e7bc101d8642a8cc82a1cbef31d9bf696d051e32d1d28348878eaf`。在该版本，`GetCamouflages` 的组排序为 `0x1a32664 → 0x1a0cae0`，道具顺序来自 `0x7a8290` 的 ID 树遍历。账户过滤 `0x1a32f50` 保留条目相对顺序。查看器使用静态适用范围，未接入账户的拥有、解锁与可见状态。`camoSort_configuration.yaml` 的安装和解锁优先值保留为来源信息。

现有同版数据集可用下列命令只刷新外观目录及清单。可重复传入 `--localizations` 补充字典。期望来源为同客户端的 `<locale>.yaml`，基础 Strings 优先，后续目录补齐缺键。

```powershell
python tools/export_tank_camouflage.py --refresh-from <dataset-dir> --localizations <cdn-localizations> --localizations <dynamic-localizations> --out <out-dir>
```

## 涂装动效与图卡契约（2026-11-30）

### 动态投影图案的原始 mipmap

客户端为「缤纷」的旧式色图和 PBR 色图、法线图、粗糙度与金属度图都提供了 9 级 DDS mipmap。旧导出只写 256² 原图，网页自动生成后续级别。以法线图的 128² 级别为例，坐标 `(87,44)` 的两个原始通道为 `(165,150)`，从 256² 原图对同一区域做 2×2 平均会得到 `(155.5,211.5)`。该差异会改变缩小图案时的法线和高光。

对客户端有效 `animation.isAnimated=true` 所引用的投影 DDS，`patterns.json` 的 `mipFiles` 依次列出客户端自带的第一级到最小级别，`file` 保留第零级。WotbTools 验证尺寸与级数，再把整条链交给 WebGL。11.22.0 共保留 280 张图案的 2,280 张较低级别 PNG。「缤纷」的四张原图及其 mipmap 共 36 个级别全部与原始 DDS 解码逐像素一致。

投影法线和粗糙度／金属度仅由 `pbr-fp.sl` 的 `TILED_DECAL_BLEND_NORMAL` 和 `TILED_DECAL_OVERRIDE_ROUGHNESS_METALLIC` 分支读取。传统材质用 `lit-materials-fp.sl` 的 `decaltexture` 与 `decalmask`，仍以车辆原有 `normalmap` 着色。WotbTools 按命中的材质遮罩分支加载这两张 PBR 专用图。

### 图卡预览

`camouflage/icons.json` 收录客户端 `CamouflagesShop` 卡片图 513 项（`Skin` 455、`CustomSet` 56、`Voiceover` 2，其中 `voiceover_test` 指向 `~res:/Gfx/UI/CamouflagesShop/Voiceover/Bobr.txt` 但客户端无图）；512 项有图引用按内容寻址去重为 486 张无损 WebP。因客户端 256×256 原画布内容仅占左上角（502 张 181×181、9 张 149×149、1 张 145×145），导出器按 alpha 内容框裁边（无 padding 逐字节透传）并在 `icons.json` 记录 `sourceSize` 与 `crop`。查看器统一以 `item.key` 查表，命中即用原生卡图。

1,136 项中余 623 项无原生卡图（411 项同时声明 `texture` 与 `colorMap`，212 项只声明 `texture`；另 `voiceover_test` 无外观数据），走客户端 `CamoDataProvider::CacheSprite`（`0x7a0830`）72×72 纹样预览：调用 `0xb23b20` 取 `extended.camoInfo.textures[0]` 经 `0x7a0c67 → 0xe77130`（`FBO sprite for camo %d`）构 sprite，无额外染色或 UV 变换。`camoInfo` 加载器已确认 `texture`（偏移 `0x68..0x74`）与 `colorMap`（`0x78..0x84`）两个有序向量，**但 `textures[0]` 从两槽及 PBR/质量变体中选取的顺序尚未定位**，因此运行时沿用 `general.colorMap ?? general.texture` 并在渠道不支持时按部分支持上报。

2026-12-02 新增 `patterns.json` 可选字段 `opaquePreviewFile`：客户端 `TILED_DECAL_ANIM_MASK` 分支把色图 alpha 用作脉冲强度（`pbr-fp.sl:362–384`、`lit-materials-fp.sl:294–332`），透明区仍含完整 RGB；导出器对显式启用 `isAnimated` 与 `aniMask` 的图卡另写 RGB PNG 供无卡图纹样预览，3D 材质继续读含 alpha 的原纹样。

### 涂装脉动

客户端材质属性在 PE 构造（`0x79157c-0x791629`）中补齐默认值，YAML 在 `<look>.animation` 下按 look → 国别覆盖 → 车辆覆盖逐字段合并（支持 `general.animation` 与 `<part>.animation`）：

| 字段 | 默认 | 含义 | 字段 | 默认 | 含义 |
|---|---|---|---|---|---|
| `isAnimated` | false | 是否启用脉动 | `middle` | 0.5 | 亮度窗口中心 |
| `aniMask` | false | 脉动掩码改用纹理 alpha（PBR）或 alpha×覆盖率（传统） | `width` | 0.1 | 亮度窗口宽度 |
| `power` | 1 | 波幅（W 的 0.5×power 系数） | `smooth` | 0.3 | 窗口软边（倒数作斜率） |
| `speed` | 1 | 时间窗速度（rad/s） | `waveSpeed` | 2 | 空间波速度 |
| `aniAmplitude` | 0.5 | 时间窗正弦振幅 | `waveLength` | 1 | 空间波频率 |

出现未知键、非有限数值或 `smooth <= 0` 时整条动画降级为静态（`supported=false`，标部分支持）。顶点相位 `nativeY = dot(phase, vec4(position, 1.0))` 取自 `glb/<tank_id>/phase.json`（`{schema:1, batches:{<部件节点名>:[a,b,c,d]}}`，由 `tools/export_tank_camo_phase.py` 以 `capture_phase=True` 逐字节核验 `model.glb` 后写出，11.22.0 覆盖 **742/742**，含 19217/20497 恒等行相位）。

片元按客户端 `pbr-fp.sl` / `lit-materials-fp.sl` 计算（PBR 在 sRGB 空间把 `pattern × (animMask · W · selector)` 叠加到图案再转线性混合；传统材质在光照后作为 emission 累加；`t` 由回放/查看器时钟驱动）：

```
窗口 w   = aniAmplitude · sin(t · speed)
斜率 z   = 1 / smooth
下沿 x   = (middle − width/2 + w − smooth) · z
上沿 y   = (middle + width/2 + w) · z
波幅 W   = 0.5 · power · (1 + cos(nativeY · waveLength + t · waveSpeed))
亮度选择 = clamp(brightness · z − x, 0, 1) − clamp(brightness · z − y, 0, 1)
```

### 投影材质扩展（2026-12-01）

`projectedPaint` 按客户端着色器与导出布局补齐全部投影材质属性：

- **法线**：DXT5nm 解码 PNG 的 R/G 为法线 XY（B=0）；保留坦克底色 `normalMap` 作为 `N` 与切线基，decal 法线作为独立 uniform 在 `normal_fragment_maps` 后按 `sqrt(1−x²−y²)` 重建 Z，并在切线空间按 `NormalBlendUDN(n1,n2)=normalize((n1.xy+n2.xy, n1.z))` 与两段 `saturate(2×)` lerp 混合（`pbr-fp.sl` 405–416、`normal-blending.slh`）。
- **粗糙度/金属度**：`decode_dds` 重排双通道为 R=粗糙度、G=金属度（见 [模型导出](local-model-export.md)），按遮罩覆盖率与底材质混合（`pbr-fp.sl` 418–421）；343 个 `rmMap`、269 个 `normalMap` 在 `patterns.json` 缺失 0。
- **UV 变换**：`pbr-vp.sl` 250–267 先乘 `decalTileCoordScale`，再以 `(0.5, 0.5)` 为中心应用 `tiledDecalTextureTransform`，顺序为 `lookScale × materialScale × partScale → decalTileScale → shear → rotation → decalTileOffset`（覆盖 330 个 `general.decalTileRotation`；行向量右手系符号约定以真机画面为准）。
- **车辆坐标比例**：`pbr-vp.sl` 260 的 `decalTileCoordScale` 来自材质 `NMaterial`（现代车 `Default` 为 `(5,5)`，缺省 `(1,1)`），客户端将其与涂装 `scale`、参数 `textureTransform` 逐部件 `scale`（如 IS-4 `hull`/`turret_01`/`gun_02` 均 `1.4`）相乘。`export_tank_camouflage_pack.py` 写逐材质 `decalTileCoordScale`（742 车 / 53,936 绑定，30,356 非 1）与车辆级 `textureTransform`（437 车 / 2,401 部件，63 个 `enabled:false` 按 `(1,1)`，格式非法 fail-closed；`shear`/`rotation`/`offset` 14/31/20 非恒等部件暂未并入矩阵）。
- **遮罩 UV**：车辆遮罩一律按**基础 UV** 采样（`lit-materials-fp.sl` 288 `varTexCoord0.xy`），仅 decal 图案使用 `varTexCoord0.zw`，避免通用涂装（`scale≈0.5`）或旋转 anicamo 裁切/错位遮罩。
- **遮罩纹理（门禁 + 分路径覆盖）**：应用门禁取 `decalmask`（`0x8652b5`，缺即跳过整块材质，故仅含 `maskMap` 的履带跳过）；像素覆盖率 PBR 取 `maskMap.r`（`pbr-fp.sl` 306–308，`mask.g` 供 `DIRT_COVERAGE`，Super Conqueror 负重轮 `maskMap.R=0` 不涂装），传统材质取 `decalmask`（`lit-materials-fp.sl` 288 `FP_A8`）。PVR3 通道布局按像素格式区分：`0x80000006C` 取 R（RGB 遮罩）、`0x800000061` 取 A（alpha-only，未知 fail-closed，覆盖 218 车 / 15,284 绑定 / 221 张遮罩）。已知限制：GLB 按材质名合并实例，同名下部分声明 `decalmask`（如 `J29_Ju_Nu_BP` 70/73）时未声明实例随合并材质覆盖。
- **色调与发光**：`decalTileColor` 乘 decal 层（`lit-materials-fp.sl` 289/481）；`albedoFlatColor`（履带 `albedoFlatColorTrack`）对应 `flatColor`/`baseColorFactor`，先乘**车辆底色**再混合图案（`lit-materials-fp.sl` 216、`pbr-fp.sl` 275）；`emission.emissiveColor` 按 `mask × decalAlpha` 累加到 `totalEmissiveRadiance`（`pbr-fp.sl` 366 `TILED_DECAL_EMISSIVE_COLOR`）。
- **动画 program 缓存与 PBR 底色限幅**：脉冲常量以 `wotbCamoPulseA/B` uniform 下发、`customProgramCacheKey` 纳入 `aniMask`（防止同材质结构不同涂装串用脉冲）；PBR 混合后底色在 `<lights_physical_fragment>` 前按 `pbr-fp.sl:502` 做 RGB 限幅（传统涂装脉冲仍在光照后累加）。
- **扩散、仅有旧纹样与共享图案分辨率**：`spreading` 预览按完成态（`progress=1`）静态呈现；材质带 `decalmask` 但涂装仅声明 `texture` 时（客户端 `0x86cf00` 合成路径，227 款在 369 辆现代车上）以 `texture` 为 decal albedo 并沿用 `rmMap`/`normalMap` 渲染；`patterns.json` 1,699 引用中 1,586 为 256²、113 为 512²（`max_dim=0` 原生无放大），更高精度仅见专属传奇皮肤 `*_skin*_BC`（356/391 为 2048²）。

上述扩展与 `phase.json` 742/742 落地后，投影涂装材质/相位“部分支持”已清零；装甲查看器 `appearanceScene.show()` 每帧传挂钟驱动 87 个 `isAnimated=true` 投影涂装脉动。

### 挂件动效

挂件 GLB 材质 `extras.wotbTextureScroll` 承载 UV 滚动与加色光晕：

```json
{"speed": [u, v], "offset": [u, v], "additiveTint": [r, g, b, a]}
```

- `speed` / `offset` 来自 `TEXTURE0_ANIMATION_SHIFT` / `TEXTURE0_SHIFT_ENABLED`（UV0 运行时 `uv0 += offset + frac(speed × t)`，负值按 `x − floor(x)` 回绕）；
- `additiveTint` 仅在 `Textured.material` + `AlphaBlendAdditive` 写出（`flatColor` HDR rgb 原样保留：蓝 `(0.4810, 0.9521, 1.8944)`、橙 `(1.3975, 0.8325, 0.2675)`、紫 `(0.9320, 0.7622, 1.8944)`），运行时走无光照 `SrcAlpha + One`、关深度写与投影。

`set_defender` 的 `Shadow` 材质缺失客户端贴图时在 `skip_missing_base` 下仅丢弃阴影平面批次、保留无人机本体。挂件骨骼蒙皮动画（`MotionComponent` + `SkeletonComponent`）、挂件粒子与纯特效集（`set_ghost`、`set_rating_power_holo` 等）均已按统一契约落地，详述见 [game-data-sources.md §5.6c](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)。已知状态切换限制：`set_birthday_9` 的 `Birthday_Ten_Trace_mtr` 位于 `StateSwitcher activeState=0` 非激活态，导出按激活态执行故不含该滚动批次。

## 车辆材质预设与挂件

通过车辆 Parameters 的 `blitzModelPath` 定位主场景。使用涂装的 `preset` 精确匹配 SC2 `NMaterial.configArchive_N.configName`，取得该配置贴图、属性与材质标志，并按材质继承关系解析各部位。场景脚本还会按挂件或已装备预设切换节点状态。

| 样本 | 数据链 |
| --- | --- |
| IS-4，`tankId=6145`，`skin2_is_4`，涂装 ID 845 | `preset=Skin_02` 命中 `3d/Tanks/USSR/IS_4M.sc2` 的同名材质配置，引用 `IS_4_skin2_BC/NM/RM`、`IS_4M_skin2_CM`。YAML 将 `Skin_02_hull`、`Skin_02_turret_01` 槽位绑定到两个独立挂件，主场景含 `FindChildByName` 与 `ActivateState` 脚本。 |
| T-62A，`tankId=13825`，`skin3_r87_t62a`，涂装 ID 875 | `T-62A.sc2` 含 `Skin_03` 材质及其遮罩。YAML 没有 `customEntities`，SC2 仍有脚本读取 `GetAppliedSkinMaterialConfigName`、比较 `Skin_03`、切换炮塔节点状态。 |
| AMX M4 mle. 49，`tankId=16705`，`liberte` | XML 为 `improved`。YAML 在 `override.france.override.F74_AMX_M4_1949.preset` 声明 `AMX_M4_1949_Liberte_Skin`。 |

`customEntities[slot].item` 精确关联 `3d/Customization.yaml` 的 `Name`，该注册表以 `Path` 指定场景，再从车辆 SC2 的 slot 取得挂载节点及变换。实测 1,049 行、1,028 个名称、1,027 个不同场景路径，21 个重复名称的记录逐字段相同。1,005 个被引用的挂件名中有 2 个无法关联，`Skin4_S16_Kranvagn_gun_01` 被引用 6 次，`Skin2_M_6_Y_turret_01` 被引用 1 次。应记录受影响的涂装与槽位并暂停对应完整外观输出。另有 `hangarOnly`、`set_empty_dummy` 和一处 `customEntities` 嵌套结构，首次导出需保留其原始声明并验证各自行为。

`MaterialLib` 已支持显式选择配置。静态扫描 306 个主场景，441 个车辆材质预设（438 款传奇及 3 项 `improved`）全数找到同名配置；导出器已支持遍历多组件列表、兼容旧式 `SlotComponent`（`sc.slotName` + `sc.attachment*`）并递归展开 `Low` 质量包装（详见下节 `## 11.22 全量导出`），441/441 车辆预设已全部可导。IS-4 的两条 `FindChildByName → ActivateState` 分支与 T-62A 的 `GetAppliedSkinMaterialConfigName → Compare → ActivateState` 分支已用于静态样本，输出的三个切换状态均为 `-1`。[当前模型导出与状态过滤](local-model-export.md)

## 共享投影贴图

- `texture` 及部位后缀 `Gun/Turret/Mask` 指向传统材质纹理，`colorMap/normalMap/rmMap` 及同类后缀提供 PBR 投影资源。引用相对 `3d/Tanks/Camouflages/`。全量解码 1,699 个不同引用，失败为 0。源文件合计 89,848,664 字节，含 938 个 DXT1、145 个 DXT5、608 个带 `0x80000000` 的双通道 DXT5、1 个 DX10 格式 71、2 个格式 77 和 5 个 PVR3。双通道由容器标志判定。[DDS 文件布局与 FourCC](https://learn.microsoft.com/en-us/windows/win32/direct3ddds/dx-graphics-dds-pguide)
- 保留 `scale`、`alpha`、`specularity`、`decalTile*`、`albedoFlatColor*`、`overrideTankNormalMap`、`overrideTankRmMap`、`decalNormalBlend`、`animation` 和 `spreading`。车辆和国家覆盖的声明层级为顶层 → `override[nation]` → 其 `override[stem]`，另有 `general/hull/turret/gun/mask` 部位参数。`alpine_fog`（ID 73）限制法国车，AMX 13 75 的比例由 `[0.434966, 0.440493]` 覆盖为 `[0.458745, 0.496974]`。有五项赛事涂装的贴图声明只出现在覆盖层。
- 投影还需要车辆材质的遮罩：应用门禁统一取 `decalmask`（`0x8652b5`）；覆盖率按着色器分支区分——PBR 材质取 `maskMap.r`（`pbr-fp.sl` 150、306–308、353–420 行），传统材质取 `decalmask`（`lit-materials-fp.sl` 287–297 行 `FP_A8`，按 PVR3 像素格式 `0x80000006C` 取 R、`0x800000061` 取 A，如 AMX 13 75 的 `CamouflageMasks/AMX_13_75_CM.tex`；详见上节遮罩纹理规则）。车辆 XML 另有 `<camouflage><tiling>`，AMX 13 75 的车级值为 `[1, 1, 0, 0]`，两门炮均声明 `[1.12, 1.12, 0, 0]`。普通样本保留这些声明以及底色、投影纹理和逐材质遮罩。
- 当前 11.22 PE 内的 `0x7a99e9 → 0x7a99f8` 先复制父层，再递归调用 `0x7a83c0` 读覆盖层。材质端 `0x86cf74–0x86cf9c` 把两轴比例乘以同一个 `CamouflageSettingsComponent` 因子写入 `decalTileCoordScale`，`0x783440` 查不到对应材质的因子时返回 1。该因子对每个材质缓存其 `NMaterial.decalTileCoordScale`（现代坦克 `5×5`）；坦克参数 `textureTransform` 的逐部件 `scale`（IS-4 `1.4`）参与同一比例，查看器据此把两个因子与涂装 `scale` 分量相乘。逐部件 `shear`/`rotation`/`offset`、传统/PBR 的完整回退和动态特效仍需真机逐值确认；一般样本以源通道检查为主。
- 封面可由 `iconBig` 的明确路径取资源。438 个声明对应 418 个不同路径，去掉 `.txt` 或 `.tex` 后，418 个路径均有同名 `.packed.webp.dvpl` 与 `@2x.packed.webp.dvpl`。XML 的 `icon` 是另一项声明，应保留来源及其缺失状态。

## 实现与发布接入

已新增 `tools/export_tank_camouflage.py`。输出 `catalog.json` 保留全量原始 ID、筛选规则、外观引用、客户端版本及缺项。用下列命令重跑检查包。Python 依赖为 PyYAML、NumPy、Pillow 和 imagecodecs。以同版正式客户端纯 `Data/` 为源，可用 `--game-data` 传入明确版本的数据根。

```text
python tools/export_tank_camouflage.py --out <out-dir> --sample skin3_r87_t62a 13825 --sample skin2_is_4 6145 --sample alpine_fog 5185 --sample steppe_taiga 1 --sample steam 5185
```

传奇样本输出标准 Y-up GLB、自包含 PNG 材质、对应客户端封面和样本 JSON。GLB 保留静态挂件几何，样本 JSON 保留动态参数。普通样本输出图案、底色、遮罩和逐车声明，供核对图案及遮罩通道。配置器的 `research/camouflage.json` 继续提供隐蔽加成。

## 11.22 全量导出

```text
python tools/export_tank_camouflage.py --all --jobs 8 --out <full-out-dir>
python tools/export_tank_camouflage.py --runtime-from <full-out-dir> --out <runtime-out-dir>
```

全量目录含 1,136 项注册：637 项共享投影涂装、441 项车辆材质预设、56 项挂件和 2 项语音，保留 345,697 个按名册求值的地形涂装配对、1,699 张投影图案、742 份逐车绑定、1,407 个遮罩引用（去重 1,402 张 PNG）、417 张车型封面和 486 张裁边库存图标（512 项有图）。入口为 `index.json`，逐车数据在 `vehicles/`，静态模型在 `models/<tankId>/<key>/model.glb`。`--runtime-from` 从全量导出生成查看器运行时包（`profile: "runtime"`，省去约 14.2 GB 客户端 `source/` 复现输入，保留静态 GLB、共用图案、图标与逐车遮罩声明）。

441 项车辆预设已 **全部输出 GLB（441/441）**，此前 68 项失败的四类原因已修：

- 遍历原始 component 列表（不再按 `comp.typename` 覆盖），同时接受 `NewSlotComponent.slots` 与旧式 `SlotComponent`（`sc.slotName`/`sc.attachment*`），补回 59 个丢失的 `Skin_*` 挂点；
- `customEntities` 的 `Low` 质量包装递归展开（Caernarvon AX 低质量分支）；
- 多炮塔/炮盾重复同一槽位时将挂件挂到每个候选节点，由当前模块可见性选择（IS-3、AMX 50 100、T-92E1、M-3-Y）；`_mask` 后缀互推并回退旧式 `sc.template`；
- FX-only 场景（`LensLight` 等无 `.scg`）、未注册挂件 `Skin4_S16_Kranvagn_gun_01`、缺失的 M-6-Y 炮塔槽位及 `It19` 不支持的状态脚本显式记入 `skipped`/`stateError` 诊断，其余车身与挂件照常导出。

**姿态复用与击穿热力图**：传奇 GLB 保留命名车体/炮塔/炮管节点，独立挂件根节点的 `extras.wotb.poseAnchor` 沿 SC2 父级绑定所属模块，装甲查看器据此复用基础车模姿态与拖动拾取（如 IS-4 Skilled `skin_IS-4` 的 `turret_01`/`gun_02`）；击穿概率视图下涂装/传奇皮肤保持可见，热力图以透明层叠加（碰撞厚度视图按基础装甲材质显示）。

### 涂装预设的状态动画

动作调度、命名宿主信号、动作 13 至 15、材质透明度和嵌套发射层的导出边界见[动作链和球形子发射器](attachment-action-queue.md)。当前导出器单独处理 `hangarOnly` 挂点，按场景隔离状态。下文不同客户端版本的覆盖数字是当时的测量记录。

传奇涂装同时读取车辆主场景和预设通过 `customEntities` 实际挂载的场景。两者共用挂件的
`ActionComponent` 事件解释。预览可用状态由已解析动作声明，带状态的预设有 `garage` 和
`battle`，并按已绑定事件提供击杀、弹药架殉爆、撞击、自身被击毁、开火、装填、受击、
履带修复、消耗品和联赛等状态。战斗事件先进入战斗待机，联赛状态直接执行对应事件。

场景加载时的 `Added` 动作也在无命名预览状态的静态 GLB 上执行，保留原始延时与重复次数。

车体与挂件共用同一个脚本解释器。车体预设参数按所选状态重建。以节点身份限定父子范围，`FindChildByName` 的存在性分支只查该子树及实际装配的插槽。安装与能否绘制分开，纯车库件不会出现在战斗装配中。`String.Compare` 只接受由当前场景经玩家车辆取得的 `GetAppliedSkinMaterialConfigName` 与字面值的比较。无法证明来源的值保留为未解决输入。只包含即时开关写入且重复初始状态的宿主信号不另建场景。

预设索引的 `preview.source` 与 GLB 场景的 `extras.wotbPreviewSupport.source` 对应车辆主场景相对路径。`schema=1` 的支持记录分别列出 `actionPartial`、`unboundChannels`、`particles` 和汇总 `partial`。单场景在预设上标记，多场景按状态标记。复用同一文件的登记仍须逐条核对场景编号、来源与受限标记。未携带该记录的旧预设仍可读取。
挂件和涂装的未解析动作使相应状态标记为 `partial`；若动作入口没有可导出的状态，
现有预览仍报告 `partial`。未绑定的骨骼动画通道同样计入 `partial`。
用 11.22.0_1 冻结输入对照重导，T21（25889）的车体和 GSOR the TANK（25169）的炮盾雷达
均补写了 `at=0`、`repeats=-1` 的调度。T21 与 Achilles FR（19265）的已导出粒子层数量与修复前一致。

动效预览的[启动、定位与自转发](attachment-action-queue.md#一次启动持续播放与自转发)及[粒子速率与风场](attachment-action-queue.md#有限发射曲线与风场)由离线工具编译。旧包没有这些扩展时，消费端继续使用原时间表。先升级消费端，按同一输入和预设复验后才能切包。

挂件与涂装共用 Scenario 动作解析。按 `ScenarioComponent.scenario.scriptId` 绑定脚本，沿事件与执行引脚
读取 `FindChildByName`、`stateSwitcherVisibility`、`ActivateState` 和 `StartAnimation`。预览可以单独
重放默认待机（`idle`）与闹钟唯一的动画分支（`alarm-clock`）。持续随机闹钟与无法确定的脚本行为仍标记为
`partial`。查看器读取共享 GLB 的 `states.*.scene` 和 `variantScenes`，兼容旧包的逐状态文件。

Steam 11.22.0.1379 客户端事件注册表将 `act.event=3`（`0xb907c7`）定义为 Motion Fragment
Finish，`8`（`0xb907ed`）为 Motion Sequence Finish，`11`（`0xb90826`）为 State Activated。
预览在一次性文件片段的 DVAF 持续时间结束后执行可绑定的状态切换，并按 `act.stateActivated` 派发粒子
与运动指令。待机回填由对应的 Scenario 状态事件启动。定时切换通过 `wotbAttachmentVisibility` 保留两侧
分支与各自的动画和粒子。

节日加特林在 11.22.0 与 11.22.0_1 均可导出入场、待机、巡视、开火/受击反应、击杀庆祝五段动画，
对应九个可选预览。入场含 24 条速率轨道与 12 条精灵，击杀、弹药架殉爆与撞击庆祝各含 24 条速率轨道
与 48 条沿父轨道移动的精灵。
11.22.0_1 挂件候选导出覆盖 56 套、75 个源场景。按唯一 GLB 统计，预览/变体场景从 104 增至 131，
场景动画绑定从 167 增至 198。73 个场景仍标记 `partial`，包含未覆盖的脚本动作、部分粒子层与持续随机闹钟。
同一输入的涂装候选导出完成 442 个预设，合并为 421 个唯一 GLB。与 `native-flow-full-r3` 对应的旧
runtime 比对，逐登记预设新增 179 个状态入口，既有入口全部保留。按唯一 GLB 统计，场景动画绑定从
407 增至 809。484 个命名预览场景中仍有 438 个标记 `partial`。

节日加特林的击杀烟花包含 `isSingle` 父发射层。父粒子在首个合格更新生成，子层的继承精灵沿父轨道
移动。速率层的有限发射窗口单独约束粒子出生，枪口烟雾的寿命可以跨越下一次发射。导出器为重叠的
发射窗口交错分配轨道，保留作者原有发射节拍。内层球面发射和部分非继承条带仍记为 `partial`。

`SkeletonJointBindingComponent.map` 用 `entityUid` 与 `jointUid` 声明跟随骨骼的挂点。节日加特林的
`Socket_node-Gun_M` 在入场和击杀片段均绑定到 `node-Gun_M`。对一次性或有限重复发射，导出器在每次
出生时沿关节父链采样 DVAF 局部变换，再组合挂点下的发射器变换。烟花父轨道直接使用该次出生的方向，
速率层则通过 `ambientParticles[].socketBirthPoses` 把每粒的平移与旋转送给查看器。粒子飞行时保留出生
方向。11.22.0_1 击杀首枚烟花约在 2.017 秒发射，DAVA Z-up 域的方向由旧静止挂点的 +Y 回归动画姿态
约 `[0, 0.756, 0.654]`。

#### 持续发射的骨骼挂点与预览诊断

独立挂件导出器对持续发射、零速度、无外力且贯穿效果窗口的相机朝向粒子，按
`inheritPosition`、`inheritChangesRotation` 为真、`inheritChangesScale` 和
`pe.inheritScale` 为假的声明，复用同一实体导出的 glTF 骨骼节点。挂点本身的变换由关节取代。
子实体局部矩阵乘以发射器实例矩阵，完整变换局部出生中心，旋转写入 `basis`。
`ignoreWorldScale` 仅归一化粒子尺寸与偏移方向的世界基向量。发射器的缩放不能重复作用于尺寸。
不同可见性分支、重复绑定、缺关节或无法表达的力场不进入这条路径。有限发射沿用出生采样。

每个挂件场景的 `extras.wotbPreviewSupport` 记录 `schema: 1`、来源路径 `source`、
场景级 `partial`、动作或动画缺口 `actionPartial`、未绑定通道数 `unboundChannels`
和粒子导出器的 `particles` 分类计数。其中 `rendered_inherited_socket` 表示写入关节的持续发射层数。
这些计数只反映离线导出，实际执行和绘制由查看器验证。旧 GLB 可以缺少此字段，原有索引仍用于选择预览。

WGC 11.22.0.30_7407179 本地样本的雪人有 6 个预览状态共 40 层星光满足条件。
另一个场景 `set_pot_of_gold` 的 2 个挂点仍记为不支持。未变更回放解析或发布版本。

#### 11.22.0_1 本地候选包动效核对

按 GLB 的实际场景树核对骨骼动画索引、定时可见性和四类粒子记录，再把同一批场景数据送入 WotbTools
的粒子构建器。结构核对覆盖构建与资源引用，视觉验收使用本机装甲查看器。

| 资产域 | 唯一 GLB | 场景数 | 命名场景 / `partial` | 查看器构建通过的粒子轨道 |
| --- | ---: | ---: | ---: | ---: |
| 挂件 | 75 | 181 | 128 / 73 | 1,599 / 1,599 |
| 涂装 | 421 | 790 | 484 / 438 | 7,456 / 7,468 |

`velocityOverLife` 的负值是有符号速度系数，查看器按原值积分。旧校验丢弃了节日加特林三个庆祝状态
各 4 条烟雾轨道。修正后，各状态的 24 条速率轨道和 48 条精灵均可构建。长尺寸曲线与长网格透明度
曲线也按全部作者键构建，恢复了 67 条涂装精灵、35 条涂装网格粒子以及 2 条挂件网格粒子。涂装
仍有 12 条 53TP Markowskiego 的常驻速率层超过查看器每发射器 8,192 个实例的预算。其声明为每秒 22 或
23 个粒子、寿命 10,000 秒，按当前构建方式每轨需 220,000 或 230,000 个实例。

节日加特林的 `Bullet1_M` 至 `Bullet4_M` 均有实际蒙皮顶点权重，入场和击杀片段也绑定了这四个
关节。尚缺失的发射效果在嵌套发射器层：`Fireworks_*` 的红金球面子火花、`AGTM_trail` 与
`Wave_Vertical` 条带，以及 `FireworkBurst_*` 的部分二次闪光和火花。这些层继续标记 `partial`。

材质滚动在 7 个挂件 GLB 的 11 个材质和 18 个涂装 GLB 的 26 个材质中写入 `wotbTextureScroll`。
本机验收包原先缺少投影涂装相位。核对 742 辆后补齐 742 份 `phase.json`，其中 726 份的源 SC2、SCG
和 GLB 均与已验证相位包逐字节一致，16 份经源资产重导并与本机 GLB 逐字节对照生成。`19217` 和
`20497` 由 11.21.0_1 源复现，`19537` 由 11.22.0 源复现。

运行时 `presets[tankId].preview.file` 指向唯一的 `model.glb`。可选的 `preview.states`
把状态名映射到 `{scene, partial}`，其中 `scene` 是 GLB 内从零开始的场景索引。首状态是默认
场景。导出器直接在共享的表里复用同角色、同字节的缓冲视图以及完全相同的材质、网格和访问器。
每个场景保留自己的节点、姿态和粒子。`wotbPreviewAnimations` 收录该场景的动画索引。
GLB 场景数据里的 `wotbAttachmentMotion` 保存逐片段
起停和重复次数，`wotbAttachmentHideAt` 和 `wotbAttachmentParticleLoop` 记录整组隐藏与粒子循环。
`model.json` 的 `states` 仍是材质开关诊断，`body` 与 `attachments` 对应首状态，
`previewStates` 记录逐状态文件和覆盖情况。

同组件内的事件转发按客户端绑定处理。只能由未映射入口触发的运动和粒子沿用原有预览并标为
`partial`。未解析动作、缺省粒子层、延时材质切换以及挂载部件的独立根隐藏也会在受影响的预览
标记为 `partial`。Steam 11.22.0.1379 客户端的动作跳表（`0xb7b604`）把类型 8 和 9
都派发到 `0xb7bcbe`，由同一 `StateSwitcherComponent` 设置器 `0xdc8cb0` 应用
`switchIndex`。预览对两个编号采用相同的目标、触发事件和状态校验。尚未复现的动作
类型（包括 13、14、15）保留诊断。版本比较通过发布 manifest 校验各车辆的 GLB SHA-256，
结合 `scene` 比较状态绑定。历史包仍可用逐状态 `file`。

Steam 11.22.0.1379 的动画流推进（`0xb0e309`）用 albedo 精灵的帧计数作时钟，flowmap 与
遮罩各自保留独立矩形表，遮罩只作用于 `mesh` 层。导出器把这组层烘焙为
`ambientMeshParticles` 行：`nativeAtlas` 携带 flow/遮罩纹理与矩形表、逐帧 9 通道键
（帧号、albedo 缩放/偏移、遮罩缩放/偏移）、`step=1/60` 与 `flowOffset`，`motion`
只保留位置和缩放。前端按 albedo 帧混合相邻两帧，当前帧沿 flow 方向推进
`fraction*flowOffset`，下一帧反向推进 `(1-fraction)*flowOffset`。不满足该形态的层
继续走原路径或计入诊断，不做近似。

定时 `StateSwitcher` 切换（类型 8/9）对挂件和涂装都输出 `wotbAttachmentVisibility`
轨道；负索引的根隐藏输出 `[0,true],[t,false]`，该分支内的粒子不导出并保持 `partial`。
挂载部件的根隐藏把该部件的根节点包进一个可见性组。

11.22.0_1 冻结输入全量重导为 `camouflage-11220_1-native-flow-full-r3`（19,997 件 /
23,458,396,419 字节）：398 个预览状态中 64 个含网格粒子（234 行，其中 82 行为原生流图），
14 个状态含 flow 精灵（72 行）、14 个状态含噪声精灵（503 行），上一代同口径为 0；
Carro 45 t（10113）「故障」的受击状态保持炮管、炮盾、炮塔、车体四处网格闪烁和车体三组火花。
固定精灵现支持循环窗口、0/1/2/4/8 朝向、最长 64 键的 alpha/size 曲线（color 24 键）以及
flow/noise/mask 纹理；多轴朝向按位拆成独立平面，非单位发射器旋转并入实例变换，静止网格的
尺寸曲线写入 motion 轨道。诊断 `model.json` 的 `sourceEntity` 由进程内对象 id 改为记录序号，
重导不再出现与内容无关的字节差异。仍有 306 个状态标为 `partial`，主要来自未解析动作（13/14/15）、
速率型粒子的 flow/noise/力场、superEmitter、条带与雾。

基础 11.22.0 客户端同批重导为 `camouflage-11220-native-flow-full-r1`（19,969 件 /
23,419,343,408 字节，441 个静态预览；runtime 7,933 件 / 9,215,991,796 字节）。
2026-12-07 三个 11.22 dataset 已发布为 `11.22.0-20261207-native-flow1`、
`11.22.0_1-20261207-native-flow1`、`11.22.0_2-20261207-native-flow1`：`_1`/`_2` 使用同一
r3 runtime（7,938 件），并叠加 20 件 `gun-effects/` 与 24 个新场景 GLB；基础包使用
`t11_11220_work` 的 r1 runtime。每个 release 删除 42 个旧拍卖批次重复涂装文件，
full verify 与公网抽样回读通过。

样本覆盖 J29（7265）的螺旋桨停止、10113 的开火动作、18801 的一次性炮塔动画、8833 的
状态粒子差异和 24081 的未映射天线事件。

挂载部件场景与独立挂件适用同一渲染规则：`require_lod_component=False` 让无 `LodComponent`
的绘制实体（虎 II 猫、E50 怪物眼等皮肤骨架实体）照常导出；材质缺 albedo 时按挂件契约整批
丢弃并记录 `skipped_missing_base`，只有此时缺失贴图降级为诊断。车体场景仍保持车模的
fail-closed 贴图校验。骨架实体被整批过滤后，其 `attachmentSkins` 记录同步回缩——没有蒙皮
网格可变形的 `MotionComponent` 片段不得对着不可见关节发布（Object 752 的占位枪骨动画即此
规则的首个案例）。回缩后该状态的动作数在验证器里必须为 0 孤儿通道。

字节级相同的预设 GLB 在导出器内合并：同一皮肤视觉按拍卖批次（`1stauc_lot2..6`）和孪生预设
重复登记时，所有条目的 `preview.file` 指向排序最靠前的那一份文件，其余目录删除。
`counts.sharedPreviews` 记录合并份数。11.22.0_1 冻结输入实测合并 21 份（590,426,452 字节）：
KV-2 R77、E-100、AC 14 Pleione、Kranvagn 四个拍卖皮肤各 6 份加 VK3502 BP 2 份，442 个预设
收敛为 421 个 GLB 文件。`version_diff` 的 `previewStates`/`previews` 快照按 `preview.file`
取内容哈希，共享方自然得到相同哈希，无需特判。场景索引对共享方保持有效（字节相同），条目
本身不合并——客户端登记仍逐条存在，选择器去重属于查看器职责。

`scripts/export_asset_pack.py --camouflage-dir <导出目录>` 支持全量构建，也支持 `--refresh-manifest` 向同版未 stamp 的候选包追加 `camouflage/`。打包前核对客户端构建和导出文件清单，重算 manifest 时复核资产包游戏版本。已有涂装的候选包在更换客户端构建时需要重新导出该目录。阿里云发布沿用对象库和 dataset 链接流程。[数据来源与发布](game-data-sources.md#52-资产-originalibaba) · [资产对象库](asset-store.md)

## 独立挂件

`python tools/export_tank_attachments.py --out <out-dir>` 导出 56 项 `kind=customization` 登记。用同一 XML 的 `vehicleFilter` 求值，再按国家和车辆覆盖取得挂件声明。车辆 SC2 的 `SlotComponent.sc.slotName` 和 `NewSlotComponent.slots[].name` 提供精确的插槽名称和局部变换。同一实体可有多个旧式槽位。定位到车体、炮塔或炮管以后，按插槽声明的 `configFilePath` 查注册表 `Name`，再导出 `Path` 引用的几何。装有多个模块版本时，索引保留每个模块的挂点，由当前模块的可见性决定显示。

`attachments/index.json` 记录名称、适用车和逐车挂点（覆盖 547 辆车 11,728 处挂点）。GLB 保持和基础坦克一致的 DAVA Z-up 坐标，`parts[].matrix` 用列主序保存相对于对应模块的变换。挂件场景允许导出无 LodComponent 的渲染实体，仍按 RenderObject 的 LOD 和切换批次字段选取静态几何；动画与粒子扩展契约见 [game-data-sources.md §5.6c](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)。[DAVA RenderObject 批次选择实现](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Render/Highlevel/RenderObject.cpp)

## 源文件校验

以下 SHA-256 对应本次读取的原始 DVPL 字节。以上结论来自静态注册表、场景和着色器，客户端运行时解释以逐项验证为准。

| 源文件 | SHA-256 |
| --- | --- |
| `XML/item_defs/vehicles/common/camouflages.xml.dvpl` | `307f02f8b08dfd2e1d9db4fbb933143a7978ecbcc3e4fe50f6c7c6356da1867c` |
| `camouflages.yaml.dvpl` | `d3126db8dcdc9d279567304e6b7e34b81a4268b138632798afe85e95fad1eebf` |
| `3d/Customization.yaml.dvpl` | `bff454983818a30e83e1a16e6137f9fef2d40d182c938e3479c9a59e65d0ad57` |
| `Materials/Shaders/Default/pbr-fp.sl.dvpl` | `cd5b14ada6e6efcbf9366e2761a834237048505700c4576bc7ad3e9ea4c52a15` |
| `Materials/Shaders/Default/lit-materials-fp.sl.dvpl` | `955fc4f9613c5d95e7b282321cf585b74fecb4ea6be0f5617c483283a5bc82a5` |
| `wotblitz.exe`（Steam Windows 安装目录） | `1a33f2ac03e7bc101d8642a8cc82a1cbef31d9bf696d051e32d1d28348878eaf` |

## 独立预览的未触发闹钟

每次只从初始状态和明确提供的一组信号编译。只对挂装部件检查被隐藏的运动叶节点。选择器必须保持当前状态，计时器只能由未发送的另一组自定义输入启动，回调仅操作自身。验证生产者和接收者的归属，排除其他外部作用、重名、缺失脚本、子级、延迟切换和冲突。同一信号对选择开关必须只有一个写入者。即使写入相同状态，重复接收也保留冲突诊断。再在副本中单独移除该绑定重算，任何其他未决诊断都阻止豁免。原动作队列和场景保持不变。这项判断不用于车体预设、连续战斗或独立闹钟入口。

实际样本中，5377 的第三款涂装在车库不会启动战斗分支的闹钟。战斗及射击预览仍需宿主的炮塔角度和运动控制。13697 的对应节点有子级，13889 还有缺失绑定和随机依赖，两者均保持受限。挂件中切换时使用已知事件前缀的情况见[首次激活](attachment-action-queue.md#从已知输入恢复首次激活)。

## 涂装部件的空脚本槽

WGC 11.22.0.30_7407179 在 `0xa0ffcd` 跳过空 ID 的脚本绑定，访问器在 `0x9b1720` 跳过空引用。仅对该版本解码的静态装配副本，核对目录、组件表、实体和脚本引用后，允许识别只含类型的空槽。保留原树，并在 `wotbPreviewSupport.ignoredScenarioBindings` 逐项写入来源、装配槽、实体、组件和该部件其余的动作诊断。显式非法 ID、未知写入器、动态场景或其他版本沿用原判断。13889 的空槽能与真实的随机脚本分开核对，真实脚本仍缺原局输入，整车不能因此解除限制。

13889 的装配副本中，实体 42 在 `ScenarioEventNode1` 调用 `ScenarioFunctionNode1` 仍需随机观察。相同摧毁事件在不同抽值下会产生不同的待机命令，不能用空槽诊断代替该观察。

## 击毁时保留装配待机动作

当装配的 Added 事件已选中一次性动作，又同时收到击毁信号时，动作可以继续播放。单独的 `destroyed-idle` 需要明确选择，原 `destroyed` 不变。导出器验证装配槽、状态切换、动作绑定、两个击毁信号各自停止的粒子集合和实际绘制骨架。任一项无法证明就不附加场景。场景的 `wotbDestroyedIdle` 记录演示首抽、下次缺少的输入、分支节点、停止组和等价区间。场景和预览始终保留受限标记。

13889 中实体 42 的首抽范围为 0 到 3。0 到 2 不启动动作，3 选中实体 43。第 3 秒的闹钟会再次随机取值。枚举此次所有结果，均在动作结束时回到实体 45，后续时钟却可能不同。演示只覆盖第一次返回，不继续推测。两种击毁信号都会独立停掉已启动的 11 个效果，射击分支的 5 个效果未启动。

仅演示场景附带 `wotbMountedActions`（schema 1）。`source`、`item`、`slot` 指向同一装配，`roots` 从装配原场景的直接子实体开始，保留实体 ID、名称、粒子标记和子级。含动作表的实体按源槽顺序保留完整 `act.*` 字段。验收可沿每条相对路径分别重算 Added、两种击毁信号和 OnShoot 的目标，再核对 `wotbDestroyedIdle.stops`。

## 涂装的三点渐变光束

仅在涂装导出时识别单帧、固定位置、双平面、叠加混合的三点渐变层。按 RGBA 从高位到低位解码黑、中、白三色，保留中点、透明度、预热、菲涅耳、软粒子和 LOD 参数。每个原层在同一节点的 `wotbGradientSprites`（schema 1）下生成一对 x、z 面片，按面片数累计 `rendered_gradient_sprite`。不写入普通精灵列表，避免旧客户端按灰度贴图绘制。

运动挂点须绑定到当前分支实际导出的关节，并核对动作及缩放。静止挂点须与完整绑定姿态一致。缺少绑定、动画帧、活动噪声、遮罩、流动和未证实的组合保留原有诊断。
