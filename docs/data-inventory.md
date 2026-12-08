# 数据面清单：运行所需数据总账（来源 · 可替代性 · 完成度）

线上 `11.22.0-20261204-appearance2`（2026-12-04 发布）：在 `11.22.0-20261203-appearance1` 之上以 `cp -al` 硬链接新 release 并叠加 **740 份 `glb/<tank>/phase.json`**（983,079 字节），修复线上动态涂装静止——appearance1 缺全部 phase.json，前端拉取 404 后按 fail-closed 契约禁用脉冲。17,712 件，内容摘要 `sha256:c09898de626ffc4e764cf45934f67a2ebefc434338287bee1c4ad3cacd5f732e`，delta 740 处变更，`dataset.sh link` verify PASS（full=True, tanks=742），公网逐项回读 phase.json 200 且哈希与 manifest 一致。相位文件取自本地 `test-data/datasets/11.22.0`（12-02 导出，逐辆重导 GLB 逐字节校验后写入）；其 glb 与线上 740/742 逐字节一致，`19217` / `20497` 两辆测试集模型为新导出器重导（相位为恒等行）而跳过，线上保持 404（前端 fail-closed，无回归）。 [涂装相位](game-data-sources.md#涂装相位-glbltank_idphasejsontools/export_tank_camo_phasepy)

本地 `11.22.0_1-native-flow`（2026-12-05 导出，2026-12-07 发布）：涂装导出器补齐类型 9 状态切换、原生动画流、定时可见性轨道、固定精灵 flow/noise/mask/循环/长曲线、发射器旋转与静止网格尺寸曲线后的 11.22.0_1 冻结输入全量重导。全量 `camouflage-11220_1-native-flow-full-r3` 19,997 件 / 23,458,396,419 字节（`index.json` SHA-256 `0255610dd59ed084a847de633fc0be727323527ba2e7cdc78464872e648e38d7`，`inventory.json` `f472c6ee9ba476b2a1ee7c1800bac01fa6014bb09d4920d637330ee88d21f3bc`），421 个 GLB；398 个预览状态中 64 个含网格粒子（234 行，82 行为原生流图），14 个状态含 flow 精灵（72 行）、14 个状态含噪声精灵（503 行），`partial` 306（上一代 313）。诊断 `model.json` 的 `sourceEntity` 改为记录序号，重导不再产生与内容无关的字节差异。runtime `camouflage-11220_1-native-flow-runtime-r3` 为 7,939 件 / 9,233,492,773 字节（`index.json` `187262ce4ce19f042c84b48bcc942090c5105bdd5016b7a401b504524a14b54e`，`inventory.json` `134f5cb2e6b2ed7de42c1a74026a03c1ce06714bd16ab5876899ef8f87f5e8f4`）。Carro 45 t（10113）「故障」的受击状态保持炮管、炮盾、炮塔、车体四处网格闪烁与车体三组火花。基础客户端同批重导为 `camouflage-11220-native-flow-full-r1`：19,969 件 / 23,419,343,408 字节（`index.json` `2e5247f3c391d6f6b7ed22975e5f790148f1b84cfd191e84553ae7aae07cf7cd`，`inventory.json` `b2b861471aec61d2c4853060c7a54df71e25fa19c1fe63830f29e2865c407335`），441 个静态预览；runtime `camouflage-11220-native-flow-runtime-r1` 7,933 件 / 9,215,991,796 字节（`index.json` `e6d9e7f978d378ab7bec74f569081b5f3029267fbfe07ff3601e059ce8e1f14e`，`inventory.json` `8e9accb2e3b5d814a2dd7611fc9e09365494592c09d32ffa626afe69fbc05c07`）。三个 11.22 dataset 已发布：`11.22.0-20261207-native-flow1`（18,458 件，digest `sha256:4d80bebb…`，delta 667）、`11.22.0_1-20261207-native-flow1`（18,466 件，digest `sha256:3b9f780e…`，delta 189）、`11.22.0_2-20261207-native-flow1`（18,465 件，digest `sha256:ce456605…`，delta 713）；`_1`/`_2` 同时叠加 20 件 `gun-effects/` 与 24 个新场景 GLB，并删除 42 个旧拍卖批次重复涂装文件。full verify PASS，公网 Carro 45 t、camo index、gun index、旧 19537 同尺寸 `model.json` 与地图场景抽样回读一致，`deploy/assets/verify.sh` PASS。 [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画)

线上 `11.22.0_1-20261204-cosmetic1`（2026-12-04 发布，dataset `11.22.0_1`）：涂装导出器补齐挂件级渲染对齐（部件场景 `require_lod_component=False` + `skip_missing_base`，骨架实体蒙皮批次全被过滤时回缩其 motion 记录）后的 11.22.0_1 冻结输入全量重导。全量 19,997 件 / 23,448,542,122 字节；runtime 7,939 件 / 9,223,638,476 字节，`inventory.json` SHA-256 `de4ce97bd8199870ee06b1a3a1861656f815d2a6b225f4ff956d3c96bfeafd60`。442 预设收敛为 421 个 GLB / 7,961,774,492 字节（拍卖批次与孪生皮肤 21 份字节级重复合并，590,426,452 字节）；101 个动态预设 / 395 个状态保持，全部状态场景孤儿动画通道为 0；相对上一代仅 7 个预设变化——虎 II 猫（5137，+538,060 字节）与 E50 怪物眼（12305，+123,432 字节）蒙皮几何恢复、Object 752（25089）占位枪骨动画回缩、Concept 1B / Wz58T / ISU-152 死骨架动画回缩（蒙皮网格逐一核对完好）、Blizzard BP（9841）无 albedo 批次按挂件契约丢弃。`verify_shared` PASS（含 J29 螺旋桨停止与 10113 开火动作断言）。发布 manifest 19,070→18,444 件（基线 18,487 − 43 删除 + 626 变更，added=0），内容摘要 `sha256:2d25cf4f4b0011bb424a688128e83e8d13672974358e69b3ca104efb10f6cba8`，公网 manifest SHA-256 `232afca056046dcf`（与 version.json 一致），delta.json 669 处变更；`dataset.sh link` 后 6 个 dataset verify PASS，公网逐件回读 r172 新字节与删除 lot 404 均正确，`deploy/assets/verify.sh` 等价断言（全部 dataset version.json 200、根 manifest 与默认 dataset 一致）通过。本地测试数据集 `release/camo-state-publish/consolidated-preview/datasets/11.22.0_1`（18,361 件，full verify PASS）。**发布陷阱（本次实录）**：`cp -al` 克隆后，manifest.json/version.json/delta.json 与上一 release 共享 inode，重算 manifest 必须 **unlink + 临时文件 + os.replace**（用 `open('w')` 截断会同时改坏上一 release 的 manifest——本次已发生并按此修复恢复）；overlay 直传时文件清单要保留命名空间前缀（本次前缀被剥导致 626 件落错层级，已 mv 修复）。本次因磁盘余量走 `mv` 直入 release（未走对象库），后续可用 `asset_store.py adopt` 收敛。挂件域（98.1 MB 单 GLB 版）**未随本版发布**：线上挂件状态为 `{file}` 契约且生产前端正在使用，需等查看器 `{scene}` 支持合入后单独发布。上一代 `camouflage-11220_1-state-runtime`（逐状态 GLB，8,133 件 / 10,026,885,122 字节）与 `camouflage-11220_1-dedup-runtime` 仅留作体积对照。 [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画)

线上 `11.21.0_1-20261204-appearance3`（2026-12-04 发布）：以 11.21.0_1 客户端数据根重导逐辆字节校验后的**按版本相位集合**，17,632 件，内容摘要 `sha256:a89f2180935433e93f55123e01bed623c4d551060be337bbde3ddf2fd457e366`，delta 11 处变更（相对 appearance2 的 728 份共享），`dataset.sh link` verify PASS（full=True, tanks=739），公网回读 phase.json 200 且哈希一致。**739/739 全覆盖、无跳过**：729 辆与 11.22.0 已发布行逐字节一致；9 辆跨版本模型不同源的坦克（12417/12929/13889/20513/29217/4385/4481/5137/9489）按各自 11.21.0_1 模型导出版本行；19217 / 20497 的模型跨版本一致且通过校验，此版补齐（11.22.0 侧因测试集模型重导而跳过的两辆保持 404）；19537（GB_Vickers_Light_105）从 11.21.0_1 数据根无法复现发布模型，保留 11.22.0 验证过的行（其发布模型跨版本逐字节一致，行仍有效）。appearance2（728 份共享，无跳过清单）被本版取代。 [涂装相位](game-data-sources.md#涂装相位-glbltank_idphasejsontools/export_tank_camo_phasepy)


本地 `20261203-attachment-effects-expanded-r9` 重导全部 56 套挂件、75 个源场景及 159 个 GLB，对应 9,579 个可加载配对。101 个状态仍有 28 个标为部分覆盖。挂件目录 1,136 件 / 468,272,908 字节，`attachments/inventory.json` SHA-256 `ffdf675218d86a1534e76c381713aeac40ca191ec8fc2a327236741693395ccb`。全包 17,715 件 / 15,372,985,039 字节，2026-12-03T10:07:29Z 生成，内容摘要 `sha256:03f357a8cf0efe38657032e52ccd183fd608ba0fb8de35b952f276547990c345`，manifest SHA-256 `82c9b2ef5c8fabdbf6ac507253f95f67f84b018143b0d4c393b5fb9f9c9047bd`。挂件经本地 HTTP 逐文件回读校验通过。与 r7 对比，只有百变魔术箱的九个状态 GLB 和挂件 inventory 的文件哈希发生变化。 [百变魔术箱](game-data-sources.md#百变魔术箱) · [魂引者条带](game-data-sources.md#魂引者条带)

本地 `20261203-attachment-effects-expanded-r7` 重导 56 套挂件和 75 个源场景。159 个 GLB 对应 9,579 个可加载配对，101 个可选状态中有 28 个标为部分覆盖。挂件目录 1,136 件 / 468,244,172 字节，`attachments/inventory.json` SHA-256 `a18f762850b53d932b434e1b4a815679b7444ceaa83724ac88c4391487f208c3`。全包 17,715 件 / 15,372,956,303 字节，2026-12-03T09:48:23Z 生成，内容摘要 `sha256:264e80ba949c0ce1be40b33c6a96e487626207bddc797b9fa5b72b8fe50c9003`，manifest SHA-256 `f2c7202fd5836ccb72b1f3ae5f5a14c8f5dff31de99d986a0ed5eee4c413f767`。本地 HTTP 逐文件回读的挂件哈希全部匹配，挂件以外的 16,579 件与 r5 保持字节一致。 [魂引者条带](game-data-sources.md#魂引者条带)

本地 `20261203-attachment-effects-expanded-r5` 重导 56 套挂件和 75 个源场景。159 个 GLB 对应 9,579 个可加载逐车配对，101 个可选状态中有 32 个标为部分覆盖。挂件目录 1,136 件 / 467,472,796 字节，`attachments/inventory.json` SHA-256 `4cc51f21c6c5ce33decd8cee0d03d834c1339ecb4da234c9ba0e597d354532df`。全包 17,715 件 / 15,372,184,927 字节，2026-12-03T09:13:30Z 生成，内容摘要 `sha256:dfa29dc269e63f8408949b19d0c5e0974d97d0dc1406d247efd9925d3beba4b6`，manifest SHA-256 `51a85e1965bd77f000939a37f23acd9d55ecbef3de37a00456c679a31db38e73`。本地 HTTP 逐文件回读的挂件哈希全部匹配，挂件以外的 16,579 件与 r2 保持字节一致。 [挂件运行时扩展](game-data-sources.md#挂件运行时扩展)

本地 `20261203-attachment-effects-expanded-r2` 重导 56 套挂件和 75 个源场景。159 个 GLB 对应 9,579 个可加载逐车配对。挂件目录 1,136 件 / 465,554,208 字节，`attachments/inventory.json` SHA-256 `df36f908ff0728a914c7ea03b120f9c7ad55262812587fa856558d5e462001e2`。全包 17,715 件 / 15,370,266,339 字节，2026-12-03T08:48:16Z 生成，内容摘要 `sha256:2c15889d462201cbfb9d01d22aced05caff2f74624594621cdef61fd518fbb79`，manifest SHA-256 `cef3d789fcb9da789c19bc321f7f47988fd34fd9ad8613877b7841f9f86e4fbd`。 [挂件运行时扩展](game-data-sources.md#挂件运行时扩展)

本地 `20261203-attachment-emo-ghost` 更换表情符号灯与魂引者的 14 个 GLB、挂件索引及 inventory。保留 56 套挂件、145 个 GLB 和 9,579 个可加载逐车配对。挂件目录 1,122 件 / 436,015,088 字节，`attachments/inventory.json` SHA-256 `4c9a789d80a9197959dd23745781cc903094e4dddf9f72c903b0c9b8c71dc621`。全包 17,701 件 / 15,340,727,219 字节，2026-12-03T06:57:43Z 生成，内容摘要 `sha256:d58663755519245fb28c521bac2b584544ae1257c74ac1b4de30964bca626e85`，manifest SHA-256 `8d9e311f450e0530e93364fe849093366f546607014c3044bfbe1a53207e362b`。 [源场景和覆盖缺口](game-data-sources.md#表情符号灯与魂引者)

本地 `20261203-attachment-events` 包含 56 套挂件、145 个 GLB、9,579 个可加载逐车配对。挂件目录 1,122 件 / 438,095,536 字节，`attachments/inventory.json` SHA-256 `5b158e7df7cfc4289ff1ff50bded9b4f275a2140c9430e6364bec24f171dcbcb`。全包 17,701 件 / 15,342,807,667 字节，2026-12-03T06:35:01Z 生成，内容摘要 `sha256:b2964027b40c763f9215f383fd0899b787cc8c06023792543d51a6f2dbfb114c`，manifest SHA-256 `77ced602eb9950a9889fcc3db9d6d77f75bd90ac6c71eb770e439e6904ca82b1`。 [挂件事件与运动网格](game-data-sources.md#挂件事件与运动网格)

本地 `20261203-attachment-fx-recheck` 更换四个已有 GLB，新增魂引者独立提灯和评级指示器的无联赛 GLB。全部 56 套共 82 个 GLB、9,579 个可加载逐车配对，新增 310 个评级指示器配对。挂件目录 1,059 件 / 256,741,686 字节，`attachments/inventory.json` SHA-256 `4debc03e69005847f467015c01ee3ae13be2cf6ff69f25e2bcf91612cfe0b963`。全包 17,638 件 / 15,161,453,817 字节，内容摘要 `sha256:79aa29a7c9426de637af00e023a3d7d34ae74f616c6e74e261b375fdc72ba86e`，manifest SHA-256 `701fae8d66a32afd68ac453bbdc0858236dbc615e7bce79b0a980202b66fd0f1`。 [挂件覆盖与缺口](game-data-sources.md#其余挂件粒子覆盖)

本地后继 `20261203-tesla-quad-particles` 只更新车库、战斗待机、普通击毁、弹药架击毁、撞毁五个特斯拉炮 GLB 及挂件清单。GLB 二进制区逐字节相同，`ambientSprites` 和 `ambientMeshParticles` 各写入源发射器排序位置。挂件目录 1,057 件 / 251,126,321 字节，`attachments/inventory.json` SHA-256 `6cd7442ca38b9e1a29a2eae57c37fb733bf6bf26d4e07c6092c000db25faae4d`。全包 17,636 件 / 15,155,838,452 字节，内容摘要 `sha256:f01ef56318ceee07add929ceaf40188ac3e34eb2b9573658749a813931e08e09`，manifest SHA-256 `c7d555fa90250d38b944f6ea0d240ce78d9fa4c5179b2a946e2b9c292ec3c0f2`。 [原生精灵顶点与排序](game-data-sources.md#特斯拉炮固定精灵方向)

本地后继 `20261203-tesla-mesh-particles` 只更换战斗待机、普通击毁、弹药架击毁及撞毁四个特斯拉炮 GLB 和挂件 inventory。四个 GLB 各增加 20 层，引用四份共享 SCG 网格。挂件目录 1,057 件 / 251,073,589 字节，`attachments/inventory.json` SHA-256 `2179e8292456392c92c1441bcb80c4b6be474bbcf838e0401b609a1e0a949739`。全包 17,636 件 / 15,155,785,720 字节，内容摘要 `sha256:9db2c6ce42cb2ace358775e69337c15bb88dd36eeebb03eec717ac86cec3b3c9`，manifest SHA-256 `7d94eb8a6fe6f99b7cadc26340756cc64f91c6a13a9871a9c3ec5e416c6ca576`。 [网格契约](game-data-sources.md#特斯拉炮网格粒子)

本地后继 `20261203-tesla-joint-particles` 在战斗待机、普通击毁、弹药架击毁及撞毁四个特斯拉炮 GLB 内各将 24 个精灵平面移到原生骨骼，携带局部粒子字段。GLB 二进制区逐字节保留。挂件目录仍为 1,057 件，共 250,926,293 字节，`attachments/inventory.json` SHA-256 `c633464f4d34155c61e517a6199537f17ec8a3d6cab821c7183bfcbdc5d5d96e`。全包 17,636 件 / 15,155,638,424 字节，内容摘要 `sha256:505e1bae7f404a280d56b575e5222605185a07b5d7ae4beeaa194ada4beba6b2`，manifest SHA-256 `a0a423fbb124c956a1eb78dd231536d17fd003ecf9369724f3b48f829fb0ff13`。 [挂点契约](game-data-sources.md#挂件粒子骨骼挂点)

本地后继 `20261203-attachment-native-composite` 只更新特斯拉炮车库、战斗待机和三个击毁敌车状态的 GLB 及挂件 inventory。五个 GLB 只新增融合区间，原始二进制区不变。挂件目录仍有 1,057 件，共 250,924,233 字节，`attachments/inventory.json` SHA-256 `8e57dee788057009bf0493b086e7ae78e21f3561b626645517ee49f4303f2163`。全包 17,636 件 / 15,155,636,364 字节，内容摘要 `sha256:79437509c62d7fb7ec68a4c7648b7b7fd5bdfe2c92e827c896f8915721f977ec`，manifest SHA-256 `f0ee7396796ef5fdb4e28c2232613b437d02a23eee355901afd11c60735d3319`。 [合成契约](game-data-sources.md#挂件粒子合成)

11.22.0 本地挂件软粒子候选 `20261203-attachment-soft-depth` 仍有 56 套、80 个 GLB、9,269 个可预览逐车配对。挂件目录 1,057 件 / 250,922,025 字节，`attachments/inventory.json` SHA-256 `079d0e0a615545d41d0d9244f77d94d654d16e90b153f9d46ffb49d8411d2458`。全包 17,636 件 / 15,155,634,156 字节，内容摘要 `sha256:32ce57e04d89418748c84ac610d23d5cb6f48397d2800600c8136a77f05065f7`，manifest SHA-256 `537e6c65011fab624866ccc60a44b1aea4f5f1e3d25f8eabd8500795c8bb7955`。 [挂件数据契约](game-data-sources.md#挂件软粒子)

> 逐项回答运行期每份数据的**目前来源**、**是否存在可替代来源**、**替代完成度**；
> 另附分发渠道、包内布局、跨领域接线护栏与本地提取工具索引。
>
> 替代完成度刻度：`✅ 已接线`（本机解包即现役来源）· `🟢 数据就绪未接线` ·
> `🟡 有缺口` · `⚪ 阻塞`（需决策）· `➖ 无需替代`。
>
> 姊妹篇：[game-data-sources.md](game-data-sources.md) 讲"每份数据从哪来、能否脱离
> BlitzKit"（逐字段来源映射、spaced 规则、DVPL 契约、资产 origin 发布流程与陷阱——
> Alibaba 为主、COS 为 legacy）；本文讲"谁在用、谁维护、怎么分发"。两份文档共享同一套
> 来源口径，改动其一时须同步另一份。

坦克涂装资产由 `tools/export_tank_camouflage.py --all` 生成。11.22 本地目录含 1,136 项注册、1,699 张投影图案（源 DDS 1,586 张 256²、113 张 512²，无更高精度共享变体）、1,402 张遮罩 PNG、742 份车辆绑定与 **441 个静态 GLB（441/441 预设）**。全量 17,669 个导出文件共 23,966,844,196 字节；运行时包 5,634 件 / 9,763,492,560 字节。打包器校验客户端版本和逐文件 SHA-256，并接入 `camouflage/`。[字段、覆盖范围与发布](tank-camouflage-client-re.md#1122-全量导出)

本地图卡测试集 `11.22.0-camo-card-preview` 增加 62 张 RGB 预览，共 6,901,138 字节。`camouflage/` 现为 5,696 件 / 9,762,432,481 字节（含 `patterns.json` 与 `inventory.json`），原图继续提供给 3D 涂装。[图卡语义](tank-camouflage-client-re.md#图卡预览)

本地 `11.22.0-cosmetic-motion` 将 75 个挂件 GLB 和 441 个传奇涂装 GLB 接入动效。挂件含 27 个动画模型、6 层发射粒子与 41 层固定精灵粒子，9,269 个逐车配对可加载，310 个配对缺少可播放部件。传奇涂装含 127 个带动效的预设，其中 102 个使用骨骼动画，20 个使用材质动效，22 个使用粒子，共导出 3 层发射粒子与 324 层固定精灵粒子。各类可在同一预设共存。动画投影图案另外保留了 280 张源 DDS 的 2,280 张低级别 mipmap PNG，共 13,796,355 字节。全量涂装导出为 20,011 件 / 24,176,361,366 字节，涂装运行时包为 7,976 件 / 9,973,009,754 字节，挂件导出为 1,052 件 / 242,176,396 字节。测试数据集为 17,631 件 / 15,146,888,527 字节，release `20261202-cosmetic-motion-particles`，content digest `sha256:65318e98…`，manifest SHA-256 `45d64a9b…`，通过完整文件校验。 [传奇涂装与挂件播放](game-data-sources.md#全量挂件效果资源) · [图案 mipmap](tank-camouflage-client-re.md#动态投影图案的原始-mipmap)

本地 `11.22.0-native-bind` 重导 1,052 件 / 242,176,396 字节挂件，含 75 个 GLB 和 9,269 个可加载逐车配对。「魂引者」主体和提灯的绑定姿态与 DVAF 首帧均按原始逆绑定验证；所有加权批次（主体 3 个 + 提灯 1 个）均按顶点权重和归一做蒙皮，不再出现部分网格静止。测试数据集为 17,631 件 / 15,146,888,527 字节，release `20261202-native-bind-particles-fix`，content digest `sha256:65318e98…`，manifest SHA-256 `af39e6fc…`，通过完整文件校验。[挂件蒙皮](game-data-sources.md#挂件蒙皮矩阵)

本地 `11.22.0-preview-actions-v2` 的挂件为 1,052 件 / 241,952,774 字节，含 75 个 GLB 和 9,269 个可加载逐车配对。数据集共 17,631 件 / 15,146,664,905 字节，release `20261202-preview-actions-v2`，content digest `sha256:c9c5a799…`，manifest SHA-256 `d2cee2fd…`，已通过完整文件校验。 [挂件预览](game-data-sources.md#挂件动画与车库粒子预览)

本地 `11.22.0-tesla-native-orientation` 包含 80 个挂件 GLB 和 9,269 个可加载逐车配对。`attachments/` 共 1,057 件 / 250,917,857 字节，测试包共 17,636 件 / 15,155,629,988 字节。release `20261202-tesla-native-orientation`，content digest `sha256:72c2ca1008d4919da16db2e0999285f5333001f86cd2ec2e631e0e1e1e8d82e2`，manifest SHA-256 `20e6c0323922b18d6f144742d0097a55c78c4645fe6bf1d74c497762ef8d617b`，通过完整文件校验。特斯拉炮车库含 13 个固定精灵平面，战斗待机及三种击毁敌车状态各含 159 个（105 个随视角衰减），自身被击毁后停止粒子。源距离 LOD 决定哪些平面出现。 [挂件状态与阴影](game-data-sources.md#特斯拉炮状态预览与车体阴影)

本地 `11.22.0-cosmetic-blend` 包含 80 个挂件 GLB、9,269 个可加载逐车配对、255 层固定精灵和 23 层发射粒子。`attachments/` 共 1,057 件 / 250,534,389 字节，测试包共 17,636 件 / 15,155,246,520 字节。release `20261202-cosmetic-blend`，content digest `sha256:dd20b469a8bb5ac39f284daa653ab0838e0c170d8efe458b224e64bb99ffa08a`，manifest SHA-256 `a7c438c2a4486987a39f20e5be34834566fbb5c242b55d2180c5f3976f3e8adc`，完整文件校验通过。[混合与反射契约](game-data-sources.md#挂件混合与涂装反射)

「节日魔法」`set_dreams_ny24` 的 440 个已登记逐车配对现有三个 state GLB（Star/SnowFlake/Tree），每个含挂件主体、两层加色光效网格、7 轨 DVAF 动画（11 s，loopStart 3 s）与 `wotbTextureScroll`/`angleBlend` 材质参数；`attachments/index.json` 为同一挂载点写 `variants`，查看器随机选一个形态并按 GLB 动画/加色 halo 播放。旧静态导出（56 三角形光效网格、无主体）已被替换。[挂件动效](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)

全量效果导出 `release/attachments-11220-effects` 共 1,050 件 / 214,488,726 字节，`effects/` 为 975 件 / 137,543,185 字节。覆盖 56 套挂件、75 个场景、80 个动画、151 个粒子组件、125 个精灵资源与 94 张图集（734 帧）。`index.json` 的 SHA-256 为 `6f51ba190d34bf2ec68d646964bd6e0b20bfbd776bb1fff7f7c90ea0672433bc`，`inventory.json` 为 `595db06c4453553070fa34a6a91a38deb2d7bb17b096fec5e7b9127875851688`，`effects/index.json` 为 `be8cd7c12638cdc983702bcb36bcdac94beb4e14effb2bf714f3ec68045cd9f3`。此批为本地导出；含 state 变体的 75 个 GLB 与 effects 资源已并入本地 `11.22.0` 测试数据集。[挂件效果资产契约](game-data-sources.md#全量挂件效果资源)

11.22 装甲查看器资产包括 `camouflage/` 运行时版 5,634 件 / 9,763,492,560 字节、`attachments/` 1,052 件 / 242,176,396 字节（2026-12-02 节日魔法 state GLB + effects + 粒子层接入：`index.json` `sha256:5f61d2ef…`、`inventory.json` `sha256:60fdc703…`），以及 `garage/` 17 件 / 404,025,275 字节（2026-12-01 IBL 响应重导：5 张独立 `environment.webp` 共 1,820,648 字节，`index.json` `sha256:0c0e988a…`、`inventory.json` `sha256:a741342f…`；已 stamp 的 `11.22.0-full` 仍为 12 件 / 402,104,547 字节，新车库现随线上 `11.22.0_1` 发布，本地测试集已于 2026-12-04 清理）。挂件索引含 56 套和 9,012 个可预览的逐车配对（75 GLB；`set_defender` 恢复，`set_ghost` / `set_rating_power_holo` 的发射粒子/固定精灵由 `ambientParticles`/`ambientSprites` 渲染，mesh/superEmitter/条带层仍保留 567 条诊断；`set_dreams_ny24` 为 state-0/1/2 三变体），GLB 材质 `extras` 携带 `wotbTextureScroll`（UV0 滚动 / 加色光晕参数，见 [game-data-sources.md](game-data-sources.md) §5.6c）。涂装和挂件索引使用客户端库存顺序，补齐简中、英文及俄文名称。查看器展台复用默认车库的方向光与 IBL（几何暂不显示），5 座车库的 GLB、光照、环境全景与预览仍随包提供。另有 `glb/<tank_id>/phase.json` 742 份 / 985,483 字节（涂装脉冲相位；742 辆全部通过，19217 / 20497 以当前导出器重导模型后相位均为恒等行）。本地 `11.22.0` 测试数据集（release `20261202-particle-fix`，15,351 件 / 14,936,311,254 字节，`verify --full` PASS，**不可发布**）及其余 14 个特效调试测试集已于 2026-12-04 清理（线上 standard2 取代）；`11.22.0-full` 候选（release `11.22.0-20261201-viewer10-full`）14,307 件 / 14,770.0 MB、digest `sha256:84d89b57…` 仍保留；`11.22.0-attach` 与已发布的 `11.22.0-20261130-viewer10-camo-all` 保持原样；旧 viewer10 涂装目录 `release/camouflage-viewer10-11220-old` 保留回滚。[名称与顺序](tank-camouflage-client-re.md#库存页名称与顺序) · [车库资源](tank-garage-client-re.md)

## 一、运行期核心数据（11 项）

运行期（Web / 3D 查看器 / 回放 / CLI）真正会读的 11 项。数据层 = 本机解包产物覆盖度与
对照结论；接线层 = 代码与分发链的切换状态。提取 / 维护工具索引见 §六。

| # | 数据 | 目前来源 | 可替代来源 | 替代完成度 | 剩余工作 / 备注 |
|---|---|---|---|---|---|
| 1 | `data/tanks.pb`（整车数值：弹种/火炮/HP/机动/模块） | **本机客户端解包编码（现役）**：`tools/extract_vehicles.py` → `tools/emit_vehicle_pb.py` 编码**同格式 pb**（+补充表 `local_pb_supplement.json` 沿用 2 条 BK 自建名） | 它本身就是；BlitzKit CDN 降为对照校验源（`fetch-blitzkit` 保留） | ✅ 数据/接线 100% | 与 BK 全量对照 = **122 处且全部定性**：119 枪序研发序口径 + 1 处 `10625` explosion_radius（**BK 错值**）+ 2 条名字（客户端两源皆无，补表兜底）。换源后 `armor_model.gun` × `game_data` 矛盾 15→0；`tank/{id}.json` 字节级差异 118 辆 = 18 辆实体（17 辆顶级炮板集/族修正 + 10625）+ 100 辆仅 ±0.0 符号零（IEEE 等值，无行为影响）。**字段口径（2026-10-26 核）**：`field10` = **车体 HP**（总 HP 由 `tank_cache`/`tank_data` 按车体+顶炮塔合成，见 [game-data-sources.md](game-data-sources.md) §2.2）；`field31` = `hull.weight`，**不是战斗重量**（客户端战斗重量为车体+所选模块求和，见 [client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) §2.5） |
| 2 | `data/models.pb`（逐板装甲/spaced/履带厚/模型原点/包围盒/限位） | 同 #1（同批换源，编码器同） | 它本身就是 | ✅ 数据/接线 100% | 按**游戏研发序**选档（BK 为模块 id 升序：105 辆枪序/92 辆末位主炮不同，其中 15 辆板集与 game_data 实质矛盾，换源即修复）；`initial_turret_rotation` 客户端直源逐值一致；43 辆无炮塔 TD 的炮塔 bbox 为**空心占位**（两侧皆空，见 [game-data-sources.md](game-data-sources.md) §2.3）；履带厚度/原点已改**逐底盘 map**（C1 塌缩修复，消费端按顶级底盘语义选取，见 [decoupling-status.md](decoupling-status.md) §2）；**炮管 maskSlice 完整记录**（pb 只有 `planePosition[1]` 标量，装不下 normal/axis/modes/锥台）另出 sidecar `data/gun_mask_slices.json`（478 条，键 `tank_id:turret_local:gun_local`）→ 包 `data/gunMaskSlices.json`（打包器 fail-closed）；该记录是**视觉/特效切片参数、不是装甲边界**——viewer 炮管裁切仍按 BlitzKit 的 `gun_mask` 标量口径，不读 sidecar（见 [index.md](index.md) 2026-10-28） |
| 3 | `data/tank_cache.json` | 本机自产（派生自现役本机 pb；俯仰 ← models.pb；六面装甲摘要 ← game_data 客户端优先） | 同一派生链 | ✅ 随 ①② | 消费方读取字段清单见 §1a |
| 4/5 | `data/game_data/{id}.json`（装甲模型 + 碰撞盒） | **客户端解包**：`XML/item_defs/vehicles/{nation}/{model}.xml.dvpl` + `3d/Tanks/Parameters/{nation}/{model}.yaml.dvpl` | 它本身就是 | ✅ 100/100 | 链内 2 处 pb 依赖：文件定位用 pb 的 `model_name`（field32）；炮塔/炮管碰撞盒**选段**用 models.pb 的 module→node 映射（缺失回退"末位"） |
| 6 | `data/tank_data/{id}.json`（→ 包 `tank/{id}.json`） | **本机 pb（models/tanks）+ game_data**——全链客户端解包 | 它本身就是 | ✅ 数据/接线 100% | 顶层 `shells` **直接引用末档配置弹表的同一份 JSON**（结构性单源化，字段集天然同步）；`configs[]` 节点数/索引走客户端 GLB ✅；`configs[]` **additive** `turret_plates`/`turret_spaced`（逐炮塔）与 `gun_plates`/`gun_spaced`（逐主炮，均 models.pb；`gun_thickness` 已有）；顶层 `armor_model` 仅保留为详情卡顶级摘要，查看器按当前 config 取 plates、缺失 fail-closed 不回退（见 [index.md](index.md) 2026-10-17 装甲条目）；43 辆无炮塔 TD 的 `collision_boxes.turret` = null（两侧都只有空心占位，非缺数据）；plate/track 厚度序列化精度 **0.01mm**（`round_armor_mm`，保留 6.35；旧 0.1mm 会生成 6.3）；`collision_boxes` 是 Parameters YAML 的部件代理盒（hash6 量化框），**不是** `collision.glb` 的网格 AABB——两者不可互换（换框审计首发板 488→457、部件 577→502，见 [game-data-sources.md](game-data-sources.md) §2.4）；**`configs[].weight` 继承 pb field31 = `hull.weight`，不是整车战斗重量**（见 [client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) §2.5）；`configs[].burst_group_count` / `burst_group_interval` = 连发组（PomPom）时序——pb gun field 20（客户端 `<burst count rate>`，interval = 60/rate），**只给弹夹/连发炮的 DPM 用，不参与 is_burst 判定**；非弹夹炮也带字段但计算走 regular |
| 7 | 弹种反解表（全局 shell id → 弹种数据；包 `data/shellKinds.json`） | 本机自产（`ShellKindTable::from_tanks_pb`；CLI `dump-shell-kinds --out data/shell_kinds.json`，输入为现役 pb 且**必须与 pb 同批重导**——打包器 fail-closed） | 客户端 `shells.xml <kind>`（4 值闭集，提取器与编码器均已支持） | ✅ 数据/接线 100%（消费方运行期直读，原内嵌件已退役） | `atgm_heat`→HOLLOW_CHARGE 验证一致；坍缩按 tank_id 升序取首个（确定性） |
| 8 | `data/cache/models/{id}/*.glb` | **客户端解包（现役）**；BlitzKit CDN 退为缺失兜底（`web/assets.rs::ensure_glb_bytes` / `wargaming/model_fetch.rs`，休眠） | 它本身就是 | ✅ 100/100 | 738 辆（glb/ 1476 件）；与 BlitzKit 逐字节一致在 **111 辆上刻意打破**（静态变换烘焙 / StateSwitcher 状态过滤，2026-10-10 起 23 辆、2026-10-17 扩到 111 辆，见 [local-model-export.md](local-model-export.md) §5.1）；11.21.0 另按新客户端重导 3 辆新车与 2 辆碰撞变更（24945/8225） |
| 9 | `data/cache/tank_images/{id}.webp` + `crops.json` | **本机客户端解包**：`tools/export_tank_icons.py`（DVPL 剥壳裸 webp、不重编码；逐车 `iconPath` 声明 11.22 实测 742/742 命中）→ `local_tank_icons/` → 同步进 `cache/tank_images/`（两目录逐字节一致）；BlitzKit 退为缺失兜底（休眠） | 它本身就是 | ✅ 数据/接线 100% | **默认 `@2x` 高清档（2026-11-26，origin release `11.22.0-20261126-r3`）**：512×256 / 256×256 画布（1x 回退 256×128 / 128×128），742 张 11.3 MB（1x 为 4.0 MB）；`@2x` 高频细节约为 1x 双三次上采样的 1.3–1.5 倍，`--use-1x` 可回退旧口径；**展示裁剪**：`--emit-crops` 输出逐车内容框（alpha>0）→ 包 `tank_images/crops.json`（打包器 fail-closed），消费方按逐车 `canvas_w/canvas_h` 缩放（不改图标字节，不得写死 256×128） |
| 10 | `data/cache/maps/`、`data/cache/terrain/` | **客户端解包** `.sc2`/`.scg`、heightmap、colormap；地面再经 `tools/composite_overhead.py` 叠俯视合成（渲染件 `release/overhead-bake/` 须与线上同代，见 [game-data-sources.md](game-data-sources.md) §5.5） | 它本身就是 | ✅ 100/100 | 高度图缓存 `{key}.hm.c2.u16.bin`（terrainLayout 2 布局自描述）；小地图按 space **注册表首条目**选取；11.21.0 随版更新 mountain 高度图/小地图，36 图 scenery 全量复导对齐 |
| 10b | 2D 战术底图 canonical（43 张 1254² WebP → WotbTools `frontend/src/assets/maps/`） | **本仓自产**：包内 `map/<key>/ground.webp`（4096²）→ `tools/export_2d_basemaps.py`（冻结配方：对比 ×1.17 / 饱和 ×0.9748 / USM B，全 43 张同一套） | 不适用（既非客户端资产也非 BK；旧批曾用外部 AI 增强件） | ✅ 43/43（`--verify` 全量重算；与用户验收版逐字节一致） | 合计 **31.49 MiB**（q90 m6）；**Web 与 APK 共用这一份字节**（Android 不再派生，2026-10-16 起）；取向由契约确定、无需翻转；**资产 origin 免发版通道**（包内 `map2d/` + `index.json` **schemaVersion 2**：逐图 sha256 + 几何契约 `worldBounds`/`orientation`，在线校验 + 离线回落包内）见 [game-data-sources.md](game-data-sources.md) §5.6 |
| 10a | `data/cache/maps/{key}/destructibles.json`（可破坏物清单） | **客户端解包** `.sc2` + `XML/destructibles.xml.dvpl` | 它本身就是 | ✅ 100/100 | 消费方与回放切面 `destructible_events` 联表（总集 §5.4）；**55 键**（36 基础 + 19 出生点变体；打包器物化 7 个映射有差异的变体目录（其余变体共享基础目录））；共享类型库 `typeTableSize` 随客户端走（11.21.0 = 941） |
| 11 | `data/data_version.json` | 本机自产（`game_version` 取客户端 `Data/version.txt.dvpl`；`tank_count` / `game_data_files`） | 它本身就是 | ✅ 100/100 | 现值 `release/11.21.0` / 738；时间戳仅 `tank_cache_updated_at` / `game_data_updated_at` |

来源分布（**全量客户端化后**）：**11 项全部客户端解包/本机自产**；BlitzKit 仅保留
"交叉校验对象"角色（`fetch-blitzkit`）与两处缺失兜底（GLB `web/assets.rs:113`、
图标 `web/assets.rs:233`，均休眠）。

**弹种权威口径**：`tanks.pb` field9（客户端 `shells.xml <kind>` 语义枚举的翻译，
0=AP / 1=APCR / 2=HEAT / 3=HE）是弹种判定权威，field7 的 `icon` 词表降为回退——
#3 的 `shells[].shell_type_id`、#6 的 `tank/{id}.json` `type_id` 均透出该 id；
运行期 `PenetrationRequest` additive `shell_type_id`，`resolve_shell_type` 三级优先
（id → icon 词表 → HE）；另 additive `require_primary`（默认 false = BlitzKit 末层语义，
射击复现传 true：无 hull/turret/gun 的链不再给 PEN + 满伤）。

**枪序与弹药列表口径**：顶塔主炮列表按**客户端 XML 文档序 = 游戏研发序**（末位 =
顶级主炮）导出——BK 的 models.pb 为模块 id 升序，不成立。车辆的弹药列表以**共享炮定义**
（`components/guns.xml` 的 `<shots>`，弹道与穿深只在那里）为权威，车辆内联 `<shots>`
是价格/可用性叠加，按共享列表迭代、内联同标签条目合并覆盖。

### 1a. 消费方从 `tank_cache.json` 读的字段

资产包里的 `data/tank_cache.json` 是百科的**列表/概要**数据源。消费方当前读取：

| 字段 | 说明 |
|---|---|
| `name` / `tier` / `nation` / `type` / `hp` / `hp_top` | 行展示与筛选、排序。`hp` = 车体 + 顶炮塔（基础）；`hp_top` 仅 XI：基础 + 升级树 `ATTRIBUTE_NAME_MAX_HEALTH` 节点（顶级配置）。卡片优先 `hp_top`，`tank/{id}.json` 同名字段 |
| `is_premium` / `is_collector` | 车型标记。**两者是 `tanks.pb` field13 的同一枚举**（1=金币 `is_premium`、2=收藏 `is_collector`），故互斥——实测无"同时为真"。WotbTools 据此给卡片上不同颜色边框 |
| `shells` | 弹种表（`penetration`/`damage`/…）。**取顶级炮塔 × 顶级主炮**（枪序与弹药列表口径见 [game-data-sources.md](game-data-sources.md) §2.3），消费方由此派生 `pen_max` |
| `shells[].shell_type_id` | 弹种权威 id：tanks.pb field9 翻译，1=APCR / 2=HEAT / 3=HE；空值仅出现在 AP 系（proto3 零值省略 → 按 0=AP 或 icon 回退，语义一致）。判定弹种（跳弹角/溅射分支）以此为准，icon 串仅作显示 |
| `shells[].caliber` / `normalization` / `ricochet` | **等效厚度判定输入**：弹径（mm）/ 转正角（°）/ 跳弹临界角（°），2079/2079 全量有值。装甲查看器按弹算 `eff = t / cos(angle − 转正)`，两倍口径规则还会放大转正角（`1.4×norm×caliber/(2t)`）——**缺失即按 0° 兜底 = 判定被静默削弱**。包内 `tank/{id}.json` 顶层弹表与 `/api/shells` 同步同字段（[game-data-sources.md](game-data-sources.md) §2.3）；顶层表与 `configs[]` 同一份 JSON，字段集结构上不可能再漂移 |
| `armor` | 六面装甲摘要（**顶级**炮塔档位，见 [game-data-sources.md](game-data-sources.md) §2.3） |
| `view_range` / `turret_traverse_speed` | 视野 / 炮塔转速，**顶级**炮塔 |
| `speed_forward` / `speed_reverse` / `hull_traverse` / `gun_depression` / `gun_elevation` | 机动与俯仰 |

> 派生字段（`pen_max`）由消费方自行聚合，**不在本仓生产**：前端 `tankopediaQuery.js`
> 取 `shells[].penetration` 的最大值。所以弹种取哪一档炮会直接影响列表卡片的穿深与排序。

### 1b. 派生 / 注入 / 支撑数据

不是独立来源，而是由 §一 各项再加工、或注入消费方的产物——**间接依赖最容易漏记**：

| 数据 | 目前来源 | 可替代来源 | 替代完成度 | 剩余工作 / 备注 |
|---|---|---|---|---|
| `data/local_pb_supplement.json`（编码器取数） | 客户端无对应概念/数据、沿用既有 BlitzKit 值的字段（集中登记，不假装它们是客户端数据） | 逐项消除：`dev_name` 客户端无此概念——**保留为提取链匹配键**（`game_extract.rs::resolve_vehicle_file` 按它解析客户端车辆 XML/YAML；删掉会失配/误配）；名字仅剩 **2 条**（1 枪 + 1 履带，两种字符串源都没有） | ✅ 编码器消费（dev_name 738 / 名字 2） | 由 `tools/emit_vehicle_pb.py --emit-supplement` 生成，随游戏版本人工维护 |
| 包 `data/tank_names.json` ＋ WASM 注入表 `tankNamesJson` | 打包器从 tank_cache 抽（现为本机 pb 携带的客户端名） | 客户端名：随包基础快照 ∪ **运行时本地化覆盖层**（两源合并后仅差 2 条） | ✅ 已接线 | 覆盖层为 per-user 运行时缓存（需客户端登录同步过）；2 条残差由补充表兜底（[decoupling-status.md](decoupling-status.md) §2 C2） |
| WASM 注入表 `limitsJson`（炮管俯仰锚定，**基础极限**） | 包 `tank/{id}.json` 的 `pitch_limits` ← 现役 models.pb | `local_pb` 的 `pitch_limits`（零差异） | ✅ 已接线 | 接线随 #2；实体实际携带的 122 俯仰配件由 core 按同 eid 的 Type5 `0B` 配件串叠加（+4°仰/+3°俯），注入表不得预加 |
| WASM 注入表 `shellsJson`（弹种徽标/判定） | 包 `data/shellKinds.json`（消费方运行期直读） | 客户端 `shells.xml <kind>` | ✅ 已接线 | 接线随 #7 |
| `data/tank_id_bridge.json`（738 条 tank_id ↔ 模型名） | 现表由 `tanks.pb` 导出（`--emit-bridge`） | **纯客户端可重建（735/735 一致）**：`tank_id = (list.xml <id> << 8) | 国家基数`（`--emit-bridge --from-client`）；客户端另有 **20 辆** BK 没有的车（教程 bot/超测）可顺带覆盖 | ✅ 能力已验证（`slug` 列无消费者） | 接线时改用客户端源即可自动覆盖新车 |
| `data/armor_states.json`（**6 辆**动态装甲车的状态声明，12 态） | 客户端 item_defs `vehicles/*/<stem>.xml` 的 `<extras><armorsStatesController>`（`tools/extract_armor_states.py` 直出） | 不适用（客户端独有概念，BlitzKit 无对应） | ✅ 已接线（解析器按它门控状态语义；消费方查"弹着时刻激活板集"同源） | 每态 `armors` = 激活的 `<part>.<armor_N>` 集合；初态 = `<default/>` 标记的 state；状态流载体 = **propID 16 `armorsStates`**（`[u8 n][n×4B]`，bit16=激活态；[总集 §2.5](回放与射击逆向总集.md)） |
| 包内 `data/tanks.pb` / `data/models.pb` | **本机客户端解包编码**：`extract_vehicles` + `emit_vehicle_pb`（+补充表） | 可选：从包内移除（改由消费方自行派生） | ✅ 已接线 | 移除会改变包结构——消费方若直读 pb 需同步 |
| 运行期 web 端点（`/api/tanks` 花名册、`/api/tank_filter`、`tank_detail.is_collector`、`/api/shells`、`models_status`） | 运行期**直读 pb**（花名册 / 名 / tier / nation / type / collector / 弹种 / models.pb id 表） | 改读 tank_cache / 本地数据 | 🟢 代码改动小 | 仅本机 web GUI 用（前端已冻结，不进分发） |
| 坦克悬挂数据（包 `suspension/<id>.json`） | 客户端逐车 yaml `suspension:` 块（`tools/export_tank_suspension.py`；11.22 起兼容 `physicalWheels` 新载体） | 不适用 | ✅ 已接线（前端求解器消费：逐轮贴地 + 履带形变 + 自转/花纹滚动） | **732 文件 / 2.2 MB**（742 辆中 10 辆无悬挂块/禁用 → 不产文件）；字段 = 逐轮 `{flag,a,b}` + 履带静止折线 + 弯曲/铺放系数 + `chassis.textureScale`；逐轮半径/挂点由前端从模型 GLB 现算；`physicalWheels` 映射 `flag=movable / a=up / b=down`（outside/trackIndex/trackOffset 非零 fail-closed）；剩余未定项（T4）见 [tank-suspension-client-re.md](tank-suspension-client-re.md) |
| 履带印数据（包 `tread/`） | 客户端逐车 yaml `treadParameters` + 13 张 `*tread*.dds` 贴图（`tools/export_tank_tread.py`） | 不适用 | ✅ 已接线（WotbTools `scene/treadMarks.js` 几何贴花） | **743 json（318 authored + 425 国别主贴图回落）** + 13 贴图 + `textures.json` alpha 归一化表 / 156 KB + 983 KB |
| `data/research/`（研发/配置数据面；包内 `research/**` **29 件 ≈2.8 MB**，图标 103 张留 WotbTools） | **本机客户端解包**：`tools/export_research_loadout.py`（`meta.json` 记 `11.22.0.1379_7407169 release/11.22.0` + 逐文件 sha256） | 不适用（客户端独有；BlitzKit 只作公式/展示参照，不作数据源） | ✅ 数据 100%：**742 辆 / 9 国别模块（11.22 全量重导**；预览增量留在 `data/research_t11_preview/`，不并入现役包；含 `hasTurret`（客户端 `<hull><fakeTurrets>` 标记）、gun `rotationSpeed`、gun/chassis `dispersionFactors`、chassis `hysteresisHealth`/`healthRegenPerSec`/`hullPosition`/`maxLoad`（kg）、车辆级 chassis/hull 碰撞盒 + 逐炮塔盒 + `turretOrigin`/`initialTurretRotation`；技能效果取 `XML/item_defs/tankmen/avatar.xml`，弹种图标取 `Gfx/Shared/tank-supply/ammunition`；物品名缺基础 Strings 时用运行时本地化覆盖层（zh-Hans）+ 5 条 en 补充名）、24 设备 + 9 预设、64 消耗品（common 13）/ 85 补给（common 34）、20 项乘员技能（客户端 avatar.xml 的 per-level 效果 + class 归属）、9 张弹种图标、20 张技能图标、params `format` 70 键、en + zh-Hans 46 条文案、5 张模块图集（客户端 11.22 引擎 `localId`/`stem` 重命名与内联 `<clip>` 已随全量重导进包） | **全部非图标数据随资产包 `research/**` 发布**（全局目录/物品/技能/params/strings/camouflage/meta + 逐车 `modules/{nation}.json`；WotbTools assetProvider 加载；新坦克/物品数值只需更新资产包，不需前端发版）；全局图标集留在 WotbTools `common/research/icons/`；不改 WASM pin。科技树坐标 + 整车研发边随 `--with-research-graph` 落盘为 `tech_tree/{nation}.json`（9 文件：304 节点、0 pending、310 条整车边；列≠tier，tier 读 list.xml；随资产包 `research/tech_tree/**` 发布，WotbTools `agent-techtree` 消费）；ru 文案回退 en。口径与消费契约见 [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) |
| 坦克悬挂数据（包 `suspension/<id>.json`） | 客户端逐车 yaml `suspension:` 块（`tools/export_tank_suspension.py`） | 不适用 | ✅ 已接线（前端求解器消费：逐轮贴地 + 履带形变 + 自转/花纹滚动） | 728 文件 / 2271 KB；字段 = 逐轮 `{flag,a,b}` + 履带静止折线 + 弯曲/铺放系数 + `chassis.textureScale`；逐轮半径/挂点由前端从模型 GLB 现算；剩余未定项（T4）见 [tank-suspension-client-re.md](tank-suspension-client-re.md) |
| 履带印数据（包 `tread/`） | 客户端逐车 yaml `treadParameters` + 13 张 `*tread*.dds` 贴图（`tools/export_tank_tread.py`） | 不适用 | ✅ 已接线（WotbTools `scene/treadMarks.js` 几何贴花） | 738 json（314 authored + 424 国别主贴图回落）+ 13 贴图 + `textures.json` alpha 归一化表 / 156 KB + 983 KB |
| `data/research/`（研发/配置数据面，132 文件 ≈3.80 MB） | **本机客户端解包**：`tools/export_research_loadout.py`（`meta.json` 记 `11.21.0.1235_7376187 release/11.21.0` + 逐文件 sha256） | 不适用（客户端独有；BlitzKit 只作公式/展示参照，不作数据源） | ✅ 数据 100%：738 辆 / 9 国别模块（纯 11.21；预览增量留在 `data/research_t11_preview/`，不并入现役包；含 `hasTurret`（客户端 `<hull><fakeTurrets>` 标记）、gun `rotationSpeed`、gun/chassis `dispersionFactors`、chassis `hysteresisHealth`/`healthRegenPerSec`/`hullPosition`/`maxLoad`（kg）、车辆级 chassis/hull 碰撞盒 + 逐炮塔盒 + `turretOrigin`/`initialTurretRotation`；技能效果取 `XML/item_defs/tankmen/avatar.xml`，弹种图标取 `Gfx/Shared/tank-supply/ammunition`；物品名缺基础 Strings 时用运行时本地化覆盖层（zh-Hans）+ 5 条 en 补充名）、24 设备 + 9 预设、64 消耗品（common 13）/ 85 补给（common 34）、20 项乘员技能（客户端 avatar.xml 的 per-level 效果 + class 归属）、9 张弹种图标、20 张技能图标、params `format` 70 键、en + zh-Hans 46 条文案、5 张模块图集 | **全部非图标数据随资产包 `research/**` 发布**（全局目录/物品/技能/params/strings/camouflage/meta + 逐车 `modules/{nation}.json`；WotbTools assetProvider 加载；新坦克/物品数值只需更新资产包，不需前端发版）；全局图标集留在 WotbTools `common/research/icons/`；不改 WASM pin。科技树坐标 + 整车研发边随 `--with-research-graph` 落盘为 `tech_tree/{nation}.json`（9 文件：304 节点、0 pending、310 条整车边；列≠tier，tier 读 list.xml；随资产包 `research/tech_tree/**` 发布，WotbTools `agent-techtree` 消费）；ru 文案回退 en。口径与消费契约见 [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) |
| `data/tank_mechanics.json`（包内 `data/tankMechanics.json`；`tank/{id}.json` 顶层 `mechanics`） | 客户端逐车 `3d/Tanks/Parameters/<nation>/<stem>.yaml` 的 `mechanics:` 清单 + `TankMechanics/*` 官方文案（`Data/Strings/{en,zh-Hans,ru}` ∪ 运行时本地化覆盖层 `https://stufficons.wgcdn.co/localizations/<lang>.yaml`）（`tools/export_tank_mechanics.py`） | 不适用（客户端独有概念；机制枚举/参数只在客户端数据） | ✅ 已接线并发布（WotbTools 坦克百科详情头卡机制标签，点击弹窗显示原文 + 装甲查看器 TrayShell 距离伤害；release `11.22.0-20261126-mechanics1`） | **187 辆 / 15 种机制**（全部官方标题+说明，三语）；TrayShell **6 辆**（波兰 TD 5 + KV-4 KTTS 28417）= APCR 4 段 `50/120/200/720` × `1.4/1.2/1.0/0.8`；`sector.distance` = 段上界、最后一段 720 为最大射程；Rust 只挂顶层、无机制省略；数据契约见 [game-data-sources.md](game-data-sources.md) §2.10 |
| 数据版本差异计划 / pack 复用 | `tools/plan_data_version.py` v2（全量源清单：目录 sha256、ZIP CRC32+size；plane 分类；tank_id/map space 解析；`wholeTable`/pins；`--strict` fail-closed）+ `tools/apply_data_version.py`（`pack_incremental` 硬链接克隆/同哈希复用/断链覆盖/孤儿删除；`data_version_handlers` 注册表：research、vehicle-assets 逐车 GLB/悬挂/履带/图标、core 整表重算只覆盖变化字节、maps 按 space 重导 + 2D/变体整表） | `change_plan.json` / `<out>.apply.json`；`data_version.json` 追加 `base_game_version`/`new_game_version`/`source_plan_sha256`/`changed_planes`/`coverage`/`scope`/`inputs` | ✅ 差异驱动；车辆资产逐项、core 整表但只覆盖变化字节、地图 2D/变体整表（用户选定） |
| 解包底座（DVPL/DAVA 容器、DLC `packs/` 覆盖层） | 本机自产代码（Rust `dvpl.rs` + Python `tools/wotbtools/`，fail-closed 两端对齐） | 不适用 | ✅ 100/100 | 本地链硬前提：需本机装客户端（`Data/` + `packs/`），游戏版本更新后整链重跑 |
| 11.22 tier XI 预览包（`release/asset_pack_t11r3_r2/`，**独立预览 release**） | 公开 CDN 超测 ZIP `WotBlitz_11.4.0.138_t11r3.zip`（`11.22_supertest_tier11_6`）的 9 辆 XI 车 + 现役 11.21 包（前代源 `..._130_t11p2.zip` / `..._119_t11b.zip` 保留记录） | 不适用 | ✅ 已上线（当前 `t11r3-20261125-ui3`，dataset **`11.4.0.138-r5`**（超测规范 id；`11.4.0.130`/`11.4.0.138` 为指向同一 release 的退役别名），显式通道；2026-11-25 补 WotbTools 实际消费的 34 条 `ui/**`——预览 ZIP 实测与 11.21 字节 34/34 一致、对象 added 0/reused 34；r2 相对 r1 仅 2 个文件——逐弹 `penetration_top`/`damage_top`（点满强化树口径）；r1 为首发全量重建） | **747 辆（738+9）**：既有 5 辆（BZ-79 15153 / Object 432U 27905 / KR-1 28161 / Black Rock 30241 / XM69 Hacker 30497）+ t11r3 新实装 4 辆（`J77_Ho_Ri_4` 10593、`F135_AS_XX_40_t` 23361、`G187_Taschenratte` 30737、`G189_Hirschkafer` 30993）；manifest **6244 件 / 4535.2 MB**（r7-ballistics + 34 ui 现值）；科技树 **312 节点 / 0 pending / 318 边**；弹种表 **2111**（+12）；consumables/provisions **67/91**（common 16/40）；4 个新机制 `vehicleAbilities` = `unguidedRocket` / `externalAmmoModule` / `auxilliaryWeapons` / `shellOverheat`；7 辆既有车 XML 的 `<unlocks>` 研发边重算（属性零变化 → 738 份基线 tank JSON 逐字节不变）；来源与口径见 [game-data-sources.md](game-data-sources.md) §2.7 |
| 11.22.0 正式版（发布基线 `11.22.0-20261126-mechanics1`，保留回滚） | 本机客户端 `11.22.0.1379_7407169 release/11.22.0` 的 `Data/` 根（**不叠 11.21 SmartDLC packs**——11.22 基础包原生含 Relic D3；Steam buildid 26588673 与本机一致，conf 11.22.0 就绪） | 不适用 | ✅ 已上线（**742 辆 / 7843 件 / 4.53 GB**，`content_digest sha256:7edf65be…`、`manifest_sha256 4976f44f…`；相对 `11.21.0_1-20261125-ui1` manifest 差 **538 路径 / 506 唯一新对象（1049.7 MB）**；36 图整表重导 + 36 张俯视重烘、research 全量重导、ui 1665；v0.4.x WASM/解析契约不变；**r2 相对 r1 仅 34 个 `map/<base>/destructibles.json`**——修正 base key 未随类型库重导落盘；**r3 补 2x 坦克图（743 件）；mechanics1 相对 r3 = +`data/tankMechanics.json` + 187 份 `tank/*.json` 的 `mechanics` 字段（1 added / 187 modified）**；r1/r2/r3 均保留回滚） | **742 辆** = 739 基线 + `Cz30_TBT`(23681) / `GB144_Cutter`(26193) / `A201_Jezevec`(31009)；Relic D3 25201 由 DLC 进正式基线；`data/tank_id_bridge.json` 738→742；提取链修复 `is_collector` tag 口径（0 价覆盖不降级）与 `suspension.physicalWheels`（7 辆）；plan 新增 `client-materials`/`client-locale`/`client-replays`/`research-crew`/`maps-types`/`tank-icons-skin` 等语义面；11.22 地图面：26 space 仅移除 `env_spaceship`、3 图 `.lka` 更新、`destructibles.xml` 83 条原型变化、1,036 个碰撞边界实例改名 `CollisionVolume`/类型 7→10；来源/发布链见 [game-data-sources.md](game-data-sources.md) §5.2 与 [index.md](index.md) 2026-11-27 条目 |
| 11.21.0_1 SmartDLC 槽位包（origin `datasets/11.21.0_1` → `11.21.0_1-20261114-r1`，**已上线**） | 客户端 SmartDLC `s11.21.0_1.yaml`（2026-11-10 发布：dc `7405732/3/4`）的解包层 `%LOCALAPPDATA%/wotblitz/packs/`（474 件，登录同步后固化快照；dvpm 实际含完整车辆数据 XML，见 [game-data-sources.md](game-data-sources.md) §2.2 packs 段） | 不适用 | ✅ 已上线（r1 占位克隆 → **r1 充实**：11.21.0 基线 + **Relic D3（25201，9 级 AT-SPG 收藏车，107mm 弹鼓泵动炮）** = **739 辆 / 5972 件**，`content_digest sha256:4944aea4…`；apply 变化面 = added 7（25201 全套逐车件）+ changed 10（pb/cache 整表重写件、shellKinds 新全局弹种 136058/136314/136570、crops、It115 模型重导、research 2）+ removed 0，738 基线逐字节复用） | It115_Rinoceronte(17793) 基础模型随 DLC 皮肤更新重导（suspension/tread 不变保留）；26 图场景替换**显式延期**（maps-deferred：场景引用本 DLC 新增的 `00_shared_content` 布局，定性待 11.21.1 全链重导，包内地图保持 11.21.0 烘焙）；车辆数值与 BlitzKit 主站 pb 逐字段交叉一致（仅炮塔 bbox z 属已知部件盒类别）；r1（`11.21.0_1-20261111-r1`，占位克隆）保留回滚；见 [index.md](index.md) 2026-11-14 条目 |
| 炮声资产（包 `sound/wpn/`，2026-11-14 新增） | 客户端 WwiseSound：`SoundbanksInfo.json.dvpl` 事件表 + `weapon{,_basic}.pck.dvpl`（AKPK）流式 `.wem`（Wwise Vorbis）→ `vgmstream-cli` → OGG；事件闭集 `play_wpn_{small,mid,main,large,huge,huge_extra,auto}_3p`（7 类 × Close/Mid/Far，500 m 衰减） | 不适用（客户端独有音频资产） | ✅ 已发布（2026-11-19 随三现役 release 原地补发：77 件 = 75 OGG ≈3.8 MB + `index.json` + `gun_class.json` 进 manifest，对象硬链接共享；`export_gun_sounds.py` / `export_gun_class.py`：736 车 / 1553 炮） | 数据链见 [game-data-sources.md](game-data-sources.md) §2.8；WotbTools `scene/playback/gunfireAudio.ts` 消费（触发 = 回放 shots 的 `t_fire`）；客户端 Close/Mid/Far 切换阈值未取证（固定 close 层 + WebAudio 距离增益）；音频为 Wargaming 资产，公开发布口径已由产品侧裁定（2026-11-19） |

XI 封面 release `t11r3-20261113-r6` 以 `t11r3-20261113-r4-mechanics` 为基线。八张 WebP 直接由已发布的外观模型渲染，747 辆共用的裁剪索引从最终图片生成。XM69 延用客户端正式图。见[覆盖清单](../data/tank_image_overrides/manifest.json)。

引擎产物（WASM Release，`wotb-replay-wasm-*.zip`）构建自 `crates/replay-core|wasm`，**不含
任何 pb**；上表三张注入表（车型名 / 俯仰锚定 / 弹种表）是消费方的间接数据面——它们的
输出（`tank_name`、`gun_pitch` 解码、`shell_kind`/`shell`）都随注入数据来源变化。
俯仰解码的有效极限 = `limitsJson` 基础值 + 同 eid 的 **122 改进型垂直稳定器**加成
（`data/research/devices.json`：+4°仰/+3°俯；回放证据 = Type5 `0B` 配件串）。
`shooter_equipment` / `target_equipment` 的 `improved_pitch_limits` 是同一事实的消费方
提示字段（仅 true 时序列化），不改变 `tank/{id}.json` 的数据面。

### 1c. 非数据类外部依赖

| 依赖 | 用途 | 可替代性 |
|---|---|---|
| WG API（`api.wotblitz.{asia,eu,com}`，`wargaming/api_client.rs`） | 玩家战绩 | ➖ 服务器数据，**无本地替代也不需要**；不落盘、不进分发 |
| 本机客户端安装（Steam `Data/` + `packs/`） | 所有本地解包链的输入前提 | ➖ 必须（`--game-data` / `--game-dir` 可覆盖路径） |
| BlitzKit 作为交叉校验对象 | 定期用本地提取结果与其 pb 做 diff，漂移即告警 | ➖ 保留该角色 |

## 二、分发渠道

共 **四条**，彼此独立：Alibaba 资产 origin（Web 与新 Android 的数据面主力）、COS
（旧 APK 与临时回滚，**legacy**）、GitHub Release（WASM 引擎）与 `/diffs`
（版本变更派生数据，见 §2.3）。

### 2.1 Alibaba asset origin（数据面主力）

生产目录由[公开版本目录](https://assets.wotbtools.com/versions.json)提供。下表记录 2026-12-08 的正式包及当前补件覆盖。导出、校验、发布和回滚见[统一手册](asset-publishing.md)。

| Dataset | Release | 车辆 / 文件 | 断带资产和伤情图标 |
| --- | --- | ---: | --- |
| `11.22.0`（默认） | `11.22.0-20261208-map-all-fx1` | 742 / 18458 | 2026-12-07 native-flow 基座；叠加 36 个全量场景 GLB（917,290,816 B，24 精灵 / 1,466 粒子 / 8 网格粒子，delta 36）；digest `sha256:a7587490…`；full verify PASS、公网逐件回读 PASS |
| `11.22.0_1` | `11.22.0_1-20261208-map-all-fx1` | 742 / 18466 | SmartDLC 7418925/7420271；native-flow 涂装 r3 + `gun-effects/` + 同批 36 个场景 GLB（delta 36）；digest `sha256:a40f7c9b…`；full verify PASS |
| `11.22.0_2` | `11.22.0_2-20261208-map-all-fx1` | 742 / 18465 | SmartDLC 7425021/7425023；native-flow 涂装 r3 + `gun-effects/` + 同批 36 个场景 GLB（delta 36）；digest `sha256:80851fbd…`；full verify PASS |
| `11.21.0_1` | `11.21.0_1-20261204-standard2` | 739 / 18395 | 同版重导 739 辆，七组界面资产逐件一致；涂装/挂件目录名同批回填（standard2，delta 4 件） |
| `11.21.0` | `11.21.0-20261204-standard1` | 738 / 8571 | Steam 原版输入验证 737 辆断带和七组 UI，两张大厅图标替换为同版字节。17793 缺原版 SC2；无涂装域 |
| `11.4.0.138-r5`（超测） | `t11r3-20261125-ui3` | 747 / 6244 | 混合基线，34 张界面资源。继续显式选择 |

两个 SmartDLC 槽位由冻结客户端快照 + `dc_*.dvpm` 覆盖层构建，公网逐件回读分别 PASS
（`_1` 224 变更件、`_2` 1 变更件），compare 端点两邻边 HTTP 200，默认入口保持 `11.22.0`。
`standard2` 的名字回填只重写 `camouflage/`、`attachments/` 的 `index.json`/`inventory.json`（各 4 件），
媒体与模型字节零变化；11.22.0→11.22.0_1 比对的 identity 幻影由 61 条降为 0。
`shot-effects1` 以 `standard2` 为基座 `cp -al` 克隆，先叠加 `gun-effects/` 20 件
（`index.json` + 19 个 GLB，49,438,509 字节），`delta.json` 为 20 added；随后
`map-shot-effects1` 在同一 release 上叠加 24 个 `map/*/scenery.glb`（708,799,260 字节，
替换旧场景 611,689,608 字节），`delta.json` 为 24 modified。最终 release 共 18,500 件 /
15,705,414,943 字节，manifest SHA-256
`8b6620baf422a04571c6cd5b1be97bdcb44d7876cdb51ca059c4ec9366987bac`，内容摘要
`sha256:0415cc40c0ac8c9f8de33d2a735a8a808f46da4346a026bf8665be62a02e57d3`；full verify PASS，
公网 24/24 场景 GLB 与 20/20 射击文件逐件 SHA-256 与本地一致。
地图与射击增量均已进入正式 release；候选包另有 4 个涂装/挂件索引和 2 个 19217/20497 模型
属于旧基座差异，线上保留 standard2 的较新版本，未覆盖。
2026-12-08 全地图场景按 `tools/export_map_ambient_sprites.py` 重导：36 个空间（55 个注册
地图 id / 36 个资产 key）替换 36 个 `map/<key>/scenery.glb`，合计 917,290,816 字节
（逐件 SHA-256 见发布清单）。新增 Fort（164 条）、Erlenberg（2 条）以及缩放实体上的
场景效果；全量共 24 条固定精灵、1,466 条速率粒子、8 条网格粒子，仅 karieri、moon、
iceworld、savanna_old 四个无源启动效果的场景保持为零。已发布为
`11.22.0-20261208-map-all-fx1` / `11.22.0_1-20261208-map-all-fx1` /
`11.22.0_2-20261208-map-all-fx1`（三包各 delta 36，full verify PASS；默认包
digest `sha256:a7587490…`，线上 `versions.json` 已切换，公网 fort 场景
`sha256:dd88e700…` 与本地一致，`deploy/assets/verify.sh` PASS）；三包 36 个新场景
已通过对象库 adopt 去重。契约与已知近似见
[game-data-sources.md](game-data-sources.md) §5.6c。
origin 的 Caddy 站点自 2026-12-04 起对 `.json` 启用 `zstd gzip`（栈配置
`/etc/komodo/stacks/wotbtools-asset-origin/deploy/assets/Caddyfile`）：装甲查看器首开的
涂装+挂件目录索引由 25.8MB 原始降至 ~1.5MB 压缩传输；二进制（`.webp`/`.glb`/`.apk`）不压缩，
Range/ETag/CORS 契约经 `verify-origin.sh` 复核 PASS。
旧超测路径 `/v/11.4.0.130/` 和 `/v/11.4.0.138/` 仍指向规范的超测 ID。默认 release 变更通过 dataset 管理。`map/` 的公开注册表含 36 张基础图与 7 个独立映射变体，`map2d/` 共 43 张底图及索引。详细格式见[地图数据规范](game-data-sources.md#56-2d-战术底图wotbtools-前端资产的派生链)。

11.21.0 的伤情源按 Steam depot `444202 / 7369903689024228557` 核验。缺失的 Rinoceronte `It115_Rinoceronte.sc2.dvpl` 应为 9,736 字节、SHA-1 `57ecd53c56640edf2d61d710b1e5f62e550b4a16`。已补的 737 个模型与线上对象逐件比对 SHA-256，确认同字节后在主机复用。线上完整核验及 739 项变更逐文件回读通过。

本地 Normandy 效果候选 `11.22.0-20261130-normandy-particles-local`（7,843 件 / 4,545,908,784
字节，content digest `sha256:c0704e8c…`，manifest 随包重算）相对 `map-dynamics` 仅换
`map/neptune/scenery.glb` 与 `map/neptune_02/scenery.glb`（52,794,108 B，
`sha256:ac3f6228…`；基线 43,350,072 B / `sha256:43325372…`），其余全部硬链接，
`verify --full` PASS，**尚未发布**；新增内容是 10 条固定火焰（`ambientSprites`）与 28 条
常驻粒子（`ambientParticles`：point 17 / disc 9 / ring 2，含 smoke1、烟囱烟、掩体长寿命
smoke/fire/glow、燃烧坦克 fire/smoke/sparks），契约见
[game-data-sources.md](game-data-sources.md) §5.6c）：

| 包内路径 | 文件数 | 来自（见第一节编号） |
|---|---|---|
| `glb/{tank_id}/{model,collision}.glb` | 1476 | #8（738 辆 × 2） |
| `glb/{tank_id}/track_damage.glb` | 按正式数据版本核对 | 同版 SC2 左右断带节点。候选包门禁逐车校验，旧版本的原始素材缺口见上表 |
| `tank/{tank_id}.json` | 738 | #6（由 `tank_data/` 改名） |
| `tank_images/{id}.webp` + `crops.json` | 739 | #9（展示裁剪数据面） |
| `game_data/{id}.json` | 738 | #4 / #5 |
| `map/{key}/…` | 776 | #10：36 基础图 + 7 个变体目录（共享资产硬链接）；每目录 `scenery.glb`/`ground.webp`/`ground.layers.json`/`terrain.{json,u16.bin}`/`mini.webp`/`lighting.json`/`ibl.webp`/`destructibles.json` + 分层 `ground/{cm,lm,tile0,tile1,mask0,mask1[,hmap0,hmap1]}.webp`（`mini.webp` **当前无运行时消费方**，见 §5.7）；**2026-11-17 起另有 `decals.json` + `decal_*.webp`（投影贴花，当前仅 plant：490 条 + 2048² 图集；其余图无此文件，消费端缺文件即无贴花层）；第二批同日增 `grass.json` + `grass.bin` + `grass.glb`（草系统，28 基础图 × 60k 实例（12 字节/实例，含逐实例植被色）；含 7 个物化变体目录共 35 份），33 图主 GLB 内增 `MapBorder` 网格 + `extras.mapBorder`；**本轮实测 manifest = 7810 文件 / 4505.2MB（含 `ui/**` 1661 件），`map/` 776 件** |
| `data/` | 7 | #1 `tanks.pb`、#2 `models.pb`、#3 `tank_cache.json`、#11 `data_version.json`、打包器派生 `tank_names.json`、#7 `shellKinds.json`、`gunMaskSlices.json` |
| `map/{key}/lighting.json` | 43 | #10 配套：`tools/export_map_lighting.py` 逐图太阳/环境色/雾/IBL（36 + 7 变体）；**2026-11-17 起 6 图另有 `dynamicLights[]`（LightComponent 动态光源 142 个：iceworld 71 / faust 61 / plant 3 / forgecity 3 / rift 3 / neptune 1；原始字段直传，`type` 枚举语义未定版）** |
| `map/{key}/ibl.webp` | 43 | #10 配套：`tools/export_map_ibl.py` 逐图环境反射（等距柱状，~28KB/图；36 + 7 变体） |
| `suspension/{id}.json` | 728 | §1b 悬挂数据 |
| `tread/{id}.json` + `tread/textures/*.webp` + `tread/textures.json` | 752 | §1b 履带印数据（738 + 13 + 1） |
| `map2d/<code>.webp` + `map2d/index.json` | 44 | §10b：`tools/export_2d_basemaps.py` 写（43 图 + index；**非打包器产物**，重打包后须重跑；资产 origin 免发版通道） |
| `cover/<code>.webp` + `cover/index.json` | 44 | §10b：`tools/export_2d_basemaps.py` 写 512² picker 封面（43 图 + index；**非打包器产物**） |
| `research/**` | 29 | 配置器数据（`meta.json` + 9 国别 `modules/*.json` + 全局目录/物品/技能/params/strings/涂装，20 件）+ `tech_tree/**` 9 件；由 `scripts/export_asset_pack.py` 从 `data/research/` 复制，图标仍留 WotbTools `common/research/icons/` |
| `ui/**` | 1685（11.21；11.22.0 为 1689） | 客户端 UI 单图元素（`flags` 284 / `medals` 360 / `crew-skills` 40 / `ribbons` 4 / `tournament` 106 / `lobby-icons` 867（11.22.0 为 871）/ `battle-damage` 24），由 `tools/export_ui_elements.py` 从 `Data/Gfx`（DLC 覆盖层优先）剥壳，打包器缺目录/空组 fail-closed；2026-11-25 起两个 11.21 release 全量随包，超测 release 只含 WotbTools 消费的 34 条（预览 ZIP 实测字节一致）；2026-12-04 起 `battle-damage`（伤情图标 24 件）随三现役 dataset 增量发布（`11.22.0-20261204-ui1` / `11.21.0-20261204-ui2` / `11.21.0_1-20261204-ui2`），详见 [game-data-sources.md](game-data-sources.md) §2.9 |
| `index.json` | 1 | 打包器生成（地图 id → `key`（资产目录）/`display`/`variantKey`（注册表原 key）/`variant`（场景变体标签，来自 GLB `scene.extras.variantByMapId`））。同 space 变体共用一份资产，预览端按 id 切变体、按标签取该变体的基地点位 |
| `manifest.json` | — | 打包器生成（全量 sha256；本身不登记自己） |

研究模块的末个内联数值优先于共享组件，包括固定炮塔的 0 kg。XI 顶级弹槽旁路支持按车型读取 `slots` 和历史直接数组。

**`scenery.glb` 的语义 extras（2026-10-18）**：材质 `extras.sky` 由客户端 `Skyobject`
材质模板/着色器判定（消费端不再按节点名猜天穹；旧包无标记才名字 fallback）；
所有 `alphaMode=BLEND` 材质写 `extras.alphaBlend`（消费端据此不再把真混合改写成
不透明+裁切）；场景级 `asset.extras` 在变体组数与注册表条目数不一致时可写
`variantMappingIncomplete: true`，消费端对带 `mdVariant` 的节点 fail-closed
（隐藏全部变体节点，不再全量渲染幻影布景）。`terrain.json` 的完整字段/居中
`worldBounds` 契约见 [game-data-sources.md](game-data-sources.md)「地形高度图布局」。

11.22.0 资产版本 `11.22.0-20261129-map-ultra` 在 `scenery.glb` 内新增折射数据（23 个基础场景、28 个材质）
和 `extras.skyFlow`（27 个基础场景、27 个材质）。相对 `11.22.0-20261126-mechanics1`
共更新 41 个 GLB 路径（34 个基础场景、7 个变体），包仍为 7843 件、4526.9 MB，
内容摘要 `sha256:e8b3ad01e79d8c1f3e4a4c1c08b9cce4f5c0a13ef4e7f74280e2752c5deb56a3`。
字段、来源与消费条件见 [11.22.0 极致水面与天空动画](game-data-sources.md#11220-极致水面与天空动画)。

后继版本 `11.22.0-20261129-map-dynamics` 给 3 个基础场景的 4 个材质加入 `extras.surfaceFlow`，
并补齐 `tex0ShiftPerSecond` 和 `texture0Shift` 的导出条件。相对 `map-ultra` 更新
12 个 GLB 路径（8 个基础场景、4 个变体）。包为 7843 件 / 4527.0 MB，内容摘要
`sha256:f2a4509aa248df248e3fbd61c51b60f46484c6487e5ede58e2d31e6e55686016`。

打包器：[scripts/export_asset_pack.py](../scripts/export_asset_pack.py)。注意它不是纯拷贝，
中间有改名与派生：`tank_data/` → `tank/`；`tank_cache.json` 额外派生 `tank_names.json`；
地图地形多一个 `terrain.json` sidecar（把 `X-Terrain-Meta` 头物化，含 `terrainLayout: 2`
布局标记与 `terrainBinSha256` 配对锚点——高度图列口径与提取链见
[game-data-sources.md](game-data-sources.md) "地形高度图布局与提取链"）；
`data/shellKinds.json` 由 `data/shell_kinds.json` 物化（缺源 fail-closed）；`tank_images/crops.json`
由 `data/cache/tank_icon_crops.json` 物化（缺源或数量与图标失配即拒绝打包）。

**发布链（固定次序）**：
`export_asset_pack.py`（重打包）→ **俯视合成**（`composite_overhead.py --all --write`，
渲染件须与线上同代、先归档——[game-data-sources.md](game-data-sources.md) §5.5）→
**2D 底图导出**（`tools/export_2d_basemaps.py`，写 canonical staging 与包内 `map2d/`——
打包器会 `rmtree` 重建整个包，这一步必须在重打包之后，见 [game-data-sources.md](game-data-sources.md) §5.6）→
**变体目录物化**（`tools/materialize_destructible_variants.py --pack release/asset_pack
--map-index map_index.json`：只给 `destructibles.json` 映射确有差异的变体建独立目录，
共享资产硬链接，并改写 index 的 map_id→key）→
**`export_asset_pack.py --refresh-manifest`**（按包内现有内容重算全部条目——合成器在打包
之后改写 `ground.webp`、变体工具新增目录，不重算则 manifest 与包内件不一致）。

**发布（Alibaba origin）**：把变更文件 `scp` 到主机临时目录 → `cp -al <current-release>
<new-release>` → 用 `cp --remove-destination` 覆盖变更文件（**必须断链**，否则会改写
上一 release 的共享 inode）→ 需要新变体目录时 `cp -al <base-dir> <variant-dir>` 再覆盖
`destructibles.json` → 主机上重算 manifest（排除 `manifest.json` / `delta.json`）并
逐文件复核 0 mismatch → `ln -s` + `mv -T` 原子切 `current` → `deploy/assets/verify.sh`
（WotbTools 仓）与逐对象回拉校验。旧 release 保留回滚，`delta.json` 记录相对 base 的变更。

要点：

- **manifest 的逐文件 sha256 是唯一完整性锚点**：主机重算时必须遍历**新 release 的全部
  文件**（含硬链接共享文件与变体目录），并把 `manifest.json` / `delta.json` 排除在 `files`
  之外；校验阶段重算 0 mismatch 才切 `current`。
- **硬链接安全**：新 release 由 `cp -al` 复制而来，所有未变更文件与上一 release 共享 inode。
  覆盖任何文件都必须 `cp --remove-destination` / 临时文件 + `os.replace`；直接写会同时
  改写回滚版本（2026-10-22 发布已按此执行并逐项核对上一 release 的 manifest/index 哈希）。
- **不要整包上传**：只传变更文件；共享资产在主机上硬链接复制。旧实现 `--only <prefix>`
  的 COS 局部发布语义保留给 legacy，不适用于新 origin。
- ⚠️ **上传会遍历包目录下全部文件**：俯视烘焙的渲染中间产物 `<pack>/overhead/*.rgba`
  （按图 64MB）必须在上传前移出——约定缓存在 `release/overhead-bake/`，合成器可直接
  `--render-dir release/overhead-bake` 读缓存；归档助手 `tools/archive_overhead_bake.py`
  的 `--clear-pack` 负责清空包内件。
- ⚠️ **"客户端仍显示旧图"先查缓存窗口**：Caddy 对未内容寻址的文件用短 TTL
  （`max-age=300, must-revalidate`），浏览器新鲜期内不回源（App 端 Native 代理每次带
  `If-None-Match` 条件重取，换内容即时生效）。
- `manifest.json` 的 `upstream_commit` / `worktree_dirty` / `generated` 是包内容的溯源锚点；
  `worktree_dirty=true` 表示该 commit 的原样工作区**不能**复现整包（语义见打包器
  `git_provenance()`）。**现值以包内 `manifest.json` 为准**。

**COS legacy（旧 APK / 临时回滚）**：桶 `wotbtools-assets-1478073677`（`ap-shanghai`）
继续匿名只读；`tools/upload_asset_pack_cos.py` 的 `--only <prefix>` 差分发布与
「按桶内 manifest sha256 跳过」判据仅用于 legacy 维护，**不要用它发布新内容**。凭据只从
环境变量 `COS_SECRET_ID` / `COS_SECRET_KEY` 读；Windows 传参注意尾部 `\r`。

**不进包的**：`data/cache/local_*`（见第三节）、`data/replay_samples/`、
`data/sessions/`、`data/snapshots/`、`data/token_usage.json`。

### 2.2 GitHub Release（引擎，非数据）

`wotb-replay-wasm-v<version>.zip` —— 由 [.github/workflows/release.yml](../.github/workflows/release.yml)
在 `[workspace.metadata.release].version` 变更合并到 `main` 时自动测试、构建、打 tag 并发布
（版本策略见 [AGENTS.md](../AGENTS.md)；现值以 Cargo.toml / 本目录 index.md §版本与发行为准）。消费方按 **commit + sha256** 锁定，
落到自己的 `/wasm/<40 位 commit>/` 目录；**不浮动跟随 upstream main**。

全地图粒子候选的 Steam 11.22.0 扫描记录为 15 个场景、243 层（固定精灵 10、速率粒子 233）。
其中 Normandy 为 38 层。先前本地候选涉及 17 个地图 GLB；由同一客户端变体标签决定加载范围。
本次提交更新导出器，正式资产发布另行核验。

### 2.3 `/diffs` 版本变更通道（派生数据，生产已发布）

`tools/version_diff.py` 把相邻主线 dataset 的语义差异写到 `release/diffs/`
（`index.json` + 每个 pair 的 `summary.json` / `tanks/<id>.json` / `maps/<id>.json` /
`items.json`）。它**不是** dataset manifest 的一部分，不占对象库 release 树；本地由
`scripts/serve_asset_pack.mjs` 第 5 个参数伺服。生产 Caddy 从 `/srv/wotb-assets/diffs/` 伺服，发布时必须与两边
`scripts/serve_asset_pack.mjs` 第 5 个参数伺服。生产通道于 2026-11-28 上线，发布时必须与两边
dataset 的不可变 release id 绑定，整 pair 目录不可变，并在页面侧回读
`/v/<id>/version.json` 校验 release。完整契约、语义配对规则与当前计数见
[game-data-sources.md](game-data-sources.md) §5.8；WotbTools 页面
`?view=agent-version-diff&from=&to=` 消费该通道（前端归 WotbTools，无需 WASM pin）。

2026-11-28 14:22（北京时间）生产 Caddy 部署生效后，`/diffs/` 的 62 个文件（140,079 字节）已全部从公网回读。SHA-256、CORS 和缓存策略均匹配，两个版本对的目录、摘要与三份线上 dataset 版本戳一致。索引 SHA-256 为 `5a59983bf5e332ed3aa493589e9c233a128c49343c51c125821f3e7abea38d86`。

11.22 炮管生命值修复本地候选存于 `release/version-diff-gun-health-verified/`。以对应客户端和旧版
SmartDLC 覆盖层重读逐炮定义，历史端 1558 个炮位、新版端 1561 个炮位均有 `stats.maxHealth`。
候选各更新 9 份 `research/modules/*.json`、`research/meta.json` 及包清单和版本戳；全量校验分别为
7817 / 7843 件。严格重算的单个版本对共 61 个 diff 文件（144,018 字节），新增 3、变化 21、
未解析 0。生产索引仍对应上一段的两组已发布版本对。

装配变更候选见 `release/version-diff-loadout/diffs`，以同一对本地候选包为输入。`tools/version_diff.py`
0.1.2 在现有车辆条目中补出 Lorraine 120 Alby 的炮弹装填加速增项。版本对仍为新增 3、变化 21、
未解析 0，61 个 diff 文件共 144,555 字节。装配来源文件与字段见 [game-data-sources.md](game-data-sources.md) §5.8。

含物品详情的本地候选位于 `release/version-diff-item-details/diffs`。同一对输入严格重算为
56 个文件、138,515 字节。摘要展开 4 条消耗品和 9 条补给字段变化，13 条均匹配 WotbTools
已打包图标。过滤五辆 SP 的语音元数据后，坦克变化 16、技术记录 496、未解析 0。

本地统一车卡预览使用 `11.22.0-20261204-standard2` 与 `11.22.0_1-20261204-standard1`，
在 `release/version-diff-unified-preview/datasets/` 各保留 989 个清单哈希匹配的比较元数据文件。
比较器 0.2.0 产出 3 条炮管耐久、3 辆涉及涂装变化、Vickers Light 车模变更及 3 项语音或车库变更。
车模变化在坦克区，涂装和其他外观按物品显示。字段来源与范围见 [比较契约](game-data-sources.md) §5.8。

传奇涂装 runtime 自索引声明 `preview.states` 起可在同一个 GLB 内绑定多个场景。基线 11.22.0 的
静态动作扫描覆盖 306 辆车的 441 个预设配对，94 个配对有可解析动作，共枚举 381 个状态。
11.22.0_1 的全量重导覆盖 306 辆车的 442 个预设配对。101 个配对含 395 个状态。每个预设保留一个
GLB，共享贴图、网格及相同的动画数据。五个实车样本的 23 个状态从 19 个 GLB（348,758,576 字节）
缩到 5 个 GLB（91,892,076 字节）。导出契约见
[涂装预设的状态动画](tank-camouflage-client-re.md#涂装预设的状态动画)。

本地第二轮预览在 `release/version-diff-unified-preview/review2/`。以前一轮对照元数据为基线，
加入 `11.21.0_1-20261204-standard2` 的 986 个哈希验证元数据文件，节日车库图来自
`11.22.0_1-20261204-standard1` 的已发布 GLB，480 × 270 WebP / 39,894 字节 /
`sha256:6fa6ef1ebc7aa2c1a6f55da767fda6b71a9e758bfa57c117fa6763bfc47b8839`。
预览发布身份 `11.22.0_1-local-garage-preview`，manifest SHA-256
`d7645b8dabb17b7b74fb913165bbed97f997af064942f9bc4147d4927df7eddf`。
比较器 0.2.1 在两组对照中均得到 0 条挂件效果行。来源与去重见 [比较契约](game-data-sources.md) §5.8。

本地对比预览另加入 `11.21.0-20261204-standard1` 的 977 个已按发布清单校验的元数据文件。
该发布包无涂装、挂件和车库目录，按缺基线提示。已有双侧目录的 `11.21.0_1 → 11.22.0` 用于验证
一条北极漂移涂装新增记录可摘要展示 593 辆适用坦克，未新增外观专属坦克卡。

同一冻结输入的挂件从 159 个 GLB、311,746,584 字节减至 75 个 GLB、98,125,720 字节。
6 个车库场景的 GLB 从 765,389,772 字节减至 752,155,104 字节。已有线上模型按同车组
核对发现 165,424,102 字节的断带贴图与完整模型完全重复。车辆共享导出提供
`--embed-track-damage`，以数据集的 742 辆名册重导后，基础车模和断带从 3,027,765,892 字节
减至 2,855,099,820 字节。全部 742 辆有原生断带场景，6 辆的同车相位重导逐字节匹配。
36 个地图 space 的 64 个场景和草模型用同一冻结输入作对照，从 984,253,612 字节减至
878,128,908 字节。还原缓冲引用后，对照的 64 个地图 GLB 与 6 个车库的场景数据完全一致。
[数据契约](game-data-sources.md#58-版本变更-diff-通道diffs2026-11-27)

即时比较使用每个已登记版本现有的 `manifest.json` 和 `version.json`，新增版本随 `versions.json`
登记进入 `/compare/v1/`。这些清单跟随各自的资产 release；服务进程按需计算和缓存所请求的版本组合。
本地联调使用 4 个已登记版本（3 个正式槽位、1 个超测），共 12 种有向组合。静态 `/diffs` 仍是旧版
客户端的数据面，在线服务与它使用同一比较引擎。主机部署和服务契约见 [game-data-sources.md](game-data-sources.md) §5.8。

## 三、跨领域接线点与护栏

逐项替代完成度见 §一 / §1b；本节只留**不属于任何单项、换源必然撞上**的接线点与护栏：

- **打包器的源目录**：现读 `data/cache/models/` 与 `data/cache/tank_images/`，而本地导出器写
  `local_models/` / `local_tank_icons/`。两边内部布局与文件名完全一致，**只需改目录**——
  但漏改不会报错，只有产物悄悄沿用旧来源。两对目录现均已同步并逐字节一致，
  重导后**必须同步**（`cache/models ≡ local_models`、`cache/tank_images ≡ local_tank_icons`）。
- **来源混用无护栏**：打包器只做拷贝 + sha256（传输完整性），**不做来源一致性校验**。同一辆
  车混用两源在 `tank_configs` 的 `turret_index`/`gun_index` 与 GLB 节点号上是**硬耦合**，会
  静默错位（两来源对照铁律见 [local-model-export.md](local-model-export.md) §3）——
  现实教训：models.pb 枪序与客户端研发序不一致曾致包内 15 辆 `armor_model.gun` 与 `game_data`
  矛盾（换源后为 0）。"拷贝 + 哈希"管不住时序与来源，属同类缺口。

## 四、剩余缺口与依赖注记

- **无阻塞性数据缺口**：运行期 11+1 项全部已接线（§五）。以下为依赖注记：
- 名字表残差 **2 条**（1 枪 + 1 履带，客户端两种字符串源都没有；BK 自建名）→ 补充表兜底；
  运行时本地化覆盖层是 per-user 缓存（新装/未同步时会缺），提取链对缺名保持软失败 + 回退。
- 封面图判定已降级为抽查：与 BK 封面同源同画（换源接近视觉无损），对照渲染件在
  `data/cache/local_compare/`。
- 坦克悬挂：机制已还原、数据已导出、前端已接线；**T4 对齐分级待再 RE**
  （见 [tank-suspension-client-re.md](tank-suspension-client-re.md)）。
- 履带印：数据面已导出并接线（前端几何贴花）；单场按需取数（≤14 json + ≤9 贴图）。
- 俯视合成链的世代硬约束（渲染缓存与线上底图同代、先归档再合成）见 §2.1 与
  [game-data-sources.md](game-data-sources.md) §5.5。

## 五、完成度汇总

```
按完成度（§一 / §1b 逐条；共 12 条 = §一 11 项含 10a + §1b 主要派生项另列）：

  ✅ 已接线（本机解包即现役来源）
       #1 整车数值 · #2 装甲/原点/限位 · #3 tank_cache · #6 tank/{id}.json · #7 弹种表/kind
       #4/#5 game_data（装甲 + 碰撞，含 primary）        #8 GLB（738/738）
       #9 封面图（客户端剥壳字节，738/738）              #10/#10a maps/terrain/destructibles
       #11 data_version · 解包底座
       limitsJson · shellsJson · tankNamesJson · 补充表（dev_name 738 + BK 自建名 2 条）
       悬挂（728）· 履带印（738 + 13 贴图）

  ⚪ 无缺口：BK 侧 122 处差异已全部定性（119 枪序＝口径、1 处 explosion_radius＝BK 错值
     已随换源修复、2 条名字＝补表兜底）；桥表可纯客户端重建（新车自动覆盖）

  ➖ 无需替代      WG API（战绩） · tank_id 命名空间（只能固化桥表） · BlitzKit 交叉校验角色
```

**一句话结论**：运行期 11+1 个数据条目**全部**已由本机解包/自产承接——含
`tanks.pb` / `models.pb` 及其全部派生面（tank_cache / tank/{id}.json / shellKinds）
与封面图（客户端剥壳字节）。外部依赖：**BlitzKit 仅剩"交叉校验对象"角色**
（`fetch-blitzkit` 保留）+ 两处缺失兜底（GLB `web/assets.rs:113`、图标 `web/assets.rs:233`，
均休眠）+ WG 战绩 API（性质不同，非客户端可解）。引擎产物（WASM Release）不含任何 pb。

## 六、本地提取工具索引

跑一次"从本机客户端取数"要动到哪些文件。入口默认指向 Steam 安装的
`Data/`，可用 `--game-data` / `--game-dir` 覆盖。

### 6.1 Python 提取链（`tools/`）

底座（所有 Python 导出的公共依赖）：

| 路径 | 作用 |
|---|---|
| `tools/wotbtools/wotb_sc2.py` | DAVA `SceneFileV2`(.sc2) + DVPL 解包（KeyedArchive 读取）。DVPL/LZ4 侧 fail-closed 口径与 Rust `dvpl.rs` 对齐，见 [game-data-sources.md](game-data-sources.md) §5.3；契约单测 `tools/test_dvpl_decode.py` |
| `tools/wotbtools/wotb_scg.py` | DAVA `SCPG`(.scg) 几何解码（顶点流 / 索引 / 图元）。顶点位偏移与 stride 按 DAVA `RenderBase.h` 权威位表（流序 = EVF 位号序），43 种实测掩码零失配 |
| `tools/wotbtools/dlc_packs.py` | **DLC 覆盖层解析**：`client_path()` 让 `packs/<rel>` 优先于 `Data/<rel>`（微更新不落 `Data`，见 [game-data-sources.md](game-data-sources.md) §5.4）；单测 `tools/test_dlc_packs.py`。Rust 侧同义实现 `game_extract::resolve_client_path` |

按提取目标的导出器（接线状态见 §一 / §1b 的"替代完成度"列）：

| 提取目标 | 工具 | 产出落点 | 接线 |
|---|---|---|---|
| 2D 战术底图 canonical（43 张 1254²） | `tools/export_2d_basemaps.py`（冻结配方；`--verify` 重算 + 索引/字节/canonical 三方对齐 + **几何契约回读（worldBounds/取向/方形像素）**；`--self-test` 锁曲线单调/不裁切/色相；`tools/test_2d_basemap_geometry.py` 锁索引 v2 ↔ 交接件 ↔ 注册表常量） | `release/2d-basemaps/` + manifest → 交接 WotbTools `frontend/src/assets/maps/`；同时写包内 `release/asset_pack/map2d/<code>.webp` + `index.json`（资产 origin 免发版通道，发布由 §2.1 新 release 流程承担） | ✅ |
| 地图场景（GLB + 地面 + 分层 + sidecar；**2026-11-17 起含 WRO 水体/Flora 网格、投影贴花 `<space>.decals.json`+图集、草层 `<space>.grass.{json,bin,glb}`、地图边界网格**） | `tools/export_map_glb.py`（`--ground-only` / `--scenery-only` / `--jobs`） | `data/cache/maps/<space>.{glb,ground.*.webp,json,decals.json,decal_*.webp,grass.json,grass.bin,grass.glb}` | ✅ |
| 地图可破坏物清单（碰撞 / 耐久 / 类型库联表；按 map_id 序数选本变体 lka + 结构自检） | `tools/export_map_destructibles.py` | `data/cache/maps/<key>/destructibles.json` | ✅ |
| 坦克模型（`model.glb` + `collision.glb`） | `tools/export_tank_glb.py` | `data/cache/local_models/<id>/` → **同步进 `cache/models/`**；静态变换烘焙 / StateSwitcher 状态过滤见 [local-model-export.md](local-model-export.md) §1 铁律 14/15，单测 `tools/test_export_tank_static_transform.py` | ✅ |
| 坦克封面图 / 图标（含展示裁剪框） | `tools/export_tank_icons.py`（DVPL 剥壳裸 webp；**默认 `@2x`**，`--use-1x` 回退；`--emit-crops` 内容框；`fetch-icons` 降为 BK 对照/兜底） | `data/cache/local_tank_icons/`（11.22 实测 742/742，全 `@2x`）→ **同步进 `cache/tank_images/`**；`data/cache/tank_icon_crops.json` → 包内 `tank_images/crops.json` | ✅ |
| 车辆数值（`tanks.pb` / `models.pb` 等价物） | `tools/extract_vehicles.py`（+ `data/tank_id_bridge.json` 的 `--emit-bridge`）→ `tools/emit_vehicle_pb.py` | `data/cache/local_pb/`（738 辆全量）→ **`data/tanks.pb` / `data/models.pb` 现役** | ✅ |
| 坦克悬挂 | `tools/export_tank_suspension.py` | `data/tank_suspension/<id>.json` → 包内 `suspension/`（728 辆；9 辆无块、1 辆空悬挂按 fail-closed 不产文件） | ✅ |
| 地面履带印 | `tools/export_tank_tread.py` | `data/tank_tread/<id>.json` + `data/tank_tread_textures/*.webp` → 包内 `tread/` | ✅ |
| 研发/配置数据面（装备 / 消耗品 / 补给 / 乘员技能 / 弹种图标 / 参数面板 / 逐车模块（含 `hasTurret`、火炮 `rotationSpeed`、扩圈系数）/ 科技树坐标+整车边（`--with-research-graph --tech-tree-extra`）/ 文案 + 物品/模块/技能图标） | `tools/export_research_loadout.py`（客户端解包；`meta.json` 记 gameVersion + 逐文件 sha256；预览车用 `--game-data` / `--bridge` / `--modules-only --merge` 并入，预览 Data 根可用 `tools/fetch_t11_techtree.py --data-root` 按需重建；已含 preview 合并的输出目录禁止全量重导——防回退门禁）；**预览发布统一入口 `tools/sync_preview_research.py`**（基座复用 + modules/items 变更导出 + XI 升级树/hp_top/`upgrade_top_shells.json`/tier-11 物品校验 + `.sync.json` 逐文件 reused/updated/new）；XI 强化树图标 `tools/export_augment_icons.py`（ZIP Range 取 @2x、alpha 裁边、无损 webp → WotbTools `common/research/icons/upgrades/`，机制目录名两处客户端拼写差异显式登记） | `data/research/`（132 文件 ≈3.80 MB，740 辆含两辆 XI 预览）→ **非图标数据全部进资产包 `research/**`**（`scripts/export_asset_pack.py`）；全局图标集进 WotbTools `common/research/icons/` | ✅ 坦克百科配置器消费（新坦克/物品靠资产包更新） |
| 车辆机制清单 + 官方机制文案（TankMechanics） | `tools/export_tank_mechanics.py`（客户端 `3d/Tanks/Parameters` 的 `mechanics:` + `TankMechanics/*` 三语文案；`--fetch-localizations` 下载覆盖层；TrayShell XML 4 段结构与 `localizationValues` 逐字比对）；单测 `tools/test_export_tank_mechanics.py` | `data/tank_mechanics.json` → 包内 `data/tankMechanics.json`；Rust 注入 `tank/{id}.json` 顶层 `mechanics` | ✅ 187 辆 / 15 种机制；6 辆 TrayShell；契约见 [game-data-sources.md](game-data-sources.md) §2.10 |
| 动态装甲状态声明 | `tools/extract_armor_states.py` | `data/armor_states.json`（6 车 12 态；无块车不在产物中） | ✅ |
| 俯视地面合成 | `tools/composite_overhead.py`（**朝向 = 契约常量 `YX`**，8 朝向相关只作 `audit` 诊断，见 [game-data-sources.md](game-data-sources.md) §5.5；**世代护栏**：meta 缺 `ground` 键的旧世代渲染件 `--write` 默认拒写，`--allow-legacy-render` 仅诊断用，回归 `tools/test_overhead_guard.py`）+ `tools/archive_overhead_bake.py`（烘焙件归档助手：成对校验 + 世代体检 + `--clear-pack`） | 写回 `<pack>/map/<key>/ground.webp`（**打包器之后跑**，随后 `--refresh-manifest` 重算 manifest）；重烘须 `--base-dir data/cache/maps`；`--verify` 反解读回实际烘入朝向 | ✅ |
| 3D 回放炮声（OGG + 事件索引 + 炮→等级映射） | `tools/export_gun_sounds.py`（`SoundbanksInfo` 事件闭集 → 两 `weapon*.pck` 按 AKPK 抽 `.wem` → **外部 `vgmstream-cli`** 解码 → `soundfile` 编码 OGG；`--vgmstream` / `VGMSTREAM_CLI`）+ `tools/export_gun_class.py`（车辆 XML 炮元素 `<effects>` → 等级；无外部依赖） | 包内 `sound/wpn/`（75 OGG ≈3.8 MB + `index.json` + `gun_class.json`）；数据链与边界见 [game-data-sources.md](game-data-sources.md) §2.8 | ✅ 已发布（2026-11-19 进三现役 release 的 manifest）；WotbTools `gunfireAudio.ts` 消费；打包器重建保留 `sound/wpn/`（暂存回放 + manifest 登记，2026-11-19 起） |
| 客户端 UI 单图元素（国家旗帜 / 勋章 / 技能图标 / 锦标赛 / 大厅图标 / 模块伤情） | `tools/export_ui_elements.py`（7 组显式白名单；`--group`/`--all`/`--list`；DLC 覆盖层优先；DVPL 剥壳裸 webp 不重编码，`battle-damage` 图集按切片描述无损重编码；`_export_status.json` 记 client_version + 逐文件 sha256/尺寸）；单测 `tools/test_export_ui_elements.py` | `data/cache/ui/<group>/`（源缓存，1689 件 / ≈19.9 MB）→ 资产包 `ui/**`（打包器缺目录/空组 fail-closed）→ 2026-11-25 已发布 `11.21.0-20261125-ui1` / `11.21.0_1-20261125-ui1`（manifest 7810 / 7817 条）与 `t11r3-20261125-ui3`（6244 条，仅 34 条 UI）；2026-12-04 补 `battle-damage` 24 件并增量发布 `11.22.0-20261204-ui1`（17738 条）/ `11.21.0-20261204-ui2`（7834）/ `11.21.0_1-20261204-ui2`（17656）；对象库 1648 个唯一对象 / 20.7 MB，13 个同内容路径硬链接，两个 11.21 release 共享零新增字节，超测 34 条 added 0/reused 34 | ✅ 数据已发布（三 dataset + 公网回读 10/10 与 36/36；2026-12-04 伤情图标三 dataset 公网回读 72/72）；WotbTools 已改为远端取用并删除全部 34 条随包复制件（含旧 usa/china 素材；2026-11-25，`wotbVersion` 5.7.2；bundle 无 tank-catalog 图片）；路径/角色/尺寸/发布记录见 [game-data-sources.md](game-data-sources.md) §2.9 |

### 6.2 Rust 侧解包（`src/wargaming/`，由 CLI 子命令驱动）

| 模块 | 作用 | 驱动命令 |
|---|---|---|
| `dvpl.rs` | DVPL 解码（**fail-closed**：编码长度 / 存储载荷 CRC32 / 解压长度三项核对，不符即 `Err`，见 [game-data-sources.md](game-data-sources.md) §5.3）+ 装甲 XML / 碰撞 YAML 解析（`ArmorModel::parse_from_xml`、`CollisionData::parse_from_yaml`） | `parse-game`、`extract-game` |
| `game_extract.rs` | 批量提取 → `data/game_data/{id}.json`（含 `armor_model` / `collision`） | `extract-game --force`、`update-data` |
| `map_assets.rs` | 与客户端同链解析地图注册表，提取底图 / 地形 / 小地图。**小地图缓存按 space 一份**：`minimap_cache_entries` 取该 space 的**注册表首条目**（与打包器 `seen_spaces` 同规则） | `fetch-terrain`、`fetch-minimaps`（运行期 `/api/playback/map`） |
| `data_version.rs` | `data/data_version.json` 版本指纹（`game_version` 读 `Data/version.txt.dvpl`） | `update-data` |
| `model_fetch.rs` | GLB 全量预热（BlitzKit 兜底路径，已非主来源） | `fetch-models` |
| `tank_configs.rs` | 配置 / 装甲领域层（`synth_armor_model`：逐板装甲仍读 models.pb，`primary` 从 game_data 拷贝） | `dump-tank-data` |
| `tank_resolver.rs` | 装甲**摘要**（优先读客户端 `game_data` 的 `armor_model`，缺失回退 BlitzKit） | CLI 分析链 |

### 6.3 对照 / 验证（同目录，非导出源）

`tools/compare_tank_glb.py`（本地导出 vs BlitzKit 逐辆几何对照）、`tools/compare_tank_icons.py`
（封面图逐像素对齐对照）、`tools/compare_vehicle_data.py`（车辆数值逐字段对照）、
`tools/test_export_variants.py`（变体标签单测）、`tools/probe_switch.py`（.sc2 状态开关解剖）、
`tools/decode_experiment.py`（可破坏物候选物理解码实验）。

### 6.4 打包 / 分发 / 本机辅助

| 路径 | 作用 |
|---|---|
| `scripts/export_asset_pack.py` | 收拢上述产物为 `release/asset_pack/`（`index.json` / `manifest.json` + 逐文件 sha256）；`--refresh-manifest` = 不重打包、按包内容重算 manifest（合成后 / 上传前跑） |
| `tools/materialize_destructible_variants.py` | 打包链末端：只给 `destructibles.json` 映射确有差异的地图变体物化独立 `map/<key>/`（共享资产硬链接，index 按 map_id 指向本 key）；必须在 composite 之后、`export_2d_basemaps` **之前**（2D 注册表读 pack index 去重 key——变体先物化才能枚举出 43 key；2026-11-17 实测顺序修正）、`--refresh-manifest` 之前 |
| `tools/upload_asset_pack_cos.py` | **legacy only**：资产包 → COS 差分上传（旧 APK/回滚；跳过判定 = 桶内 manifest 的逐文件 sha256；新内容走 §2.1 的 Alibaba 新 release） |
| `tools/version_diff.py` | 相邻主线 dataset 的语义 diff（输入 `data/version_lineage.json` + `release/datasets`，输出 `release/diffs/`；`--strict` 对未解析引用 fail-closed）。契约见 [game-data-sources.md](game-data-sources.md) §5.8；单测 `tools/test_version_diff.py` |
| `scripts/serve_asset_pack.mjs` | 本机 CORS 伺服 `release/asset_pack`，并（按参数）伺服 `/v/<dataset>/...`、`/versions.json` 与 `/diffs/...`。文件读取失败只影响当前响应，处理方式见[本地资产伺服](game-data-sources.md#本地资产伺服) |
| `scripts/serve_asset_pack.mjs` | 本机 CORS 伺服 `release/asset_pack`，并（按参数）伺服 `/v/<dataset>/...`、`/versions.json` 与 `/diffs/...` |
| `scripts/build-wasm.ps1` | WASM 回放解析产物构建（引擎侧，与资产提取无关） |

### 6.5 不在本仓 / 未跟踪

- **俯视渲染器**：消费方仓 `WotbTools/frontend/scripts/bake-ground-overhead.mjs`（headless
  Chrome + three.js，产物 `.rgba` 交 `tools/composite_overhead.py` 合成）。
- **逆向探针**：`examples/*.rs`（`destructible_probe*` / `filter_*_probe` /
  `m29_*_probe` / `p1_comp_probe` / `dump_dvpl` 等），`.gitignore` 覆盖、仅本机存在；
  `cargo test` 仍编译本地副本，但**不入库**。
- **逆向调查报告与转储**：`investigation/`（协议 / 对照报告、facet 转储等本机证据材料；
  docs 正文以相对路径引用）——`.gitignore` 覆盖、**不入库**。
- **本机构建产物**：`frontend/public/wasm/`（`scripts/build-wasm.ps1` 产物，
  **随包不随库**）——`.gitignore` 覆盖。

**一句话记法**：地图 / 坦克 / 图标 / 车辆数值在 `tools/`（Python，底座是 `tools/wotbtools/`
解 DAVA 容器）；装甲 / 碰撞 / 底图在 `src/wargaming/`（Rust，CLI 驱动）；
`scripts/export_asset_pack.py` 收口，按 §2.1 发布到 Alibaba origin 的新 release；
`tools/upload_asset_pack_cos.py` 仅用于 COS legacy 维护。

## 本地地图候选

2026-12-05 射击候选 `11.22.0-20261205-map-and-tank-shot-effects-local-r3` 继承上一份地图候选的 16,972 件，增加 `gun-effects/index.json` 和 19 个独立射击粒子 GLB，新增 49,438,509 字节。合计 16,992 件、15,517,581,501 字节，manifest SHA-256 `9a084ceadb09f49b2ac93ebb2c5375580bdb5b49a87145662703b0f9f7ea7654`，内容摘要 `sha256:8870c6511c0e02d0a533c0d2b682fafc1b2e768d618bcdc6e44acdef8e53a9ad`。738 辆含 1,557 个炮塔／炮配置和 1,667 个炮口，709 辆含 1,345 条后坐记录，19 个 GLB 共 105 条粒子层（r2/r3 为 Oth50_STT 补出两条长火光和一条拖曳+湍流火星）。导出和合包见 [数据契约](game-data-sources.md#回放坦克射击和炮管后坐)，逐项差异见 [差异报告](replay-effects-diff-11.22.0.md)。

该候选的 `gun-effects/` 与 24 个 `map/*/scenery.glb` 已叠加到线上 `11.22.0`（release `11.22.0-20261206-map-shot-effects1`，18,500 件 / 15,705,414,943 字节，manifest `8b6620ba…`，内容摘要 `sha256:0415cc40…`，delta 24 modified，full verify 与公网 24/24 场景 + 20/20 射击回读 PASS）；候选内其余差异为旧基座的 4 个索引和 2 个模型，线上保留 standard2 的较新字节。

`11.22.0-20261204-map-effects-boat-impacts-local` 基于正式 `11.22.0-20261203-appearance1`。包内共 16,972 件、15,468,142,992 字节。24 个 `map/*/scenery.glb` 有作者地图动效差异，其余 16,948 件逐字节复用正式数据。manifest SHA-256 为 `009b3d46616cd76aa44623bae6d3e25ad65aeeaba100b332036f91fd8dd2f67b`，内容摘要为 `sha256:e7c45b708473c65d48415f64e84a7c6e0eda630f600d7e56baa5b4f63a8b12d8`，生成于 2026-12-04T15:37:00Z。

诺曼底两份 GLB 共用 74 条精灵或速率层、七条骨骼动作及残骸切换。矿山四个地图键共用 20 层开战粒子，其中一层为速度拉伸炮口火焰，另外包含一层场景背景光晕、四条场景进场飞行动作、九对完整船体与残骸骨骼动作及 18 条撞毁尘土层及一条矿塔倒塌动作和两条矿塔可见性记录。荒原保留动态雾曲线及 46 层进场粒子，46 层均按作者开关禁用雾采样。荷兰包含八层软精灵、一层开战发射、一层场景背景光晕、五层网格流图、三个风车骨架、一个飞艇骨架、两对完整船体与残骸骨架、两条撞毁尘土层与四条状态可见性记录。 [来源与兼容范围](game-data-sources.md#地图动作事件和动态雾)
