# 文档索引

> 项目总入口始终是根目录 [README.md](../README.md)。
> **本页仅承载文档地图、发行表与当前权威状态快照，禁止追加按日流水账**；过程记录与逐次发布流水查
> `git log`，产品前端变更日志归属 [WotbTools](https://github.com/A158Coke/WotbTools)。

## 文档地图

### 入口、规范与架构

| 文档 | 定位 |
|---|---|
| [README.md](../README.md) | 项目总入口：定位、能力总览、与 WotbTools 的分工与仓库结构 |
| [AGENTS.md](../AGENTS.md) | 仓库协作红线：禁统计启发式、发布策略、CI 守则、前端归属与资产发布纪律 |
| [docs/architecture-debt.md](architecture-debt.md) | 架构债总表：已完成的结构拆分与实存 Rust 残余债清单 |

### 回放协议、逆向与切面契约

| 文档 | 定位 |
|---|---|
| [docs/回放与射击逆向总集.md](回放与射击逆向总集.md) | 射击/回放逆向**唯一权威参考**（协议段字节布局、客户端架构、弹道/命中、WI 对照、遗留未定项） |
| [docs/replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) | **回放契约 v2**：争霸基地/点数、type39、独立炮塔、复活轨道等 additive 切面契约与门禁 |
| [docs/replay-chat-events.md](replay-chat-events.md) | 聊天域、快捷标记与模块损伤/自动维修进度证据链与契约（0x2f / 0x2b / 0x12 / 0x2e / method19 / method38） |
| [docs/author-initial-position.md](author-initial-position.md) | `parseAuthorInitialPosition`（v0.4.15）轻量初始世界位姿契约与 fail-closed 边界 |
| [docs/recorder-camera.md](recorder-camera.md) | `parseRecorderCamera`（v0.4.21）录像者相机 DTO、结构校验与抽稀容差契约 |
| [docs/wotbtools-cross-reference.md](wotbtools-cross-reference.md) | 与 WotbTools 逆向结论逐条裁决（采纳/驳回/互证）及跨仓字段协作清单 |

### 数据面、解耦与发布运维

| 文档 | 定位 |
|---|---|
| [docs/data-inventory.md](data-inventory.md) | **运行数据总账**：11+1 项数据来源与完成度、线上 dataset/release 清单与包统计、工具索引 |
| [docs/game-data-sources.md](game-data-sources.md) | **数据来源与管线权威表**：客户端提取规则、间隙甲、DVPL/DLC、地图派生、UI/音效/机制、版本比对与发布链 |
| [docs/asset-publishing.md](asset-publishing.md) | **客户端数据导出与发布 runbook**：冻结快照、完整候选包、派生顺序、overlay 增量、公网回读与回滚 |
| [docs/asset-store.md](asset-store.md) | **资产内容寻址对象库**：不可变 release + 硬链接去重、`import/materialize/adopt/gc/verify` 与备份契约 |
| [docs/decoupling-status.md](decoupling-status.md) | BlitzKit → 客户端自产解耦现状、已定案口径（C1–C4）、封面图命名域与 BK 不可复刻基线 |
| [data/tank_image_overrides/README.md](../data/tank_image_overrides/README.md) | XI 级预览车审定封面清单、Three.js/Playwright 复现渲染命令与增量覆盖门禁 |

### 客户端模型、外观、地图与研发逆向

| 文档 | 定位 |
|---|---|
| [docs/local-model-export.md](local-model-export.md) | 坦克 GLB 本机自产管线实现铁律、PBR 贴图语义与通道搬迁、与 BK 逐维度对照 |
| [docs/tank-suspension-client-re.md](tank-suspension-client-re.md) | 客户端坦克悬挂与履带逆向：节点绑定、`wheels`/`physicalWheels` 数据面与反汇编求解公式 |
| [docs/tank-camouflage-client-re.md](tank-camouflage-client-re.md) | 坦克涂装与挂件客户端字段、库存排序、动态投影 mipmap、状态动画单 GLB 与导出契约 |
| [docs/tank-garage-client-re.md](tank-garage-client-re.md) | 车库场景静态导出、坐标与相机边界、IBL/方向光光照响应与四层 PBR 分层地表 |
| [docs/client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) | 客户端研发、科技树、9 槽装备与消耗品/补给事实总集（数据契约、过滤器与已证公式） |
| [docs/map-render-align-audit.md](map-render-align-audit.md) | 地图渲染 × 客户端差异总账（36 图普查逐项状态与未落地项唯一清单） |
| [docs/replay-effects-diff-11.22.0.md](replay-effects-diff-11.22.0.md) | 11.22.0 回放特效差异报告：逐炮后坐、炮口射击粒子（`gun-effects/`）、24 图地图动效/动态雾差异与残余缺口 |

> 历史交接稿（`handoff-*.md`）、过期计划稿（`map-lighting-plan.md`、`wotbtools-research-loadout-plan.md`、
> `map-quality-enhancement-plan.md`）以及早期可行性报告与移动端计划均已收编进上述权威文档或随完工清理，
> 原文见 git 历史。

## 版本与发行（WASM / 解析核心）

- **唯一版本源**：`Cargo.toml` → `[workspace.metadata.release].version`（当前配置 **`v0.5.8`**）。
  该值变更合入 `main` 后，`.github/workflows/release.yml` 自动测试、构建并发布 `wotb-replay-wasm-v<version>.zip`。
- **消费方**：WotbTools 经 `deploy/agent/source.json` 按 tag + sha256 锁定 WASM；pin bump 须同步重生成并
  校验 AI 投影 golden（见 [AGENTS.md](../AGENTS.md)）。

| 版本 | 核心变更与契约影响 | 专题文档 |
|---|---|---|
| `v0.5.8` | **射击复现修复**：地形爆炸按同 `shotId` 的落点包确认弹种，未经直击通知配对的 type=32 不参与归属。命中令牌与部件号取自同一条 method8 交互。 | [回放与射击逆向总集](回放与射击逆向总集.md) |
| `v0.5.7` | **射击提取修复**：作者 method38 按服务器包流序归属 shotId，同发同受击者的多条装甲交互合并。主视角在同 tick 连发时可继续提取。共享接触时刻的 method8/type=32 通知不再逐发重复归属，原始命中另行保留。 | [回放与射击逆向总集](回放与射击逆向总集.md) · [WotbTools 契约对照](wotbtools-cross-reference.md) |
| `v0.5.6` | **并驾齐驱（additive）**：Tier Equalizer 静态五系数从客户端 CSV 原生导出（`data/equalizer.json` + 逐 dataset sidecar，`TankResolver` 写入 `tank_cache` / `tank/{id}.json`），Playback 新增 `game_mode`（arena subtype 18）与 `tier_equalizer[]`（subtype 26，vehicle_id 战斗局部编号），版本 diff 输出逐车五系数 before/after；线上五个 dataset（11.22.0/_1/_2、11.21.0/_1）已同步发布 `data/equalizer.json` sidecar | [契约 §14](replay-contract-v2-supremacy-type39.md#14-战斗模式与并驾齐驱系数additive2026-12-08) · [并驾齐驱](game-data-sources.md#211-tier-equalizer并驾齐驱五系数--客户端-csv--逐场-protobuf2026-12-08) · [装填裁决 §六](wotbtools-cross-reference.md) |
| `v0.5.5` | **模块维修 + 命中位图 + 装填状态快照（additive）**：纠正履带组件左右方向，解码履带自动维修完成、逐侧履带维修倒计时与机械模块维修进度（`module_repair_events` / `module_repair_progress`）；Playback 新增 `shots[].hit_flags`（作者 method38 位图，他人恒 0）；method8 `result=4` 客户端逆向定名为 `moduleDamageHit`（模块损伤/瘫痪，解析器保持 raw 透传）；新增 `reload_states[]`（arena subtype 15/17 无 f2 状态快照：已装填发数 + 下一发装填节奏，补齐“整场未开火本方车无装填遥测”） | [契约 §12](replay-contract-v2-supremacy-type39.md#12-模块损伤乘员状态与模块维修进度additive) · [契约 §13](replay-contract-v2-supremacy-type39.md#13-装填状态快照additive2026-12-08) · [总集 §4.1](回放与射击逆向总集.md) · [装填裁决 §六](wotbtools-cross-reference.md) |
| `v0.5.4` | **战场快捷标记（additive）**：Playback 新增 `markers[]`（Avatar method 0x2e，`moving_here`/`attack`/`ally_retreat`，未观测类型保留 raw） | [replay-chat-events.md](replay-chat-events.md) §1.3 |
| `v0.5.3` | **快捷指令语义闭合（additive）**：`chat_events[].command_name` 从客户端注册表闭合 19 项指令语义，未映射 id fail-closed 省略 | [replay-chat-events.md](replay-chat-events.md) §1.2 |
| `v0.5.2` | **掉血事件（additive）**：Playback 新增 `damage_events[]`（method1 血量链投影 `{t, victim_eid, damage, hp, source_eid, cause}`） | [总集 §4.2](回放与射击逆向总集.md) |
| `v0.5.1` | **聊天全类型 + 逐模块损伤（additive）**：新增 `chat_events`（0x2f 全类型 pickle，明确战斗聊天在 0x2f）与 `module_damage_events`（method38 token 31..43） | [replay-chat-events.md](replay-chat-events.md) |
| `v0.5.0` | **回放聊天域首版（additive）**：新增 `chat_channels`（0x2f）、`chat_messages`（0x2b）、`notifications`（0x12），形状门禁 fail-closed | [replay-chat-events.md](replay-chat-events.md) |
| `v0.4.23` | **俯仰解码接入装备 122（行为修正 + additive）**：Type5 含配件 122 时仰角 +4° / 俯角 +3°；`VehicleEquipment` 新增 `improved_pitch_limits` | [总集 §2.2](回放与射击逆向总集.md) |
| `v0.4.22` | **作者弹种时间线 + 突发与补给修正（行为修正 + additive）**：新增 `author_shell_timeline`（method 0x07）；全车 type=10 + prop2 接收突发重建；补给线码受控实验纠正 + `LoadoutItem.family` | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §二 |
| `v0.4.21` | **录像者相机轻量能力（additive）**：新增第 6 个 WASM 入口 `parseRecorderCamera`，输出 Type39/23/31、method36 bloom 与 `BackwardZoom` | [recorder-camera.md](recorder-camera.md) |
| `v0.4.20` | **射击单次扫描 + fail-visible 收口（性能 + 错误面）**：三路共享单次包流扫描；`others`/`others_error` 互斥；非法注入 JSON 整体 `Err`；`base_index>3` panic | [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记) |
| `v0.4.19` | **消耗品线码 0x3F 闭合（additive）**：`0x3F` = `SHELL_RELOAD_BOOST`，客户端 13 件 common 消耗品 100% 闭合 | [总集 §5.2](回放与射击逆向总集.md) |
| `v0.4.18` | **战斗装载与消耗品状态闭合（additive）**：Type5 loadout 解码消耗品/给养/模式能力/配件；消耗品 `state_name`/`duration_s`/`ends_at`/`ever_activated`/`slot`；恢复 Type32 给养透传 | [总集 §2.6](回放与射击逆向总集.md) |
| `v0.4.17` | 战斗装载/消耗品状态首版（误剔 Type32 给养注册，已由 `v0.4.18` 恢复） | — |
| `v0.4.16` | **命中通知弹着区间归属（行为修正 + additive）**：时钟窗改为同射手 `[本发弹着, 下一发弹着)` 顺序归属；新增 `shots[].hits[]` 与 `unattached_hits[]` | [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记) |
| `v0.4.15` | **录像者初始位姿轻量能力（additive）**：新增第 5 个 WASM 入口 `parseAuthorInitialPosition`（不构建 Playback/AI 切面） | [author-initial-position.md](author-initial-position.md) |
| `v0.4.14` | **血量链死亡证据与显示去重分离（行为修正）**：修复终态重入快照紧邻 method1 归零吞掉凶手/死因归属 | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §五 |
| `v0.4.13` | **血量链合并顺序修正（行为修正）**：全部血量证据按时间并齐后再做相邻同值去重，修复复活同值边界 | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §五 |
| `v0.4.12` | **隐藏段掉血二次点亮兑现（行为修正）**：重入 Type5 快照血量并入 `hp_series` 在 `t_in` 落台阶，凶手归属保持 fail-closed | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §五 |
| `v0.4.11` | **残骸命中剔除 + 变长 loadout + `require_primary`（行为修正）**：死亡目标按 miss 处理（`ShotQuality.target_dead`）；放宽 `0A` 计数且装备不依赖描述符块；`PenetrationRequest.require_primary` | [总集 第四篇](回放与射击逆向总集.md) |
| `v0.4.10` | **车辆集合判据修正 + 0.01mm 装甲精度（行为修正）**：`vehicles[]` 改 Type5 class=2 ∧ 结算花名册 ∧ type=10，移除 prop2/20 采样阈值；板厚序列化 0.01mm | [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记) |
| `v0.4.9` | **血量终态权威分类（additive）**：`AiReviewFacet` 的 `damage`/`health` 恒在场 `hp_state`（`current`/`zero`/`terminal`，覆盖 int16 ≤ 0 全终态族） | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §七 |
| `v0.4.8` | **复活生命轨道 + method8 结算伤害直读（行为修正 + additive）**：新增 `death_times`/`resurrection_times`；伤害直读 method8 结算 u16 并确定性归属；基地占领中断清空残留进度 | [replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) |
| `v0.4.7` | **独立炮塔回放轨道（additive）**：新增 `detached_turrets`（class-8）；排序统一 `total_cmp` 防 NaN panic | [replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) |
| `v0.4.6` | **动态装甲载体重定位 + 穿深距离衰减（行为修正 + additive）**：`armor_states` 改读真实载体 propID 16；`PenetrationRequest` 新增距离衰减；顶层弹表与末档单源化 | [总集 §2.5](回放与射击逆向总集.md) |
| `v0.4.5` | 动态装甲状态时间轴首版（`armor_states` / `target_armor_state`；载体判定由 `v0.4.6` 修正） | [总集 §2.5](回放与射击逆向总集.md) |
| `v0.4.4` | 作者车 type=10 接收突发时间轴重建（`v0.4.22` 扩至全车 + prop2）；新增履带印资产面 `tread/` | [tank-suspension-client-re.md](tank-suspension-client-re.md) |
| `v0.4.3` | Type5 变长配件解析（`0B <n>`）；弹种指纹回填（`shell_from_launch_code`/`shell_from_velocity`）；顶层弹表补齐判定参数 | [总集 §2.6](回放与射击逆向总集.md) |
| `v0.4.2` | 无 prop2 回放放行；逐图 `lighting.json` 与 `ibl.webp` 资产随包 | [game-data-sources.md](game-data-sources.md) |
| `v0.4.1` | 弹种判定改走客户端 `<kind>`（`shell_type_id`/`type_id`）；地图 authored 法线、PVR3 L8/A8、DVPL 512 MiB 上限 | [game-data-sources.md](game-data-sources.md) §5.3 |
| `v0.4.0` | **解析确定性收口（契约变更）**：无证据 `damage_received=null`、未知死因 `255`、删除 `infer_shots`、全玩家 comp blob 装配提取、type=28 fail-closed | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) |
| `v0.3.15` | 透出实装 `config_idx`/`burst_size`/`turret_local`/`gun_local`；位置滤波按 AoI 段化实例化 + `visibility[].pose` | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §六 |
| `v0.3.14` | Type5 昵称长度放宽至 u8 全域 `1..=255`（修复超长全角昵称联表失败） | [总集 §2.6](回放与射击逆向总集.md) |
| `v0.3.13` | 渲染位姿折线 `pose_kf` 与弹道续段折线 `shots[].via`/`leg_secs`（additive） | [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记) |
| `v0.3.12` | 可破坏地形切面 `destructible_areas`/`destructible_events` 及场景变体标定 `mdVariant`/`variantByMapId` | [总集 §5.4](回放与射击逆向总集.md) |
| `v0.3.11` | 争霸占领中断归零 + 单基地补正；删除零消费 `aim_frames`；新增 `vehicles[].hull_roll` | [replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) |
| `v0.3.10` | 多 interaction 归并：`unique shotId = 一次开火`，优先 hash6 令牌关联 | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §一 |
| `v0.3.9` | 装填相位定稿（m0x30 subtype 15/16/17）+ additive `reload_effective`（0x23） | [wotbtools-cross-reference.md](wotbtools-cross-reference.md) §六 |
| `v0.3.8` | 新增 `roster_complete` 阵容一致性门禁与 `author_vehicle_codename` | [总集 §九](回放与射击逆向总集.md) |
| `v0.3.7` | 透出原始未滤波位姿 `poses`（type=10）与炮塔观测 `turrets`（prop2） | [总集 §2.1](回放与射击逆向总集.md) |
| `v0.3.6` | 接入 prop3 录像者自身血量广播 | [总集 §2.3](回放与射击逆向总集.md) |
| `v0.3.5` | 原始 HP 证据 `Damage.hp_raw`、AoI 物化 HP 与 method8 原始直击通知 | [总集 §4.1](回放与射击逆向总集.md) |
| `v0.3.4` | 包流自行分帧（脱离外部 crate payload 反序列化脆弱性） | [总集 §一](回放与射击逆向总集.md) |

## 当前切面与能力边界

WASM 对外暴露 6 个独立入口：`parseResult`、`parsePlayback`、`parseShotReplays`、`parseAiReview`、
`parseAuthorInitialPosition`、`parseRecorderCamera`。`PlaybackData`（v2）与 `AiReviewFacet`（v1）
版本保持稳定，增量字段一律 **additive + 缺省省略**，证据缺失严格 fail-closed（`Option` / 哨兵保留
raw，禁猜）。详见 [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记) 与
[replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md)：

- **车辆与配置**：`vehicles[]` 仅入选「Type5 class=2 ∧ 结算花名册联表成功 ∧ 有 type=10 位姿」；
  透出实装 `config_idx` / `burst_size` / `turret_local` / `gun_local` 与完整 `loadout`
  （消耗品 / 给养+`family` / 模式能力 / 配件）。
- **位姿与弹道**：全车 type=10 + prop2 接收突发时间轴重建；`pose_kf` 按 AoI 段首稳态重建
  （判定锚点保持原客户端复位语义）；弹道续段 `via`/`leg_secs` 与 `hull_roll`；俯仰解码叠加配件 122 加成。
- **血量、伤害与命中**：method8 结算伤害优先、隐藏段重入快照在 `t_in` 落台阶；`hp_state` 为血量终态
  唯一权威分类；命中通知按同射手弹着区间顺序归属，保留多交互 `hits[]` 与无对应发射的 `unattached_hits[]`。
- **状态、战场与交互**：`armor_states`（propID 16）、复活轨道 `death_times`/`resurrection_times`、
  独立炮塔 `detached_turrets`、`author_shell_timeline`、`visibility[]`、`reloads`/`reload_states`/`reload_effective`、
  `destructible_*`、`supremacy_*`、聊天/标记/掉血/模块损伤与自动维修事件流。

## 当前数据面现状（索引摘要）

1. **客户端全量自产解耦**：运行期 11+1 项核心数据均由本机客户端 DVPL 解包与自产管线承接，BlitzKit
   退居对照校验源与休眠兜底（[data-inventory.md](data-inventory.md) · [decoupling-status.md](decoupling-status.md)）。
2. **唯一生产 origin 与多版本发布**：静态资产统一发布于 `https://assets.wotbtools.com`（Alibaba 主机
   不可变 release + 内容寻址对象库去重 + 按游戏版本 dataset 通道），COS 仅作旧 APK 回滚；三个 11.22
dataset（`11.22.0` / `11.22.0_1` / `11.22.0_2`）的涂装域已推进至 `20261209-camo-islong1`（地图/射击域仍为 `20261208-map-anim1`），合入涂装原生动画流与粒子、固定 `isLong` 精灵按发射速度定向（BZT-70 光带水平）、
36 图全量场景动效/动态雾、262 条 `mapMotions`（含 Dead Rail 高射炮/飞机等 215 条内联 `AnimationComponent`）及
`gun-effects/` 20 件射击特效（[data-inventory.md](data-inventory.md) ·
[asset-publishing.md](asset-publishing.md) · [asset-store.md](asset-store.md)）。
3. **地图与环境资产**：覆盖对战地图 GLB、逐图光照/IBL、可破坏物与多变体目录物化、草系统、水体/投影贴花/
   地图边界、进场/开战/破坏骨骼动作与可见性切换、嵌套与网格流图粒子、荒原线性动态雾，以及与俯视合成和 2D 战术底图
   严格排序的派生链（[game-data-sources.md#地图动作事件和动态雾](game-data-sources.md#地图动作事件和动态雾) ·
   [map-render-align-audit.md](map-render-align-audit.md)）。
4. **车辆模型、外观、车库与射击特效**：覆盖坦克主/碰撞/左右断带 GLB、悬挂与履带印、`@2x` 客户端封面与 XI 级审定封面、
   动态涂装/状态动画（含原生动画流、网格/流图/噪声粒子与定时可见性）与涂装相位
   （[game-data-sources.md#涂装相位phasejson](game-data-sources.md#涂装相位phasejson)）、挂件动效、车库场景，
   以及回放逐炮后坐与炮口射击特效 `gun-effects/`（[local-model-export.md](local-model-export.md) ·
   [tank-camouflage-client-re.md](tank-camouflage-client-re.md#涂装预设的状态动画) ·
   [tank-garage-client-re.md](tank-garage-client-re.md) · [tank-suspension-client-re.md](tank-suspension-client-re.md) ·
   [game-data-sources.md#回放坦克射击和炮管后坐](game-data-sources.md#回放坦克射击和炮管后坐) ·
   [replay-effects-diff-11.22.0.md](replay-effects-diff-11.22.0.md)）。
5. **百科、配置器、机制与版本比较**：提供研发/科技树/装备消耗品配置器数据、车辆机制（TankMechanics）、
   客户端 UI 单图与伤情图标、Wwise 炮声及跨版本语义比对（WotbTools 客户端 Worker 运行本仓固定提交的
   `tools/version_diff.py`）与静态 `/diffs` 通道
   （[client-research-tech-tree-loadout.md](client-research-tech-tree-loadout.md) · [game-data-sources.md](game-data-sources.md)）。
6. **实时数字归口**：各 dataset 的现役 release ID、文件数、体积、覆盖缺口与 SHA-256 清单统一维护于
   [data-inventory.md](data-inventory.md)，本页不维护副本数字。

## 跨仓协作、未决项与约定

- **跨仓分工**：本仓是 WotbTools 的唯一上游回放解析器与资产管线；解析/契约问题在本仓先修，前端渲染
  与消费在 WotbTools 仓落地（pin bump、golden 与 Android `wotbVersion` 同步规则见 [AGENTS.md](../AGENTS.md)）。
- **有效待办 — 履带逐配置装甲/模型适配**：`models.pb` 的 `TrackModelInfo.tracks` 已逐底盘保留
  `thickness`/`origin`，但 `tank/{id}.json` 的 `armor_model.chassis` 仍仅透出顶级底盘摘要。当前扫描
  **6 辆** stock/top 厚度不同（`4369` Pz. III 10/15、`5729` Ju-Nu 20/25、`12081` BZ-68 30/20、
  `18305` SDP 40 Zadymka 15/20、`21569` ERAC 105 Proto 15/20、`21825` Projet Louis 15/20），
  另 **`6721`** BDR G1 B 原点差约 13 mm（厚度同 20）；待逐 module 透出供查看器按底盘切换，并另行
  确认客户端是否存在第二套履带几何。
- **其余未决与协作指针**：跨仓消费接入与点名字段以 [wotbtools-cross-reference.md](wotbtools-cross-reference.md)
  为单一维护点；协议层遗留未定项（禁猜、封存）见 [回放与射击逆向总集 第五篇](回放与射击逆向总集.md#第五篇-遗留未定项)；
  地图渲染未落地项见 [map-render-align-audit.md](map-render-align-audit.md)。
- **文档维护约定**：逆向结论以 [docs/回放与射击逆向总集.md](回放与射击逆向总集.md) 为唯一权威，冲突先查
  [wotbtools-cross-reference.md](wotbtools-cross-reference.md)；历史推导与按日流水查 `git log`；
  `examples/` 逆向探针与 `tmp_*/` 分析转储不入库。
