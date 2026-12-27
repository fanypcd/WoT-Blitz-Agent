# 游戏数据来源与 BlitzKit 依赖评估

全量包从已校验的客户端快照经 `tools/export_data_version.py full` 统一生成。候选包记录快照、车辆桥表、补充表、Agent 二进制和研发清单摘要，并核对研发表与车辆资产覆盖。严格计划仍用于增量构建。操作见[客户端数据导出与发布](asset-publishing.md)。

上一版超测客户端 `11.4.0.138_7408695` 的全量导出覆盖 747 辆车及 1,566 个带耐久的炮管配置。机制表包含 196 辆车的 24 种机制，文案只导出该版本车辆声明的机制。同版原生 Equalizer 表有 644 行，其中 643 行匹配发布车辆集合，`european:Cz30_TBT` 未匹配。

按车辆 ID、炮塔和炮管内部名对齐后，1,566 个配置的炮管耐久与 OT12 一致。上一版客户端的 IS 缺少 IS-122 炮塔节点（影响三个配置），该炮塔的 100 mm D10T 配置还缺炮管节点。Sturer Emil 缺少 105 mm K18 炮管节点。四套配置保留数值，模型选择拒绝加载。

上一版超测正式资产入口与 Web g3 提供 `11.4.0.138-r5-previous-20261216-full1`。该包于北京时间 2026-12-16 10:33:23 打戳，包含 18,721 个文件、14,297,517,039 字节及 43 张 2D 底图。Manifest SHA-256 为 `24788f1e15986f57f39100f3fdc4b9c466ee7c67f1773a27a3c307dec8ac0e43`。18,721 个文件均经本地整包校验，2,649 个新增或变更的版本化路径已从公网逐件回读 SHA-256。旧 Web g2 保留 `11.4.0.138-r5-previous-20261215-complete1`。

## 新候选包完整性

正式版、超测与 SmartDLC 使用同一套[导出与发布流程](asset-publishing.md)。全量从客户端 ZIP 的完整 Data 清单复核源文件，按候选包的 `tanks.pb` 重建车辆表，运行模型、涂装、挂件、车库及缩略图、UI、地图基地和回放特效导出。研究、音频、地图场景等由上游基础包提供。增量必须使用 apply 阶段固定的计划。新包的 `asset_release.py stamp` 强制检查收尾记录、必需分节、查看器 inventory、版本、关键引用及逐件 SHA-256。直接刷新 manifest 无法补齐缺件，也不能替代收尾。旧 release 的只读验证与回滚保持兼容。

生产 OT12 包 `11.4.0.138-r5-20261214-ot12-complete1` 于北京时间 2026-12-14 00:00:37 生成，现由规范 dataset `11.4.0.138-r5` 提供。客户端 `11.4.0.147_7434309 12.0.0_supertest2 WOTB_Win7` 的 Data 含 49,923 个文件。以同版 lightfix3 为基础包，重导后清单共 19,065 个文件、15,963,896,105 字节，SHA-256 为 `e0958fd5b096f31a26ab9c8e1b66e3f4e59e497772ed539ae4f8eae550fe921c`。覆盖 747 辆车、44 个地图资源键、6 个车库及缩略图、1,147 条涂装登记、56 套挂件、20 个回放特效文件和 2,005 个 UI 文件。节日挂件对应 362 辆车，九个状态仍为部分预览。车辆 5889 有 11 条登记缺少场景挂点，组队车库的 `field_flowers_RM` 使用已记录的 BC1 回退。同步 UI 时先清理失效拼写，再安装源路径，并逐组校验文件名与摘要，避免 Windows 上大小写变更造成丢件。

乘员技能图标按客户端 `avatar.xml` 的声明解析，先读 `icon/name`，缺省时读 OT12 使用的 `lobbyIcon`。坦克封面别名按含国家标签的整文件名核对，兼容 Jagdtiger、Snowstorm 和 Tankenstein 在 11.22 与 OT12 的命名。

> 回答两个问题：**每一份数据到底从哪来**，以及**能否摆脱对 BlitzKit 数据源的依赖、
> 改由解析本机游戏文件自产**。文末附资产 origin（Alibaba；COS 为 legacy）发布流程与
> 运维陷阱。所有结论均有实测证据。

## 一、结论

**数据内容可以本地自产，运行期 11+1 项数据现已全部客户端化。** BlitzKit 降级为
"**交叉校验对象**"（`fetch-blitzkit` 保留，定期用本地提取结果与其 pb 做 diff，漂移即
告警），运行期与提取链都不再依赖它。

- 已由游戏文件替代：`tanks.pb` 全部内容、`models.pb` 全部内容、GLB 几何、坦克封面图、
  地图资产（场景/地形/底图/小地图/可破坏物）；
- `tank_id` ↔ 游戏模型名的桥：游戏本地文件**不含现成的表**，但
  `tank_id = (list.xml <id> << 8) | 国家基数` 可**纯客户端重建**（全量一致），桥表已
  固化入库（§三）；
- 提取链与对照链共用同一套口径，换源过程以"BK ↔ 客户端"全量对照收口
  （剩余 122 处差异全部定性，见 [data-inventory.md](data-inventory.md) §一）。

---

## 二、数据源清单

### 2.1 当前来源

| 产物 | 当前来源 | 本地可否替代 | 证据 |
|---|---|---|---|
| `data/tanks.pb` 坦克数据库 | 本机客户端解包编码（`tools/extract_vehicles.py` → `tools/emit_vehicle_pb.py` + 补充表；BlitzKit 降为对照校验源） | ✅ 完全 | §2.2 |
| `data/models.pb` 模型定义 | 同上（同批） | ✅ 完全 | §2.3 |
| `data/cache/models/{id}/*.glb` | **本机客户端**（`tools/export_tank_glb.py` 自产；BlitzKit CDN 仅缺失兜底） | ✅ 已实现并接线 | §2.4 |
| `glb/{tank_id}/track_damage.glb` | 对应游戏版本的客户端 SC2/SCG，精确选择 `chassis_track_crash_L` 和 `chassis_track_crash_R`。沿用 WotbTools 正常车模坐标、LOD0 与材质 | `export_tank_glb.py --track-damage-only` 可独立补导。正式候选必须完成逐车覆盖校验 | 线上逐版本覆盖见数据清单 |
| `data/cache/tank_images/{id}.webp` | **本机客户端**（`tools/export_tank_icons.py` 剥壳字节；BlitzKit 仅缺失兜底） | ✅ 已实现并接线 | §2.5 |
| `data/game_data/{id}.json` 装甲/碰撞盒 | 本机客户端 DVPL | — | §2.2/§2.3 |
| `data/tank_cache.json` | `tanks.pb` 派生（纯本地，**不经 WG API**） | ✅ 随 pb | — |
| `data/equalizer.json` + `data/equalizer/<dataset>.json`（Tier Equalizer 五系数） | 本机客户端 `XML/item_defs/vehicles/common/tier_equializer.csv.dvpl` + `tank_id_bridge`/`tanks.pb` 联表（`tools/export_equalizer.py`；逐 dataset `tools/export_version_equalizers.py`） | ✅ 完全（不依赖 BlitzKit） | §2.11 |
| 地图资产（底图/地形/小地图/场景；**2026-11-17 起含水体主体/Flora 网格、投影贴花 `decals.json`+图集、`lighting.json` `dynamicLights[]`**） | 本机客户端 | — | `tools/export_map_glb.py` + `tools/export_map_lighting.py` |

`data/tank_cache.json` 直接由本机 `tanks.pb` 派生；本仓已裁撤 WG 战绩查询层，不访问 WG API。

### 2.2 tanks.pb 的内容 ← 游戏 XML

来源是 `Data/XML/item_defs.zip`（3MB、892 条目）内：

- 车辆定义 `vehicles/{nation}/{model_name}.xml.dvpl`（约 790 个；其中 **6 辆**在
  `<extras><armorsStatesController>` 声明动态装甲状态，由 `tools/extract_armor_states.py`
  提取为 `data/armor_states.json`，运行时语义见 [data-inventory.md](data-inventory.md) §1b）
- 共享模块 `vehicles/{nation}/components/{guns,shells,turrets,chassis,engines,radios,fuelTanks}.xml.dvpl`（72 个）
- tier：`Data/Configs/TechTree/{nation}_tree.yaml.dvpl` 的 `position[0]`
- 名称（**两个字符串源**）：
  1. 随包基础快照 `Data/Strings/<lang>.yaml.dvpl` 的 `#<nation>_vehicles:<KEY>`——**必须按
     元素自带的完整前缀键字面查**（`gb_vehicles` 450 键与 `uk_vehicles` 478 键并存、逐条
     不同；裸键回退会跨系相撞），值里的 YAML 转义（`ä`→ä）需解码、值捕获须
     转义感知（`"` 正则会 被 `\"` 截断），A/B 尾字母重复条目的名字可回退其基础键；
  2. **运行时本地化覆盖层**：客户端从 CDN 下载并缓存到
     `%LOCALAPPDATA%/wotblitz/DAVAProject/cache/`——共两处、用途不同（全盘 token 扫描
     31300 个文件定界）：
     * `localizations/<lang>.yaml`（**车辆/模块名**所在，带 `.etag` HTTP 缓存；
       `Data/server_config_urls.yaml` 指向 conf CDN）；
     * `dynamicContentLocalizations/<lang>.yaml`（**活动/offer 文案**，键形如
       `2025-tank-12/Title`；2026-10-10 实测不含车辆/模块名——**该结论被 11.21.0_1 推翻**
       （2026-11-13）：新收藏车 Relic D3（Oth99_Relic）的车辆/部件/炮/引擎名键**只在
       dynloc**（`localizations/` 同步后仍 0 命中），随 `s11.21.0_1` 的
       `localizations/11.21.0_1_7405734/<lang>.yaml` 下发——**后期 SmartDLC 收藏车的
       名字键落在 dynloc**，提取器的名字回退链已把 dynloc 作第三源接入
       （`extract_vehicles.py::Names.OVERLAY_DIRS`，同款缺失键回退 + 拉丁值过滤））。
       **随包 strings 不含上线后新增的
     活动/BP 车与模块名**——BP 车在 `camouflages.yaml` 注册、名字键（`<stem>_Custom[_short]`）
     只在覆盖层里——这就是"游戏能正常显示名字、而只读 `Data/` 的解包查不到"的原因。
     覆盖层按客户端语言缓存（实测机为 zh-Hans），但**专名跨语言同形**（Turbo/Magnate/
     Panlong 等 24/24 与 BlitzKit 英文名逐字一致）；提取器把它作**缺失键回退、只接受拉丁值**。
     **研究导出（物品名）**另外把同一覆盖层按语言匹配用作缺失键回退（zh-Hans 取中文名，
     如 `#artefacts:tungstentip/name` → 钨心弹）；en 无本机覆盖层，5 个后期标准物品名由
     导出器补充（`ITEM_NAME_SUPPLEMENT`），ru 按既有约定回退 en。英文数据不会取中文覆盖层值。
     依赖注记：per-user 运行时缓存（需客户端登录同步过；新装/未同步时会缺）

**SmartDLC `packs/` 持久叠加层**：客户端微更新槽位解包至 `%LOCALAPPDATA%/wotblitz/packs/`，以相同相对路径覆盖 `Data/`（含完整车辆 XML、组件、参数、模型、图标与本地化）；主版本（如 11.22.0）源根为纯 `Data/`，仅同版本 `s<ver>_<n>.yaml` 槽位作覆盖层。统一读取优先级与 DLC 差异审计口径详见 §5.4。

**定位陷阱**：共享弹种定义不在 `vehicles/` 顶层，按文件名搜 `*shell*` 会一无所获；
正确做法是解码整个 zip 后全文检索弹种名，命中 `components/shells.xml`。

**逐字段实测（T-34 样例，与 BlitzKit `tank_cache.json` 完全一致）**：

| BlitzKit 字段 | 游戏来源 |
|---|---|
| `penetration` / `penetration_far` | `guns.xml` 的 `<shots><X><piercingPower>85 72</piercingPower>`——一个标签两个值，近/远 |
| `damage` / `module_damage` | `shells.xml` 的 `<damage><armor>140</armor><devices>105</devices></damage>` |
| `shell_type`（`ap`/`hc_premium`/…，field7） | 同 shell 的 `<icon>`（9 值显示令牌） |
| 弹种权威枚举（field9） | 同 shell 的 `<kind>` → 0=AP/1=APCR/2=HEAT/3=HE（4 值闭集；与 icon 交叉表零矛盾，`atgm_heat`→HOLLOW_CHARGE 即 field9 修复的坑） |
| `velocity` / `range` | `guns.xml` 的 `<speed>` / `<maxDistance>` |
| `caliber` / `normalization` / `ricochet` / `explosion_radius` | `shells.xml` 的 `<caliber>` / `<normalizationAngle>` / `<ricochetAngle>` / `<explosionRadius>` |
| 装填/瞄准/散布/弹鼓/连发 | gun 级 `<reloadTime>` `<aimingTime>` `<shotDispersionRadius>` `<clip>` `<burst>` |
| `hp` / `hp_top` | `hp` = 车体 `<maxHealth>` + 顶炮塔 `<maxHealth>`（基础）；`hp_top` 仅 XI = `hp` + `<upgradeProgression>` 的 `ATTRIBUTE_NAME_MAX_HEALTH` 节点（顶级配置，见 §2.7） |
| 机动 | `<speedLimits>`、chassis 的 `<rotationSpeed>` |
| shell `id` | `shells.xml` 的 `<id>`，经 `loadout::blitzkit_shell_global_id` 换算到回放/BlitzKit 的全局弹种域 |

研究模块优先读取车辆 XML 中最后一次给出的内联数值，缺值时才查该国共享组件。StuG III 的固定炮塔重量为 0 kg。T26E4 的开炮隐蔽系数在同一个炮定义中出现两次，两个导出链都读取末项。

名册中的 `collectible` 标签确定收藏身份。A201_Jezevec 带有该标签，其最后一个价格条目为 0；保留收藏身份与生效价格两项独立事实。

XI 的逐弹槽旁路按 `tanks[id].slots[]` 保存穿深和伤害加成。缓存构建器也可读取旧的直接数组；文件存在但记录形状损坏时会报告数据错误。

**弹药列表的权威来源是共享炮定义**：`vehicles/{nation}/components/guns.xml`
的 `<shots><shell_tag><piercingPower>` 带弹道与穿深；车辆 XML 内联 `<shots>` 是价格/可用性叠加
（`<shell>shared<price>…`），个别车引用的弹种族与共享定义不同（`J24_Type_57`：内联 base 族在
客户端无任何弹道数据 → 穿深 0；共享 A 族 = 218/260/65 与 BlitzKit 一致）。解析规则：按共享
`<shots>` 列表迭代，内联同标签条目合并覆盖其余字段。

**其它名称/参数相关文件**（扫描所见，未接入）：`hangarBaseParamsPrecomputedData_generated.yaml`
（车库预计算表，含各车参数与 stem）、`DAVAProject/cef_data/cache/`（内嵌浏览器新闻缓存，噪声）。

### 2.3 models.pb 的内容 ← 游戏 XML + 几何

| BlitzKit 字段 | 游戏来源 |
|---|---|
| 逐板厚度 `plates` | 车辆 XML `<armor><armor_N>VALUE` |
| 间隙甲 `spaced` | `<armor_N>` 内含 `<vehicleDamageFactor>` 子节点（规则见 §四） |
| 主装甲 `primary` | `<primaryArmor>armor_1 armor_3 armor_12`（位置序 front/sides/rear） |
| 俯仰极限 `pitch` | gun 的 `<pitchLimits>-20 10</pitchLimits>` + `<extraPitchLimits><back>-20 3 27</back>` |
| 射界 `yaw` | turret 的 `<yawLimits>-180 180` |
| 炮塔/主炮→模型节点号 | 装甲定义使用 XML `hitTester.collisionModel` 的部件号。无碰撞路径声明时取 `models.undamaged`。导出包另验证默认视觉场景节点。 |
| 碰撞盒 / 原点 | 碰撞模型几何（需 DAVA 解析） |
| 炮塔初始姿态 `initial_turret_rotation` | 车辆 XML `<turretInitialRotation><yaw>/<pitch>/<roll>`（度）——与 models.pb field3 逐值一致（.sc2 的 TransformComponent 全是单位阵，不是来源） |
| 履带厚度 / 原点 | chassis 段；已按**逐底盘 map** 保留（C1 修复，见 [decoupling-status.md](decoupling-status.md) §2） |
| 炮管裁切平面 `maskSlice` | Parameters YAML `maskSlice.<gun_NN>`：`planePosition`(3D)/`planeNormal`/`planeAxis`/`planeSliceMode`/`frustumCone*`——models.pb 只带 `planePosition[1]` 标量；完整记录导出 sidecar `data/gun_mask_slices.json`（478 条，键 `tank_id:turret_local:gun_local`），包内 `data/gunMaskSlices.json`；与 gunRecoil/gunMarks 同组的**视觉/特效切片**参数，不作装甲判定边界（viewer 裁切仍用 BlitzKit 的 `gun_mask` 标量） |

**俯仰装备加成（2026-11-01 接入）**：客户端装备 **id=122 `improvedPitchLimitsSystem`**
（改进型垂直稳定器）的 `script.params.bonusValues` 为 `upperPitchLimitIncrease=4`、
`lowerPitchLimitIncrease=3`。上表 `pitch` 仍是 models.pb 的**基础极限**；回放解码时按
实体实际配件串（Type5 `0B`）叠加 4°/3°（基础与 front/back 扇区同增益，transition 不变）。
可用性由每车 `<optDevicePreset>` 决定：当前 11 辆 `AlternatePitchGrouserPreset`
+ Rinoceronte 的 `DrumGunPitchLimitsPreset`（共 12 辆）。数值锚定测试见
`crates/replay-core/tests/pitch_device_data.rs`；`tank/{id}.json` 不预计算有效值。

**逐炮塔/逐主炮装甲透出**（2026-10-17）：`tank/{id}.json` 的 `configs[]` 现在带
**additive** `turret_plates`/`turret_spaced`（按 `config.turret_index` 对应的 models.pb
炮塔变体）与 `gun_plates`/`gun_spaced`（逐主炮；`gun_thickness` 已有）。顶层
`armor_model.turret/gun` 仅保留为 tank 详情卡的**顶级摘要**。多炮塔/多主炮车（如 10625
stock `turret_01` plate 11 = 130 mm 主装甲 vs top `turret_02` plate 11 = 30 mm 间隙甲）
必须按当前 config 取表，不能把顶级摘要套到 stock——消费方按 `turret_index`/当前主炮
选表；字段缺失按 0/空 **fail-closed，不回退 `armor_model`**。

**视觉与碰撞部件标识**：`tank/{id}.json` 的 `configs[]` 以模块 ID 联表 `models.pb`，
输出原生整数节点号 `turret_node` / `gun_node`，对应两份 GLB 的 `turret_NN` / `gun_NN`。
缺失节点号、重复模块对或视觉 GLB 不匹配时，导出报告车型和配置。旧包必须以同版本 `models.pb` 刷新。
`model_has_turret=false` 来自客户端 XML 的 `<hull><fakeTurrets>`，允许固定战斗室的视觉场景没有炮塔节点。
回放需要唯一模块对或唯一客户端配置。几何缺省和载入错误由消费端显示或记录。碰撞网格缺失时只保留可确认的装甲板。
旧索引仍按视觉 GLB 默认场景的数字节点号排序生成，遍历全部根及其子节点，排除备用状态场景。
VK 30.01 H 的客户端映射为 2 / 11，视觉排序索引为 1 / 9。
超测 XM69 Hacker（30497）的 `undamaged` 路径声明 `Gun_01`，而 `collisionModel` 和视觉、碰撞两份 SC2 都使用 `Gun_02`。诊断保留这项源冲突，线上超测包的 `data/models.pb` 使用已验证的 2。

2026-12-11 的 `modelparts1` 已将映射发布至生产的 6 个数据集，覆盖 9,364 套模块配置。旧索引保留基线值以兼容旧客户端，WotbTools #1242 起按节点号选择视觉和碰撞部件。发布记录见[数据存量 §2.1](data-inventory.md#21-alibaba-asset-origin数据面主力)。

**厚度序列化精度**（2026-10-20）：`tank/{id}.json` 的 plate/track 厚度按 **0.01mm**
清洗（`round_armor_mm`），既去掉 f32 尾差又保留 `6.35` 这类真实板值；**不要退回
0.1mm**——那会把 6.35 舍成 6.3，HE/判定少 0.05mm。738 辆数据随本版重生成。

**枪序口径**：顶塔主炮列表按 **XML 文档序 = 游戏研发序**（末位 = 顶级主炮）导出；
BlitzKit 的 models.pb 是**模块 id 升序**（与研发序在 105 辆上序不同——92 辆末位主炮不同，
其中 15 辆末位主炮板集实际不同）。客户端 XML 每个 gun/turret 条目带 `<level>` 研发
等级与 `<unlocks>` 研发图，可作为交叉校验。

**空心碰撞盒口径**：43 辆无炮塔 TD（AT-SPG，固定战斗室车，如 StuG III G /
SU-85 / Hetzer / JPanther / Tortoise / T110E3）的**炮塔**碰撞盒两侧都只有空占位——客户端参数
YAML 无 `turret_NN` 段（实测 SU-85：`turret_` / `gun_` 0 处），item_defs XML 的炮塔 bbox 为全 0，
BlitzKit models.pb 也只有 **4 字节空消息**（`0a 00 12 00`，min/max 两个空 Vec3）。因此判据统一
为：**min/max 双双为空消息 = 无数据**，不是"零盒"。Rust 严格解析（`parse_vec3` 空 → `None`）
把它落成 `null`（包内这 43 辆 `collision_boxes.turret` = null，其余 chassis/hull/gun 三盒
738/738 齐备）；Python 对照器与 `extract_vehicles.py` 为对齐 pb 序列化而保留全 0
（该文件注明"全 0 bbox 不省略——实测 43 个炮塔"）。⚠️ 换源/对照时不得把空心读成实值。

### 2.4 GLB 几何 ← 客户端模型文件

**权威路径不在目录约定里，而在逐车的参数 YAML**：`Data/3d/Tanks/Parameters/<小写国名>/<模型名>.yaml.dvpl`
的 `resourcesPath.blitzModelPath`（碰撞走 `resourcesPath.collisionMesh`）。两项必填，目录大小写和文件名按资源声明解析。导出前确认两份 SC2 和对应 SCG。

**部件的 `collision_boxes` 不是这套碰撞网格的包围盒**：`tank/{id}.json` 的
`collision_boxes` **四盒全部直读** `Parameters/<小写国名>/<模型名>.yaml.dvpl` 的
`collision.*` 段（hull/turret 的**选段**仍用 models.pb 的模块→节点映射，但 bbox 数值
不再经 models.pb），是客户端的**部件代理盒**，也是回放 hash6 命中段
（`DecodeShotSegment`）的 1/255 量化框；`collision.glb` 则是
`CollisionMeshes/*.sc2/.scg` 的装甲三角网格（每顶点第 8 个 float = 装甲板号）。两者都是
本机客户端解包，但定义不同：全量 738 辆中 287 辆的 hull 盒与网格 AABB 完全相等，其余主要
在 +z 有差（中位 20.8mm、p90 81.7mm、最大 426mm）。射击复现/解码必须用部件盒，**不能**用
网格 AABB 替换，盒缺失时 fail-closed（本机审计换框后首发板匹配 488→457、部件匹配 577→502；
见 [回放与射击逆向总集](回放与射击逆向总集.md) 第四篇 §6.3「固有差异界限」——部件盒 vs 网格 AABB）。

XML 和 Parameters 树使用 `tanks.pb` 的小写国名。模型文件的子路径直接读 YAML，例如 PzIV 位于 `German/G79_Pz_IV_AusfGH/...`。

导出实现 = `tools/export_tank_glb.py`（复用地图管线的 DAVA 原语：`wotb_sc2.py` 解
KeyedArchive 实体树、`wotb_scg.py` 解 PolygonGroup 顶点/索引流 + `GlbBuilder`）。
验收口径 = **逐字节 + 节点顺序**（见 [local-model-export.md](local-model-export.md)）。

### 2.5 封面图 ← 客户端本地

> 现役来源 = 本目录（`tools/export_tank_icons.py` 剥壳裸 webp；**默认 `@2x` 高清档**，
> 11.22 客户端 742/742；origin `11.22.0-20261126-r3`）→ 同步进 `data/cache/tank_images/`；BlitzKit 运行期
> 懒下载仅作本机 `web-debug` 缺失兜底。与 BK 同源同画：alpha 轮廓 100% 一致、RGB 差为 BK 二次重编码噪声
> （mean 1.79 / max 17）。`@2x` 不是 1x 放大：高频细节约为 1x 双三次上采样的 1.3–1.5 倍
> （2026-11-26 实测 T-34 / PzIV / Type59 / M48A1 / IS-7），展示层在 320×200 与 HiDPI 下
> 更清晰；代价是 742 张图标 4.0 MB → 11.3 MB（+7.3 MB）。

- `Data/Gfx/UI/BigTankIcons/<国家标签>-<名字>.packed.webp.dvpl`（11.22：2342 个 = 1171 基础
  + 1171 `@2x`，另有 `_skinN` 变体）
- `Data/Gfx/UI/BattleScreenHUD/SmallTankIcons/`（1474 个，128×32，作兜底）

**权威来源 = 客户端逐车声明**：`3d/Tanks/Parameters/<nation>/<stem>.yaml.dvpl` 的
`bigIconPath` / `smallIconPath`（764 份参数文件中 755 份为逐车文件、全含该字段）——
**按整文件名（含国家标签）精确解析**（`ussr-IS_2` 必须命中苏联图标，不能归一化后撞上
同键的 `china-IS2`），11.22 实测 742/742 全部由此命中、且 742/742 有 `@2x`。命名比
"标签-模型名"复杂，需一并接受的形态：

1. 国家标签有一处客户端错拼须一并接受：`britsh`（另有 `british`）；
2. 有些图标名**不带任何国家标签**（如 `Frankentank_event`）；
3. 有些用**内部代号/缩写**，单靠拼名字推不出（`ST_I` → `ussr-R63_ST_IBD`、
   `Pro_Ag_A` → `germany-Leopard_PT_A`、`M2_med` → `usa-M2_MT`）——走 `ICON_ALIAS`
   人工核对别名表（宁可缺失也不猜，且别名表**优先**于启发式匹配）。

备选来源（仅在声明缺失时使用，按序）：`camouflages.yaml` 注册表 → list.xml 短名/全名 →
模型名及去前缀变体 → stem＋显示名词 → 人工别名表；弱来源加**唯一性护栏**（会撞他车的
命中被弃），并加"剥编号须留 ≥2 词"约束。**刻意不启用模糊匹配**：实验里模糊匹配会落到
**别的车**（`PzV_PzIV`→`PzIV`、`GB24_Centurion_Mk3`→`Oth41_Centurion_Mk3_S2`），
宁可留空也不串车。

**展示裁剪**：图标字节保持游戏原始画布（默认 `@2x`：512×256 或 256×256；1x 回退：
256×128 / 128×128；坦克锚定左上、右下留白），`export_tank_icons.py --emit-crops` 输出
逐车内容框（alpha>0，确定性、无统计判定）→ `data/cache/tank_icon_crops.json` → 包内
`tank_images/crops.json`（打包器 fail-closed）；消费方展示层按框缩放定位，**不得写死
256×128**（两种档位/方形画布的尺寸不同，逐车 `canvas_w/canvas_h` 才是权威）。图标重导后
须重跑 `--emit-crops`。

### 2.6 客户端关键路径速查

| 用途 | 路径 |
|---|---|
| 车辆与模块定义（DVPL 压缩，容器为 zip） | `Data/XML/item_defs.zip` |
| 逐车渲染参数（贴图变换/后坐/悬挂/掩体平面） | `Data/3d/Tanks/Parameters/{nation}/{model_name}.yaml.dvpl` |
| 科技树与 tier | `Data/Configs/TechTree/{nation}_tree.yaml.dvpl` |
| 本地化显示名 | `Data/Strings/{lang}.yaml.dvpl` + 运行时本地化覆盖层（§2.2） |
| 坦克图标 | `Data/Gfx/UI/BigTankIcons/`、`.../BattleScreenHUD/SmallTankIcons/` |
| 研发/装备/消耗品/补给定义 | `Data/XML/item_defs/vehicles/common/{devices,consumables,provisions}/list.xml.dvpl` + 逐件 `.xml.dvpl`；`optional_devices.xml.dvpl` / `optional_device_slots.xml.dvpl`（9 槽骨架）/ `consumablesDefault.yaml.dvpl`（按 tier 默认表） |
| 参数面板分组与格式 | `Data/hangarParamsStructureConfig.yaml.dvpl`（分组树）、`Data/hangarParamsConfig.yaml.dvpl`（keyedArchive：units/digits/biggerIsBetter） |
| 物品图标（装备/消耗品/补给） | 映射在 `UI/Styles/Lobby/Inventory/{InventoryBigStyles,InventoryNormalStyles}.yaml.dvpl`（`.equipment_item.<icon>` → `bg-sprite`）与 `UI/Screens3/Lobby/Inventory/OptionalDevices/OptionalDevicesItemImage.style.yaml.dvpl`；图像在 `Gfx/UI/InventoryIcons/{Big,Normal}/<cat>/<file>.txt.dvpl`（图集切片描述）+ `texture0.packed.webp.dvpl`，新版补给/装备在 `Gfx/Shared/tank-supply/**`、`Gfx/Lobby/tank-supply/**`（单图 `.packed.webp`） |
| 模块类型图标 | `Gfx/UI/ModulesTechTree/vehicle{Chassis,Engine,Gun,Hull,Turret}.packed.webp.dvpl`（64×64，客户端模块卡片同款） |
| 逐车模块与研发边 | `Data/XML/item_defs/vehicles/{nation}/list.xml.dvpl` + `<stem>.xml.dvpl`（`<unlocks>` / `optDevicePreset` / `<crew>` / `<invisibility>`）+ `components/{chassis,turrets,guns,engines,radios,fuelTanks}.xml.dvpl`；**读解包目录**，`Data/XML/item_defs.zip` 是过期快照 |
| 客户端版本号 | `Data/version.txt.dvpl`（`update-data` 的版本感知依据） |

逐车 yaml 的 `suspension:` 块（11.22 起兼容 `physicalWheels` 新载体：逐轮行程数组 + 履带折线 + 弯曲/铺放系数）已由 `tools/export_tank_suspension.py` 导出为包内 `suspension/<tank_id>.json`（11.22 线上 732/742 辆，仓库 11.21 基线 728/738 辆；10 辆无悬挂块或禁用按 fail-closed 不产文件）；字节结构、节点绑定契约与未定项见 [tank-suspension-client-re.md](tank-suspension-client-re.md)。

同文件族的 `treadParameters:` 块（地面履带印：印记条带宽/间距 + `texturePath`）与 `Data/3d/Tanks/Common/images/*tread*.dx11.dds.dvpl` 贴图（13 张，256² 软边泥痕条带）已由 `tools/export_tank_tread.py` 导出为包内 `tread/`（11.22 线上 743 json：318 authored + 425 国别主贴图回落；11.21 基线 738 json）+ `tread/textures/*.webp`（13 张 DDS 无损转码）+ `tread/textures.json`（alpha 归一化表）；`.tex` 引用落点规则 = `<stem>.tex` → `<stem>.dx11.dds.dvpl`。定案口径见 [data-inventory.md](data-inventory.md) §1b；前端消费 = WotbTools `scene/treadMarks.js` 几何贴花。

配置器数据（`data/research/` 的非图标部分：装备/物品/技能/参数/文案/涂装/meta + 逐车 `modules/{nation}.json` + `tech_tree/{nation}.json`）由 `scripts/export_asset_pack.py` 导出为包内 `research/**`（29 件）；WotbTools 经 assetProvider 加载，不进入前端 bundle。全局图标集留在 WotbTools `common/research/icons/`。后续游戏新增坦克/物品只需重跑研究导出与打包并发布新资产 release，WotbTools 无需发版。

### 2.7 11.22 tier XI 超测预览 ZIP（非现役源）

XI 级预览车封面来自同版客户端默认外观模型及贴图；仍为黄鸭的 8 张封面在构建时按源客户端、车型、原图与模型配置摘要应用审定图（收到正式客户端图后恢复 WG 原图），详见[覆盖说明](../data/tank_image_overrides/README.md)。

**当前预览源（t11r3，2026-11-12 起）**：`http://cdn.static.wotb.app/win7/WotBlitz_11.4.0.138_t11r3.zip`（20,878,922,119 B ≈ 19.4 GiB；`version.txt.dvpl` = `11.4.0.138_7408695 11.22_supertest_tier11_6 WOTB_Win7`；域名 `cdn.static.wotb.app` 属官方 `server_config_urls.yaml.dvpl` `Location2`）。规范 dataset ID 为 **`11.4.0.138-r5`**（`11.4.0.130`/`11.4.0.138` 为指向同一 release 的退役别名），现行 release 见 [data-inventory.md](data-inventory.md#21-alibaba-asset-origin数据面主力)（747 辆 = 11.21 基线 738 + 9 辆 XI，科技树 312 节点 / 0 pending / 318 边，弹种表 2111，consumables/provisions 67/91）。

| 车辆 | 国别 | list id | tank_id | 科技树 | 实装批次 |
|---|---|---|---|---|---|
| `Ch67_BZ_79` | china | 59 | 15153 | `[11, 3]` | t11b 已有；t11p2/r3 更新 |
| `R230_Object_432U` | ussr | 109 | 27905 | `[11, 8]` | 同上 |
| `R228_KR_1` | ussr | 110 | 28161 | `[11, 5]` | t11p2 实装 |
| `A179_Black_Rock` | usa | 118 | 30241 | 无（收藏车） | t11p2 实装 |
| `A183_XM69_Hacker` | usa | 119 | 30497 | `[11, 6]` | t11p2 实装 |
| `J77_Ho_Ri_4` | japan | 41 | 10593 | `[11, 2]` | t11r3 实装 |
| `F135_AS_XX_40_t` | france | 91 | 23361 | `[11, 4]` | t11r3 实装 |
| `G187_Taschenratte` | germany | 120 | 30737 | `[11, 7]` | t11r3 实装 |
| `G189_Hirschkafer` | germany | 121 | 30993 | `[11, 3]` | t11r3 实装 |

`tank_id = (list id << 8) | 国家低位`（ussr=1 / germany=9 / france=17 / usa=33 / china=49 / japan=81）。

**Range + CRC 提取纪律与防串车教训**：

- **按需 Range + CD 逐成员 CRC 对比**：不对 20 GB 预览包全量下载，先解析 ZIP64 central directory 做逐成员 CRC 对比（`tools/fetch_t11_techtree.py` 与 `tools/fetch_t11_preview_assets.py`），只拉变更成员与预览车最小子树（`version.txt`、Strings、`vehicles/{nation}/{list,<stem>}.xml`、`components/*.xml`、`Parameters/<nation>/<stem>.yaml` 与新增模型）；新车复用的旧车贴图直接复用本机基线客户端字节（`tex_fail=[]`）。t11r3 中 7 辆既有车 XML 变化经逐字 diff 确认仅为 `<unlocks>` 研发边与升级节点图标，无数值变动，研发边由 `tools/update_t11_techtree.py` 外科重算。
- **防串车匹配门禁**：`extract-game` 旧文件名模糊匹配曾把 `M6` 误命中 `A183_XM69_Hacker`、`T-43` 误命中 `R230_Object_432U` 导致装错装甲；匹配器已改为**词缀锚定**（仅前缀/后缀允许包含），完整客户端 738 辆零回归。
- **客户端弹道迁移（`shells.xml` 适配）**：t11p2 起 `piercingPower`/`speed`/`maxDistance` 从 `guns.xml` 的 `<shots>` 迁入 `shells.xml` 弹种条目本身（`<shots>` 变空标签）。`tools/extract_vehicles.py` 改为 `<shots>` 有值优先、为空回落 `shells.xml` 弹种条目（未适配会导致弹种穿深/初速全为 0）；`dump-shell-kinds` 必须随 `tanks.pb` 同批重导。

**预览研究同步与 XI 数据契约**：

- **统一同步入口 `tools/sync_preview_research.py`**：以现役 `data/research` 为基座（未变文件原样复用），依次运行 `export_research_loadout.py --modules-only --merge`（预览车 modules + `upgradeProgression` + `upgrade_top_hp.json` + `upgrade_top_shells.json`）与 `--items-only`（consumables/provisions/consumables_default，含 tier 11 过滤器与 `<isVehicleAbility>` 识别），随后对 XI 升级树/provenance、`hp_top`、tier-11 物品、`vehicleAbilities` 与 meta 计数做 fail-closed 校验并输出 `<out>.sync.json`。禁止只跑 `--modules-only` 就发布；`export_research_loadout.py` 对已含 `preview` 合并的输出目录直接拒绝全量重导（防冲回主数据集，参见 [data-inventory.md](data-inventory.md) §1b）。bridge 中任一 `(nation, stem)` 未命中即报错；Strings 占位键原样保留，不臆造显示名。
- **副武器（`auxiliaryGun`）与弹夹**：带 `isVehicleAbility` 和 `script.params.gun` 的物品在 `research/{consumables,provisions}.json` 导出 `auxiliaryGun`（按同版客户端国别枪械解析）：保留 `reference`、`reloadTime`、源中存在的 `clip`/`burst` `{count, rate}`（间隔 `60/rate`），以及逐弹 `shots`（`type_id`、`penetration`/`penetration_far`、`maxDistance`、`maxSpeed`、装甲伤害、初速与加速度，按 gun shot 优先、同版 shell 回退；t11r3 神官 HEAT 342/342 mm 40 m/s，囊鼠 AP 276/276 mm 1200 m/s）。车辆模块 `turrets[].guns[].stats.clip` 同样保留内联弹夹。
- **强化树（`upgradeProgression`）与顶级投影**：XI 无 1–10 级模块研发，在车库独立 `UpgradeProgression`（96×96 矩阵 + 三选一 `alternativeMechanicGroups` + 全局 `common/tank_upgrade_attributes.xml`）直接消耗经验解锁。导出契约含 `matrix {rows, columns}`、节点 `id/techName/nodeType/xpCost/gridPosition/requiredNodes/attributes`、组 `xpCost/gridPosition/requiredNodes/alternativeNodes` 与 `provenance`（客户端路径 + 解码 XML sha256），fail-closed 校验格位越界、字段冲突、不可解析前置与成环（回归 `tools/test_upgrade_progression.py`）。`upgrade_top_hp.json` 与 `upgrade_top_shells.json`（`{tankId: {slots: [{pen, damage}…]}}`）按“无配件 + 强化树点满”口径写入 `tank_cache`/`tank/{id}.json` 的 `hp_top` 与逐弹 `penetration_top`/`damage_top`（旁路槽数超顶炮弹数 fail-closed）。`params` 另导出 7 类部件 × 6 指标 = 42 个模块耐久键（只追加不改 `mainSections`）；`<extras>` 中仅带 `<isVehicleAbility>` 的标签写入 `vehicleAbilities`。
- **Ho-Ri 4 客户端数据异常**：`J77_Ho_Ri_4` 的 `tier11_dmg_main_gun_01` 在客户端 XML 中写了两次 `ATTRIBUTE_NAME_SHELL_DAMAGE_SLOT_2`（30 / 55）且无 `SLOT_3`（9 辆 XI 全库仅此 1 处），按 `MODIFIER_ADD` 叠加后 APCR 625 > AP 600、HE 未获 +55。处置：**数值照原样导出**，不替客户端纠错，异常写入 `upgradeProgression.provenance.attributeDuplicates` 并由 `sync_preview_research.py` 告警。
- **机制图标归属与拼写差异**：`TankMechanicsOverlay.yaml` 给出 `eGameplayMechanics → *Icon` 权威映射；`tools/export_augment_icons.py` 按 ZIP Range 取 @2x 裁边无损 webp（`icon_external_ammo_module_allow_non_damagimg_hits` 保留客户端 `damagimg` 拼写），并在 `MECHANIC_ICON_ALIASES` 显式登记两处客户端拼写差异：`auxilliaryWeapons` → `auxiliary-weapons`、`externalAmmoModule` → `external-ammunition-supply`（表外未命中 fail-closed）。
- **硬链接防写穿教训**：对 `cp -al` 克隆的 release 目录原地写文件会写穿共享 inode 污染上一 release；`asset_release.py` 的 `write_json` 已改为临时文件 + `os.replace` 原子替换并配硬链接回归测试。
- **发布后回读必须绕开 CDN 缓存**：assets origin 对静态文件返回 `Cache-Control: public, max-age=300`，发布后按原 URL 回读可能拿到上一版的 manifest/文件（2026-12-09 `equalizer1` 首轮 `_1` 因此把旧 `tank/23681.json` 的 8110 B 写进新 manifest，而 release 树是 7978 B，stamp fail-closed）。回读/取快照必须带 `?cb=<nonce>` 与 `Cache-Control: no-cache`；仍出现新旧混合时用 `curl --resolve assets.wotbtools.com:443:47.101.141.111` 直连 origin。stamp 前用 `version.json.manifest_sha256` 对照 release 树实际 `manifest.json` SHA-256。

**口径注意**：超测为独立预览通道，不并入正式版 `data/tanks.pb`；早期占位图标 128²/256² 同字节，`crops.json` 按实际画布记录；**BZ-79 第二弹种** XML 名/icon 为 HEAT（`_152mm_HEAT_Po_152ZPL`、`he_premium`）但 `<kind>` 写 `HIGH_EXPLOSIVE`（现提取链按 `<kind>` 得 `type_id=3`），接入穿透判定前须确认，不可静默猜测；`hp` = 车体 + 炮塔，`configs[].hull_hp` = 车体。

### 2.8 炮声资产 ← 客户端 WwiseSound（3D 回放音效，2026-11-14）

**来源**（与 §2.6 同一 Data 根，Steam 客户端实测）：

| 文件 | 内容 | 用法 |
|---|---|---|
| `WwiseSound/SoundbanksInfo.json.dvpl` | Wwise 事件 → 媒体清单（事件名/衰减/时长/`ReferencedStreamedFiles`/`IncludedMemoryFiles`；媒体 `Id` 与 `Path` 文件名尾部 `_XXXXXXXX` 十六进制同域） | 事件闭集与媒体对账的权威表 |
| `WwiseSound/weapon.pck.dvpl` | AKPK 容器：103 个流式媒体（含小/中口径与 auto 炮声） | `.wem` 本体 |
| `WwiseSound/weapon_basic.pck.dvpl` | AKPK 容器：78 个流式媒体（主炮/大炮/巨炮层） | 同上；**两 pck 缺一即 3p 媒体不全** |
| `WwiseSound/weapon.bnk.dvpl` | 内嵌 105 个记忆体媒体 | 本管线不消费（3p 事件全部走流式） |

**AKPK（`.pck`）布局**（`eXpl0it3r/bnkextr` 的 `pck.bt` 契约；Python 侧
`export_gun_sounds.parse_akpk_streams` 与之一致）：

```
AKPK | headerLength u32 | version u32 | languagesLength u32 | banksLength u32 | streamsLength u32
[externalsLength u32 当 headerLength != 16+前三者和]
LANGUAGES{ count, {nameOffset,id}[], UTF16 names }
FILE_TABLE banks{ count, entry[]{id,blockSize,length,startBlock,languageId} }
FILE_TABLE streams{ 同上 }   ← .wem 索引在这里
绝对文件偏移 = startBlock * blockSize
```

**媒体编码**：`.wem` = RIFF/WAVE 容器 + **Wwise Vorbis**（`fmt` tag `0xFFFF`，
44.1 kHz；实测 monaural）。转换链：`vgmstream-cli <wem> -o <wav>` →
`soundfile`（libsndfile）编码 **OGG Vorbis**。

**事件闭集**（3D 回放只消费 3p；1p 车内视角不导出）：

```
play_wpn_{small|mid|main|large|huge|huge_extra|auto}_3p
```

- 全部 `MaxAttenuation = 500 m`（超过即不发声）；
- 每个事件按**距离分层** Close / Mid / Far，每层 3–5 个随机变体 →
  7 类 × 3 层 = **75 个流式媒体**（实测全覆盖；两 pck 合计 181 个流式媒体）；
- 客户端在 Wwise HIRC 内按距离切层的**阈值未取证**——当前消费方固定 close 层 +
  WebAudio 距离增益（产品近似，见 WotbTools `scene/playback/gunfireAudio.ts` 头注释）。

**炮 → 音效等级映射**（客户端文件级声明，不做统计推断）：

- 车辆 XML 炮元素 `<effects>wpn_shot_*</effects>`（内联优先、共享
  `components/guns.xml` 回退，与 `extract_vehicles` 同一 `DefResolver` 合并规则）；
- `_mb` 后缀 = 同等级变体标记，消费方并入同一等级事件；
- 全量实测（2026-11-14，738 车）：**736 车 / 1553 炮**有映射，
  覆盖 1557 个「local id + effects 双全」炮槽位中的 1553；
- 未映射（fail-closed 报告、不入表）：`wpn_Oth50_STT`（彩蛋车）、
  `shot_watergun_auto` / `shot_watergun_main`（水枪）、`shot_atgm`（导弹）各 1。

**输出**（`release/asset_pack/sound/wpn/`，随资产包发布，`release/` 整体 gitignored）：

| 文件 | 内容 |
|---|---|
| `{class}_{close|mid|far}_{nn}.ogg` | 75 个 OGG（实测合计 ≈3.8 MB），`nn` = 客户端变体序号 |
| `index.json` | `{class: {layer: [file, ...]}}`——消费方按表取文件，不猜命名 |
| `gun_class.json` | `{tank_id: {gun_local: "<effects tag>"}}`（736 车） |

**工具与依赖**：

- `tools/export_gun_sounds.py`（pck → wem → wav → ogg + `index.json`）——
  需要外部 `vgmstream-cli`（`--vgmstream` 或环境变量 `VGMSTREAM_CLI`；仓库不内置），
  以及 Python `soundfile`；
- `tools/export_gun_class.py`（车辆 XML → `gun_class.json`，无外部依赖）；
- 两者默认 Data 根同 `extract_vehicles.GAME_DIR_CANDIDATES`。

**边界**：

- 音频是 Wargaming 资产；公开发布口径已由产品侧裁定为发布（2026-11-19 随三现役 release 原地补发进 manifest，77 件对象硬链接共享，digest 见 release-log.jsonl `gun-sound-assets` 条目）。
- 两 pck 的其余流式媒体（UI/语音/坦克引擎等，181 − 75 = 106 个）不在事件闭集内，不导出。
- `play_wpn_damaged_1p` / `play_wpn_shell_last` / `play_wpn_shell_penult`
  无流式媒体（或仅 1p），不属 3p 闭环。

### 2.9 UI 单图元素 ← 客户端 Gfx（国家旗帜 / 勋章 / 技能图标，2026-11-25）

**模块与乘员状态**：`tools/export_ui_elements.py --group battle-damage` 使用客户端
`Gfx/UI/DamagedModules/` 下的 `DamagedModulesDamageTankIcon@2x` 与
`DamagedModulesDamageCrew@2x` 图集。保留黄色受损帧、红色损坏帧的原像素和透明画布偏移，
输出到 `ui/battle-damage/{部件}-damaged.webp` 与 `{部件}-destroyed.webp`。
两侧履带共用一组图标，各乘员角色保留原图形。

**其他资源形态**：下列资源是 `*.packed.webp.dvpl`，DVPL 壳内就是 RIFF/WEBP 裸字节
（VP8X，含 alpha）——**剥壳即得、无需重编码**，与 §2.5 坦克封面同一口径
（DVPL 校验契约见 §5.3）。`@2x` 是客户端独立资源，按原名保留。**枚举与读取经 DLC
覆盖层**（`%LOCALAPPDATA%/wotblitz/packs` 优先，见 §5.4）：本机 11.21.0_1 实测 2 个
`Gfx/Lobby/icons/icon_halloween_l[*].packed.webp.dvpl` 覆盖项（字节与 `Data/` 相同），
`_export_status.json` 逐条记 `overlay: true`。

| 资源组 | 客户端目录 | 文件 | 独立资源 | 内容 |
|---|---|---|---|---|
| `flags` | `Gfx/Lobby/flags` | 284 | 142（142 对 `@2x`） | 国家/子国家/金币旗帜，9 种角色前缀 |
| `medals` | `Gfx/Lobby/medals` | 360 | 180（180 对） | 勋章 / 奖励图 |
| `crew-skills` | `Gfx/UI/CrewSkillIcons` | 40 | 20（20 对） | 乘员技能图标 |
| `ribbons` | `Gfx/UI/RibbonsLobby` | 4 | 2（2 对） | 战斗结果缎带 |
| `tournament` | `Gfx/UI/Tournament` | 106 | 53（53 对） | 锦标赛元素（含 `markOfMastery1–3`） |
| `lobby-icons` | `Gfx/Lobby/icons`（递归） | 867 | 437 基础 + 430 `@2x` | 大厅通用图标（货币/设置/强化树/机制等） |
| `battle-damage` | `Gfx/UI/DamagedModules`（图集切片） | 24 | 24 | 模块/乘员黄红状态图标（12 部件 × 受损/损坏两帧；左右履带共用 `tracks`） |

**旗帜角色**（`flag_<角色>_<sprite>`；sprite 全集 = 9 国 `usa/germany/ussr/uk/japan/china/
france/european/other` + 7 子国家 `finland/poland/sweden/italy/australia/canada/czech`
+ `gold`）。尺寸逐角色固定，`@2x` 恰为 2 倍：

| 角色 | 资源数 | 基础尺寸 | 客户端消费点（`Data/UI` 实测引用） |
|---|---|---|---|
| `carousel` | 17 | 256×128 | 车辆卡片 / 商店 / 宝箱（`ChestVehicleItem`、`OfferVehicleItem`、`OfferedTankCell` 等 7 份） |
| `event` | 15 | 256×512 | 剧情步骤（`Story/Components/Steps/Line.yaml`） |
| `filter` | 9 | 128×64 | 车库国家筛选（`NationFilterButton.yaml`） |
| `notification` | 16 | 128×128 | 新闻通知（`NewsNotificationCell.style.yaml`） |
| `profile-stat` | 9 | 32×32 | 个人战绩（`Profile/Common/VehicleNation.yaml`） |
| `tank-node` | 17 | 256×64 | 奖励 / 车辆卡片节点（`RewardBig`、`Vehicle` 等 11 份） |
| `tank-node_I` | 17 | 256×128 | 科技树/奖励长节点（`RewardBigContent`、`flagPath` 分支） |
| `tank-tree` | 9 | 64×64 | 侧栏科技树 / 教学（`SidebarTanksTreeMenu.yaml`、`NationItem.yaml`） |
| `text` | 17 | 32×16 | 小旗（`TankInfo/NationFlag.yaml` → `flag_text_<sprite>`） |
| `tutor-tank` | 16 | 512×256（`@2x` 1024×512） | 训练 / 商店背景（`SimpleContent`、`Repeatable` 等 6 份） |

国家选择按钮的 `bg-frame` 0–7 顺序见
`UI/Screens3/Lobby/Common/FlagButton.style.yaml.dvpl`（usa/germany/ussr/uk/japan/china/
france/other）；`NationFlag.yaml` 的 `nationSprite`/`subnationSprite` 是 sprite 名的
权威映射。**不做名称猜测**：输出名 = 客户端资源名，语义由这些 yaml 的显式绑定决定。

**输出与现行覆盖**：`--out` 默认 `data/cache/ui`（`<out>/<group>/<客户端相对路径去掉 .packed.webp.dvpl>.webp` + `_export_status.json`）。`scripts/export_asset_pack.py` 将 `data/cache/ui/**` 打包为包内 `ui/**`（按 7 组白名单收 `*.webp`；缺目录或空组 fail-closed）。

- **规模**：11.21.0 / 11.21.0_1 含 7 组 **1,685 件**（6 组 1,661 + `battle-damage` 24）；11.22.0 含 **1,689 件**（新增 `lobby-icons/icon_garagegear_m[@2x]`、`icon_mark_garagegear_read[@2x]` 4 件，其余 1,661 件逐字节不变）；超测 `11.4.0.138-r5` 仅随包 WotbTools 坦克目录消费的 **34 条**（27 国旗 + 7 类别/车种图标，预览 ZIP 实测 34/34 逐字节一致，零新增对象）。各 dataset 当前正式 release 见 [data-inventory.md](data-inventory.md#21-alibaba-asset-origin数据面主力)。
- **消费契约**：路径为 `/ui/<group>/<客户端资源名>.webp`。WotbTools 坦克目录（`wotbVersion` 5.7.2 起）全部远端取用并移除随包副本（`common/research/icons/**` 170 张为另行裁切重编码派生物，与 `ui/**` 0 字节重复）；`VehicleDamageBadges.vue` 按 `ui/battle-damage/<部件>-<damaged|destroyed>.webp` 取图（`LEFT_TRACK`/`RIGHT_TRACK` 均映射 `tracks`），缺文件按设计降级文字。
- **全量重打警告**：对已 stamp 数据集补充单个 UI 组必须走硬链接增量，禁止全量重跑 `export_asset_pack.py`（否则会卷入本地领先缓存的 map `grass`/`terrain`/`cover`/`tank_images` 漂移，且新建目录不会自动继承包外 `sound/wpn`）。

**工具**：`tools/export_ui_elements.py`（`--group` 可重复 / `--all` / `--list`；DLC 覆盖层优先；回归 `tools/test_export_ui_elements.py`）。除已纳入第 7 组 `battle-damage` 的 `Gfx/UI/DamagedModules` 图集切片外，其余图集资源（如 `InventoryIcons/`）不在本工具范围，按 §2.6 图集链切片。

### 2.10 车辆机制（TankMechanics）← 客户端 Parameters + Strings/覆盖层（2026-11-26）

**逐车机制清单（权威）**：`Data/3d/Tanks/Parameters/<nation>/<stem>.yaml.dvpl` 的
`mechanics:` 流式列表（客户端 hangar `VehicleParamsPanel` 消费的
`vector<eGameplayMechanics>`）。现役 11.22 客户端 771 份 Parameters 中，17 个未进桥表的
stem（14 个教学 bot + `Cz30_TBT`、`GB144_Cutter`、`Oth99_Relic`）带 19 条声明被跳过；
导出到资产包的是 **187 辆 / 15 种 / 206 条机制声明**：`LTCamo` 120、
`AlteredSpotDuration` 13、`InternalTrack` 13、`ReserveAmmo` 13、
`ShotDispersionStabilizator` 12、`ImprovedDetection` 9、`MovableArmor` 6、`TrayShell` 6、
`WithoutCrew` 3、`DesertPower` 2、`ATGM` 2、`DraculaTrack` 2、`NotDamageModuls` 2、
`DoubleShot` 2、`TripleShot` 1（客户端原始 YAML 口径为 225 条，差额即上述未桥接 stem）。
条目除 `name` 外可带 `localizationValues`（客户端已算好的 `%(ParamNameN)` 文案参数；当前
只有 TrayShell 使用）与业务字段（如 DesertPower 的 `provision`）。

**TrayShell（突击弹）× 6**：`Pl120_Wz61_Ussar`（23169 Husarz）、`Pl27_SDP_Wz_66T`
（19841 SDP wz 66 Grom）、`Pl28_SDP_Wz_60`（19329 SDP 60 Gonkiewicza）、
`Pl29_NC_Wz_70T`（19585 NC 70 Błyskawica）、`Pl30_SDP_Wz58T`（19073 SDP 58 Kilana）、
`R121_KV4_KTT`（28417 KV-4 KTTS）。车辆 XML 的 `<guns>/<extras><trayShell>` 给出
`kinds=ARMOR_PIERCING_CR` 与 4 段 `{distance,factor}`：`50/1.4、120/1.2、200/1.0、
720/0.8`（同车所有炮副本一致）。`sector.distance` = 该段**上界**（文案 “50 m or
less”）；最后一段的 720 是最大射程，倍率从上一段边界（200 m）起算；只对 kind 命中的
APCR（标准/金币）生效。导出器把 4 段结构折算成 `ParamName1..10`，与 Parameters 的
`localizationValues` **逐字比对**，不一致即 fail-closed。

**机制文案**：`Data/Strings/{en,zh-Hans,ru}.yaml.dvpl` 的 `TankMechanics/<Name>` /
`...Description`（15 组标题 + 13 组说明），缺 `MovableArmorDescription` 与
`TrayShellDescription`，由**运行时本地化覆盖层**补齐——客户端从
`https://stufficons.wgcdn.co/localizations/<lang>.yaml` 下载到
`%LOCALAPPDATA%/wotblitz/DAVAProject/cache/localizations/`。导出时剥除
`%(highlight_start/end)`、`%%` 还原为 `%`，`%(ParamNameN)` 保留给前端替换。
`AlteredSpotDuration` 的文案键是 `ReducedSpotDuration`（客户端 UI
`TankMechanicsButton.yaml` 的 `mechanicsTitle` 映射；其余同名；未知枚举 fail-closed）。

**产物与消费**：

- `python tools/export_tank_mechanics.py`（`--fetch-localizations` 可下载三语覆盖层）→
  `data/tank_mechanics.json`：`mechanics`（15 种 × 三语标题/说明 + 文案键 + 来源
  sha256）+ `tanks`（187 辆，按 tank_id）。
- 打包器复制为包内 `data/tankMechanics.json`（缺文件 fail-closed）。
- Rust `tank_configs.rs` 读同一文件，把**车级** `mechanics` 原样注入
  `tank/{id}.json` 顶层（无机制省略；不复制进 config）；WotbTools 坦克百科详情头卡的
  机制标签（点击弹窗）按当前语言渲染，装甲查看器用 TrayShell 的 `sectors` 按交战距离算伤害。
- **origin（2026-11-27）**：dataset `11.22.0` → release `11.22.0-20261126-mechanics1`
  （基于 r3；7843 件，delta 188 = 187 辆 tank + `data/tankMechanics.json`；digest
  `sha256:7edf65be…`）。`asset_release verify --pack --full`、`dataset.sh link`、公网
  188/188 文件 sha256 与 WotbTools `deploy/assets/verify.sh` 均 PASS。
- `tools/test_export_tank_mechanics.py` 锚定 15 种机制、6 辆 TrayShell 的分段/参数与
  三语文案；Rust 单测 `tank_mechanics_follow_client_parameters` 锚定 28417 / 28689 /
  无机制车。

**边界**：机制文案是客户端 UI 文案，随客户端版本变化；新增机制/改文案必须重跑导出并
显式补 `MECHANIC_TEXT_NAME`（未知枚举 fail-closed）。TrayShell 段数固定 4（文案模板
10 个参数）；出现别的段数必须同步扩展文案模板与前端渲染，不得截断。

### 2.11 Tier Equalizer（并驾齐驱）五系数 ← 客户端 CSV + 逐场 protobuf（2026-12-08）

**静态五系数（权威，逐车）**：`Data/XML/item_defs/vehicles/common/tier_equializer.csv.dvpl`
——客户端把 equalizer 拼成 **`equializer`**（正常拼写搜不到该文件）。11.22.0.1379 的 loose
文件是 DVPL type 2（LZ4），剥壳后 27,637 字节；分号 CSV，表头固定
`name;maxHealthFactor;piercingPowerFactor;moduleHealthFactor;damageFactor;armorFactor`，
键为 `nation:vehicle_stem`（如 `uk:GB07_Matilda`），共 **647 行**，数值为每行 5 个有限正浮点。
五列语义：`maxHealthFactor` = 血量、`piercingPowerFactor` = 穿深、`moduleHealthFactor` =
模块耐久、`damageFactor` = 伤害、`armorFactor` = 装甲。**跨版本值会变**（11.21.0.1235 副本 644 行；
Matilda 11.22 = `4.1;2.83;1.6;2.56;3.1`，11.21 = `4.1;2.83;1.6;2.56;3.64`，Lorraine 120 Alby 装甲 1.18 → 1.15），因此只认 loose 文件；
`item_defs.zip` 内只有旧副本时才回退并在 `meta.staleCopy` 标注（旧值可能过期）。

**联表与产物**：`python tools/export_equalizer.py`（默认本机客户端 + `data/equalizer.json`，
`--check` 只校验）按 `data/tank_id_bridge.json` + `tanks.pb` 的 `nation`/`model_name`
把 `nation:stem` 映射到 tank_id，输出：

```json
{"meta": {"source": "...", "sha256": "...", "clientVersion": "11.22.0.1379_7407169",
          "rows": 647, "matched": 647, "unmatched": [], "notInRoster": [...], "staleCopy": false},
 "tanks": {"849": {"health": 4.1, "penetration": 2.83, "module_health": 1.6,
                    "damage": 2.56, "armor": 3.1}}}
```

对不上的行进 `unmatched`（不猜）；CSV 有、`tanks.pb` 名册没有的 tank_id 进 `notInRoster`
（11.22 实测 4 个：23681 / 25201 / 26193 / 31009）。坏行/缺列/非有限值 fail-closed 并报行号。
`TankResolver` 在生成 `tank_cache.json` 与 `tank/{id}.json` 时把该字段写成 `equalizer`
（只有 CSV 有该车行才输出。**十级车没有行但参与模式，系数按 1（无加成）**；其他等级缺行走消费方 fail-closed，不推断系数）。

**按数据版本导出（2026-12-08）**：同一张 CSV 在不同客户端版本值不同，不能把当前客户端的
`data/equalizer.json` 复制给所有 dataset。`python tools/export_version_equalizers.py --out data/equalizer`
按内置/`--map` 的 dataset → 客户端 `Data` 根映射逐版本导出
`data/equalizer/<dataset>.json` + `index.json`；本地主线实测：

| dataset | 客户端 `version.txt` | CSV sha256 | 行数 | Matilda armor |
| --- | --- | --- | ---: | ---: |
| `11.21.0` / `11.21.0_1` | `11.21.0.1235_7376187` | `0e04f33c…` | 644 | 3.64 |
| `11.22.0` / `11.22.0_1` / `11.22.0_2` | `11.22.0.1379_7407169` | `c3a257e3…` | 647 | 3.1 |

预览服 dataset（`11.4.*`）没有对应的 Equalizer 表，保持不可用，不借用主线系数。
asset pack 以 `<pack>/data/equalizer.json` 为该版本权威 sidecar，`scripts/export_asset_pack.py`
在打包时用 `--equalizer`（缺省 `<data>/equalizer.json`）重写 `tank/{id}.json` 与
`data/tank_cache.json` 的内嵌字段；没有 sidecar 时清除内嵌值（fail-closed）。
指定 `--dataset-id` 时若 sidecar 的 `meta.datasetId` 不一致，打包器直接拒绝（防止跨版本串系数）。
已有包的本地修复用 `python tools/apply_equalizer_to_pack.py --pack <pack> --equalizer
data/equalizer/<dataset>.json`（原子替换，避免截断硬链接共享 inode；已 stamp 包需显式
`**线上发布（2026-12-09）**：五个数据版本已按上述 sidecar 发布新的不可变 release：
`11.22.0-20261209-equalizer1`（742 辆 / 18,459 文件 / 647 行）、
`11.22.0_1-20261209-equalizer1`（18,467 / 647）、`11.22.0_2-20261209-equalizer1`（18,466 / 647）、
`11.21.0-20261209-equalizer1`（738 辆 / 8,572 / 644）、`11.21.0_1-20261209-equalizer1`（739 辆 / 18,397 / 644）。
`data/equalizer.json`、`tank/{id}.json` 与 `data/tank_cache.json` 内嵌字段同时上线；host
`asset_release.py verify --pack --full` 与 `dataset.sh link` 全部 PASS，
`/v/<dataset>/data/equalizer.json` 回读 sha256 与 `data/equalizer/<dataset>.json` 一致。
`11.4.0.138-r5` 没有 Equalizer CSV，保持不可用（版本比较显示 incomparable），不借用主线系数。

**版本比较**：`tools/version_diff.py` 读取两侧 `<pack>/data/equalizer.json`（旧包回退
`tank_cache` 内嵌字段），逐车输出 `summary.equalizer[]`（五系数 old/new）、
`summary.equalizerMeta` 与逐车详情 `equalizer.<factor>` 行；任一侧没有该版本系数表时
`comparable=false`，不把缺失误报为整表新增。`11.21.0_1 → 11.22.0` 实测只有 2 辆车变化：
Matilda 装甲 3.64 → 3.1、Lorraine 120 Alby 1.18 → 1.15。

**逐场 protobuf（战斗实际值）**：客户端 `UpdateArenaGenerated` 的两个 arena 子类型——
`GAME_MODE_DATA`（subtype 18，UpdateArena 字段 17，内部 f5 字符串）给出模式名
（`pure_equalizer` / `regular` / `rating` / `training` / `Lunar` 等实测值）；
`TIER_EQUALIZER_DATA`（subtype 26，UpdateArena 字段 24）是
`TierEqualizerData { vehicles_data = 1 map<uint32, TierEqualizerVehicleData> }`，
`TierEqualizerVehicleData { armor_factor = 1 float, piercing_power_factor = 2 float }`
（wire type 5，fixed32）。playback 切面 **additive** 输出 `game_mode?: string` 与
`tier_equalizer?: [{vehicle_id, armor_factor, piercing_power_factor}]`（空时省略；条目按
vehicle_id 排序、只收正有限值；`vehicle_id` 是战斗局部车辆编号，不是实体 eid）。
消费方优先逐场值，缺该车条目时回落到静态 CSV 系数；十级车两者都缺 = 参与模式但
**无加成（系数 1）**；其他车两者都缺则不缩放并如实提示，不得用 1 或平均值冒充。本机暂无 Equalizer 回放，逐场路径只有按客户端 descriptor 构造的
结构测试与现有回放的 `game_mode` 实测（`training` / `rating` / `Lunar`，`tier_equalizer` 缺省）。

**消费**：WotbTools 坦克百科/装甲查看器的「并驾齐驱」独立小卡片开关（URL `equalize=1`）用静态五系数
缩放血量、穿深、伤害与装甲（模块伤害随 `damageFactor`）；十级车没有 CSV 行时开关仍可用，
按 1 显示并提示无加成；回放装甲高亮与射击复现按 `game_mode` 的
`equalizer` token 自动开启，射手穿深乘 `piercingPowerFactor`、伤害乘 `damageFactor`、目标装甲乘
`armorFactor`，与校准弹（1.06/1.07）和强化装甲（1.04）叠乘。版本比较页新增独立
「并驾齐驱系数」区，按坦克展示五系数 before → after。`tools/test_export_equalizer.py` 锚定 647 行、
Matilda 3.1 / Lorraine 1.15、坏行 fail-closed；`tools/test_apply_equalizer_to_pack.py` 覆盖 sidecar
覆盖与硬链接安全；`tools/test_version_diff.py` 覆盖逐车系数 diff 与缺表 fail-closed。

**边界**：CSV 是客户端模式参数表，不是回放证据；逐场 `TIER_EQUALIZER_DATA` 才是该场的
真实系数。不得从一场样本反推其它车/其它场，也不得把静态表当作逐场广播的替代品。

---

## 三、`tank_id` ↔ 游戏模型名的桥（可由客户端重建）

`tank_id` 是 WG 图鉴分配的编号（T-34 = 1、M4A3E2 = 10017），回放 `battle_results` /
`ARENA_INFO` 里用的就是它；提取时要定位 `vehicles/{nation}/{model_name}.xml.dvpl`，
必须把 `tank_id` 换成 `model_name`。

**桥的现状**：`data/tank_id_bridge.json`（738 条）由 `tanks.pb` 导出（`--emit-bridge`）；
**并可纯客户端重建**——`Data/XML/item_defs/vehicles/<nation>/list.xml` 每个车辆条目的
`<id>` 是国家内局部 id，全局 id = `(局部 id << 8) | 国家基数`（与 guns/shells 同一编码，
国家基数见 `tools/extract_vehicles.py::NATION_LOW`）。全量实测与 pb 导出的桥表
stem/nation 逐条一致，另多出 **20 辆** BK 没有的车（教程 bot、超测/开发车）。
工具入口：`python tools/extract_vehicles.py --emit-bridge --from-client`。`slug`（BK 专有）
无消费者，可留空——文件定位一律用 `stem`（游戏模型名）。

补充事实（全量扫描定界）：客户端**静态文件不含现成的 tank_id 表**——Data 下 31,516 个
文本容器按"已知 tank_id 字面量 ↔ 模型名共现"搜索 0 命中；`tank_id` 由 WG 服务器在车库
协议中下发（`wotblitz.exe` 协议字段名表 + 运行期缓存 `base_stuff_Asia.dat` 双向佐证），
客户端在运行期才知道。`tanks.pb` 每条坦克的主消息内 **field 1 = tank_id、field 32 =
游戏模型名**并列（field 2 = `dev_name` 是 slug，**不能用于文件定位**）。

---

## 四、间隙甲（spaced）判定规则（权威）

实测确认，与 BlitzKit 在板集一致处 **100% 吻合**（hull 729/729、turret 542/542、
gun 600/600）。规则共三条：

1. `plates[N]` = `<armor_N>` 的数值，**省略 0 厚板**——对齐 BlitzKit 的 pb 序列化器省零值语义
2. `spaced` = { N | `<armor_N>` 元素内含 `<vehicleDamageFactor>` 子节点 }，**零厚板保留**
3. `primary` = `<primaryArmor>` 的板列表，按位置映射到 front / sides / rear

**第 2 条的零厚板细节容易踩**：`plates` 是 map，零值被 pb 序列化器省略；`spaced` 是 id
列表，没有零值可省，所以同一块零厚板会"不在 plates 里、却在 spaced 里"。典型样例是
BT-2（1025）：`<armor_8>0<vehicleDamageFactor>0.0</vehicleDamageFactor>`，BlitzKit 的
`plates` 无 8、`spaced` 有 8。若在比对时把零厚板从 spaced 一并排除，会得出"BlitzKit
规则更宽"的错误结论。

---

## 五、运维：提取链与资产面发布

### 5.1 提取链的增量陷阱

- `extract-game` / `update-data` **默认只补缺失文件**（`out_path.exists() && !force` 即跳过），
  已存在的失效文件永远不会自愈——因外部约定变更导致的失效必须靠 `extract-game --force` 全量重跑
- `data_version.json` 只记一个 `game_data_updated_at`，从外部看像全量刷新过，实为混合版本
- 判定数据是否陈旧的**可靠指纹**：文件最后被哪个提交写过（`git log --name-only -- data/game_data/`），
  或批量统计 `gun.spaced` 非空率。注意 `hull_position` 为零值属合法，**不能当陈旧标志**
- `data/shell_kinds.json`（弹种反解表，`dump-shell-kinds --out` 产物）是 **tanks.pb 的直接
  派生**：每次 pb 刷新后必须同批重导，否则打包器物化的 `data/shellKinds.json` 与包内 pb 脱版。
  打包器对它 fail-closed（缺源即拒绝打包），但**同版性只能靠刷新链顺序保证**——先 `update-data`
  再 `dump-shell-kinds`，同一回合完成

### 5.1b 全量版本差异与 pack 复用（2026-11-06 起）

数据版本更新不再只靠人工判断“改了什么”，而是先做**全量源清单对比**：

1. `python tools/plan_data_version.py --base <上一个默认客户端 Data/ZIP> \
   --new <新客户端 Data/ZIP> --base-version <v1> --new-version <v2> \
   --out change_plan.json --base-pack-manifest <base>/manifest.json \
   --new-pack-manifest <new>/manifest.json --strict`
   - 目录按 sha256、ZIP 按 central-directory CRC32+size 做全量比较；
   - 按路径语义分类到 `vehicle-roster` / `vehicle-components` / `vehicle-xml` /
     `vehicle-params` / `vehicle-model` / `shared-xml` / `techtree` / `strings` /
     `tank-icons` / `maps` / `map-registry` / `ui` / `unmapped`；
   - plan v2 追加 `tanks`（bridge 解析的 tank_id/kinds/files）、`maps`
     （`map_index.json` 解析的 space → keys/map_ids）、`wholeTable`、`pins`
     （bridge/pb/map_index 的 sha256）；未解析 tank/map 在 `--strict` 下失败；
   - 输出逐平面 added/changed/removed、车辆 stem、`unmappedChanged`，以及
     `missingOutput` / `orphanOutput`（配合新旧 pack manifest）；
   - `orphanOutput` 豁免发布元数据/索引与 pack 内派生件（`data/models.pb`、
     `data/tank_names.json`、`data/shellKinds.json`、`data/gunMaskSlices.json`、
     `data/data_version.json`），避免真实车型变更被派生输出误报为“无源”；
   - `--strict` 对未识别变化、未解析 tank/map 或缺产物 fail-closed，不再静默跳过。
2. `python tools/apply_data_version.py --base-pack <base> --out-pack <new> \
   --game-data <new Data> --bridge ... --plan change_plan.json [--dry-run] [--only ...]`
   - 先以硬链接克隆 base pack（`research/**` 复制，避免写穿共享 inode）；
   - `research`：调用 `sync_preview_research.py` 做 modules/items/params/devices/
     camouflage/skills/strings 全平面增量，内容相同保留原文件；
   - `vehicle-assets`：按 plan.tanks 逐个调用原 `export_tank_glb.py --tank` /
     `export_tank_suspension.py --tank` / `export_tank_tread.py --tank` /
     `export_tank_icons.py --tank`；图标默认取 `@2x`（2026-11-26 起）并重新
     `--emit-crops`，只覆盖哈希变化的文件，被移除车同步删除；审定封面目录
     （`data/tank_image_overrides`）的字节比对仍用 `--use-1x`（目录以 1x 原图为基准）；
   - `core`（整表重建、只覆盖变化字节）：从 base pack 反向物化 `work/data/`（核心
     pb/cache、game_data、cache/models 等），在 `work/` 下按原顺序运行
     `wotb-agent update-data --force` → `dump-tank-data` → `dump-shell-kinds`；
     `tanks.pb`/`models.pb`/`tank_cache` 整表重写，`game_data/{id}.json`、
     `tank/{id}.json` 全量重算后逐文件 sha256 比较，只覆盖变化项。默认向内部
     `update-data` 传入 `--offline` 复用 base pb（或 `--pb-dir` 预置的新 pb）；显式
     `--core-online` 才允许在线更新 pb；默认离线且未传 `--pb-dir` 时，roster/components
     变化或增删车辆直接 fail-closed，需先准备新 pb；
   - `maps`：按变化 space 重导 GLB/ground/光照/IBL（`export_map_glb.py --map` 等），
     逐文件覆盖；`composite_overhead.py --map` 重合成；随后**整表**重跑
     `materialize_destructible_variants.py` 与 `export_2d_basemaps.py`（用户选定），
     重建 `index.json`/`map2d`/`cover` 索引；
   - `unmapped`/未解析 tank/map/`maps.yaml` 注册表变化直接拒绝 apply；
   - `--dry-run` 只打印各 handler 命令；`--only` 可单独排障；`--keep-work` 保留
     `.work/` staging；`--gun-mask-slices` 在 pb 变化时提供同批 sidecar；
     `--render-dir` 指定俯视渲染缓存；
   - `--refresh-manifest` 后输出 `<out>.apply.json`（逐 handler reused/updated/deleted）。

核心整表格式（`tanks.pb`/`models.pb`/`tank_cache`/`shellKinds`/`gunMaskSlices`）仍按原
编码器整表重写，因为无法安全按车打补丁；但最终 pack 只覆盖哈希变化的字节，未变文件
保持 base 硬链接。逐车 GLB/悬挂/履带/图标和地图 GLB/ground 只重导变化项；地图 2D/变体
按选定口径整表重跑。`data_version.json` 追加 `base_game_version` / `new_game_version` /
`source_plan_sha256` / `changed_planes` / `coverage` / `scope`（tanks/maps/wholeTable）/
`inputs`（pins），便于回读审计。

### 5.2 资产 origin（Alibaba）

生产入口为 `https://assets.wotbtools.com`。当前正式版本及覆盖情况见[数据清单](data-inventory.md#21-alibaba-asset-origin数据面主力)。从冻结客户端导出、构建候选包、校验和上线的命令统一维护在[客户端数据导出与发布](asset-publishing.md)。

TX1 的 `https://wotbtools.com/cloud` 用同一快照索引从阿里读取 `.json` 和 `.pb`，从清华云盘分发模型、地图场景等其余文件。清华云盘保存该快照的完整版本副本。默认生产域仍提供完整发布包。 [云盘分流发布流程](asset-publishing.md#4-清华云盘独立资产入口)

- `releases/<release-id>` 不可变。公开路由 `/v/<dataset-id>/` 由 `datasets/<id>` 指向 release，根路由由 `current` 指向默认 dataset。`versions.json` 是选择器的目录。
- dataset ID 使用小写字母、数字、点、连字符及下划线。下划线表示 SmartDLC 客户端槽位。`version.json` 记录 dataset/release 身份、文件 manifest SHA-256 和内容摘要。摘要只纳入规范化的内容路径、哈希与数据版本语义，排除时间戳和工作树信息。
- 主机 `dataset.sh` 管理 link、default、rollback，发布前做完整文件验证。回滚 release 可与新 release 共享硬链接。存储与去重详见[资产对象库](asset-store.md)。COS 只供旧客户端和回滚。

### 5.2b 本机解包 → pb 编码器（现役数据源）

工具链（本仓）：

1. `python tools/extract_vehicles.py --all` → `data/cache/local_pb/{tanks,models}.json`
2. `python tools/emit_vehicle_pb.py --emit-supplement` → `data/local_pb_supplement.json`
   （客户端无对应概念/数据的字段集中登记：`dev_name` 738 与**名字 2 条**——1 枪 + 1 履带，
   两种字符串源都没有；`initial_turret_rotation` 已客户端化、不再需要）
3. `python tools/emit_vehicle_pb.py` → 编码为同格式 pb（只写 `blitzkit.rs` 运行期读取的字段；
   弹鼓按 field1×N + field2/3；全 0 向量/空心盒不写）
4. 对照/回归：`python tools/compare_vehicle_data.py [--pb-dir data/cache/blitzkit_pb_snapshot]`
   （换源前 pb 快照在 `data/cache/blitzkit_pb_snapshot/`，随时可复现 BK↔客户端对照）

**换源转正回归（三门全过）**：① `tank_cache.json` 逐字段对照仅 `10625`
explosion_radius 一处差异（客户端值，BK 错值）；② `armor_model.gun` × `game_data`
矛盾 **15 → 0**（turret 2 / hull 6 残留两源同数 = f32 量化）；③ GLB 节点号耦合抽样 5/5。
`tank_data` 18 辆差异 = 15 辆顶塔末位主炮板集（研发序）+ 2 辆 explosion_radius + 1 辆形状
——即 BK 源下"末位=顶级"误选的修复。弹种 id 常量偏移（`7009`/`12929`）经查为
**BK 侧按 gun module 塌缩 + 孤儿弹种族**所致，客户端数据自洽（共享炮 `<shots>` 为权威后
0 配对失败）。**BK↔客户端剩余差异共 122 处**（119 枪序＝研发序口径、1 explosion_radius＝
BK 错值、2 名字＝补表兜底）。

### 5.3 DVPL 外壳的校验契约（fail-closed）

提取链的每条读盘入口都过 `dvpl.rs`：装甲 XML / 碰撞 YAML（`extract-game`）、
`version.txt.dvpl`（`update-data`）、小地图与 `maps.yaml` / `en.yaml`（`map_assets`）。

footer 布局为 `decoded_size(4) + encoded_size(4) + crc32(4) + type(4) + "DVPL"(4)`，其中
**crc32 覆盖存储载荷（压缩后字节），不是原始数据**。解码器核对三条不变量，任一不符即
返回 `Err`：编码长度 == 实际载荷长度、存储载荷 CRC32、解压长度 == `decoded_size`。
Python 侧（`tools/wotbtools/wotb_sc2.py`）同口径——两端一致 fail-closed。

**LZ4 零偏移**：真机语料存在 `offset = 0` 的匹配序列，这不是规范 LZ4，但客户端确实产出、
参考实现（lz4 C，即 Python `lz4.block`）也照样解开——回引位置就是当前写出位置、且该处尚未
写出、缓冲区初值为零，等价于**写出 match_len 个零字节**。故两侧都按零处理而非拒绝。
全树 45016 个文件里仅 1 例：
`3d/Tanks/France/images_pbr/F114_Projet_4_1_skin_MISC.dx11.dds.dvpl`
——位于 `Skin_01` 配置里，`MaterialLibrary::_flatten` 只取 `configName == "Default"`，
**当前不可达**，属潜在陷阱；两端口径已一致，将来导出器支持皮肤配置也不会撞上。

复核探针（应全量零拒绝：本机客户端 `Data/` 45016 个 `.dvpl` / 20.3 GiB）：

```
WOTB_DVPL_PROBE=<Data 目录> cargo test dvpl_client_probe -- --ignored --nocapture
```

### 5.4 DLC 覆盖层（`packs/`）——读取优先级

客户端把 SmartDLC 槽位内容解包到 **`%LOCALAPPDATA%\wotblitz\packs`**，以**相同相对路径叠加在 `Data/` 之上**（同路径覆盖、新路径追加，退出不清除，随 DLC 槽位轮换）。**`dvpm` 覆盖层含完整车辆数据**（如 `s11.21.0_1` 474 件包含全量车辆 XML、国别组件、`list.xml`、Parameters、碰撞/视觉 `.sc2/.scg`、贴图与图标，不仅限于皮肤/文案）。

- **原地覆写陷阱与审计口径**：客户端同时会把「既有路径」的 DLC 文件原地写进 `Data/` 本体（如 `s11.21.0_1` 覆写 135 件，mtime 为登录时刻），以 `Data/` 为差异基线会漏掉原地覆盖件——**DLC 差异审计必须以 `packs/` 冻结快照为增量根**（`plan_data_version.py --base <空> --new <packs快照>`）。
- **主版本源根纪律（11.22.0 起）**：大版本基础包原生吸收上代 DLC 车辆（如 11.22 原生含 Relic D3），且同名文件与旧槽位字节不同——叠加旧版 `packs/` 会把新版本降级。主版本导出以纯 `Data/` 为源根（`WOTB_CLIENT_SNAPSHOT=1`），仅**同版本** SmartDLC 槽位（`s<ver>_<n>.yaml` 存在）按覆盖层叠加。
- **统一解析器（packs 优先、缺失回退 `Data/`）**：
  - Rust：`src/wargaming/game_extract.rs` 的 `packs_dir()` / `resolve_client_path()`（覆盖车辆 XML/YAML、`version.txt.dvpl`、`maps.yaml`、`Strings/en.yaml`、地图 landscape）。
  - Python：`tools/wotbtools/dlc_packs.py` 的 `packs_dir()` / `client_path()`（回归 `tools/test_dlc_packs.py`）。
  - 非 Windows / 无 `packs` 目录或设 `WOTB_CLIENT_SNAPSHOT=1` 时自动只读 `Data/`。

### 5.5 俯视合成（均衡档地面）的朝向契约与重烘

**契约：朝向是常量 `YX`（两轴各翻一次 = 180°），不搜索、不逐图特判。** 推导两侧都是固定
代码（与地图数据无关）：

- **渲染侧** `WotbTools/frontend/scripts/bake-ground-overhead.mjs`：`group.rotation` =
  qFrame `Ry(π)·Rx(−π/2)`，把游戏系 `(x,y,z)` 映到场景系 `(−x, z, y)`；正交相机
  `position(0,1000,0)` + `up(0,0,−1)` 俯视 ⇒ 屏幕右 = `+X_scene`、屏幕上 = `−Z_scene`，
  `readPixels` 再翻成图像行序 ⇒ **渲染图左列 = −X_scene、顶行 = −Z_scene**。
- **底图侧** `ground.webp` 契约（`tools/export_map_glb.py` 分层注释「前端采样
  `uv = (0.5−X/s, 0.5−Z/s)`」；`playbackScene` 的分层 ShaderMaterial 与均衡档
  `PlaneGeometry` + `TextureLoader`(flipY=true) 两路同式）⇒ **底图左列 = +X_scene、
  顶行 = +Z_scene（北）**，即「上=+z/北」。

两者相差 180° ⇒ 合成时对渲染图恒取 `YX`（`tools/composite_overhead.py` 的 `ORIENT`）。
低信号图上的梯度相关 argmax 会退化为噪声判决（曾把图形烘成上下镜像），因此
**该搜索已降级为 `audit` 诊断项**（不影响写盘，选中别的候选时在报告里标注）而不是判据。

**地面语义与合成权重**：烘焙**自己渲染地面**（共享模块
`WotbTools/frontend/src/scene/groundPass.js`：地形几何 + 分层地表 `cm×lm×tile/mask` 实时合成 +
水件/贴花按运行时同判保留渲染 + 贴地薄构件走廊掩码强制细分）——`ground.webp` 为
**"与 3D 档同源的正交俯视渲染"**。合成权重随 `<key>.meta.json` 的 `ground` 标志：
渲染含地面 ⇒ **覆盖即替换**（`out = rgb×a + ground×(1−a)`），无该标志的旧件沿用
`out = base×(1−0.92a) + render×0.92a`。剔除规则与运行时同式（天空=`/sky/`；
`dome/loonar/surroundings/^plane` 名字启发式与"≥90% 图幅壳"几何剔除**均已删除**——
穹顶建筑/外圈山体/大地壳/小件与运行时**逐件同判**保留）。具体剔除规则以
`WotbTools/frontend/src/scene/sceneryAssemblyRules.js`（运行时与烘焙同一份判定）为准。

**重烘（安全口径）**——重烘前**必须**让合成读**合成前底图**，否则会在已合成的图上二次合成：

```bash
python tools/composite_overhead.py --pack release/asset_pack --map himmelsdorf --write \
    --render-dir release/overhead-bake --base-dir data/cache/maps
```

`--render-dir` 直接读 `release/overhead-bake/` 缓存（不必把 64MB/图 的 `.rgba` 复制进包；
包内出现 `overhead/` 时上传工具会连它一起传，见 [asset-publishing.md](asset-publishing.md) §3）。**重烘后读回校验**（应全为
`YX`、`ok=true`；负向对照：拿旧的镜像件跑同一命令会报 `applied=xY, ok=false`）：

```bash
python tools/composite_overhead.py --pack release/asset_pack --render-dir release/overhead-bake \
    --base-dir data/cache/maps --all --verify
```

⚠️ **渲染缓存必须与线上底图同世代（硬约束）**：地面 pass 世代（P2）的底图**只能**由
「地面 pass 世代的渲染件（meta 带 `ground=true`）」合成——旧世代渲染件（meta 无 `ground`、
alpha 覆盖率 ~20% = 只有俯视件）按本节命令重合成会把 36 张底图**回退一代**。判据是语义
标记而非统计：`meta.ground` 缺失 = 该渲染不含分层地面 pass。**两条硬约束**：

1. **归档助手**：烘焙把渲染件写进**包内** `overhead/`（合成器默认就从那里读），"合成完即清包内"是
   惯例而归档是唯一留存路径——用 `python tools/archive_overhead_bake.py [--verify-only|--clear-pack]`
   归档到 `release/overhead-bake/`：`<key>.rgba` 与 `<key>.meta.json` 必须**成对**（缺一半即整体拒绝，
   不部分归档）、拷贝后逐件字节数核对、逐图打印世代（缺 `ground` 键即警告）。
2. **合成器世代护栏**：`tools/composite_overhead.py` 对 meta 缺 `ground` 键的渲染件 `--write`
   **默认拒写**（fail-closed；每张图报告带 `generation` 字段），显式 `--allow-legacy-render`
   才放行（仅诊断/复现历史，不用于发布）；`--verify` 对旧世代渲染件附
   `generation_warning`（按 0.92 反解地面 pass 成品会失真，该 `ok` 不可用于判定）。
   回归锁：`tools/test_overhead_guard.py`（世代判据 / 拒写闸门 / 成对校验三组用例）。

**现役渲染件**：`release/overhead-bake/` 归档 = ground-pass 世代（与线上底图同代，
包内 == 归档 == 线上）；仅需线上字节时可用资产 origin 只读回拉
（`https://assets.wotbtools.com/map/<key>/ground.webp`；COS legacy 同路径仍可读），
逐张 sha256 对照 manifest。

**11.22.0 重烘（2026-11-26）**：客户端场景/材质变化（26 space 场景文件 + `Materials/**`），
36 个 base key 全部按新包重烘（`bake-ground-overhead.mjs --all`，ground-pass 36/36、
coverPct 100），再 `composite_overhead --all --write` 36/36、`--verify` 36/36 `YX/ok`；
旧 11.21 世代归档留在 `release/overhead-bake-1121-bak`（可随时回拉线上成品复核）。
重烘用一个只含 36 个 base `map/<key>/` 硬链接的镜像包（避免对 7 个变体目录重复渲染），
烘焙器仍以 `--map-index map_index.json` 解析 span/mapId。

### 5.6 2D 战术底图（WotbTools 前端资产）的派生链

2D 地图鸟瞰 / 战局回放用的底图不是客户端资产，也**不再**是外部 AI 增强件，而是本仓自产：
`release/asset_pack/map/<key>/ground.webp`（4096²，含俯视屋顶/树冠烘焙）经
`tools/export_2d_basemaps.py` 派生 → `release/2d-basemaps/`（canonical 1254² WebP q90 / method 6
＋ **cover 512² WebP q80**——picker 封面用轻量版，同一调色管线第二次采样，观感与 canonical 一致）
→ 交接 WotbTools `frontend/src/assets/maps/`（web 与 Android 共用这一份 canonical 字节；Android 不再派生，见本节结尾）。

**清单来源（v3，2026-11-01）**：资产包 `index.json` **全量枚举**（去重后 43 key）——不再依赖
WotbTools `mapImages.js`（手维护 29 张，新图/变体空间/老版复刻进不了循环，43 缺 14 的根因）。
pack 里每张图都有 ground.webp（打包链保证），原料齐备即全覆盖。

**冻结配方**（全 43 张同一套，参数 = 工具内常量）：LANCZOS 1254² → 全局对比曲线
`y' = softclip(128 + (y−128)×1.17)`（两端 24 级软肩）→ 饱和 ×0.9748 → 逐通道软肩（无硬裁切）
→ USM 1.0px/80%/thr2 → WebP q90 / method 6。

**取向/世界框 = 契约，不搜索**：`ground.webp` 顶行 = +Z_scene、左列 = +X_scene（与 §5.5 同一契约）；
WotbTools 的 2D 渲染把回放坐标按 `coordinateBounds = ±300` 线性映射（其 `utils/mapView.js`），
代入「场景 x = −游戏 x」的镜像后两侧同为「左 = −300(游戏 x)、上 = +300(游戏 z)」⇒ **无需翻转/裁剪**。
另做过 8 朝向结构相关作为诊断（29 张全部 identity 最优），但按 §5.5 同一纪律：诊断不参与判决。

**刻意不做的**：候选与旧 AI 增强批的色阶宽度差是**逐图属性**（中位 25.9 级，范围 −17…+46），
按 29 张聚合分布求的匹配 LUT 近似恒等；逐图配平会违反 AGENTS.md「同类数据同一变换、不做测量驱动的
逐项决策」⇒ 只用一条全局曲线按同一比例缩差，残余差距随 manifest 输出、如实记录。

**fail closed 前置条件**（工具内断言）：资产包 `index.json` 可解析且 key 去重后非空；
源 `ground.webp` 必须 4096²；`terrain.json.worldBounds` 必须 ±300 m；输出目录含清单之外的
webp 即拒写（防指错目录）。`--verify` 按 manifest 逐张重算并比对 sha256（确定性 + 保真），
cover 512² 按包内 `cover/index.json` 逐张校验字节。

**现役产物**：`release/2d-basemaps/` 43 张（2026-11-01 起 pack index 全量枚举，此前 29 张）
＋ `release/asset_pack/cover/` 43 张封面（512²，44–112KB）＋ cover/index.json；
`release/2d-basemaps-manifest.json`
记录配方、逐件 sha256 与源 ground 的 sha256；与用户对照页验收版本**逐字节一致**。
**WotbTools 侧不再派生**（2026-10-16 决定）：Web 与 APK 随包的就是这一份 canonical 字节，
像素完全一致（此前 Android 用的 ≤1024²/q72 派生链已整体删除）。

**资产 origin 免发版通道（`map2d/` + `index.json`）**：同一次导出还会把同样字节写成
`release/asset_pack/map2d/<code>.webp` + `map2d/index.json`（**schemaVersion 2**：`generated`、
`recipe`、逐图 `path/sha256/bytes/width/height` **＋几何契约 `worldBounds` / `orientation`**，
2026-10-16 起；schemaVersion 1 缺这两项，消费侧一律不换图），并在 staging 目录写下交接件
`map2d-source.json`（schemaVersion 2：`contentGeneratedAt` = 索引 `generated`、`indexSha256`、
`recipe`，以及**与字节的绑定** `maps: {code: {file, sha256}}`（43 条）与 `mapsDigest`）。
该交接件随 43 张 webp 一起进 WotbTools `frontend/src/assets/maps/`：**包内"内容时间戳"的唯一来源**
——运行时用它与资产 origin 索引的 `generated` 做单调比较（`index.generated <= contentGeneratedAt ⇒ 包内即最新`）。
**绝不能在消费侧改成构建时间**：stage 晚于资产发布才构建时会把真正更新的底图判成更旧而永久拒绝升级，
且同一 commit 重跑构建会产出不同字节的 bundle（破坏 stage 可重跑性与 APK 不可变性）。
**绑定是硬要求**：消费侧必须用本地真实字节重算 `maps`/`mapsDigest` 并 fail closed（WotbTools 构建期
比对随包字节、CI 测试比对仓库 canonical 字节；均不查远端 origin）。缺了它，"换图但忘了重跑本工具并同步
交接件"会让旧 `contentGeneratedAt` 配上新图，运行时据索引可能把包内更新的图 OTA 降级。
`--verify` 对这三方（交接件 ↔ 索引 ↔ canonical 字节）逐条同源校验。
复现同一批发布时用 `--generated <ISO-8601Z>` 固定时间戳（不加则每次导出都是新 `generated`）。发布走 §5.2 的
Alibaba 新 release 流程（json → `no-cache`、webp → 短 TTL；COS 仅旧 APK / 回滚只读 legacy，严禁向 COS 根目录发布新内容）。**索引是 App 的唯一判据**：
包内那份是否最新、远端该取哪张，全部按 `sha256` 比对；字节在使用前逐件校验，失败回落包内。
App 侧消费（WotbTools `frontend/src/data/map2dOverlay.js`）与"包内兜底 + 在线校验"的完整规则见
其 `docs/reference/maps.md` §2026-10-16。

**几何契约为什么必须随件落盘**：2D 渲染把回放坐标按注册表 `coordinateBounds`（±300 m）线性映射到
整幅图，**栅格分辨率不参与映射**（底图与标记同框拉伸）——所以 sha256/尺寸全对也仍可能"换了图但取景
变了"（裁剪、补边、换框后尺寸可以不变），只有世界框能判出来。索引 v2 的 `worldBounds` +
`orientation` 是消费侧换图的前置条件：与注册表逐值不符 ⇒ 该图不换，`window.__wotbMap2d.maps[code]`
记 `rejected: geometry`。`--verify` 同时回读**真实像素**：必须方形且与索引声明一致。
**本批（2026-10-16）配准证据**（补齐本批此前未做的几何校验）：29 张逐个与
`map/<key>/ground.webp`（±300 全幅渲染，取向/世界框由 `terrain.json` 契约校验）做零位移相关比对——
移位 (0,0)、取向 identity 最优、尺度 1.000、相关 0.987–0.998（残差 = 导出侧色调/USM 逐点滤波），
即**每一张都是包内渲染的全幅等比降采样**（一次性诊断，不入库；判据仍是契约，不搜索）。

### 5.6b 地图元素导出补全：水体主体 / 投影贴花 / 动态光源 / Flora（2026-11-17）

36 图 sc2 全量普查（`docs/map-render-align-audit.md` F2/B9/A5/H3/I5/J1 行）发现四类
客户端会渲染、导出器整类跳过的元素，本次随导：

- **水体主体 `WaterRenderObject`**（14 实例 / 13 图）：此前整类被白名单跳过 ⇒
  neptune/lagoon/holland/canyon/rudniki/lumber/rift/pliego/amigosville 九图完全没水。
  该类网格客户端不读 UV 流，UV 由 `dot(localPosition.xy, texCoordTransform0.xz/.yw)`
  推导（`water-vp.sl` WATER_RENDER_OBJECT 分支），法线恒 (0,0,1)、切线 = `inputTangent`
  属性。导出按 MEDIUM 档既有链路走，另把 UV 基两属性随 `extras.water` 下发
  （键**只对 WRO 类存在**，消费端以此区分 UV 来源）；属性缺失/字节退化 fail-closed
  整批不导（`water_wro_dropped` 计数，本机 0）。重导后全库水面批次 **40（Mesh 类）→ 60**。
- **投影贴花 `DeferredDecalComponent`**（490 / 仅 plant）：`<space>.decals.json`
  （blending 按 blending.slh 枚举直传 + blendingName、图集 UV 矩形、单位盒世界位姿、
  fade 字段、flatColor×54 如实随档）+ 解码图集 `<space>.decal_<名>.webp`（2048² RGBA
  无损）。贴图取 `atlasInfo` 槽——`decalComponent.decal` 的 `dec_N.tex` 全树不存在
  （陈旧引用），按存在性判定。打包器收 `map/<key>/decals.json` + `decal_*.webp`。
- **动态光源 `LightComponent`**（142 / 6 图）：`tools/export_map_lighting.py` 新增
  `dynamicLights[]` 进 `lighting.json`（type/flags/color/ambColor/intensity/radius/
  falloffExponent + 实体世界位姿，坐标 = 客户端世界系与 GLB 节点同帧）。`type` 枚举
  语义未从引擎源定版（观测全为 2）——原样直传，消费端接时需 A/B 定版。
- **静态 Flora 簇 `FloraRenderObject`**（4 图 × 4 批）：白名单纳入后走 Mesh 路径
  （材质族 = `StandardAllQualities` → pbr 族近似链，albedo 实测不撞 impostor 过滤）。

**第二批（同日）**：

- **草系统 `VegetationRenderObject`**（28 图，其余 8 图无 Grass 实体）：几何内嵌
  （`cgd.chunkSet`，4 变体 × 3 LOD；原型取 lod0 几何量最大的 VRO = 500 档 38/39/26/5 顶点、54–81 索引，60k/120k 档为 27/7/7/3 顶点稀疏三角）；材质 = `cgd.materialId` → 逐图 albedo；
  密度 = `vro.lightmap` 的 **alpha**（`densityMapChannel=4`、`useSeparateDensityMap=false`）；
  `vro.flippedDensityMap` = 16384 字节 / 128×128 逐格翻转位（实测值域 {0,1}，非密度；
  消费端按格做草簇几何镜像）。
  **放置** = 按密度纹理逐像素 alpha 做逆 CDF 分层采样（60k 实例，像素内确定性抖动）；
  密度纹理逐图 256²–2048²，实例保证落在 alpha>0 像素，不再按 128 格中心配额（旧实现
  会在道路/水边等亚格细节上多出草）。
  出货 60k 实例/图 → `<space>.grass.{json,bin,glb}`（**12 字节/实例**；原型 GLB 含 4 变体
  + albedo）；打包器收 `map/<key>/grass.*`。
- **地图边界 `MapBorderRenderObject`**（33 图）：材质 id=0（引擎内置，dataNodes 无节点），
  但几何在 scg（三角形带竖带，顶点对高差 = `mbc.visualHeight`）+ 组件带全部视觉字段 ⇒
  合并进主 GLB 的 `MapBorder` 网格 + `extras.mapBorder`（颜色/可见 z 区间/边缘淡出/z 偏移/
  距离淡出逐字段照抄）。
- **地图粒子 FX**：36 图粒子实体均挂在带 `ActionComponent` 的祖先下（早期曾误判为纯战斗事件）。现按动作事件精确区分进场启动（`act.event=1` `SCENE_ADDED`）、开战启动（`onBattleStart`）、状态激活（`State Activated`，如船只撞毁尘土）及其余运行时事件，按源图层与发射器结构统一导出已支持子集（详见 [地图动作、事件和动态雾](#地图动作事件和动态雾) 与 §5.6c）；未支持类型与通用战斗期事件 FX 继续 fail-closed 或归属 WotbTools `battleFx`。

消费端（WotbTools）接线项见 [map-render-align-audit.md](map-render-align-audit.md) 各行"成本"列。

#### 11.22.0 极致水面与天空动画

数据来源是 Steam build 26588673 的 `Data/Materials` 和注册地图 `.sc2/.scg`。
`WaterAllQualities.material` 的 `ULTRA_HIGH` 和显式折射模板启用 `REAL_REFRACTION`。
对这两个模板，GLB `extras.water.props` 随材质下发 `refractionDistortion`（缺省 0）、
`refractionTintColor`（缺省白色）和 `specular`（客户端 `SPECULAR` 旗标）。
`water-fp.sl` 用场景深度调节岸线处的波纹扰动和混合，客户端该分支输出 alpha 1。
WotbTools 极致画质捕获主相机场景色和深度，并保留镜像相机反射。缺折射字段的旧包沿用动态反射。

`Skyobject.material` 的 `FlowMap` 预设和 `flowmap` 槽共同确定材质资格。
`extras.skyFlow` 的 `texture` 指向 GLB 内线性 RG 流向 PNG，`speed` 和 `offset`
分别是客户端 `flowAnimSpeed` 和 `flowAnimOffset`。客户端使用两组错开半周期的 UV
位移进行混合，WotbTools 回放用环境时钟驱动，地图预览取初始帧。11.22.0 全量 36 基础场景中共覆盖 23 场景 / 28 个折射材质与 27 场景 / 27 个动画天空材质。

#### 11.22.0 地表和效果层动画

客户端以 `Textured.material` 的 `FlowMap` 预设启用表面流向贴图，`MeshPaint` 与
`Outland` 会屏蔽该分支。导出器按有效预设和纹理槽下发 `extras.surfaceFlow`，
字段是线性 RG PNG 的 `texture`、`speed` 和 `offset`。`materials-fp.sl` 对透明层
混合两组错开半周期的 RGBA 采样，再乘静止 UV1 掩码。WotbTools 把同一乘积用于旧包
已支持的滚动效果层。滚动速度和偏移分别来自 `TEXTURE0_ANIMATION_SHIFT` 与
`TEXTURE0_SHIFT_ENABLED`，`TextureLightmap.material` 的滚动只作用于 UV0。
动画使用回放时钟，独立地图预览取初始帧。11.22.0 覆盖 `idle`/`plant`/`lumber` 的 4 个地表 FlowMap 材质与 3 个带光照图滚动材质。

#### 地图动作、事件和动态雾

WGC `11.22.0.30_7407179` 补充核对。动作文件按 SC2 的相对 `motion.filepath` 读取，限定在场景本身及同一地图目录下的 `00_global_content`、`00_shared_content`。绝对路径、越界和同名前缀目录均拒绝。55 个地图登记共用 36 份场景，全部重导后仅 `13_pliego_pl` 的场景 GLB 改变。其两处风车和四艘木船的两种状态引用后一个共享目录，共补入 10 个片段。36 份场景共 272 条运动调度，另有 22 条共享控制或不支持触发的诊断。车库复用同一进场机制，详见[车库场景导出](tank-garage-client-re.md)。

数据来自 Steam `11.22.0.1379_7407169 release/11.22.0 WOTB_Win7`，由 `tools/export_map_motion.py`、`tools/export_map_battle_motion.py`、`tools/export_map_dynamic_fog.py`、`tools/export_map_nested_particles.py` 与 `tools/export_map_mesh_particles.py` 随 `tools/export_map_glb.py` 写入 24 个 `map/*/scenery.glb`（已随 2026-12-07 三个 `11.22.0{,_1,_2}-20261207-native-flow1` release 上线）。

- **进场骨骼动作（`export_map_motion.py`）**：诺曼底与矿山各有四个使用单根硬绑定的进场飞机网格。SC2 的启动动作指定实体、时间和重复数，SCG 的 `EVF_HARD_JOINTINDEX` 与批次绑定表必须完整一致，DVAF 按根关节 UID 选择对应的位移、四元数和比例轨道。输出 glTF 动画及 `scenes[0].extras.mapMotions`，记录 clip、持续时间、播放速率、触发延时、重复数和完成复位（重复数 0 表示循环）。渲染端直接由时间轴采样，回退到触发前时恢复原静态姿态；地图预览用打开场景时刻模拟开战，回放开战事件以实际记录的 period 3 为准。
- **开战动作与静态/残骸切换（`export_map_battle_motion.py`）**：诺曼底坠机的有限动作由 `onBattleStart` 启动。Steam 客户端在 `0xb907c7` 将 `act.event=3` 注册为 Motion Fragment Finish；动作类型 8 和 9 共用 `0xb7bcbe` 分支，经 `0xdc8cb0` 检查并排队切换；反序列化在 `0xb78dc1` 把 `act.stateActivated` 存入描述记录 +0x0c，在 `0xb78dd9` 把 `act.switchIndex` 存到 +0x28（执行记录类型与索引分别在 +0x04/+0x0c，对应描述记录 +0x20/+0x28），输出目标状态读取 `act.switchIndex`。源动画约 9.700 s、0.8 倍速，约开战 12.125 s 切到作者声明的 4 件残骸网格（保留贴图/光照图/UV）；`mapVisibility` 通过 `{node, at, before, after}` 记录开战相对时间与两侧状态。地面扬尘和碎屑 6 层在 11.6 s 启动；含火星的空爆 4 层在两个目标上的动作片段结束和 12.25 s 各触发一次，导出 16 条时间轴记录（DAVA 启动动作先 `Stop(true)` 再 `Start()`，更早一组由 `stopAt` 切断）；2 层地面火光在 13 s 启动。以上记录均含 `startEvent: "battleStart"`，起始状态可从时间轴重算（重开或缺少开战记录的回放无可靠触发时基）。同一 SC2 动作结构也用于诺曼底两架额外飞机（各 0.25 倍速单次播放 ~9.7 s DVAF 后回首帧）、矿山矿塔（3 s 切 2 个残骸批次，邻接倒塌网格 3.2 s 以 5 倍速单次播放 ~15.042 s 轨道）与荷兰风车（3.6 s 切 2 个破损批次）；静态和骨架分支均核对全部作者批次，缺失或无法绑定时保留初始状态。
- **荒原线性动态雾（`export_map_dynamic_fog.py`）**：荒原 `26_holmeisk_hk/blitz/dynamic_fog.yaml` 声明 `fogStart` 与 `fogEnd`。客户端 `DynamicPropertySystem` 在 `0x19eb48f–0x19eb4b9` 用 420 减战斗剩余秒数，在 `0x19eb51c–0x19eb5d4` 按下一键的 `delay` 线性推进。导出 `dynamicFog` 累加绝对键时间；消费端核对 `VERTEX_FOG`/`FOG_LINEAR` 与逐图颜色/限制，按 `vp-fog-math.slh` 的视空间欧氏距离与雾上限更新（开战前沿用静态雾参数，支持地形、常规布景、光照图、树和草）。粒子图层 `enableFog` 关闭时屏蔽全局顶点雾，导出为 `mapFog`（荒原 46 层进场粒子均关闭此开关）；荒原无水体材质，半空间与大气雾分支暂不接入。
- **软深度发光与发射器偏移顺序**：荷兰 8 层固定发光的线性透明度与颜色键保留在 glTF，主相机用 `particle-materials-fp.sl` 的 `depthDifferenceSlope` 深度柔化。`ParticleEffectSystem::GenerateParticle` 先加发射器局部偏移再应用保长变换，同类发射器统一按该顺序处理（修正梅德韦德科沃 10 层与荷兰发光位置）。
- **一次性速率粒子、炮口火焰与双风力火星**：诺曼底与矿山已覆盖一次性速率粒子保留 `birthWindow`（停止发射后已出生粒子走完各自寿命），有限窗按可重放 60 Hz 发射步取样；地面扬尘保留原生枢轴与无外力速度拉伸，碎屑重力读 `ovr_prt` 归一化寿命键。矿山导出 20 个开战速率/固定精灵层：第 2.19 s 炮口火焰来自 `StartShoot` 动作，保留常量透明度 ~0.45、双朝向位、速度拉伸与原生 Fresnel（DAVA 在每个朝向位内用速度×相机替换朝向基底，两发射项覆盖同四边形叠加加色；Fresnel 使用拉伸后未归一化平面叉积，[DAVA 粒子顶点生成与朝向循环](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Particles/ParticleRenderObject.cpp#L235-L374) · [Fresnel 公式](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Particles/ParticleRenderObject.h)）。诺曼底火星保留双风力、出生着色、独立尺寸曲线及随当前速度拉伸；DAVA `ApplyWind` 用粒子寿命百分比采样两倍频 59×59 噪声表推进速度（回放缺内存地址与全局种子，用确定性出生索引；寿命色覆盖出生色、独立透明度曲线覆盖出生透明度）。
- **嵌套子发射器（`export_map_nested_particles.py`）**：诺曼底空爆子发射器记录在 `ambientParticles[].nestedSource`。`Fire_treil` 父层含阶段速度曲线、各向拖曳、频率风力与寿命简化力；DAVA 在父粒子出生时建子组、后续有效帧更新父源位置与尺寸（达寿命上限即跳过，保留上次有效源）；烟脱离父源，火与 Glow 随动，三类出生均乘父源尺寸；子发射朝向异于实体朝向时按后者推进行进方向。两次触发 × 两目标 × 三子层共增 12 条记录，60 Hz 与确定性出生种子复算。
- **网格流图粒子（`export_map_mesh_particles.py`）**：荷兰 5 个已覆盖网格流图层使用 `ambientMeshParticles`，保留 SCG 网格、原图集矩形、流速、带符号流图偏移和原 Clamp 采样器；按发射窗口、最大寿命与发射率确定网格槽，独立算出生与透明度（线上发布见 [数据存量 §2.1](data-inventory.md#21-alibaba-asset-origin数据面主力)）。
- **船只循环骨骼动作、破坏切换与撞毁尘土**：矿山 9 艘船与荷兰 2 艘船的 `State0` 由 SC2 Added 动作自进场起循环播放 5 s DVAF，`destructibleId` 为父状态切换器 SC2 实体 ID；客户端 `0xb90826` 注册事件 11 为 State Activated，地图 LKA 将同一父 ID 连至各变体格/槽位，回放按破坏事件在完整船体与残骸间切换。`State1` 残骸同样自 Added 循环 5 s 读 `node-Bone002` 轨道（Steam `0xb011a0–0xb0128d` 切换分支可见性并发布 State Activated，`0xafee10–0xafee55` 推进关节），故残骸自进场采样、破坏后可见、倒带复原。撞毁尘土由父实体 State Activated 启动（矿山 18 层、荷兰 2 层），采用点发射与不受外部旋转影响的独立常量速度向量，`singleParticle` 在首可发射帧出生一次并按原曲线演化（均匀正缩放且不继承比例时保向量长）。金属碎片仍需运行期 `destroyDirection` 与 `destroySpeed`（Steam `0x162222d` / `0x16223a4` 写入），现有回放解析暂缺可靠映射。[DAVA 场景动作注册](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/ActionUpdateSystem.cpp)
- **循环背景光晕 `BG_Glow`**：矿山与荷兰 `BG_Glow` 用 Added 动作（0–5 s 随机延时）；首段由 `startTime/endTime` 决定，后续按 `deltaTime/deltaVariation` 停顿与 `endTime - startTime + loopVariation×rand` 发射，至 `loopEndTime` 停出生并待效果时长结束清理重启。导出 `layerLoop` 与 `birthWindow`（仅接受独立进场启动、会清理重启、无需局部循环外力的速率层；以 SC2 实体 ID 选共用启动延迟，60 Hz 重放）。[DAVA 生命周期](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/ParticleEffectSystem.cpp#L523-L550) · [DAVA 启动动作](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Components/ActionComponent.cpp)
- **剩余缺口与荷兰飞艇/风车边界**：荷兰飞艇开战 3 s 切十关节蒙皮、3.5 s 以 0.04 倍速单次播放，3 个风车共用关节绑定与按 UID 匹配 DVAF 轨道（SCG `targetsData` 映射顶点至骨架）。飞艇动作结束向 `Entity` 转发 `stop_motion`，但 Steam `0xb7bd0e–0xb7bd44` 寻不到目标即跳过（`0xb7fc20` 查当前/直接父级/路径），打包 `16_holland_hl.sc2` 全树无字面名 `Entity`（父级为 `env_hl_airship.sc2`），缺运行期改名/重定向或原始战斗状态记录故暂未给状态 2 残骸设触发。飞艇挂在 `pe.attachementToJoint=node-Bone001` 的 `MassiveSmoke`/`Noise`/`Glow`/`BigFire`/`Mesh`/后段爆炸层（需逐出生采挂点与 `inheritPosition`、网格流图与时变发射率）、7 组带作者延时变化的 `TankExplosionNew*`（40 s 停止）、其余带曲线湍流/外力/混合材质/条带的开战粒子、诺曼底防空炮随机迭代，以及大气雾与半空间雾仍待接入（详表见 [差异报告](replay-effects-diff-11.22.0.md) 与 [data-inventory.md](data-inventory.md)）。

### 5.6c 场景常驻粒子 / 挂件动效 / 涂装相位数据（2026-11-30）

**`extras.ambientSprites`（场景进场固定火焰，`tools/export_map_ambient_sprites.py`）**：
- `ShipFire`（2 处各 2 层）：选择客户端 `HIGH,HIGHEST` 发射器并按需解析 `clone` 的 `reference.id`，本地图集 `Gfx/Particles/ParticlesHigh/FireBig/fireBig.packed.webp.dvpl` 由 RIFF `extr` 块给出 30 帧原始尺寸与矩形，15 FPS、2 s 生命周期、固定 X 轴朝向、LOD1–3 启用。
- `fire_bunker`（3 处各 2 层）：单粒子固定位置图层，按作者关闭 `frameOverLifeEnabled` 使用首帧，独立透明度与混合模式（掩体常规烟雾属独立发射器）。

**`extras.ambientParticles`（场景常驻粒子，`tools/export_map_ambient_sprites.py`）**：
与固定火焰共用一个导出入口，但条目走"按速率生成、随回放时钟解析求值"的契约：

- 形状（DAVA `ParticleEmitter::eType`）：`point`（0，原点）、`rect`（1，`size` 三轴
  `vdc(i,3/2/5)-0.5` 采样）、`disc`（2 ONCIRCLE_VOLUME，半径按 `sqrt(rand)` 均匀采样）、
  `ring`（3 ONCIRCLE_EDGES，固定半径）、`sphere`（4，`theta=π/2·vdc(i,3)`、
  `phi=acos(2·vdc(i,5)-1)`，`generateOnSurface` 时固定外半径）。发射角 =
  `emissionAngle + emissionAngleVariation × vdc(i,3)`（缺省 0 / 2π）；速度锥 =
  `theta = vdc(i,3)×range, phi = vdc(i,4)×2π`（`emissionRange` 折半）；速度大小 =
  层 `velocity + velocityVariation×rand`（常数或 PropertyLine 在导出时求值）。
  出处：DAVA `ParticleEffectSystem.cpp` `PrepareEmitterParameters`
  （`ParticlesRandom::VanDerCorputRnd` 为逐位反序基数倒数）。
- `emissionVector`：客户端以行向量 `v × CreateRotation(axis=(y,-x,0), acos(z/|v|))`
  旋转出生位置与速度；导出器写等价的逆旋转四元数并与实体旋转合成 `basis`，
  运行时对 spawn 与锥方向同乘该四元数。指向 -Z 的特例按绕 X 转 π 处理。
- 缩放：发射器实例只接受单位缩放；实体世界缩放按客户端 `GenerateNewParticle` 的
  `TransformPerserveLength`（`ParticleEffectSystem.cpp:1264-1265`）不缩放粒子位置/尺寸，
  均匀正缩放实体（Erlenberg lighthouse `0.4475`、Fort 树 `0.7635`）按作者值精确导出，
  非均匀缩放会剪切保留长度的方向并 fail-closed。场景变换里的 float32 舍入（如
  `0.99999994`，判据 `|v−1|≤1e-6`）按单位处理。
- 生命周期：`count/life/lifeVariation` 决定实例数 `ceil(count×(life+max(0,variation)))`，
  粒子 `i` 的出生相位 = `i/count` 秒；`alphaOverLife`/`sizeOverLife`（来自
  `sizeOverLife3ds[1]/[2]`，缺省常驻 1）、`velocityOverLife` 为线性关键帧（越界取端点值，
  `ParticlePropertyLine.h` Keyframes；速度按曲线积分推进位移）。`sizeOverLife` 必须始终是
  关键帧列表——源层没有 `sizeOverLife3ds` 时写 `[[0,1]]`；裸 `[0,1]` 会被运行时校验整层
  拒绝（挂件粒子曾因此只剩模型）。
- **场景启动动作解析**（2026-12-08）：`ActionComponent` 的
  `SCENE_ADDED + PARTICLE_START` 可以指向子实体（`act.entityName` 按 DAVA 目标路径解析，
  如 Fort 的 `tree_*_leaf1`、Lagoon 的篝火）。导出器在父实体上解析唯一目标；
  `repeatsCount=1` 的外部效果按场景时间一次爆发导出；目标歧义、多个启动/停止控制同一
  实体、非零 `delayVariation`、`repeatsCount>1` 或状态条件不属于当前契约时 fail-closed。
  此前只导出 `*** Self ***`，Fort 164 层、Erlenberg lighthouse 与
  Lagoon 等外部启动层整批缺失。
- **单粒子/长寿命**：`TYPE_SINGLE_PARTICLE` 的一次性粒子可以活过发射窗口（发射停止后
  存活到寿命结束）。战场哨兵寿命（>30 s）在 `_scene_rate_layer` 中按 30 s 回收为稳态
  单实例（`count = 1/life`），避免共享 shader 的力积分步数爆炸；`isLong` 与简化力/
  常力同时出现时保留拉伸。
- **速率曲线**：`number` 的 `PropertyLineKeyframes`（`ParticlePropertyLine.h`）按线性
  关键帧积分取时间平均。该地图路径对 5 元键使用线性近似。挂件单次窗口另按左键双切线取样，见[有限发射曲线](attachment-action-queue.md#有限发射曲线与风场)。
  `[0, "game_time", …]` 动态速率没有确定的回放时钟语义，仍不导出。
- **力**：`simplifiedForces` 的单条常向量 + 可选 `forceOverLife` 标量曲线映射到
  `simpleForce`（axes + overLife）。世界重力按客户端 `down * value.x`
  （`ParticleForces.cpp ApplyGravity`）只落 Z 轴：`ovr_prt` 曲线写
  `simpleForce.overLife`，`ovr_layer` 曲线按层时长换算成秒写 Z 轴；常向量拖曳/重力
  仍走 `constantForces`（mode 1/2）。拖曳是速度阻尼（`velocity *= 1 - strength`），
  曲线拖曳没有运行时载荷时显式丢弃并保留同层风，不冒充加速度。持续（无
  `mapSingleCycle`/`layerLoop`）且带力的行写 `forceCycle = effectDuration`，供运行时
  在效果重启后重放作者的风/重力时间窗（已发布的 2026-12-08 场景包生成于该字段之前，
  运行时按地图构建路径推导同一周期）。
- **网格粒子**：`export_map_mesh_particles.py` 按 `_mesh_particle_entry` /
  `_stationary_mesh_entry` / `_flow_mesh_entry` 三类导出并带实体世界旋转；不支持的
  mesh 子类回退为同一图集的相机朝向 billboard（纹理、帧、尺寸/透明曲线、LOD 保留，
  仅轮廓与面外旋转近似）。
- **内联场景动画（`AnimationComponent`）**：DAVA 把飞机航线、高射炮跟踪等直接写成
  实体上的 `AnimationData`（`duration`/`keyCount`/`key_i_time|translation|rotation|scale`），
  由 `ActionComponent` 的 `act.type=6` 启动，而不是外部 `.anim` SimpleMotion。导出器把
  关键帧写成 glTF 节点动画（线性 TRS；四元数归一化并按点积保持符号连续；缺尾键按
  duration 保持末值），在实体世界变换下建 mount、刚性 joint 与逆绑定子节点，并复用
  既有 `mapMotions` 契约（`delay`/`playbackRate`/`duration`/`repeats`/`rewindOnFinish`/
  `startEvent`）。`delayVariation`（作者随机起始窗口）按实体路径稳定哈希折算为固定
  phase，不随进程变化。Dead Rail（medvedkovo 7/46/47）由此补齐 **26 条**：5 门 20 s
  循环高射炮（含一条 0–6 s 稳定 phase）与 21 架次 25 s 单次飞机（11/88/133/222 s 三机
  编队 + 15/17/20、200/202/206、300/303/307 s 的 Messerschmitt）；Grossberg 168 条
  （船只/红灯）、Skit 10 条、Malinovka 2 条、Milbase 3 条、Italy 3 条、Himmelsdorf/
  Mountain/Karieri 各 1 条。共享控制器、无 `RenderComponent` 的灯轴/轮轴（动画只作用于
  子网格）或非场景启动触发器继续 fail-closed 并记录 `skipped_inline_animations`。
- **覆盖**：2026-12-08 全量导出 36 个空间 / 55 个注册地图 id（36 个资产 key）共
  24 条 `ambientSprites`、1,466 条 `ambientParticles`、8 条 `ambientMeshParticles`、
  262 条 `mapMotions`（47 条既有 SimpleMotion + 215 条内联 `AnimationComponent`）；
  仅 karieri、moon、iceworld、savanna_old 四个源场景没有任何场景启动粒子，其中
  karieri 仍有 1 条内联动画；此前空效果的 key（含 Fort、Erlenberg、Lagoon 外部启动与
  缩放实体）已消除。
- 颜色 / 帧 / 自转：`colorOverLife` 若是 `PropertyLine<Color>` 则导出 R/G/B 三条曲线
  （渲染时按 overLife 求值；alpha 由 `alphaOverLife` 覆盖，与客户端
  `ParticleRenderObject.cpp` 一致），打包为整数时仍导出 `color/alpha`。
  `frameOverLifeEnabled` 导出 `frameFPS`/`loopFrames`/`blendFrames`/`randomFrameOnStart`
  （图集全帧随 GLB 下发，运行时按 `animSpeedOverLife` 积分选帧并混合相邻帧）；
  `spin3d`/`spinVariation3d` 取 z 分量、`randomSpinDirection` 逐粒子随机符号。
- 风力：`wind`/`winds` = 最多 4 条 `{direction, power, scale=100, window, step=1/60}`。
  `ApplyWind` 每步 `v += dir × dt × power(1) × dt × 100`（dt 双重），固定 60Hz 下
  位移 `dir×(100/60)×windAge²/2`；多条风叠加。基础风场只支持 `turbulenceLine=0`、
  `forceWindFreq=0`、无 `forcePowerLine` 的 world-align 风；常量 `turbulenceLine` 与
  `windTurbulenceFrequency` 已在开战/射击粒子中经 `frequencyWinds`（59×59 噪声表）接入，
  曲线型湍流仍 fail-closed（见 [地图动作、事件和动态雾](#地图动作事件和动态雾) 与
  [回放坦克射击和炮管后坐](#回放坦克射击和炮管后坐)）。
- **与客户端的已知差异**（交付记录）：客户端用实时帧步与全局 RNG；运行时改为按粒子索引
  的稳定哈希 + 固定步长，暂停/回拖时可逐帧复算；`numberVariation` 的速率抖动按 1s 发射
  窗口的稳定哈希确定性折算（每窗口 `round(number + variation×hash(window))`，稳态池跨
  `ceil(life+lifeVariation)` 个窗口，variation=0 保持原解析池 `ceil(number×maxLife)`），
  不再整体忽略；Y 轴尺寸在缺省 `sizeOverLifeY`（导出器保证此时 X/Y 曲线相同）下跟随 X
  曲线并带独立 `sizeVariation` 采样，不再重复乘基础宽度；
  有明确速度拉伸参数时，有限发射层按客户端速度与相机方向生成四边形。软粒子在主相机场景中使用作者深度坡度。
- **时钟接线**：回放/查看器用回放时钟写 `uTime`；地图预览没有回放时钟，`renderLoop.ts`
  的 mapMode 分支把**全部时间驱动材质**（水面、天空、地表流动、火焰与烟雾）统一按累积
  挂钟推进，有动画的地图预览持续渲染，空闲的暂停回放按需重画。地图预览保留匿名访问。
- Normandy 的进场层为 **28 层 `ambientParticles` + 10 个固定 `ambientSprites`**：三座
  FireHouse 的 `smoke1`、烟囱 `smoke`（colorOverLife 渐变 + 30FPS 帧动画）、掩体的
  长寿命 smoke / fire / glow、燃烧坦克的 fire / smoke / sparks（双风场 +
  velocityOverLife）。导出写 `scenes[0].extras.ambientParticles`，固定火焰继续写
  `ambientSprites`（两者互不混入）。导出器对所有地图按同一套进场动作、循环、发射器和图集契约处理。
  粒子与固定精灵继承最近一层实体客户端变体标签 `mdVariant`，与静态场景共用
  `variantByMapId`。附件仍使用原有独立发射器解析。

**挂件动效 `material.extras.wotbTextureScroll`（`tools/export_tank_glb.py`）**：
`{speed:[u,v], offset:[u,v], additiveTint?:[r,g,b,a]}`。`speed/offset` 来自
`tex0ShiftPerSecond`/`texture0Shift`（`TEXTURE0_ANIMATION_SHIFT`/`TEXTURE0_SHIFT_ENABLED`）；
`additiveTint` 仅对 `Textured.material + AlphaBlendAdditive` 写出，值即 `flatColor`（HDR rgb 原样，
蓝 `(0.4810,0.9521,1.8944)`、橙 `(1.3975,0.8325,0.2675)`、紫 `(0.9320,0.7622,1.8944)`）。
运行时按材质克隆 UV0 纹理、`uv0 += offset + frac(speed×t)`（负值 `x-floor(x)`），
加色层改为无光照 `SrcAlpha+One`、关深度写与投影。`set_defender` 的 `Shadow` 材质引用 PC 包不存在的 `images/Shadow_BC`，导出器以 `skip_missing_base` 丢弃该缺 albedo 批次（仅阴影平面），保留无人机本体；`set_ghost` 与 `set_rating_power_holo` 主体仅由粒子/状态层构成（详见下列子节），未支持层按 fail-closed 保留诊断。`Birthday_Ten_Trace_mtr` 的材质确有 `(0,0.15)` 滚动声明，但其批次位于两层 `StateSwitcher activeState=0` 的非激活态，默认导出不含该几何。

「节日魔法」`set_dreams_ny24` 的 440 个已登记逐车配对现有三个 state GLB
（Star/SnowFlake/Tree），由 `tools/export_attachment_motion.py` 解析 SC2 的
`Added → Random(n=2) → ActivateState` 状态脚本生成：每个 GLB 含挂件主体、
两层加色光效网格、7 轨 DVAF 动画（11 s，loopStart 3 s）和
`wotbTextureScroll`/`angleBlend` 材质参数，`attachments/index.json` 在挂载点写
`variants`。旧静态导出（56 三角形光效网格、无主体）已被替换。WotbTools 每次
随机选一个形态，播放 GLB 动画，并把 `additiveTint` 材质切成 `SrcAlpha+One`
无光照 halo。

#### 全量挂件效果资源

`tools/export_tank_attachments.py` 在现有 GLB 和挂载点旁生成 `effects/index.json`：`items` 按挂件键映射客户端场景 URI，`scenes` 按实际 SC2 路径列出结构化场景、原始 SC2/SCG 及其资源绑定（保留各画质、形态、状态脚本、骨骼、材质、发射器、粒子触发和网格绑定）；`clips` 映射解包后的 DVAF 动画（验证长度与 CRC，记录时长和轨道数）；`sprites` 提供解包图集、逻辑尺寸、原始裁边和每帧矩形并保留源描述文件。导出检查画质发射器引用、克隆发射器及网格 ID（Maxim 一个 `enableFlow=false` 槽引用的缺失 `test/Noise/Noise_38` 保留为禁用引用）。

11.22.0 全量覆盖 56 套挂件、75 个源场景、80 份动画、151 个粒子组件、125 个精灵资源、94 张图集与 734 个精灵帧。活动节点输出 glTF 骨骼轨道与 `wotbTextureScroll` 材质动画；挂件在 scene `extras` 写 `ambientParticles`/`ambientSprites`，传奇涂装则按挂载部件写入 DAVA 坐标节点并沿用 `wotb.poseAnchor` 跟随炮塔或炮管。纯特效场景可独立导出；多部件挂件保留成功部件并记录 `partial`/`warnings`；尚未支持的元素（部分嵌套发射器、特定条带/网格材质组合与脚本触发）保留在 `effects/index.json`。涂装图卡预览使用 `patterns.json` 的 `opaquePreviewFile` 关联原图与 RGB 预览，前端按有效 `aniMask` 声明选择（详见 [tank-camouflage-client-re.md](tank-camouflage-client-re.md#图卡预览)）。

#### 挂件动画与车库粒子预览

同一 SC2 可有多个同名实体。`attachmentSkins` 按实际导出的蒙皮实体记录关节 UID → GLB 节点，共享 DVAF 文件可向各自骨架写入独立通道（「夜之翼」三个 `MaxScene` 各得 15 条轨道）。挂件 SC2 如有唯一由自身触发的 `TankIsShownInNewScreen` 自定义粒子启动动作，装甲预览从该动作归属的实体子树播放粒子并使用作者延时（如 `TeslaGun.sc2` 的 `FX_Hangar.sc2` 延时 7.267 秒），显式禁用状态与未还原参数保留在效果索引。[DAVA ActionComponent](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Components/ActionComponent.h)

#### 特斯拉炮状态预览与车体阴影

`TeslaGun.sc2` 的 `ActionComponent` 将 `TankIsShownInNewScreen` 连至车库特效（延时 7.267 s），`TankAliveInBattle` 连至战斗效果与 `TeslaGun_anim_Base.anim`，三个击毁事件触发 3.767 s `TeslaGun_anim_Shoot.anim`（普通击毁另重启循环炮口闪光；车库/开场/弹药架/撞毁为单次 `stopAfterNRepeats=1`），`TankDeadInBattle` 停止粒子但保留基础骨骼动画。资产索引 `states` 指向独立预览（车库 13 个固定精灵平面，战斗待机及三击毁各 159 个，其中 105 个随视角衰减，按源距离 LOD 出现）。

可播放固定粒子遵循原始距离 LOD、朝向与颜色曲线；出生窗口结束后存量粒子运行至寿命结束。客户端 `blending.slh` 模式 8 为 `BLENDING_FUSE_BLEND_ADD`（`particle-materials-fp.sl` 乘覆盖率并平滑衰减 alpha）；`randomOffsetOnStart` 仅在条带分支作纵向偏移，固定四边形使用独立的 `randomFrameOnStart`（同源层多平面共享起始帧）；`fresnel-shlick.slh` 的偏置与指数按视角与旋转后法线计算透明度；尺寸曲线区分线性与三次 Bézier；透明度支持阶跃/线性/三次曲线。客户端 `GenerateParticle`（`0xaf3ee9`）按 XYZ 保存出生角，`AppendSimpleParticles`（`0xf65150`、`0xf654d2`）在朝向基底内按 Y→X→Z 组合旋转（修复 `Lightning_1` 的 X/Y 旋转）。

车库主光位置与目标均基于车库锚点再施加逆锚点变换（修复旧展台对准车库零点致 IS-4 阴影相机偏移约 167 米的问题），接影面置于履带底面以下 2 厘米；离屏断言实测 IS-4 车体有 328 像素受炮管遮光。

#### 装甲查看器车库相机

默认使用无车库的装甲相机；切换车库后 WotbTools 采用客户端 `Data/optionsGlobal.yaml` 的 `Hangar 3D` 参数：滚轮/双指线性改变水平视野角（0.1°/px，限制 30°–64°）并换算为 Three.js 垂直 FOV；默认俯角 20.1°、目标高度 1.17 m、轨道水平半径 12.09 m、垂直比例 0.73。回到无车库恢复原相机，并保留方位角、手动距离与装甲近裁面。

#### 挂件混合与涂装反射

客户端 `blending.slh` 粒子模式 1/2/3/5/7/8 分别对应普通透明、RGB 加色、alpha 加色、相乘、预乘透明与融合加色（模式 4/6 未在该文件定义，保留于效果索引）；固定精灵与发射粒子共用混合状态。`Textured.material`、`PBR.material`、`BlinnPhongAllQualities.material` 的 `AlphaBlend` 预设导出为 glTF `BLEND`（恢复节日加特林/探照灯/`set_tesseract` 玻璃与 `set_defender_drone` 螺旋桨透明）；`Textured.material` 写 `KHR_materials_unlit`，带 `BLEND_BY_ANGLE` 的透明层沿用客户端角度衰减公式。

「缤纷」`anim_ny2022_camo_RM` 依 RG 通道取粗糙度与金属度（含粗糙度 0 的全金属纹素）。WotbTools 投影材质依 `pbr-lighting.slh` 极致档公式将反射方向限制在原几何法线正半球，并按 `pbr-fp.sl` 顺序混合切线法线（PMREM 预滤环境图）。

#### 挂件蒙皮矩阵

DAVA `SkeletonSystem` 逐级组合本地关节变换再乘 SC2 原生 `joint.invBindPose`；SC2 `Matrix4` 按列向量约定转置。设导出烘焙变换为 `M`，GLB 关节保留 `M` 父节点，逆绑定写为 `joint.invBindPose × inverse(M)`。「魂引者」车库主体与提灯各 96 根骨骼，绑定姿态与 DVAF 首帧逐矩阵最大误差 `6.98e-8` / `1.92e-7`。[DAVA SkeletonSystem](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Scene3D/Systems/SkeletonSystem.cpp#L140-L165)

SCG 顶点权重存在 0.961–1.0000001 的量化偏差（另有少量 0.5 接缝顶点），导出统一按正权重和归一后写入 `JOINTS_0`/`WEIGHTS_0`（主体 3 批次 + 提灯 1 批次全量蒙皮，不再回退为静止网格）。

#### 挂件软粒子

11.22.0 的 `softParticles` 源开关为真时，导出器随 `ambientSprites` 与 `ambientParticles` 写入 `softDepthSlope`（取 `depthDifferenceSlope`，缺省 `particle-materials-fp.sl` 声明的 `2.0`）。查看器采集当前相机场景深度，按 `1 − exp(−slope × separation²)` 衰减靠近遮挡表面的粒子强度（RGB 加色模式衰减 RGBA，其余衰减 alpha）；缺该字段旧包沿用原路径。覆盖特斯拉炮（战斗待机及三击毁各 34 平面）、Blitz MP Corps、石像鬼、魂引者、聚宝盆和猎人之月共 183 个运行时条目。

#### 挂件粒子合成

特斯拉炮 `Glow`/`Spark` 原生图集含 alpha=1 黑色边缘；`blending.slh` 声明 `src=src_alpha dst=one`。装甲查看器改用主题底色清空不透明画布（消除透明画布下粒子 alpha 盖住 CSS 底色造成的黑框；像素断言边缘恢复底色 `[25,19,4]`）。模式 8 的 `fuseBlendAddEdges` 导出为 `fuseBlendEdges`（缺省 `particle-materials-fp.sl` `[0.45, 0.55]`，特斯拉炮车库 10 平面及战斗/击毁各 18 平面使用 `[0, 1]`），运行时按该区间减小输出 alpha 并将原覆盖率乘入 RGB。

#### 涂装固定 isLong 拉伸精灵

`tools/export_attachment_particles.py` 的 `_sprite_entry` 对 `isSingle && isLong` 层按客户端 `ParticleRenderObject::AppendParticleGroup` 的 isLong 分支烘焙：长轴取发射向量（含实体与发射器实例的世界旋转），长度 `scaleVelocityBase + scaleVelocityFactor × speed`，写 `axes:"z"` + 由长轴与世界 up 构造的 `basis` 四元数，`nativeRotation` 只保留 z 滚转；速度对齐的长度落在 size.y（滚转 0°/180°）或 size.x（90°/270°）。非 0 orientation、全局力、angle3d x/y、factor 与 velocityOverLife 并存、非 90° 倍数滚转下的非单位长度均 fail-closed。相机相关的宽度滚转以 `velocity × worldUp` 固定近似（长轴精确）；固定精灵没有运行时 stretched-billboard 路径，地图/炮口的 rate 粒子仍走 `stretchVelocity`。BZT-70「无人深空」9 个场景共 70 个 isLong 面片由此从相机 billboard（1.5 长边竖直）恢复为沿车体/炮口方向的水平面片；8 个涂装 GLB 已随三个 dataset 的 `20261209-camo-islong1` 发布。

#### 挂件粒子骨骼挂点

Steam 11.22.0 `pe.attachementToJoint` 按 UID 查找直接父实体骨骼。客户端 `0xafc051–0xafc13a` 依次组合父节点、当前骨骼姿态和发射器局部矩阵，`0xafc16c–0xafc188` 在 `pe.inheritScale` 为假时将粒子缩放重置为 `[1,1,1]`。导出器将图层写入对应 glTF 骨骼节点 `extras` 并保留局部挂点位置（修正特斯拉炮 `Tesla_anim` 下 6 个发射器绑定 `node-TeslaGun_Anim2` 的 24 个平面，中心距挂点原点由 28.34–28.80 m 回归静止绑定姿态 0.54–0.68 m）。

#### 特斯拉炮网格粒子

Steam 11.22.0 `TeslaGun.sc2` 在 `TankAliveInBattle` 分支使用 `Glow_sphere_battle`、`Glow_cylinder_battle` 及 8 个 `Glow_3_battle` 发射器（SCG 264/267/318/319，共 20 个网格层），写入 `ambientMeshParticles`。网格变换按 `MeshParticlesGroupIterator::GetCurrentTransform` 使用 Y 朝向的 `(Z, X, Y)` 基底并在粒子旋转前应用作者枢轴；充能按三次曲线增亮，随后按源事件切换持续发光。`mesh-particle-materials` 用原贴图 UV、背面剔除与深度测试，模式 8 用 `One / OneMinusSrcAlpha`。WotbTools 无车库默认播放战斗待机、有车库默认车库分支，手动状态优先。4 个读取 `vehicle_speed` 的闪光层保留于效果索引。短时 `Lightning` 在可证的单次窗口输出[成对发射曲线](attachment-action-queue.md#有限发射曲线与风场)，需消费端支持后再启用新包。

#### 特斯拉炮固定精灵方向

Steam 11.22.0 `AppendSimpleParticles` 从 `0xf654d2` 调用基底计算：固定方向 X/Y/Z 分别以 `(Y,Z)`、`(X,Z)`、`(Y,X)` 作前两列、第三列取叉乘（网格粒子使用另一顺序）。固定精灵在裁切后 UV 位置计算 `((0.5−u+px/2)×width, (0.5−v−py/2)×height)` 再应用作者旋转与实体方向（如 −90° Z 旋、`0.55×0.80`、枢轴 `(0,0.75)` 的 Z 朝向首末角点 `(0.275,−0.1,0)` / `(−0.275,0.7,0)`）。

固定精灵及网格粒子写入 `sortOrigin`（与图层同父节点坐标空间记录发射器实体原点），按 DAVA 透明批次到发射器原点的毫米精度距离由远及近排序并保留画家优先级，解决枢轴偏移后模式 8 青色圆柱反遮电弧的问题。[DAVA RenderBatchArray](https://github.com/the-tuxedo-cat/dava.engine/blob/31625a6ae5f66c372089cbc436ed850102366154/Sources/Internal/Render/Highlevel/RenderBatchArray.cpp)

#### 其余挂件粒子覆盖

11.22.0 源档案含 56 套挂件、75 个部件场景与 151 个粒子组件，以下 6 套挂件接入专项图层/状态：

| 挂件 | 接入的图层或状态 |
| --- | --- |
| 激光炮 | 四个原生定向精灵（两面激光 + 两层光晕），保留 >8 键阶跃透明度、同刻跳变及独立尺寸曲线 |
| Blitz mau5 | 五个静止网格层（闪电底光、眼睛动画与闪光、口部动画），眼睛动画与遮罩 7 帧同索引采样 |
| 雪人 Tanky | 帽子原生网格及循环亮度曲线 |
| 魂引者 | 独立提灯按 `TankAliveInBattle` 切换动作进入已声明状态，新增 3 个速率层 |
| 评级指示器 | 按 `VehicleHasNoLeague` 进入无联赛状态，加载模型与 33 键透明度投影；关闭遮罩/噪声时附属 UV 标记不生效 |
| 聚宝盆 | 三组共 6 层短时火星，保留出生窗口与长阶跃透明度（源 Drag/Wind/Gravity 组合待逐帧复现） |

未接入的嵌套发射器（石像鬼/MG 08/聚宝盆）、流图网格/天气（猎人之月）、移动闪电/滚动点阵与其它联赛事件保留在原始效果索引。

#### 挂件事件与运动网格

11.22.0（Steam `11.22.0.1379_7407169`）挂件导出器从 SC2 `ActionComponent` 识别进场、用户事件、状态切换及粒子启停；目标 `->` 逐级解析，短名称要求唯一匹配；有限动作带 `repeatCount`，速率层带实际出生区间。挂件发射向量基底在渲染端与实体基底组合，环形/球形冲击波用源径向或水平速度模式（地图沿用已组合基底）。

短时运动网格读取原始 SCG、点发射器方向与圆锥、逐粒子寿命/旋转、尺寸曲线及世界无限范围重力与阻力，按固定 60 Hz 离线积分、运行时按预览时钟插值，旋转顺序与缩放位置遵循 11.22.0 网格粒子矩阵（雪炮命中 1 雪球、MG 08 开火 6 弹壳、聚宝盆 10 金币）。

#### 表情符号灯与魂引者

表情符号灯 `EmoProjector.sc2` 两块投影绑在 `node-anim_rotator` 上，图集帧率字段为 1、序列帧由 `animSpeedOverLife` 乘数推进（积分保留同刻双键与近 16 倍速率跳变）；车库在 0/4/8/12 s 依次触发、每 20 s 循环，战斗待机仅投影、命中等事件播放 ~1.33 s 骨骼动作。

魂引者 `set_ghost.sc2` 仅车库播放 26.8 s 入场动作后关闭；战斗使用独立 `set_ghost_lamp.sc2`，击毁播放单次 4.02 s 灯架动作并于第 1 s 启动闪光/光晕。`pe.startFromTime` 为预模拟时间（灯烟 5 s、常驻光晕 0.5 s）；车库灯芯绑灯骨骼按网格粒子双相位采样扭曲底图；车库主体重名 `PermanentGlow2` 与无目标 `PermanentGlow3` 保留为覆盖缺口。

#### 挂件运行时扩展

- **火焰鱼叉**（`Flametharpoon.sc2`）：2 层火焰（方向位掩码绘 3 个固定方向平面）+ 1 层烟，60 Hz 积分（简化外力/世界阻力与重力/横纵尺寸/旋转/视角透明度）；未显式给发射角的圆/球发射器按完整圆周/方位角采样。
- **评级指示器 / Blitz mau5**：无联赛分支含 2 层主投影与 4 层同帧 16 帧颜色/遮罩/噪声/法线顶点位移图集。Steam 11.22.0 标量求值器 `0x8c92bf` 对编码 3 的中心与随机区间宽度分别线性插值，再在中心两侧各半区间采样（宽均为 0 时固定为中心）；单粒子层跳过连续发射率随机变化。联赛分支需段位上下文，不入无联赛菜单。
- **超立方体 / 雪人 Tanky / 魂引者黑环 / 聚宝盆**：超立方体击毁 0 s 切击毁方块、4 s 恢复待机（同动画文件驱动多骨架按触发时间拆轨共享解码源）；Tanky 击毁 1.38 s 发射雪花、2.5 s 恢复，受击 1.7 s 发光、3.4 s 恢复；魂引者独立提灯黑环保留 3 网格层（每层 2 发射粒子，带滚动遮罩/流图/软深度）；聚宝盆三叶草 18 精灵随有限父轨迹。
- **11.22 75 场景全覆盖现状**：19 套挂件 101 个可选状态中 28 个仍标部分覆盖（3 场景未支持子发射器、3 场景未支持网格、1 网格材质组合、1 场景雾条带，零导出错误）。

#### 魂引者条带

Steam 11.22.0 `0xb0ebc0` 读父发射器变换，`0xb10320` 按 `stripeVertexSpawnStep` 插入条带节点，`0xb10c50` 更新头部变换、旧节点按寿命与速度留尾迹，双端淡出读 `stripeFadeDistanceFromFront`/`stripeFadeDistanceFromBack`；查看器保留贴图、UV 滚动、透视映射、宽/色曲线、LOD 及 `depthDifferenceSlope=4` 场景深度衰减。`0xf67458–0xf67547` 将低 U 置相机基向量正侧，横向滚动直接加图集端点、非零纵向偏移再叠 V 滚动；顶点色按 `0xa1abf0` 截断到 8 位后插值。

常驻灵魂由球面父粒子驱动，风力用客户端 59×59 双倍频 Perlin 表（含湍流、阻力与随机目标点引力），60 Hz 可重现积分。击毁 `LampSouls` 在源提灯骨架找不到 `node-Lamp1:joint1_M`，原生 `0xafc0c6–0xafc162` 跳过骨骼覆盖改用发射器实体变换；导出器区分源 UID 缺失（允许回退）与已存在骨骼导出失败（继续报缺口）。战斗与车库条带均为局部深度软化，无整屏虚化。

#### 百变魔术箱

11.22.0 `EmoBox.sc2` 含 6 段 DVAF 动画（1 段盒盖 + 5 段由 `ActionComponent` 选择：开战手掌、命中拳套、未击穿/跳弹鸭子、受击旗子、击毁/弹药架/撞毁皇冠；车库 0.05/3/6 s 依次弹出手掌/鸭子/皇冠，每段 ~2.517 s）。导出器用各 `MotionComponent` 首帧初始化关节，运行时停止动作（`repeats: 0`）退回收起姿势，道具网格仅在对应动作期间绘制，沿用原 `joint.invBindPose`。源 `EmoBox_Spring_mtr` 启用 `AMBIENT_ATTENUATION_BOX`，导出保留材质参数及蒙皮前模型局部顶点 `_WOTB_AMBIENT_LOCAL`，WotbTools 按 `pbr-fp.sl` / `pbr-lighting.slh` 盒体公式衰减间接漫反射与镜面反射。

#### 涂装相位（phase.json）

`glb/<tank_id>/phase.json`（`tools/export_tank_camo_phase.py`）：`{schema:1, batches:{<部件节点名>:[a,b,c,d]}}`——把导出批次顶点 Y 还原到客户端波函数读取的变换前空间（`nativeY = a·x + b·y + c·z + d`）。生成时对每辆车以 `capture_phase=True` 重导并与包内 `model.glb` **逐字节比对**，一致才写；批次节点在 GLB 内均名 `0000`，故按父部件节点名索引（同部件共享烘焙矩阵、逐车唯一）。线上 `11.22.0` 覆盖 740/742（`19217`/`20497` 保持无文件，前端 fail-closed 禁用脉冲），`11.21.0_1` 全覆盖 739/739（其中 19537 复用 11.22.0 验证过的同字节模型行）。

#### 涂装原生动画流与定时可见性

`tools/export_attachment_flow.py`、`tools/export_attachment_particles.py` 与 `tools/attachment_preview_actions.py` 补齐涂装/挂件状态预览的客户端原生流图与状态切换语义：Steam 11.22.0.1379 动作跳表（`0xb7b604`）将类型 8 与 9 同派发至 `0xb7bcbe`→`0xdc8cb0`（`StateSwitcherComponent`）；原生动画流（`0xb0e309`）按 albedo 帧计数推进独立 flowmap/遮罩矩形表并烘焙为 `ambientMeshParticles[].nativeAtlas`（9 通道逐帧键、`step=1/60`、`flowOffset`）；定时 `StateSwitcher` 切换输出 `wotbAttachmentVisibility` 轨道，固定精灵支持循环窗口、多轴拆分、长曲线与 flow/noise/mask，诊断 `model.json` 的 `sourceEntity` 改记序号以消除跨进程字节漂移。完整导出与发布统计见 [tank-camouflage-client-re.md#涂装预设的状态动画](tank-camouflage-client-re.md#涂装预设的状态动画) 与 [数据存量 §2.1](data-inventory.md#21-alibaba-asset-origin数据面主力)。

#### 回放坦克射击和炮管后坐

- `Data/3d/Tanks/Parameters/<nation>/<stem>.yaml` 的 `gunRecoil.<gun_NN>` 提供 `enabled`、`distance`（米）、`durationBackward` 与 `durationForward`（秒）。客户端 `GunRecoilSystem::OnShoot` 清零计时器（Steam 11.22.0 `wotblitz.exe` RVA `0x421cee`），`0x422d3f–0x422de9` 对相同炮管的两阶段相位取正弦。每发按照回放 `t_fire` 和场上实体号重启。原样保存作者显式写入的零距离。
- 逐车 XML 和共享炮定义按内联优先解析 `<effects>`。`XML/gun_effects.yaml` 的 `effect` 指向客户端 SC2。查表使用车辆 ID 与炮塔、炮模块的局部 ID，`_mb` 独立方案保留，`customDefaultEffect` 保留资源链接。模型里 `HP_gunFire_NN` 的渲染包围盒中心用于同名 `gun_NN` 的炮口定位，和原生 `0x3444d8–0x3445a0` 查找、变换及中心计算相同。
- `tools/export_replay_gun_effects.py` 写 `data/replay_gun_effects/`，`scripts/export_asset_pack.py` 登记到 `gun-effects/`。`index.json` schema 1 的 `vehicles` 表存 `guns[炮塔局部ID:炮局部ID]`、`recoil[gun_NN]` 三元组和 `muzzles[gun_NN]` 坐标。`effects` 表按客户端标签引用独立 GLB。GLB 场景 extras 中的 `ambientParticles` 复用场景粒子契约，`gunEffectEnd` 控制有效期，`gunEffectComplete` 决定通用炮口效果是否回退。透明烟层复用场景粒子软深度。短特效以 DAVA 高性能档的时间倍率 1，有限粒子按已有 60 Hz 回放策略重建。
- 后坐的运行时范围只取精确 `gun_NN`（火炮本体）；`gun_NN_mask` 是炮盾，只跟炮塔和俯仰，不随制退/复进平移；`gun_NN_nc`、`gun_NN_obves`、`gun_NN_mask_cap*` 等节点是两者的子级，按场景层级自然跟随。`ParticleRenderObject.cpp` 的 `isLong` 分支用`速度 × 相机方向`重建四边形基底，面向位掩码不参与选择，因此作者写 `particleOrientation: 0` 的长粒子仍是一张拉伸四边形（Oth50_STT 的 `MuzzleFlash`/`Glow`）。带拖曳的拉伸火星同时导出 `constantForces`（drag）和 `stretchVelocity`，着色器按积分后的速度决定拉伸方向。风力的常量 `turbulenceLine` 与 `windTurbulenceFrequency` 进入 `frequencyWinds`，运行时用同一 59×59 噪声表的三轴值做位移或速度方向扰动；曲线型湍流仍未支持。
- **线上发布与收录口径**：索引收录 738 辆的 1,557 个炮塔／炮配置与 1,667 个炮口，709 辆的 1,345 条后坐记录，以及 19 个 GLB 的 105 条粒子层（`gun-effects/` 20 件共 49,438,509 字节）。此前先后以 `11.22.0-20261205-shot-effects1`（`standard2` + 20 件 `gun-effects/`）与 `11.22.0-20261206-map-shot-effects1`（叠加 24 个 `map/*/scenery.glb` 708,799,260 字节，18,500 件 / 15,705,414,943 字节，digest `sha256:0415cc40…`）发布，并已于 2026-12-07 随三个 `11.22.0{,_1,_2}-20261207-native-flow1` release 覆盖全部 11.22 通道（full verify 与公网回读 PASS，详表见 [数据存量 §2.1](data-inventory.md#21-alibaba-asset-origin数据面主力)）。完整本地候选 `11.22.0-20261205-map-and-tank-shot-effects-local-r3`（16,992 件）中的旧基座索引与模型差异未覆盖线上；相关路径、残余缺口和验收用例见 [差异报告](replay-effects-diff-11.22.0.md)。

### 5.7 客户端小地图（`map/<key>/mini.webp`）——**已退出地面链路**（2026-10-16 裁定：以 ±300 为准）

`src/wargaming/map_assets.rs` 把小地图 DVPL **原样**写成 `data/cache/maps/<space>.minimap.webp`
（`MiniMapSmall@2x` 优先），`scripts/export_asset_pack.py` 再拷成包内 `map/<key>/mini.webp`。

**实测（2026-10-16，36 张）**：把 `mini.webp` 与同图 `ground.webp`（±300 全幅渲染）对齐，36/36 都
**不落在 600 m 方框上**——小地图内容需要**放大约 3%–7%** 才能与契约全幅对齐（canal/himmelsdorf/
malinovka/mountain 聚在 0.962–0.968 ≈ 覆盖 620 m；medvedkovo 0.926），且外围"均匀带"只有 0–3 px
⇒ 多出来的**不是边框，是真实内容**（水面/场景可以超出 Landscape 的 ±300 框；canal 湖面在
`ground.webp` 里被切在画面外、在小地图里完整闭合）。**即：Landscape `worldBounds = ±300` 是地形框，
不等于客户端 HUD 小地图的覆盖范围。**

**处置（用户裁定，路线 B：以 ±300 为准，外圈不呈现）**：3D 地面贴图**四档统一改用契约化的
`ground.webp`**（`frontend/src/scene/playbackScene.js` 不再按画质档选 `res=mini`；`map-mini`
路由已从 `replaySource.js` 移除；守卫见 WotbTools `playbackScene.test.js`「地面贴图四档统一用
契约化的 `map`」）。历史影响：最低档曾把约 620 m 的小地图按 600 m 铺，内容被压缩约 3% 且圈外内容
摊进边界；2D 底图一直只有 ±300 框 ⇒ 低档 3D 与 2D 对不上（2026-10-16 用户报障）。

**仍在包内的 `mini.webp`**：保留（资产面 `res=mini` 与 `map_minimap_response` 的"提取缓存 → 客户端
随取随解 → 高清底图兜底"链未动），但**没有运行时消费方**；若要省包体（36 张合计约 3.6 MiB）可整体
下线提取与打包，属独立决定。**不要**按像素测量值给 `data/maps/<key>.json` 填逐图 `size_m`
（AGENTS.md：不做测量驱动的逐项决策；无权威判据时 fail closed 并上报）——若将来要走"呈现外圈"的
路线 A，须先取到客户端小地图的**权威世界框**（HUD/地图 UI 配置），再统一归一化重出。

---

### 5.8 版本变更 diff 通道（`/diffs`，2026-11-27）

**目的**：给 WotbTools 的「版本变更」页提供**相邻主线 dataset** 的语义差异，不把整包
逐字节差异直接丢给 UI。输入是两个已发布的 dataset 包（`version.json` / `manifest.json` /
`data/tank_cache.json` / `tank/*.json` / `game_data/*.json` / `research/**` / `map/**`），
不读客户端 `Data/` 源树。

**主线链是显式的**：`data/version_lineage.json` 写死每个 dataset 的前驱；工具**不猜**上一个版本（缺前驱或链断裂 fail-closed）。当前链：`11.21.0 → 11.21.0_1 → 11.22.0 → 11.22.0_1 → 11.22.0_2`。

```bash
python tools/version_diff.py \
  --lineage data/version_lineage.json \
  --datasets-root release/datasets \
  --out release/diffs --all --strict
```

**输出布局**（`schema: 1`）：

```text
release/diffs/index.json
release/diffs/<from>__<to>/<fromRelease>__<toRelease>/
  meta.json          # tool/toolVersion/generated/pipelineChanged
  summary.json       # counts + 逐车/逐图卡片 + modelOnly + unresolved
  tanks/<tankId>.json
  maps/<mapId>.json
  items.json
```

`index.json.pairs[]` 同时带 `from/to` 的 `dataset/label/release/gameVersion/variant/
tankCount/contentDigest/manifestSha256/manifestGenerated/upstreamCommit/worktreeDirty`
与 `path`、聚合 `counts`。地图行（2026-11-28 additive）带**实例计数**：`scenery`（scenery.glb
带 mesh 节点数 = 导出器逐实例契约，节点名 = 来源 sc2 物件名；按名字多重集给出逐名
added/removed）与 `grass`（grass.bin 每实例 12 字节），UI 据此展示"场景物件/草地实例多了还是少了"。前端只依赖 `path` 与两边 `release`；页面会回读
`<origin>/v/<id>/version.json` 校验 release，不一致时告警（防止旧 diff 冒充新包）。
`summary.json.tanks[]` 与 `modelOnly[]` 每行带 `premium`/`collector`
（照抄 `tank_cache` 的 `is_premium`/`is_collector`，2026-11-27 additive；只用于前端
百科同款车名配色，diff 语义不读它）。

**并驾齐驱系数（2026-12-08 additive）**：diff 读取两侧包内 `data/equalizer.json`
（该 dataset 的客户端原生五系数；旧包没有 sidecar 时回退 `tank_cache` 内嵌 `equalizer`）。
两侧都有表时输出 `summary.equalizer[]`：每行 `{id,name,tier,nation,type,premium,collector,
factors:{health|penetration|module_health|damage|armor:{old,new}},detail}`；逐车详情同时带
`equalizer.<factor>` 变化（category `equalizer`）。`summary.equalizerMeta={comparable,from,to}`
记录来源（`data/equalizer.json` / `data/tank_cache.json`）、`clientVersion`、`datasetId` 与
sha256。任一侧没有该版本系数表（预览服/旧包）时 `comparable=false` 且不输出行——**不得**
把缺表当成整表新增或用 1 补齐。实测 `11.21.0_1 → 11.22.0` 仅 Matilda 装甲 3.64→3.1、
Lorraine 120 Alby 1.18→1.15。

**语义配对（唯一权威，禁按样本统计分类）**：

- 坦克按 `tank_id`；新增/移除是真实增删。
- 配置按 `(turret_local, gun_local)`：`tank/*.json` 的 `turret_name` 为空，名字只作
  显示与回退；同键重复 fail-closed（进 `unpaired`，`--strict` 失败）。
- 弹种按 `type`（AP/APCR/HE/…），发动机按名字。
- 研发模块按 `(category, name_en, level)`；`unlock` 的 stem 先解析成显示名，避免 11.22
  客户端批量重命名引擎 stem（`Maybach_HL_*_N`）造成假变更。科技树 `sourceModule` 同法解析。
- 地图按仓库 `map_index.json` 的 `space` 聚合，**不按 `variantKey`**：11.22 的变体目录
  把 `variantKey` 写成自身，43 个目录会被误判成 7 张新图；真实图数是 36 space。
- destructibles 逐实例比较 `collision.health`、`type.health`、`collision_type`、原型
  文件/段、名称与位置；把「厚度/生命值变化」与 `CollisionVolume` 改名分开计数。
- 内部 ID（`shell_global_ids`、`localId`、`stem`、`gameVersion`）不参与语义比较。

**输出分桶**（避免把导出器世代变化当成玩法改动）：

- `changes`：真实参数/结构变化（按 `category` 分 firepower/mobility/survivability/armor/
  research/geometry/identity）。
- `schema`：只在单侧出现的字段，按**字段路径聚合**计数（`mechanics:187`、
  `stats.clip:249`、`skills.effects.lobbyIcon:20`），提示消费方 schema 升级，不逐车展开。
- `modelOnly`：模型或碰撞 GLB 变化，且无逐车参数差异。自比较器 0.2.3 起，只有模型字段增删的车辆也进入这个列表，可按车辆汇总模型改动。原字段仍计入 `schema`。
- `technicalOnly`：只有内部 ID/时间戳类差异的车辆数。
- `presentation`：`tank_images`（含 2x）、`map2d`、`cover`、`ground` 等展示层重生成。
- `artifacts`：模型 / 悬挂 / 履带变化，及 `data/` 新增/删除文件。
- `items`：consumables/provisions/devices/skills/camouflage 的逐项增删改 + schema，
  科技树节点/边单独计数。
- `unresolved`：未能配对的引用；非空时 `--strict` 失败，不允许静默丢弃。

**现行比较契约（比较器 0.2.1）**：

- **炮管耐久与配置覆盖**：`export_research_loadout.py` 将逐炮 `<maxHealth>` 导为 `turrets[].guns[].stats.maxHealth`（内联覆盖共享、同层取末项）。比较器输出 `research.gun:<炮塔>/<炮名>:<等级>.stats.maxHealth`（类别 `survivability`；单侧导出时缺值侧为 `null`），并在 `summary.gunHealth[]` 提供 `id/name/tier/nation/type/turret/gun/old/new/detail`；仅配对配置数值变化亦生成坦克条目；概要装甲按 `TankResolver::ArmorData` 扁平字段映射为 `armor.hull.sides` 等路径；客户端标签 `no_voiceover` 属语音元数据，在研发差异中统一排除（物品适用条件仍读原标签）。
- **模块同源去重（0.2.1）**：两侧解析到同一模块时变更行携带 `moduleKey.{turretLocal, gunLocal}`，前端按 binary32 精度对已知同源字段去重；俯仰角按炮塔/火炮局部 ID 与同一边界去重，车体重量对应 `configs[].weight`，发动机功率/起火率按显示名解析。
- **逐车装配与物品详情**：结合 `research/modules` 与物品目录计算每车可装配集合（`common`、`isAbility`、`vehicleFilter` 块内 AND / 块间 OR / 排除优先、`clip` 标志、装备预设），按 stem 匹配输出 `loadout.<consumables|provisions|devices>.<stem>`（含 `icon`）及 `loadout.{consumableSlots,provisionSlots}`（类别 `loadout`）。`summary.json.itemChanges` 展开消耗品/补给字段与单子句集合差 `vehicles.{added,removed}`。
- **外观域契约（涂装 / 挂件 / 车库 / 语音）**：
  - 挂载键 = **`模块/槽位`**（如 `turret_01/SlotType1`、`turret_02/SlotType1`；同模块同槽位重复仍 fail-closed，修复同名槽位挂多模块时的误报）；挂件 placement 的 `partial`/`error` 进入快照。
  - 涂装 `tiles`：按导出器同一语义递归收集 `texture|colorMap|normalMap|rmMap`（含 `Gun/Turret/Mask` 后缀），经 `patterns.json` 逻辑键 → 文件 → manifest sha256（缺失绑定 fail-closed）。
  - 车库语义字段白名单：`identity`、`default`（对比 `index.default`）、`layout`、`lighting`、`missingTextures`、`environment`、`scene`；派生缩略图 `preview` 不参与差异判断，仅转为 `item.icon` 展示。
  - `appearanceResources`：涂装 `patterns`/`masks` 资源表（逻辑键 → 内容哈希）的 added/removed/changed 写入 `items.json` 与 `summary.json`。
  - `APPEARANCE_VALUE_FIELDS` 白名单：小字段写 old/new；挂载矩阵、effects 场景图等大结构只报字段变化。
  - 单侧缺基线：`appearanceAvailability[label] = {from, to}` 为 false 时该类不计增删，`diff_appearance` 返回 4 元组。
  - 逐车外观归属：`summary.itemChanges` 附展示元数据（不入差）与字符串数组 `affectedVehicles[]`（按 `vehicles.{added,removed}` 标方向；`vehicleScoped` 标识缺共同受影响车辆行）；外观按物品分组展示、不为单车创建外观卡，并保留 `appearanceTanks`。
  - 挂件 `effects`（0.2.1）：仅比较两版共同归档的客户端原始 SC2/SCG/动画/粒子精灵清单哈希，排除共享材质依赖、展示 GLB、解析场景 JSON、预览状态与单侧覆盖；缺双侧来源不判定差异。
  - 多场景涂装/挂件状态：runtime `presets[tankId].preview.states[state].scene`（及挂件同契约、随机外观 `variantScenes`）比较发布清单 SHA-256 与场景索引（字段 `previewStates`），兼容历史 `states[state].file`（契约见 [tank-camouflage-client-re.md](tank-camouflage-client-re.md#涂装预设的状态动画)）。
- **其他 GLB 共享**：地图/车库导出器在同一 GLB 内按语义角色与确切字节复用缓冲视图；车辆导出器 `--embed-track-damage` 将断带作为附加场景复用资源并写 `wotbTrackDamageScene`（`null` 表示客户端无断带，缺键旧包兼容 `track_damage.glb`）；相位验算按 GLB 声明匹配导出方式。回归单测 `tools/test_version_diff.py`。

**已发布基线实测**：`11.21.0→11.21.0_1` 仅 +1（Relic D3），0 语义变化（Rinoceronte 仅模型）；`11.21.0_1→11.22.0` 经炮管耐久/装配/语音过滤后的真实版本对为 +3 / −0 / ~16（物品消耗品 4、补给 9、unresolved 0；对比 BlitzInfo 11.22 仅 Equalizer 模式系数无双版常规数据源）；`11.22.0→11.22.0_1` 含炮管耐久、Vickers Light 车模、涂装/语音与节日车库变更，0 条挂件效果行。

#### 本地资产伺服

`scripts/serve_asset_pack.mjs` 打开资产成功后才返回 HTTP 200（缺文件 404、权限错误 403、其他读取错误 500；传输中断只终止当前响应）。**第 4 个位置参数**是 diffs 根目录（默认 `release/diffs`；完整签名 `[port] [packDir] [datasetsDir] [diffsDir]`），路径 `/diffs/...` 与 `/v/<id>/...` 共用同一 origin：

```bash
node scripts/serve_asset_pack.mjs 8129 release/asset_pack release/datasets release/diffs
# WotbTools: ?assets=http://127.0.0.1:8129&view=agent-version-diff
```

**静态 `/diffs` 发布约束**：`/diffs` 不属于 dataset manifest，也不进对象库 release 树。发布到 `https://assets.wotbtools.com` 须满足：

1. 两边 dataset 的 release 已上线且不可变；
2. diff 目录名含两边 release id，整棵树按该 pair 不可变，**禁止原地改写**；
3. 页面 release 校验通过（`/v/<id>/version.json` 的 `release` 与 `index.json` 一致）；
4. 旧 pair 保留回滚，不做「只保留最新」清理；
5. 先落地不可变版本对目录，再原子更新 `index.json`。生产 Caddy 独立路由由 [WotbTools #1127](https://github.com/A158Coke/WotbTools/pull/1127) 部署（索引 60 s 重新验证，版本对文件 300 s）。

**客户端本地比较（2026-12-10 起）**。资产 origin 的 `/versions.json` 列出可选版本和发布身份，
`/v/<id>/{version,manifest}.json` 提供逐版本清单。WotbTools 版本变更页不再请求服务端：它把本仓
固定提交的 `tools/version_diff.py`（`frontend/src/version-compare/engine/source.json` 记录
repo/ref 与逐文件 sha256）打包进浏览器 Worker（Pyodide），读取两端清单和按需文件、核对
`dataset_id`、release、manifest SHA-256 与内容摘要后，按选定方向计算摘要、逐车与物品差异；
地图明细在打开地图时计算。允许 active/deprecated 正式版和超测版组合；版本身份不一致时页面
报错并重新读取版本目录。

Agent 仓不再提供 `/compare/v1/` 即时比较服务：`tools/serve_version_compare.py` 已移除，
`scripts/serve_asset_pack.mjs` 也不再反代该前缀（本地资产服务对 `/compare/v1/` 返回 404，
WotbTools 门禁 `browser-version-compare-compute.mjs` 明确断言 404/410）。旧客户端仍用上述
相邻版静态 `/diffs`。

本地启动示例从 Agent 仓根目录运行：

```sh
node scripts/serve_asset_pack.mjs 8123
```

比较器读取导出的资产包，`Data/` 源树和几何级差异由其他工具处理。WotbTools 负责页面与预览窗口。

---

## 六、许可

从游戏文件提取的数据（装甲数值、模型、图标）版权归 Wargaming，README 已有声明。
解除 BlitzKit 依赖只把来源从"第三方整理"换成"第一手提取"，**不改变权属**。

## 地形高度图布局与提取链（`terrainLayout` 2）

高度图自客户端 `3d/Maps/<space>/landscape/` 下唯一 `*heightmap*.dvpl` 提取（`fetch-terrain`
命令；size/tile 非 512/16 一律拒绝），经 `parse_heightmap` 两步：tile 块重排（块行主序 →
行主序）+ **corner 口径列镜像** `out[c] = grid[min(size−c, size−1)]`——引擎顶点 k 在游戏
x = min + k/size·span（`Heightmap::GetPoint` / `tilemask-vp.sl` 同口径），场景 x = −游戏 x
⇒ 输出列 c 的位置 (c/n−0.5)·span 对应源列 n−c，c=0 夹取到源列 n−1；源列 0（场景 +x 包围盒
边缘、可玩区之外）整列丢弃（n 列表示不下 n+1 个顶点）。产物 = u16 LE 行主序（行 0=南），
以 `map/<key>/terrain.u16.bin` 进包，配 `terrain.json`（`X-Terrain-Meta` 头的 sidecar 化，
写 **`terrainLayout: 2`** 与 **`terrainBinSha256`**——bin 的逐文件 sha256，与 manifest 同源：
`terrain.json`（no-cache）与 bin（max-age=3600）是两个独立请求，发布切换期可能错配
（旧 JSON+新 bin = 双重补正、新 JSON+缓存旧 bin = 漏补正），前端按该 hash 对 bin 的
URL 做缓存破坏即可保证配对；服务端 `/api/playback/terrain` 同链伺服（bin 与
X-Terrain-Meta 同响应返回，天然配对，无需该字段）。

- **缓存自描述**：`data/cache/terrain/{key}.hm.c2.u16.bin`（文件名带布局）。打包器仅无 c2
  时兜底打包且**不写布局标记**（消费端读不到 `terrainLayout` 会 fail-closed 回退 2D——
  必须重跑 `fetch-terrain --force`；不再按旧布局猜）；服务端不再伺服旧名（视作未命中走
  实时提取重写）；`fetch-terrain` 成功写入 c2 后清除旧名。
- **标记必须与字节一致**：消费端（WotbTools `terrainMesh.js`）要求
  `size`/`terrainLayout`/`zmin`/`zmax`/`span` 齐全；`terrainLayout: 2` 原样使用，
  `terrainLayout: 1` 仅作显式旧布局平移一列；缺字段/未知布局 fail-closed 回退 2D——
  不再按缺省 `layout=1`/`zmax=100` 解码（那会把 layout 2 的 bin 平移一列、高度缩放错）。
  `worldBounds` 必须是居中正方形（当前消费口径）；2026-10-18 对 36 张 `terrain.json`
  实测全部 `[-300,300]²`、`terrainLayout: 2`、0 违反。json/bin 两个请求的 HTTP 缓存错配
  窗口（见上）由前端按 `terrainBinSha256` 配对根除；有 sha 但无 WebCrypto 时也 fail-closed。
  **blitzinfo 的 `landscape.crop`/`m` 不在本仓契约内**：当前高度场按 `worldBounds` 全幅
  解释；若未来客户端数据出现非恒等 crop/矩阵，需先补契约字段与测试，不能按字段名直接猜。
- 手动覆盖 `data/maps/<key>.heightmap.u16.bin` 的契约 = corner 口径镜像数据（即
  `parse_heightmap` 的输出格式）。
- 重导链：`fetch-terrain --force` → `export_asset_pack.py` → `composite_overhead`（重导会
  覆写 overhead 烘焙地面，必须重烘——见 §5.5 世代硬约束）→ `--refresh-manifest` → 按
  [asset-publishing.md](asset-publishing.md) 发布到 Alibaba origin 的新 release；
  地形件 ~512 KB/图 × 36 图，模型/地面纹理/场景 GLB 不受影响。
- 防回归注：包内地图地形不附带任何客户端之外的派生附加数据（历史上曾试验的让位掩码 `cover.u16.bin` 与贴地结构脚印 `structs.u8.bin` 已全部撤销，打包器自动清理旧字段），地形渲染严格对齐纯客户端高度场与三判据 LOD。
