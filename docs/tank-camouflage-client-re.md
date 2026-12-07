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
python tools/export_tank_camouflage.py --refresh-from release/viewer-11220-sunlight/datasets/11.22.0 --localizations release/.native-cosmetics/cdn-localizations --localizations release/.native-cosmetics/dynamicContentLocalizations --out release/cosmetics-11220-native
```

本地 `11.22.0-20261130-viewer10` 相对 viewer9 仅变更挂件包（74 件，含动效 extras）并新增 740 份 `phase.json`（完整候选 `11.22.0-full` 已补至 742）；该版涂装目录 5,498 件 / 8,432,526,807 字节。2026-12-01 的全量重导（下节）已把 441 套预设全部补齐并裁正图卡，当前查看器候选为 `11.22.0-20261130-viewer10-camo-all`，旧 `viewer10` 的涂装目录移到 `release/camouflage-viewer10-11220-old` 保留回滚。

## 涂装动效与图卡契约（2026-11-30）

### 动态投影图案的原始 mipmap

客户端为「缤纷」的旧式色图和 PBR 色图、法线图、粗糙度与金属度图都提供了 9 级 DDS mipmap。旧导出只写 256² 原图，网页自动生成后续级别。以法线图的 128² 级别为例，坐标 `(87,44)` 的两个原始通道为 `(165,150)`，从 256² 原图对同一区域做 2×2 平均会得到 `(155.5,211.5)`。该差异会改变缩小图案时的法线和高光。

对客户端有效 `animation.isAnimated=true` 所引用的投影 DDS，`patterns.json` 的 `mipFiles` 依次列出客户端自带的第一级到最小级别，`file` 保留第零级。WotbTools 验证尺寸与级数，再把整条链交给 WebGL。11.22.0 共保留 280 张图案的 2,280 张较低级别 PNG。「缤纷」的四张原图及其 mipmap 共 36 个级别全部与原始 DDS 解码逐像素一致。

投影法线和粗糙度／金属度仅由 `pbr-fp.sl` 的 `TILED_DECAL_BLEND_NORMAL` 和 `TILED_DECAL_OVERRIDE_ROUGHNESS_METALLIC` 分支读取。传统材质用 `lit-materials-fp.sl` 的 `decaltexture` 与 `decalmask`，仍以车辆原有 `normalmap` 着色。WotbTools 按命中的材质遮罩分支加载这两张 PBR 专用图。

### 图卡预览

`camouflage/icons.json` 收录客户端 `CamouflagesShop` 的卡片图，共 513 项：`Skin` 455 项、
`CustomSet` 56 项（挂件卡全覆盖）、`Voiceover` 2 项（`voiceover_test` 指向
`~res:/Gfx/UI/CamouflagesShop/Voiceover/Bobr.txt` 但客户端无图）。有图引用 512 项，
按内容寻址去重后写 486 张 webp（多张 `.txt` 可指向同一张贴图）。查看器对涂装与挂件
统一以 `item.key` 查这张表，命中即用原生卡图，卡片不再画边框，库存页文字为纯文字行。

客户端卡图是 **256×256 画布，实际内容只在左上角**：502 张内容框 181×181，9 张
149×149，1 张 145×145。整张画布下发时 `object-fit: contain` 会把内容显示成
181/256 ≈ 71% 大小，选择器里看起来比 72×72 纹样预览小一圈。导出器现按 alpha
内容框裁边并以无损 WebP 重写（无 padding 的图逐字节透传），`icons.json` 同时记录
`sourceSize` 与 `crop`；512 项全部裁边，486 张唯一文件的像素内容不变。

1,136 项涂装里 512 项有原生卡图，623 项没有：411 项同时声明 `texture` 与 `colorMap`
（如 `steppe_taiga` 声明 `ussr/ussr_s_01` 与 `ussr/images_pbr/ussr_s_01_BC`），212 项
只声明 `texture`；另有 1 项 `voiceover_test` 没有外观数据。这 623 项走客户端
`CamoDataProvider::CacheSprite`（`0x7a0830`）的 72×72 纹样预览：该函数调用 `0xb23b20`
取 `extended.camoInfo.textures[0]`，把整张纹理直接交给 sprite 构造
（`0x7a0c67 → 0xe77130`，调试名 `FBO sprite for camo %d`），没有颜色、第二张纹理或
UV 变换参数。

camoInfo 加载器已确认两个有序向量：`texture` 在结构偏移 `0x68..0x74`、`colorMap` 在
`0x78..0x84`，两槽都会通过加载。**`textures[0]` 由哪一步、按什么顺序从两个声明槽
（以及 PBR/质量变体）里选出，仍未定位**，因此运行时对 623 项无卡图涂装保留
`general.colorMap ?? general.texture` 的旧实现作为纹样来源，并在渠道不支持时按部分
支持上报，不猜测槽位顺序。

2026-12-02，浏览器图卡增加 `patterns.json` 的可选字段 `opaquePreviewFile`。
客户端 `TILED_DECAL_ANIM_MASK` 分支将色图 alpha 用于脉冲强度，并用车辆遮罩
控制底色覆盖（`pbr-fp.sl:362–384`、`lit-materials-fp.sl:294–332`）。「温馨的回忆」
和「职业绿」等纹样的透明区仍包含完整 RGB。导出器对显式启用 `isAnimated` 和
`aniMask` 的图卡另写 RGB PNG，浏览器在找不到原生图标时按当前车辆的有效动画声明
选用该预览。3D 材质继续读取含 alpha 的原纹样。旧数据包没有该字段时沿用旧预览。

### 涂装脉动

客户端材质属性在 PE 构造（`0x79157c-0x791629`）中补齐默认值，YAML 在
`<look>.animation` 下逐项覆盖（同时支持 `general.animation` 与`<part>.animation` 部位级
声明）。查看器按 look → 国别覆盖 → 车辆覆盖逐字段合并，默认值：

| 字段 | 默认 | 含义 |
|---|---|---|
| `isAnimated` | false | 是否启用脉动 |
| `aniMask` | false | 脉动掩码改用纹理 alpha（PBR）或 alpha×覆盖率（传统分支） |
| `power` | 1 | 波幅（W 的 0.5×power 系数） |
| `speed` | 1 | 时间窗速度（rad/s） |
| `aniAmplitude` | 0.5 | 时间窗正弦振幅 |
| `middle` | 0.5 | 亮度窗口中心 |
| `width` | 0.1 | 亮度窗口宽度 |
| `smooth` | 0.3 | 窗口软边（取倒数做斜率） |
| `waveSpeed` | 2 | 空间波速度 |
| `waveLength` | 1 | 空间波频率 |

出现未知键、非有限数值或 `smooth <= 0` 时整条动画降级为静态（`supported=false`，
图层标记部分支持），不按"最接近"的语义猜测。

顶点相位取变换前的原始 Y：`nativeY = dot(phase, vec4(position, 1.0))`，`phase` 来自
`glb/<tank_id>/phase.json`（`{schema:1, batches:{<部件节点名>:[a,b,c,d]}}`）。批次节点在
GLB 内统一叫 `0000`，因此按父部件节点名索引（同部件批次共享同一烘焙矩阵，部件名逐车
唯一）。文件由 `tools/export_tank_camo_phase.py` 生成：对每辆车以 `capture_phase=True`
重导并与候选包内 `model.glb` 逐字节比对，一致才写出。`11.22.0` 候选有 740/742 通过；
完整候选 `11.22.0-full` 用当前导出器重导 19217 / 20497（新增 `_nc` 部件，公共网格
位置数据在 20497 上逐字节一致）后，两车相位均为恒等行，覆盖达到 **742/742**。

片元按客户端 `pbr-fp.sl` / `lit-materials-fp.sl` 计算：

```
窗口 w   = aniAmplitude · sin(t · speed)
斜率 z   = 1 / smooth
下沿 x   = (middle − width/2 + w − smooth) · z
上沿 y   = (middle + width/2 + w) · z
波幅 W   = 0.5 · power · (1 + cos(nativeY · waveLength + t · waveSpeed))
亮度选择 = clamp(brightness · z − x, 0, 1) − clamp(brightness · z − y, 0, 1)
```

PBR 分支在 sRGB 空间把 `pattern × (animMask · W · selector)` 加到图案上再转线性、按
覆盖率混合；传统材质（`Textured.material` 且非 PBR）在光照结果之后把同一乘积作为
emission 累加。`t` 由查看器/回放时钟驱动，暂停与回拖复算同一帧。

### 投影材质扩展（2026-12-01）

`projectedPaint` 原先只混合底色，`normalMap` / `rmMap` / `decalTileColor` /
`albedoFlatColor` 等一律按部分支持提示。现按客户端着色器与导出布局补齐：

- **法线**：DXT5nm 解码后 PNG 的 R/G 是法线 XY（B=0）。查看器保留坦克底色的
  `normalMap`（作为 `N` 与切线基来源），把 decal 法线作为独立 uniform，在
  `normal_fragment_maps` 之后按 `sqrt(1−x²−y²)` 重建 Z，再在切线空间按
  `NormalBlendUDN(n1,n2)=normalize((n1.xy+n2.xy, n1.z))` 与两段 `saturate(2×)`
  lerp 混合（`pbr-fp.sl` 405–416、`normal-blending.slh`）。此前替换底色法线并用
  世界空间线性 `mix`，遮罩部分覆盖处会丢失底色法线。
- **粗糙度/金属度**：`decode_dds` 把双通道容器重排为 R=粗糙度、G=金属度（见
  [模型导出](local-model-export.md)），查看器按同一通道写出
  `roughnessFactor` / `metalnessFactor`，再按遮罩覆盖率与底材质混合
  （`pbr-fp.sl` 418–421）。343 个 `rmMap`、269 个 `normalMap` 引用在
  `patterns.json` 中全部存在（缺失 0）。
- **UV 变换**：着色器 `pbr-vp.sl` 250–267 先乘 `decalTileCoordScale`，再以
  `(0.5, 0.5)` 为中心应用 `tiledDecalTextureTransform`。查看器按
  `lookScale × materialScale × partScale → decalTileScale → shear → rotation →
  decalTileOffset` 复算；330 个涂装的 `general.decalTileRotation` 由此不再落入
  “未实现”分支。矩阵角度正负按行向量右手系实现；客户端构造矩阵的符号约定仍
  以真机画面为准，属当前唯一未做逐值比对的实现细节。
- **车辆坐标比例（2026-12-01 修）**：`pbr-vp.sl` 260 的
  `decalTileCoordScale` 来自车辆材质的 `NMaterial` 配置；现代坦克的
  `Default` 配置为 `(5,5)`，缺省时着色器取 `(1,1)`。客户端把它与涂装自身
  `scale`、坦克参数 `textureTransform` 的逐部件 `scale` 相乘后写入该属性；
  查看器此前只用了涂装 `scale`，后来又漏掉逐部件因子，通用涂装图案仍比客户端
  大 1.4 倍（IS-4 的 `hull`/`turret_01`/`gun_02` 均为 `1.4`），纹理被拉伸后
  显得模糊。`export_tank_camouflage_pack.py` 现在把逐材质值写进
  `vehicles/<tank>.json` 的 `decalTileCoordScale`（11.22 的 742 辆车、53,936
  条绑定，其中 30,356 条非 1），并另写车辆级 `textureTransform`（本地数据集
  437 辆车、2,401 个部件，其中 63 个 `enabled:false`）；`enabled:false` 的部件按
  `(1,1)` 处理，缺失部件同样回落
  `(1,1)`，字段格式非法时该网格保持 fail-closed。`textureTransform` 的
  `shear`/`rotation`/`offset`（14/31/20 个部件非恒等）尚未并入矩阵，当前只取
  `scale`；旧资产包无这些字段时按 `(1,1)` 回落，需要重新打包才能获得修正。
- **遮罩 UV（2026-12-01 修）**：车辆遮罩按**基础 UV** 采样（传统分支
  `lit-materials-fp.sl` 288 `tex2D(decalmask, input.varTexCoord0.xy)`），只有
  decal 图案使用 `varTexCoord0.zw`。此前查看器把遮罩也乘上
  `scale`/`decalTile*`，通用涂装（`scale≈0.5`，遮罩被裁到左上四分之一后拉伸到
  整车）和带旋转的 anicamo 会在错误车体面板上出现迷彩；现遮罩单独使用基础 UV。
- **遮罩纹理（2026-12-01 修）**：应用门禁取 `decalmask`（`0x8652b5` 要求该
  属性存在，缺失则跳过整块材质）；像素覆盖率按着色器分支取：PBR 材质用
  `maskMap`（`pbr-fp.sl` 306–308，`mask.r`；`mask.g` 另供 `DIRT_COVERAGE`），
  传统材质用 `decalmask`（`lit-materials-fp.sl` 288，`FP_A8`）。此前查看器走了
  两次弯路：① 用 `maskMap` 覆盖但没加 `decalmask` 门禁——履带/轮组只有
  `maskMap`，其中履带 `maskMap.r` 全 255，整条履带被涂装；② 加了门禁却把 PBR
  覆盖也换成 `decalmask.A`——负重轮的 `decalmask.A` 均值约 0.29（不排除轮面），
  而 `maskMap.R≈0` 才是客户端的排除依据，结果负重轮被涂装，白色纸纹/脉冲也按
  错误的覆盖范围铺开。现在：门禁 + 分路径覆盖；Super Conqueror 负重轮
  `maskMap.R=0` → 不涂装，履带无 `decalmask` → 跳过。`decalmask` 的 PVR3
  容器有两种通道布局：`0x80000006C` 解码为 RGB（遮罩在 R=G=B，alpha 恒 255），
  `0x800000061` 解码为 alpha-only（RGB 恒 255，遮罩在 A）；导出器此前把两者都
  记成 `R`，alpha-only 遮罩读出恒 255。现按像素格式取 `R`/`A`（未知 fail-closed），
  本地数据集 218 辆车、15,284 条绑定、221 张遮罩从 `R` 改为 `A`。GLB 按材质名
  合并实例：同一名字下只有部分实例声明 `decalmask` 时（J29_Ju_Nu_BP 为 70/73），
  查看器按有声明处理；无法按实例区分的 3 个未声明实例会随合并材质一起覆盖，
  这是当前 GLB 材质名契约的已知限制。
- **色调**：`decalTileColor` 乘到 decal 层（`lit-materials-fp.sl` 289/481），
  `albedoFlatColor`（履带用 `albedoFlatColorTrack`）是客户端的
  `flatColor` / `baseColorFactor`，乘到**车辆底色**而不是 decal
  （`lit-materials-fp.sl` 216、`pbr-fp.sl` 275）；查看器现先给
  `diffuseColor` 乘 flat 色再混合图案。
- **发光**：`emission.emissiveColor` 按 `mask × decalAlpha` 累加到
  `totalEmissiveRadiance`（`pbr-fp.sl` 366 的 `TILED_DECAL_EMISSIVE_COLOR` 分支）。
- **动画 program 缓存（2026-12-01 修）**：脉冲常量（amplitude/speed/middle/
  width/smooth/power/waveLength/waveSpeed）此前直接内联进 GLSL，而
  `customProgramCacheKey` 只区分 static/pulse、pbr/legacy、normal/RM/
  emission，没有区分 `aniMask` 和参数。同一辆车先选「缤纷」再选
  `anim_rating_battles_2022` 时，两者都带 BC/NM/RM，可能命中同一个 program，
  第二款拿到第一款的脉冲。现常量改为 `wotbCamoPulseA/B` uniform，cache key
  纳入 `aniMask`；不同常量可共享 program 但 uniform 各自生效，回归用例覆盖
  「同 key 不同 uniform」与「aniMask 分支不同 key」。
- **PBR 底色限幅（2026-12-02）**：`pbr-fp.sl:382–403` 先在 sRGB 图案上叠加脉冲，再转线性并按覆盖率与车辆底色混合。`pbr-fp.sl:502` 对混合后的底色限幅，随后第 541 行将它交给 PBR 光照。WotbTools 对投影涂装在 Three.js 的 `<lights_physical_fragment>` 前做同样的 RGB 限幅。以「蝴蝶效应」和「缤纷」源图案像素做固定相位复算，原先的混合结果分别出现 1.603 的蓝通道和三通道均大于 1 的白色，限幅后分别得到 1.000 的蓝通道和线性白色。传统涂装的脉冲继续在光照后累加。
- **扩散**：`spreading` 是客户端按 `spreadingProgress` 推进的揭示动画；查看器的
  外观选择展示完成态（progress=1，边界项为 0、遮罩全开），因此按静态完成态呈现，
  不再标记部分支持。
- **仅有旧纹样**：材质带 `decalmask` 但涂装只声明 `texture` 时，客户端在
  `0x86cf00` 路径先合成 decal 纹理再绑定；查看器以 `texture` 作为 decal albedo，
  alpha 与车辆遮罩共同决定覆盖率，并按同一路径的 `rmMap`/`normalMap` 扩展渲染
  （227 个投影涂装在 369 辆现代车上走此路径）。合成纹理的通道打包未逐字节复刻，
  但外观可完整预览，不再因此标部分支持。
- **共享图案分辨率**：`patterns.json` 的 1,699 个引用中 1,586 个源 DDS 为
  256×256、113 个为 512×512，最大 512；导出器 `max_dim=0` 不做缩放，客户端也不
  提供 1024/2048 共享图案变体。需要更高精度的只有车辆专属传奇皮肤，其
  `*_skin*_BC` 源贴图 356/391 为 2048×2048（另有 14 个 1024、10 个 512、8 个 256、
  2 个 128）。

上述扩展后，`anim_realistic_camo`（战火，旧纹样 + RM + 脉冲）在 Super Conqueror
（`tankId=19281`）上不再显示“部分预览/暂无预览”；`11.22.0-full` 补齐 19217/20497
相位后，投影涂装的材质/相位部分支持提示已清零，剩余仅为缺失或冲突遮罩等真实数据缺口。
2026-12-01 的遮罩 UV 修正同时解决了通用涂装（`the_stony_soil`、`green_tundra` 等
`scale≈0.5` 的 common/universal 图案）遮罩被裁切拉伸、以及 anicamo 旋转后遮罩与
图案不同步的问题；`projectedPaint` 回归用例锁定“遮罩用基础 UV、图案用 decal UV”。
同日的遮罩修正最终落在“门禁 + 分路径覆盖”：`0x8652b5` 的 `decalmask` 门禁
跳过履带/部分 style 件；PBR 材质覆盖率取 `maskMap.r`（`pbr-fp.sl` 306–308），
传统材质取 `decalmask`（`lit-materials-fp.sl` 288）。此前一度把 PBR 覆盖也换成
`decalmask.A`，但该通道在 Super Conqueror 负重轮上均值约 0.29、并不排除轮面
（`maskMap.R=0` 才是排除依据），故负重轮被误涂；回归用例锁定“仅 maskMap 的
履带不参与涂装”与“PBR 覆盖取 maskMap、legacy 取 decalmask”。PVR3 通道修正
仍保留给 legacy `decalmask`：alpha-only（`0x800000061`）取 A，RGB
（`0x80000006C`）取 R。
本地 `test-data` 的 742 辆车（218 辆、15,284 条绑定）与 `camouflage-11220-all`、
`asset_pack_11220_camouflage_candidate` 的 `masks.json`（各 221 张）已同步重算；
历史 viewer10 数据集未回改，重新导出时会走修正后的规则。

2026-12-01 修：装甲查看器 `appearanceScene.show()` 对投影涂装只调 `paint.show(active)`，
没有传时间，`projectedPaint` 的 `uTime` 恒为 0，Pulse 实际不播放。现与挂件同一路径每帧
传入挂钟（`paint.show(visual, now)`），87 个 `isAnimated=true` 的投影涂装恢复脉动。
`phase.json` 在完整候选 `11.22.0-full` 中覆盖 742/742；19217 / 20497 随模型重导补齐。

### 挂件动效

挂件 GLB 的材质 `extras.wotbTextureScroll` 承载两类动态：

```json
{"speed": [u, v], "offset": [u, v], "additiveTint": [r, g, b, a]}
```

- `speed` / `offset` 来自客户端 `TEXTURE0_ANIMATION_SHIFT` / `TEXTURE0_SHIFT_ENABLED`，
  只作用于 UV0；运行时 `uv0 += offset + frac(speed × t)`，负值按 `x − floor(x)` 回绕。
- `additiveTint` 只在 `Textured.material` + `AlphaBlendAdditive` 时写出，值即
  `flatColor`（HDR rgb 原样保留）：蓝 `(0.4810, 0.9521, 1.8944)`、橙
  `(1.3975, 0.8325, 0.2675)`、紫 `(0.9320, 0.7622, 1.8944)`。运行时改为无光照
  `SrcAlpha + One`、关深度写与投影的光晕层。

本批挂件包为 73 个 GLB / 76,734,346 字节（74 件），`attachments/index.json`
SHA-256 `db1c8a5b25573e06ec4e66999366dac46be2ce58056a93e342799a8f0dff9649`、
`inventory.json` SHA-256 `75fe16d863ee8bb9fcc92f36afe790cd57e9138a8be35694d54e605b6c417416`，
56 套 / 73 模型 / 9,012 个可预览配对 / 567 条保留诊断。

2026-12-01 修正：`set_defender`（防御无人机）的 `Shadow` 材质引用客户端 PC 包中不存在的
`images/Shadow_BC` / `images/Shadow`，旧导出把整件判为缺失贴图。现导出器在
`skip_missing_base` 下丢弃**缺少 albedo 的材质批次**（只丢阴影平面），保留无人机本体并
正常写出 GLB；`set_defender` 因此新增 253 个可预览配对（8,759 → 9,012，诊断 820 → 567）。
`set_ghost`（幽灵灯）与 `set_rating_power_holo`（评级全息）仍是**纯特效集**：前者只有
`ParticleEffectComponent`（11 个发射器，核心是 `particlesStripe`/`mesh`/`superEmitter`
拖尾），后者只有 `mesh` 粒子层（全息面 + 故障噪声），都没有可导出的静态网格。当前
`export_visual` 按 fail-closed 返回 `No drawable static geometry`，这两套共 542 条诊断
保留；要显示它们需要挂件粒子渲染器与对应层语义，不能以静态 GLB 冒充。

挂件的 **UV0 滚动 / 加色光晕**已由 `cosmeticMotion.ts` 每帧推进。当前批次 5 个 GLB 携带
`wotbTextureScroll`（其中 3 个带 `additiveTint`）；其余动画来自 `MotionComponent` + `SkeletonComponent`（特斯拉炮、
音乐头、雪人、雷达等 25 个源场景）或 `ParticleEffectComponent`（激光、灯光、电火花），
当前导出仍是静止绑定姿态，**这部分挂件动效尚未实现**，不能把“已有 scroll 支持”当作
全部挂件动画已覆盖。

已知状态切换限制：`Birthday_Ten_Trace_mtr` 的材质确有 `(0, 0.15)` 滚动声明，但它所属
批次位于两层 `StateSwitcher activeState=0` 的非激活态；导出按声明的活动态执行，
`set_birthday_9` 的 GLB 只含 `Birthday_Ten_Medal_mtr` 与
`Set_Birthday_9_Cracked/Medal_Start`，运行时因此没有该滚动效果。挂件状态选择语义
（StateSwitcher 的解算是否为查看器目标态）待后续单独核对。

### 候选与验证

本地候选 `release/viewer10-native-motion/datasets/11.22.0` 现为 release
`11.22.0-20261130-viewer10-camo-all`：14,304 件 / 14,768,365,840 字节，content digest
`sha256:be2e36fbc6785dbe8308ad08f9394a95ceac8ea280a150901f8ef821b9568f34`，
manifest `sha256:c0df2db9e5df531dbad6bcbe4dc08ff878e1d7d1df6aef13e2b4e74ece67a1f6`，
`verify --full` 通过。相对旧 viewer10（14,168 件 / 13,437,400,087 字节，content digest
`sha256:4d838177…`），`camouflage/` 从 5,498 件 / 8,432,526,807 字节增至 5,634 件 /
9,763,492,560 字节（441/441 预设模型 + 裁边图卡），挂件 74 件、740 份 `phase.json`、
车库 12 件与基础资产逐字节不变。WotbTools 全量 618 文件 / 7,503 用例、vue-tsc、
shader-check 通过；视觉由用户验收。

2026-12-01 的完整本地候选为 `release/viewer10-native-motion/datasets/11.22.0-full`
（release `11.22.0-20261201-viewer10-full`）：14,307 件 / 14,770.0 MB，content digest
`sha256:84d89b57…`、manifest `sha256:21e07ceb…`，`verify --full` PASS。相对
`11.22.0` 变化挂件包（73 GLB / 9,012 配对 / 567 诊断）与 `glb/19217`、`glb/20497`
的当前导出器模型；这两辆的相位均补齐为恒等行，`phase.json` 覆盖 **742/742**，
其动画涂装不再按部分支持提示。

## 车辆材质预设与挂件

通过车辆 Parameters 的 `blitzModelPath` 定位主场景。使用涂装的 `preset` 精确匹配 SC2 `NMaterial.configArchive_N.configName`，取得该配置贴图、属性与材质标志，并按材质继承关系解析各部位。场景脚本还会按挂件或已装备预设切换节点状态。

| 样本 | 数据链 |
| --- | --- |
| IS-4，`tankId=6145`，`skin2_is_4`，涂装 ID 845 | `preset=Skin_02` 命中 `3d/Tanks/USSR/IS_4M.sc2` 的同名材质配置，引用 `IS_4_skin2_BC/NM/RM`、`IS_4M_skin2_CM`。YAML 将 `Skin_02_hull`、`Skin_02_turret_01` 槽位绑定到两个独立挂件，主场景含 `FindChildByName` 与 `ActivateState` 脚本。 |
| T-62A，`tankId=13825`，`skin3_r87_t62a`，涂装 ID 875 | `T-62A.sc2` 含 `Skin_03` 材质及其遮罩。YAML 没有 `customEntities`，SC2 仍有脚本读取 `GetAppliedSkinMaterialConfigName`、比较 `Skin_03`、切换炮塔节点状态。 |
| AMX M4 mle. 49，`tankId=16705`，`liberte` | XML 为 `improved`。YAML 在 `override.france.override.F74_AMX_M4_1949.preset` 声明 `AMX_M4_1949_Liberte_Skin`。 |

`customEntities[slot].item` 精确关联 `3d/Customization.yaml` 的 `Name`，该注册表以 `Path` 指定场景，再从车辆 SC2 的 slot 取得挂载节点及变换。实测 1,049 行、1,028 个名称、1,027 个不同场景路径，21 个重复名称的记录逐字段相同。1,005 个被引用的挂件名中有 2 个无法关联，`Skin4_S16_Kranvagn_gun_01` 被引用 6 次，`Skin2_M_6_Y_turret_01` 被引用 1 次。应记录受影响的涂装与槽位并暂停对应完整外观输出。另有 `hangarOnly`、`set_empty_dummy` 和一处 `customEntities` 嵌套结构，首次导出需保留其原始声明并验证各自行为。

`MaterialLib` 已支持显式选择配置。静态扫描 306 个主场景，441 个车辆材质预设（438 款传奇及 3 项 `improved`）全数找到同名配置。60 项无法仅通过 `NewSlotComponent.slots[].name` 关联全套挂件。Caernarvon AX、Emil 1951 与 Gun Carrier BP 的抽查命中旧式 `SlotComponent`，其 `sc.slotName` 是 `SlotTypeN`，附着变换位于 `sc.attachment*`。旧式槽位和 `Low` 质量分支的选择口径仍待对应客户端逻辑。IS-4 的两条 `FindChildByName → ActivateState` 分支与 T-62A 的 `GetAppliedSkinMaterialConfigName → Compare → ActivateState` 分支已用于静态样本，输出的三个切换状态均为 `-1`。两辆各只有一个可视炮塔和主炮组合。[当前模型导出与状态过滤](local-model-export.md)

## 共享投影贴图

- `texture` 及部位后缀 `Gun/Turret/Mask` 指向传统材质纹理，`colorMap/normalMap/rmMap` 及同类后缀提供 PBR 投影资源。引用相对 `3d/Tanks/Camouflages/`。全量解码 1,699 个不同引用，失败为 0。源文件合计 89,848,664 字节，含 938 个 DXT1、145 个 DXT5、608 个带 `0x80000000` 的双通道 DXT5、1 个 DX10 格式 71、2 个格式 77 和 5 个 PVR3。双通道由容器标志判定。[DDS 文件布局与 FourCC](https://learn.microsoft.com/en-us/windows/win32/direct3ddds/dx-graphics-dds-pguide)
- 保留 `scale`、`alpha`、`specularity`、`decalTile*`、`albedoFlatColor*`、`overrideTankNormalMap`、`overrideTankRmMap`、`decalNormalBlend`、`animation` 和 `spreading`。车辆和国家覆盖的声明层级为顶层 → `override[nation]` → 其 `override[stem]`，另有 `general/hull/turret/gun/mask` 部位参数。`alpine_fog`（ID 73）限制法国车，AMX 13 75 的比例由 `[0.434966, 0.440493]` 覆盖为 `[0.458745, 0.496974]`。有五项赛事涂装的贴图声明只出现在覆盖层。
- 投影还需要车辆材质的遮罩。AMX 13 75 的 `decalmask → CamouflageMasks/AMX_13_75_CM.tex` 为 L8 PVR3，在解码 PNG 中读取 R；传统片元着色器 `lit-materials-fp.sl` 287–297 行通过 `FP_A8` 取遮罩。PBR 的 `pbr-fp.sl` 150、308、353–420 行按材质语义采样遮罩通道，混合颜色、法线与粗糙度/金属度；迷彩应用路径以 `decalmask` 为覆盖率来源（见上节遮罩纹理修正）。车辆 XML 另有 `<camouflage><tiling>`，AMX 13 75 的车级值为 `[1, 1, 0, 0]`，两门炮均声明 `[1.12, 1.12, 0, 0]`。普通样本保留这些声明以及底色、投影纹理和逐材质遮罩。
- 当前 11.22 PE 内的 `0x7a99e9 → 0x7a99f8` 先复制父层，再递归调用 `0x7a83c0` 读覆盖层。材质端 `0x86cf74–0x86cf9c` 把两轴比例乘以同一个 `CamouflageSettingsComponent` 因子写入 `decalTileCoordScale`，`0x783440` 查不到对应材质的因子时返回 1。该因子对每个材质缓存其 `NMaterial.decalTileCoordScale`（现代坦克 `5×5`）；坦克参数 `textureTransform` 的逐部件 `scale`（IS-4 `1.4`）参与同一比例，查看器据此把两个因子与涂装 `scale` 分量相乘。逐部件 `shear`/`rotation`/`offset`、传统/PBR 的完整回退和动态特效仍需真机逐值确认；一般样本以源通道检查为主。
- 封面可由 `iconBig` 的明确路径取资源。438 个声明对应 418 个不同路径，去掉 `.txt` 或 `.tex` 后，418 个路径均有同名 `.packed.webp.dvpl` 与 `@2x.packed.webp.dvpl`。XML 的 `icon` 是另一项声明，应保留来源及其缺失状态。

## 实现与发布接入

已新增 `tools/export_tank_camouflage.py`。输出 `catalog.json` 保留全量原始 ID、筛选规则、外观引用、客户端版本及缺项。用下列命令重跑检查包。Python 依赖为 PyYAML、NumPy、Pillow 和 imagecodecs。以同版正式客户端纯 `Data/` 为源，可用 `--game-data` 传入明确版本的数据根。

```text
python tools/export_tank_camouflage.py --out release/camouflage-review-11220 --sample skin3_r87_t62a 13825 --sample skin2_is_4 6145 --sample alpine_fog 5185 --sample steppe_taiga 1 --sample steam 5185
```

传奇样本输出标准 Y-up GLB、自包含 PNG 材质、对应客户端封面和样本 JSON。GLB 用静态挂件几何，样本 JSON 保留动态参数。普通样本输出图案、底色、遮罩和逐车声明，供核对图案及遮罩通道。配置器的 `research/camouflage.json` 继续提供隐蔽加成。

本地 `release/camouflage-review-11220.zip` 含 25 件、55,364,958 字节，SHA-256 为 `5927ca73f49012c9fa7d78333a4c48be58e886cb4e3d9f3e0d5009aa028017f6`。IS-4 GLB 有 32 个网格、12 张内嵌 PNG，T-62A 有 21 个网格、8 张内嵌 PNG。复核了默认场景的节点状态和挂件、图像解码、清单引用及压缩包内逐文件 SHA-256。

## 11.22 全量导出

```text
python tools/export_tank_camouflage.py --all --jobs 8 --out release/camouflage-11220
```

全量目录含 1,136 项注册，其中 637 项共享投影涂装、441 项车辆材质预设、56 项挂件和 2 项语音。索引保留 345,697 个按名册求值的地形涂装配对。包中有 1,699 张投影图案、742 份逐车绑定、1,407 个遮罩引用（按字节内容去重为 1,402 张 PNG）、417 张车型封面和 486 张库存图标（512 项有图，裁边后按内容寻址去重）。1,318 份场景记录与 12,034 个客户端源文件随包保留；全量 17,669 件 / 23,966,844,196 字节。

441 项车辆预设已 **全部输出静态 GLB（441/441）**。此前 68 项失败的四类原因已修：

- 一个实体可带多个同类型 `SlotComponent`，旧遍历按 `comp.typename` 聚合成 dict，只留最后一个，59 个 `Skin_*` 挂点丢失。现在遍历原始 component 列表，并同时接受新式 `slots` 与旧式 `sc.slotName`（旧式变换取 `sc.attachment*`）。
- `customEntities` 的 `Low` 质量包装递归展开（Caernarvon AX 低质量分支）。
- 多个炮塔/炮盾配置重复同一槽位时，把挂件挂到每个候选节点，由当前模块可见性选择（IS-3、AMX 50 100、T-92E1、M-3-Y）；缺 `_mask` 后缀或只声明 `_mask` 时按精确名互推，旧式 `sc.template` 作为最后回退。
- FX-only 场景（`LensLight` 等无 `.scg`）与无静态几何的挂件显式跳过并记录 `skipped`；未注册的 `Skin4_S16_Kranvagn_gun_01`、缺失的 M-6-Y 炮塔槽位同样记录诊断而不是整只 fail-closed。客户端状态脚本仍不支持的 `It19` 保留 `stateError`，其余车身/挂件照常导出。

`python tools/export_tank_camouflage.py --runtime-from release/camouflage-11220-all --out release/camouflage-11220-all-runtime` 从已校验的完整导出生成查看器资产：5,634 件 / 9,763,492,560 字节，441 个 `models/<tankId>/<key>/model.glb`，`index.json` 的 1,136 项中 441 个预设全部有 `preview.file`，无 `error`。

本地查看器候选 `release/viewer10-native-motion/datasets/11.22.0` 现为 release
`11.22.0-20261130-viewer10-camo-all`，14,304 件 / 14,768,365,840 字节，content digest
`sha256:be2e36fb…`、manifest `sha256:c0df2db9…`，`verify --full` PASS。相对旧 viewer10，
`camouflage/` 由 5,498 件增至 5,634 件（+68 个预设模型与裁边图卡），其余挂件、车库、
`phase.json` 与基础资产不变；旧涂装目录 `release/camouflage-viewer10-11220-old` 保留回滚。
查看器选择器不再有 68 个“不支持”的传奇涂装；击穿概率视图下涂装/传奇皮肤保持可见，
热力图以透明材质叠加在皮肤之上（碰撞厚度视图仍按基础装甲材质显示）。

装甲查看器复用基础车模炮塔与炮管的姿态。传奇 GLB 把静态车体、炮塔和炮管保留为命名节点，独立挂件根节点的 `extras.wotb.poseAnchor` 由挂载槽沿 SC2 父级找到所属车体、炮塔或炮管。前端用当前模块变换更新这些显示节点，同时拾取当前可见车模的炮塔和炮管来开始拖动。IS-4 Skilled 对应 `skin_IS-4`，炮塔 `turret_01` 和炮管 `gun_02` 的命名来自客户端场景。

`release/camouflage-11220-rigged` 的 224 个带独立挂件的 GLB 补写了节点锚点。逐件对比原 GLB 的 BIN 区和去除锚点后的 JSON，确认原网格、贴图及其他节点属性一致。查看器涂装目录共 5,498 件、8,431,803,292 字节，清单 SHA-256 为 `28c26436c87f3a19fe6c392ef242e2c44554a08465edd3882f1c8b27c3539294`。

独立涂装目录有 17,533 个文件，共 22,635,107,456 字节。`inventory.json` SHA-256 为 `28be9db9599d4af515050288892672cc0d644071b3a6230ea9d30778c3ab8311`。入口为 `index.json`，逐车数据在 `vehicles/`，静态模型在 `models/<tankId>/<key>/model.glb`。

`python tools/export_tank_camouflage.py --runtime-from release/camouflage-11220 --out release/camouflage-11220-runtime` 从已校验的完整导出生成查看器资产。完整目录的 `source/` 包含约 14.2 GB 的客户端场景、网格、纹理和动画等复现输入（历史全量导出目录已于 2026-12-04 清理，复现输入可由冻结客户端快照重生成）。查看器包的 `index.json` 标记 `profile: "runtime"`，使用原有目录、适用性、外观状态与诊断，逐车遮罩直接引用解码后的 PNG，并列出当前材质槽使用的色彩通道和客户端来源。静态 GLB、共用图案和图标保留原字节。运行时包省去客户端源文件及其引用图。

### 涂装预设的状态动画

传奇涂装同时读取车辆主场景和预设通过 `customEntities` 实际挂载的场景。两者共用挂件的
`ActionComponent` 事件解释。预览可用状态由已解析动作声明，带状态的预设有 `garage` 和
`battle`，并按已绑定事件提供击杀、弹药架殉爆、撞击、自身被击毁、开火、装填、受击、
履带修复、消耗品和联赛等状态。战斗事件先进入战斗待机，联赛状态直接执行对应事件。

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

`scripts/export_asset_pack.py --camouflage-dir <导出目录>` 支持全量构建，也支持 `--refresh-manifest` 向同版未 stamp 的候选包追加 `camouflage/`。打包前核对客户端构建和导出文件清单，重算 manifest 时复核资产包游戏版本。已有涂装的候选包在更换客户端构建时需要重新导出该目录。阿里云发布沿用对象库和 dataset 链接流程。[数据来源与发布](game-data-sources.md#52-资产-originalibaba增量发布流程) · [资产对象库](asset-store.md)

本地候选 `release/asset_pack_11220_camouflage_candidate` 含 25,376 个 manifest 条目，共 27,161,450,356 字节。原有 7,843 个条目的大小和 SHA-256 均与 11.22 基线一致，新增 17,533 个条目逐文件匹配涂装导出清单。候选 manifest SHA-256 为 `86022fb98b4a136b1418a5e206a5221b52218fc0984ee398235a68028e92deb7`。

## 独立挂件

`python tools/export_tank_attachments.py --out release/attachments-11220-viewer` 导出 56 项 `kind=customization` 登记。用同一 XML 的 `vehicleFilter` 求值，再按国家和车辆覆盖取得挂件声明。车辆 SC2 的 `SlotComponent.sc.slotName` 和 `NewSlotComponent.slots[].name` 提供精确的插槽名称和局部变换。同一实体可有多个旧式槽位。定位到车体、炮塔或炮管以后，按插槽声明的 `configFilePath` 查注册表 `Name`，再导出 `Path` 引用的几何。装有多个模块版本时，索引保留每个模块的挂点，由当前模块的可见性决定显示。

`attachments/index.json` 记录名称、适用车和逐车挂点。GLB 保持和基础坦克一致的 DAVA Z-up 坐标，`parts[].matrix` 用列主序保存相对于对应模块的变换。挂件场景允许导出无 LodComponent 的渲染实体，仍按 RenderObject 的 LOD 和切换批次字段选取静态几何。依赖客户端脚本、动画和粒子系统的效果只保留静态预览或不可预览原因。[DAVA RenderObject 批次选择实现](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Render/Highlevel/RenderObject.cpp)

11.22 查看器导出有 72 个挂件 GLB，56 套挂件的 9,579 个适用车辆配对中，8,759 个具备静态预览。验证了 547 辆车上 11,728 个实际挂件挂点。其余 820 个配对属于幽灵、守护者无人机和评级投影三个挂件登记，索引保留客户端状态、材质缺项对应的诊断。本地 viewer9 目录含 74 个文件，共 75,441,855 字节，索引 SHA-256 为 `a0cf96e60357fdebe6bb6a6d297316797b9ae81dea7c7c6c38fd0f85752039b9`。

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
