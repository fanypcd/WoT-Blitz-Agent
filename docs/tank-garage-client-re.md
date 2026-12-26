# 11.22.0 车库场景导出

装甲查看器默认使用无车库展台，用户可以切换到车库预览。车库 GLB、预览图和清单随同版资产包提供。

本次读取 Steam Windows 正式客户端 `11.22.0.1379_7407169 release/11.22.0 WOTB_Win7` 的基础 `Data/`。`3d/Maps/hangar*` 下有五个自带 SC2/SCG 对的车库（旧大厅 `UI/Screens3/Lobby/Common/HangarScene.yaml.dvpl` 直接指定 `3d/Maps/hangar/hv1.sc2`；联动车库 `hangar_wd_collab` 只在该客户端中提供预设 YAML）。**第 6 座及后续季节性车库契约**：导出器额外扫描 `3d/Configs/Presets/hangars/<garage>/presets.yaml.dvpl`，若 `3d/Maps/hangars/<garage>/` 存在则加载其根场景 `3d/Maps/hangars/<garage>/hangar_<garage>.sc2.dvpl`（例如 `ny_2027` 节日车库；目录存在但缺少根场景时 fail-closed 报错）。

| 场景键 | 客户端场景 | 网格节点 | 嵌入贴图 | GLB 字节 |
| --- | --- | ---: | ---: | ---: |
| `hangar` | `hangar/hv1.sc2` | 28 | 14 | 21,712,936 |
| `hangar_collab_2026` | `hangar_collab_2026/hangar_collab_2026.sc2` | 102 | 84 | 111,829,592 |
| `hangar_halloween_2026` | `hangar_halloween_2026/hangar_halloween_2026.sc2` | 408 | 261 | 95,724,156 |
| `hangar_main_2022` | `hangar_main_2022/hv_main.sc2` | 241 | 113 | 94,048,676 |
| `hangar_platoon22` | `hangar_platoon22/hv_main.sc2` | 270 | 91 | 78,654,892 |

## 放置位置与导出范围

四个现代车库在 SC2 内把坦克位置声明为带 `UserComponent` 的实体，且 `CustomPropertiesComponent.cpc.properties.archive.type` 为 `spawnpoint`。组队车库声明 `pointNumber` 1、2、3，查看器使用第一车位。经典车库缺少该声明，查看器对该场景明确采用原点。导出器将客户端 Z-up 的位置和轴向统一换成查看器 Y-up 的 `(x, z, -y)`。装甲查看器可对车库施加 `anchor` 的逆矩阵，把选定车位对齐装甲场景的原点。

车库 GLB 已包含天空和外部景物。联动车库中的山体实例离停车位数百米，主车库的天穹原始网格横跨约 2,000 米。装甲相机原有的远裁剪仅为车距加 30 米。显示车库时，相机远裁剪距离由车位对齐后的场景包围球和相机位置共同确定，近裁剪与装甲操作沿用原先设置。车库缩略图也使用场景尺寸计算远裁剪。

静态场景取客户端显式声明的可见位、首级 LOD、共享批次和开关初始态，包含 `Decoration Objects` 装饰组。材质的 `ALPHABLEND` 和 `ALPHATEST` 定义决定透明模式。`ALPHATESTVALUE` 启用客户端 `alphatestThreshold` 属性，默认值为 0。没有此定义的裁切材质使用 shader 的固定阈值 0.5。三处 `Landscape` 从 SC2 指定的尺寸、包围盒和分块 u16 高度图构建地面网格，使用材质声明的色图。

网格的三角形数由 SCG 的 `rhi_primitiveType` 和 `primitiveCount` 决定。部分显式 `SpeedTreeObject` 批次在索引缓冲中带八组不同顺序的同一批有向三角形。导出器按声明的三角形数截取一个完整绘制段，要求各段逐三角形精确相等，仅允许顺序不同。其余不符合声明的索引缓冲会中止导出。

静态模型仍是基础层。当前导出器把可见分支中有独立进场触发的 DVAF 和内联动画写入 `mapMotions`，把适用的场景粒子写入 `garage-effects` 节点。动画顶点与逆绑定矩阵保留 DAVA 坐标，外层只做一次基变换。静态与动画网格不能按同一键合批。多个控制器争用的实体、必须等待开战或破坏事件的轨道不自动启动。声音、缺触发依据的角色运动、运行时可换装的车库物件、点灯与灯光脚本留在客户端。

清单的 `scenePlayback` 分别记录可见运动实体、写入片段、各类发射层数和拒绝原因。用 WGC 11.22.0.30 全量重导五座车库，有 11 个可见运动实体、8 个可启动片段、82 个速率层和 1 个单粒子层。查看器核对了 670 个通道样本，14 个动画网格均有绘制提交。另三个可见运动实体缺独立启动依据。组队车库仍缺 `Environment/images_pbr/field_flowers_RM.tex`。组队车库的 13 个投影贴花和一份 Flora 渲染对象计入缺省不输出的对象诊断。

车库沿 SC2 的 `parentMaterialKey` 解析 `NMaterial`。实例槽、属性、旗标和预设覆盖父材质同名项，包含显式关闭的值。材质模板沿 `ULTRA` 引用选择前向 shader。`PBR.material` 和 `PBRSpeedTree.material` 从 `baseColorMap` 和 `baseNormalMap` 取样，传统 shader 使用 `albedo`。PBR 底色乘数来自 `baseColorFactor`，GLB 材质因子限制在 glTF 的 0–1 范围。

客户端 `quality.yaml` 的 `HIGHEST` 对底色和法线均使用 mip 0，各向异性档位为 `16X`。车库纹理从原始最高分辨率解码为 PNG，保留行序。查看器和缩略图按设备能力使用最高 16 倍各向异性采样。`pbr-vp.sl` 280–283 行通过 `pbrUvScale` 和 `pbrUvOffset` 在 UV1 上选择烘焙图集区域。客户端 `pbr-fp.sl` 493、498、538 行使用双通道的第一路作为方向光阴影、第二路作为环境遮蔽，GLB 分别存入 G、R。旧式 `MATERIAL_LIGHTMAP` 依 `materials-vp.sl` 250–255 行取 `uvScale` 和 `uvOffset`，`Decal.material` 的基础变体使用原始 UV1，两者采样 RGB 光照。查看器以 `SHADOW_RECEIVER` 标记启用车库表面的接收阴影。

PBR 网格的 `baseRMMap` 依 `pbr-fp.sl` 148、306、312 行保存粗糙度、金属度及材质系数。树木的 `roughnessAOMap` 依 `speedtree-materials-fp.sl` 63、166 行提供粗糙度和局部环境遮蔽。导出器依据 DDS 双通道标记解包，使用原始尺寸。组队车库有一张常规 BC1 的 `Environment/images_pbr/field_flowers_RM.tex` 缺少此版本的 DAVA 双通道标记，导出器记录通道待确认，材质沿用默认粗糙度和金属度。

组队车库 `background_textured_hangar.sc2` 的 `AlphaMask` 预设声明了独立的 A8 贴图。`materials-fp.sl` 216–218 行将 A8 样本乘入底色 alpha。该批次的 UV0 和 UV1 逐点相同，两张贴图的尺寸相同，导出器把蒙版合并到 PNG 的 alpha。坐标或尺寸不一致时会报告错误。

## 车库光照

五座车库在 `#sceneComponentSets.Default` 声明方向光、阴影和 IBL 探针。导出器保存方向、线性 RGB、强度与高档阴影首段范围，并读取 `IBLComponent.ibl.specular` 指定的 256×256 BC1 立方图 mip 0。立方图按客户端面表转成 2048×1024 全景图，使用装甲查看器的 `(x,z,-y)` 基底和 glTF 的图像行序。

环境图不再是原始立方图直出：`cubemap-mipmap-copy-fp.sl` 先对样本做 `SRGBToLinear`，再乘 `pow(sample, environmentGamma)` 与 `saturate(N.z + environmentGroundFactor*2)`；`environmentMultiplier` 留到运行时线性相乘。导出器按同一公式把 gamma 与地面半球遮罩烘进全景图（`tools/wotbtools/wotb_cube.py: apply_ibl_response`），查看器只解码一次 sRGB、按 `environmentIntensity` 乘倍率，因此线性 PBR 的照度与客户端一致。

`asset.extras.wotbGarageLighting` 与场景同名 extras 的版本为 1，字段为 `direction`、`color`、`intensity`、`shadowRange`、`environment`（glTF 纹理索引）、`environmentIntensity`、`environmentGamma` 和 `environmentGroundFactor`。五座车库的实际参数为：经典 `10 / 2.3 / gamma 0.7 / ground 0.5`、联动 `8 / 2.0 / 1.1 / 0.4`、万圣节 `3 / 2.9 / 1.0 / 0.6`、默认主车库 `7 / 1.7 / 1.0 / 0.6`、组队 `6 / 1.0 / 1.0 / 0.3`（强度 / 环境倍率 / gamma / 地面因子）。对齐车位时同步旋转方向光和全景反射。车库和坦克共享方向光、环境反射与实时坦克阴影。查看器用 Three 的 PMREM 从全景图生成漫反射及粗糙度级别。

`index.json` 的每个场景另带 `lighting`（不含 glTF 纹理索引）与 `environmentFile`（如 `hangar_main_2022/environment.webp`，无损 WebP）。装甲查看器默认选择无车库，用户可按「车库」按钮切换。展台从主车库加载 `environment.webp`、太阳、阴影范围和归一曝光（`garageExposure(7)=3/7≈0.428`），按同一车位变换旋转环境图，全景图不参与背景绘制。独立的 2048×1024 WebP 与主车库 GLB 内嵌 PNG 的 RGB 像素完全一致，已包含地面方向衰减。索引或图片缺失时，使用有地面方向衰减的中性探针和可用的方向光记录。选中真实车库时加载该场景的网格、环境探针、倍率和旋转。

## 分层地表

联动和组队车库的地形实例通过 `StandardLandscapeAllQualities.material` 的 ULTRA 模板启用 `tilemask` shader 的 `LANDSCAPE_PBR` 分支。原有 GLB 仅使用覆盖整个高度图范围的 `colorTexture`。在联动车库，2048×2048 底图覆盖 400×400 米。客户端另外采样四层 1024×1024 的细节纹理，`textureTiling=(30,30)`，再乘各层自己的 `tileScale`。`tilemask-vp.sl` 167–171 行给出基础与平铺 UV，`tilemask-fp.sl` 179–259 行给出底色、法线、粗糙度与环境遮蔽的高度混合。

GLB 材质的 `extras.wotbGarageTerrain` 版本 1 保存显式的纹理索引和标量参数。`albedoHeight` 是四个保持 BC3_UNORM_SRGB 语义的 PNG，RGB 为底色，A 为线性高度。`surface` 是四个线性 RGBA PNG，RG 是解包后的细节法线 XY，BA 是粗糙度与环境遮蔽。`mask` 指向 `tileMaskHeightBlend`，`modulation` 指向 `pbrAlbedoRoughnessMap`。平铺与混合参数为 `tiling`、`scales`、`heightScale`、`heightOffset`、`heightSoftness`、`maskWeight`。纹理均保留其原生尺寸，细节纹理在运行时重复采样。地表的大尺度法线来自高度图网格，四层细节法线在该网格切线空间混合。烘焙光照的采样使用地形 UV0。旧的 `colorTexture` 作为普通 glTF 的底色。

## 生成和校验

```powershell
python tools/export_tank_garage.py --out <garage-out-dir> [--preview-dir <preview-dir>]
node tools/render_garage_previews.mjs <WotbTools/frontend> <dataset-url> <preview-dir>
PYTHONPATH=tools python -X utf8 tools/test_export_tank_garage.py; PYTHONPATH=tools python -X utf8 tools/test_export_ibl.py
```

`index.json` 指定默认主车库（`hangar_main_2022`）、各场景 GLB 路径、车位、源组件、`lighting` 和 `environmentFile`，`inventory.json` 列出逐文件大小与 SHA-256；环境 WebP 与 GLB 内嵌 PNG 同源（均已烘过 gamma 与地面遮罩）。`tools/render_garage_previews.mjs` 从本地资产服务读 `/garage/index.json`，复用 WotbTools `three` 与 `garageLighting.ts` 经 CDP headless Chrome 在固定机位渲染 480×270 WebP 缩略图，再经 `--preview-dir` 合入导出目录。打包通过 `scripts/export_asset_pack.py --garage-dir <导出目录>` 接入（追加至同版未 stamp 候选包时配合 `--refresh-manifest`，随后做 dataset stamp）。导出校验锁定：嵌入纹理行序与通道、光照绑定 GLB UV1 与客户端图集坐标、组队背景板 alpha（底色 alpha × A8）及两座分层车库四层纹理/遮罩/调制/平铺逐张一致。
