# 文档索引

2026-12-07 三个 11.22 dataset 同步更新涂装与地图/射击数据。基础客户端（`t11_11220_work`）用 r3 导出器全量重导 `camouflage-11220-native-flow-full-r1`（19,969 件 / 23,419,343,408 字节，441 个静态预览），runtime 7,933 件 / 9,215,991,796 字节；`_1`/`_2` 复用 native-flow r3（7,938 件 runtime）。三个 release 均叠加 20 件 `gun-effects/` 与 24 个新场景 GLB，并删除 42 个旧拍卖批次重复涂装文件：`11.22.0-20261207-native-flow1`（18,458 件 / digest `sha256:4d80bebb…` / delta 667）、`11.22.0_1-20261207-native-flow1`（18,466 / `sha256:3b9f780e…` / 189）、`11.22.0_2-20261207-native-flow1`（18,465 / `sha256:ce456605…` / 713）。三包 full verify PASS；公网 Carro 45 t 涂装、camo index、gun index、同尺寸 `model.json` 与地图场景抽样回读一致，`deploy/assets/verify.sh` PASS。默认入口保持 `11.22.0`，旧 release 保留回滚；新增字节通过硬链接复用，上传约 1.5G。 [数据存量](data-inventory.md) · [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画)

2026-12-06 method8 `result=4` 语义破解（客户端 11.22.0.1379）。`VehicleGameLogic::showDamageFromShotBase`（@0x16B1F00，thunk @0x16B1EE0，VehicleGameLogic vtable @0x38678D8 slot 17）直接取 method8 元素 b0 作为 result，并按 0 / 1–2 / ≥3 分派 `.onAttackerRichochetEmeny` / `.onAttackerDidNotPierceEnemy` / `.onAttackerDamagedEnemy`；同源静态枚举→效果组映射（@0x472704C，初始化 @0x40B860）为 0=`armorRicochet`、1/2=`armorResisted`、3=`armorHit`、4=`moduleDamageHit`。`shot_effects.xml` 的 `moduleDamageHit` 组是模块摧毁音（`play_hit_sml_ap_mdl_dstr_1p`、`tank_hit_armor_pierce_small_crit`）。客户端仅在受击者已死亡时把 4 改写为 2（@0x16B206E；旧文档 0x16A9130/0x16A9271 为旧构建，旧“4=跳弹”是该改写的误读）。30 场语料交叉核对：作者 result=4 事件 20/20 带 method38 0x0100 模块穿位、19/20 组件 state=2（critical/瘫痪，覆盖引擎/弹匣/油箱/履带/旋转机构/观察装置），非 4 的 0x0100 事件组件恒 state 0/1，method16 state=5 互证 → **result=4 = 模块损伤/瘫痪（moduleDamageHit）**，属穿透/伤害族但不是“履带”专名。result 0 客户端命名为跳弹，但语料 7/1714 例 0 值带结算伤害（同 hash 未结算→已结算两连播，原因未定），消费方不得仅凭 0 断言零伤。解析器保持 raw 透传（无行为改动）；文档同步 `回放与射击逆向总集` §4.1/第三篇 §2.3、`wotbtools-cross-reference` §三.2；WotbTools `impactKind` 将非作者 `game_hit_result=4` 归入穿透族（模块暴击此前无命中特效），回归 `impactKind.test.ts` + 既有 `impactKind.test.js`（后者原断言 4→null 已按新语义更新）。

2026-12-06 射击复现两处显示问题定位与修复。①`20261205_2339` 回放对 STB-1 的银币 HE 发（t≈99.51，服务器命中段 `shell_id=21338` = `he`/80mm/1390，弹种解析与 `shell_kind` 均正确）被 3D 查看器错显为金币 HE：WotbTools `autoSelectReplayShell` 在 `hit_flags & 0x1000`（HE 命中）时先取"首个 HE 类"弹种，而 `shellTypeOf` 把 `he_premium` 与 `he` 折叠为同类；FV215b 183 配置弹表顺序 `[ap, he_premium, he]` 因此恒选 21082（220mm/1210dmg），穿透/间隙层判定随之用错弹。修复在 WotbTools：`shell_id` 按配置 `shell_global_ids` 精确匹配优先，HE 类快捷分支降为回退。②`20261206_0000` 回放对 Vz. 55 的发（t≈160.39）服务器 method38 明确命中（cmpIndex=2 炮塔、观察装置 token38 摧毁、`hit_flags=0x20100` 模块穿族、HP 伤害 0——method8 结算位=0，尾部 950 只是未结算占位），`game_hit_result=4`（当时记为 raw；同日逆向定名为 moduleDamageHit 模块损伤/瘫痪，见上条）；playback 切面 `PlaybackShot` 此前不透传 `hit_flags`，消费方（WotbTools `impactKind`）在 result=4 时无法分型 → 3D 回放不生成命中特效。**additive**：playback `shots[].hit_flags`（u32，作者 method38 位图；他人恒 0）与 WotbTools `AgentPlaybackShot.hit_flags?` 类型。回归：`crates/replay-core/tests/playback_shot_hit_flags.rs`（入库样本 t_fire≈135.77 result=4/0x25500 定点 + 作者发次逐发映射不变量）与 WotbTools `shotReplayPanel.shell.test.ts`（银币/金币 HE + 两条回退）。**生效条件**：playback 新字段随 Agent 下一次 WASM 发布 + WotbTools pin bump 进入客户端；当前 pin v0.5.4 缺省即旧行为。影响面：射击复现 3D 查看器弹种选择、回放 3D 命中特效；既有 `shots[]` 与结算字段不变。

2026-12-06 3D 回放使用客户端逐炮后坐、制退与复进时长、炮口挂点和射击粒子。后坐只作用于 `gun_NN` 火炮本体，炮盾只跟俯仰；Oth50_STT 补出 `MuzzleFlash`、`Glow` 两条拉伸火光和带拖曳+常量湍流的 `sparks_2` 火星，19 个 GLB 共 105 条粒子层。地图与射击增量已全部发布到线上 `11.22.0`：先发布 `11.22.0-20261205-shot-effects1`（standard2 + 20 件 `gun-effects/`），再发布 `11.22.0-20261206-map-shot-effects1`（叠加 24 个 `map/*/scenery.glb`，708,799,260 字节；最终 18,500 件 / 15,705,414,943 字节，delta 24 modified，full verify 与公网 24/24 场景 + 20/20 射击 SHA-256 回读 PASS）。候选内 4 个涂装/挂件索引与 2 个模型属于旧基座差异，未覆盖线上较新字节。 [数据契约](game-data-sources.md#回放坦克射击和炮管后坐) · [差异报告](replay-effects-diff-11.22.0.md)

2026-12-05 涂装导出器补齐受击网格粒子与原生动画流。Steam 11.22.0.1379 的动作跳表（`0xb7b604`）把类型 9 与 8 都交给同一个 `StateSwitcherComponent` 设置器；预览按同一条目标、触发事件和状态规则解析。动画流层按客户端 `0xb0e309` 的时钟烘焙为 `nativeAtlas`（albedo 帧计数推进 flowmap/遮罩矩形，逐帧 UV 曲线与 `flowOffset`），挂件和涂装的定时切换写成 `wotbAttachmentVisibility` 轨道，部件的根隐藏在涂装导出里包成可见性组；固定精灵补齐循环窗口、flow/noise/mask 与长曲线；诊断 `model.json` 的 `sourceEntity` 改为记录序号，消除跨进程重导的无关差异。11.22.0_1 冻结输入全量重导 `camouflage-11220_1-native-flow-full-r3`（19,997 件 / 23,458,396,419 字节，`index.json` SHA-256 `0255610dd5…`，`inventory.json` `f472c6ee9b…`，421 个 GLB）：398 个预览状态中 64 个含网格粒子（234 行，其中 82 行为原生流图），14 个状态含 flow 精灵（72 行）、14 个状态含 503 行噪声精灵，上一代同口径为 0；Carro 45 t（10113）「故障」的受击状态保持炮管、炮盾、炮塔、车体四处网格闪烁与车体三组火花。partial 状态由 317 降至 306，其余缺项集中在未解析动作（13/14/15）、速率型粒子流图/噪声/力场、superEmitter、条带与雾。本地候选尚未打包发布；WotbTools 渲染支持见 PR #1184，视觉验收留给用户。 [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画) · [数据存量](data-inventory.md)

2026-12-04 地图预览和回放接入诺曼底与矿山的进场飞行动作、诺曼底双机开战飞行和坠机状态、双触发空爆、独立父子朝向的烟火和频率风火星、扬尘及地面火光、荒原按原图层开关启用的动态雾及荷兰软精灵、网格流图、三个风车、飞艇开战进场及风车破损切换。矿山矿塔加入开战倒塌动作与碎片切换，四个矿山变体恢复开战第 2.19 秒的炮口火焰。矿山和荷兰共恢复 11 对完整船体和残骸的循环骨骼动作，回放按原破坏事件切换对应船体并支持倒带。两张地图也恢复背景光晕的发射、停顿与效果重启，以及 11 艘船共 20 条撞毁尘土层。实现依据 Steam 11.22.0 的 SC2、SCG、DVAF、雾曲线和客户端动作调度。影响 11.22.0 地图场景；24 个场景 GLB 已于 2026-12-06 发布到线上 `11.22.0`。 [数据契约与缺口](game-data-sources.md#地图动作事件和动态雾) · [候选清单](data-inventory.md)

2026-12-04 涂装合并产物发布到 dataset `11.22.0_1`（release `11.22.0_1-20261204-cosmetic1`，18,444 件，内容摘要 `sha256:2d25cf4f…`）。只发布涂装域：线上挂件状态仍是生产前端在用的 `{file}` 契约，单 GLB 挂件等查看器 `{scene}` 支持合入后另发。发布中把 `cp -al` 克隆的 manifest 共享 inode 截断改坏了基线 release，已按字节级副本恢复并通过双 release `verify --full`；发布手册补「元文件必须 unlink 后原子替换」与「overlay 清单保留命名空间前缀」两条陷阱。WotbTools PR #1182 同步交付查看器侧：拍卖批次涂装去重 + `{scene}` 多场景状态选择与逐状态动画播放。[发布手册](asset-publishing.md) · [数据存量](data-inventory.md) · [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画)

2026-12-04 涂装导出器补齐挂件级渲染对齐并合并跨条目重复。挂载部件场景改用挂件的渲染规则（无 `LodComponent` 实体照常导出、缺 albedo 整批丢弃并回缩其骨架动画记录）：虎 II 猫和 E50 怪物眼等皮肤骨架几何从静默丢失恢复为完整蒙皮导出，Object 752 占位枪骨的 387 条孤儿动画通道清零；全 442 预设状态场景孤儿通道数为 0。字节级相同的预设 GLB 在 `export_all` 内合并，拍卖批次皮肤（KV-2 R77 / E-100 / AC 14 Pleione / Kranvagn 各 6 份）与 VK3502 BP 共 21 份、590,426,452 字节冗余消除，442 预设收敛为 421 个 GLB。11.22.0_1 冻结输入重导 `camouflage-11220_1-consolidated-full`（19,997 件 / 23,448,542,122 字节）与 runtime（7,939 件 / 9,223,638,476 字节，逐状态 GLB 世代为 8,133 件 / 10,038 MB）；`verify_shared`（101 变体 / 395 状态）、asset_release full verify、版本比较快照测试通过。Kranvagn 等选择器层面的重复条目仍待 WotbTools 按共享文件去重。 [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画) · [数据存量](data-inventory.md)

2026-12-04 版本对比页把装甲改动恢复为独立区块，装甲卡默认展开但只显示对比预览窗口，不显示具体数值行；参数卡默认展开并显示全部参数行；没有可见参数行（纯模型、纯几何/研发）的车辆统一排到参数列表末尾。`11.21.0_1 → 11.22.0` 的 5 台装甲变化单独成区，参数区先列 Concept 1B、Donnola 等有实际参数的车，E 100、T32、WZ-132 等零参数行车辆排在末尾；`11.22.0 → 11.22.0_1` 的 Vickers Light 模型卡排在 TBT / Cutter / Jezevec 之后。44 项定向前端测试、类型检查与四档视口浏览器门禁通过。影响 WotbTools 版本对比页。

2026-12-04 传奇涂装和挂件以单 GLB 导出状态动画。车库、战斗及开火、击毁等场景使用客户端已解析的动作，共享贴图、几何和相同的动画数据。地图与车库复用同文件内的缓冲数据，车模支持把断带合入同一个 GLB。影响相应资产导出、WotbTools 查看器和逐车外观比较。11.22.0_1 冻结输入重导 442 个预设，101 个提供状态选择。J29 的自身被击毁状态会停止螺旋桨，10113 的开火状态播放炮管动作。 [导出契约](tank-camouflage-client-re.md#涂装预设的状态动画) · [数据存量](data-inventory.md)

2026-12-04 版本对比展开车卡后直接显示有变化的百科参数和六向装甲值。Donnola 的移动隐蔽 14.6% → 28% 与生命值和火力参数同层显示。研究导出的原始标签不进入百科参数列表。逐车详情全部在卡内，移除跳转按钮。影响 WotbTools 版本对比页。 [比较契约](game-data-sources.md) §5.8

2026-12-04 对比页把涂装、挂件、车库和语音按物品集中显示。适用车辆只用于外观条目上的范围摘要，不进入坦克变更计数。用 `11.21.0_1 → 11.22.0` 的北极漂移核对，593 辆适用车辆对应一条涂装新增记录。精确选择 `11.21.0 → 11.22.0` 时，旧发布包没有外观目录，页面提示该部分无法比较。 [比较契约](game-data-sources.md) §5.8

2026-12-04 版本对比卡片改为等高折叠摘要，展开后在卡内显示详情。Donnola 的装填时间、炮塔生命值按客户端局部 ID 和同源字段去重。比较器 0.2.1 比较挂件原始场景和效果载荷，早一组版本对的 26 条效果误报归零，保留逐车挂载和适用范围记录。本地 `11.22.0_1` 预览补入节日车库 480 × 270 渲染图。 [版本比较契约](game-data-sources.md) §5.8

2026-12-04 版本对比预览按坦克合并百科参数、装甲和可用装配。比较器以发布清单和逐车安装绑定确定外观归属，并显式输出单侧已导出的炮管耐久。用 `11.22.0-20261204-standard2 → 11.22.0_1-20261204-standard1` 验证，涉及炮管耐久、坦克模型与外观变化。变更范围为本地即时比较服务与 WotbTools 对比页。 [比较契约](game-data-sources.md) §5.8

2026-12-04 本地中间数据清理。删除发布标准化后不再需要的本地产物：15 个本地测试数据集（`release/test-data/datasets/*`，~26.7GB，含 11.22.0 主测试集 14G 与 cosmetic-blend 9.6G）与 9 个被取代的全量涂装导出（`camouflage-11210_1-baseline-full`、`camouflage-11220`、`-all`、`-all-runtime`、`-baseline-full`、`-native-motion`、`-native-motion-runtime`、`-rigged`、`-runtime`，合计 ~145GB 逻辑；runtime 包与 full 包共享 inode，实际释放以磁盘为准），D: 可用空间 1.4T→1.6T。**保留**：两个与线上逐字节一致的名字回填刷新源（`camouflage-11210_1-baseline-runtime`、`camouflage-11220-baseline-runtime`）、`release/standard-20261204/` 全部发布溯源（publish bundle、refresh 输出、origin 清单）、冻结客户端快照 `t11_*_work`、文档标记回滚用的 `camouflage-viewer10-11220-old`。删除项均可由冻结客户端快照 + 导出器按[统一发布手册](asset-publishing.md)重建；相关文档的"仍在本地"表述已同步改为清理后状态。

2026-12-04 涂装/挂件目录名回填（standard2）。版本比对暴露 61 条涂装 + 1 条挂件条目的 identity 幻影：基线导出未覆盖 SmartDLC 动态本地化载荷中的名字键，`_1` 构建时补全了它们。以同批两个本地化目录对 `11.22.0` 与 `11.21.0_1` 重跑 `refresh_picker_catalogs`（`--refresh-from` 线上同字节 runtime 树，仅重写 `index.json`/`inventory.json`），逐件比对确认 9,108 / 9,060 件字节不变、各仅 4 个目录文件变化，发布 `11.22.0-20261204-standard2` 与 `11.21.0_1-20261204-standard2`（full verify PASS、公网逐件回读 PASS）。复验 compare：`11.22.0→11.22.0_1` 的 identity 幻影 61→0、attachments 1→0，剩余差异全部为真实 SmartDLC 内容（新皮肤、车库、19537 模型、预览重渲）。`11.21.0` 无涂装域，不涉及。 [统一发布手册](asset-publishing.md) · [线上覆盖总账](data-inventory.md)

2026-12-04 统一客户端数据发布。新车从目标 `tanks.pb` 名册进入模型导出，即使计划只报告名册变化，也会生成模型、相位、断带和封面。发布前使用同版冻结输入重导断带与七组 UI，校验 24 张伤情状态图和逐车文件。增量重建保留已有的车辆机制字段。线上 11.22.0 / 11.21.0_1 / 11.21.0 分别补齐 742、739、737 个断带模型（11.21.0 按 Steam 原版清单核验，17793 缺原版 SC2 已记账），文件通过生产 HTTPS 逐件回读。两个 11.22.0 SmartDLC 槽位已发布：`11.22.0_1-20261204-standard1`（Vickers Coldstone + ny_2027 节日车库，224 变更件）与 `11.22.0_2-20261204-standard1`（静态资产与 `_1` 逐字节一致，仅版本元数据），逐件回读、compare 端点与边缘契约校验全部通过，默认入口保持 `11.22.0`。 [统一发布手册](asset-publishing.md) · [线上覆盖总账](data-inventory.md)

2026-12-04 修复线上回放伤情图标显示为文字：WotbTools `VehicleDamageBadges.vue` 按 `ui/battle-damage/<部件>-<damaged|destroyed>.webp` 取图，但资产包从未包含该组，`<img>` 404 后组件按设计降级为文字。数据面补齐 `battle-damage` 组——`export_ui_elements.py --group battle-damage` 从客户端 `Gfx/UI/DamagedModules` 两图集切出 24 件（12 部件 × 黄/红两态，79,210 逻辑字节，0 失败），线上三现役 dataset 各以 `cp -al` 硬链接增量发布（`11.22.0-20261204-ui1` 17738 条 / `11.21.0-20261204-ui2` 7834 条 / `11.21.0_1-20261204-ui2` 17656 条，delta 各 24 added、上一 release 哈希复核不变、full verify PASS）。公网三路径 72/72 sha256 回读一致，WotbTools `deploy/assets/verify.sh` PASS。11.21 数据集沿用同批 11.22 客户端切片（本机客户端已自更新，11.21 原图集字节不可得，未做跨版本逐字节比对；图标为 UI 状态图，消费契约按文件名）。**重打警告**：本地缓存已领先 ui1 代，对已 stamp 数据集跑全量 `export_asset_pack.py` 会卷入 map `grass`/`terrain`、`cover`、`tank_images` 漂移且新目录重建丢失 `sound/wpn`（仅原地暂存保留），补 ui 组必须走硬链接增量。 [UI 单图元素](game-data-sources.md) §2.9

2026-12-04 修复线上动态涂装静止：线上 appearance1 数据集缺 `glb/<tank>/phase.json`（涂装脉冲相位表），前端按 fail-closed 契约禁用脉冲。发布 appearance2——11.22.0 叠加 740 份、11.21.0_1 叠加 728 份共享相位；随后 11.21.0_1 以按版本字节校验的导出升级 appearance3（739 份全覆盖，9 辆跨版本模型不同源的坦克改用各自版本行，19217 / 20497 补齐），11.22.0 侧 19217 / 20497 因测试集模型经重导与线上不同字节而保持 404。公网逐项回读 phase.json 200 且哈希一致。 [涂装相位](game-data-sources.md#涂装相位-glbltank_idphasejsontools/export_tank_camo_phasepy)

2026-12-03 修复外观导出与主线履带损伤导出合并时的缩进回归。坦克渲染节点选择继续按原有的履带损伤节点与普通外观过滤条件执行，挂件、车库、地图导出及版本比对通过目标单测。Python CI 增加外观导出契约所需的 PyYAML。

2026-12-03 装甲查看器修正百变魔术箱的初始骨骼姿势和弹簧反光。按客户端档案初始化收起姿势，每次只弹出当前事件对应的道具。魂引者拖尾修正贴图朝向、滚动与顶点色精度。影响 11.22.0 本地挂件包和 WotbTools 渲染。 [百变魔术箱](game-data-sources.md#百变魔术箱) · [魂引者条带](game-data-sources.md#魂引者条带)

2026-12-03 装甲查看器恢复魂引者的常驻、击毁及车库三类条带。条带保持源骨骼或实体位置、尾迹寿命、首尾渐隐和深度软化。影响 11.22.0 本地挂件包和 WotbTools 粒子渲染。 [客户端条带和软化](game-data-sources.md#魂引者条带)

2026-12-03 装甲查看器接入评级指示器无联赛的四层顶点变形、雪人 Tanky 切换头部后的粒子归属，以及 Blitz mau5 受击时的两层网格灯效。影响 11.22.0 本地挂件测试包和 WotbTools 网格粒子渲染。 [实现与逐场景核查](game-data-sources.md#挂件运行时扩展)

2026-12-03 装甲查看器恢复超立方体击毁形态的 4 秒复位、评级指示器的主投影和段位盾牌动作、火焰鱼叉的原始火焰朝向与外力。共用网格粒子材质补接魂引者击毁黑环，共用父级轨迹补接聚宝盆三叶草。按 11.22.0 客户端归档重导全部挂件。 [挂件运行时和剩余缺口](game-data-sources.md#挂件运行时扩展)

2026-12-03 装甲查看器恢复表情符号灯的序列帧速度曲线、车库展示循环和战斗旋转动作。魂引者按客户端选择车库主体和战斗提灯，修正粒子预热、灯烟尺寸和灯芯流图。影响 11.22.0 本地测试数据集的两个挂件。 [源场景和覆盖缺口](game-data-sources.md#表情符号灯与魂引者)

2026-12-03 装甲查看器按挂件源场景的动作目标与延时导出事件预览，并恢复速率粒子的发射向量和短时网格粒子轨迹。覆盖 11.22.0 的 56 套挂件及全部 9,579 个逐车配对，并提供表情符号灯、雪炮、MG 08、聚宝盆等挂件的本地验证入口。部分原生材质与场景脚本仍需接入。 [挂件事件与运动网格](game-data-sources.md#挂件事件与运动网格)

2026-12-03 装甲查看器补接激光炮的长阶跃光效、Blitz mau5 的眼口与闪电底光、雪人 Tanky 的帽子光、魂引者提灯和评级指示器的可预览入口，以及聚宝盆的短时火星。结合 11.22.0 客户端的 SC2、SCG、遮罩图集及动作组检查。 [挂件覆盖与缺口](game-data-sources.md#其余挂件粒子覆盖)

2026-12-03 装甲查看器修正特斯拉炮固定方向粒子的朝向、枢轴和透明排序。`Laser_Ready_battle` 的 Z 轴精灵改按原生顶点沿炮身绘制。五个本地状态 GLB 保留渲染几何与图集，只新增发射器排序原点。 [原生精灵顶点与排序](game-data-sources.md#特斯拉炮固定精灵方向)

2026-12-03 特斯拉炮的四个战斗预览各接入 20 个原生网格粒子层，包括炮身光柱、炮口球体和周围电极的发光。装甲查看器在无车库时默认战斗待机，选中车库时默认车库状态，并保留手动切换。改动覆盖本地 11.22.0 测试数据和 WotbTools 装甲查看器。 [网格与状态契约](game-data-sources.md#特斯拉炮网格粒子)

2026-12-03 装甲查看器无车库展台使用主车库的独立环境图。特斯拉炮的六个骨骼粒子发射器按客户端 UID 绑定，影响四个战斗预览状态。 [环境图](tank-garage-client-re.md#车库光照) · [挂点契约](game-data-sources.md#挂件粒子骨骼挂点)

2026-12-03 修复装甲查看器特斯拉炮的黑框与电弧融合区间。GL 使用现有主题底色完成不透明合成，五个特斯拉炮 GLB 携带客户端作者值 `[0, 1]`。原始图集和几何二进制逐字节一致。 [合成与验证](game-data-sources.md#挂件粒子合成)

2026-12-03 装甲查看器接入挂件软粒子的场景深度衰减，并恢复无车库展台对地面方向环境光的衰减。11.22.0 本地候选有 175 个固定精灵平面和 8 个速率发射层使用软粒子。特斯拉炮的四个相应战斗预览各有 34 个软粒子平面。 [挂件数据契约](game-data-sources.md#挂件软粒子) · [展台光照](tank-garage-client-re.md#车库光照)

> 全部 Markdown 文档的定位与当前状态。入口永远是根目录 [README](../README.md)。
> 本页只承载**当前状态与结论**；推导过程与历史记录见 git 历史。

## 使用文档（随项目演进，保持最新）

- 全地图动态效果补全（2026-12-08）。地图导出器现在解析父实体指向子效果的
  `SCENE_ADDED` 启动、接受均匀缩放的效果实体、把单粒子哨兵寿命/速率曲线/简化力/
  重力曲线映射到运行时契约，并让不支持的 mesh 子类回退到图集 billboard。
  36 个地图空间（55 个注册地图 id / 36 个资产 key）共 24 条固定精灵、1,466 条速率
  粒子、8 条网格粒子；仅 karieri、moon、iceworld、savanna_old 四个无源启动效果的
  场景保持为空。WotbTools 运行时已接受 steady wind/gravity 与 30 s `simpleForce`
  （`frontend/src/scene/playback/ambientParticleSchema.ts`）。资产 release
  `11.22.0-20261208-map-all-fx1`（及 `_1` / `_2` 同内容）替换 36 个
  `map/<key>/scenery.glb`（917,290,816 字节）；旧 release 保留回滚。
  [粒子与动效契约](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)
- 研究模块导出保留车辆 XML 的显式零值并按末次定义取值。XI 顶级弹槽旁路的导出和缓存读取已对齐。见[数据来源](game-data-sources.md)。
- 本地装甲预览资源服务（2026-12-02）。Windows 拒绝打开 `garage/index.json` 时，未处理的读取错误曾使整个本地资产服务退出。现在缺失文件返回 404，权限错误返回 403，其他读取错误返回 500。后续请求仍可读取其他资产。此修复影响本机预览服务。[本地资产伺服](game-data-sources.md#本地资产伺服)
- 装甲查看器默认车库预览（2026-12-02）。支持车库资源的数据集按 `garage/index.json` 的 `default` 进入车库。可用「车库」按钮切换场景，或选「无」回到中性展台。切换时继续显示当前涂装和挂件。影响 WotbTools 装甲查看器，Android 工作区版本 5.11.0。[车库与展台照明](tank-garage-client-re.md#车库光照)
- 装甲查看器展台的涂装颜色（2026-12-02）。「缤纷」的 DDS 保留红色和灰白底色，零粗糙度的金属区域在无车库的展台上曾映出默认车库天空和墙面的蓝金色。展台使用均匀白色参考环境并对环境光补偿曝光，保留方向光自阴影。启用车库时使用该车库的探针。影响 WotbTools 装甲查看器和在其中预览的外观，Android 工作区版本 5.11.0。[车库与展台照明](tank-garage-client-re.md#车库光照)
- 装甲查看器挂件透明混合与「缤纷」反射（2026-12-02）。挂件粒子按客户端 `blending.slh` 保留混合因子，重新接入「魂引者」3 层 RGB 加色粒子。节日加特林、探照灯、立方体挂件和无人机的原生透明材质写为 glTF `BLEND`。WotbTools 导入「缤纷」的原底色、法线、粗糙度和金属度，并按客户端极致档公式把涂装反射方向限制在几何法线的正半球。影响装甲查看器和本地 `11.22.0-cosmetic-blend` 数据集，Android 工作区版本 5.11.0。[导出与取证](game-data-sources.md#挂件混合与涂装反射)
- 特斯拉炮修正电弧三轴旋转、透明度曲线和粒子动作次数（2026-12-02）。以 11.22.0 的精灵顶点和曲线运算为依据，重新导出本地 6 个状态。[特斯拉炮状态预览](game-data-sources.md#特斯拉炮状态预览与车体阴影)
- 特斯拉炮补回车库电弧和战斗光晕（2026-12-02）。以客户端的图集起始帧、Fresnel 和三次尺寸曲线导出固定精灵，车库 13 面，战斗待机与三种击毁事件各 159 面。更新仅用于本地挂件测试数据。[挂件状态与阴影](game-data-sources.md#特斯拉炮状态预览与车体阴影)
- 装甲查看器车库相机（2026-12-02）。默认无车库。选中车库后使用客户端普通车库的视野角缩放和椭圆轨道，最远水平半径 12.09 米。关闭车库恢复装甲相机。[车库相机](game-data-sources.md#装甲查看器车库相机)
- 特斯拉炮状态与装甲查看器自阴影（2026-12-02）。特斯拉炮按原始动作分别打包车库、战斗待机、击毁敌车、击毁弹药架、撞毁敌车和自身被击毁六种预览。击毁动画按作者声明播放一次，战斗基础动作循环。车库灯光在转换前使用场景锚点，方向光阴影相机随之对准坦克。IS-4 浏览器门禁对比了炮管参与和退出阴影贴图时的车体受光。[挂件状态与阴影](game-data-sources.md#特斯拉炮状态预览与车体阴影)
- 「夜之翼」与「特斯拉炮」的装甲查看器预览（2026-12-02）。按导出的蒙皮实体保留动画绑定，使三个同名 `MaxScene` 各有 15 条轨道。特斯拉炮按 SC2 的 `TankIsShownInNewScreen` 选择车库粒子分支，保留 7.267 秒启动延时和两层受支持的光晕。战斗粒子和浏览器尚未支持的电弧混合保存在原始资源索引中。[挂件预览契约](game-data-sources.md#挂件动画与车库粒子预览)
- 挂件粒子层接入装甲查看器（2026-12-02）。特斯拉炮 144 层固定精灵（`ambientSprites`）与火焰鱼叉/魂引者等 20 层发射粒子（`ambientParticles`）进入本地 `11.22.0` 数据；导出器在源层没有 `sizeOverLife3ds` 时把 `sizeOverLife` 写成曲线键列表（旧输出是裸 `[0,1]`，被运行时校验整层拒绝，火焰鱼叉因此只有模型没有粒子）。当前 20/20 粒子条目通过运行时同款校验；特斯拉炮实测每帧绘制 `187 → 334`（+144 精灵 + 3 模型批次）。mesh/superEmitter/粒子条带仍不在共享 `ambientParticles` shader 范围内（特斯拉炮 44 层、雪人 5 层未支持）。本地 `11.22.0` attachments 为 1,052 件 / 242,176,396 字节（`index.json` `sha256:5f61d2ef…`、`inventory.json` `sha256:60fdc703…`），release `20261202-particle-fix`、content digest `sha256:21fa8b1e…`、`verify --full` PASS；`11.22.0-native-bind` release `20261202-native-bind-particles-fix`、content digest `sha256:65318e98…`、`verify --full` PASS。[粒子导出契约](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)
- 「魂引者」骨骼姿态修复（2026-12-02）。挂件通用导出正确读取 DAVA 关节矩阵，修正旋转矩阵转四元数的比例，并使用客户端的逆绑定矩阵。「魂引者」主体和提灯各 96 根骨骼，在绑定姿态和 DVAF 首帧与客户端蒙皮公式的矩阵元素误差均小于 `2e-7`。补修的权重归一使主体 3 个批次与提灯 1 个批次全部进入蒙皮（原 0.961–1.0000001 的量化偏差被当成畸形权重而回退成静止网格）；本地 `11.22.0-native-bind` 重导 75 个挂件 GLB，release `20261202-native-bind-skinfix`、content digest `sha256:5e50aef0…`、`verify --full` PASS（当前数据集已并入粒子批次 `20261202-native-bind-particles-fix`、`sha256:65318e98…`）。[挂件蒙皮契约](game-data-sources.md#挂件蒙皮矩阵)
- 装甲查看器阴影（2026-12-02）。默认车库太阳在坦克周围建立 2048² 正交阴影相机，坦克/涂装/挂件投射并接收方向光阴影；未加载车库时用透明 `ShadowMaterial` 接影面只显示落影，已加载车库则使用其自身地面。`tankShadows` 回归覆盖阴影相机范围与接影面属性。[Android 5.11.0](https://github.com/A158Coke/WotbTools/blob/main/docs/android/releases/5.11.0.md)
- 装甲查看器挂件与传奇涂装动效（2026-12-02）。本地 `11.22.0-cosmetic-motion` 支持活动场景中的 DVAF 骨骼轨道、UV 滚动、固定精灵与发射粒子。「魂引者」恢复 257 个可加载配对。传奇涂装共有 127 个预设带可播放动效。游戏事件触发、粒子条带和嵌套发射器仍需要各自的客户端运行时语义。[效果资产](game-data-sources.md#全量挂件效果资源)
- 「缤纷」图案缩小与传统材质（2026-12-02）。四张源图的九级 mipmap 全部逐像素匹配客户端 DDS。动画涂装统一使用其明确声明的 DDS mip 链。传统材质继续播放亮度脉冲，并按客户端着色器排除 PBR 专用的投影法线与粗糙度／金属度。[图案 mipmap](tank-camouflage-client-re.md#动态投影图案的原始-mipmap)
- 11.22.0 全量挂件效果导出（2026-12-02）。56 套挂件的 75 个部件场景新增 `attachments/effects/index.json`，保留 80 份 DVAF 动画、151 个粒子组件、734 个精灵图帧、状态脚本及骨骼/网格绑定。「节日魔法」的三种形态和两份动画均在导出目录中。73 个原静态 GLB 与当前本地基线逐字节一致。全包清单已通过 SHA-256 校验。[挂件效果资产契约](game-data-sources.md#全量挂件效果资源)
- 涂装卡片背景与「节日魔法」检查（2026-12-02）。`aniMask` 把色图的 alpha 用作动画强度，WotbTools 对没有原生卡图的这类涂装使用独立 RGB 预览。「节日魔法」的运行时主体由 `Added → Random → ActivateState` 启用；旧静态挂件导出按 `activeState=-1` 裁掉主体、只保留一层光效，现由 state-0/1/2 GLB + `variants` 修复（见下条）。[卡片来源与 alpha](tank-camouflage-client-re.md#图卡预览) · [挂件动效](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)
- 节日魔法三形态接入本地装甲查看器（2026-12-02）。`set_dreams_ny24` 的状态脚本已导出为 state-0/1/2 三个 GLB（Star/SnowFlake/Tree），每个含挂件主体、两层加色光效网格、7 轨 DVAF 动画（11 s，loopStart 3 s）及 `wotbTextureScroll`/`angleBlend` 材质参数；`attachments/index.json` 为同一挂载点写 `variants`，查看器每次为整个挂件选一个形态（同一挂件的多个挂点共享同一 state，不会混出两种形态），播放 GLB 动画，并把 `additiveTint` 材质切成 `SrcAlpha+One` 无光照 halo。本地 `11.22.0` 测试数据集已换成该批 1,052 件 attachments（holiday 批次 216,301,016 字节，release `20261202-holiday-attachments`、content digest `sha256:3a41c1be…`；当前含粒子批次 242,176,396 字节，release `20261202-particle-fix`、content digest `sha256:21fa8b1e…`，两者均 `verify --full` PASS）；`set_ghost` / `set_rating_power_holo` 等挂件现由粒子层渲染，mesh/superEmitter 层仍未支持。[效果资产](game-data-sources.md#全量挂件效果资源)
- 装甲查看器 PBR 涂装脉冲（2026-12-02）。WotbTools 按客户端 `pbr-fp.sl:502` 在底色线性混合后、光照前限制 RGB，避免「蝴蝶效应」和「缤纷」的脉冲把超出范围的颜色带进高光和环境反射。改动覆盖 PBR 投影涂装，由着色器组装回归验证。[PBR 投影着色](tank-camouflage-client-re.md#投影材质扩展2026-12-01)

- 通用涂装图案比例修正（2026-12-01）。客户端 `pbr-vp.sl` 260 先乘车辆材质的 `decalTileCoordScale`，再应用 `tiledDecalTextureTransform`；现代坦克的 `NMaterial` 配置里该属性为 `(5,5)`（缺省时着色器取 `(1,1)`），它与涂装自身的 `scale`（如 `steppe_taiga` 的 `0.490272`）以及坦克参数 `textureTransform` 的逐部件 `scale`（现代坦克多为 `1.1–1.5`，IS-4 为 `1.4`）分量相乘。查看器此前只用了涂装 `scale`，后来又漏掉逐部件因子，图案仍比客户端大约 1.4 倍并因纹理拉伸显得模糊（缤纷 `0.514493 × 5 × 1.4 ≈ 3.60`）。导出器现在在每个 `camouflage/vehicles/<tank>.json` 的材质绑定中写入 `decalTileCoordScale`（11.22 的 742 辆车、53,936 条绑定，其中 30,356 条非 1），并在车辆级写入逐部件 `textureTransform`（本地数据集 437 辆车、2,401 个部件，`enabled:false` 按恒等处理）；查看器按 `lookScale × materialScale × partScale` 采样。已 stamp 的 `11.22.0-full` 尚未重新打包这些字段，前端对旧包保持 `(1,1)` 回落；本次只更新本地测试数据集 `release/test-data`。[投影 UV 变换](tank-camouflage-client-re.md#投影材质扩展2026-12-01)
- 装甲查看器车库光照与贴图精度（2026-12-01）。五座车库按客户端 `cubemap-mipmap-copy-fp.sl` 的 IBL 响应重导：环境立方图先转等距柱状，再烘入 `pow(SRGBToLinear(cube), environmentGamma) * saturate(N.z + environmentGroundFactor*2)`，环境倍率仍由运行时线性相乘。索引新增每个场景的 `lighting`（方向、颜色、强度、阴影范围、倍率、gamma、地面因子）与独立 `environment.webp`；展台不再使用 650 聚光灯与补光，改用默认车库 `hangar_main_2022` 的太阳（强度 7、颜色 1/0.875/0.742），并按客户端太阳强度归一曝光（`3/7≈0.428`）。三条贴图链路（坦克 GLB、涂装/挂件 GLB、车库）均以 `max_dim=0` 保留源 mip 0 分辨率；共享涂装纹样源尺寸只有 1,586×256² 与 113×512²，传奇皮肤纹理 356/391 为 2048²，没有可用的更高精度变体。新导出 `release/garage-11220-ibl-response-v2` 17 件 / 404,025,275 字节；本地测试数据集 `release/test-data`（`data=11.22.0`）未 stamp、未发布。[车库光照与纹理字段](tank-garage-client-re.md#车库光照)
- 装甲查看器涂装全量与图卡尺寸（2026-12-01）。Legend 涂装此前 373/441 可预览；根因是同一实体多个 `SlotComponent` 被 typename 聚合只剩最后一个（59 项），加上 `Low` 质量包装、`_mask`/模板槽位回退、FX-only 场景与缺失槽位处理。现 **441/441 预设全部导出**，全量 17,669 件 / 23,966,844,196 字节，运行时 5,634 件 / 9,763,492,560 字节。原生卡图从 256² 画布裁到内容框（181/149/145），选择器不再比纹样预览小一圈；`icons.json` 记录 `sourceSize/crop`。击穿概率视图不再隐藏涂装：皮肤正常渲染，热力图改用透明叠加，应用涂装后不会再看到原始模型；碰撞厚度视图仍按基础装甲材质。投影涂装的脉冲此前从未推进着色器 `uTime`（`paint.show` 没传时间），现每帧传入挂钟，动画真正播放。投影材质扩展同日补齐：DXT5nm 法线（RG 重建 Z）、RM（R=粗糙度/G=金属度）、`decalTileColor`/`albedoFlatColor` 色调、`decalTile*` 居中 UV 变换与 `emission`；330 个带 `general.decalTileRotation` 的涂装不再按未实现提示，`spreading` 按完成态呈现。旧纹样 + PBR 遮罩的组合纹理未逐字节复刻，但以 `texture` 作 decal albedo、alpha 与车辆遮罩计算覆盖率，外观可完整预览（227 个投影涂装在 369 辆现代车上走此路径）。 同日修正通用涂装遮罩：车辆遮罩必须按基础 UV 采样（`lit-materials-fp.sl` 288；PBR decal 分支同一基础 UV），只有 decal 图案用 `varTexCoord0.zw`；此前遮罩跟着 `scale≈0.5` 被裁到一角再拉伸，通用/common 涂装与带旋转的 anicamo 会出现在错误车体面板。遮罩修正最终为“门禁 + 分路径覆盖”：客户端 `0x8652b5` 要求材质声明 `decalmask`，履带/部分 style 件缺失该属性而跳过；PBR 材质覆盖率取 `maskMap.r`（`pbr-fp.sl` 306–308），legacy 取 `decalmask`（`lit-materials-fp.sl` 288）。此前两版分别错在：只用 `maskMap` 时把履带（`maskMap.r` 全 255）涂上色；只用 `decalmask.A` 时把负重轮（`decalmask.A≈0.29`，`maskMap.R≈0`）涂上色。`decalmask` 的 PVR3 容器有 RGB（`0x80000006C`，遮罩在 R=G=B）与 alpha-only（`0x800000061`，遮罩在 A）两种布局；此前两者都记成 R，alpha-only 遮罩读出恒 255；现按像素格式取 `R`/`A`（未知格式 fail-closed），本地数据集 218 辆车 / 15,284 条绑定 / 221 张遮罩从 R 改为 A。动画 shader 缓存同日修正：脉冲常量改为 `wotbCamoPulseA/B` uniform，`customProgramCacheKey` 纳入 `aniMask`，避免同车两款动画涂装（缤纷 / `anim_rating_battles_2022`）复用错误 program；回归覆盖“同 key 不同 uniform”与“aniMask 分支不同 key”。`albedoFlatColor` 也改为乘到车辆底色（`flatColor`/`baseColorFactor`），不再误乘 decal 层。投影法线保留坦克底色法线并在切线空间按客户端 UDN 混合（此前绑定涂装法线时清掉了底色法线，遮罩部分覆盖处只剩几何法线）。共享图案源最高 512×512（1,586 个 256² + 113 个 512²），客户端没有更高精度变体；2048² 只存在于 356/391 个传奇皮肤 `*_skin*_BC`。本地候选 `11.22.0-20261130-viewer10-camo-all`（14,304 件 / 14,768,365,840 字节，digest `sha256:be2e36fb…`，verify PASS，未发布）。[全量导出与图卡](tank-camouflage-client-re.md#1122-全量导出)
- 挂件全量再导出与无人机修复（2026-12-01）。`set_defender` 的 `Shadow` 材质引用 PC 包不存在的 `images/Shadow_BC`，旧导出整件失败；导出器新增 `skip_missing_base`，丢弃缺少 albedo 的批次（这里只有阴影平面），保留无人机本体。挂件包变为 73 GLB / 9,012 个可预览配对 / 567 条诊断（原 72 / 8,759 / 820），`attachments/index.json` SHA-256 `db1c8a5b…`。`set_ghost` 与 `set_rating_power_holo` 仍是纯粒子/网格特效集，无静态几何，按 fail-closed 保留诊断（542 条），需挂件粒子渲染器后才能显示。新本地候选 `11.22.0-full`（release `11.22.0-20261201-viewer10-full`，14,307 件 / 14,770.0 MB，digest `sha256:84d89b57…`，verify --full PASS，未发布），同时重导 19217 / 20497 模型并补齐恒等相位，`phase.json` 覆盖 742/742；原 `11.22.0` 保持原样以维持已 stamp 元数据。[挂件动效与配对](tank-camouflage-client-re.md#挂件动效)
- 3D 回放同目标指令卡去重叠（2026-11-30）。多人同时要求攻击/撤退同一目标时，目标上方的单行来源卡按目标 eid 与生效顺序逐张向上错开（第 2 张起每张再上移 22 px），不再互相叠字；0x2e 战场标记与 0x2f `attack_enemy` 两条来源混排时同样计数，不同目标各自从 0 起。影响 WotbTools 3D 回放标记层，Android 工作区版本 5.11.0。
- 3D 回放构图与录像者瞄准环（2026-11-30）。回放相机构图把主点向上移视口高度的 1/6（不封顶、按比例），旋转中心投影落在视口高度约 2/3 处（自顶部；自底部约 1/3），上方留出天空、中景与页面 HUD、下方约 1/3 为前景地面；水面平面反射相机同步 `camera.view`，倒影与主画面同一构图。录像者视角直接复用已有绿色瞄准环表示装填进度，数据复用标签/HUD 装填条的同一 `ShellState` 解析器（`state === 'loading'` 取最大 `progress`，即下一发可用进度），不新增第二道环；无装填中弹种时恢复完整圆环。影响 WotbTools 3D 回放相机与录像者视角，Android 工作区版本 5.11.0。
- 3D 回放坦克光影接入地图太阳（2026-11-30）。高清/极致启用单级太阳阴影（2048²、PCFSoft、64/84 m 跟焦框），方向沿用 `lighting.json` 的太阳；场景与地形投射、坦克接收，坦克落影由默认开启的接地/轮廓系统跟随同一太阳。地图表面继续使用烘焙光照图，不二次采样动态阴影。影响 WotbTools 3D 回放渲染，Android 工作区版本 5.11.0。
- 地图预览免登录与全动画（2026-11-30）。3D 地图预览的全部时间驱动材质（水面、天空、地表流动、火焰与烟雾）按累积挂钟播放，不再停在初始帧；渲染内核不再做空闲跳帧（每帧都更新并渲染，FPS 读数连续），水面滚动与火焰烟雾不会冻结；页面不再要求登录，匿名直接加载地图清单。影响 WotbTools 地图预览页与本地测试入口，Android 工作区版本 5.11.0。
- 装甲查看器外观动效与原生图卡（2026-11-30）。展台按默认车库太阳强度归一曝光（3/7≈0.428，不再用 650 聚光灯/轮廓光/半球补光）；涂装和挂件图卡改用客户端原生预览图并去掉边框（`icons.json` 覆盖 455 张 Skin 与 56 张 CustomSet 卡，486 张唯一 webp）；涂装按客户端脉动公式动起来，`glb/<id>/phase.json` 提供变换前空间相位（742 辆中 740 辆逐字节复核通过）；挂件支持 UV0 滚动与加色光晕。影响本地 11.22.0 外观数据集（候选 `11.22.0-20261130-viewer10`，未发布）与 WotbTools 装甲查看器，Android 工作区版本 5.11.0。[图卡、脉动与挂件动效契约](tank-camouflage-client-re.md#涂装动效与图卡契约2026-11-30)
- Normandy 岸线浪、火焰与烟云（2026-11-30）。水体深度修复与固定火焰补丁并入回放；全部 28 层进场常驻粒子按客户端 `ParticleEffectSystem` 语义导出（point/rect/disc/ring/sphere 发射器、emissionVector 旋转、颜色曲线、30FPS 帧动画与相邻帧混合、自转、双风场、velocityOverLife），运行时以稳定哈希替代全局 RNG、按固定 1/60 秒步长积分，暂停与回拖可复算；覆盖 FireHouse smoke1、烟囱烟、掩体长寿命烟雾/火焰/辉光与燃烧坦克的火焰/烟/火星。本地候选 `11.22.0-20261130-normandy-particles-local` 仅更换两张 neptune 场景 GLB（其余硬链接，未发布）。[粒子与动效数据契约](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)
- 装甲查看器外观（2026-11-29）。涂装和挂件参考客户端库存顺序，按稀有度降序、同组 ID 升序显示。名称由客户端注册键和正式本地化覆盖层提供。影响本地 11.22.0 的外观索引和 WotbTools 装甲查看器，Android 工作区版本为 5.10.7。[名称、排序与导出验证](tank-camouflage-client-re.md#库存页名称与顺序)

- 车库与坦克受光（2026-11-29）。五座车库按客户端 `#sceneComponentSets.Default` 的方向光与 IBL 配置重导，装甲查看器让车库、坦克和挂件共享当前光照。关闭车库后使用默认主车库的方向光与归一曝光，间接光采用中性白色参考环境。车库材质补齐有明确通道定义的粗糙度、金属度及树木 AO，按客户端最高档保留 mip 0 并使用设备支持的至多 16 倍各向异性。范围为本地 11.22.0、WotbTools 装甲查看器与对应缩略图。Android 工作区版本为 5.10.6。[光照与纹理字段](tank-garage-client-re.md#车库光照)
- 车库地表清晰度（2026-11-29）。联动和组队车库从客户端 ULTRA `tilemask` 分支恢复四层原始 1024×1024 地表纹理。装甲查看器按 `textureTiling`、逐层 `tileScale`、混合遮罩和高度权重实时采样，并消费细节法线、粗糙度和烘焙光照。范围为本地 11.22.0 的两座 PBR 车库、相应预览图及 WotbTools 装甲查看器。Android 工作区版本为 5.10.5。[数据字段与验证](tank-garage-client-re.md#分层地表)
- 装甲查看器外观资料（2026-11-29）。11.22 基础客户端的 5 个车库以 SC2/SCG 导出静态 GLB、停车位和 WebP 缩略图。查看器使用场景边界裁剪外景，并消费无损纹理、法线和烘焙光照。56 套挂件通过新旧插槽绑定至车辆部件，224 个带独立挂件的传奇 GLB 添加了对应的姿态锚点。与涂装封面、图标及图案一同接入本地数据集，供 WotbTools 的图卡选择窗口使用。[车库导出与边界](tank-garage-client-re.md) · [涂装字段与校验](tank-camouflage-client-re.md#1122-全量导出)
- 车库贴图修正（2026-11-29）。按客户端 SC2 材质实例、ULTRA 模板和 shader 的 UV 声明重导 5 个车库及其缩略图。PBR 烘焙图改用自身的图集坐标，法线和烘焙图保留客户端行序，组队车库背景板恢复 A8 透明蒙版。影响 WotbTools 装甲查看器的本地 11.22.0 数据集。[材质字段与验证](tank-garage-client-re.md)
- 坦克涂装全量导出（2026-11-28）。11.22 正式版目录包含 1,136 项注册、1,699 张纹理和 742 辆车的遮罩绑定。441 个逐车材质预设生成 373 个静态 GLB，其余 68 项保留诊断（2026-12-01 已补齐至 441/441），完整导出另存客户端复现资源。`--runtime-from` 为资产服务器生成查看器包，逐车遮罩直接引用 PNG，同版数据由打包器接入 `camouflage/`。[目录布局、覆盖范围和校验值](tank-camouflage-client-re.md#1122-全量导出)

- 版本变更支持任意两个已登记数据版本即时比较（2026-11-28）。WotbTools 从 `/versions.json` 取版本和发布身份。两个版本选择器和交换按钮同排显示。选定任一版本或交换方向后，页面立即从 `/compare/v1/` 获取按两份清单计算的坦克、物品与地图差异。支持超测版本。装配条目以「新增消耗品」或「移除消耗品」配名前图标展示。Android 5.9.0 走在线服务并检查其就绪状态。资产服务配置位于 WotbTools 的资产 origin 工作树。[数据契约](game-data-sources.md)

- 版本比较展示消耗品与补给的图标、字段和车辆范围（2026-11-28）。11.22 的 4 条消耗品、9 条补给变化都是适用或排除名单更新，按物品列出 TBT、Cutter、Lorraine 120 Alby 和 Jezevec。五辆 SP 坦克仅增加客户端 `no_voiceover` 语音标签，研发模块与连线无变化，现计入技术记录。重算后坦克变化 16 辆，技术记录 496 辆。WotbTools 复用已打包的客户端图标，Android 候选为 5.8.4。[数据契约](game-data-sources.md)

- 坦克涂装检查包（2026-11-28）。11.22 正式客户端的 1,136 项注册已导出，441 个专用材质预设全部匹配主场景，1,699 个共享纹理解码通过。检查包包含 IS-4 和 T-62A 的静态传奇模型，以及 3 款普通涂装的图案、底色、遮罩与逐车参数。影响本地检查产物，生产发布与 WotbTools 消费契约待接入。[坦克涂装调研与重跑命令](tank-camouflage-client-re.md)

- 版本比较新增逐车装配变更（2026-11-28）。按两版客户端物品过滤规则和装备预设计算消耗品、补给、装备的可用集合，同一辆车的增减及槽位变化进入参数卡片和详情。11.22 的 Lorraine 120 Alby 新增「炮弹装填加速」，本地版本对仍为新增 3 辆、变化 21 辆。WotbTools 补齐详情标签的中、英、俄翻译，Android 版本为 5.8.3。[数据契约](game-data-sources.md)

- 11.22 坦克差异补齐炮管生命值（2026-11-28）。BlitzInfo 的 `11.22.0_1` 是后续槽位，主版本对照在 `11.22` 页。客户端共享炮定义确认 Lycan `700 → 999999`、Morbid `100000 → 999999`。补导两版逐炮数据后，`11.21.0_1 → 11.22.0` 的变更车辆从 19 增至 21。新增 3 辆，装甲模型变化 5 辆，配置变化 10 辆，未解析为 0。概要补回 Type 5 H Zetsu、NC 70 Błyskawica、Lorraine 120 Alby 的 6 项方向装甲，配置独有数值变化也能独立生成条目。Equalizer 模式系数待核实双版本数据源。变更覆盖本地候选 `/diffs` 与后续研究数据导出，生产仍指向原版本对。[BlitzInfo 11.22](https://blitzinfo.app/en/wg/11.22/changes) · [生成契约](game-data-sources.md#58-版本变更-diff-通道diffs2026-11-27)

- 生产版本差异通道于 2026-11-28 14:22（北京时间）上线。`/diffs/` 的 62 个文件（140,079 字节）已从公网逐一回读，SHA-256、CORS 和缓存策略均匹配。两个版本对的目录、摘要与三份线上 dataset 版本戳一致。索引 SHA-256 为 `5a59983bf5e332ed3aa493589e9c233a128c49343c51c125821f3e7abea38d86`，路由部署提交为 `5542eb176`。影响 WotbTools 版本变更页和 Android 5.8.0 数据就绪检查。[WotbTools #1127](https://github.com/A158Coke/WotbTools/pull/1127)

- WotbTools 坦克百科详情页去除顶部装饰横幅，车辆名称移入信息卡（2026-11-28）。通过百科列表、科技树和装甲变更进入详情时，都可在首屏更早看到车辆配置与参数。影响 WotbTools 网页与待发布的 Android 5.8.0。

- WotbTools「版本变更」用目标数据集的百科规则着色（2026-11-28）。Lorraine 120 Alby 俯角 7° → 10° 为绿、装填 21.3 秒 → 22.2 秒为红，TVP VTU 近穿 225 → 205 为红。Donnola 的两个身份字段合并成金币车 → 收藏车，车型、国籍及等级按百科显示。科技树用单行标题栏展示标题和百科入口，树图有独立视口，放得下时居中，网格等级标尺贴底，鼠标拖曳可双向平移。影响 WotbTools 网页与待发布的 Android 5.8.0。

- WotbTools「版本变更」页根据两版炮塔／主炮局部 ID 合并摘要与顶配的重复参数（2026-11-28）。按百科口径显示俯角、仰角、车头／车尾扇区和覆盖角。`11.21.0_1 → 11.22.0` 的 TVP VTU 近穿与远穿各自保留，Lorraine 120 Alby 俯角为 7° → 10°，M47 Chevalier 的后方俯角与扇区覆盖角分别为 3° → 2° 和 35° → 30°。装甲卡片打开新版百科详情，画内标注使用深色底板和双色引线。聚焦单板时，其余标注和引线以 30% 不透明度整层叠加，点击空白恢复全亮。版本页各区块和全站主要内容卡片采用四季表面配色，冬季科技树使用 40% 白底和 94% 白色卡片。影响 WotbTools 网页与待发布的 Android 5.8.0。

- WotbTools「版本变更」页补充手机视口验证与百科参数排版（2026-11-28）。电脑侧栏与手机菜单均把「版本变更」放在「数据版本」下方作为第一项，使用与其他栏目一致的文件差异图标。新车、逐车差异和装甲明细复用百科数值样式与本地化单位。地图和装甲共用分界线手柄，两端对齐且保留 44 × 44 CSS 像素触摸区。地图摘要在宽屏与底图并排，窄屏堆叠。改动覆盖 WotbTools 网页和待发布的 Android 5.8.0。

XI 级预览车的 2D 封面可按车型核查来源、复跑渲染和生成裁剪索引。见[真实封面覆盖清单与操作说明](../data/tank_image_overrides/README.md)。

WotbTools 的「版本变更」页采用紧凑更新日志（2026-11-27）。新车以横排小封面和双列参数展示，车名、国籍底图、等级/国籍/车型 pill 和 8:5 裁剪与坦克百科共用样式（收藏车只改车名颜色、卡片底色不变）。装甲章节内嵌两版厚度视图，同一相机下用滑杆作对比，默认整面高亮有改动的板件。点击标注聚焦单板，点击画面其他位置恢复。以 `11.21.0_1 → 11.22.0` 的五辆装甲变化车核对两版碰撞模型，旧版 17 个、新版 18 个待高亮板件均匹配到网格。地图列表可展开，研发、物品和技术记录集中在「其他变更」。两个版本对继续消费现有 `/diffs` 数据，影响范围为 WotbTools 网页和待发布的 Android 5.8.0。
- 左右断带模型（2026-12-02）。坦克导出器从客户端 `chassis_track_crash_L/R` 提取可选断带模型。11.22.0 本地候选验证了 742 辆车的左右网格及嵌入贴图，包内原有文件逐件保持 SHA-256。WotbTools 3D 回放按所记录的履带状态切换。见 [数据源](game-data-sources.md)。

- 版本变更支持任意两个已登记数据版本即时比较（2026-11-28）。WotbTools 从 `/versions.json` 取版本和发布身份。两个版本选择器和交换按钮同排显示。选定任一版本或交换方向后，页面立即从 `/compare/v1/` 获取按两份清单计算的坦克、物品与地图差异。支持超测版本。装配条目以「新增消耗品」或「移除消耗品」配名前图标展示。Android 5.9.0 走在线服务并检查其就绪状态。WotbTools 的资产源部署配置包含比较服务。[数据契约](game-data-sources.md)

- 版本比较展示消耗品与补给的图标、字段和车辆范围（2026-11-28）。11.22 的 4 条消耗品、9 条补给变化都是适用或排除名单更新，按物品列出 TBT、Cutter、Lorraine 120 Alby 和 Jezevec。五辆 SP 坦克仅增加客户端 `no_voiceover` 语音标签，研发模块与连线无变化，现计入技术记录。重算后坦克变化 16 辆，技术记录 496 辆。WotbTools 复用已打包的客户端图标。[数据契约](game-data-sources.md)

- 版本比较新增逐车装配变更（2026-11-28）。按两版客户端物品过滤规则和装备预设计算消耗品、补给、装备的可用集合，同一辆车的增减及槽位变化进入参数卡片和详情。11.22 的 Lorraine 120 Alby 新增「炮弹装填加速」，本地版本对仍为新增 3 辆、变化 21 辆。WotbTools 补齐详情标签的中、英、俄翻译。[数据契约](game-data-sources.md)

- 11.22 坦克差异补齐炮管生命值（2026-11-28）。BlitzInfo 的 `11.22.0_1` 是后续槽位，主版本对照在 `11.22` 页。客户端共享炮定义确认 Lycan `700 → 999999`、Morbid `100000 → 999999`。补导两版逐炮数据后，`11.21.0_1 → 11.22.0` 的变更车辆从 19 增至 21。新增 3 辆，装甲模型变化 5 辆，配置变化 10 辆，未解析为 0。概要补回 Type 5 H Zetsu、NC 70 Błyskawica、Lorraine 120 Alby 的 6 项方向装甲，配置独有数值变化也能独立生成条目。Equalizer 模式系数待核实双版本数据源。变更覆盖本地候选 `/diffs` 与后续研究数据导出，生产仍指向原版本对。[BlitzInfo 11.22](https://blitzinfo.app/en/wg/11.22/changes) · [生成契约](game-data-sources.md#58-版本变更-diff-通道diffs2026-11-27)

XI 级预览车的 2D 封面可按车型核查来源、复跑渲染和生成裁剪索引。见[真实封面覆盖清单与操作说明](../data/tank_image_overrides/README.md)。

WotbTools 的「版本变更」页采用紧凑更新日志（2026-11-27）。新车以横排小封面和双列参数展示，车名、国籍底图、等级/国籍/车型 pill 和 8:5 裁剪与坦克百科共用样式（收藏车只改车名颜色、卡片底色不变）。装甲章节内嵌两版厚度视图，同一相机下用滑杆作对比，白色轮廓标出变动板件。以 `11.21.0_1 → 11.22.0` 的五辆装甲变化车核对两版碰撞模型，旧版 17 个、新版 18 个待高亮板件均匹配到网格。地图列表可展开，研发、物品和技术记录集中在「其他变更」。两个版本对继续消费现有 `/diffs` 数据，影响范围为 WotbTools 网页和待发布的 Android 5.8.0。

| 文档 | 定位 |
|---|---|
| [README.md](../README.md) | 项目总入口：定位、能力总览、与 WotbTools 的关系（分发形态）、仓库结构 |
| [docs/回放与射击逆向总集.md](回放与射击逆向总集.md) | 射击/回放逆向**唯一权威参考**：第一篇=协议层数据段（字节布局/语义/使用状态/死路清单/消费地图）、第二篇=客户端处理架构、第三篇=客户端弹道与命中表现（含 DecodeShotSegment 权威定义）、第四篇=WI 对照与射击复现实现、第五篇=遗留未定项 |
| [docs/replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) | **回放契约 v2**：争霸基地状态（sparse 重建 + 空闲整播判据）、实时点数、type39 原始帧、独立炮塔与生命轨道等 additive 切面契约、门禁与版本护栏 |
| [docs/replay-chat-events.md](replay-chat-events.md) | 聊天域证据链与契约（v0.5.0–v0.5.4）：Avatar method 0x2f 频道表 / 0x2b 文本消息 / 0x12 单发通知 / 0x2e 战场快捷标记的证据、fail-closed 边界与 WASM 切面契约 |
| [docs/author-initial-position.md](author-initial-position.md) | **录像者初始世界位姿能力**（v0.4.15 additive）：`parseAuthorInitialPosition` 的 JSON 形状、身份/位姿证据规则、`null` 失败边界、坐标轴约定、性能与架构边界、真实夹具回归 |
| [docs/recorder-camera.md](recorder-camera.md) | **录像者相机能力**（v0.4.21 additive）：`parseRecorderCamera` 的 DTO、结构校验、抽稀容差与证据边界 |
| [docs/wotbtools-cross-reference.md](wotbtools-cross-reference.md) | 与 WotbTools 逆向结论的逐条裁决（采纳/驳回/互证），防止误采或回退已定案；附跨仓协作现状 |
| [docs/tank-suspension-client-re.md](tank-suspension-client-re.md) | **客户端坦克悬挂逆向**：处理链与节点绑定契约、逐车 `suspension:` 数据面（`wheels`/履带折线/`chassis.textureScale`）、负重轮-履带求解公式（反汇编还原）、对齐可行性分级与剩余未定项 |
| [docs/architecture-debt.md](architecture-debt.md) | 架构债与长期改动方案：已完成项（combat.rs 拆分、双路径合并）与仍留存项 |
| [docs/game-data-sources.md](game-data-sources.md) | **数据来源权威表**：每份数据取自 BlitzKit / 本机客户端 / WG API / 自产；本地提取链、间隙甲 spaced 规则、DVPL 校验契约、DLC 覆盖层、资产 origin 发布流程（Alibaba；COS legacy）与运维陷阱、俯视合成朝向契约 |
| [docs/data-inventory.md](data-inventory.md) | **数据面清单 / 运行所需数据总账**：运行期 11+1 项核心数据的"目前来源 / 可替代来源 / 替代完成度"+ 派生/注入数据 + 非数据类外部依赖；分发渠道与包内布局；工具索引 |
| [docs/asset-store.md](asset-store.md) | **资产存储与去重**：不可变 release 树 + 内容寻址对象库（硬链接）、跨版本/跨 dataset 去重实测、迁移/adopt/GC/备份契约 |
| [docs/client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) | **客户端研发 / 科技树 / 装备-消耗品系统事实总集**（WotbTools 复刻证据基线）：数据源地图、模块 schema、`<unlocks>` 研发图全量、科技树坐标、Screens3 UI 数据契约、9 槽装备骨架与 24 件全表、消耗品/补给过滤器与效果、参数键与已证公式；含 fail-closed 边界与未决项 |
| [docs/wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) | **WotbTools 复刻实施方案与落地记录**（2026-10-27 裁定后范围）：单一整合配置界面（模块/装备/消耗品补给选择，BlitzKit 布局同构），与装甲查看器模型及百科数值联动；**不做**研发/购买/科技树/分入口；数据源铁律（客户端解析权威 / BlitzKit 备用+公式参照，隐蔽加成按客户端）、`data/research/` 导出契约、计算层规格、联动契约（configIndex/delta/URL）、已知偏差表、P0–P4 分期与测试门禁；§12 实现状态与实现期口径 |
| [docs/decoupling-status.md](decoupling-status.md) | 解耦现状（BlitzKit → 本机客户端自产，已全量完成）：已定案差异清单、封面图与命名域细节、对外沟通材料 |
| [docs/local-model-export.md](local-model-export.md) | 坦克模型本机自产管线：实现铁律（违反会静默出错）、贴图语义口径与通道搬迁、与 BlitzKit 的逐维度对照结论 |
| [docs/map-render-align-audit.md](map-render-align-audit.md) | 地图渲染 × 客户端**差异总账**（36 图普查 40 条逐项现役状态）；**未落地项以此文为准**；光照可行性报告删档后的未定项收编于其 §五 |
| [docs/map-quality-enhancement-plan.md](map-quality-enhancement-plan.md) | 地图画质增强计划：水面/阴影/大气/植被/贴花/后期的客户端依据、实施边界与逐项状态 |

## 档案（已执行完毕 / 报告留档）

| 文档 | 状态 |
|---|---|
| [docs/map-lighting-plan.md](map-lighting-plan.md) | 光照实施设计：期 0–2 主体已落地（逐图光照/光照图/IBL）；剩余项见该文与 map-render-align-audit |

> 早期可行性报告（pb 本地提取、GLB 本地导出、地图光照、履带印）与 vue-migration-plan
> 已于 2026-10-29 删档：结论均已并入上列活文档（data-inventory / game-data-sources /
> local-model-export / map-render-align-audit），原文见 git 历史。

> `docs/mobile_plan.md` 及移动端（`mobile/` Tauri 壳、`mobile_assets/` 随包资产）已随
> Android 分发形态一同移除（详见 [README §与 WotbTools 的关系](../README.md)）。

## 当前状态

### 版本与发行

- 版本源 = `Cargo.toml` 的 `[workspace.metadata.release].version`（现值 **v0.5.4**）。
  该值变更合并到 `main` 后，Release workflow 自动测试、构建、创建 `v<version>` tag
  并发布 `wotb-replay-wasm-v<version>.zip`；发布策略与 Android 同步规则见
  [AGENTS.md](../AGENTS.md)。
- 消费方式：WotbTools 经 `deploy/agent/source.json` 按 commit + sha256 锁定 WASM，
  pin bump 时重生成 AI 投影 golden（provenance 字段变化；**行为变化才动字段值**）。
- 面向消费方的版本记录（v0.3.4 起）：

| 版本 | 内容 |
|---|---|
| v0.5.4 | **战场快捷标记（additive）**：Playback 新增 `markers[]`——Avatar method 0x2e 解码 `{t, entity_id, account_id, marker_type, at?, target_eid?}`。形状门禁：args = `[entity_id u32][account_id u32][0 u32][len u8][protobuf]`，len 恰好吃满；protobuf 顶层恰一个字段（字段号=标记类型，wire2）。已证语义：type 1=`moving_here`（嵌套三轴世界坐标）、4=`attack`（target_eid）、5=`ally_retreat`（target_eid）；未观测类型只保留 `marker_type`（禁猜）。证据：2026-10-24 BZT-70 场 0x2e 两条（t=47.72 type1 / t=71.83 type5）与战斗日志 “Moving here” / “Let's fall back!” 逐条对应；15 场语料共 15 条类型分布 1/4/5，形状 15/15 一致。发送者身份取 args 内 entity_id（不是信封 Avatar eid）。契约 additive：旧消费方零扰动；WotbTools 事件流据此补全地图标记行。证据见 [replay-chat-events.md](replay-chat-events.md) §2.4。 |
| v0.5.3 | **快捷指令语义闭合（additive）**：`chat_events[].command_name`——cmdId→语义名表从**客户端可执行文件**注册块闭合（wotblitz.exe 11.21.0，`0x1308613..0x130947d` 逐项解码；22..29 与 52..62 共 19 项，含 help_me/attack/positive/attention_to_cell/attack_enemy/moving_here/ally_attack 等），并以语料交叉核验字段语义（`attack_enemy` 的 payload=accountId、`attention_to_cell` 的 payload=扇区号）。未映射 id 省略 `command_name`（保留 raw，fail-closed）。契约 additive：旧消费方零扰动；消费方 WotbTools 事件流据此显示指令内容与目标玩家/扇区。证据表见 [replay-chat-events.md](replay-chat-events.md) §2.3。 |
| v0.5.2 | **掉血事件（additive，blitzinfo ev-damage 等价物）**：Playback 新增 `damage_events[]`——method1 血量链投影为逐次掉血事件 `{t, victim_eid, damage, hp, source_eid, cause}`。`damage = prev_hp − hp`（prev 由 type=5 满血/首见锚点或上一事件给出；无基线不猜，damage=0 = 该事件未掉血，如治疗/复位）；`source_eid`/`cause` 与 kills 同域（0=炮弹 1=火焰 2=撞击 3=世界 5=溺水）。同刻多次命中可能被服务器血量快照折叠为单条（协议事实，不拆分）。消费方 WotbTools 事件流据其展示「谁对谁造成多少」（与 fire/blocked/ricochet/damage/kill/capture 六类对齐）。契约 additive：旧消费方零扰动。 |
| v0.5.1 | **聊天全类型 + 逐模块损伤（additive）**：①Playback 新增 `chat_events`（Avatar method 0x2f 全类型 pickle 解码：code 1=聊天正文〔sender=前缀名、text=pickle 串〕／code 20=快捷指令〔cmd/target 原样透传〕／code 0/2=成员进出／code 7=频道建立／其余 raw 透传；判据 = 15 场跟踪语料 305 条动作事件，逐类与实战语义吻合，正文样例逐字节锁定）；②新增 `module_damage_events`（method38 组件 token 逐模块：victim/组件/rawState，rawState 0=无新负面 1=受损 2=critical，token 31..43）。**语义修正**：此前 v0.5.0 把 0x2b 文本当聊天——现保留原字段但明确其另域（u64=频道句柄）；真正战斗聊天正文在 0x2f。契约 additive（旧消费方零扰动）；消费方 WotbTools 事件流据 chat_events/module_damage_events 合并展示。证据与语义表见 [replay-chat-events.md](replay-chat-events.md)。 |
| v0.5.0 | **回放聊天域（additive）：频道表 + 聊天文本 + 单发通知**：Playback 切面新增 `chat_channels`（Avatar method 0x2f，BigWorld pickle 协议 2 观测子集栈机，`#chat:channels/battle/common`/`team` 两频道：id/dbID/owner/flags/isSystem/isReadOnly/isSecured）、`chat_messages`（Avatar method 0x2b，形状门禁 `[tag u8][seq u64][len u8][UTF-8×len]`，`tag`/`seq` 原样透传未定语义）、`notifications`（Avatar method 0x12，形状 `[subject u32][code u16][00×6]`，`code` 语义未定原样透传）。**fail-closed**：形状门禁不过的包整包跳过（未知 pickle 操作码/缺必备键/长度不符/非 UTF-8），语料外回放零扰动。证据与单样本 provenance 见 [replay-chat-events.md](replay-chat-events.md)：15/15 跟踪语料频道表形状一致、0x2b 当前语料仅 1 条（中文客户端）、0x12 54 条形状一致；blitzinfo 同域交叉验证（其核心含 chat/text、marker/markerType 事件族，Avatar 方法 ≥0x2b 进聊天族）。已知未解：快捷指令 marker 的包级定位（blitzinfo 白名单 {1,6,9,10,15,18,26} 已知但本语料 0 样本，未实现）、0x2f 44B 前缀、聊天 `tag`/`seq`、通知 `code` 语义。**消费方**：WotbTools pin bump 后事件流合并三键；旧消费方零扰动（additive 缺省省略）。 |
| v0.4.23 | **俯仰解码接入装备 122（解析器行为修正 + additive）**：3D 回放 `vehicles[].gun_pitch` 与射击复现 `shooter_gun_pitch` / `target_gun_pitch` / 两侧时间线按同 eid 的 Type5 `0B` 配件串叠加「改进型垂直稳定器」(122) 的 +4°仰 / +3°俯；基础与 front/back 扇区同增益，`transition` 不变。`VehicleEquipment` additive `improved_pitch_limits`（仅 true 序列化）。无 122 的场次输出逐位不变；当前 12 辆可用车（11 辆 `AlternatePitchGrouserPreset` + Rinoceronte 的 `DrumGunPitchLimitsPreset`）。数据锚定测试锁定 `devices.json` id=122 数值并断言只有 122 声明俯仰增量。WotbTools 装甲查看器配套接入手动钳制；pin bump 后重生成 AI projection golden（provenance 必变，若 fixture 含 122 车则 pitch 值变化属预期）。 |
| v0.4.22 | **作者当前弹种时间线（additive）+ 接收突发与补给线修正**：①playback 切面新增 `author_shell_timeline`（method 0x07 确认流，折叠重复值，按作者首次死亡截断，语义证据见总集 §3.5），供 WotbTools 3D 回放开镜穿深着色；②全车辆 type=10 + prop2 接收突发时间轴重建；③补给线码受控实验纠正与系别族字段 `family`。②③改变解析输出，下游换 pin 时要重审 golden。 |
| v0.4.21 | **录像者相机轻量能力（additive）**：新增第 6 个独立 WASM 入口 `parseRecorderCamera(bytes)`，输出 Type39 瞄准关键帧、Type23 模式、Type31 缩放、method36 bloom 与 `BackwardZoom`；协议形状不符时返回 `null`。证据：46 份本地回放（11.18 / 11.19 / 11.20）零误拒，Type23/31 计数与独立分帧脚本一致；最大 JSON 约 560 KiB，解析约 40 ms。波及面：仅新增入口，现有五个入口输出不变；`collect_aim_snapshots` 与作者身份解析为无行为变化的抽取。 |
| v0.4.20 | **射击提取链单次扫描收口 + 退化兜底 fail-visible 化（内部性能 + 错误面）**：①一次共享扫描三路提取（`extract_shot_bundle_auto_with_limits`：作者严格/他人宽松/未归属命中），`parseShotReplays` 的包流扫描 3→1、CLI diagnose 2→1；②他人宽松路径 `Result` 化——数据缺失照旧 `skipped_*` 计数，仅内部不变量破坏（非续段 + 有终点发射缺少 `notice_windows` 窗口）上抛 Err，WASM 输出 `others?`/`others_error?` 互斥键（与 `author_path="error"` 同款 fail-visible）；③`limitsJson`/`shellsJson` **非空但非法**的注入 JSON → 整体 Err（静默当空表会让俯仰/弹种无声降级且无逐发标记可查；`tankNamesJson` 是展示串，仍按未注入）；④supremacy `base_index>3` 直构输入 panic（wire 收集器已过滤，静默 continue 会让基地时间线缺段无痕迹）。性能（输出逐位不变）：`CombatTimeline::from_parts` 复用共享扫描产物（scan 少 3 次全包流遍历）、`ReplayParser::parse_file` 单次读盘（批量扫描 IO 减半）、anchors 段定位/侧倾插值二分化（≈80k 次调用热路径 O(n)→O(log n)）、`ShellKindTable::shared()` 进程级缓存。证据：全 workspace 测试 + clippy 0；射击/回放/AI 切面单测零变化。**消费方**：WotbTools 读 `others` 前先判 `others_error`；注入表组装不变；pin bump 后重生成 AI 投影 golden（预期仅 provenance）。详见本页 2026-10-31 节与 WotbTools `contracts/agent/replay-facets-v2.md` §5。 |
| v0.4.19 | **消耗品线码 0x3F 闭合并补发**（additive）：`0x3F` = `SHELL_RELOAD_BOOST`（客户端 `newAutoloader`：dur 20s / cd 65s）。证据：M-VI-Yoh（弹夹重坦）slot0 激活 20.0s、冷却 55.555 = 65 × 0.8547（装备 101 冷却缩短），为目录唯一 dur20/cd65 条目；同场 0x3D/0x3E/0x42 已在改进消耗品块内闭合。**消费方**：WotbTools pin bump 后 HUD 用 `reload.webp` 显示该消耗品；未知线码一律不渲染徽标（fail-closed）。**覆盖核对**：客户端 11.21.0 目录 common（可装配）消耗品 13 件与 13 个线码一一对应、0 缺口；其余 51 条为特殊模式专属（bossmode/hellgames/madgames/gravitizing/prototypes/lunar），仅 `0x67` gravityJump 已闭合，未观测线码继续 fail-closed。 |
| v0.4.18 | **战斗装载与消耗品状态闭合（additive）**：①Type5 loadout 解码 3 消耗品 + 0..3 给养 + 模式额外能力 + 9 槽配件；`0A` 描述符按 `payload f32 -1.0` 分流给养，GravityMode 7 条布局能力单列；`vehicles[].loadout`、`equipment_count/ids`、`ConsumableTransition.logical_item_id`。②**本批语料内**全部观测 wireCode 闭合（26 场；语料外 `0x3F` 由 v0.4.19 补入，见上行）：`0x67`=`gravityJump`/Thruster、`0xA9`=`DYNAMIC_ARMOUR_SYSTEM`、欧系/瑞典/捷克/波兰食物块 `0x46..0x4D` 与 `provisions.pb` id 103..110 逐项相差 33（`0x4A`=Goulash/LARGE；纠正 WotbTools `0x48`/`0x49` 互换推断）。③消耗品状态：`state_name`、`duration_s`、`ends_at`（剩余 `clamp(ends_at−t,0,duration_s)`）、`ever_activated`、`slot`；Type32 给养注册原样透传（v0.4.17 首版曾剔除，v0.4.18 恢复；消费方按 slot 过滤）。**消费方**：WotbTools pin bump 后改读 `loadout`/新字段，在 2D/3D HUD 血量条旁显示定时消耗品图标 + 剩余时间环；旧 6 条样本 `loadout_items`/`equipment` 逐字节不变。证据：26 个回放 0 UNKNOWN；J39 定时/瞬发/重力跳冷却闭合；全量 core/workspace 测试 + clippy。 |
| v0.4.17 | 同批首版（战斗装载/消耗品状态）；Type32 给养注册被误剔除，由 v0.4.18 恢复透传。 |
| v0.4.16 | **命中通知归属：时钟容差 → 弹着区间顺序（解析器行为修正）**：method8 / type=32 都没有 shotId（P2 探针 0/457、0/2729），改用**同射手 `[本发弹着, 下一发弹着)` 区间**归属（`notice_windows`，零时钟容差）——旧 `|t−end_time|≤0.05s` 窗小于 10Hz 包钟量子（≈81ms），一次 tick 抖动就把命中通知判成“未转发”（20261029 HE 样本 +0.0811s：`hit_token/segment/game_hit_result` 全丢 → 前端退回弹道弦，82.12°/73.0mm 判穿；服务器段 83.76°/92.0mm 不穿 → 287 溅射，判定结论相反）。哈希令牌降级为 method8↔type=32 的同事件连接；段包未转发/履带命中不发族包时由 method8 兜底，不再整发 fail。**additive**：`shots[].hits[]`（一发多 victim / 多次装甲交互全保留，主目标在首位；额外受击者须与主事件同服务器批次）与 `shot_replays_json.unattached_hits[]`（对应射击未录入的命中事件：射手/受击者/时刻/伤害/结果/cmpIndex/令牌 + segment/shell_id/armor_group/hit_triangle + 受击者位姿与炮塔角——射击复现所需最小集，射击方姿态非必要）。证据：14 场语料 573 发逐发对拍，27 发语义变化全部为增益（26 发他人射击由无目标→服务器真值，受击者距终点 ≤13m；1 发作者同 bug），8 条 unattached 显式输出，0 解析失败；5 条新单测。**消费方**：additive 缺省即旧行为；`hit_token/game_hit_result` 覆盖上升 → WotbTools pin bump 后重生成 AI 投影 golden。详见本页 §命中通知归属（2026-10-29）。 |
| v0.4.15 | **录像者初始世界位姿轻量能力（additive）**：新增第 5 个独立 WASM 入口 `parseAuthorInitialPosition(bytes)` → `{author_eid, clock, position}` 或 `null`。只读 meta + battle_results 解析作者身份，随后定向扫描 type=10（`eid==author_eid`、`payload>=48B`、`parent==0`、位置/时钟 finite），取 replay clock 最小的世界观测；**不构建 ReplayModel / PlaybackData / AiReviewFacet**，不读地图语义、不物化时间线。身份解析与 `ReplayModel::scan` 共用 comp `account_id` 精确匹配 → Type5 昵称回退（SSOT）；type=10 解码复用共享 `decode_st10_sample`（不新增 decoder）。输出原样 replay 世界坐标（`x/z` 水平、`y` 高程），NORTH/SOUTH/出生侧分类留给消费方。证据：真实夹具 `2.wotbreplay` 锁定 author_eid/clock/坐标并与同场 Type5 战斗车辆物化位姿跨源核对 <0.05m；去掉 battle_results 的副本（meta 昵称回退）仍返回同一位姿；全部夹具 finite 且 <0.1m；WASM shape / `null` / Result 边界 smoke。**兼容面**：`parseResult` 不读包流、输出零变化；Playback 切面全部夹具逐字节不变；AI 切面仅同刻事件顺序（既有 HashMap 顺序非确定）无语义差异。契约见 [author-initial-position.md](author-initial-position.md)。 |
| v0.4.14 | **血量链死亡证据与显示去重分离（v0.4.13 的复审缺陷）**：v0.4.13 把 `zero_hits`（method1 归零事件的凶手/死因登记）放在显示链相邻同值去重之后——终态快照（0/0xFFFD/0xFFFE/0xFFFF，隐藏段死亡后残骸重入）先到时，随后（或同钟）的 method1 归零被相邻去重吞掉，死亡归属退化 `0/255` 甚至消失（存在 prop1 时）。现改为**归零是否立死看上一条 method1 更新的值**（同值归零 = 同一次死亡的 overkill 重复，不重复立死），与夹在中间的快照无关；显示链行为与 v0.4.13 逐位一致，仅死亡归属修正。**消费方**：`death_t`/`killer_eid`/`cause` 对「隐藏段死亡 + 残骸重入」场景恢复 method1 归属；切面 v2 形状不变，AI 投影 golden 预期仅 provenance 变化。证据：WotbTools #767 复审 P2-2 反例 + 回归 `hp_series_zero_hit_survives_terminal_snapshot_adjacency`（双向 + overkill 重复归零仍单条；6 合成单测 + 13 样本探针 0 脱节 + clippy 零警告）。 |
| v0.4.13 | **血量链合并顺序修正（v0.4.12 的复审缺陷）**：v0.4.12 的实现先对 method1 做相邻同值去重、再把重入快照插回——快照夹在两条同值 method1 之间时（隐藏段死亡无 method1 归零 + 复活回满血再受击、值恰同受击前，复活语义可达），后一条真实受击被吞（`t` 之后 `hpAt` 读到旧值，伤害飘字同源受累）。现改为**全部血量证据（种子 + method1 + 重入快照）统一按时间合并（同钟快照在前 = 客户端物化先于属性更新）、最后做一次相邻同值去重**；`zero_hits` 登记移入最终去重（幸存归零才立死，逐位等价）。**消费方**：普通回放与 v0.4.12 输出逐位一致，仅复活/同值边界修正；切面 v2 形状不变，AI 投影 golden 预期仅 provenance 变化。证据：WotbTools #767 复审 P2 反例 + 回归 `hp_series_snapshot_between_equal_method1_values_keeps_latter`（5 合成单测 + 13 样本探针 0 脱节 + clippy 零警告）。 |
| v0.4.12 | **隐藏段（盲炮）掉血在二次点亮兑现（血量链修正）**：重入 Type5 物化快照的当前血量（`AoiPresence.hp_raw`，offset51 重广播语义）并入血量链 `hp_series`——Type4 隐藏段零更新（type=7/8/10 全断）、method1 只覆盖在场段，此前丢视野期间的掉血在二次点亮后链上无体现、直到下一次受击才被动修正（J20 实测 CN_LEVITHAN 在场末 1192 → 重入快照 348，缺 844 点）。现按在场段逐段在 `t_in` 落台阶，与客户端 `onEnterAoI` 物化时 HP 条直接跳到快照值同构；哨兵族钳 0 与 method1 显示口径同判，首段与 seed 同包同值去重还原（无隐藏段变化的既有回放零扰动），无锚点实体以首个带血量快照为链起点；凶手归属 fail-closed 不做（隐藏段无 method1 来源）。**消费方**：`vehicles[].hp` 在有隐藏段掉血的车辆上新增台阶点——WotbTools 伤害飘字由血量链差分推导（`buildTransientSources`），随 pin bump 自动在二次点亮显示该次掉血；切面 v2 形状不变，AI 投影 golden 预期仅 provenance 变化。证据与验证（4 合成单测 + 13 样本探针 1→0）见本文件 2026-10-26 条目与 [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §五。合并顺序缺陷由 **v0.4.13** 修正。 |
| v0.4.10 | **车辆集合判据修正 + 装甲厚度序列化精度**：①`vehicles[]` 入选改为 **Type5 class=2 实体类型 ∧ 结算花名册联表成功 ∧ 有 type=10 位姿**，删除 `st10 ∧ prop2` 双流交集、20 采样阈值与 prop2 退化分支——修复炮塔全程不转的敌方车辆整条丢失（2026-10-19 训练房 SU-130PM 样本，709 条 type=10、0 条 prop2），同时排除相机/区域可破坏物/炮塔残骸与未进结算花名册的观察者/中途离开实体。影响面：`vehicles[]`、`visibility[]`、时间轴 `meta.t_start/samples/duration`、`shots[]` 联表兜底；切面 v2 形状不变，WotbTools 随 pin bump 直接受益。②`tank/{id}.json` 的 plate/track 厚度序列化从 0.1mm 改为 0.01mm，保留 6.35 等真实板值（旧口径生成 6.3，HE/判定少 0.05mm）；738 辆数据重生成、manifest 刷新，8 个字节变化的 tank JSON 已差分同步 COS（730 个按 sha256 跳过）。消费方随 pin bump 重生成 AI 投影 golden：车辆集合修复带来的字段值变化属预期。 |
| v0.4.9 | **血量终态分类字段（additive）**：`AiReviewFacet` 的 `damage`（method1）与 `health`（prop3）事件新增 `hp_state`（`current`/`zero`/`terminal`，**恒在场**）——血量 u16 的**唯一权威分类**（规则 = `hp_terminal_normalized`，int16 ≤ 0 全域；实测终态族 0xFFFF/0xFFFE/0xFFFD，禁按分布裁剪），消费方判死亡面读它、禁自行解释 `hp_raw`。动因：消费方 canonical 只认 {0x0000, 0xFFFD}，−1/−2 档的弹药架殉爆被判成存活（血量冻在最后正值、3D 装填条继续外播；实例 1910 局 Intotherainy `0xFFFE`）。**消费方适配**：字段 additive、旧产物缺省即旧行为；**要覆盖 −1/−2 档死亡必须消费 `hp_state`**（缺省路径保持 legacy 分类——仅 {0x0000, 0xFFFD} 终态，禁在缺省上放宽）；pin bump 后 AI 投影 golden 预期仅 provenance 变化（新字段不进投影产物）。`PlaybackData` v2 / `AiReviewFacet` v1 形状不变。裁决与迁移清单见 [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §七。 |
| v0.4.8 | **复活模式生命轨道（additive）+ method8 结算伤害直读 + 伤害归属确定性化 + 争霸残留占领清理**：①`VehicleTrack` 新增 `death_times`（**≥2 死才输出**）与 `resurrection_times`（**非空才输出**）——复活模式（爆燃等）同 eid 死而复生不再被判终态；普通回放 JSON 零扰动，消费方按"字段缺省 = 死亡终态"处理即行为逐位不变。②`shots[]` 伤害改**直读服务器结算值**（method8 直击通知尾部 `[u16 伤害][u8 状态]`；状态 ≠0 才已结算、overkill 已封顶），作者/他人两路径同优先，HP 链降级为无结算值时的兜底；22 场对账仅 3 处变化且全部为修正。③**伤害归属确定性化**：逐事件采样（删除"同钟异值整组丢弃"）+ method8 命中时钟精确配对，配不上 → 0 + `dmg_unattributed`（fail-closed）；22 场仅 5 发变化、全部对账。④已归属基地的占领中断后**清空残留进度**（保留归属；新增合成回归与公开契约）。⑤clippy `-D warnings` 清零（纯机械等价替换）。**消费方注意**：`shots[]` 的数值/归属与 HP 链兜底路径有可见变化（皆 bug 修正），WotbTools 随 pin bump 须重生成 golden 并逐条归因（复活字段则无需适配，缺省即旧行为）。切面 v2 形状未变。**附带（工具/资产面，非 WASM 行为）**：2D 战术底图改 pack `ground.webp` 派生 + COS `map2d/` 免发版通道（索引 schemaVersion 2 带世界框/取向几何契约）+ 客户端 HUD 小地图取景实测记录。 |
| v0.4.7 | **独立炮塔回放轨道（additive）**：`detached_turrets`——class-8 初始化关联车辆，输出 AoI 区间与 raw 三轴关键帧（同刻移动收敛为最后接收帧，未知布局/身份冲突/非有限位姿 fail-closed）。附带：共享 st10/prop2 排序统一 `total_cmp`（NaN clock 不再 panic）；`packet_histogram` 键口径订正为包类型（仓内无消费方）。切面 v2 不变，消费方零适配。 |
| v0.4.6 | **动态装甲状态载体重定位（数值语义订正）+ 穿深距离衰减 + 顶层弹表单权威化**：①`armorsStates` 真实载体 = **propID 16**（载荷 `[u8 n][n×u32 描述符]`，bit16=激活态；初态经 type=5 create 表物化）——字段名与形状不变，`armor_states` / `shots[].target_armor_state` 对动态车自本版起可信；②`PenetrationRequest` additive `distance_m`/`penetration_far`，d>100m 线性衰减到 far（HE 豁免；对齐客户端 0x719740）；③`tank/{id}.json` 顶层 `shells` 改为直接引用末档配置弹表同一份 JSON（结构性单源化，杜绝重抄漏字段）。数据面 735 辆重生成随包同步；WotbTools 随 pin bump 重生成 golden（仅 provenance 变化）。 |
| v0.4.5 | **动态装甲状态时间轴（additive）**：`PlaybackData.armor_states` / `AiReviewFacet.armor_states`（列式轨道，空则整字段省略）+ `shots[].target_armor_state`（弹着时刻状态号，skip-when-none）；数据面 `data/armor_states.json`（6 车 12 态，`<armorsStatesController>` 声明 = 状态语义权威源）。**数值语义以 v0.4.6 为准**（本版载体判定已被证伪）。 |
| v0.4.4 | **作者车接收突发时间轴重建（解析器）+ 履带印数据面（tread/）**：①包头 clock 是录制端到达时间，网络突发把同车多个 type=10 压成同一时间戳——现对**作者车**按标称 10 Hz 重建时间轴（`filter::respace_same_clock_bursts`，越界回填整段放弃），**远程车保持原样**；消费方零适配（仅作者车位姿数值更平滑，golden 若有对应差异属预期）。②包内 `tread/`：全车产 `tread/<id>.json`（authored 参数或国别主贴图回落）+ 13 张贴图 + `textures.json` alpha 归一化表。 |
| v0.4.3 | **弹种识别补齐 + 顶层弹表判定输入（数据面）**：①Type5 配件串改**变长解析**（`0B <n>`+nB，n=1..=9，空槽省略）——修复不满 9 件玩家 loadout 整条被丢弃；②**弹种指纹回填**（`method29 args[8]` 弹种编码，同场同射手自校准、弹速去重）——`cmpIndex=0` 命中游戏不发 26/27B 段包时回填 `shell_id`；`ShotQuality` additive 新增 `shell_from_launch_code`/`shell_from_velocity`；③顶层弹表补 `caliber`/`normalization`/`ricochet`（2079/2079），车级 `caliber` 改取顶级炮弹径。切面契约未变。 |
| v0.4.2 | **无炮塔流回放放行 + 光照/IBL 资产**：①`prop2`（type=7 炮塔流）全局缺失时车辆筛选退化为仅 type=10（修复此类回放整场拒开；仍 fail-closed）；②资产面：逐图 `lighting.json`（太阳方向/色/强度、环境色、雾原始块）与 `ibl.webp`（逐图等距柱状环境反射）随包；extras 贴图解（光照图/贴花/水面/细节等）随后续版本持续收编。切面契约未变。 |
| v0.4.1 | **数据面与资产管线修正 + 弹种权威化**：地图几何改文件内 authored 法线；PVR3 单通道 L8/A8 解码补全；`PenetrationRequest` additive `shell_type_id`、`tank/{id}.json` additive `type_id`——弹种判定改走 field9（客户端 `<kind>` 枚举，4 值闭集），icon 词表降级为回退；DVPL 解压分配上限 512 MiB。资产面随全量重导同步 COS。切面契约未变。 |
| v0.4.0 | **回放解析确定性收口（语义/契约变更，消费方需 v0.4.0 适配——WotbTools PR #555 已同步）**：`damage_received` 无证据 = `null`（≠0）；击杀原因未知 = 255 哨兵；`infer_shots` 推断路径删除；`shots_from_loose_path` additive provenance；ARENA_INFO comp blob 全玩家提取（`turret_local`/`gun_local` 覆盖率 1/N → N/N）；遗留 #7–#12 清零（HP seed 分级、昵称窗、白名单 masked 匹配、令牌优先等）；type=28 槽位兜底 fail-closed。 |
| v0.3.15 | **实际搭载配置透出 + AoI 重入段化滤波**：`vehicles[]` additive `config_idx`（comp blob 证据链钉定的配置下标）/`burst_size`（弹容原值——**装填条弹容 N 的唯一权威 = 实际搭载配置**，禁跨配置取最大/剩余弹数推断）/`turret_local`+`gun_local`；位置滤波器按 AoI 在场段独立实例化（客户端 `onEnterAoI → setFilterOnEntity()` 同构），`visibility[]` additive `pose`（段首物化快照种子）⇒ 重入车辆 `pos/hull_yaw/pose_kf` 与炮口锚点数值修正，消费端零改动。 |
| v0.3.14 | type=5 昵称去掉 30 字节上限（长度域放宽到 u8 全域 `1..=255`，保留 len==0 拒绝 + UTF-8/控制字符校验）——修超长全角昵称导致阵营/车型联表失败。纯解码修复。 |
| v0.3.13 | **渲染位姿关键帧折线 + 弹道折线**：`vehicles[].pose_kf`（additive；贪心走廊拟合，消费端线性插值即复现客户端滤波器画面，修 0.1s 网格混叠顿挫）；`shots[].via`/`leg_secs`（跳弹/穿透续段折线，`flight_secs`/`end_time` 与之同刻闭合，归属 = (shooter, shotId) 链 + method20 配对，无相关性匹配）。 |
| v0.3.12 | **可破坏地形事件切面**：`destructible_areas`（区域实体锚点）与 `destructible_events`（时刻/类别/槽位/倒向；槽位与区域格子联表 = 唯一物体寻址）；配套资产管线（36 图清单 + lka serverId、scenery GLB 的 D_ 损毁态网格）；场景变体组打标（`mdVariant`/`variantByMapId`，消费端按对局 map_id 剔除非本组节点）。 |
| v0.3.11 | 基地占领中断归零（proto3 零值省略判据）+ 单基地存在性补正（目标族出现即真）；删除 `aim_frames`（零消费方，占回放 JSON 57.6%；原始 type39 帧保留给射击复现，`PlaybackData.version` 保持 2）；`vehicles[].hull_roll`（additive）。 |
| v0.3.10 | 射击复现多 interaction 关联修复：`unique shotId = 一次开火 = 一个 Shot`；优先 `method8.hash6 ↔ type32.hash6` 令牌关联，证据不足 fail-fast。 |
| v0.3.9 | 装填数据补齐：`reloads` 相位语义定稿（m0x30 subtype 15/16/17）+ additive `reload_effective`（0x23 = 当前生效完整装填配置时长）。 |
| v0.3.8 | `roster_complete`（结算阵容与战绩账号集合一致性门禁）与 `author_vehicle_codename`。 |
| v0.3.7 | 原始未滤波位姿（type=10 `poses`）与炮塔观测（prop2 `turrets`）——切面 0.1s 网格是渲染滤波输出，不能当位置证据。 |
| v0.3.6 | prop3 血量属性广播（录像者自身血量的唯一来源，与 method1 非镜像）。 |
| v0.3.5 | 原始 HP 证据 `Damage.hp_raw`（未钳制 u16，区分零血与终态未知）与 AoI 开段物化 HP；method8 原始命中通知（全变体、不分类）。 |
| v0.3.4 | 包流自行分帧（不再依赖 crate 对 payload 的反序列化——单个 pickle 形状偏差不再让整场失败）。 |

### 全仓文档/脚本勘误清理（2026-11-19，docs 勘误 + tools 零行为清理）

**起因**：全面审查（docs 19 篇 + tools/scripts 引用普查 + Rust/CI 核对）发现的过时/冗余集中清理；
本条同 commit 落地全部勘误（文档随变更同 commit）。

**文档勘误**：
- **撤销线码映射的残留副本清除（最重要）**：`回放与射击逆向总集.md` §2.6、
  `replay-contract-v2-supremacy-type39.md` §10、`client-research-tech-tree-loadout.md` §6.4
  仍复述已被 2026-10-31 受控实验证伪撤销的「103..110 逐项 −33」外推及对 WotbTools
  `0x48/0x49` 的"纠正"（与该裁决正面冲突）。三处统一改为逐码独立取证口径，指向
  `wotbtools-cross-reference.md` §二（单一维护点，不再三处复制）。
- **聊天域收录进权威总集**：总集 §三/§4.2/§6.2 的 `onChatAction`/`ChatActionData`
  "未解析/未解码"表述更新为已解码（v0.5.0–v0.5.4，`combat/chat.rs`/`markers.rs`，
  指向专文 replay-chat-events.md）；总集 7 处 `combat.rs` 指称按现役模块改写
  （events/arena/collect）。
- **数字漂移修正**：data-inventory 2D 底图 29→43 张（两处；`release/2d-basemaps`/`map2d`
  实测 43 webp、合计 31.49 MiB）；"线上当前"release 统一到现行事实（default =
  `11.21.0_1-20261114-r1`，公网 version.json 实测 content_digest `98946fac…`；超测 =
  `t11r3-20261114-r7-ballistics`，6133 件 / 4530.3 MB）；v0.4.19 括号值删除（版本单一源）；
  game-data-sources §2.7"现役 r3"与 2026-11-13"当前 release"块标注已被 §5.2 最新块取代；
  map-render-align-audit §三标题 33→40 条；architecture-debt combat 八→十一子模块
  （补 chat/markers/nickname）；research-loadout-plan §12.1 123→132 文件（meta.json
  131 产物条目实测）+ 重复编号 21→22；本页文档索引表补 replay-chat-events.md 与
  map-quality-enhancement-plan.md 两行；map-quality-enhancement-plan 头部
  "PLAN ONLY——未开始实现"改为逐项状态（W1/W3/G1/P1 已落地 2026-11-17、L2 已撤回，
  与正文自洽）；cross-reference ReplayDataset 路径补 crates/ 前缀。

**tools 清理（零/增强行为，均有测试）**：
- 删 `tools/bake_ground_roofs.py`（488 行，2026-10-07 单日 CPU 俯视烘焙脚本；已被
  WotbTools GPU 烘焙管线取代、全仓无引用、直接写 ground.webp 且不写 `ground=true`
  世代元数据——与世代护栏体系不兼容；git 历史可找回）。
- `extract_armor_states.py` DVPL 解码收敛到 canonical `wotb_sc2.decode_dvpl`：原手写解码
  跳过 CRC32 且引入 python-lz4 外部依赖；canonical 版与 Rust `dvpl.rs` 同口径
  fail-closed（CRC/packed-size/unpacked-size 逐项核对）。仅当历史文件 CRC 不符时结论
  改变——同一批客户端文件在生产链路上一直被 Rust 强制 CRC 通过，无实际影响面。
- `export_augment_icons.py` 修复 `wotb_sc2` 导入链：脚本原只把 `tools/` 加入 sys.path，
  而 `wotb_sc2` 在 `tools/wotbtools/`，现布局下 `_dvpl_decode` 调用会 ModuleNotFoundError
  （潜因 wotb_sc2 迁包后未复跑）；同一修复删除直通包装、改为模块级 import。
  行为变化 = 修复不可用路径。
- `compare_vehicle_data.py` 清理恒假死条件（`t[0] if False else rr.varint()` →
  `rr.varint()`，纯 dead code）。

**验证**：py_compile + 模块导入 PASS（两工具 `decode_dvpl` 均解析到 `wotb_sc2`）；
`test_dvpl_decode`(13)/`test_export_augment_icons`/`test_apply_data_version`/
`test_asset_release`(16)/`test_asset_store`(9)/`test_plan_data_version`/
`test_check_wg_update`(5) 全 PASS。**波及面**：纯文档勘误（无代码行为面）+ 上述 3 个
工具；`armor_states.json` 需下次重跑提取链时才受 CRC 增强影响。

**补充（同日，遗留事项落地）**：
- **`test_2d_basemap_geometry.py` 两处 `== 29` 常量 → 43**：2026-11-01 全量枚举后测试
  常量未跟上（根注册表 `map_index.json` 55 key 实测**全覆盖** map2d 43 key，数据面无漂移，
  纯测试常量过时）。修正后第一/二项恢复通过；第三项暴露**本地真实混合代**——staging
  交接件 `map2d-source.json`（2026-11-17 代）vs pack `map2d/index.json`（2026-11-06 代），
  归属下次重打包全链消化（同本地 pack 磁盘 6045 件 vs manifest 5965 条的混合态），测试
  不弱化。
- **ci.yml 新增 `python-tests` job**（ubuntu + pillow/numpy/imagecodecs，全量
  `tools/test_*.py` standalone 脚本逐个执行、断言失败即红）：数据/客户端/WotbTools
  检出依赖用例自带显式 skip，干净检出不假失败。两个 pre-existing 红同日判定后恢复
  （见下条"口径判定落地"）。
- **`upload_asset_pack_cos.py` 的 `qcloud_cos` 改惰性导入**：被测纯逻辑
  （`skip_decision`/`patch_manifest_entries`）无需 SDK 即可导入，CI/新机器不装
  `cos-python-sdk-v5` 也能跑其 8 个用例；真上传缺 SDK 时给可操作报错而非 ImportError。
- **CLI `--version` 由 build.rs 从 `[workspace.metadata.release].version` 注入**
  （`WOTB_AGENT_RELEASE_VERSION`；解析缺失 panic + `main.rs` `env!()` 双 fail-closed，
  `rerun-if-changed=Cargo.toml`）——实测输出 `wotb-agent 0.5.4`，替代脱节的 `0.1.0`；
  package version 本身不动（发布政策）。
- **口径判定落地（2026-11-19，两测试恢复）**：① `test_export_surface_flags`——真因是
  测试停在 W1 前的 7 键旧契约（工具输出 12 键、标量形状本就正确；此前只探到断言截断处
  而误述为"单元素列表 vs 标量"，实测共有键零差异），测试期望已补 W1 新增的 5 个
  HIGH/ULTRA 键（`reflectionDistortion`/`distortionFallSquareDist`/`inGlossiness`/
  `inSpecularity`/`reflectanceColor`）；② `test_research_techtree`——改为按
  `meta.previewGameVersion` 判别**双口径**：现役基线 304 节点/310 边且预览车不得出现，
  预览合并树 312/318 且 8 辆预览定义车在树上；新增 `tech_tree_extra.json`（预览坐标
  覆盖层）形状校验（缺失显式 skip）。两者已从 CI 排除清单移出，34 套恢复全量真跑。

**CI 首跑暴露的三处跨平台兼容（PR #79 修，同纪律）**：
- 依赖普查补齐：`numpy`（composite_overhead/export_map_glb/export_tank_glb 等模块级依赖，
  初版普查 grep 被 head 截断漏报）、`imagecodecs`（`wotb_cube.decode_dds_cube` 惰性导入，
  test_export_ibl 走到 cube 解码路径）——均入 `python-tests` 的 pip install。
- `test_export_tank_static_transform::test_integration_unaffected_tank_byte_identical`
  补缓存缺失护栏：`data/cache/models`（gitignored）缺失时显式 skip——与该测试末行
  `or not cache.is_dir()` 的既有意图一致，此前 `cache.iterdir()` 直接 FileNotFoundError。
- `extract_vehicles.Names._load_overlay` 跨平台展开 `%LOCALAPPDATA%`：`os.path.expandvars`
  在 POSIX 上不认 `%VAR%` 语法（CI/Linux 留成字面路径，覆盖层整体失效→dynloc 回退测试
  断言失败）；改为显式 replace + 环境变量缺失跳过。Windows 行为不变（本机全套测试复跑
  PASS）；`~/wotblitz/...` 两条目录项仍不经 expanduser（现状即死项，另立待办不混入）。

### 3D 回放炮声：客户端 Wwise 武器音效提取链（2026-11-14，数据面新增 + 工具）

**做了什么**：新增 `tools/export_gun_sounds.py` 与 `tools/export_gun_class.py`，把客户端内置
炮声接进 3D 回放资产面（消费实现与性能优化在 WotbTools 仓）。

**证据基础**（全部本机 Steam 客户端实测，细节见 [game-data-sources.md](game-data-sources.md) §2.8）：

- 事件闭集 = `SoundbanksInfo.json` 的 `play_wpn_{small,mid,main,large,huge,huge_extra,auto}_3p`
  （`MaxAttenuation=500 m`，Close/Mid/Far 三层，每层 3–5 变体）；
- 媒体在 `weapon.pck` / `weapon_basic.pck`（**AKPK 容器**，按 `bnkextr pck.bt` 契约解析，两 pck
  合计 181 个流式媒体），媒体编码 = RIFF/WAVE + Wwise Vorbis（`fmt` tag `0xFFFF`）→
  `vgmstream-cli` → OGG；
- 炮 → 等级 = 车辆 XML 炮元素 `<effects>wpn_shot_*</effects>`（内联优先 / 共享 `guns.xml`
  回退，`_mb` = 同等级变体）：**736/738 车、1553/1557 炮槽位**；4 个无对应事件的 tag
  （彩蛋车 STT、水枪 ×2、导弹）fail-closed 报告、不入表。

**产物**：`release/asset_pack/sound/wpn/`——75 OGG（≈3.8 MB，7 类 × 3 层）+
`index.json`（class→layer→文件）+ `gun_class.json`（tank_id→gun_local→tag）。
`release/` 整体 gitignored，**生产可见需随资产包发一个新 release**（§2.1 流程）。

**爆炸半径**：解析器/WASM/pb/切面零改动（触发源是既有 `shots[].t_fire`）；资产包新增
`sound/wpn/**`（manifest +3 类共 77 件）；WotbTools 消费侧新增 `gunfireAudio.ts`（回放
spawnShot 钩子 + 500 m 距离增益），**Android `wotbVersion` 需同 PR bump**（scene-runtime +
asset consumption 变更）。

**未取证 / 边界**：客户端按距离切 Close/Mid/Far 的 HIRC 阈值未取证（当前固定 close 层 +
WebAudio 距离/pan 增益，曲线为产品近似非客户端语义）；音频为 Wargaming 资产，公开发布
口径**已由产品侧裁定为发布（2026-11-19，见下条）**。

### 炮声资产发布 + 本地资产回灌对齐（2026-11-19，数据面发布 + 运维）

**发布（用户裁定"发布"）**：`sound/wpn/`（75 OGG ≈3.8 MB + `index.json` + `gun_class.json`，
共 77 件唯一对象）以 `incoming-sounds-20261119` 批次**原地补发**进三份现役 release
（`11.21.0-20261106-r2` / `11.21.0_1-20261114-r1` / `t11r3-20261114-r7-ballistics`），
沿用 mapbase 批次的已验证模式：内容入对象库（77 个新对象）→ 备份
`_backup-sounds-20261119` → 原子硬链接（release 内不可变语义）→ manifest 合并（77 件
进逐文件 sha256 清单）→ `asset_release.py stamp` 重算 digest（新值：11.21.0 =
`sha256:45b6b924…`、11.21.0_1 = `sha256:564a2810…`、t11r3-r7 = `sha256:c78cc66b…`）
→ `dataset.sh catalog`（default 仍 `11.21.0_1`）。URL/ETag 语义不变，线上客户端逐文件
校验基于 manifest 自洽。**验证**：主机 `dataset.sh verify` PASS（3 dataset）+
`asset_store verify --links` PASS（197622 条）；公网回读四基址（root + 3 个 /v/）
`index.json`/OGG 逐字节一致、三 manifest sha256 与 versions.json 全对。**事故与修复**：
t11r3-r7 release 目录属主异常为 root（其余 release 均 admin，建目录 PermissionError 中断），
`sudo chown -R admin:admin` 规范化后脚本加**重入容错**（对象/链接已存在且大小一致则跳过）
重跑完成——前两 release 的中断态被幂等消化，无残留。**打包器收编**：
`scripts/export_asset_pack.py` 重建前把 `sound/wpn/` 暂存到包目录外、重建后原位放回并
登记进 manifest（此前这 78 件游离在 manifest 体系外、重建即丢——炮声进 manifest 后
`asset_release verify` 对未登记文件 fail-closed，必须收编）。

**本地回灌（对齐"本地资产 vs 线上"差异报告）**：三份本地 pack
（`release/asset_pack` / `asset_pack_11210_1_r2` / `asset_pack_t11r3_r3`）按线上
manifest 逐文件回灌（实测差异 = 11.21.0: +184/±88、11.21.0_1: +184/±88、t11r3-r7: +184/±100——
各含本批 77 件炮声 + 共享地图 base 的 107 件新增与 86..98 件替换），本地 `release/versions.json` 用线上字节替换（default =
`11.21.0_1`，dataset 收敛为 `11.21.0` / `11.21.0_1` / `11.4.0.138-r5` 三条），
`release/datasets/` 补 `11.4.0.138-r5` 软链（旧 `11.4.0.130`/`11.4.0.138` 别名与主机
现状一致保留）。回灌后全量 sha 复核（逐 manifest 逐文件）PASS：6149/6156/6210 全对、
三 pack version.json digest 与线上一致；本地 `test_2d_basemap_geometry` **4 项全绿**
（pack map2d index 随回灌到 11-17 代，与 staging 交接件同代——上一轮遗留的
"本地混合代"第三项失败随之消除）。

**波及面**：线上三 release 各 +77 路径（manifest 6149/6156/6210）、digest 变更
（versions.json / version.json 同步）；本地三 pack 与线上逐字节一致。WotbTools 无需发版
（`gunfireAudio.ts` 已在生产且 404 降级——发布后自动恢复，无需 pin bump：资产 origin
内容变化不触发 Android Version-as-Code 规则）。

### Normandy 回放水波时钟（2026-11-29）

Normandy 的主水体 GLB 已携带客户端两层法线的滚动速率
`[0.005, 0.005]` 与 `[-0.05, 0.05]`。WotbTools 此前把水面材质排除在回放时钟之外，
两层一直采初始相位。材质装配现按 `uTime` 登记水面，播放、暂停与回拖沿同一回放时间，
地图预览取初始帧。修复适用于所有流动水面，使用现有地图资产。

### 装甲查看器外观动效与原生图卡（2026-11-30）

- 展台当前按默认车库太阳强度归一曝光（`3/7≈0.428`，无聚光灯/轮廓光/半球补光；2026-12-01 取代此前的 0.8 展台曝光）。涂装与挂件图卡改用
  客户端原生预览图并去掉卡片边框；库存页文字改为纯文字行。`camouflage/icons.json` 共 513
  项：Skin 455、CustomSet 56（挂件卡全覆盖）、Voiceover 2（其中 `voiceover_test` 无图），
  去重后 486 张 webp。1,136 项涂装中 512 项有原生卡图；其余 623 项（411 项同时声明
  `texture` 与 `colorMap`、212 项仅 `texture`）走 72×72 CacheSprite 纹样预览。
  `CamoDataProvider::CacheSprite`（`0x7a0830`）加载 `camoInfo.textures[0]` 并整张送
  sprite 构造，`textures[0]` 与两个声明槽的对应顺序仍未定版，运行时暂沿用
  `general.colorMap ?? general.texture`，槽位顺序问题按部分支持上报。
- 涂装脉动按客户端 `pbr-vp.sl` / `pbr-fp.sl` / `lit-materials-fp.sl` 实现：默认
  `isAnimated=false, power=1, speed=1, aniAmplitude=0.5, middle=0.5, width=0.1,
  smooth=0.3, waveSpeed=2, waveLength=1`，按 look → 国别覆盖 → 车辆覆盖逐字段合并，
  未知键或非法值整体降级为静态（fail-closed）。`glb/<tank_id>/phase.json` 提供变换前
  空间相位（`nativeY = dot(phase, position.xyz1)`）；`11.22.0` 中 742 辆有 740 辆通过
  字节比对，`11.22.0-full` 重导 19217 / 20497 后补齐，覆盖 742/742。
- 挂件材质 `extras.wotbTextureScroll` 携带 `speed` / `offset`（UV0 滚动，负值按
  `x-floor(x)` 回绕）与 `additiveTint`（加色光晕，仅 `Textured.material` +
  `AlphaBlendAdditive` 写出；蓝 `(0.4810,0.9521,1.8944)`、橙
  `(1.3975,0.8325,0.2675)`、紫 `(0.9320,0.7622,1.8944)`)。本批 72 个挂件 GLB 共 6 种
  滚动变体、3 种带 tint。`Birthday_Ten_Trace_mtr` 声明的 `(0,0.15)` 滚动位于
  `StateSwitcher activeState=0` 的非激活批次，导出（按声明活动态）不含该几何，
  运行时无滚动。
- 本地候选 `release/viewer10-native-motion/datasets/11.22.0` 现为 release
  `11.22.0-20261130-viewer10-camo-all`（14,304 件 / 14,768,365,840 字节，content digest
  `sha256:be2e36fb…`，manifest `sha256:c0df2db9…`，`verify --full` PASS）。相对旧 viewer10
  （14,168 件 / 13,437,400,087 字节，`sha256:4d838177…`）仅 `camouflage/**` 变化：
  441/441 预设模型（+68）与 512 张裁边图卡，涂装目录 5,634 件 / 9,763,492,560 字节；
  挂件、车库、740 份 `phase.json` 逐字节不变。旧涂装目录
  `release/camouflage-viewer10-11220-old` 保留回滚。WotbTools 侧 vue-tsc 干净，
  全量 618 文件 / 7,503 用例通过；视觉由用户验收。Android 工作区版本 5.11.0。
- 挂件与相位完整候选 `release/viewer10-native-motion/datasets/11.22.0-full`
  （release `11.22.0-20261201-viewer10-full`，14,307 件 / 14,770.0 MB，content digest
  `sha256:84d89b57…`，manifest `sha256:21e07ceb…`，`verify --full` PASS）。相对
  `11.22.0` 变化 `attachments/**`（`set_defender` 恢复，配对 8,759 → 9,012，诊断
  820 → 567）以及 `glb/19217`、`glb/20497` 的当前导出器模型与恒等 `phase.json`
  （相位覆盖 742/742，两车动画涂装不再部分支持）。原 `11.22.0` 与 `11.22.0-attach`
  目录保持已 stamp 内容不变。

### 3D 回放坦克光影接入地图太阳（2026-11-30）

- 受光与阴影同源：高清/极致启用一张单级方向光阴影贴图（2048²、`PCFSoftShadowMap`，
  正交半径高清 64 m / 极致 84 m），每帧跟焦到相机注视点；灯位/方向直接沿用
  `lighting.json` 的太阳（`applyMapLighting` 落点），与地图烘焙阴影同向。
- 投射者为场景 GLB 静态网格与地形（水面/天空排除），接收者为坦克
  （`MeshStandardMaterial`，GLB 挂载时置 `castShadow`/`receiveShadow`）；坦克落在地面的
  影子由既有接地/轮廓投影负责，二者共用同一太阳方向。
- 地面/地形不采样这张阴影图：其烘焙光照图已包含同一太阳的静态阴影，再接收会二次压暗。
- 接地/轮廓阴影偏好默认开启（仅高清/极致有效，可在画面性能设置关闭）；地图预览会话
  （无坦克）不启用太阳阴影。边界：非级联 CSM，只覆盖注视点附近的 64/84 m。
- 验证：`sunShadow` 纯函数单测 + 接线守卫、画质表/渲染设置/接地阴影用例更新；全量前端
  套件通过。视觉（建筑/树木遮挡坦克、坦克落影方向）由用户验收。

### Normandy 岸线浪、火焰与烟云（2026-11-30）

- 并入暂存的水体折射 `polygonOffset` 修复与场景固定火焰导出补丁。Normandy 全部 28 层
  进场常驻粒子按客户端 `ParticleEffectSystem` 源语义导出：POINT/RECT/ONCIRCLE_VOLUME/
  ONCIRCLE_EDGES/SPHERE 五种发射器（RECT 按 VanDerCorput 采立体盒、圆盘按 `sqrt(rand)`
  取半径、球面/球体分表面与体积）、`emissionVector` 的逆旋转矩阵与实体旋转复合、
  颜色/透明度/尺寸/速度四条生命周期曲线、按 `frameFPS` 播放的图集帧动画（
  `loopFrames`/`blendFrames`/`randomFrameOnStart`/`animSpeedOverLife`）、基础/随机自转、
  最多 4 个风场的 `ApplyWind` dt² 力（`windScale=100`，力窗随层时间截断）。实体/发射器
  缩放只接受单位值，float32 舍入（`|v−1|≤1e-6`）按单位处理——燃烧坦克
  `fire_tank1` 的 `0.99999994` 因此不再整只 fail-closed，补回其 smoke/fog 两层
  （`tools/test_export_map_ambient_sprites.py` 锁定该判据）。与客户端的
  已记录差异：全局 RNG 改为按粒子索引的稳定哈希、风力按固定 1/60 秒步长积分、
  `numberVariation` 的速率抖动与 `scaleVelocityFactor` 尺寸联动不单独建模（后者以
  billboard 尺寸近似）——回放暂停/回拖因此逐帧复算一致。地图预览没有回放时钟：全部
  时间驱动材质（水面、天空、地表流动、火焰与烟雾）按累积挂钟播放，预览与回放动画一致；
  渲染内核不再做空闲跳帧（始终逐帧渲染、FPS 读数连续），水面滚动与火焰烟雾不会因视角
  不动而冻结；地图预览页同时改为免登录。
- 重导 `map/neptune/scenery.glb` 与 `map/neptune_02/scenery.glb`（52,794,108 字节，
  `sha256:ac3f6228…`；基线 43,350,072 字节 / `sha256:43325372…`），nodes/meshes/materials
  与基线完全一致；新增 10 条固定火焰（`ambientSprites`）与 28 条常驻粒子层
  （`ambientParticles`，point 17 / disc 9 / ring 2，帧长 1/16/22/29 的图集动画，含烟囱
  `smoke1`、相邻 `smoke` 与燃烧坦克的 smoke/fog）。导出器仍只对 `33_neptune_nt` 空间
  启用；其余 30 个有进场粒子的场景共 1,578 层尚未导出。
- 本地候选 `release/11.22.0-normandy-particles-local`（release
  `11.22.0-20261130-normandy-particles-local`，7,843 件 / 4,545,908,784 字节，content digest
  `sha256:c0704e8c…`，`verify --full` PASS），除两张 GLB 外全部硬链接，**尚未发布**；
  待用户对浪线、火焰与烟雾做视觉验收后再按资产发布流程上线。

### 11.22.0 流水、烟云与场景材质动画（2026-11-29）

- 按客户端 `Textured.material` 和 `materials-vp/fp.sl` 接入表面 FlowMap。Yukon 河道、
  Ghost Factory 熔炉、Alpenstadt 烟云合计 4 个材质使用原始流向、速度和位移幅度。
- 动画 UV0 按客户端旗标应用静态偏移及滚动速率，带光照图的材料仍在 UV1 采光照。
  瀑布和烟雾的软混合使用底图 alpha 乘独立 UV1 掩码，跟随回放时钟。
- 36 个场景重导通过。阿里云更新了 12 个 GLB 路径，涵盖 8 个基础场景及 4 个变体，
  公网逐文件回读通过。
  [材质字段与资产版本](game-data-sources.md#11220-地表和效果层动画)

### 11.22.0 极致水面折射与云层动画（2026-11-29）

- Steam 11.22.0 build 26588673 的 `WaterAllQualities.material` 将 `ULTRA_HIGH` 指向
  `REAL_REFRACTION`。按随包 `water-fp.sl` 导出折射色调、扰动与 `SPECULAR`，WotbTools
  使用主相机场景色与深度控制近岸淡出，按菲涅尔混合折射与实时反射。启用折射的水面不透明并写深度。
- 天空按 `Skyobject.material` 的 `FlowMap` 预设导出线性 RG 流向图、速度和位移幅度。
  WotbTools 用客户端双相位公式采样，回放沿用环境时钟，地图预览保持初始帧。
- 36 个场景重导成功。阿里云 11.22.0 新资产版本更新 34 个基础场景及 7 个地图变体的
  `scenery.glb`，覆盖 23 个有折射材质的场景、27 个有天空动画的场景。
  数据范围、兼容与发布清单见[来源文档](game-data-sources.md#11220-极致水面与天空动画)。

### 地图要素完整化（第二批）：草系统 + 地图边界（2026-11-17，数据面新增 + 消费端）

**做了什么**：把审计表最后两个"客户端会渲染、导出器跳过"的类补齐，并给粒子 FX 定性：

- **H1 草系统（`VegetationRenderObject`）**：28 图（其余 8 图无 Grass 实体）。几何
  `vro.geometryData.cgd.chunkSet` **内嵌在 sc2**（4 变体 × 3 LOD；原型取 500 档完整草簇 lod0 = 38/39/26/5 顶点、54–81 索引——60k/120k 档是 27/7/7/3 顶点稀疏三角，2026-11-17 用户报“三角形草”后改取高档，
  normalsCount=0）；材质 `cgd.materialId` → 逐图 albedo；**密度 = `vro.lightmap` 的 alpha**
  （`densityMapChannel=4`、`useSeparateDensityMap=false`）；`vro.flippedDensityMap` 实测
  16384 字节 = 128×128 逐格 0/1（翻转位，非密度）；风参数逐层随档。出货 60k 实例/图
  （12 字节/实例：位置 u16×2 + 旋转 u16 + 缩放 u8 + 变体 u8 + 翻转 u8 + 逐实例 RGB×3，
  ~0.72MB/图；原型 GLB 另 ~0.12MB/图），逐格配额按密度比例分配（最大余数法）+
  确定性哈希铺点。
- **I5 地图边界（`MapBorderRenderObject`）**：33 图。材质 id=0（引擎内置）不可得，但
  **几何在 scg**（三角形带竖带：顶点对高差恰 = `mbc.visualHeight`）+ `MapBorderComponent`
  带全部视觉字段（颜色/可见 z 区间/边缘淡出/z 偏移/距离淡出）⇒ 合并几何 + `extras.mapBorder`
  随档，消费端复刻不受光半透明红带。
- **J1 粒子 FX**：36 图早期审计确认所有粒子实体连到动作。现按动作事件类型区分进场常驻、开战和运行时事件。 [当前地图效果](game-data-sources.md#地图动作事件和动态雾)

**产物**：28 图 `grass.{json,bin,glb}`（原型 4 变体 + albedo；实例 ~0.72MB + 原型 ~0.12MB/图）；33 图主 GLB 增
`MapBorder` 网格与材质；打包器收 `map/<key>/grass.*`。消费端（WotbTools 隔离分支）：
`mapGrass.ts`（解析/分块 InstancedMesh/作者风摆，仅高清·极致档）+ `makeMapBorderMaterial`；
Android `wotbVersion` 已在消费分支 bump。

**爆炸半径**：解析器/WASM/回放切面零改动；地图资产新增草三件 + 边界网格（GLB 体积
+~0.1%/图）；消费端需 pin 新包（旧包缺文件 → 草层/边界静默不画，不报错）。

**地图预览复用（2026-11-17 同日补记）**：WotbTools 地图预览 3D 面板（`?view=map-preview`）
与 3D 回放**共用同一场景内核**（`initPlayback` → `loadMapOnly` → `mapWorld.loadMapImage`）——
草层/投影贴花/动态光源/地图边界/WRO 水体在地图预览里同样呈现。**环境动画**（草风摆、
水面法线滚动、动画混合层烟雾/瀑布）在地图预览里**全部冻结为初始静态**（2026-11-17 用户
裁示：动画会把反射/贴图里的硬边放大成锐利白边）；回放会话仍严格按回放时钟驱动，
暂停/seek 的相位可复现语义不变。

**同日修正（用户报障）**：① **草颜色**——首版只乘灰度 albedo，漏了逐实例
`vegetationColor`（`grass-fp.sl:103` 为 `albedo × vegetationColor × grassBaseColorMult`）；
实例 9→12 字节补 RGB，密度/颜色采样统一按客户端 UV（`uv=0.5−pivot/worldSize`、
`uvColor=(1−uv.x,uv.y)`），`flippedDensityMap` 改作几何镜像标记。② **边界变体**——
`collect_map_border` 按 `LabelComponent` 分组、节点带 `extras.mdVariant`，基础图只显示本变体
边界（此前全部合并 ⇒ 中间多出其它变体的内部边界线）。③ **删除旧边界带**（WotbTools
`playback/boundary.ts` + `buildBoundary` 调用全撤），四周只保留客户端导出的
`MapBorderRenderObject` 边界。

**2026-11-17 续（用户报障）**：① **环境动画冻结**——地图预览放弃全部时间驱动环境动画
（水波法线滚动/草风摆/动画混合层），独立预览的 `uTime` 固定 0；回放时钟接线见
2026-11-29 条目。② **三角形草**——导出器取同图首个 VRO
（60k 档，lod0 为 27/7/7/3 顶点稀疏三角）；改为按 lod0 几何量取 **500 档完整草簇**
（38/39/26/5 顶点、54–81 索引），实例预算仍 60k，28 图 `grass.*` 重导。③ **全部变体**——
打包器 `index.json` 增 `variantKey`（注册表原 key）与 `variant`（GLB `scene.extras.
variantByMapId` 的标签），同一资产 key 的全部变体条目保留；`mapBases.js` 增
`variants: { <label>: { supremacy, assault } }` 全套点位；WotbTools 地图预览加变体切换，
3D 按该变体 map_id 裁剪边界/基地（诺曼底 = Normandy / Hills / Beach，边界分别 nt0/nt1/nt2）。

**画质提升 Wave A（2026-11-17 起）**：**W1 HIGH 档动态平面反射已落地**（WotbTools
`playback/waterReflection.ts`）——镜像相机 + 斜裁剪面 + 半分辨率 RT，水面按主相机屏幕
UV + 法线扰动采样并乘 `reflectionTintColor`；high/ultra 档启用，正俯视/水下 fail-closed
回退 cubemap。导出器 `water_props` 补 HIGH 参数（`reflectionDistortion`/
`distortionFallSquareDist`/`inGlossiness`/`inSpecularity`/`reflectanceColor`；候选包
尚未重导，消费端用缺省值）。实测 RT mean 154/std 79（真实场景），水面像素动态反射 vs
cubemap 均值差 64。**太阳高光已落地**（客户端 SPECULAR 分支：BlinnPhong + Fresnel
Schlick，uSunSpecColor 按查看器曝光归一）。待办：ULTRA 折射、W3 反射档位；L3 天空云
动画随"环境动画冻结"暂缓。

**画质提升 Wave B（2026-11-17 起）**：**L2 自动曝光尝试已撤回（用户裁示）**——曾用
64px 探针 + 0.5–2.5 倍率实现，但 3D 回放实测诺曼底 avg 0.339 → 倍率 0.53、曝光
0.375→0.19，坦克等高光比主体明显发黑；用户要求放弃光影调整、保留原来的亮度，模块与
消费接线已删除，现行亮度仍为逐图太阳强度归一的固定曝光。L1 CSM 阴影仍待做（导出器暂无
`shadow` 块）。

**画质档语义表 + W3 反射档位（2026-11-17 续）**：WotbTools `quality.ts` 新增
`QUALITY_FEATURES` 四档语义表（水面档/反射开关与 RT 比例/更新间隔、草实例预算、
坦克阴影、贴花投影），`QUALITY_PRESETS` 重叠字段由单测锁定一致；建场景与运行时切档
统一经 `qualityFeatures()` 应用。W3 落地：反射 pass 支持运行时 RT 比例
（高清/极致 1/2）与更新间隔（高清每 2 帧、极致每帧），反射 pass 临时隐藏草层/战斗
特效/3D 标注（finally 恢复），避免镜像副本与无谓填充；低/均衡仍回退 MEDIUM cubemap。
**W1 着色器修复**：`uReflectionMatrix` 原先只在 `USE_WRO_UV` 分支声明，而非 WRO 水面
顶点着色器无条件计算 `vClip = uReflectionMatrix * wp` ⇒ 该类水面程序编译失败
（`uReflectionMatrix undeclared`）；已把声明提到公共段，`test:shader-check` 36/36 程序
0 编译失败。**草实例预算**：`QUALITY_FEATURES.grass.instances`（低/均衡 0、高清/极致 60k）经
`buildGrassMeshes({maxInstances})` 消费，超预算等步长抽取；打包数据仍只 60k，120k/500k
档需重导更大 grass.bin（资产体积决策，未执行）。**贴花淡出 D2 = 无对象**：plant 490 条
`fadeDistance/verticalFadeWidth/backSideFade` 全为 0/0/false，客户端 shader 也没有组件
字段映射证据，按 fail-closed 不实现。

**共享地图 base 发布（2026-11-17）**：按用户裁示，当时三个 active dataset 共用同一套
地图资产，直接原地更新共享 `map/` base（不新建 release）：`map/` 669→776 件
（+28 图草层 105 件、plant 投影贴花 2 件；86 件 scenery/terrain 等替换）+
根 `index.json`（55 图变体目录）与 `map2d/index.json`，195 路径 / 140 唯一对象 / 966.7 MB 入对象库，三份 release
（`11.21.0-20261106-r2`、`11.21.0_1-20261114-r1`、`t11r3-20261114-r7-ballistics`）
逐路径硬链接共享同一对象；`tank/research/cover/data` 未动。manifest 重算 +
`asset_release.py stamp` 重算 content_digest（4480.7 / 4484.5 / 4530.3 MB；digest b65fc15b / 98946fac / 65eb50d9），
`dataset.sh catalog` 刷新 versions.json（default/current 仍 11.21.0_1）。
`dataset.sh verify --full`、公网逐文件 sha256、`deploy/assets/verify.sh` 均 PASS；
三份 `delta.json` 按各自 base_release 重生成（210/212/196 处变更）；旧 manifest/version.json 备份在 `_backup-mapbase-20261117/`。

**草分布修正（2026-11-17 续）**：旧导出器按 128×128 格中心 alpha 配额、格内均匀抖动，
会把道路/水边等亚格细节撒上草（Normandy 实测 5.6% 实例落在密度 alpha=0 像素）。改为
**按密度纹理逐像素 alpha 的逆 CDF 分层采样**（像素内确定性抖动，60k 实例），并保留
`flippedDensityMap` 的 128 格几何镜像；重导 28 图 `grass.{json,bin,glb}` 并更新候选资产包
（35 个含草目录），manifest 重算为 **6072 文件 / 4480.7MB**。复核 Normandy：alpha≤0 落点
0.01%（浮点边界）、≤0.1 为 0.29%，局部 alpha 均值 0.907；`grass.json` 新增
`densityGrid`（逐图 256²–2048²）。

**未取证 / 边界**：草密度通道 `densityMapChannel=4` → alpha 已由 `grass-vp.sl` 的
`#else` 分支确认（1/2/3 = rgb，其余取 a）；`flippedDensityMap` 仍按"逐格几何镜像"实现，
引擎侧语义无 shader 证据（未取证，已在导出器注释标注）；边界材质为引擎内置、消费端按
组件字段近似（颜色/区间/淡出逐字段照抄，渲染方程不可对）。

### 地图元素导出补全：水体主体 / 投影贴花 / 动态光源 / Flora（2026-11-17，数据面新增）

**问题**：2026-11-16 全面审计（36 图 sc2 全量解析，见
[map-render-align-audit.md](map-render-align-audit.md) 新增 F2/B9/A5/H3/I5/J1 行）发现四类
客户端会渲染、导出器整类跳过的元素；用户报障"诺曼底水面缺东西"的根因即其一——

- **F2 `WaterRenderObject`（水体主体）**：渲染类白名单只有 Mesh/SpeedTreeObject/SkinnedMesh，
  13 图 14 个实例的海/河/湖**整片缺失**（neptune/lagoon/holland/canyon/rudniki/lumber/rift/
  pliego/amigosville 九图完全没水）；该类网格客户端**不读 UV 流**，UV =
  `dot(localPosition.xy, texCoordTransform0)` 程序化推导（water-vp.sl WATER_RENDER_OBJECT 分支）。
- **B9 `DeferredDecalComponent` 投影贴花**：plant 490 个（漆线/污渍/格栅），单位盒投影 + 图集 UV 矩形。
- **A5 `LightComponent` 动态光源**：6 图 142 个（iceworld 聚光 71 / faust 夜灯 61 / plant 3 / 其余 7）。
- **H3 `FloraRenderObject`**：4 图的静态花草簇（8–144 顶点/批）。

**证据基础**：全 36 图 sc2 render 类普查（WaterRenderObject 14、DeferredDecal 490、
LightComponent 142、FloraRenderObject 4、VegetationRenderObject 71=草、MapBorderRenderObject 51
=引擎内置材质不可导、ParticleEffectComponent 25,361=粒子系统级非目标）；客户端 shader 逐行核对
（`water-{vp,fp}.sl`、`deferred-decal-{vp,fp}.sl`、`blending.slh`、`DeferredDecal.material`、
`WaterAllQualities.material` 四档模板）。投影贴花的 `dec_N.tex` 槽全树不存在（陈旧引用），
实际生效槽 = `atlasInfo`（atlas0 + UV 矩形）——按存在性判定，非内容启发式。

**做了什么**：导出器白名单 + WRO 水面 UV 基捕获（`wro_uv_basis`：`texCoordTransform0`/`inputTangent`
缺一或字节退化 fail-closed 整批不导，extras 键只对 WRO 类下发）+ 无 albedo 水面 BLEND 语义；
`collect_deferred_decals`/`export_deferred_decals` → `<space>.decals.json` + 无损图集
`<space>.decal_*.webp`；`export_map_lighting.py` 新增 `dynamicLights[]`（原始字段直传，
`type` 语义未定版已标注）；打包器收 `decals.json`/`decal_*.webp`。

**产物与爆炸半径**：19 图 GLB 重导（105 s，`water_surface` 40→**60** 批次，0 fallback /
0 dropped）、plant `decals.json`（490 条 + 2048² 图集 2.1 MB）、6 图 `lighting.json` 带光源；
解析器/WASM/回放切面零改动。**WotbTools 消费侧待接**（pin bump 前不影响现网）：
① WRO 水面按位置推导 UV（网格 UV0 是作者态、客户端不读）；② decals.json 投影/贴片渲染；
③ dynamicLights 光源渲染；④ Android `wotbVersion` 在消费 PR 同步 bump。地图边界（I5）与
粒子 FX（J1）定为非目标（数据不可得 / 系统级特效）。

**打包链勘误（同批实测）**：`export_2d_basemaps.py` 的 map2d 输出目录旧默认硬编码
`release/asset_pack/map2d`（`--pack` 只管注册表）——候选包构建时曾把 `map2d/index.json`
误写进已 stamp 的 11.21.0-20261106-r2 主包（43 张 webp 为确定性派生、字节未变，仅 index
`generated` 时间戳变化；已从阿里 origin 回拉原件恢复，全包 manifest 复核 **0 mismatch**）。
修复 = `--map2d-dir` 缺省改 `<pack>/map2d` 派生 + `cmd_export/cmd_verify` 对含 `version.json`
的包 fail-closed 拒写（与打包器同一道防线）。同批实测发现并修正打包链顺序：**变体物化必须在
2D 底图之前**（2D 注册表读 pack index 去重 key，先 2D 后物化在全新候选包上被 staging 一致性
检查拒绝）——AGENTS.md 与 data-inventory.md 的顺序说明已同步修正。

**未取证 / 边界**：Light `type` 枚举语义（观测全为 2，按位姿推断"带方向光源"——推断）缺一次
画面 A/B；贴花 flatColor×54 在 `DeferredDecal.material` 无 FLATCOLOR define（如实随档，按
客户端口径不采）；WRO 水面的客户端近景 cell 细分（`cellSize 40 / quadSize 0.15`）属运行时
LOD，静态导出为作者网格（近景细节略粗的画质取舍）。

### 资产原发布补齐：连发组 DPM + 口径权威的 tank/*.json 上线（2026-11-04，数据面发布勘误）

**问题（修了但没上线）**：2026-10-28 连发组（PomPom）DPM 修复与 2026-10-27 口径权威修正
都已合入本仓并随 v0.4.16 发布，但**阿里资产原从未收到对应 `tank/*.json`**——origin 各代
release 全部是硬链接增量发布（research / destructibles / map2d / cover），10-28 之后没有
任何一代覆盖过 tank 文件，线上 tank 字节停留在 2026-10-21 时代（manifest
`upstream_commit 4bfccf7c`，PR #27）。前端 `characteristics.ts` 的整匣循环公式在数据缺
`burst_group_*` 字段时按契约退化为旧式，百科 DPM 因此一直显示旧值（AC Atlas V2 1573 而非
2623）；口径也停留在旧 `parse_gun_caliber` 时代（AT 7 顶级 20-pdr 等显示 120 回退值）。

**发布**：`tank-burst-dpm-20261104`（基于 `2d-basemap-v3-20261101` 硬链接复制 + **226 件
`tank/*.json` 断链覆盖**，临时文件 + `os.replace` 换 inode）。226 件差异全量 deep-diff 定
性：36 件 `burst_group_count`/`burst_group_interval`（连发组时序字段）+ 207 件 `caliber`
（弹径权威修正，47b980b 删除炮名解析与 120 回退），configs 外零差异。`data/*`、
`tank_images/crops.json`、预览车资产**不动**——origin 的 t11 预览合并层（740 辆）只有
origin 侧带预览键（BZ-79 / Object 432U 均非弹夹炮，is_burst=false，无需 burst 字段），
本地纯 11.21 包不含这些文件，从本地覆盖即预览数据回退。manifest 重算按发布程序保留
`upstream_commit` / `data_version` / `worktree_dirty`，刷新 `generated=
2026-11-04T15:39:34+00:00`；5978 件 / 逻辑 4238.5 MB（manifest 逐文件字节和口径；历史记录
的 4444.3 MB 为 du 块分配口径，不可直比），0 mismatch；226 件字节增量 +0.01 MB。

**验证**：公网回拉 `tank/19825.json` / `10049` / `10001` / `10625` sha256 三方一致
（served = 新 manifest = 本地包）；AC Atlas cfg1 `burst_group_count=3` /
`burst_group_interval=0.25` 已上线；回滚版本 `2d-basemap-v3-20261101` 的 manifest sha256
与 226 个被覆盖文件逐字节未变（断链正确）；WotbTools `deploy/assets/verify.sh
https://assets.wotbtools.com` PASS。前端已上线无需再动——百科 DPM / 口径显示随数据即改。
发布链细节见 [game-data-sources.md](game-data-sources.md) §5.2。

### 炮管俯仰接入装备 122（改进型垂直稳定器，2026-11-01，解析器行为修正 + WotbTools 联动）

**改动**：`decode_prop2_gun_pitch` 的输入从 models.pb 原始 `GunPitchRange` 改为**按实体实际配件**扩展后的有效极限——Type5 `0B` 配件串含 **122 `improvedPitchLimitsSystem`** 时，仰角上限 +4°、俯角下限 +3°（基础值与 front/back 扇区极值同增益，`transition` 不变）。覆盖 3D 回放（`vehicles[].gun_pitch`）、射击复现（`shooter_gun_pitch` / `target_gun_pitch` / 两侧 `gun_timeline`）以及服务端 `/api/playback/data`、`/api/replay/shots`、CLI `combat`、WASM `parsePlayback` / `parseShotReplays`。`VehicleEquipment` additive 新字段 `improved_pitch_limits`（仅 true 时序列化），供 WotbTools 装甲查看器自动勾选；`tank/{id}.json` / `tank_cache.json` 的 `pitch_limits` / `gun_depression` / `gun_elevation` 仍是基础值。

**证据**：`data/research/devices.json` id=122 `bonusValues.upperPitchLimitIncrease=4` / `lowerPitchLimitIncrease=3`；可用性 = 每车 `optDevicePreset`（当前 11 辆 `AlternatePitchGrouserPreset` + Rinoceronte 的 `DrumGunPitchLimitsPreset`）；回放证据 = 同 eid 的 Type5 `0B` 配件串（103/110 同源机制）。`crates/replay-core/tests/pitch_device_data.rs` 对该数据做锚定，并断言**只有 122** 声明俯仰增量——新增第二件俯仰配件时测试失败，强制显式接入。

**影响面**：只有实际装 122 的车辆/玩家输出变化（极限端点精确 +4°/+3°，中间 frac 线性变化）；无 122 的场次逐位不变。`limitsJson` 契约明确为**基础**极限，core 负责叠加设备加成（WotbTools 不应在 `pitchLimits.js` / `ReplayShotsPane` 预加，否则双重计算）。WotbTools 侧装甲查看器新增 122 勾选（目标/被展示车，默认关、射击复现自动勾选），手动拖炮按扩展后极限钳制；需 pin bump + `wotbVersion` bump。



- **性能（输出逐位不变）**：①新增 `extract_shot_bundle_auto_with_limits`——作者严格/他人宽松/未归属命中**一次共享扫描**三路复用，`parseShotReplays` 的包流扫描 3 次 → 1 次（CLI diagnose 2 → 1）；②`CombatTimeline::from_parts` 复用共享扫描的名字/满血锚点产物，`ReplayModel::scan` 少 3 次全包流遍历（AoI 在场段同源复用）；③`ReplayParser::parse_file` 单次读盘（此前 File::open 二次读盘，批量扫描逐文件 IO 翻倍）；④`anchors.rs` 段定位与侧倾插值改 `partition_point` 二分（原线性扫描在 ≈80k 次调用热路径上）；⑤`ShellKindTable::shared()` 进程级缓存（此前 web 端点/工具逐调用全量展开 tanks.pb）。
- **fail-visible（错误面变化，正常数据输出不变）**：①他人宽松路径 `Result` 化——**数据**缺失仍跳过计数（`skipped_*` 契约不变），仅**内部不变量破坏**（非续段 + 有终点的发射缺少命中通知窗口；构建/消费两侧由 `build_notice_windows`/`shot_segments` 保证不可达）上抛 Err，不再用编造兜底窗静默错配归属；②`parseShotReplays` 输出 `others?` / `others_error?` 互斥键（与 `author_path="error"` 同款 fail-visible 形状）；③`limitsJson` / `shellsJson` **非空但非法**的注入 JSON → 整体 Err（此前静默当空表会让俯仰/弹种无声降级且无逐发标记可查；`tankNamesJson` 是展示串，仍按未注入处理）；④`reconstruct_supremacy_base_states` 对 `base_index > 3` 的直构输入 panic（wire 收集器已过滤，静默 continue 会让基地时间线缺段无痕迹）。
- **消费方**：WotbTools 消费 `parseShotReplays` 时先判 `others_error` 再读 `others`；注入表组装处无需变化（合法 JSON 行为不变）。契约细节见 [回放与射击逆向总集](回放与射击逆向总集.md) §八与 WotbTools `contracts/agent/replay-facets-v2.md` §5。

### 补给线码受控实验纠正 + 系别族字段 family（2026-10-31，fail-closed 修正 + additive）

- **动因（受控实验，2026-10-31 本地客户端）**：用户亲装**大补给**的 Kranvagn 回放线码为
  `0x49`（v0.4.18 表标其为瑞典小补给——错）；亲装**茹尔汤**的 60TP 回放线码为 `0x6D`、
  亲装**改进型齿轮油**为 `0x6B`（后者与既有表一致，互证）；亲装**大口粮**的 Vz.55 回放
  线码为 `0x4A`（钉死捷克大）；AC Atlas 同场**亲装大+小口粮** → `0x2D`/`0x2E`（其他系
  大小次序直接钉死）。装填时间推算（弹夹炮 + 瞄准延迟混杂）不可作为补给大小判据，弃用。
- **结构性发现：装载可同时携带同族大+小两个食物**（受控 Atlas 双口粮；同场 Maus
  `0x0E+0x15`、LTG `0x10+0x17`、Bulldog `0x0F+0x16` 为双食物自然样本）——WotbTools
  11.18/11.20 语料"53TP 同时带 `0x6D+0x6E`"并非异常。**消费方 HUD/检视不得假设每车
  至多一个食物。**
- **根因**：v0.4.18 把「`provisions.pb` id 103..110 与线码 `0x46..0x4D` 逐项相差 33」当
  格式规律外推——它只是 103/104 → `0x46/0x47` 两个观测点上的巧合归纳。线码是游戏内部
  补给槽 id 的**自有命名空间**（WotbTools 11.19 文档原话："The replay wireCode is **not**
  assumed to equal BlitzKit/public provision source ID"）：瑞典对 HQ/regular 顺序与欧系对
  **相反**，波兰 `0x6D/0x6E` 恰等于目录 id 109/110 的十进制原值。**每条线码独立取证，
  禁止按数值邻接外推**；WotbTools 11.19 生产映射（`0x48`=SMALL/`0x49`=LARGE）本来就是
  对的，v0.4.18 的"纠正"才是错的。
- **修正**（`provision_logical_id`）：`0x48`=瑞典小(Crispbread)、`0x49`=瑞典大(Grilled
  Salmon)（受控实验 + WotbTools 11.19 结算体观测双证）；`0x4A`=捷克大(Goulash 107，
  **受控钉死**——v0.4.18 的 LARGE 标签结论碰巧正确但证据错误，现改由受控实验支撑)；
  `0x4B`=捷克小(Fried Cheese 108，`0x4A` 钉死后按成对 + 24 槽 24 件计数闭合消去——至此
  **33 件 common 补给 ↔ 33 线码槽全绑定**)；撤销 `0x4C/0x4D`（从未自然观测，`None`）；
  新增 `0x6D`=波兰大(Zurek 109，受控 + 11.18/11.20 自然观测)、`0x6E`=波兰小(Faworki 110，
  与 `0x6D` 成对消去)。
- **additive**：`LoadoutItem.family`（`Option<String>`）+ `provision_family()`——食物族
  系别（germany/usa/ussr/uk/japan/china/france/european/swedish/czech/polish/other），
  通用给养（燃料/防护包/沙袋/内衬/齿轮油）为 `None`；消耗品/模式能力恒 `None`。系别证据
  = 车辆可用性消去（线码绑定唯一目录条目，观测到其出现在仅可用单一食物族的坦克上）。
- **动因（图标错系）**：此前切面只导出 `LARGE_FOOD`/`SMALL_FOOD`，WotbTools 图标映射只能
  兜底"其他系"图标——Kranvagn（瑞典）显示 Hybrid 图标即此根因；`family` 落地后消费方按
  `(family, logical_id)` 选系别正确图标。
- **证据**：16 场语料扫描（14 场库存 + 2 场 Kranvagn 对局）线码↔坦克系别全闭合（`0x4A`
  在 Vz.55 = 捷克可用性消去）；受控回放 2 场端到端复验（Kranvagn `0x49`→LARGE/swedish、
  60TP `0x6D`→LARGE/polish）；Type32 全消耗品线码 0 未知。单测：受控实验回归
  `controlled_food_experiments_export_family` + 旧断言块重写。
- **全量可用性审计（2026-10-31 补，受控实验后复验）**：客户端目录 common 可装配补给恰
  **33 件**（食物 24 + 通用 9；另有 1 件 common+ability `desertPower` 与 51 件特殊模式件
  不占给养槽）↔ 线码槽 33（食物 24 + 通用 9）**计数闭合；受控实验闭合 `0x4A/0x4B` 后
  33/33 全绑定**。tankId→stem→目录 filter 可用性模拟器对语料 **151 组 (坦克, 线码) 观测
  逐条交叉验证，0 违规**：`0x32`=防崩内衬三处观测（Rhm.-B. WT / FV4005 / Grille 15）全在
  目录 include 敞篷 TD 列表内；七国块 14 槽中 13 槽按本国坦克直接观测（唯 `0x1B` 未现）；
  `0x44/0x45` Maus HP ×1.03/×1.06、`0x6C` VK72.01 弹速 ×1.35 行为闭合维持成立；`0x6A`=
  齿轮油由三槽三件消去（`0x6B` 受控、`0x6C` 行为已钉）。未观测槽位
  `0x1B/0x48/0x4B/0x6A/0x6C/0x6E` 各有独立证据（见下条未决）。
- **消费方（WotbTools）**：pin bump 后 ① `itemCodes.ts` 回退表同步 `0x48`=SMALL/
  `0x49`=LARGE（其现表已随 v0.4.19 反标，需换回）、删 `0x4A..0x4D` 食物标签、补
  `0x6D/0x6E`（其 2026-10-30 提交已含）；② 图标/名称按新 `family` 字段（或等价本地表）
  选系别；旧字段 `loadout_items`/`equipment` 逐字节不变，`family` 缺省（旧产物）走
  unknown 系别兜底不变。
- **未决（全部为低风险补对/补位推断，绑定均已建立）**：① `0x48` 族=瑞典是**补对推断**
  （`0x49` 受控已证瑞典大，欧/瑞/捷区域按 (0x46,47)(0x48,49)(0x4A,4B) 成对分配；同机制
  曾在波兰上被证伪——瑞典车亲装脆饼一场可转直接证据）；② `0x1B`（法国小）为七国块
  13/14 直接观测后的补位——法国车亲装肉罐头一场可闭合；③ `0x6E`（波兰小）为与 `0x6D`
  成对消去、`0x6A`（齿轮油）为三槽三件消去——60TP 一场（齿轮油+丝带脆饼）可双双转
  直接证据；④ `0x4B`（捷克小）为成对 + 计数闭合消去——Vz.55 亲装油炸奶酪一场可闭合。
  `0x4C/0x4D` 及其余未观测线码继续 fail-closed。

### 全车辆 type=10 + prop2 接收突发时间轴重建（2026-10-31，解析器行为修正）

- **动因（真实样本，用户报障"3D 回放一段时间明显卡顿 / 作者车炮塔一下子跳变"）**：
  `20261002_2147` 神了 Kranvagn 场 90.254→94.058s **全场网络停摆 3.80s**（期间仅
  type=39 心跳按 ~30 包/0.25s 继续到达，连接未断），补发把每车 25~38 个 type=10、
  21~36 个 prop2 压成 clock=94.058（包头 clock = 录制端到达时间，见总集 §2.1）。
  v0.4.4 只重建作者车 type=10 ⇒ ①作者车炮塔在 t≈94.2 单格跳 **57.07°**（prop2 35 连包
  跨 −52.0°→+4.9°，`prop2_at` 同刻括号下中间帧不可达）；②远程车整场冻结后于
  t≈94.7~94.8 猛冲（pose_kf 100~414 m/s、0.1s 网格步进最大 27m）。
- **行为**：`respace_same_clock_bursts`（标称 10Hz 回填 + fail-closed 护栏，规则不变）
  从"仅作者车 type=10"扩展到**全部车辆 type=10 + prop2**（新增
  `filter::respace_same_clock_bursts_prop2`，二者共享回填核心）。v0.4.4 的"远程车保持
  原样 = 复现录制端观感"口径废止：同 clock 连包是到达时间打戳的传输伪影，与车辆是谁
  无关，重建目标 = 服务器权威 10Hz 快照流的原始时序（同类数据统一施用）。
- **效果（夹具实测）**：突发窗 [91, 95.5] 全车队位姿步进 ≤1.02 m/0.1s（修复前最大
  27m）、全车 pose_kf 0 个超 30 m/s 折段（修复前 100~414 m/s）；作者车炮塔全程
  ≤2.35°/0.1s（修复前 57.07°）。**残余诚实空洞**：补发包数少于停摆槽位时（prop2 变化
  驱动广播），未覆盖段在 `prop2_at` 括号语义下渲染为"保持→一步追上空洞期扫过角"
  （实测最大 晓孩哥 11.12°/0.1s，1.8s 空洞扫 9.5°）——缺失数据的诚实表现而非回归；
  把扫描摊回空洞期会引入命中后反应污染（prop2_at 设计红线），不做。
- **边界**：判定锚点（`prop2_at_arrived`、射击提取 render_cache）不走重建副本，保持
  原始到达时序；单发复现滑块的炮塔/俯仰时间线（`timeline_prop2_client`）**仍走原始流**
  ——滑块窗口窄（−3~+2s）且与弹道炮口锚点同图消费，半套重排会造成滑块姿态与锚点
  不一致，未见报障暂不动（潜在同型伪影，已记录）；AoI 重入瞬移（隐藏期跨段跳变，
  如 MisakuraRin t=193.5 跨 117m）不在本修复范围（前端按 visibility 隐藏，pop-in 非卡顿）。
- **回归**：`burst_respacing_covers_all_vehicles_and_prop2`（新夹具
  `data/replay_samples/20261002_2147__shenle_S16_Kranvagn_15612263746483708.wotbreplay`，
  下载原名 `20261002_2147___神了_S16_Kranvagn_…`：证据锁 + 作者车全程位姿/炮塔步进上限
  + 全车队突发窗步进上限）+ `respace_same_clock_bursts_prop2` 单测 ×2。
  **消费方零适配**：`PlaybackData` 契约不变，仅位姿/炮塔数值在含突发的场次更平滑
  （golden 若有对应差异属预期）。

### 命中通知归属：时钟容差 → 弹着区间顺序（2026-10-29，解析器行为修正，v0.4.16）

- **动因（真实样本）**：20261029 样本 HE 一发（shotId 30958325，182.03s，目标 Grille 15，
  服务器结算 287）本地射击复现与服务器判定不一致。根因 = 该发 method8/type=32 命中通知
  比 method20 终点包**晚 +0.0811s**（一个 10Hz tick），落在旧配对窗 `|t−end_time| ≤ 0.05s`
  之外 → `hit_token/segment/armor_group/game_hit_result` 全部置空（255/null），前端退回
  弹道弦判定；弦在 10mm 前甲板上入射 82.12°（等效 73.0mm，HE 75/校准 80.25mm 判穿），
  服务器自己编码的 P1→P2 段是 83.76°（等效 92.0mm，不穿 → 287 溅射）。服务器 segment B7=5
  与本机 raycast 板号一致，证明板对、角度差才是否决点。
- **修正**：命中通知（method8 / type=32）不再用时钟窗，改用**同一射手 `[本发弹着, 下一发
  弹着)` 区间**归属（`ShotScanShared::notice_windows`；弹着时刻 = `shot_impact_time`，
  有续段取首段接触）。纯顺序语义、零容差；通知不再可能"因为晚一个 tick 被判成服务器未转发"。
- **令牌职责收窄**：hash6 只做 method8 ↔ type=32 的**同事件令牌**（事件内唯一；同刻重发按
  hash6 合并、保留 settled）；配对不再依赖时间。type=32 未转发 / cmpIndex=0（不发本族包）
  → 由 method8 兜底（**不**把区间内别的 segment 当歧义）。
- **多 target 保留（一发多 victim）**：`ShotReplayData` additive `hits[]`（`ShotHit`：
  `target_eid/target_name/damage/game_hit_result/is_primary/armor_group/hit_token/
  server_part_index/crit_modules/destroyed_modules`）。HE 溅射同时命中多辆、或一发在同一
  受击者上多次装甲交互（hash6 不同）都各成一条；主目标（= 顶层 `target_*` 字段）排在首位
  并继承顶层伤害/结果。他人路径原先把"不在发射射线上"的溅射第二目标**排除**，现保留。
  **额外受击者必须与主事件同一服务器批次（同一包钟）**——晚于主事件的通知属于未录入的
  另一发（AoI），贪心收进会错绑（语料实测 4 例，被误收的"第二目标"距终点 60~440m）；
  该门用批次时间而非距离阈值。
- **不可归属事件不丢**：`shot_replays_json` 新增 additive `unattached_hits[]`
  （`UnattachedHit`：`shooter_eid`/`shooter_name`/victim/昵称/时刻/结算伤害/结果枚举/
  cmpIndex/令牌 + 同事件 type=32 的 `segment`/`shell_id`/`armor_group`/`hit_triangle` +
  受击者事件时刻位姿 `victim_pos`/`victim_ang`/`victim_turret_yaw`/`victim_prop2`；
  `reason="no_shot_interval"`）——通知落在该射手所有区间之外 = 对应射击不在录像里
  （AoI 截断），显式输出而非丢弃；消费方按"未知归属"呈现，不得反推成某一发。
  **射击复现所需的最小集已齐**：受击者位姿（含炮塔角）+ hash6 命中段 + 弹种 → 可直接跑
  segRay 判定/渲染；缺的只有发射点/速度/开火时刻/shotId（弹道线与交战距离），按 2026-10-29
  用户裁定：表现受击方姿态与命中位置即可，射击方姿态不是必要条件。
- **多交互主段选择**：区间内多条 method8/type=32（一次开火多次装甲交互）按「已结算 →
  伤害大 → 时刻早」确定主交互（与 `shotResultClass` 的伤害仲裁同义），不再整发 fail-fast。
- **证据（14 场语料全量回归，作者+他人 573 发逐发对拍）**：作者路径 54 发有目标 → 52 发区间内
  找到通知、2 发无通知（脱靶，正常）、0 错配；全语料 457 条 method8（同刻重发合并后 442 条）
  中 434 条按区间归属，8 条无对应射击（`unattached_hits` / `no_shot_interval`）。相对旧实现
  **27 发语义变化，全部为增益**：26 发他人射击由"无目标/0 伤/255"变为服务器真值（新绑受击者
  到终点距离 ≤13m，其中 20 发 ≤5m，几何互证），1 发作者（J39 shot 7223366：255/null →
  token/segment/result，同一 bug 的第二例）；无解析失败、无新增错配。`hits[]` 覆盖 425 发；
  语料无"同批次多目标"真实样本（4 例贪心误收已由批次门排除）。Rust 侧新增 5 条合成单测
  （区间序、晚一个 tick 绑定、同批次多 victim、晚到外部通知不误绑、同刻重发合并）。
- **消费方**：`hits[]` / `unattached_hits` additive（缺省 = 旧行为）；`hit_token`/`game_hit_result`
  覆盖上升（同一发的值可能从 255 变为服务器真值）→ WotbTools 随 pin bump 重生成 AI 投影
  golden 并逐条归因。切面 v2 形状不变。

### 回放装载解码补齐：消耗品 / 给养 / 模式能力 / 配件（2026-10-30，additive）

- **动因**：Type5 尾部 loadout 在本仓一直只透出 raw `items`，`VehicleEquipment` 只识别
  103 校准弹 / 110 强化装甲；11.20+ GravityMode 还会在 3 消耗品与 3 给养之间插入一条
  模式额外能力，形成 **7 条描述符**（旧 3+3 位置假设会把能力误判为第 4 个给养）。
- **修正**：`collect_vehicle_loadout` 现按格式不变量解码——前 3 条 = 消耗品槽（位置契约），
  其余条目带 `payload f32 -1.0` 静态尾 = 给养，无静态尾 = **模式额外能力**（单列，不混入
  给养）；同时补齐 `wireCode` 逻辑表（WotbTools 11.19 生产映射 + 本仓 11.20/11.21 样本 +
  客户端坦克百科目录：`0x13/0x14` 中国/法国大补给、`0x15` 德国小补给、`0x1A/0x1B` 中国/法国
  小补给、`0x2D/0x2E` 其他系大/小、`0x32` 防破片内衬；模式能力 `0x67` = `gravityJump`/
  Thruster；消耗品 `0xA9` = `DYNAMIC_ARMOUR_SYSTEM`/armorMover）。~~当时把欧系/瑞典/捷克/
  波兰食物块按「id 103..110 逐项 −33」闭合，并称其纠正了 WotbTools `0x48/0x49`~~——该
  外推**已被 2026-10-31 受控实验证伪并撤销**（`0x49`=瑞典大、`0x4A..0x4D` 大小标签全部
  撤销、波兰实为 `0x6D/0x6E`），见上一节。当前语料的所有观测 loadout 线码均已闭合；
  未观测的新线码仍保持 `None` + raw。
- **对外形状（additive）**：`vehicles[].loadout`（`VehicleLoadout`：equipment/equipment_ids/
  items/consumables/abilities/provisions）；`consumables[].logical_item_id`；
  `shooter_equipment`/`target_equipment` 的 `equipment_count`/`equipment_ids`。旧字段
  `loadout_items`/`equipment` 保持不变（缺省/旧消费方零适配）。CLI `wotb-agent loadout`
  同步打印实装清单。
- **证据**：14 个 11.20/11.21 真实样本（J39/J20/XM551 GravityMode 7 条、T-100 LT 6 条、
  GB109/GB48 等 3/4/5 条真实玩家、Titan Strife `0x2D/0x2E`、Grille 15/Rhm `0x32`）；
  合成块 + 真实块回归见 `collect.rs::loadout_tests`（7 条能力分流、给养静态尾、未闭合码
  raw、短装备串线序）。
- **消费方**：WotbTools 当前 `toLoadout` 要求 `loadout_items.length === 6`，7 条布局会被
  整条丢弃；pin bump 后应改读 `vehicles[].loadout`（或放宽到按静态尾分流）。其
  `frontend/src/replay-local/playback/itemCodes.ts` 线码纠正以 2026-10-31 受控实验节
  为准（`0x48`=SMALL/`0x49`=LARGE、`0x4A..0x4D` 撤销食物标签、`0x6D/0x6E`=波兰、
  `0x67`=GRAVITY_JUMP、`0xA9`=DYNAMIC_ARMOUR_SYSTEM）。旧 6 条样本的
  `loadout_items`/`equipment` 逐字节不变。
- **未决**：仅描述符 12B 内部计时/动态字段（物品身份已全部闭合）；未在语料中自然出现的
  未来线码仍按 fail-closed 保留 raw + `None`。

### 消耗品状态与剩余时间（2026-10-30，additive）

- **状态**：`ConsumableTransition.state_name`（`INITIALIZED` 可用/未使用、`ACTIVATED` 激活、
  `ACTIVE_ENDED_OR_COOLDOWN` 冷却、`TEARDOWN` 拆除、`UNKNOWN`），与 WotbTools canonical
  名称逐字一致。
- **剩余时间**：state 2/3 的 `duration_s` = param（激活持续 / 冷却秒），`ends_at` =
  `clock + param`；播放时刻 t 剩余 = `clamp(ends_at − t, 0, duration_s)`（Rust 辅助
  `remaining_s_at(t)`）。state 1/255 无倒计时。**派生值以服务器后续 state3/state1 为准**
  （实测 state3 可比 state2+param 早约一个包钟；复活/重置时 state1 可提前）。
- **未使用 vs 已就绪**：两者 raw state 都是 1；`ever_activated` 标记该 (eid, wire) 此前是否
  激活过。`slot` = loadout 消耗品槽位 0..2（模式能力/未知线码 None）。
- **给养注册透传**：Type32 flag=0 流同时携带给养注册/拆除（state1/255、param=-1）；
  原样透传，消费方按 `slot`（给养无 loadout 消耗品槽位）过滤，HUD 不会把给养当消耗品。
- **证据**：J39 实测肾上腺素 state2 53.55（dur20）→ state3 73.46（cd68.376）→ state1
  141.85；修理箱瞬发 state2/3 65.49（cd64.103）→ state1 129.52；GravityJump 65.82
  （cd21.368）→ state1 87.19；均闭合到包钟精度。合成测试覆盖定时/瞬发/复活提前
  state1/teardown/未知 state。
- **消费方**：`consumables[]` additive（旧字段 `state`/`param`/`logical_item_id` 不变）；
  WotbTools canonical `ConsumableTransition` 目前只带 state，需在 pin bump 时携带
  `endsAt`/`duration`/`everActivated`/`slot`，`consumableRuntimeSlotsAt` 才能显示倒计时。
  给养事件从消耗品列表移除后，原先 null 身份的噪声消失（无有效状态语义损失）。

### 射击复现匹配与配件解析（2026-10-23）

- **死亡目标/残骸命中剔除**：其他玩家路径在 method8 绑定后按 HP 事件链检查受击方开火前
  是否已死亡（0.1s 容差吸收时钟量化，同 tick 击杀保留）；已死亡 → 按 miss 处理
  （`target_eid`/`target_name` 置空，保留 method20 弹道/地形落点），新增
  `ShotQuality.target_dead`（skip-when-false）与 `OtherShotsExtraction.skipped_dead_target`。
  作者路径同时检查 method38 `TARGET_ALREADY_DEAD (0x0002)` 与 HP 终态。修复内容：
  GB109 样本 6 发、GB48 1 发残骸命中不再发布为活目标（如受击方为已死亡的 P46）。
- **Type5 loadout 描述符数量**：`0A KK` 的 KK 实测 3..=7（旧实现只接受 6..=10，
  少带消耗品/给养的玩家整条 loadout 被丢弃，射击复现无法自动识别校准弹）；
  解析放宽到 1..=10，观察者/非战斗实体由 eid/class/结算花名册过滤，不按 KK 猜身份。
  **装备检测不再依赖 `0A KK` 描述符块**：只认 `0B <n>` 配件串 + `0C 00 0D` 帧尾，
  描述符块缺失/数量不认识时 `items` 为空但 `equipment` 仍采集（XM551 #30 实测
  `0A 04` + 9 件串；校准弹 103 正常识别）。
- **`game_hit_result=4` 保持 raw**：按
  [wotbtools-cross-reference §三.2](wotbtools-cross-reference.md) 裁决，4 的语义未定，
  不得命名跳弹/履带/击穿；消费方（WotbTools）显示「结果未定（4）」并从结果对照中排除。
- **射击复现无主装甲链门禁**：`PenetrationRequest` additive `require_primary`（默认 false
  保持 BlitzKit 相机点击语义；射击复现传 true）。无 hull/turret/gun（0mm Primary 仍算）
  且非 HE/非跳弹时，末层履带/炮管/间隙甲穿透不再返回 PEN + 全额伤害；Rust `/api/penetrate`
  与 WotbTools `penetration.js` 同口径。
- **碰撞数据口径（J20 #77 排查）**：`collision_boxes` 四盒**直读客户端 Parameters YAML**
  （hash6 量化框；hull/turret 的选段用 models.pb 模块→节点映射，数值与 YAML 逐值相等），
  `collision.glb` 是 CollisionMeshes `.sc2/.scg` 的装甲三角网格——两者都是客户端解包、
  **不是 BlitzKit**；部件盒不是网格 AABB（738 辆中 287 辆完全相等，其余主要在 +z 差，
  中位 20.8mm）。射击复现盒缺失改为 fail-closed，不再按网格自算 AABB。J20 #77 的 27.5mm
  盒-网格差不是选板原因：换 GLB 盒重跑仍为 plate3/RICOCHET，且全量换框会让首发板匹配
  488→457、部件匹配 577→502。详见
  [回放与射击逆向总集 第四篇 §6.3「固有差异界限」](回放与射击逆向总集.md) 与
  [game-data-sources §2.4](game-data-sources.md)。
- 行为变化随本轮 **v0.4.11** 发布 WASM；WotbTools 需 pin bump 后生效。

### 文档勘误与代码注释体检（2026-10-24，纯文档/.gitignore，无行为变化）

全仓文档对照现实逐条核查后修复过期事实（权威口径以被引文档为准），并完成两仓代码注释/
工作区体检。**修改面**：仅 docs/、README.md、.gitignore；Rust/Python 代码零改动
（clippy `--workspace --all-targets` 零警告，无需动）。
- **数字过期**：v0.4.7→v0.4.11（data-inventory §2.2）；有意分歧车辆 23→**111 辆**、
  `model` 等价 733/735→**623/735**（data-inventory §一 #8、decoupling-status §1、
  local-model-export §0/头部、feasibility-glb 头部——与 local-model-export §0 表对齐）；
  悬挂 725/735→**728/738**（tank-suspension-client-re §七）；t11 线上 release 名补
  `-destructibles` 后缀（data-inventory §1b）。
- **COS→Alibaba 残留**：local-model-export「工具链（发布链）」的 COS 上传命令改为指向
  Alibaba origin 流程（game-data-sources §5.2）；「包与 COS 随发」措辞更正（local-model-export
  头部、decoupling-status §1）；map-lighting-plan §九 加留档注记（清单不回勾、COS 链已废弃）；
  feasibility-track-marks §二「COS 未同步」按其 §五实施状态回写。
- **自相矛盾/指向漂移**：game-data-sources §5.6 删「Android 再走 ≤1024² 派生」（与本节结尾
  及 data-inventory #10b 矛盾）；map-render-align-audit TL;DR/§三 计数 23/19→**33**（后续追加
  B6-B8/D3-D8/P3 未回写）、重复编号 D5（贴地贴花）改 **D8**；README「契约第 6 节」失效引用
  改指 replay-wasm lib.rs 文档注释 + WotbTools contracts/agent/replay-facets-v2.md；
  「总集 §6.3」歧义（两处 §6.3）标注为第四篇；decoupling-status 冻结故障行指向 §5 的死链改指
  data-inventory §一 #4。
- **注释体检结论（两仓）**：本仓 Rust/Python 注释纪律良好——零被注释掉的死代码、零过期
  TODO（仅 2 处有效 TODO/占位）、横幅仅存在于验证探针 binary 且承载分节语义，**不做删减**
  （注释均为口径/理由载体）；WotbTools（对照 origin/main）frontend+common 零 TODO/FIXME、
  零死代码块、无违规归档目录，其 pin `deploy/agent/source.json` 已是 v0.4.11 无需 bump。
- **.gitignore**：补 `tmp_wi_probe/`、`tmp_pw/`（`tmp_*` 通配只覆盖 txt/json，两个探针目录
  此前以未跟踪状态挂在 git status 里）。
- **遗留提示（2026-10-24 记；2026-10-29 本地清理后更新）**：本地调查产物 `tmp_analysis/`
  与 `investigation/` 按仓规不入库、可按需清理。2026-10-29 已清理调试类残留约 **360 MB**
  （facets 对比基线 113M、`re/shaders/` 贴图提取副产品 139M、`map_dbg_*`/`map_reexport_*`
  88M、`verify_*`/`pb_trial`/`screenshots` 约 10M、`host_delta` staging 8M、`.git` 垃圾
  临时包）；研究类工作台（RE 反汇编转储、客户端 shader 源码、`client_dump/`、研究扫描
  输出）按"研究内容不删"保留，`tmp_analysis/` 现 31M、`investigation/` 41M 原样保留。

### 回放血量链：隐藏段（盲炮）掉血在二次点亮兑现（2026-10-26，解析器行为修正，v0.4.12→v0.4.14）

丢视野期间挨的盲炮/视野外伤害此前**完全脱离回放血量链**：Type4 隐藏段零更新
（type=7/8/10 全断），method1 事件只覆盖在场段，而重入 Type5 物化快照的当前血量
（`AoiPresence.hp_raw`，offset51 重广播语义）此前只透传给评审切面、未并入
`hp_series`——坦克二次点亮后血量链停在丢视野前旧值，直到下一次受击才被动修正，
3D 血条看不出隐藏段掉过血（**J20 样本实测：CN_LEVITHAN 在场末 1192 → 重入快照 348，
隐藏段缺 844 点，链上无任何体现**）。

- **修复**：`ReplayModel::scan` 把全部血量证据（`initial_hp` 种子 + method1 事件 +
  每个在场段开段 Type5 物化快照）**统一按时间合并（同钟快照在前，与客户端
  `onEnterAoI` 物化先于属性更新同构）、最后做一次相邻同值去重**，快照血量在
  `t_in`（二次点亮时刻）落台阶。哨兵族按 `hp_terminal_normalized` 钳 0（与 method1
  显示口径同判，死亡面权威仍在 `hp_state`/prop1）；无锚点实体（首物化短包）以首个
  带血量快照为链起点。**凶手归属 fail-closed 不做**（隐藏段无 method1 来源，证据链
  不足不猜）。**两条构建不变式**：①合并顺序（v0.4.13 修正 v0.4.12 的先去重后并入
  缺陷）——去重必须在全部证据并齐之后，快照夹在两条同值 method1 之间时（隐藏段死亡 +
  复活回满血再受击、值恰同受击前），先去重会吞掉后一条真实受击；②死亡证据分离
  （v0.4.14 修正 v0.4.13 的登记次序缺陷）——method1 归零是否立 `zero_hit` 看上一条
  method1 更新的值（同值归零 = 同一次死亡的 overkill 重复），与夹在中间的终态快照
  无关，否则残骸重入场景的死亡归属被吞。
- **证据与验证**：合成包流 6 条单测锁定（隐藏段掉血兑现/无变化去重/终态哨兵钳 0/
  无锚点起点/快照分隔同值 method1 保留后条）；13 份仓内样本探针（血量链 vs 重入快照
  逐段比对）基线 1 处脱节 → 修复后 0 处，J20 样本血量链在 t=187.25 出现 348 台阶、
  191.33 归零闭合。
- **影响面**：`PlaybackData.vehicles[].hp`（3D 血条曲线）在有隐藏段掉血的车辆上新增
  台阶点（普通回放 v0.4.13 与 v0.4.12 输出逐位一致，仅复活/同值边界修正）；切面 v2
  形状不变；AI 投影 golden 不受影响（投影不走 `hp_series`）。WotbTools 随 pin bump
  生效，3D 血条在二次点亮时出现台阶属预期修正。

### 数据面

- **版本变更总览：语义 diff 工具 + 本地 `/diffs` 通道 + 线上 mechanics1 对齐（2026-11-27，数据面 + 工具 + 文档）**：线上 `11.22.0` 已在 r2 之后前进两级——**r3**（2x 坦克图，743 件）与 **mechanics1**（新增 `data/tankMechanics.json`，并给 187 份 `tank/*.json` 补 `mechanics` 字段；`delta.json` base=r3，1 added + 187 modified）。本机 `release/asset_pack_11220` 已从 r2 逐文件同步到 `11.22.0-20261126-mechanics1`（931 件 / 13.4 MB，逐文件 sha256 校验），全量 `verify --pack --full` **7843 件 / 4.53 GB PASS**，`content_digest sha256:7edf65be…`、`manifest_sha256 4976f44f…`；`release/asset_pack`（11.21.0）检出 **187 份陈旧 `tank/*.json` + 多余 `data/tankMechanics.json`**（旧导出器世代），已按 `11.21.0-20261125-ui1` 回拉修复并移除多余文件，**7810 件 / 4.51 GB PASS**；`release/versions.json` 重新生成（default `11.22.0`=mechanics1；`11.4.0.138-r5` 预览别名手工合并且保留）。**新工具 `tools/version_diff.py`**（`--lineage data/version_lineage.json --datasets-root release/datasets --out release/diffs --all --strict`）：按**语义键**比较相邻主线 dataset，输出 `release/diffs/index.json` 与 `diffs/<from>__<to>/<fromRelease>__<toRelease>/{meta,summary}.json`、逐车 `tanks/<id>.json`、逐图 `maps/<id>.json`、`items.json`。配对规则：配置按 `(turret_local, gun_local)`（`turret_name` 为空，名字只作回退；重复键 fail-closed）、弹种按 `type`、发动机按名字、研发模块按 `(category, name_en, level)` 且 unlock stem 解析成显示名、科技树 `sourceModule` 同法解析、地图按仓库 `map_index.json` 的 `space` 聚合（11.22 变体目录自指 `variantKey`，不得当新图；36 space vs 43 key）、destructibles 逐实例比较 `collision.health`/`type.health`/`collision_type`/原型/名称/位置。内部 ID（`shell_global_ids`、`localId`、`stem`、`gameVersion`）不参与比较；单侧出现字段进 **schema 桶**（如 `mechanics:187`、`stats.clip:249`、`skills.effects.lobbyIcon:20`），展示层重生成（2x 图标 / `map2d` / cover / ground）与 3D 产物（模型 / 悬挂 / 履带）分桶，纯模型车进 `modelOnly`，未解析引用列出并在 `--strict` 下失败。**真实结果**：`11.21.0→11.21.0_1` 仅 +1（Relic D3），0 语义变化（Rinoceronte 仅模型）；`11.21.0_1→11.22.0` **+3 / -0 / ~19 辆（装甲 5、配置 10）、仅模型 7、地图 36、schema mechanics 187 + stats.clip 249、unresolved 0**；物品面 consumables 4 / provisions 9，科技树边 0。测试 `tools/test_version_diff.py` 15 例覆盖本地 ID 配对 / 重复 fail-closed、ID 噪声、装甲板、schema 桶、stem 重命名、地图变体、destructibles、lineage、集成、配置 chip 契约与新增配置。**本地通道**：`scripts/serve_asset_pack.mjs` 新增第 5 参数 `diffsDir`（默认 `release/diffs`）并静态伺服 `/diffs/...`；WotbTools 侧页面 `?view=agent-version-diff` 已按本契约实现——新增/移除坦克用百科同款紧凑卡（8:5 封面 + 内容框裁剪），参数变化逐车内嵌旧/新对照（条目名与坦克百科参数面板同源，含研究子树模块统计），装甲章节**内嵌双版本装甲厚度视图**（WebGL 厚度着色 + 变动板面高亮填色 + 左右滑杆切换两版，类似 blitzinfo；`ArmorComparisonViewport` + `armorComparisonModel/Scene`），地图保留前后底图滑杆，研发/物品/技术记录折叠页尾；前端归 WotbTools，本轮不发 WASM、不需 pin bump。**发布状态**：`/diffs` 已在 2026-11-28 上线，见本页最新进展。发布时必须整棵 tree 与两个 dataset 的 `release` 绑定，页面会读取 `/v/<id>/version.json` 校验并在不一致时告警，禁止用旧 diff 冒充新 release。**波及面**：WotbTools 新增页面 / 导航项，属 bundled frontend 变更，按 Version-as-Code 递增到 **5.8.0**（release note 已把 `/diffs` 发布标为发布前置）；WASM pin 与解析契约不动。
- **坦克封面改用客户端 `@2x` 高清档（2026-11-26，数据面 + 导出器 + 契约）**：客户端 `Gfx/UI/BigTankIcons/` 每张封面都有 1x 与 `@2x` 两档（11.22：1171 对）；`@2x` 是**真实高分辨率资源**而非 1x 放大——对 1x 做双三次上采样后比高频细节，`@2x` 原图为 **1.33–1.54 倍**（T-34 / PzIV / Type59 / M48A1 / IS-7 实测），11.22 的 742 辆车 **742/742 全部有 `@2x`**，不存在覆盖取舍。**导出器**：`tools/export_tank_icons.py` 自本 commit 起**默认取 `@2x`**（1x 仅在缺失时回退；`--use-1x` 显式回退旧口径，`--use-2x` 保留为兼容无操作）；`apply_data_version.py` 的审定封面目录（`data/tank_image_overrides`）字节比对显式 `--use-1x`——该目录的 `placeholder_sha256` 与 8 张审定图都以 1x 为基准，2x 化须另做目录刷新，不能在这里绕过门禁。**数据面（本地按 11.22 pb 重导）**：742 张封面 **4.0 MB → 11.3 MB（+7.3 MB）**，画布 `553×(256×128) + 189×(128×128)` → **`550×(512×256) + 192×(256×256)`**；`tank_images/crops.json` 同步重算（742 条 / 50,330 B，逐车 `canvas_w/canvas_h`），包 manifest 仍 **7842 件 / 4526.3 MB（+7.28 MB，件数不变）**。**消费契约**：WotbTools 已按 `crops.json` 的逐车画布算展示框（`tankIconCrop.js`），无需前端改版，也**不得写死 256×128**；8 张超测审定封面（`data/tank_image_overrides/covers/*.webp`，256×128）继续原样覆盖，2x 化时其余车为 512×256 / 256×256 的混合画布也由同一契约处理。**验证**：742/742 `iconPath` 命中、`tier` 全 2x、0 缺失；crops 计数与图标 1:1；`tools/test_export_tank_icons.py`（档位选择 / 1x 回退 / 两档同键 / 混合画布内容框）。**波及面**：所有 dataset 的 `tank_images/**` + `crops.json` 随下一次 pack 重导更新（默认 11.22.0 的 742 张已随本 release 更新；11.21 与超测通道保留旧包直到各自重发）；无解析器 / WASM / 前端改动。**origin 已发布（2026-11-26）**：基于 r2 的 release **`11.22.0-20261126-r3`**（digest `sha256:0227a370…`，manifest 7842 件 / 4526.3 MB，`delta` **743 处 = 742 图标 + `crops.json`**，其余 7099 件逐字节复用 r2）；`asset_release verify --pack --full` PASS（742 辆）、`asset_store adopt` + `verify --full --links` PASS（255,481 条 / 10,152 对象）、`dataset.sh link --dataset 11.22.0 --release 11.22.0-20261126-r3` PASS（default 仍 11.22.0）；公网 `/versions.json` → r3，14 条跨族抽样（tank_images / crops / data / glb / map / ui / research / suspension / tread / tank / index）sha256 **14/14 一致**、根 `current` 与 `/v/11.22.0/` 同验，WotbTools `deploy/assets/verify.sh` PASS；对象库 **10,154 对象 / 6434.7 MB**、41 release 逻辑 **182.9 GB**（去重 96.5%，gc 清 1 个无引用对象）。
- **车辆机制（TankMechanics）数据面 + 坦克百科机制标签 / 装甲查看器突击弹（2026-11-26，数据面 + 前端消费）**：按用户需求把客户端**逐车机制清单**与**官方机制文案**接入坦克百科详情页，并在坦克百科与装甲查看器中按距离显示 TrayShell（突击弹）的期望伤害。**数据权威**：`Data/3d/Tanks/Parameters/<nation>/<stem>.yaml` 的 `mechanics:` 流式列表（客户端 hangar `VehicleParamsPanel` 同源）——11.22 客户端 771 份 Parameters 中 **187 辆 / 15 种机制 / 206 条声明**（`LTCamo` 120、`AlteredSpotDuration`/`InternalTrack`/`ReserveAmmo` 13、`ShotDispersionStabilizator` 12、`ImprovedDetection` 9、`MovableArmor`/`TrayShell` 6、`WithoutCrew` 3、`DesertPower`/`ATGM`/`DraculaTrack`/`NotDamageModuls`/`DoubleShot` 2、`TripleShot` 1；17 个未桥接 stem 的 19 条声明跳过，原始 YAML 口径 225 条）；文案取 `Data/Strings/{en,zh-Hans,ru}` 的 `TankMechanics/*`，缺 `MovableArmorDescription`/`TrayShellDescription` 由官方运行时覆盖层（`stufficons.wgcdn.co/localizations/<lang>.yaml`）补齐，三语全量；`AlteredSpotDuration` 的文案键按客户端 UI 映射为 `ReducedSpotDuration`。**TrayShell × 6**（`R121_KV4_KTT` 28417、`Pl30_SDP_Wz58T` 19073、`Pl28_SDP_Wz_60` 19329、`Pl29_NC_Wz_70T` 19585、`Pl27_SDP_Wz_66T` 19841、`Pl120_Wz61_Ussar` 23169）：车辆 XML `<extras><trayShell>` 给出 `kinds=ARMOR_PIERCING_CR` 与 4 段 `50/120/200/720 × 1.4/1.2/1.0/0.8`；`distance` = 段上界，最后一段 720 为最大射程（倍率自 200 m 起算），只作用于 APCR（标准/金币）。**实现**：新增 `tools/export_tank_mechanics.py`（Parameters + XML 结构折算 `ParamName1..10` 与客户端 `localizationValues` **逐字比对**，不一致 fail-closed；`--fetch-localizations` 可下载覆盖层）→ `data/tank_mechanics.json`（15 种机制 × 三语标题/说明 + 187 辆清单 + 来源 sha256）；`scripts/export_asset_pack.py` 复制为包内 `data/tankMechanics.json`（缺文件 fail-closed）；Rust `tank_configs.rs` 读同一文件把**车级** `mechanics` 注入 `tank/{id}.json` 顶层（无机制省略、不复制进 config）。**前端（WotbTools `feat/tray-shell-mechanics`，`wotbVersion` 5.7.3）**：详情头卡（等级/国籍/种类 + 研发入口）新增机制标签：默认只显示名称，点击打开小窗口显示原文（标题/说明按当前语言，`%(ParamNameN)` 由车级 `localizationValues` 替换，缺文案显式提示）；火力卡弹种明细新增 TrayShell 逐段期望伤害表（≤50 / 50–120 / 120–200 / ≥200 m，按配置器平均伤害 × 倍率）；装甲查看器 HUD 增加当前距离伤害与倍率徽标，判定链 `judgment` 用**射手**机制按同一距离（射击复现 = 服务器弹道长度；静态检视 = 相机→命中点）缩放平均伤害（模块伤害不缩放）。**验证**：`tools/test_export_tank_mechanics.py` PASS（15 种机制 / 6 辆分段锚定 / 三语齐全 / 无绝对路径 provenance）；`cargo test tank_mechanics_follow_client_parameters` PASS（28417 结构、28689 三机制顺序、无机制车省略）；`tank_data` 重生成 738 份、28417 顶层含 `mechanics` 且 config 不含；WotbTools `tankMechanics` 10 项纯函数/接线守卫、`ArmorShotHud` 16 项、坦克百科 51 项、装甲查看器 95 项、机制标签/参数面板/文案 25 项、`npm run typecheck` 全 PASS。**波及面**：仅新增字段/文件（additive）；不改 WASM pin、不 bump 本仓 release 版本。**origin 已发布（2026-11-27）**：基于 r3 的 release `11.22.0-20261126-mechanics1`（7843 件，digest `sha256:7edf65be…`，manifest `4976f44f…`，delta **188 处 = 187 辆 tank + `data/tankMechanics.json`**，其余 7655 件逐字节复用 r3）；`asset_release verify --pack --full` PASS（742 辆）、`dataset.sh link --dataset 11.22.0 --release 11.22.0-20261126-mechanics1` PASS（default 仍 11.22.0）、公网 188/188 文件 sha256 一致、WotbTools `deploy/assets/verify.sh` PASS；对象库 10,342 对象 / 6436.7 MB、42 release 逻辑 187.4 GB（去重 96.6%）。机制文案/枚举变化必须重跑导出并显式补 `MECHANIC_TEXT_NAME`（未知机制/段数 fail-closed）。详见 [game-data-sources.md](game-data-sources.md) §2.10。
- **版本变更总览：语义 diff 工具 + 本地 `/diffs` 通道 + 线上 mechanics1 对齐（2026-11-27，数据面 + 工具 + 文档）**：线上 `11.22.0` 已在 r2 之后前进两级——**r3**（2x 坦克图，743 件）与 **mechanics1**（新增 `data/tankMechanics.json`，并给 187 份 `tank/*.json` 补 `mechanics` 字段；`delta.json` base=r3，1 added + 187 modified）。本机 `release/asset_pack_11220` 已从 r2 逐文件同步到 `11.22.0-20261126-mechanics1`（931 件 / 13.4 MB，逐文件 sha256 校验），全量 `verify --pack --full` **7843 件 / 4.53 GB PASS**，`content_digest sha256:7edf65be…`、`manifest_sha256 4976f44f…`；`release/asset_pack`（11.21.0）检出 **187 份陈旧 `tank/*.json` + 多余 `data/tankMechanics.json`**（旧导出器世代），已按 `11.21.0-20261125-ui1` 回拉修复并移除多余文件，**7810 件 / 4.51 GB PASS**；`release/versions.json` 重新生成（default `11.22.0`=mechanics1；`11.4.0.138-r5` 预览别名手工合并且保留）。**新工具 `tools/version_diff.py`**（`--lineage data/version_lineage.json --datasets-root release/datasets --out release/diffs --all --strict`）：按**语义键**比较相邻主线 dataset，输出 `release/diffs/index.json` 与 `diffs/<from>__<to>/<fromRelease>__<toRelease>/{meta,summary}.json`、逐车 `tanks/<id>.json`、逐图 `maps/<id>.json`、`items.json`。配对规则：配置按 `(turret_local, gun_local)`（`turret_name` 为空，名字只作回退；重复键 fail-closed）、弹种按 `type`、发动机按名字、研发模块按 `(category, name_en, level)` 且 unlock stem 解析成显示名、科技树 `sourceModule` 同法解析、地图按仓库 `map_index.json` 的 `space` 聚合（11.22 变体目录自指 `variantKey`，不得当新图；36 space vs 43 key）、destructibles 逐实例比较 `collision.health`/`type.health`/`collision_type`/原型/名称/位置。内部 ID（`shell_global_ids`、`localId`、`stem`、`gameVersion`）不参与比较；单侧出现字段进 **schema 桶**（如 `mechanics:187`、`stats.clip:249`、`skills.effects.lobbyIcon:20`），展示层重生成（2x 图标 / `map2d` / cover / ground）与 3D 产物（模型 / 悬挂 / 履带）分桶，纯模型车进 `modelOnly`，未解析引用列出并在 `--strict` 下失败。**真实结果**：`11.21.0→11.21.0_1` 仅 +1（Relic D3），0 语义变化（Rinoceronte 仅模型）；`11.21.0_1→11.22.0` **+3 / -0 / ~19 辆（装甲 5、配置 10）、仅模型 7、地图 36、schema mechanics 187 + stats.clip 249、unresolved 0**；物品面 consumables 4 / provisions 9，科技树边 0。测试 `tools/test_version_diff.py` 15 例覆盖本地 ID 配对 / 重复 fail-closed、ID 噪声、装甲板、schema 桶、stem 重命名、地图变体、destructibles、lineage、集成、配置 chip 契约与新增配置。**本地通道**：`scripts/serve_asset_pack.mjs` 新增第 5 参数 `diffsDir`（默认 `release/diffs`）并静态伺服 `/diffs/...`；WotbTools 侧页面 `?view=agent-version-diff` 已按本契约实现——新增/移除坦克用百科同款紧凑卡（8:5 封面 + 内容框裁剪），参数变化逐车内嵌旧/新对照（条目名与坦克百科参数面板同源，含研究子树模块统计），装甲章节**内嵌双版本装甲厚度视图**（WebGL 厚度着色 + 白色轮廓高亮改动板件 + 左右滑杆切换两版，类似 blitzinfo；`ArmorComparisonViewport` + `armorComparisonModel/Scene`），地图保留前后底图滑杆，研发/物品/技术记录折叠页尾；前端归 WotbTools，本轮不发 WASM、不需 pin bump。**发布状态**：`/diffs` **尚未发布到 `assets.wotbtools.com`**；发布时必须整棵 tree 与两个 dataset 的 `release` 绑定，页面会读取 `/v/<id>/version.json` 校验并在不一致时告警，禁止用旧 diff 冒充新 release。**波及面**：WotbTools 新增页面 / 导航项，属 bundled frontend 变更，按 Version-as-Code 递增到 **5.8.0**（release note 已把 `/diffs` 发布标为发布前置）；WASM pin 与解析契约不动。
- **客户端 11.22.0 正式版数据面全量导出 + origin 发布（2026-11-26，数据面 + 提取链 + 发布；已被 2026-11-27 的 mechanics1 取代）**：Steam app 444200 公共分支 buildid **26588673** / Windows depot manifest **7030987145872185581**（2026-11-25 11:17 UTC 入库）与本机逐字一致，conf `regions_11.22.0.yaml` 双 host 200（`11.22.1/2` 404，无 SmartDLC `s*` 补丁）——正式版 11.22.0（`11.22.0.1379_7407169 release/11.22.0`）已上线。**源根 = 纯 `Data/`**：11.22 基础包**原生含 Relic D3（`Oth99_Relic` XML / list id 98 / 图标 / 皮肤）**，11.21 的 `packs/` 覆盖层（s11.21.0_1，474 件）是上一版本产物，不得再叠加（其 `camouflages.yaml` 等与 11.22 字节不同）。dataset **`11.22.0`**（release `11.22.0-20261126-r2`）：**742 辆**（739 基线 + `Cz30_TBT` 23681 / `GB144_Cutter` 26193 / `A201_Jezevec` 31009；`data/tank_id_bridge.json` 同步 738→742，slug 取自 BlitzKit 同版 pb）、manifest **7842 件 / 4519.0 MB**、`content_digest sha256:28b73552…`、默认通道。**提取链修复（与本条同 commit）**：①`extract_vehicles.rarity_flags`：收藏身份改以客户端 tags 的 `collectible` 标记为准（金币价只定 premium）——`A201_Jezevec` 的 list 条目 `7500<gold/>` 后跟 `<price>0</price>`（重复标签 last-wins），旧口径会把它降级成普通车（BlitzKit 同版判 collector=True）；其余 741 辆逐字段零变化（回归 `tools/test_extract_rarity.py`）。②`export_tank_suspension` 支持 11.22 新载体 `suspension.physicalWheels`（逐轮 flow 列表；映射 `flag=movable / a=up / b=down`，与旧 12B base64 `wheels` 在同车跨版本逐轮一致；`outside/trackIndex/trackOffset` 语料恒 `false/0/0`，非零 fail-closed）——修复 7 辆（WZ-132 / Kranvagn / Tiger II / E-100 / T54E2 + 2 新车）被判 `empty_suspension` 并删除旧文件（回归 `tools/test_parse_physical_wheels.py`）。**提取值校验**：`extract_vehicles --all` 742/742 失败 0；BlitzKit 主站 pb 同版 **742/742 全交集、0 单边**（`tanks.pb` 622805 B / `models.pb` 437421 B / gunMask 477 条）；差异仍为已知类（部件盒 bbox、mask_slice additive、119 枪序研发序），唯一实质修正 = 上述 `is_collector`。**plan（`--strict`）**：added 290 / changed 1343 / removed 70、**unmapped 0 / unresolved 0**。11.22 新增客户端数据面按语义归类——`Materials(\.custom)?/`→`client-materials`、非 en/zh-Hans Strings→`client-locale`、`replays/`→`client-replays`、`Configs/TechTree/<nation>/<stem>.yaml`→`techtree`、`XML/destructibles.xml`→`maps-types`（全局类型库；`MapsHandler` 据此重导**全部 55 个 key** 的 destructibles）、`XML/item_defs/tankmen/`→`research-crew`、`_skinN` 图标→`tank-icons-skin`（皮肤图不进包）、根配置/`item_types.xml`→`client-config`；`3d/Maps/chest_*|chestball`（注册表未变）→`map-client`；开发车 `Grille_15_L63`/`VK10001P`→`vehicle-unreleased`；20 个 tutorial/bot/secret TU（base/new 均在名册、bridge 外）→`vehicle-excluded`，名册内新出现的仍 fail-closed（回归 `test_plan_data_version.py`；判定用客户端 list.xml 名册 vs bridge，不做内容统计）。**apply**（`--maps-all --keep-work`）：vehicle-assets 71 模型 / 64 悬挂 / 71 履带 / 3 图标；core 742 辆全量重算（`tank/` 266 件变化、`game_data/` 13 件）；research **全量重导**（增量 merge 只覆盖 bridge 车，主版本必走 `export_research_loadout --with-research-graph`：25 件变化——`meta.gameVersion` 11.22.0、**客户端 11.22 引擎 `localId`/`stem` 批量重命名**（`Maybach_HL_*_N`；engines.xml 实测新增）、tech_tree 边/盒更新；另补齐多炮 `stats.clip`——客户端内联 `<clip>` 一直存在，旧包因历史导出器未输出而缺失，本次全量重导随包）；地图 **36 space 整表重导**（26 space 场景内容变化 + destructibles.xml 全局类型库；同类水面 HIGH 参数 11-17 起未随包，必须全图一致）、7 个变体目录重建、43 key 2D/封面重跑。**11.22 地图面实际变化**（与导出器升级分开核对）：①26 space 的 `.sc2/.scg` 重序列化，导出语义仅 **`env_spaceship.sc2` 从全部 32 个 scenery key 移除**（每图精确 −137,360 B 网格；客户端同时删掉 `00_shared_content/environment/spaceship/` 7 张纹理）——terrain 高度图/边界/实例数、grass、ground.layers 逐字节不变；②`holland`/`canyon`/`forgecity` 的 `.lka` 更新（serverId 变动 1/2/12 条）；③`XML/destructibles.xml` **83 条原型变化**（rudniki 20 / fort 7 / himmelsdorf 7 / karieri 11 / skit 5 / grossberg 14 / neptune 19；health 3 条 5→150 与 2×5→1，matName 82 条 66 wood→ground、7 metal→ground、7 stone→ground、2 wood→metal）；④碰撞边界实体 `invisiblewall.sc2`（977）/`blocking_volume.sc2`（59）统一改名 **`CollisionVolume`**、`collision_type` **7→10**、z 随客户端变换抬高——**1,036 实例（20 个 base space 880 + 6 个变体目录 156）**，另 base key 13 个实例 `type.health` 更新（变体同值）。**r2 修正（2026-11-26 同日）**：`MapsHandler._materialize_map` 在逐 space 导出阶段就复制 destructibles，而全局类型库重导在其后，导致 36 个 base key 沿用旧实例表、7 个变体目录已是新表；补 `_install_base_destructibles`（重导后按 base key 覆盖，回归 `test_apply_data_version.py`），r2 相对 r1 仅 **34 条 `map/<base>/destructibles.json`**。**俯视重烘**：WotbTools `bake-ground-overhead.mjs` 对 36 个 base key 全部重渲（ground-pass 36/36、coverPct 100），归档 `release/overhead-bake`（旧 11.21 世代留 `release/overhead-bake-1121-bak`），`composite_overhead --all --write` 36/36 写回、`--verify` 36/36 `YX/ok`。**UI**：`export_ui_elements --all` 1665 件（+4：`icon_garagegear_m` 与 `icon_mark_garagegear_read` 各 @2x；其余 1661 件逐字节不变）。**发布**：r1 对象库 `import` **506 added / 7336 reused**（全清单 7664 unique / 4294.0 MB），`materialize` → `releases/11.22.0-20261126-r1`；r2 修正 `import` **34 added / 7808 reused**，`materialize` → `releases/11.22.0-20261126-r2`，两次 `asset_release verify --pack --full` 均 PASS；`dataset.sh link` + **default 移交 `11.22.0`**，`dataset.sh verify --full` PASS；公网 `/versions.json` default=11.22.0、release r2、manifest 与本地逐字节一致、29 条跨族抽样（data/tank/glb/map/map2d/cover/research/ui/suspension/tread/sound/index）sha256 **29/29 一致**、r2 四张 destructibles（rudniki/himmelsdorf/port/amigosville）逐字节一致、根路径 `current` 同验，WotbTools `deploy/assets/verify.sh` PASS（host Linux）。对象库 **9412 对象 / 6423.3 MB**，40 release 逻辑 **178.4 GB**（去重 96.4%）。**波及面**：默认 dataset 由 `11.21.0_1` 切到 `11.22.0`（`11.21.0`/`11.21.0_1`/`11.4.0.138-r5` 保留显式选择与回滚）；WotbTools 无需发版（数据驱动；版本选择器读 `/versions.json`）；旧 11.21 DLC 覆盖层在客户端登录同步新槽位前仍存在，但不再参与本仓导出。
- **客户端 UI 单图元素提取 + 资产 origin 发布：国家旗帜 / 勋章 / 技能图标（2026-11-25，数据面新增 + 工具 + 发布）**：新增 `tools/export_ui_elements.py`（`--group` 可重复 / `--all` / `--list`，**DLC 覆盖层优先**），6 组**显式路径白名单**（`flags` / `medals` / `crew-skills` / `ribbons` / `tournament` / `lobby-icons`）合并枚举 `Data/` 与 `packs/` 下的 `*.packed.webp.dvpl`，DVPL 剥壳即裸 RIFF/WEBP（VP8X 带 alpha），**同字节落盘、不重编码**；`@2x` 按客户端原名保留，输出 `data/cache/ui/<group>/…` + `_export_status.json`（client_version + 逐文件 src/out/bytes/sha256/width/height/overlay）。**实测**（客户端 `11.21.0.1235_7376187 release/11.21.0`）：**1661 件 / 20.8 MB 逻辑字节 / 0 失败**，逐文件与 DVPL 解包字节 **1661/1661 一致**（2 个 DLC 覆盖项 `icon_halloween_l[*]` 已按 packs 解析）；旗舰队 = 142 资源 / 284 文件（9 种角色前缀 × 17 个 sprite：9 国 + 7 子国家 + gold，`@2x` 142/142 配对），语义绑定取自客户端 yaml（`TankInfo/NationFlag.yaml` 的 `nationSprite`/`subnationSprite`、`FlagButton.style.yaml` 的 `bg-frame` 0–7），**不做名称猜测**。**资产服务器接入（同日发布）**：`scripts/export_asset_pack.py` 新增 `ui/**` 打包（缺目录/空组 fail-closed）；两个 11.21 dataset 由对象库物化新 release——`11.21.0-20261125-ui1`（7810 条 = 6149 + 1661，digest `sha256:0a3f619a…`）与 `11.21.0_1-20261125-ui1`（7817 条 = 6156 + 1661，digest `sha256:f69f70f8…`）。**不重复存储**：1661 条路径 → **1648 个唯一对象 / 20.7 MB**，13 个同内容路径硬链接（`tournament/tabpanel` 6、`lobby-icons` 5、`medals` 2、`ribbons` 2）；两 release 共享对象、第二个 dataset 零新增字节；超测 dataset 补到 WotbTools 实际消费的 34 条（ui2 22 + ui3 12；11.4.0.138 预览 ZIP Range 实测 **34/34 一致**，`import` added 0 / reused 34、**零新增字节**），其余 `ui/**` 未发布；发布后对象库 8872 对象 / 5307 MB，38 release 逻辑 169.3 GB（去重 96.9%）。**验证**：四 release `asset_release verify --pack --full` PASS（739 / 738 / 747 辆）；`asset_store verify --full --links` PASS（231955 条 / 8869 对象）；`dataset.sh verify` PASS；公网 `versions.json` 已指向最新 release，两 11.21 dataset 各抽 5 条 `ui/**`（含 `@2x`）sha256 **10/10 一致**、超测新增 12 条按 3 dataset × 12 条回读 **36/36 一致**。**重复内容核对**：WotbTools `tank-catalog/sources.json` 的 34 条客户端素材（22 图标 + 9 封面布旗 + 3 filter 补全）与 `ui/**` 对应文件 sha256 **34/34 一致**（远端 `/ui/flags/…` 与 `/ui/lobby-icons/…`）；WotbTools 已改为远端取用并删除全部 34 条随包副本（含旧 usa/china 素材；2026-11-25，`wotbVersion` 5.7.2，bundle 无 tank-catalog 图片）；列表卡片与详情封面用 `flag_tutor-tank_*` 作整幅背景（`TankCoverNation`，位于坦克图下层、不遮挡坦克），筛选控件统一用 `flag_filter_*`；`common/research/icons/**` 170 张与 `ui/**` 0 字节重复。**边界**：图集类（`InventoryIcons/`、`DamagedModules/` 的 `texture0` + `.txt` 切片描述）不在本工具范围；WotbTools 侧 `assetProvider` 接线（含把构建期 `common/research/icons/skills` 改为远端取用）属 WotbTools 仓改动。**顺带修复**：`scripts/serve_asset_pack.mjs` 的 dataset id 正则漏 `_`（本地 `/v/11.21.0_1/...` 恒 404），已与 `asset_release.py` 对齐；本地 `release/asset_pack` 与 `release/asset_pack_11210_1_r2` 已硬链接加入 `ui/**`（不复制字节）并更新 manifest，`serve_asset_pack.mjs` 根路径与 `/v/<id>/` 均可取到。回归 `tools/test_export_ui_elements.py`（webp 头解析 / 剥壳同字节 / 坏 payload fail-closed / 幂等 / 组目录白名单 / DLC 覆盖与新增）。数据面细节（逐组文件数/尺寸/角色表/发布记录）见 [game-data-sources.md](game-data-sources.md) §2.9。
- **`11.21.0_1` SmartDLC 槽位充实：Relic D3 进包（2026-11-14，数据面 + 提取链扩充；origin 同日发布）**：登录同步后客户端把 `s11.21.0_1`（dc `7405732/3/4`）解包到 `%LOCALAPPDATA%/wotblitz/packs/`（474 件持久叠加层，同相对路径覆盖 `Data/`、新路径追加，退出不清除、随 DLC 槽位轮换），**dvpm 实际含完整车辆数据**——新收藏车 **`Oth99_Relic`（Relic D3，list id 98 → tank_id 25201 = `(98<<8)|113`，9 级 AT-SPG 收藏车，10000 金 notInShop，107mm 弹鼓泵动炮：clip 4/rate 15/长装填 42.5s/分段 20·7·7.5·8s，AP 262/242 穿 370 伤、HEAT 315/315 金弹 310 伤、HE 62 穿 460 伤，引擎 GMC V8 650hp，HP 1250+350，车体 16 板/炮塔 16 板）**，推翻两个旧定性：①11-11 条目"dc=贴图+文案+注册文案"不完备（BlitzKit 主站同版本 pb 已含 Relic 全量数值，其构建链 `Download client → Download SmartDLC` 显式应用同一通道）；②"dynloc 不含车辆名"被推翻（名字键只在 dynloc，`localizations/` 同步后仍 0 命中）。**提取链扩充（与本条同 commit）**：`extract_vehicles.py` 名字回退接入 dynloc 第三源（`Names.OVERLAY_DIRS`，`test_extract_names_dynloc.py` 锁契约）；`apply_data_version.py` 新增 `--pb-dir`（预构建 739 pb：core 物化 work/data 后先覆盖再 `update-data --offline`，roster 含新车且 models.pb 带新车装甲模型条目——core 原本只整表重写 tanks.pb、models.pb 恒从 base 复用，新车装甲查看器数据会缺失；vehicle-assets 逐车导出同读它）+ gunMask 判定重排（原"base vs out 恒真"会吞 `--gun-mask-slices`）；`plan_data_version.py` 新增平面 `vehicle-textures`/`vehicle-skins`/`map-client`/`client-fx`/`client-config` + CollisionMeshes `<nation>-<stem>` 与图标 `<nation>-<stem>`/`_skinN`/`@2x` 解析 + `--defer-maps` 显式延期；`sync_preview_research.py` t11 专属断言（upgradeProgression/abilities/312 census/tier≤10/旁路表）按 bridge 条件化、`previewGameVersion` 仅真增量时写；`reverse_pack_to_data` 条件复制 `upgrade_top_*.json`（堵 `*_top` 静默丢失）；`data_version_handlers.py` 修 vehicle-assets 删除作用域（suspension/tread 跟 params、icon 跟 icon_ids——model-only 变化不得连带删 params 派生件）；`test_dlc_packs.py` 真机抽查去硬编码。**构建（全部 work 目录，仓库 `data/` 与 `11.21.0` 不动）**：packs 快照（sha256 清单）→ 硬链接合并根（46163+474 件）→ `local_pb` 738 缓存 + 单车提取拼 739 → `emit_vehicle_pb`（tanks.pb +515B/models.pb +524B/gunMask 478 条）→ `plan --strict`（**以 packs 快照为增量根**：客户端登录还会把 135 个既有路径 DLC 文件**原地写进 `Data/` 本体**，以 Data 为基线会漏审计）→ `apply_data_version --pb-dir`。**变化面（manifest 逐件 diff）= added 7（25201 的 game_data/glb×2/suspension/tank/tank_images/tread）+ changed 10（tanks.pb/models.pb/tank_cache/tank_names/data_version 整表重写 + shellKinds 新全局弹种 136058/136314/136570 + crops 739 + `glb/17793/model.glb` + research meta/modules-other）+ removed 0**；It115_Rinoceronte(17793) 基础模型随 DLC 皮肤（Skin_02）更新重导（碰撞/参数未变，suspension/tread 保留）；**26 张对战图根场景文件被 DLC 替换**（引用本 DLC 新增的 `00_shared_content` 布局、不含 Relic/活动内容——客户端资源布局重构而非地图内容变更，原始字节仅存 Steam depot 无法本地定性）→ `--defer-maps` 显式延期（`maps-deferred` 52 件入 plan/data_version 溯源，包内地图保持 11.21.0 烘焙，待 11.21.1 全链重导时消化）。**验证**：提取值与 BlitzKit 主站 pb 逐字段对照 = 739 辆全交集、25201 仅炮塔 bbox z 2 处（已知部件盒类别）；`verify --pack --full` PASS（5972 件）；主机 stamp（`11.21.0_1-20261114-r1`，digest `sha256:4944aea4…`）/delta 17 处/`verify --full` PASS、`dataset.sh link` PASS（default 仍 11.21.0）、对象库 adopt+`verify --full --links` PASS（191044 条 / 7003 对象）。**波及面**：dataset `11.21.0_1`（r1 占位克隆保留回滚）；前端无需改动（数据驱动）；WotbTools 版本选择器选 `11.21.0_1` 即得 Relic。
- **默认 dataset 移交 `11.21.0_1`（2026-11-14，origin 状态变更）**：`dataset.sh default --dataset 11.21.0_1`——`versions.json` default= `11.21.0_1`、`current` → `datasets/11.21.0_1`（→ `11.21.0_1-20261114-r1`），`dataset.sh verify` PASS；本地 `catalog --default 11.21.0_1` 同步。**公网回读**：`/versions.json` default= `11.21.0_1`（三 dataset：`11.21.0`=738 保留回滚 / `11.21.0_1`=739 / `11.4.0.138-r5`=747 显式选择），默认通道 `/v/11.21.0_1/data/tank_cache.json` = 739 辆、`25201` = Relic D3。**口径**：`11.21.0_1` 是 11.21.0 的严格超集（738 基线逐字节复用 + 1 新收藏车），旧默认消费者零破坏；`11.21.0` release 保留，回滚 `dataset.sh rollback --dataset 11.21.0_1 --release 11.21.0_1-20261111-r1` 即回到占位克隆（等价于 11.21.0 数据面）。**波及面**：前端/文档 default 标记同步（本 commit）；`11.21.0` 与超测通道身份不变。

- **超测 t11r3（11.4.0.138）数据面 + `*_top` 弹种口径（2026-11-13，数据面 + 前端消费）**：新预览源 `WotBlitz_11.4.0.138_t11r3.zip`（20,878,922,119 B，Last-Modified 2026-11-12；`version.txt` = `11.4.0.138_7408695 11.22_supertest_tier11_6 WOTB_Win7`）实装此前 4 个 pending 位——`J77_Ho_Ri_4`（10593，japan）、`F135_AS_XX_40_t`（23361，france）、`G187_Taschenratte`（30737，germany）、`G189_Hirschkafer`（30993，germany），科技树 **312 节点 / 0 pending / 318 边**，dataset **`11.4.0.138`**（release `t11r3-20261113-r3`）。**两包 CRC 对比**（central directory，Range，不下载 20 GB）：added 216 / removed 3 / changed 143——车辆 XML **9 changed + 4 added**，组件仅 france/germany/japan 六类（弹种/炮/炮塔/底盘/发动机/电台），strings 20 语言全变（+39 键：4 个新机制文案 + 31 条 `tank_descr_param_*`），`tank_upgrade_attributes.xml` 新增 24 条属性图标引用，地图平面零变化。**7 辆既有车 XML 变化经逐字对比确认无属性改动**（都是 `<unlocks><vehicle>` 研发边 + 升级图标重指），因此 738 辆基线 `tank/*.json`/`game_data` 逐字节不变属正确结果，不是漏导。**新增逐弹 `*_top`（additive，卡片口径 = 无配件 + 强化树点满）**：`export_research_loadout.py` 新增 `upgrade_top_shell_bonuses()`（top 选择语义与 `upgrade_top_hp` 一致：全部非 alternative 节点 + 每组首 choice；只统计 `ShellPiercingPowerUpgrade` 近距与 `ShellDamageUpgrade`；slotIndex 缺失/负数 fail-closed），产出旁路表 `data/upgrade_top_shells.json`；Rust `tank_resolver.rs` 读它把加成叠加进 `tank_cache` 逐弹 `penetration_top`/`damage_top`（仅 XI；槽位数 > 顶级炮弹数即 fail-closed）。r2 相对 r1 仅 2 个文件（`data/tank_cache.json`、`data/data_version.json`），9 辆 XI 之外零变化；`test_upgrade_progression.py` 补 5 组用例（top 语义 / 远距不计近距 / 稀疏槽稠密化 / slotIndex 反例）。**起因（用户报障）**：坦克百科列表卡片用 `tank_cache` 基础值算 `pen_max`，与详情页（`projectTankUpgrades` 点满投影）不一致——Ho-Ri 4 卡片显示 298 而详情 320；包内弹种数据与客户端 `shells.xml` 逐值一致（AP 298/268、APCR 363/326、HE 84），**不是解析缺陷**，是卡片口径缺 `*_top` 字段。**验证**：本地 `verify --pack --full` PASS；主机 stamp/delta/`verify --full` PASS、`dataset.sh verify --full` PASS、对象库 `verify --full --links` PASS（160968 条 / 6972 对象）；公网 `versions.json` → `11.4.0.138 = t11r3-20261113-r3`，`tank_cache`/`data_version`/`manifest` 逐文件 sha256 **0 mismatch**，抽样读回 Ho-Ri 4 = `320/390/90`、非 XI 无 `*_top` 字段。**客户端数据异常（r3 登记）**：Ho-Ri 4 的升级节点 `tier11_dmg_main_gun_01` 在客户端 XML 里把 `SHELL_DAMAGE_SLOT_2` 写了 **两遍（30 / 55）且没有 SLOT_3**（全 9 辆 XI 仅此 1 处）；按客户端「同节点同名属性逐条叠加」语义，金币弹加成 +85 → 点满后 **APCR 625 > AP 600**、HE 拿不到那 +55。处置：**数值照原样保留**（不替客户端纠错），导出器把该异常登记进 `upgradeProgression.provenance.attributeDuplicates`（`[{techName, attribute, values}]`，无重复则不写字段），`sync_preview_research.py` 同步输出告警。r3 相对 r2 仅 2 件（`research/modules/japan.json` + `research/meta.json`），digest `sha256:634da494…`。**波及面**：dataset `11.4.0.138`（r1/r2 保留回滚）；WotbTools 侧同批适配（`pen_max` 优先 `*_top`、35 个强化/机制图标（`tools/export_augment_icons.py`）、4 机制 + 22 属性三语文案、机制面板 5 项基值绑定、投影后 `dpm`/`standard_damage` 随伤害与装填重算、`wotbVersion` 5.2.1）。**运维教训**：①`asset_store.py adopt --releases` 要传 **releases 父目录**（传 release 自身会静默 0 文件）；②往主机 `cp -al` 克隆树覆盖文件必须 `cp --remove-destination`，`scp` 直写会把共享 inode（manifest/version）写穿到上一 release——本次 r1 manifest 被 r2 内容覆盖后已从本地留存的 r1 manifest 断链恢复并 `verify --full` PASS；③`export_asset_pack.py --refresh-manifest` 从**仓库 `data/`** 取 `data_version` 语义块，预览包必须再用包内 `data/data_version.json` 重写 manifest 后 stamp。

- **数据版本命名对齐客户端 + 新增 `11.21.0_1`（2026-11-11，数据面 only；origin 已于同日发布）**：检测链（`tools/check_wg_update.py`）发现客户端 SmartDLC 动态内容 `s11.21.0_1`（2026-11-10 发布：dx11/astc 贴图 + 活动/offer 文案 + 新收藏车 Relic 注册文案，`dc_11.21.0_1_7405732/3/4`；Steam Windows manifest 全程未动——动态内容绕开 manifest）后，把 WotbTools 前端版本选择器的 dataset 命名对齐客户端自身命名：① dataset_id 字符集放宽允许 `_`（本仓 `asset_release.py` 与 WotbTools `useDataVersion.ts` 同款正则同步放宽；`_` 本就是 URL 安全字符）；② 新增 dataset **`11.21.0_1`**（release `11.21.0_1-20261111-r1`）：`pack_incremental.clone_base` 硬链接克隆 11.21.0 包（5965 件 0 复制）+ 复制 manifest + stamp；数据面与 `11.21.0-20261106-r2` **逐字节一致**（content_digest 同为 `sha256:9198d0ca…`，仅 version.json 身份不同）——动态内容走客户端运行时通道，待 11.21.1 客户端数据后充实该 dataset；③ dataset **`supertest` → `11.4.0.130`**（超测客户端自身版本号 `11.4.0.130_7400742`，label 仍"超测服"，release `t11p2-20261106-r8` 不变；下一轮预览按其客户端版本换新 id）；`11.21.0` **不改**——客户端对未打补丁基线的命名就是 `11.21.0`（`regions_11.21.0.yaml`），槽位自 `_1` 起（`s11.21.0_0.yaml` 双 host 404 实测）。**顺带修复本地 supertest 包漂移**（stamp 时暴露）：本地 `asset_pack_t11p2_preview` 为 r4 manifest/data_version + r6 世代 `research/meta.json`+3 modules 的混合态；对照线上逐文件比对定位后，按线上 r8 manifest 逐文件 sha256 回拉 4 个 r4 时代文件（`research/params/{format,structure}.json`、`research/strings/{en,zh-Hans}/research.json`），包内容与线上 r8 逐字节一致（6000/6000），manifest `data_version` 恢复 r6+ 语义块（`release/11.21.0+t11p2` + preview 身份 + 743），content_digest 复现线上登记值 `sha256:97f46b5a…`。**验证**：`test_asset_release.py`（新增 charset 用例）15 用例 PASS；本地 `catalog`（3 dataset，default=11.21.0）+ `verify --root` PASS；三个 datasets 链接穿透读 `index.json`/`version.json` OK。**波及面**：本地 `release/datasets/`（`11.21.0_1` junction、`supertest`→`11.4.0.130` 改名）与 `release/versions.json`；origin 发布（同日，WotbTools #947 合并 + `frontend.yml` 部署 success 后执行）：主机 bin 工具更新（`asset_release.py`/`dataset.sh` 含 `_` 字符集）→ `cp -al` 双 release（`11.21.0_1-20261111-r1` 克自 r2、`t11p2-20261106-r9` 克自 r8 作改名载体，release 不可变约定）→ 主机侧 stamp（digest 复现 `9198d0ca…`/`97f46b5a…`，verify --full PASS）→ delta 双双 0 变更（`--allow-dataset-change`）→ 对象库 adopt 0 新增（内容全部命中既有对象硬链接）→ `dataset.sh link 11.4.0.130` / `unlink supertest` / `link 11.21.0_1`。**公网验证**：`versions.json` 三 dataset（default 仍 11.21.0）逐项回读一致；三包 version.json 身份 + 每包抽样内容文件 sha256 **0 mismatch**；`dataset.sh verify` PASS；WotbTools `deploy/assets/verify.sh https://assets.wotbtools.com` PASS（Windows Git Bash 下 CRLF/URL 两处已知坑，主机 Linux 执行）。旧 bundle 对含 `_` 目录整目录 fail-closed（选择器隐藏降级，默认回放不受影响；旧 APK 待 5.1.1 发布+更新后消除）；`?data=supertest` 旧链接 404（换 `?data=11.4.0.130`）。

- **数据版本更新逻辑：全量差异 + 增量重导 + pack 复用（2026-11-06/07）**：`tools/plan_data_version.py` v2 对“上一个默认客户端 vs 新客户端”做全量源清单比较（目录 sha256 / ZIP CRC32+size），输出逐平面 added/changed/removed、`tanks`（bridge → tank_id/kinds）、`maps`（map_index → space/keys/map_ids）、`wholeTable`、`pins`、`unmappedChanged`、coverage；`--strict` 对未识别变化/未解析 tank/map/缺产物 fail-closed。`tools/apply_data_version.py` 改为 handler 编排：`research` 走全平面同步；`vehicle-assets` 逐车调用原 GLB/悬挂/履带/图标导出器；`core` 从 base pack 反向物化 `work/data` 后按原 `update-data`/`dump-tank-data`/`dump-shell-kinds` 整表重算，只覆盖变化字节；`maps` 按变化 space 重导 GLB/ground/光照/IBL，2D/变体整表重跑。新增 `pack_incremental.py`（硬链接克隆、同哈希复用、断链覆盖、孤儿删除）与 `data_version_handlers.py`（注册表、`--dry-run`/`--only`）。`data_version.json` 增加 base/new、plan sha、changed planes、coverage、scope、inputs。测试 `test_plan_data_version.py` / `test_apply_data_version.py` / `test_map_materialize.py` 通过；真实 r6 smoke：单车资产只改 `data_version`；核心 smoke 只改 5 份预览 `tank/*.json` + cache + data_version，738 份未变 game_data 逐字节保持；地图 smoke（karelia）只改 `scenery.glb`、`index.json`、`map2d`/`cover` 索引与 `data_version`，43 张 2D/封面字节复用，base pack `verify --full` 仍 PASS。文档见 [game-data-sources.md](game-data-sources.md) §5.1b。**首次实战**：strings 平面检出 r6 的 11.21→11.22 文案差异并发布（见下条）。

- **超测 r8：XI 升级树布局字段导出（2026-11-07，数据面 only）**：已上线 `t11p2-20261106-r8`（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:97f46b5a…`），相对 r7 仅 4 个文件：`research/modules/{china,usa,ussr}.json` + `research/meta.json`。`export_research_loadout.py` 的 `parse_upgrade_progression` 新增布局契约（源自客户端 `TankProgress/UpgradeProgression` 的 `matrix` 与车辆 XML，WotbTools 研发树渲染消费）：`matrix{rows,columns}`；逐节点 `gridPosition [row,column]`（COMMON/MECHANIC 必填、ALTERNATIVE 必无，违例 fail-closed）、`xpCost`、`requiredNodes`（techName 解析 + 迭代 DFS 无环校验）；增强组同带 xpCost/gridPosition/requiredNodes。`test_upgrade_progression.py` 补 3 组布局反例。**验证**：`test_upgrade_progression.py`/`test_asset_release.py` PASS；主机 verify/link PASS；公网回读 4 变更 + 1 对照文件 sha256 **0 mismatch**；WotbTools `deploy/assets/verify.sh` PASS（脚本本体在 Windows Git Bash 下受 python3 文本模式 `\r\n` 影响，生产 Linux 无此问题）。**本地事故与修复**：`asset_release.py` 的 `write_json` 原地 `write_text`，在主机 `cp -al` 硬链接克隆的 r8 上 stamp/delta 时把 r7 的 `version.json`/`delta.json` 共享 inode 一并改写（r3 时代同型事故复发）；已断链恢复 r7 元数据（catalog 快照回填 release/stamped_at/content_digest/manifest_sha256/notes，manifest_sha256 实测比对通过）并重生成两侧 delta；`write_json` 改 temp + `os.replace` 原子替换，新增硬链接回归测试。**波及面**：仅 supertest dataset；r7 保留回滚。

- **超测 r7：XI vehicleAbilities 导出（2026-11-06，数据面 only）**：已上线 `t11p2-20261106-r7`（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:f5a891f5…`），相对 r6 仅 4 个文件：`research/modules/{china,usa,ussr}.json` + `research/meta.json`。`export_research_loadout.py` 从车辆 XML `<extras>` 中只保留 item 目录带 `<isVehicleAbility>` 的标签，写入逐车 `vehicleAbilities`：BZ-79 `rechargeableNitro`、432U `combatFrenzy`、KR-1 `rammingConfiguration`、Black Rock `burstMode`、XM69 `steadyAimSystem`；同时写 `gameVersion`。`sync_preview_research.py` 增加 5 车能力绑定校验；`meta.json` 保留 r6 的 131 项清单形状，仅刷新 3 个 modules 的 sha256/bytes。**验证**：本地/主机 `asset_release verify --pack --full` PASS；`dataset.sh link`/`verify` PASS；公网 `/v/supertest/` 回读 3 个 modules 与 meta 的 sha256 **0 mismatch**，`versions.json` supertest=r7、default 仍 11.21.0；r6 保留回滚。**波及面**：仅 supertest dataset；WotbTools #904 的机制展示可读取该绑定，无 WotbTools/WASM/Android 发版。

- **超测 r6：预览 strings/meta 同步（2026-11-06，数据面 only）**：已上线 `t11p2-20261106-r6`（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:ed940dfb…`），相对 r5 仅 3 个文件：`research/strings/en/research.json`、`research/strings/zh-Hans/research.json`、`research/meta.json`。r4/r5 的 `research/strings` 仍是 **11.21 基线**（`meta.gameVersion=11.21.0.1235_7376187`）；新全量同步链的 strings 平面检出预览 11.22 差异并发布：两语 `meta.gameVersion` 切到 `11.4.0.130_7400742 11.22_supertest_tier11_5`，新增 `unit_measure_short_meter_per_second_squared = "m/s²"`（46→47 条），**23 条参数名去掉客户端已移除的 `<text_units>%(units)</text_units>` 包裹**（改为 `%(units)`；其余文案不变），`meta.json` 刷新 strings sha256/字节数与 preview 时间戳；其余 5997 件与 r5 逐字节相同。**验证**：本地 `asset_release verify --pack --full` PASS；主机 `asset_release.py verify --pack --full` PASS、`dataset.sh link`/`verify` PASS；公网 `/v/supertest/` 回读 manifest/version/meta/strings 5 件 sha256 **0 mismatch**，`versions.json` 的 supertest=r6、default 仍 11.21.0。**波及面**：仅 `supertest` dataset；无 WotbTools/WASM/Android 变更，r5 保留回滚。

- **超测 r5：模块耐久参数补导出（2026-11-06，数据面 only）**：已上线 `t11p2-20261106-r5`（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:1ec79041…`），相对 r4 仅 3 个文件：`research/params/structure.json`、`research/params/format.json`、`research/meta.json`。新增预览客户端 `modulesDumpSection`：**7 类部件（履带/发动机/火炮/弹药架/炮塔旋转机构/观瞄设备/油箱）× 6 指标（MaxHealth / RegenHealth / HysteresisHealth / RegenPerSec / BurnPerSec / RepairTime）= 42 个参数**；`params/format.json` 70→112 键（保留现役 `gunCommonReloadTime`，新增 `previewGameVersion`），结构保留 `crew` 并追加 `modulesDumpSection`，但**不加入 `mainSections`**，WotbTools 参数面板暂不展示。`export_research_loadout.py` 修复预览 `hangarParamsConfig` 的 `numeric.keyedArchive` 包装（此前 42 个 format 条目全为空）；`tools/sync_preview_research.py` 增加 params 增量合并与 42 项校验。**验证**：`asset_release verify --pack --full` PASS；主机 import/materialize/verify、`dataset.sh link`/`verify` PASS；公网 r5 回读 `moduleDurabilityParams=42`、`fmt=112`。**波及面**：仅 `supertest` dataset；无 WotbTools/WASM/Android 变更，r4 保留回滚。

- **超测 r4：XI 装甲摘要/升级树/顶级 HP/消耗品补给（2026-11-06）**：已上线 `t11p2-20261106-r4`（同日中间版 `r4-xi-items` 仅 items/modules，最终 r4 相对其 6 文件 = `tank_cache` + 5 预览 `tank/*.json`；两者均保留回滚）（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:1dcf3221…`），修复 5 辆 XI 的 **tank 顶层 `armor` 摘要**（此前 `update-data` 在提取 `game_data` 之前重建 cache，空目录使 `extract_armor_summary` 回退“取最大板厚”：XM69 车体 230/230/230 → 客户端 `primaryArmor` **135/80/40**，炮塔 210/210/210 → **210/90/55**；BZ-79/432U/KR-1/Black Rock 同步修正），并把 `data/tank_cache.json` 的 739/743 条错误摘要全部按 `game_data` primary 重算。**新增数据面**：5 辆 XI 的 `research/modules/{nation}.json` 写入客户端 `upgradeProgression`（节点/备选组/属性定义/provenance，与 WotbTools fixture 逐项一致）；`data/upgrade_top_hp.json` → `tank_cache.hp_top` / `tank/{id}.json.hp_top`（XM69 2200、BZ-79 2850、KR-1 3100、Black Rock 2900、432U 2200）；`research/consumables.json` / `provisions.json` 从预览客户端重导，**过滤器 tier 上限 10→11**（65/89 件，common 14/38），新增 `isVehicleAbility` 条目按战斗能力排除出装配池。**根因修复**：`update-data` 改为先 `extract_all` 再重建 `tank_cache`，空 `game_data` 直接报错；预览构建预置 738+5 份 `game_data` 后再 dump。**WotbTools**：XI 卡片血量读 `hp_top`，详情/装甲查看器缺省 `upgrade=top`（显式 `upgrade=stock` 可回退），同 PR bump `wotbVersion=4.5.1`。**验证**：`asset_release verify --pack --full` PASS；Rust workspace 测试全过；WotbTools 前端 6188 项通过（另 `agent-wasm-dist.contract` 在 Windows CRLF 下需 LF 本地化，LF 下 9/9 通过，与本次改动无关）。**波及面**：仅 `supertest` dataset；默认 `11.21.0` 与 `data/research`（738 辆，consumables 64/provisions 85）不变；r3 保留回滚。

- **11.21 + 超测数据面重建（2026-11-06，r2 → r3）**：按最新口径重做两个 dataset 并发布——`11.21.0-20261106-r2`（**5965 件 / 4433.0 MB / 738 辆**，digest `sha256:9198d0ca…`）与 `t11p2-20261106-r3`（**6000 件 / 4460.9 MB / 743 辆**，digest `sha256:3c0a4b62…`；r2 为同日中间版，保留回滚）。**11.21 变化**：补齐 7 个变体的 2D 底图/封面（43/43），相对上一 release 仅 14 个新增派生文件 + 3 个索引（delta 17 件，5.8 MB）；`map/` 几何与 `ground.webp` 零变化。**超测变化**：改为在 r2 基线 + 5 辆 XI 上全量重建，743 辆 tank JSON 统一带 burst 字段（相对旧超测 release 708 个 tank JSON + 9 个数据/索引文件变更，delta 717 件，10.1 MB）；research 743 辆 / 308 节点 / 4 pending / 314 边，shellKinds 2099；地图/2D/封面零变化。**r3 修正**：补 `data/cache/models` 后重跑 `dump-tank-data`，5 辆预览车的 `model_gun/turret_count` 0→1/1（Black Rock 2/1），仅 5 份 tank JSON 变化（38 KB）。**重建链（关键次序）**：pack → composite（36 图，固定 `YX`）→ materialize variants（7 个）→ `export_2d_basemaps.py`（此时 index 才是 43 key）→ `--refresh-manifest` → stamp；超测 research 从**纯 11.21 副本**出发，先把预览树 8 个 XI 登记位补成 pending，再跑 `update_t11_techtree.py` + modules merge，避免污染 `data/research`。**验证**：两包本地 `verify --pack --full` PASS；主机 `asset_release verify --pack --full` PASS；`dataset.sh link` 后 `versions.json` default 仍 11.21.0；公网 r2 变更集 734 文件 / 15.97 MB、r3 变更集 5 文件均逐文件回读 sha256 **0 mismatch**；CORS/ETag/Cache-Control 契约手工核验通过（`verify.sh` 的 dataset 段在 Windows Git Bash 下受 `python3` CRLF 输出影响，生产 Linux 无此问题）。对象库 6891 对象 / 4272.0 MB，16 个 release 逻辑 70614.4 MB（去重 94.0%）。**本地事故与修复**：超测构建直接 `write_text` `data/data_version.json`（`cp -al` 硬链接）曾把本地 11.21 包该文件写成超测内容（416 B vs 188 B）；已断链恢复并 `verify --pack --full` PASS，线上 11.21 release 不受影响（发布在其前，主机为不可变对象物化）。**波及面**：两个 dataset 的版本选择器/公网路径；`11.21.0-20261106` 与 `t11p2-20261106` 保留回滚。契约见 [game-data-sources.md](game-data-sources.md) §5.2、[data-inventory.md](data-inventory.md) 包统计。
- **11.21 现役包全量重建（2026-11-06，数据面修复）**：生产 `11.21.0` 从
  `initial-20261019`（无 `research/`）重建为 **`11.21.0-20261106`**（**5951 件 /
  4427.2 MB / 738 辆**，digest `sha256:11e7bfa8…`）。**触发**：默认通道切回正式服后
  科技树 `/research/tech_tree/{nation}.json` 404——旧 release 早于 research 数据面。
  **重建链**：`dump-shell-kinds`（与 `tanks.pb` 同版）→ `export_tank_icons.py --all`
  + `--emit-crops`（738/738）→ `export_research_loadout.py --out data/research
  --with-research-graph`（纯 11.21：738 辆 / 304 节点 / 0 pending / 310 边，无预览
  节点）→ `export_asset_pack.py --map-index map_index.json` →
  `composite_overhead.py`（36 图，固定 `YX`）→ `export_2d_basemaps.py`（36 图 +
  cover）→ `materialize_destructible_variants.py`（7 个变体目录）→
  `--refresh-manifest` → `stamp`。相对 `initial-20261019` **935 件变更**（185 新增 /
  750 修改 / 0 删除）：`research/**` 29 件（含 9 国 `tech_tree`）、738 辆
  `tank/*.json`（连发组字段）、`data/tanks.pb`、`data/gunMaskSlices.json`、9 图
  `destructibles.json`（变体元数据）、`map2d` 36 图与 7 个变体目录。
  **验证**：本地 `verify --pack --full` PASS；主机同命令 PASS；`dataset.sh link`
  PASS（catalog default 仍 11.21.0）；公网回读 `/version.json` = 新 release、
  `/research/tech_tree/ussr.json` 200（41 节点 / 43 边 / 0 preview）、
  `/manifest.json` 5951 件。旧 `initial-20261019` 保留回滚。
- **内容寻址对象库（2026-11-05，存储去重，additive）**：`/srv/wotb-assets/objects/<sha[:2]>/<sha256>`
  保存唯一内容，`releases/<id>` 树改为对象硬链接；Caddy 仍按静态文件伺服，URL/ETag 语义不变。
  新增 `tools/asset_store.py`（`import` / `materialize` / `adopt` / `gc` / `stats` / `verify`）
  与 `tools/test_asset_store.py`（9 用例）。实测：11.21 单包 **5965 条 / 逻辑 4432.9 MB →
  5841 个唯一对象 / 4216.7 MB（包内去重 4.9%）**；11.21 与 t11_preview 的 5907 条共同路径中
  **5899 条逐字节相同**；3 个本机包合计 **13075.9 MB → 4237.4 MB（67.6%）**。**生产迁移
  （2026-11-05）**：`/srv/wotb-assets` 的 9 个 release 逻辑 **39449.5 MB** → 全局唯一
  **6107 个对象 / 4237.9 MB（去重 89.3%）**；`verify --full --links` PASS（53035 条路径、
  6107 个对象全量哈希），release 树在盘上 **4.0 GB**（对象硬链接共享）。**t11p2 发布后
  （2026-11-06）**：10 个 release，**6147 个对象 / 4257.6 MB（去重 90.3%）**，盘上
  **4.1 GB**。**波及面**：
  存储/发布流程；`cp -al` 旧流程仍可用，`adopt` 可原地迁移已有 release。
  详见 [asset-store.md](asset-store.md)。
- **超测服 t11p2 预览包（2026-11-05/06，数据面更新）**：新预览源
  `WotBlitz_11.4.0.130_t11p2.zip`（`11.22_supertest_tier11_5`）整理上线，dataset 通道
  重组为 `supertest`（超测服，当时 default）+ `11.21.0`（现役）——超测服整体复用同一
  通道随预览轮次重指（t11b → t11p2 → …），`11.22` 通道于 2026-11-26 随正式版上线并
  接任 default（见本页 2026-11-26 条目；当时终态设想为三通道：超测服 / 11.21 / 11.22）；旧通道
  `11.21.0-t11-preview` 已 `unlink` 下线。
  生产 release **`t11p2-20261106`**（**6000 件 / 4460.8 MB / 743 辆 = 738 + 5 XI**，
  digest `sha256:ea489ff1…`；首发 `t11p2-20261105` 因穿深缺陷同日替换，均保留回滚）。
  新实装 XI：`R228_KR_1`（28161）、`A179_Black_Rock`（30241，收藏车不上树）、
  `A183_XM69_Hacker`（30497）；BZ-79/432U 数值随 t11p2 更新。**提取纪律**：对基线
  预览 ZIP 做逐成员 CRC 对比，只拉变化成员（车辆 XML 94+3、共享元数据、预览车全套；
  实测 327 文件 / 202 MB）；新坦克复用的旧车贴图直接用本机 11.21 客户端字节
  （`tex_fail=[]`）。**弹道迁移适配**：t11p2 把 piercingPower/speed/maxDistance 从炮
  `<shots>` 迁入 `shells.xml` 弹种条目，`tools/extract_vehicles.py` 按"shots 有值优先、
  为空回落弹种条目"适配（首发漏适配 → 全弹种穿深 0，已修）；`dump-shell-kinds` 富表
  随新 pb 重导（弹种表 2090 → 2099）。**科技树外科更新**（`tools/update_t11_techtree.py`，
  新工具）：97 辆 CRC 变化车逐车重算研发边，`R228`/`A183` 由 pending 转正 →
  **308 节点 / 4 pending / 314 边**。**波及面**：预览通道数据与工具链；11.21 现役通道
  零变化；`M6`/`T-43` 部分根模糊匹配污染由匹配器词缀锚定修复（完整客户端 738 辆
  game_data 逐字节无回归）。来源与口径见 [game-data-sources.md](game-data-sources.md) §2.7。
  **公网路径**：`/versions.json` 与
  `/v/<id>/...` 需 WotbTools 的 Caddyfile（`/v/*` + `/versions.json`）redeploy 后生效——
  2026-11-06 已随 Caddyfile redeploy 上线（`/versions.json` 与 `/v/<id>/...` 回读 200）；新 Caddyfile 已用临时容器对真实
  `/srv/wotb-assets` 验证（`/index.json`、`/version.json`、`/versions.json`、dataset
  路径全 200），未改动生产 Caddy。前端选择器与 Caddy 同批部署。
  契约见 [game-data-sources.md](game-data-sources.md) §5.2 与
  [data-inventory.md](data-inventory.md) §2.1。
- **按游戏版本的 dataset 版本管理（2026-11-05，additive 发布面）**：资产 origin 从"单份
  `current`"扩展为 `datasets/<dataset-id> -> releases/<release-id>` + `current -> datasets/<default-id>` +
  主机级 `versions.json`。每个 release 写不可变 `version.json`（`dataset_id` / `game_version` /
  `variant` / `release` / `content_digest` / `manifest_sha256` / `tank_count` / `status`）；
  `content_digest` 只由 manifest 的 path→sha256 与语义化 `data_version` 决定（排除
  `generated` / `upstream_commit` / `worktree_dirty` / 提取时间戳），同内容重建不漂移。
  新增 `tools/asset_release.py`（`stamp` / `catalog` / `verify` / `delta`）与
  `tools/test_asset_release.py`（12 用例）；`scripts/export_asset_pack.py --refresh-manifest`
  同步排除 `version.json` / `delta.json`（发布元数据不进内容清单）。对外路径
  `/v/<dataset-id>/...` + `/versions.json`，根路径仍指 `current`（旧客户端零改动）；
  WotbTools 侧增加显式数据版本下拉（侧边栏 logo 下方，移动端在更多设置）、`?data=`/localStorage
  选择、Android `/agent-assets/v/<id>` 透传、`deploy/assets/{Caddyfile,dataset.sh,verify.sh}`
  与 CI fixture，`wotbVersion` 4.2.3→4.2.4。**证据**：真实 11.21 包（5965 件/738 辆）
  `stamp --dry-run` 通过；Python 12 用例、WotbTools `vue-tsc` 与定向 Vitest 用例通过。
  **生产登记（2026-11-05，2026-11-06 通道重组）**：最初登记 `11.21.0-t11-preview`
  （default）+ `11.21.0`；t11p2 上线时改为 `supertest` + `11.21.0`；**2026-11-06 默认回到正式服**：`11.21.0`（default，release `11.21.0-20261106`）+ `supertest`（超测服，显式选择），
  旧通道 `unlink` 下线，`current` 根路径行为对旧客户端保持连续。**公网路径**：`/versions.json` 与
  `/v/<id>/...` 需 WotbTools 的 Caddyfile（`/v/*` + `/versions.json`）redeploy 后生效——
  2026-11-06 已随 Caddyfile redeploy 上线（`/versions.json` 与 `/v/<id>/...` 回读 200）；新 Caddyfile 已用临时容器对真实
  `/srv/wotb-assets` 验证（`/index.json`、`/version.json`、`/versions.json`、dataset
  路径全 200），未改动生产 Caddy。前端选择器与 Caddy 同批部署。
  契约见 [game-data-sources.md](game-data-sources.md) §5.2 与
  [data-inventory.md](data-inventory.md) §2.1。
- **客户端 maskSlice 记录导出；炮管裁切保持 BlitzKit 口径（2026-10-28）**：`maskSlice`
  是客户端炮管**视觉/特效切片**参数（与同车 yaml 的 `gunRecoil`/`gunMarks`/`markerPosition`
  同组），**不是装甲外部模块的边界**。装甲查看器继续用 BlitzKit 口径：`gun_mask` 标量
  （= `maskSlice.<gun_NN>.planePosition[1]`，models.pb field 5）+ 模型原点链沿炮口方向建
  裁切面，有 mask 值并入 `gun_0X`+`gun_0X_mask` 并由平面裁掉炮根，无值只取精确 `gun_0X`；
  裁切贯穿点击/续飞/热力图/厚度视图。曾尝试按完整客户端记录（planePosition/planeNormal/
  slice mode）建面，但全库 477 条 `planeSliceMode=1` 记录里 287 条平面落在炮管网格之外
  （中位切割 0）、15 条会切掉 >60% 炮管（Pz.Sfl. IVc gun_03：平面 y=4.29、炮管
  -2.06..5.38），结果不一致且出现“怪裁切”，该方案已回退。数据面仍保留完整记录：
  `tools/extract_vehicles.py` 提取每门炮 `maskSlice`（position/normal 必须完整，缺则
  fail-closed 不生成），`tools/emit_vehicle_pb.py` 写 sidecar `data/gun_mask_slices.json`
  （键 = `tank_id:turret_local:gun_local`，478 条；同炮不同炮塔节点/平面不同，如 T-34
  gun_01 0.8415 vs gun_07 0.8743），打包器复制为包内 `data/gunMaskSlices.json`（缺源拒绝
  打包，供后续视觉/特效切片使用；viewer 当前不读取）。`data/tanks.pb`/`models.pb` 字节不变。
  **影响面**：资产包新增 1 个文件/包（5907、5921 件，manifest 已重算）；WotbTools 行为与
  2026-10-20 的 BlitzKit 裁切一致；WASM pin、回放切面、地图资产不动。
- **射击分析「目标炮塔朝向缺失」整场 fail 修复（2026-10-28）**：训练房静止靶（全程不转
  炮塔）零 `type=7 prop2` 变化流，作者严格射击路径按「命中弹必须有目标炮塔朝向」直接
  `Err`，WASM `parseShotReplays` 返回 `author_path="error"` + 0 发 → 前端射击分析显示
  解析失败（用户样本：Pz III A 打静止 Super Conqueror 20 发全部丢失）。修复 = 按协议
  语义补初值来源：`type=5 class=2` 车辆实体创建/重入物化包的前缀属性 blob 的 `id2`
  （u16 @48）就是物化时刻的 prop2 **当前值**（《总集》§2.6；14 样本探针：重入快照与
  紧随 type=7 采样同域，coarse 差中位 0、多数 ≤2 级）。`build_entity_indexes` 把它种进
  prop2 索引（布局护栏 class=2 + `id1/id2/id3` 标记，不满足即不采信）。影响面：无
  type=7 炮塔流车辆的回放/射击分析恢复——playback 的炮塔/俯仰列从「随车体 + 俯仰 0」
  中性值变为真实初值（恒定，无变化流时）；严格/宽松/HE 采样与热力图判定共用同一索引
  语义不变。WotbTools 需新 WASM release + pin bump 才生效；资产包、地图资产不动。
- **连发组（PomPom）DPM 修复（2026-10-28）**：`AC Atlas` / `ATAC` 等车的“一次扳机连发 N 发”炮
  （客户端 `<burst count rate>`）此前被当成普通弹夹——整夹每一发都按扳机间隔计，DPM 明显偏低
  （AC Atlas V2：旧式 1573 → 2623，本仓默认乘员系数口径）。修复链全程用客户端语义而不是
  数值猜测：`tools/extract_vehicles.py` 从车辆内联/共享 `<burst>` 导出
  `burst_group_count` / `burst_group_interval`（**只作时序，不参与 is_burst 分类**——
  分类仍只看内联 `clip`/`pumpGunMode`）；`tools/emit_vehicle_pb.py` 写 pb gun **field 20**
  （`Burst{count=1 uint32, interval=2 float}`，与 BlitzKit `GunDefinition.burst` 同义）；
  Rust `blitzkit.rs::parse_gun` 解码、`tank_configs.rs` 落 `configs[].burst_group_*`；
  WotbTools `gunCycleOf` + `characteristics.ts` 按 BK `resolveDpm` 的整匣循环
  `reload + (整夹/每组−1)×弹间 + (整夹/每组)×(每组−1)×组内间隔`（无连发组时退化为原式）。
  数据面：**35 辆车 / 39 个配置**新增字段（其余车辆 `data/tanks.pb` 字节不变；PB 重新编码
  自本机客户端 11.21.0.1235，`models.pb` 未动）；4 个非弹夹炮（如 MS-1 mod. 1 的 20 mm TNSh）
  也带 `<burst>`，字段照存但 `is_burst=false` → 计算走 regular，不受影响。**影响面**：资产包
  `tank/*.json`（35 件/包，两包均已更新并重算 manifest）；WotbTools 前端 bundle 变化
  （Android `wotbVersion` 同 PR）；WASM pin 不变。
- **科技树/研发图导出 + XI 预览合并（2026-10-27，随用户指令解除「不做科技树页」裁定）**：
  `tools/export_research_loadout.py --with-research-graph` 落地 `data/research/tech_tree/{nation}.json`
  （9 国）：`nodes`（stem/tankId/tier/price/tags + 客户端科技树 yaml 原始 `position`——**列≠tier**，
  tier 读 list.xml）+ `premiumRows`（**位置语义已由数据证实**：金币车带画在树顶部，UI 不重排格子）
  + `pending`（未实装 XI 登记位，不造名称）+ `edges`（310 条整车研发边；模块级解锁边
  276/208/457/351 仍在 `modules/{nation}.json`）。**11.22 XI 预览**：新工具
  `tools/fetch_t11_techtree.py` 对公开 CDN 20.67 GB 预览 ZIP 做 ZIP64 + Range 按需提取
  （实测 7.7 MB），`--tech-tree-extra` 并入 8 个 XI 新 stem（2 定义车 + 6 pending）；
  `--data-root` 可物化最小预览 Data 根使 `--modules-only --merge` 可复现。**防回退门禁**：
  输出已含 `preview` 合并时全量重导直接报错（真实事故：全量重导曾把 china/ussr modules
  冲回 738）。校验：`tools/test_research_techtree.py` 通过；meta 逐文件 sha256 0 mismatch、
  740 辆。**客户端 UI 契约补充（11.21 + 预览包 UI yaml 全套比对）**：XI 对科技树屏唯一实质
  改动 = `levels=[1..10]→[1..11]`；`Lines{linesMask}` 28 个连线图案是包内数据（几何已提取），
  仅每格 mask 编号由模型计算（位语义未定，禁猜）；XI 车零 `<unlocks>` 边 = 无研发链。
  **消费面**：WotbTools 新增 `agent-techtree` 视图；`research/tech_tree/**` 已于 2026-10-29 随
  `t11-preview-20261029-techtree` 发布（9 件；manifest 5920 件 / 4430.1 MB、0 mismatch；公网逐文件
  sha256 一致，`deploy/assets/verify.sh` PASS）。全量 schema/统计/证据见
  [client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md)。
- **WotbTools 复刻实施方案与同日落地（2026-10-27；范围按用户裁定重定）**：新增
  [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md)（与上条数据盘点配套）。
  **范围**：单一整合配置界面（模块炮塔/炮/发动机/履带 + 装备 9 槽 3×3 + 补给/消耗品
  chips + 涂装，BlitzKit Tankopedia 布局同构，全部已解锁直接选择），与**装甲查看器模型**
  （configIndex 联动）和**百科数值**（计算引擎输出 + BK useDelta 同逻辑 delta）联动；
  **不做**研发/购买/解锁机制、不做科技树页、不做分入口。**数据源铁律**：客户端解析权威、
  BlitzKit 备用 + 公式参照；**隐蔽加成按客户端数据、按百分点绝对值相加**（用户裁定）。
  **同日落地（跨仓）**：`data/research/` 导出（123 文件 3.51 MB：738 辆 / 9 国别模块 /
  24 设备 + 9 预设 / 64 消耗品 + 85 补给 / 20 项乘员技能 / params 70 键 / en+zh-Hans 46 条
  文案 / 102 张客户端图标；`meta.json` 锚 `11.21.0.1235_7376187` + 逐文件 sha256）快照
  分发进 WotbTools `common/research/`；WotbTools 侧测试合计 129 全过。实现期口径与逐项
  UI 契约（射界图/技能联动/装备 tooltip/隐蔽五状态/术语/4 列矩阵布局等）见该文 §12。
  **影响面**：资产包与 WASM pin 不变；WotbTools 前端 bundle 变化（Android `wotbVersion`
  同 PR 递增）；数据面登记见 [data-inventory.md](data-inventory.md) / [game-data-sources.md](game-data-sources.md)。
- **坦克配置器 × BlitzInfo 11.21 跨车型复核（2026-10-27）**：以 11.21 渲染页 DOM +
  `data/wg/11.21/tanks.json` 对照 10 辆不同车型，修正：乘员角色兜底（无该角色不再 ×1.05）、
  俯仰符号（客户端存 `-up down`，此前上下颠倒）、车体转向（当前/初始发动机功率比 ×
  初始/当前**整车**重量；重量补电台/油箱）、无炮塔 TD 隐藏炮塔装甲列。对拍：整车重量与
  车体转向 725/732 辆一致（余 7 辆是 BI 默认顶配选炮不同，非公式差）。**数据面同批修正**：
  `tank/{id}.json` 逐配置 `caliber` 改取该炮**弹表自带弹径**（全车 421 个配置此前与自身
  弹径矛盾），738 份重生成，本地包 `tank/` 与 manifest 已刷新。**影响面**：WotbTools 参数值
  + 装甲查看器火炮口径显示；资产包 `tank/` 变化（发布新 release 后可见），WASM pin 不变。
  详见 [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) §12.2.16。
- **坦克配置器 × BlitzKit 数值对照补齐（2026-10-27）**：用户改口「BlitzKit 只是隐蔽
  系数算得不太准，其它的可以参考」。逐项对照 `tankCharacteristics.ts` 后新增：**履带
  维修时间**（客户端 `hysteresisHealth / healthRegenPerSec`）、**车体尺寸**（底盘+车体+所选
  炮塔碰撞盒并集、不含炮管）、**弹匣总伤**、**初始炮塔 pitch 计入有效俯仰**（4 辆意系
  AT-SPG）；肾上腺素改按客户端 filter 的 `clip` 排除。**仍不照抄 BK 的四处**：无角色兜底
  1.05（BI 实测 1.0）、火药补给 +30%（客户端 script 35%）、整车重量漏电台/油箱（BI 对拍
  含）、124 号装备（11.21 客户端 24 件 100–123，不存在）。**隐蔽五状态**：静止/移动/
  静止开火之外补 移动开火 与 起火。**装备联动与 UI 逐项**（101/118 消耗品计时徽标、
  隐藏属性装备标注、tooltip 占位符格式化、弹种明细补穿深衰减/弹速加成、射界图径向翻转、
  `normalization` 改"转正角"、前后对比 BK useDelta 同逻辑、炮候选全集置灰、4 列矩阵模块区、
  火力行去重、i18n 键路径修正）见
  [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) §5.2、§7 #12、
  §12.2.20。**数据面**：导出器补车辆级 chassis/hull 碰撞盒 + 逐炮塔盒 +
  `turretOrigin`/`initialTurretRotation`，chassis stats 增 `hysteresisHealth`/`hullPosition`；
  `data/research/` 重生成，WotbTools 快照同步。**影响面**：WotbTools 前端 bundle 变化；
  资产包/WASM pin 不变。测试 targeted 164 / 全量 4822 通过 / 2 跳过。
- **坦克配置器：自动装填有效 DPM + 火炮转向速度（2026-10-27）**：新增 BK
  `dpmEffective` 的 60 s 窗口模型（只对 autoreloader；参数行 `gunEffectiveDamagePerMin`，
  逐发装填 <2 发时 fail-closed 留空）与 `gunTraverseSpeed`（`<rotationSpeed>` × 燃料/炮手
  系数）。**无炮塔车**（客户端 `<hull><fakeTurrets>` 存在 ⇔ `hasTurret=false`，738/738 辆
  与 BI 逐辆一致，114 辆）参数区用火炮转向速度**替换**炮塔转速行。数据面：
  `modules.hasTurret` + gun stats `rotationSpeed` 新导出；**逐车 `modules/{nation}.json`
  随资产包 `research/modules/` 发布**（新坦克/模块数值只需更新资产包）。WotbTools PR #772
  已带 Android `wotbVersion` 3.17.9。详见
  [wotbtools-research-loadout-plan.md](wotbtools-research-loadout-plan.md) §5.2、§12.2.21。
- **资产包发布：配置器全量数据（2026-10-27）**：Alibaba origin 新 immutable release
  **`t11-preview-20261027-research-all`**——research-modules 基座硬链接复制 + 11 个全局
  `research/*.json` 增量；manifest **5911 件 / 4430.0 MB / 0 mismatch**，公网回拉 sha256
  一致、`deploy/assets/verify.sh` PASS。WotbTools 3.17.9 经 assetProvider 读取全部配置器
  数据，`common/research/` 仅图标；新增坦克/物品无需前端发版。
- **资产包发布：预览 XI 车配置器模块（2026-10-27）**：新 release
  **`t11-preview-20261027-research-t11`**——3 件 `research/` 增量（`meta.json` +
  `modules/china.json` + `modules/ussr.json`）；BZ-79（15153）与 Object 432U（27905）
  并入国别文件（合计 740 辆），逐辆预览车带 `gameVersion`、`meta.preview` 记来源；
  manifest 0 mismatch、回拉/verify PASS，`current` 已切至该 release，旧 release 保留回滚。
  导出器新增 `--game-data` / `--bridge` / `--modules-only` / `--merge`（预览增量并入，
  不依赖已删除的 20 GB 解包）；WotbTools 无代码改动即可加载两辆。
- **配置器图标居中 + 英文参数栏修复（2026-10-27）**：`_normalize_icon` 原先把 RGBA 图
  自身作为 `paste` mask（边缘 alpha 二次相乘消失，32/102 张内容框偏移），改
  `alpha_composite` 后重新生成全部图标，新增 `tools/test_research_icons.py` 几何门禁；
  乘员技能图标改 alpha>10 可见内容框裁切再居中。英文 `agentTanks.pen_far` 的
  `"Pen @ far"` 触发 vue-i18n linked-message 编译错误（切 English 参数栏整块消失），改写
  并新增三语消息全量编译门禁。技能帧修复最终由 WotbTools **3.17.11 / 3017011** 承载。
- **装甲厚度序列化精度（2026-10-20）**：`tank/{id}.json` 的 plate/track 厚度清洗从
  0.1mm 改为 0.01mm：去掉 f32 尾差（62.4000015 → 62.4）的同时保留 6.35 等真实板值
  （0.1mm 会把它舍成 6.3，HE/判定少 0.05mm）。738 辆 `data/tank_data` 已重生成，
  包内 `tank/` 与 manifest 同步、COS 已按 `--only tank/` 差分上传。
- **地图加载正确性（2026-10-18，导出器 + 消费端）**：`scenery.glb` 新增语义 extras
  `sky`（客户端 `Skyobject` 材质）与所有 BLEND 材质的 `alphaBlend`；变体映射不完整时
  写 `variantMappingIncomplete`。消费端据此不再按节点名猜天穹、不再把真混合改写成
  不透明+裁切；多变体地图无可用 `map_id` 映射时 fail-closed 隐藏全部变体节点；
  `terrain.json` 缺 `terrainLayout`/`size`/`zmin`/`zmax`/`span` 或 `worldBounds` 非居中
  正方形时 fail-closed 回退 2D（不再按缺省 layout/zmax 解码）；资产 404/解析失败写入
  `assetIssues`/`assetDegraded`，不再静默计为完成。36 图本地 GLB 全量重导已验证：
  每图 1 个 sky 材质、0 个 BLEND 缺 `alphaBlend`、0 个变体映射不完整。
- **运行期 11+1 项数据已全部由本机客户端解包 / 自产承接**（含 `tanks.pb`/`models.pb` 与
  封面图换源转正）：外部依赖只剩 WG 战绩 API（性质不同不可本地化）与 BlitzKit
  "交叉校验对象"角色（两处缺失兜底休眠）。逐项来源 / 替代完成度见
  [data-inventory.md](data-inventory.md) §一、§五；解耦口径见 [decoupling-status.md](decoupling-status.md)。
- **11.22 tier XI 超测预览包（2026-10-22，非现役数据面）**：公开 CDN 的
  `WotBlitz_11.4.0.119_t11b.zip`（`version.txt` = `11.22_supertest_tier11_4`，20.67 GB，
  支持 Range）完整实装两辆 XI 车：中国 **BZ-79**（15153）与苏联 **Object 432U**（27905）；
  科技树另登记 6 个 XI 节点，但无车辆定义/主模型。独立预览包 740 辆（11.21 的 738 + 2，
  含 `tank/`、GLB、图标、`game_data/`、悬挂/履带印）+ 30 件增量已发布为
  `releases/t11-preview-20261022`，其后由 `-destructibles` 与 research 系列取代
  （旧 release 均保留回滚；本地验收仍可走 `?assets=http://127.0.0.1:8124`）。
  来源、口径与注意事项（超测属性、图标占位、BZ-79 弹种 `<kind>` 冲突）见
  [game-data-sources.md](game-data-sources.md) §2.7；预览包不进入 11.21 运行期数据面。
- **游戏版本**：`release/11.21.0`，车辆 **738**（`data_version.json` 为准）。随版刷新链
  （pb / tank_cache / game_data / 图标 / GLB / 悬挂 / 履带印 / shellKinds）与新增
  collector 车清单见 [data-inventory.md](data-inventory.md) §一。
- **可破坏物 `(cell,slot)` 联表修复（2026-10-22，资产管线）**：`parse_lka` 只认
  `er*` 分段表，8 个多变体 space 回退遗留主表、实体 id 复用错联（desert_train 178 棵树
  中 27 棵指向非树物体）。改为**通用前缀发现 + 按 map_id 序数选本变体分段表**，加结构
  自检（不满足 fail-closed）。7 个映射确有差异的变体物化独立 `map/<key>/`（共享资产
  硬链接），其余 12 个变体共用基础目录。已发布新 release
  **`t11-preview-20261022-destructibles`**（manifest 0 mismatch、verify PASS），WotbTools
  无代码改动。
- **资产包与资产 origin**：本地 11.21 包 **5906 件 / 4418.5 MB**（`release/asset_pack/`，
  manifest 逐文件 sha256；含 7 个变体目录）。生产 origin 已迁移到
  **`https://assets.wotbtools.com`**（Alibaba `ali-sh-asset-01`，
  `/srv/wotb-assets/releases/<pack-id>` + `current` 原子软链）；当前线上 release
  以 [data-inventory.md](data-inventory.md) §2.1 为准（本页不再另行维护副本数字，
  此前 20261027 条目的 5911 件 / 4430.0 MB 已被 20261029 科技树 release 取代）。
  发布按「新 release 硬链接复制 + 增量覆盖
  （`cp --remove-destination` / `os.replace` 断链）+ 主机重算 manifest + 校验 +
  原子切 `current`」；**不要再走 COS 根目录全量上传**——COS 仅保留旧 APK 与临时回滚，
  本次未动。发布链、增量发布与运维陷阱见 [data-inventory.md](data-inventory.md) §2.1
  与 [game-data-sources.md](game-data-sources.md) §5.2；历史 COS 同步记录保留在版本条目中。
- **俯视烘焙（均衡档底图）**：渲染件必须与线上同代（世代护栏：meta `ground` 键判据，
  旧世代 `--write` 拒写）；"先归档再合成"的次序约束与重烘命令见
  [game-data-sources.md](game-data-sources.md) §5.5。
- **2D 战术底图换源（2026-10-16）**：29 张底图（web 与 Android 共用的 canonical）改由包内
  `ground.webp` 派生，冻结配方 + 取向由契约确定（无需翻转），工具 `tools/export_2d_basemaps.py`
  （`--verify` 全量重算；与用户验收版逐字节一致），合计 21.50 MiB；**Web 与 APK 共用
  同一份字节**（不再派生缩小副本）。同时产出**资产 origin 免发版通道**：包内
  `map2d/<code>.webp` + `map2d/index.json`（逐图 sha256 判据），App 侧"包内兜底 + 在线
  校验 + 离线可用"。链条、次序陷阱与纪律见 [game-data-sources.md](game-data-sources.md) §5.6。
- **坦克 GLB：`hide_elements` 非激活形态保留在备用 scene、默认不显示（2026-10-17）**：
  10625 CC1 Mk.2 的 `turret_01_nc_skin` 是**传奇涂装的部分组件**（不是完整独立形态）。
  默认 scene 只挂激活态；非激活形态保留在 glTF 备用 scene **`wotb_inactive_states`**
  （scene index 1，节点 `extras.wotb.defaultVisible=false`）——**默认不显示、数据不丢**。
  **92 辆**（173 个多状态容器）重导，包 4201.0 MB、manifest 重算并发布。口径、脚本与
  受影响集见 [local-model-export.md](local-model-export.md) §5.1。
- **装甲查看器：逐炮塔/逐主炮 plates 透出（2026-10-17）**：10625 CC1 Mk.2 的 stock
  `turret_01` plate 11 = **130 mm 主装甲**；top `turret_02` plate 11 = **30 mm 间隙甲**。
  `tank/{id}.json` 的 `configs[]` 新增 additive `turret_plates`/`turret_spaced`（逐炮塔）与
  `gun_plates`/`gun_spaced`（逐主炮，均来自 models.pb）；顶层 `armor_model` 仅保留为
  tank 详情卡的顶级摘要。738 份重生成并发布。WotbTools `tankViewer.js::getPlateThickness`
  对 turret/gun 只读当前 config 的 plates，字段缺失按 0/空 **fail-closed，不回退
  `armor_model`**；切 config 时 `refreshConfigArmorThickness` 重算。数据字段 additive。
- **SpeedTree 静态叶过亮修复（2026-10-18，导出器 + WotbTools 前端）**：客户端
  `speedtree-materials-vp.sl:236-285` 的 SPHERICAL_LIT 净染色 =
  `0.282094 × SH(L0) × vertexOcclusion × shOcclusionMult`。旧导出把 `st_tint` 写成 SH
  字面值（√π = 1.7725），且静态组（`pivot.w=0` 固定叶）整批丢遮挡 ⇒ 消费端 `vOcc=1`，
  叶净值 1.7725 vs 客户端 COLOR_0（叶均值 0.722–0.733），约 **2.4× 过曝**（**57.8% 可见
  叶像素近白**）。修复：`st_tint = 0.282094×SH×shOcclusionMult` + **所有 ST 组静态网格随导
  COLOR_0** 并按客户端 AO 烘焙。36 图全量重导（15 图字节变化，`--only map/` 511.7 MB
  局部发布）；WotbTools `makeBillboardMaterial` 以 `occMean=1` 哨兵识别新包、去掉 1.25
  亮部上限；旧包路径不变。全库 1284 个 ST 网格均带 COLOR_0，DesertSands 棕榈叶
  viewer/client 净值逐通道一致。影响面：全部 speedtree 批次（28,411）及消费方；WotbTools
  侧属 scene-runtime，PR 需按 Android version rule 同步 `wotbVersion`。回归：
  `tools/test_export_speedtree_ao.py` 6 项 + WotbTools `sceneryMaterials` 78 项。

### 回放切面（`PlaybackData` v2 / `AiReviewFacet` v1）

切面版本不变、增量字段一律 **additive + 缺省省略**；证据缺失 fail-closed（Option /
哨兵保留 raw，禁猜）。当前能力面（详情见 [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记)
与 [契约 v2](replay-contract-v2-supremacy-type39.md)）：

- **车辆集合（2026-10-20 修正）**：`vehicles[]` 的入选判据 = **Type5 class=2 实体类型
  ∧ 结算花名册联表成功 ∧ 有 type=10 位姿**（协议权威实体种类；class=3 区域可破坏物、
  class=8 炮塔残骸均非车辆；未进入花名册的观察者/中途离开实体不渲染——用户口径
  "只保留结算花名册中出现过的"）。旧口径 `st10 ∧ prop2` 双流交集把"炮塔流"当成车辆
  身份证据——车辆全程不转炮塔时整场没有 prop2，被误判为非车辆：用户样本
  `20261019_0237`（Copperfield 训练房，作者 Grille 15 vs 对手 SU-130PM 静止未瞄炮）
  旧口径只输出 1 辆车，对手实体 `0x10cddb90`（709 条 type=10 位姿、0 条 prop2）
  整条丢失，3D 回放无法显示。反向错误同样存在：旧"prop2 全局缺失 → 仅 st10"退化会把
  无 Type5 class 的相机实体当成第二辆车（`20261010_1212` 训练房样本，相机流位置随后
  跳到 `(0,0,0)`）。现口径同时移除 20 采样阈值（稀疏采样不是"非车辆"的证据）。
  影响面：`vehicles[]` 集合、由候选集派生的 `visibility[]` 与全场时间轴
  （`meta.t_start/samples/duration`），以及 `shots[]` 的射手/目标联表兜底；切面形状不变，
  WotbTools 3D 回放随 pin bump 直接受益，无消费方适配。
- **车辆配置**：`config_idx` / `burst_size` / `turret_local` / `gun_local`（comp blob 证据链）；
- **位姿与弹道折线**：`pose_kf`、`shots[].via`/`leg_secs`、`hull_roll`；
- **`pose_kf` 段首显示重建（2026-10-18）**：客户端 `setFilterOnEntity` 复位后 latency 从
  0.02s 缓慢收敛到 0.2s，段首 2~5s 的逐帧输出是 `保持→整段跳变` 阶梯（本次逐帧探针复现：
  某 AoI 段首 2s 内 **57/119 帧静止**，p90 0.58 m/帧；喂入策略 `全部已到样本` 与
  `只喂最新` 逐帧一致，排除输入侧）。游戏内这段阶梯被模型加载/入场遮挡，我们的查看器
  模型常驻，表现为"对方坦克刚进视野一顿一顿"。渲染折线改由
  `SegmentedPoseTimeline::build_display` 生成：每个在场段按 10Hz 标称间隔铺满 8 槽、
  latency 从稳态 0.2s 起步——段首仅 0.2s 静止，其后逐帧匀速（样例段首 0.4~1.5s 位移
  0.1666~0.1667 m/帧，原客户端语义 37/60 帧静止）。**判定锚点 / 炮口 / 命中位置仍走
  `SegmentedPoseTimeline::build`（0.02s 复位，WI 对齐不变）**；10Hz 网格列
  `pos/hull_yaw/hull_pitch` 未改。同时修复短隐藏段（0.1~0.5s）下前段滤波尾部的 +0.5s
  外推越过下一段 `t_in`、导致 `pose_kf` 时刻非单调的问题（有界段在 `t_out` 截断，消费端
  二分/插值不再跨隐藏段滑移）。波及：`pose_kf` 消费方（WotbTools 2D/3D）自动变平滑；
  WotbTools 侧炮塔/炮管/侧倾网格采样同步改为段内采样（`sampleChannelWithin`，按 playback
  `visibility[]` 协议精确 AoI 段；短隐藏段在 `coverage` 中不断开，故不能用 `coverage`）；
  契约字段形状不变、无新增字段。
- **血量与伤害**：`damage = 服务器结算值`（method8 尾部 u16；未结算时降级 HP 链并置
  `dmg_unattributed`）；`hp_raw`、prop3；**`hp_state`（additive、`damage`/`health` 事件恒在场：
  `current`/`zero`/`terminal`）= 血量编码的唯一权威分类**——消费方判死亡面读它，禁自行解释
  u16（规则与 `hp_terminal_normalized` 同判；分歧实例、消费方义务与实测证据见
  [wotbtools-cross-reference.md §七](wotbtools-cross-reference.md)）。**v0.4.9 起随发布产物在场**：
  消费方须 pin bump 后消费（缺省路径保持 legacy：仅 {0x0000, 0xFFFD} 终态）；
- **动态装甲**：`armor_states` / `shots[].target_armor_state`（propID 16，动态车 6 辆）；
- **复活模式**：`death_times`（≥2 死才输出）/`resurrection_times`（契约 §8；绝对血量
  回升前提待真实样本验证，未验证时字段缺省 = 现状行为）；
- **独立炮塔**：`detached_turrets`（契约 §7）；
- **可见性/装填/可破坏物/争霸**：`visibility[]`（AoI 段 + pose 种子）、`reloads` +
  `reload_effective`、`destructible_areas/events`、`supremacy_bases/points`（契约 §1/§2）。

### 跨仓协作现状与未完项

- 本项目是 WotbTools 的**上游回放解析器**（其服务端解析器已整体删除）；协议/契约问题
  在本仓先修，对方再更新 pin。消费方式、pin bump 与 golden 重生成、Android `wotbVersion`
  同步规则见 [AGENTS.md](../AGENTS.md) 与 README。
- 未完项（消费侧接入归 WotbTools 仓，落地状态以对方仓为准）：
  - **血量终态族消费（2026-10-16 新发现，见 [cross-reference §七](wotbtools-cross-reference.md)）**：
    canonical `hpRawState` 只认 {0x0000, 0xFFFD} 为终态，−1/−2 档死亡被判成存活（2D 血量冻在
    最后正值、3D 装填条继续播放；实例：1910 局 Intotherainy 0xFFFE）——pin bump 时改读上游
    `hp_state`（或扩全族），并给终态样本补 DESTROYED 迁移与装填条 f2=5 取消语义；
  - 复活轨道字段的消费（scene fallback 与 canonical `lifeTransitions` 支持 DESTROYED→ALIVE 回转）；
  - 地图 scenery extras 的消费接线（`decalTexture` / `decalSeparateLm` 等，后端数据已随包）；
  - **履带逐配置装甲/模型适配（2026-10-17 待办）**：`armor_model.chassis` 仍只透出顶级底盘
    `left_track`/`right_track` 厚度（models.pb top track）；`models.pb` 的
    `TrackModelInfo.tracks` 已有逐 module `thickness`/`origin`，但尚未进 `tank/{id}.json`，
    查看器 chassis 仍用顶级摘要。当前扫描 **6 辆** stock/top 厚度不同：4369 Pz. III（10/15）、
    5729 Ju-Nu（20/25）、12081 BZ-68（30/20）、18305 SDP 40 Zadymka（15/20）、
    21569 ERAC 105 Proto（15/20）、21825 Projet Louis（15/20）；另 **6721 BDR G1 B** 仅
    origin 差约 13 mm（厚度同为 20）。可视 GLB 只有一组 `chassis_track_L/R`，当前数据没有
    按履带模块的第二套网格；若客户端确有不同履带外形，需按模型语义另行确认。待办：逐 module
    透出 thickness/origin 并让查看器按当前底盘选；视觉几何差异另行确认。
  - 对方点名要的字段清单（`PlaybackData.damages[]`、`coverage`、`finish_reason`、
    `unsupported_damage`）以 [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §五
    为单一维护点，本页不再复制。
- 解析侧遗留未定项（禁猜、封存）以 [总集 第五篇](回放与射击逆向总集.md#第五篇-遗留未定项) 为准；
  前端侧未做项（ULTRA 屏幕空间反射/折射、浪花/涟漪/岸线、雾=非目标等）见
  [map-render-align-audit.md](map-render-align-audit.md)。

## 约定

- 逆向结论的**唯一权威**是 [docs/回放与射击逆向总集.md](回放与射击逆向总集.md)；其余文档与其冲突时，
  先查 [wotbtools-cross-reference.md](wotbtools-cross-reference.md) 是否已有裁决。
- 历史推导过程不在工作区文件中保留，需要时查 git 历史。
- `examples/`（逆向探针脚本）与 `tmp_*/`（分析转储）不入库，文档中提及处仅作证据出处记录。

- 2026-12-04 地图常驻粒子导出适用全部地图，固定精灵和速率粒子沿用客户端变体标签。覆盖与约定见 [数据来源](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)。
