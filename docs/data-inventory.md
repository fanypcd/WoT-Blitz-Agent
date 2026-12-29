# 数据面清单：运行所需数据总账（来源 · 可替代性 · 完成度）

全量包从已校验的客户端快照经 `tools/export_data_version.py full` 统一生成。候选包记录快照、车辆桥表、补充表、Agent 二进制和研发清单摘要，并核对研发表与车辆资产覆盖。严格计划仍用于增量构建。操作见[客户端数据导出与发布](asset-publishing.md)。

上一版超测客户端 `11.4.0.138_7408695` 的全量导出覆盖 747 辆车及 1,566 个带耐久的炮管配置。机制表包含 196 辆车的 24 种机制，文案只导出该版本车辆声明的机制。同版原生 Equalizer 表有 644 行，其中 643 行匹配发布车辆集合，`european:Cz30_TBT` 未匹配。

按车辆 ID、炮塔和炮管内部名对齐后，1,566 个配置的炮管耐久与 OT12 一致。上一版客户端的 IS 缺少 IS-122 炮塔节点（影响三个配置），该炮塔的 100 mm D10T 配置还缺炮管节点。Sturer Emil 缺少 105 mm K18 炮管节点。四套配置保留数值，模型选择拒绝加载。

上一版超测正式资产入口与 Web g3 提供 `11.4.0.138-r5-previous-20261216-full1`。该包于北京时间 2026-12-16 10:33:23 打戳，包含 18,721 个文件、14,297,517,039 字节及 43 张 2D 底图。Manifest SHA-256 为 `24788f1e15986f57f39100f3fdc4b9c466ee7c67f1773a27a3c307dec8ac0e43`。18,721 个文件均经本地整包校验，2,649 个新增或变更的版本化路径已从公网逐件回读 SHA-256。旧 Web g2 保留 `11.4.0.138-r5-previous-20261215-complete1`。

## 新候选包完整性

正式版、超测与 SmartDLC 使用同一套[导出与发布流程](asset-publishing.md)。全量从客户端 ZIP 的完整 Data 清单复核源文件，按候选包的 `tanks.pb` 重建车辆表，运行模型、涂装、挂件、车库及缩略图、UI、地图基地和回放特效导出。研究、音频、地图场景等由上游基础包提供。增量必须使用 apply 阶段固定的计划。新包的 `asset_release.py stamp` 强制检查收尾记录、必需分节、查看器 inventory、版本、关键引用及逐件 SHA-256。直接刷新 manifest 无法补齐缺件，也不能替代收尾。旧 release 的只读验证与回滚保持兼容。

生产 OT12 包 `11.4.0.138-r5-20261214-ot12-complete1` 于北京时间 2026-12-14 00:00:37 生成，现由规范 dataset `11.4.0.138-r5` 提供。客户端 `11.4.0.147_7434309 12.0.0_supertest2 WOTB_Win7` 的 Data 含 49,923 个文件。以同版 lightfix3 为基础包，重导后清单共 19,065 个文件、15,963,896,105 字节，SHA-256 为 `e0958fd5b096f31a26ab9c8e1b66e3f4e59e497772ed539ae4f8eae550fe921c`。覆盖 747 辆车、44 个地图资源键、6 个车库及缩略图、1,147 条涂装登记、56 套挂件、20 个回放特效文件和 2,005 个 UI 文件。节日挂件对应 362 辆车，九个状态仍为部分预览。车辆 5889 有 11 条登记缺少场景挂点，组队车库的 `field_flowers_RM` 使用已记录的 BC1 回退。同步 UI 时先清理失效拼写，再安装源路径，并逐组校验文件名与摘要，避免 Windows 上大小写变更造成丢件。

乘员技能图标按客户端 `avatar.xml` 的声明解析，先读 `icon/name`，缺省时读 OT12 使用的 `lobbyIcon`。坦克封面别名按含国家标签的整文件名核对，兼容 Jagdtiger、Snowstorm 和 Tankenstein 在 11.22 与 OT12 的命名。

> 逐项回答运行期每份数据的**目前来源**、**是否存在可替代来源**、**替代完成度**；另附分发渠道、包内布局、跨领域接线护栏与本地提取工具索引。
>
> 替代完成度刻度：`✅ 已接线`（本机解包即现役来源）· `🟢 数据就绪未接线` · `🟡 有缺口` · `⚪ 阻塞`（需决策）· `➖ 无需替代`。
>
> **版本基线口径**：本仓库检出的 `data/` 当前为 **11.21.0 基线（738 辆）**，线上 Alibaba origin 的 **11.22.0 正式资产包为 742 辆**（详见 §2.1）。
>
> 姊妹篇：[game-data-sources.md](game-data-sources.md) 讲"每份数据从哪来、能否脱离 BlitzKit"（逐字段来源映射、spaced 规则、DVPL 契约、派生链）；本文讲"谁在用、谁维护、怎么分发"。两份文档共享同一套来源口径，改动其一时须同步另一份。导出、校验、发布与回滚操作统一见 [asset-publishing.md](asset-publishing.md)。

## 一、运行期核心数据（11 项，另含并驾齐驱系数侧车 3b）

运行期（Web / 3D 查看器 / 回放 / CLI）真正会读的 11 项。提取 / 维护工具索引见 §六。

| # | 数据 | 目前来源 | 可替代来源 | 替代完成度 | 剩余工作 / 备注 |
|---|---|---|---|---|---|
| 1 | `data/tanks.pb`（整车数值：弹种/火炮/HP/机动/模块） | **本机客户端解包编码（现役）**：`extract_vehicles.py` → `emit_vehicle_pb.py`（+ `local_pb_supplement.json` 2 条 BK 自建名） | 本身即客户端源；BlitzKit 降为对照源（`fetch-blitzkit` 保留） | ✅ 数据/接线 100% | 与 BK 全量对照 122 处全部定性（119 研发序 + 1 处 `10625` BK 错值 + 2 名字补表）；`field10` = 车体 HP、`field31` = `hull.weight`（非战斗重量，见 [client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) §2.5）；逐字段口径见 [game-data-sources.md](game-data-sources.md) §2.2 |
| 2 | `data/models.pb`（逐板装甲/spaced/履带厚/模型原点/包围盒/限位） | 同 #1 | 同 #1 | ✅ 数据/接线 100% | 按游戏研发序选档（修复 BK 模块 ID 序致 15 辆与 game_data 矛盾）；43 辆无炮塔 TD 炮塔盒为空心占位（[game-data-sources.md](game-data-sources.md) §2.3）；履带厚/原点改逐底盘 map（[decoupling-status.md](decoupling-status.md) §2）；炮管 `maskSlice` 完整记录另出 sidecar `data/gun_mask_slices.json`（478 条）→ 包 `data/gunMaskSlices.json`（视觉切片参数，非装甲边界） |
| 3 | `data/tank_cache.json` | 本机自产（派生自现役本机 pb + `game_data`；`equalizer` ← `data/equalizer.json`） | 同一派生链 | ✅ 随 ①② | 消费方读取字段清单见 §1a |
| 3b | `data/equalizer.json`（Tier Equalizer / 并驾齐驱五系数侧车） | **客户端 CSV**：`Data/XML/item_defs/vehicles/common/tier_equializer.csv.dvpl`（客户端拼写，DVPL type 2 / LZ4；11.22.0.1379 剥壳 27,637 B，647 行）+ `data/tank_id_bridge.json` / `tanks.pb` 联表（`tools/export_equalizer.py`） | 不适用（客户端模式参数表；BlitzKit 不参与） | ✅ 数据/接线 100%（`TankResolver` 载入并写入 `tank_cache` / `tank/{id}.json`） | 列：`maxHealthFactor / piercingPowerFactor / moduleHealthFactor / damageFactor / armorFactor`；键 `nation:vehicle_stem`；只认 loose 文件（zip 旧副本回退时 `meta.staleCopy=true`）；11.22 Matilda `4.1;2.83;1.6;2.56;3.1`；`unmatched` 不猜、`notInRoster` 4 个（23681/25201/26193/31009）。逐场真实值走回放 `game_mode` / `tier_equalizer`，契约见 [game-data-sources.md](game-data-sources.md) §2.11。**按版本导出**：`tools/export_version_equalizers.py` 写 `data/equalizer/<dataset>.json` + `index.json`（11.21.0.1235 = 644 行 / Matilda 3.64；11.22.0.1379 = 647 行 / 3.1），pack 内 `<pack>/data/equalizer.json` 是该版本权威 sidecar，同时重写 `tank/{id}.json` 与 `data/tank_cache.json` 内嵌字段。 |
| 4/5 | `data/game_data/{id}.json`（装甲模型 + 碰撞盒） | **客户端解包**：`item_defs/vehicles/{nation}/{model}.xml.dvpl` + `Parameters/{nation}/{model}.yaml.dvpl` | 本身即客户端源 | ✅ 100/100 | 文件定位用 pb `field32`；炮塔/炮管碰撞盒选段用 models.pb 映射（缺回退末位） |
| 6 | `data/tank_data/{id}.json`（→ 包 `tank/{id}.json`） | **本机 pb + `game_data`**——全链客户端解包 | 本身即客户端源 | ✅ 数据/接线 100% | 顶层 `shells` 与末档配置弹表同源；`configs[]` 用 `turret_node` / `gun_node` 保留 `models.pb` 的原生部件号，供两份 GLB 按同一编号选择；索引可空，检查失败时报告车型和配置；`model_has_turret=false` 来自客户端固定战斗室标记。逐炮塔 `turret_plates`/`turret_spaced` 与逐主炮 `gun_plates`/`gun_spaced`（缺失 fail-closed 不回退顶层 `armor_model`）；板/履带精度 **0.01 mm**（`round_armor_mm`）；`collision_boxes` 为 Parameters 代理盒，**不可**用 `collision.glb` AABB 替代（[game-data-sources.md](game-data-sources.md) §2.4）；`configs[].weight` = `hull.weight`；`burst_group_{count,interval}` 仅用于弹夹/连发炮 DPM |
| 7 | 弹种反解表（包 `data/shellKinds.json`） | 本机自产（`dump-shell-kinds --out data/shell_kinds.json`，须与 pb 同批重导，打包器 fail-closed） | 客户端 `shells.xml <kind>`（4 值闭集） | ✅ 数据/接线 100% | `atgm_heat`→HOLLOW_CHARGE 验证一致；坍缩按 `tank_id` 升序取首个（确定性） |
| 8 | `data/cache/models/{id}/*.glb` | **客户端解包（现役）**；BlitzKit 退为缺失兜底（`web/assets.rs::ensure_glb_bytes`，休眠） | 本身即客户端源 | ✅ 100/100 | 仓库 11.21 基线 738 辆，线上 11.22 为 742 辆；111 辆相对 BK 有意分歧（静态变换烘焙 / StateSwitcher 状态过滤，见 [local-model-export.md](local-model-export.md) §5.1） |
| 9 | `data/cache/tank_images/{id}.webp` + `crops.json` | **本机客户端解包**：`export_tank_icons.py` 剥壳裸 webp → `local_tank_icons/` 同步进 `cache/tank_images/`；BlitzKit 休眠兜底 | 本身即客户端源 | ✅ 数据/接线 100% | 默认 `@2x` 高清档（512×256 / 256×256；11.22 742/742 命中，11.3 MB；`--use-1x` 可回退）；`--emit-crops` 输出 `crops.json`（打包器 fail-closed），消费方按逐车 `canvas_w/canvas_h` 缩放（[game-data-sources.md](game-data-sources.md) §2.5） |
| 10 | `data/cache/maps/`、`data/cache/terrain/` | **客户端解包** `.sc2`/`.scg`、heightmap、colormap + `composite_overhead.py` 叠俯视合成 | 本身即客户端源 | ✅ 100/100 | 高度图缓存 `{key}.hm.c2.u16.bin`（`terrainLayout: 2` 自描述）；俯视缓存须带 `ground=true` 世代标记（[game-data-sources.md](game-data-sources.md) §5.5） |
| 10a | `data/cache/maps/{key}/destructibles.json` | **客户端解包** `.sc2` + `XML/destructibles.xml.dvpl` | 本身即客户端源 | ✅ 100/100 | 与回放切面 `destructible_events` 联表；55 键（36 基础 + 19 变体，打包物化 7 个映射差异变体目录） |
| 10b | 2D 战术底图 canonical（43 张 1254² WebP） | **本仓自产**：`map/<key>/ground.webp`（4096²）→ `tools/export_2d_basemaps.py`（冻结配方：对比 ×1.17 / 饱和 ×0.9748 / USM B） | 不适用 | ✅ 43/43 | 合计 31.49 MiB（q90 m6），Web 与 APK 共用同字节；包内 `map2d/` + `index.json`（**schemaVersion 2**：sha256 + `worldBounds`/`orientation`）提供免发版通道（[game-data-sources.md](game-data-sources.md) §5.6） |
| 11 | `data/data_version.json` | 本机自产（`game_version` 取 `Data/version.txt.dvpl`） | 本身即客户端源 | ✅ 100/100 | 仓库当前检出 `release/11.21.0` / 738 辆；线上正式包按 dataset 版本戳记录 |

来源分布：**11 项全部客户端解包/本机自产**；BlitzKit 仅保留交叉校验角色（`fetch-blitzkit`）与两处休眠兜底（GLB `web/assets.rs::ensure_glb_bytes`、图标 `web/assets.rs::tank_image_handler`）。

**弹种与枪序权威口径**：`tanks.pb` field9（`shells.xml <kind>`：0=AP / 1=APCR / 2=HEAT / 3=HE）是弹种权威，field7 `icon` 降为回退（运行期 `resolve_shell_type` 三级优先：id → icon → HE；`require_primary` 在射击复现传 true）。顶塔主炮按客户端 XML 文档序 = 研发序（末位 = 顶级）；弹药列表以共享 `components/guns.xml` `<shots>` 为权威，内联同标签条目合并覆盖（t11p2+ 空 `<shots>` 回落 `shells.xml`，见 [game-data-sources.md](game-data-sources.md) §2.7）。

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
| `equalizer` | Tier Equalizer（并驾齐驱）五系数 `{health, penetration, module_health, damage, armor}`（`data/equalizer.json` 同值；只有客户端 CSV 有该车行才出现）。消费方仅在用户开启/回放模式命中时缩放显示；十级车无 CSV 行但参与模式，系数按 1（无加成），其他等级缺行禁用并提示，不推断系数（[game-data-sources.md](game-data-sources.md) §2.11） |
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
| 坦克悬挂数据（包 `suspension/<id>.json`） | 客户端逐车 yaml `suspension:`（11.22 起兼容 `physicalWheels`；`export_tank_suspension.py`） | 不适用 | ✅ 已接线 | 11.22 线上 **732 文件 / 2.2 MB**（10 辆无悬挂块/禁用不产文件；仓库 11.21 基线 728）；`physicalWheels` 映射 `flag=movable/a=up/b=down`（outside/trackIndex/trackOffset 非零 fail-closed）；未定项（T4）见 [tank-suspension-client-re.md](tank-suspension-client-re.md) |
| 履带印数据（包 `tread/`） | 客户端逐车 yaml `treadParameters` + 13 张 `*tread*.dds`（`export_tank_tread.py`） | 不适用 | ✅ 已接线 | 11.22 线上 **743 json**（318 authored + 425 回落；11.21 基线 738）+ 13 贴图 + `textures.json`（WotbTools `scene/treadMarks.js` 消费） |
| `data/research/`（研发/配置数据面；包内 `research/**` 29 件 ≈ 2.8 MB） | **本机客户端解包**：`export_research_loadout.py`（图标 103 张留 WotbTools `common/research/icons/`） | 不适用（客户端独有） | ✅ 数据 100% | 11.22 线上 **742 辆 / 9 国**（仓库 11.21 基线 738 辆；预览增量留在 `data/research_t11_preview/`）：含 24 设备 + 9 预设、64 消耗品 / 85 补给、20 乘员技能、`params` 70 键、en+zh-Hans 文案与科技树 `tech_tree/{nation}.json`（304 节点 / 310 边；ru 回退 en）。全部非图标数据随包发布，口径与字段见 [client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) |
| `data/tank_mechanics.json`（包 `data/tankMechanics.json`；`tank/{id}.json` 顶层 `mechanics`） | 客户端 `Parameters` 的 `mechanics:` + `TankMechanics/*` 三语文案（Strings ∪ 运行时覆盖层，`export_tank_mechanics.py`） | 不适用 | ✅ 已接线并发布 | **187 辆 / 15 种机制**（三语）；TrayShell **6 辆**（APCR 4 段 `50/120/200/720 × 1.4/1.2/1.0/0.8`）；Rust 只挂顶层、无机制省略；契约见 [game-data-sources.md](game-data-sources.md) §2.10 |
| 数据版本差异计划 / 增量应用 | `plan_data_version.py` v2（`--strict` fail-closed）+ `apply_data_version.py`（`pack_incremental` + `data_version_handlers`） | 不适用 | ✅ 差异驱动 | 车辆资产逐项、core 整表只覆盖变化字节、地图 2D/变体整表；`data_version.json` 记录 `base/new`、`source_plan_sha256`、`changed_planes` 与 `pins`（[game-data-sources.md](game-data-sources.md) §5.1b） |
| 解包底座（DVPL/DAVA、DLC `packs/`） | 本机自产（Rust `dvpl.rs` + Python `tools/wotbtools/`，fail-closed 对齐） | 不适用 | ✅ 100/100 | 硬前提：本机客户端 `Data/`（同版本 SmartDLC 才叠 `packs/`，见 [game-data-sources.md](game-data-sources.md) §5.3–5.4） |
| 11.22 tier XI 预览包（超测通道 `11.4.0.138-r5`） | 公开 CDN `WotBlitz_11.4.0.138_t11r3.zip`（9 辆 XI）+ 11.21 基线 | 不适用 | ✅ 已上线（`11.4.0.138-r5-20261211-modelparts1`） | **747 辆 / 6,244 件 / 4,534.6 MB**（含 34 条 UI）；科技树 312 节点 / 0 pending / 318 边，弹种 2111，4 项新机制；8 张黄鸭封面按审定图覆盖（[覆盖清单](../data/tank_image_overrides/manifest.json)），详见 [game-data-sources.md](game-data-sources.md) §2.7 |
| 炮声资产（包 `sound/wpn/`） | 客户端 WwiseSound `SoundbanksInfo.json` + `weapon{,_basic}.pck`（AKPK `.wem` → `vgmstream-cli` → OGG） | 不适用 | ✅ 已发布 | **77 件**（75 OGG ≈ 3.8 MB + `index.json` + `gun_class.json`，736 车 / 1553 炮，7 类 × 3 层，500 m 衰减）；数据链见 [game-data-sources.md](game-data-sources.md) §2.8 |

引擎产物（WASM Release，`wotb-replay-wasm-*.zip`）构建自 `crates/replay-core|wasm`，**不含任何 pb**；上表三张注入表（`tankNamesJson` / `limitsJson` / `shellsJson`）是消费方的间接数据面。俯仰解码有效极限 = `limitsJson` 基础值 + 同 eid 的 122 改进型垂直稳定器加成（+4°仰/+3°俯，Type5 `0B` 配件串），不改 `tank/{id}.json`。

### 1c. 非数据类外部依赖

| 依赖 | 用途 | 可替代性 |
|---|---|---|
| 本机客户端安装（Steam `Data/` + `packs/`） | 所有本地解包链的输入前提 | ➖ 必须（`--game-data` / `--game-dir` 可覆盖路径） |
| BlitzKit 作为交叉校验对象 | 定期用本地提取结果与其 pb 做 diff，漂移即告警 | ➖ 保留该角色 |

## 二、分发渠道

共 **四条**，彼此独立：Alibaba 资产 origin（Web 与新 Android 的数据面主力）、COS
（旧 APK 与临时回滚，**legacy**）、GitHub Release（WASM 引擎）与 `/diffs`
（版本变更派生数据，见 §2.3）。

### 2.1 Alibaba asset origin（数据面主力）

生产目录由[公开版本目录](https://assets.wotbtools.com/versions.json)提供。下表记录 2026-12-11 的生产包及补件覆盖。导出、校验、发布和回滚见[统一手册](asset-publishing.md)。

TX1 的 `https://wotbtools.com/cloud` 已使用同一快照索引分流。阿里提供 `.json` 和 `.pb`，清华云盘提供模型、地图场景等其余文件并保留完整版本副本。默认生产域仍提供完整发布包。 [云盘分流发布流程](asset-publishing.md#4-清华云盘独立资产入口)

| Dataset | Release | 车辆 / 文件 | 覆盖摘要 |
| --- | --- | ---: | --- |
| `11.22.0`（默认） | `11.22.0-20261211-modelparts1` | 742 / 18,459 | 742 断带 + 7 组 UI（1,689 件）+ 740/742 [涂装相位](game-data-sources.md#涂装相位phasejson)（`19217`/`20497` 保持 404 fail-closed）；基础客户端 native-flow 涂装重导（7,934 件 runtime / 441 静态预览，9.216 GB）+ 涂装固定 isLong 精灵定向修复（8 GLB；BZT-70 光带水平）+ 射击域 `gun-effects/`（20 件）+ 36 个全量场景 GLB（917,882,524 B；24 精灵 / 1,466 速率粒子 / 8 网格粒子 / 262 场景动画，其中 215 条内联 `AnimationComponent`）；删除 42 个旧拍卖批次重复涂装文件；digest `sha256:04273b7c…` / delta 742；Equalizer sidecar 647 行 + tank/cache 内嵌五系数 |
| `11.22.0_1` | `11.22.0_1-20261211-modelparts1` | 742 / 18,467 | SmartDLC 7418925/7420271（19537 重导 + `ny_2027` 车库 + 742 断带）；native-flow 涂装 r3（7,939 件 runtime，421 GLB 含 64 状态网格粒子/原生流图、flow/噪声精灵与定时可见性）+ 涂装固定 isLong 精灵定向修复（8 GLB）+ `gun-effects/`（20 件）+ 同批 36 个场景 GLB（917,882,524 B；262 场景动画）；删除 42 个旧重复涂装文件；digest `sha256:284e0e2a…` / delta 742；Equalizer sidecar 647 行 + tank/cache 内嵌五系数 |
| `11.22.0_2` | `11.22.0_2-20261211-modelparts1` | 742 / 18,466 | SmartDLC 7425021/7425023；叠加与 `_1` 同字节的 native-flow 涂装 r3（7,939 件 runtime）+ 涂装固定 isLong 精灵定向修复（8 GLB）+ `gun-effects/`（20 件）+ 同批 36 个场景 GLB（917,882,524 B；262 场景动画），删除 42 个旧重复涂装文件；digest `sha256:5cb5380d…` / delta 742；Equalizer sidecar 647 行 + tank/cache 内嵌五系数 |
| `11.21.0_1` | `11.21.0_1-20261211-modelparts1` | 739 / 18,396 | 739 辆断带 + 7 组 UI（1,685 件）+ 739/739 [涂装相位](game-data-sources.md#涂装相位phasejson)全覆盖（`appearance3` 起，9 辆跨版车按 11.21.0_1 模型生成、19537 复用 11.22.0 验证行）；目录名同批回填（`standard2`）；digest `sha256:1dbd2dec…` / delta 739；Equalizer sidecar 644 行 + tank/cache 内嵌五系数 |
| `11.21.0` | `11.21.0-20261211-modelparts1` | 738 / 8,572 | Steam depot `444202 / 7369903689024228557` 核验 737 辆断带与 7 组 UI（缺 `It115_Rinoceronte.sc2.dvpl`，SHA-1 `57ecd53c56640edf2d61d710b1e5f62e550b4a16`）；无外观目录；digest `sha256:a5f03e50…` / delta 738；Equalizer sidecar 644 行 + tank/cache 内嵌五系数 |
| `11.4.0.138-r5`（超测） | `11.4.0.138-r5-20261211-modelparts1` | 747 / 6,244 | 11.21 基线 + 9 辆 XI，34 张目录 UI，显式选择（旧路径 `/v/11.4.0.130/`、`/v/11.4.0.138/` 指向同 ID） / digest `sha256:3d4a97a0…` / delta 748 |

6 套数据集的 `modelparts1` 更新了 4,451 个文件，覆盖 9,364 套模块配置。变更为 `tank/{id}.json` 的视觉和碰撞节点映射，以及超测通道的 `data/models.pb`。源站对 88,604 个文件重算 SHA-256，公网逐一回读了 4,451 个变更文件。旧 release 保留供回滚。

- **2026-12-07 `native-flow1` 现役发布要点**：三个 11.22 dataset 同步合入涂装原生动画流/粒子（基础端 `camouflage-11220-native-flow-full-r1` 19,969 件 / runtime 7,933 件；`_1`/`_2` 复用 `camouflage-11220_1-native-flow-full-r3` 19,997 件 / 421 GLB / 398 预览状态中 64 个含网格粒子 234 行含 82 行原生流图、14 状态含 flow 精灵 72 行、14 状态含噪声精灵 503 行、`partial` 306，runtime 7,938 件）、射击域 `gun-effects/` 20 件（`index.json` + 19 个 GLB，49,438,509 字节；738 车 1,557 炮塔/炮配置、1,667 炮口、709 车 1,345 条后坐、105 条粒子层）与 24 个新地图场景 `map/*/scenery.glb`（708,799,260 字节，覆盖诺曼底/矿山/荒原/荷兰动作、残骸切换、动态雾、嵌套与网格流图粒子；前序 `11.22.0-20261205-shot-effects1` 与 `11.22.0-20261206-map-shot-effects1`（18,500 件 / 15,705,414,943 字节）均已并入本版，旧 release 保留回滚）。挂件单 GLB `{scene}` 版仍待查看器支持合入后再发，线上维持 `{file}` 契约。三包 full verify PASS，公网 Carro 45 t 涂装、camo index、gun index、旧 19537 同尺寸 `model.json` 与地图场景抽样回读一致，`deploy/assets/verify.sh` PASS。Caddy 对 `.json` 启用 `zstd gzip`（涂装+挂件目录索引 25.8 MB → ~1.5 MB），二进制不压缩，Range/ETag/CORS 经 `verify-origin.sh` 复核 PASS。[涂装导出契约](tank-camouflage-client-re.md#涂装预设的状态动画) · [射击与地图动效契约](game-data-sources.md#回放坦克射击和炮管后坐) · [差异报告](replay-effects-diff-11.22.0.md)
- **2026-12-09 `equalizer1` 现役发布要点**：五个数据版本同步发布 Equalizer sidecar 与内嵌五系数：`11.22.0-20261209-equalizer1`（742 辆 / 18,459 文件 / 647 行，digest `sha256:db48f9e0…`）、`11.22.0_1-…`（18,467 / 647）、`11.22.0_2-…`（18,466 / 647）、`11.21.0-…`（738 辆 / 8,572 / 644，`sha256:167485e5…`）、`11.21.0_1-…`（739 辆 / 18,397 / 644，`sha256:453f4382…`）。五包 host `verify --full` PASS；`/v/<dataset>/data/equalizer.json` 回读 sha256 与 `data/equalizer/<dataset>.json` 逐字节一致（T-34 = 2.7/2.01/1.7/1.96/2.12；X 级 Type 5 无行）。`11.4.0.138-r5` 无 CSV 表，保持不可用，版本比较显示 incomparable。发布后回读必须带 cache-busting 或直连 origin（CDN `max-age=300` 会返回旧 manifest/旧文件；本次 _1 首轮 stamp 因此 fail-closed）。
- **2026-12-08 `map-anim1` 现役发布要点**：在三个 `map-all-fx1` 基座上替换 18 个 `map/*/scenery.glb`（delta 18 modified；其余 18 个场景 GLB 与基座逐字节相同），新增 DAVA `AnimationComponent` 内联 `AnimationData` 导出：Dead Rail 26 条（5 门 20 s 循环高射炮 + 21 架次 25 s 单次飞机，medvedkovo 7/46/47 共用）、Grossberg 168 条、Skit 10 条、Malinovka 2 条、Milbase 3 条、Italy 3 条、Himmelsdorf/Mountain/Karieri 各 1 条；全量 36 个场景 GLB 共 917,882,524 字节、24 条固定精灵、1,466 条速率粒子、8 条网格粒子、262 条 `mapMotions`（47 条既有 SimpleMotion + 215 条内联动画）。共享控制器、无 `RenderComponent` 的灯轴/轮轴等继续 fail-closed。三包 full verify PASS，默认包 digest `sha256:84b27a38…`、`_1` `sha256:ab8e4584…`、`_2` `sha256:bcd84168…`；`versions.json` 已切换，公网场景回读与 `deploy/assets/verify.sh` PASS；新场景已通过对象库 adopt 去重。[内联动画契约](game-data-sources.md#56c-场景常驻粒子--挂件动效--涂装相位数据2026-11-30)
- `map/` 公开注册表含 36 基础图与 7 个独立映射变体，`map2d/` 共 43 张底图及索引，详细格式见 [game-data-sources.md](game-data-sources.md#56-2d-战术底图wotbtools-前端资产的派生链)。

包内路径结构（按 **11.22.0 正式包 742 辆**口径；仓库检出 `data/` 为 11.21.0 基线 738 辆）：

| 包内路径 | 文件数（11.22） | 来自 / 说明 |
|---|---|---|
| `glb/{tank_id}/{model,collision}.glb` | 1,484 | #8（742 辆 × 2；11.21 为 1,476） |
| `glb/{tank_id}/track_damage.glb` | 742 | 同版 SC2 左右断带节点（候选门禁逐车校验；11.21.0 缺 17793 原版 SC2） |
| `glb/{tank_id}/phase.json` | 740 | 涂装脉冲相位（11.22 覆盖 740/742，`19217`/`20497` 保持 404 fail-closed；`11.21.0_1` 全覆盖 739/739；见 [涂装相位](game-data-sources.md#涂装相位phasejson)） |
| `tank/{tank_id}.json` | 742 | #6（由 `tank_data/` 改名；11.21 为 738） |
| `tank_images/{id}.webp` + `crops.json` | 743 | #9（默认 `@2x` + 展示裁剪框；11.21 为 739） |
| `game_data/{id}.json` | 742 | #4 / #5（11.21 为 738） |
| `data/` | **9** | #1 `tanks.pb`、#2 `models.pb`、#3 `tank_cache.json`、#11 `data_version.json`、派生 `tank_names.json`、#7 `shellKinds.json`、`gunMaskSlices.json`、`tankMechanics.json`、#3b `equalizer.json`（该 dataset 五系数 sidecar） |
| `map/{key}/…` | ~776 | #10：36 基础 + 7 变体（共享硬链接）；含 `scenery.glb`（36 场景含骨骼动作/状态切换、荒原动态雾、场景启动精灵/速率/网格粒子，见 [game-data-sources.md](game-data-sources.md#地图动作事件和动态雾)）/`ground.webp`/`ground.layers.json`/`terrain.{json,u16.bin}`/`mini.webp`（无运行时消费方，见 [game-data-sources.md](game-data-sources.md) §5.7）/`destructibles.json`/分层 `ground/*.webp`；另含 `decals.json`+`decal_*.webp`（仅 plant）、`grass.{json,bin,glb}`（28 基础 + 7 变体，60k × 12 B/实例）及 33 图主 GLB 内 `MapBorder` |
| `map/{key}/lighting.json`、`ibl.webp` | 43 + 43 | #10 配套：`export_map_lighting.py`（6 图含 `dynamicLights[]` 共 142 光源）+ `export_map_ibl.py`（~28 KB/图） |
| `suspension/{id}.json` | 732 | §1b 悬挂数据（11.21 为 728） |
| `tread/{id}.json` + `tread/textures/*` | 757 | §1b 履带印（743 + 13 + `textures.json`；11.21 为 752） |
| `map2d/<code>.webp` + `map2d/index.json` | 44 | #10b：`export_2d_basemaps.py` 写（43 图 + index；非打包器产物，重打包后须重跑） |
| `cover/<code>.webp` + `cover/index.json` | 44 | #10b：`export_2d_basemaps.py` 写 512² picker 封面（非打包器产物） |
| `research/**` | 29 | 配置器非图标数据（`meta.json` + 9 `modules/*.json` + 10 全局文件 + 9 `tech_tree/*.json`）；图标留 WotbTools `common/research/icons/` |
| `ui/**` | 1,689 | 7 组 UI 资产（11.21 为 1,685；超测 34；含 `battle-damage` 24 件，打包器缺组 fail-closed；[game-data-sources.md](game-data-sources.md) §2.9） |
| `sound/wpn/**` | 77 | §1b 炮声资产（75 OGG ≈ 3.8 MB + `index.json` + `gun_class.json`；重打包自动暂存回放；[game-data-sources.md](game-data-sources.md) §2.8） |
| `gun-effects/**` | 20 | 3D 回放炮口射击粒子与逐炮后坐索引（`index.json` + 19 个 GLB，49.4 MB；738 车 / 1,557 配置 / 1,667 炮口 / 709 车 1,345 后坐 / 105 粒子层；[game-data-sources.md](game-data-sources.md#回放坦克射击和炮管后坐) · [差异报告](replay-effects-diff-11.22.0.md)） |
| `camouflage/**` | 7,933（基础） / 7,938（`_1`/`_2`） | 涂装 runtime 资产（`native-flow1`：421/441 GLB 含原生动画流、网格/流图/噪声粒子与定时可见性、`index.json`/`inventory.json`/`patterns.json`/图案/遮罩；[tank-camouflage-client-re.md](tank-camouflage-client-re.md)） |
| `attachments/**` | ~1,052–1,136 | 挂件资产（[受限状态和发射曲线契约](attachment-action-queue.md)，56 套挂件、`index.json`/`inventory.json`/`effects/**` 与状态 GLB；[game-data-sources.md](game-data-sources.md) §5.6c） |
| `garage/**` | 17（5 车库） / 20（`_1` 6 车库） | 车库 GLB、光照、`environment.webp` 与预览（[tank-garage-client-re.md](tank-garage-client-re.md)） |
| `index.json` / `manifest.json` | 1 / — | 打包器生成（`index.json` 记 map_id → `key`/`display`/`variantKey`/`variant`；`manifest.json` 记全量 sha256，不登记自身） |

研究模块的末个内联数值优先于共享组件（含固定炮塔 0 kg）；XI 顶级弹槽旁路支持 `slots` 与历史直接数组。`scenery.glb` 的语义 extras：`extras.sky` 由 `Skyobject` 模板判定，`alphaMode=BLEND` 写 `extras.alphaBlend`，变体组失配写 `variantMappingIncomplete: true`（消费端 fail-closed 隐藏变体节点）；`terrain.json` 的 `terrainLayout: 2`、`terrainBinSha256` 与居中 `worldBounds` 契约见 [game-data-sources.md](game-data-sources.md#地形高度图布局与提取链terrainlayout-2)。

打包器 [scripts/export_asset_pack.py](../scripts/export_asset_pack.py) 同时完成改名与派生（`tank_data/`→`tank/`、`tank_names.json`、`terrain.json` sidecar、`data/shellKinds.json`、`tank_images/crops.json` 等，缺源或数量失配即 fail-closed）。

**地图派生顺序与发布流程**：重打包后必须按固定 5 步顺序执行「归档俯视缓存（`meta` 须含 `ground=true`，拒写旧代）→ 俯视合成（固定朝向 `YX`）→ 物化可破坏物变体 → 导出 2D 底图 → `--refresh-manifest`」，并以不可变 release + 断链覆盖发布到 Alibaba origin（含 `overhead/*.rgba` 禁传与 Caddy 300 s 缓存提示；COS 仅用于旧版回滚）。完整命令与防线统一维护在 [asset-publishing.md](asset-publishing.md)（对象库操作见 [asset-store.md](asset-store.md)）。

**不进包的**：`data/cache/local_*`（见 §三）、`data/replay_samples/`。

### 2.2 GitHub Release（引擎，非数据）

`wotb-replay-wasm-v<version>.zip` —— 由 [.github/workflows/release.yml](../.github/workflows/release.yml) 在 `[workspace.metadata.release].version` 变更合并到 `main` 时自动测试、构建、打 tag 并发布（版本策略见 [AGENTS.md](../AGENTS.md)；现值以 `Cargo.toml` / [index.md](index.md) 为准）。消费方按 **commit + sha256** 锁定到 `/wasm/<40 位 commit>/`，不浮动跟随 `main`。

### 2.3 `/diffs` 版本变更通道（派生数据，生产已发布）

`tools/version_diff.py` 将相邻主线 dataset（`data/version_lineage.json`：`11.21.0 → 11.21.0_1 → 11.22.0 → 11.22.0_1 → 11.22.0_2`）的语义差异写到 `release/diffs/`（`index.json` + 各 pair `summary.json`/`tanks/`/`maps/`/`items.json`）。它不属于 dataset manifest、不占对象库；本地由 `scripts/serve_asset_pack.mjs` **第 4 个位置参数**（`[port] [packDir] [datasetsDir] [diffsDir]`）伺服，生产 Caddy 从 `/srv/wotb-assets/diffs/` 伺服（整 pair 不可变，页面回读 `/v/<id>/version.json` 校验 release）。2026-11-28 生产上线回读 62 件（140,079 字节）全部匹配。

即时比较改为 WotbTools 客户端本地计算（2026-12-10）：浏览器 Worker 运行本仓固定提交的 `tools/version_diff.py`，读取各 dataset 现成的 `versions.json` / `version.json` / `manifest.json`、校验版本身份后按需计算任意有向版本对。Agent 仓已移除 `/compare/v1/` 服务，静态 `/diffs` 通道保留。比较器 0.2.3 将只有模型字段增删的车辆也记录在 `modelOnly`，原字段仍计入 `schema`。完整契约见 [game-data-sources.md](game-data-sources.md#58-版本变更-diff-通道diffs2026-11-27)。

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
- 封面图与 BK 封面同源同画（换源接近视觉无损），历史逐像素对照已完成并收口。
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
       #4/#5 game_data（装甲 + 碰撞，含 primary）        #8 GLB（11.21: 738 / 11.22: 742）
       #9 封面图（客户端剥壳字节，738 / 742）            #10/#10a maps/terrain/destructibles
       #11 data_version · 解包底座
       limitsJson · shellsJson · tankNamesJson · 补充表（dev_name 738 + BK 自建名 2 条）
       悬挂（728 / 732）· 履带印（738 / 743 + 13 贴图）· 机制（187）· 炮声（77）· 射击特效（20）· UI 7 组 · 外观域

  ⚪ 无缺口：BK 侧 122 处差异已全部定性（119 枪序＝口径、1 处 explosion_radius＝BK 错值
     已随换源修复、2 条名字＝补表兜底）；桥表可纯客户端重建（新车自动覆盖）

  ➖ 无需替代      tank_id 命名空间（只能固化桥表） · BlitzKit 交叉校验角色
```

**一句话结论**：运行期 11+1 个数据条目**全部**已由本机解包/自产承接——含 `tanks.pb`/`models.pb` 及其派生面与客户端剥壳封面图。外部依赖仅剩 BlitzKit 交叉校验（`fetch-blitzkit`）与两处休眠兜底（GLB `web/assets.rs::ensure_glb_bytes`、图标 `web/assets.rs::tank_image_handler`，均仅限 `web-debug` 本地调试）。引擎产物（WASM Release）不含任何 pb。

## 六、本地提取工具索引

入口默认指向 Steam 安装的 `Data/`，可用 `--game-data` / `--game-dir` 覆盖（正式快照置 `WOTB_CLIENT_SNAPSHOT=1`）。

### 6.1 Python 提取链（`tools/`）

底座（所有 Python 导出的公共依赖）：

| 路径 | 作用 |
|---|---|
| `tools/wotbtools/wotb_sc2.py` | DAVA `SceneFileV2`(.sc2) + DVPL 解包（KeyedArchive）；fail-closed 与 Rust `dvpl.rs` 对齐（[game-data-sources.md](game-data-sources.md) §5.3，`test_dvpl_decode.py`） |
| `tools/wotbtools/wotb_scg.py` | DAVA `SCPG`(.scg) 几何解码（顶点位偏移按 DAVA `RenderBase.h` 位号序，43 种掩码零失配） |
| `tools/wotbtools/dlc_packs.py` | DLC 覆盖层解析：`packs/<rel>` 优先于 `Data/<rel>`（[game-data-sources.md](game-data-sources.md) §5.4，`test_dlc_packs.py`）；Rust 同义 `game_extract::resolve_client_path` |

按提取目标的导出器：

| 提取目标 | 工具 | 产出落点 | 接线 |
|---|---|---|---|
| 2D 战术底图 canonical（43 张 1254²） | `tools/export_2d_basemaps.py`（冻结配方、`--verify` 三方与几何契约回读、`--self-test`、`test_2d_basemap_geometry.py`） | `release/2d-basemaps/` + 包 `map2d/` & `cover/` | ✅ |
| 地图场景（GLB + 地面 + 分层 + 贴花/草层/边界/水体/动效/雾/粒子） | `tools/export_map_glb.py`（`--ground-only`/`--scenery-only`/`--jobs`）+ `export_map_{lighting,ibl,ambient_sprites,motion,battle_motion,dynamic_fog,nested_particles,mesh_particles}.py` | `data/cache/maps/<space>.*` | ✅ |
| 地图可破坏物清单 | `tools/export_map_destructibles.py`（按 map_id 选变体 lka） | `data/cache/maps/<key>/destructibles.json` | ✅ |
| 坦克模型（`model`/`collision`/`track_damage`/`phase.json`） | `tools/export_tank_glb.py` + `export_tank_camo_phase.py`（静态变换烘焙 / StateSwitcher 见 [local-model-export.md](local-model-export.md) §3 铁律 14/15，`test_export_tank_static_transform.py`） | `data/cache/local_models/<id>/` → 同步进 `cache/models/` | ✅ |
| 坦克封面图 / 内容裁剪框 | `tools/export_tank_icons.py`（默认 `@2x`，`--use-1x` 回退，`--emit-crops`） | `data/cache/local_tank_icons/` → 同步进 `cache/tank_images/` + `tank_icon_crops.json` | ✅ |
| 车辆数值（`tanks.pb` / `models.pb`） | `tools/extract_vehicles.py` → `tools/emit_vehicle_pb.py` | `data/cache/local_pb/` → 现役 `data/{tanks,models}.pb` | ✅ |
| 坦克悬挂 / 地面履带印 | `tools/export_tank_suspension.py`、`tools/export_tank_tread.py` | `data/tank_suspension/`、`data/tank_tread/` → 包 `suspension/`、`tread/` | ✅ |
| 研发/配置/科技树与预览同步 | `tools/export_research_loadout.py`、`tools/sync_preview_research.py`、`tools/export_augment_icons.py` | `data/research/` → 包 `research/**`；全局图标进 WotbTools `common/research/icons/` | ✅ |
| 车辆机制 + 官方文案 | `tools/export_tank_mechanics.py`（`test_export_tank_mechanics.py`） | `data/tank_mechanics.json` → 包 `data/tankMechanics.json` + `tank/{id}.json` | ✅ |
| Tier Equalizer（并驾齐驱）五系数 | `tools/export_equalizer.py`（客户端 `Data/XML/item_defs/vehicles/common/tier_equializer.csv.dvpl`，DVPL type 2 / LZ4；表头五列校验；`nation:vehicle_stem` 经 `data/tank_id_bridge.json` + `tanks.pb` 联 tank_id；坏行 fail-closed）；`tools/export_version_equalizers.py` 逐 dataset 导出；`tools/apply_equalizer_to_pack.py` 原子重写 pack 内嵌字段；单测 `tools/test_export_equalizer.py` / `tools/test_apply_equalizer_to_pack.py` | `data/equalizer.json` + `data/equalizer/<dataset>.json`（`meta` + `tanks`；11.22 647/647、11.21 644/644）→ Rust `TankResolver` 载入并写入 `tank_cache` / `tank/{id}.json` 的 `equalizer`；pack `data/equalizer.json` 供版本 diff | ✅ 数据/接线完成；逐场广播见回放 `game_mode` / `tier_equalizer`，版本比较见 [game-data-sources.md](game-data-sources.md) §2.11 / §5.8 |
| 动态装甲状态声明 | `tools/extract_armor_states.py` | `data/armor_states.json`（6 车 12 态） | ✅ |
| 俯视地面合成与归档 | `tools/composite_overhead.py`（常量 `YX` + `ground=true` 世代护栏，`test_overhead_guard.py`）+ `tools/archive_overhead_bake.py` | 写回 `<pack>/map/<key>/ground.webp`；归档至 `release/overhead-bake/` | ✅ |
| 3D 回放炮声 | `tools/export_gun_sounds.py`（需 `vgmstream-cli` + `soundfile`）+ `tools/export_gun_class.py` | 包内 `sound/wpn/`（77 件） | ✅ |
| 3D 回放射击粒子与炮管后坐 | `tools/export_replay_gun_effects.py`（`test_export_replay_gun_effects.py`） | `data/replay_gun_effects/` → 包 `gun-effects/`（20 件） | ✅ |
| 客户端 UI 元素（7 组含伤情图集切片） | `tools/export_ui_elements.py`（`--group`/`--all`/`--list`，DLC 优先，`test_export_ui_elements.py`） | `data/cache/ui/<group>/` → 包 `ui/**`（11.22 为 1,689 件） | ✅ |
| 外观资产（涂装 / 挂件 / 车库） | `tools/export_tank_camouflage.py`、`tools/export_tank_attachments.py`（+ `export_attachment_{flow,particles}.py`、`attachment_preview_actions.py`）、`tools/export_tank_garage.py` | 独立导出目录 → 打包器 `--{camouflage,attachments,garage}-dir` 接入包 | ✅ |

当前本地导出器还会核对[地图共享动画路径](game-data-sources.md#地图动作事件和动态雾)、[车库进场动作和粒子](tank-garage-client-re.md)、[外观的片段时钟及挂点](attachment-action-queue.md)和[预设逐场景支持记录](tank-camouflage-client-re.md#涂装预设的状态动画)。这些字段随候选导出验证，已发布包的版本、文件数和指针不变。

### 6.2 Rust 侧解包（`src/wargaming/`，由 CLI 子命令驱动）

| 模块 | 作用 | 驱动命令 |
|---|---|---|
| `dvpl.rs` | DVPL 解码（fail-closed 三项核对，[game-data-sources.md](game-data-sources.md) §5.3）+ 装甲 XML / 碰撞 YAML 解析 | `parse-game`、`extract-game` |
| `game_extract.rs` | 批量提取 → `data/game_data/{id}.json` | `extract-game --force`、`update-data` |
| `map_assets.rs` | 与客户端同链解析地图注册表、提取底图 / 地形 / 小地图（小地图按 space 取注册表首条目） | `fetch-terrain`、`fetch-minimaps` |
| `data_version.rs` | `data/data_version.json` 版本指纹（读 `Data/version.txt.dvpl`） | `update-data` |
| `tank_configs.rs` / `tank_resolver.rs` | 配置 / 装甲领域层与摘要 | `dump-tank-data` / CLI 分析链 |

### 6.3 对照 / 验证（非导出源）

`tools/compare_vehicle_data.py`（车辆数值逐字段对照）、`tools/test_export_variants.py`（变体标签单测）。

### 6.4 打包 / 分发 / 本机辅助

| 路径 | 作用 |
|---|---|
| `scripts/export_asset_pack.py` | 收拢产物为 `release/asset_pack/`（`index.json` / `manifest.json`）；`--refresh-manifest` 按包内容重算 sha256 |
| `tools/materialize_destructible_variants.py` | 打包链末端：只给 `destructibles.json` 映射确有差异的地图变体物化独立 `map/<key>/`（须在 composite 之后、`export_2d_basemaps` 之前、`--refresh-manifest` 之前） |
| `tools/version_diff.py` | 相邻主线 dataset 语义 diff（输入 `data/version_lineage.json` + `release/datasets`，输出 `release/diffs/`；`--strict` fail-closed，单测 `test_version_diff.py`） |
| `scripts/serve_asset_pack.mjs` | 本机 CORS 伺服 `release/asset_pack`、`/v/<dataset>/...`、`/versions.json`、`/diffs/...`（第 4 个位置参数）；不含 `/compare/v1/` 反代（客户端本地比较，见 [本地资产伺服](game-data-sources.md#本地资产伺服)） |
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
`scripts/export_asset_pack.py` 收口，按 [asset-publishing.md](asset-publishing.md) 发布到 Alibaba origin 的新 release；
COS 仅作旧 APK / 回滚只读 legacy，严禁向 COS 根目录发布新内容。
