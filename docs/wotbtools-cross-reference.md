# WotbTools 交叉引用与裁决记录

> 对 [A158Coke/WotbTools](https://github.com/A158Coke/WotbTools) `docs/research/replay/`
> 与本项目的逐条比对结论：**采纳 / 驳回 / 本地验证裁决**，附依据。后续接手者据此防止
> 误采或回退已定案（样本位于 `data/replay_samples/`）。
>
> 跨仓协作现状（本仓为上游解析方；WASM 六入口 + 静态资产面；对方契约
> `contracts/agent/replay-facets-v2.md`、版本锁定 `deploy/agent/source.json`）见 §五。

## 一、本地验证裁决（P1 分歧组）

### B1. method27 (0x1b) args[21..33) —— **WotbTools 对，我方旧定名证伪** ✅已改码

该字段 = **弹道末段速度方向向量**。判据（5 场 92 包 / 79 配对）：方向说
`cos(seg, 发射速度) > 0.99` **79/79**（中位 1.000000）；位置说 `|seg − launch| < 0.5m`
**0/79**；norm 散布 0.229..248.7（方向向量量级，非位置）。旧"segmentStartPoint/弹跳点"
定名废弃。已落地：`TerrainImpactData.segment_start` → `terminal_dir`；viewer 弹跳线改为
出射方向线 + 出射偏角诊断（>2° 提示跳弹/减速）。

### B2. method27 (0x1b) args[4..8) —— **WotbTools 警告部分成立；掩码域已重裁** ✅已改码

92 包：高 16 位（byte2）非零 40/92，低 8 位 92/92 符合国家基数格式；去重
full=low24=low16=35 种，同 low16 多 byte2 冲突 = 0。**裁**：byte3（bits24-31）为噪声；
但 bits16-23 承载局部 id 高位（IS-7 AP=0x8250a、T57=0x8532a、T110E5 0x834）——旧
`& 0xFFFF` 掩码把这类 id 截断成 0x250a 必然查不中（B2 样本恰为局部 id ≤0xFF 的车，
掩盖了截断）。已落地：`& 0xFFFFFF` 掩码（`collect_terrain_impacts`）。

### B4. method35 (0x23) float1 —— **WotbTools 对，我方"倒计时"证伪** ✅已改码

float1 = **当前生效完整装填配置时长**（肾上腺素/弹药架/装填手状态联动），非倒计时。
判据：5 场 8 实体 43 事件（稀疏）；值在配置间跳变、不复原递减（样例 Type5H：
`12.494 → 10.679 ≈ ×0.855 → 复原 12.494`，12.494 = 该车满装填配置）。旧 §3.8"倒计时递减
确证"作废；已落地消费为 playback 切面 `reload_effective`（`arena.rs::reload_durations_from_packets`），文档已修正（总集 §3.8）。

### B5'. avatar prop9（A2 复核）—— **WotbTools 对**

prop9 = **炮塔相对偏航镜像**（非俯仰、非角度制）。判据：5/5 场作者车 prop9(raw as rad)
vs 本车 prop2 coarse10 偏航：median |Δ| = 0.0015~0.0016 rad（0.09°）、值域恰 ±π。
A2 修复（俯仰回退改 method36 field2）成立。

### B6. 同一 shotId 多 interaction —— **Shot 计数按开火，不按装甲交互** ✅已改码

`unique shotId = 一次开火 / 一个 Shot`；同一 Shot 内可出现多个装甲交互。
`collect_launches` 按 shotId 去重，首条 method29 是 Shot 级 primary launch，后续同 shotId
method29 **不得增加射击数**。作者严格路径不能只按 `victim + time` 要求所有 type=32
segment 相同——优先用已验证的 `method8.hash6 ↔ type32.hash6` 同事件令牌关联，token
证据不足时保持 fail-fast。同 `(shooter, shotId)` 的后续 method29 续飞起点与各段几何时长
已作为多段弹道折线公开在 `ShotReplayData.via` / `leg_secs`（跳弹/穿透出射折线 `ball_a → via… → ball_b`，直射弹省略；Shot 计数仍按开火唯一）。

同一射手多发共享接触包钟时，`quality.hit_attribution_ambiguous=true` 表示服务器命中通知无法逐发归属。
每发仍保留 `shot_id` 和弹道，作者另有 method38 证据时照常保留；结果 `255` 和空目标均不能用作脱靶证据。
共享通知单独出现在 `unattached_hits[]`，`reason=shared_impact_clock`。详见 [射击逆向总集 §4.1](回放与射击逆向总集.md)。

### S1. 争霸空闲行判据 —— **本仓自有判据；对方只规定结果、未闭合 wire** ✅已改码

对方权威研究契约 `supremacy-base-state.md` 把「已归属基地被对方占领后中断」列为必须覆盖
的回归场景，并把 owner/capture lifecycle 与 "explicit clearing/invalidation semantics"
整体划归后端，但未给出「哪条 wire 行代表中断」。本仓据此采用自有判据 = **空闲整播**：
f3/f4/f5/f6 全缺省的行 = 该基地整条状态广播（零值被 proto3 省略），owner 按本行保留、
占领状态归零，中立与已归属统一处理。规则只读字段在场/缺省，不含统计阈值。**消费方同步
以对方实现为准**；本仓 `arena.rs` 重建器注释与契约 §1 / §1.1 已标注该口径偏离参考实现。

## 二、直接采纳（WotbTools PROVEN，按用户指示免验证）

| 项 | 结论 | 落地 |
|---|---|---|
| type31 | 录制者开镜缩放 raw 值，只出现在 Type23 开镜 session 内，单位未闭合。WotbTools #693 已否决「准星尺寸」：与 method36 bloom 相关性约 -0.01，静止不开火时也有固定时长过渡。形态不唯一：多数样本约 120Hz 连续（6.75..54），`11.20.0` 非 `_china` 样本为每 session 2–8 个离散样本（27 / 16.88 / 6.75）。 | 文档 + 本地语料 |
| type=32 25B 族 | **消耗品生命周期**（wireCode + state 1/2/3/255；13 件 common 消耗品 + `0x67` gravityJump 码表 PROVEN，旧"模块损伤百分比流"降级；未闭合线码 `logical_item_id=None` 保留 raw）。落地 `state_name`/`duration_s`/`ends_at`/`ever_activated`/`slot`（给养注册原样透传；全表与契约见 [总集 §5.2](回放与射击逆向总集.md) 与 [契约 §11](replay-contract-v2-supremacy-type39.md)） | 代码（`ConsumableTransition`；`remaining_s_at`） |
| 穿透谓词 | `hit_flags & 0x1110`（+0x0100 内部模块穿；对结算 269/270，r≈0.9924）；他人路径 +`(result=2, cmp=0)` 模块-only 穿 case | **代码**（`crates/replay-core/src/replay/combat/{arena.rs,shots.rs}`） |
| type26 | **来袭炮弹警告**（PROVEN），非"弹道清理"；开火后 0.2~0.6s 相关实为弹丸飞行时窗 | 文档 |
| battle_results tag125 | WotbTools #301 字段集无 125；开局血量改用公式 `max(field1,0)+field11` 交叉验证（我方 125 记录标注"待复核"） | 文档 |
| method38 位表 | 补名：0x0002 攻击时目标已死、0x0004 起火、0x0200 模块未被弹丸穿、0x2000/0x4000/0x8000 爆炸分支；headerHi16 保留 raw（不恒 0x0002，Maus 边界 0x0012/0x0028）；同钟批量需去重 | 文档（位常量已在码注） |
| 组件表 | +37 炮塔旋转机、39 车长/40 驾驶/41 炮手/**42 禁猜**/43 装填手；rawState：1=受损或乘员受伤、2=critical/禁用族（"摧毁"过强）、0=命中但无新负面（"无变化"过强） | 文档 |
| 死亡语义 | 哨兵族 {0,−1,−2,−3}；溺水 cause=5 正 HP 死亡（`dead ⇔ hp≤0` 被受控实验否定）；method1 source 按 cause 分域（0/1/2=对方、3/5=自身）；正确死亡面 = 哨兵族 ∨ prop1=00 ∨ wrapper6 ∨ 结算 field105 | **代码**（`hp_terminal_normalized`；切面分类字段 `hp_state` 随 `damage`/`health` 透出——消费方判死读它、禁自行解释 u16，见 §七） |
| method36 全字段 | field2=车体系炮管俯仰（vs type39 f6 中位 0.0018 rad）、field3/4=水平/垂直角速度上限（火炮受损 ×0.675）、field5=瞄准时间（Reticle Cal ×0.70）、field6.f1=bloom（开火必正跳 326/326、火炮受损 ×2） | **代码**（AimSnapshot） |
| avatar prop9 | 炮塔相对偏航镜像（r=0.999993）——旧"瞄准角/俯仰回退"废弃 | **代码**（A2） |
| AoI 生命周期 | Type33→Type5→观测→Type4→硬黑屏（485/485 零更新）；Type4 ≠ 死亡；隐藏段禁止插值；OBSERVED/LAST_KNOWN/DEAD 三态 | 代码+文档（`collect_aoi_lifecycle`） |
| type39 | 28B=**7×f32**：f0/f1=世界系炮线 yaw/pitch（开火锚定 0.27°/0.45°）、f2-4=瞄准射线点、f5=相对偏航族（门控）、f6=车体系俯仰（0.17°）。撤销"排除于战斗分析" | 文档 |
| battle_results 字段 | 105=deathReason(−1 存活/1 火/2 撞/3 世界)、24=lifeTime、16=spotted、119=毁灭协助、120=炮印、117=挡伤、9/10=助攻两族、1=终局HP(−2=自动击毁✓与 parser.rs 现行为互证) | 文档 |
| Type5 尾部 loadout | **3 消耗品 + 0..3 给养（`f32 -1.0` 静态尾）+ 可选模式能力 + 变长配件串 `0B <n>`**（敌方再物化亦带 683/683；`0A KK` 实测 3..=7，11.20+ 含 GravityMode `0x67` 可达 7 条；配件检测独立于 `0A` 块，只认 `0B <n>`+`0C 00 0D`）。**线码裁决（2026-10-31 受控实验钉死）**：33 件 common 补给 ↔ 33 线码槽全绑定（0 违规；含可同带同族大小食物），线码与目录 id **无统一换算**——撤销本仓旧「103..110 逐项 −33」外推（`0x4C/0x4D` 撤回；波兰实为 `0x6D/0x6E`），**采纳 WotbTools 11.19 映射 `0x48`=SMALL/`0x49`=LARGE**；新增 `LoadoutItem.family` 补给系别族解图标错系；`103=校准弹`、`110=强化装甲`、`122=俯仰稳定器` 注入 `ShotReplayData`（逐码表与字段布局见 [总集 §2.6](回放与射击逆向总集.md) 与 [契约 §10](replay-contract-v2-supremacy-type39.md)） | 代码+文档 |
| wrapper6 = 击杀播报 | victim/killer/deathReason + field3=>50% 伤害助攻者（46/46） | 代码（`collect_kill_feed`） |
| 其他 | prop4=engineMode TUPLE<u8,2>（&3 移动位）；type35=会话十分秒计数低字节（非"服务器 tick"；type36=u32/10.0 时间基锚）；avatar 0x0c=method12 累计伤害反馈（eventCode/count/value）；0x11=method17 弹药余弹递减；type10 [24..36]=滤波误差（禁当速度）、[8..12] parent≠0 时位置非世界坐标；1 位置单位=1 米；容器头 magic/totalLengthMinus8/variableHeaderLength 三字段互验；payloadLen==0 合法 | 文档 |

## 三、明确驳回（WotbTools 错误 / 其自标 GUESS 禁采）

1. **prop2 整 u16 偏航公式**（`raw*360/65536−180`）——其受控样本炮管贴极限（frac 恒定），
   分不出两模型；我方 coarse10|frac6 有 T110 极限钳位 + 弹道锚回归 0.997 支撑，保留。
   等价边界：frac 恒定时两模型同步。
2. **method8 result 0..4 命名**：旧“任何符号命名一律驳回”的结论已由 11.22.0 客户端
   枚举/效果组证据取代（`VehicleGameLogic::showDamageFromShotBase` @0x16B1F00；
   静态映射 @0x472704C：0=armorRicochet、1/2=armorResisted、3=armorHit、
   4=moduleDamageHit；`shot_effects.xml` 组名同源）。4 = 模块损伤/瘫痪
   （method38 0x0100 + 组件 state=2 互证），不是跳弹/履带专名；消费方可把它归入
   穿透/伤害族做表现，但不得据此反推装甲穿深判定。0 的客户端名为跳弹，但语料
   7/1714 例 0 值带结算伤害（未解），消费方不得仅凭 0 断言零伤。
3. 我方被 B1/B4 证伪的旧条目（segmentStartPoint、0x23 倒计时）——见 §一，不再采信任何一方旧文本。
4. 一切 WotbTools 自标 UNKNOWN/GUESS/HYPOTHESIS 的：cause=4、method16 codeA 0/1/6/7、
   组件 42、prop7 元素命名（0x04=火 NOT PROVEN）、prop8 元素=method16 codeB 通用解码、
   bloom→UI 换算公式、field116 语义、field118（"占基地"被否）、"低 HP 保证精准火力"、
   历史 PC 位序移植（0x1000=旧火炮损伤等 REJECTED 项）、"Blitz 合并了某历史损伤位"（HYPOTHESIS）。
   （原列其中的 **method29 byte8 / 尾 f32** 已由我方定案：byte8 = 弹种编码——36 场 2440 发
   逐发携、137 弹种 (弹种→码) 零冲突；尾 f32 = 恒 6.2784 占位常量。见总集 §3.1；解析器已
   按其做弹种指纹回填，质量标记 `shell_from_launch_code` / `shell_from_velocity`。）
5. Version 门控：WotbTools 全部结论限定 11.19.0 China；按
   `(clientVersion, entityClass, methodId)` 三元组使用，跨版本数字 ID 可能漂移。

## 四、双方一致互证（无需改动）

type10 49B 布局/10Hz/米制；prop1=死亡边界；prop4 结构；prop3 0xFFFD 哨兵（扩展为四值族）；
type28=弹药槽；type32 hash6==method8 args[10..16]（对方 2,359/2,359 独立复证我方 86/86）；
method29/20 布局（对方补充：method20 31/34 场计数精确闭合、terminal-only shotId 勿伪造
发射源）；battle_results 25=killerID、102=team、无模块配置字段；Type13=流内结算；
容器无 XOR/无压缩；method36 PRE→发射→POST 三明治。

## 五、跨仓协作现状

WotbTools 的 canonical 流水线（Java `wotb-core` + 前端）需要 Agent 侧**只透出证据、
不下判断**，切面字段一律 additive（`AiReviewFacet` v1 / `PlaybackData` v2 版本不变）。
消费机制与版本记录/未完项见 [index.md](index.md)（版本记录表汇总 v0.3.4 起的每一版增量）
与 [AGENTS.md](../AGENTS.md)（pin bump、golden 重生成、Android `wotbVersion` 同步规则）。

本仓已落地、当前有效的能力面（详表见 [总集 §八](回放与射击逆向总集.md#八提取链消费地图字段级回退与质量标记)）：

- **结算字段**（`wargaming/battle_results_extra.rs`）：#301 两层嵌套（`{result_id@1, info@2}`，
  字段在 info 内：1=终局血量/16=点亮/24=寿命/25=击杀者/105=死因/119=毁灭协助/120=炮印）。
  `PlayerSummary` 含 death_reason/survived/life_time_secs/killer_id/n_enemies_spotted/
  destruction_assistance/gun_marks；CLI `single` 有 Settlement 块。未知字段诚实输出 "?"（unknown≠0）。
- **wrapper6 击杀播报**（`collect_kill_feed`）：subtype6 载荷 = root field6 剥壳，内层
  1=victim/2=killer/3=>50%助攻/4=死因；playback `kills` 增强（击杀者兜底归属 + assister_eid +
  death_reason，|t−death_t|≤5s 门控隔离开局初始化记录）。
- **AoI 生命周期**（`collect_aoi_lifecycle`）：Type33→Type5 开段/Type4 关段；Type4≠死亡。
  渲染侧插值防护由 playback coverage（采样间隙>2s 断开）承担、死亡面 = prop1——
  本收集器提供协议精确边界（0.094~2s 短隐藏段 coverage 不断）。
- **type39 作者炮线消费**（`collect_type39_frames`，7×f32 全字段）：消费 = `ShooterAimData.
  world_gun_yaw/pitch`（开火时刻 |dt|≤0.05s 锚定——326/326 三明治保证帧存在）。
- **method38 位常量结构化**（`combat::hit_flags_mod` 全 16 位命名 + PENETRATION_FAMILY 谓词）；
  **包流序归属到 shotId**（最近前驱作者 M29/M20；同 shot 同受击者多条合并；不再用 0.05s/0.5s
  时间窗——弹夹/机炮同 tick 连发会把后发 M38 吞进前发）；rawState 语义注释已按 §二 定案。
- **ReplayDataset**（`crates/replay-core/src/models/replay_dataset.rs`；早期 CLI `dataset` 子命令已随 `facets` 收口移除，核心 `ReplayDataset` 结构仍在 `crates/replay-core` 中保留）：metadata/settlement/
  diagnostics（packet_types 直方图 + unsupported 盘点 + degradation 聚合）。
- **装填相位与有效时长**（v0.3.9）：见 §六。
- **车辆实际搭载配置与弹容**（`config_idx`/`burst_size`）：见 §六弹容裁决。
- **AoI 重入段化滤波**：位置滤波器按 AoI 在场段独立实例化（客户端 `onEnterAoI →
  setFilterOnEntity()` 同构）；`visibility[]` additive `pose`（Type5 物化快照位姿 = 段首种子）。
- **AoI 重入血量兑现（2026-10-26，v0.4.12→v0.4.14）**：`vehicles[].hp`（血量链显示序列）并入重入
  Type5 物化快照血量——丢视野期间的盲炮/视野外伤害在二次点亮时刻（`t_in`）落台阶
  （客户端语义 = 物化时 HP 条直接跳到快照值；实测 J20 CN_LEVITHAN 隐藏段 844 点此前
  链上无体现）。血量链构建不变式（v0.4.13 定稿）：全部证据（种子 + method1 + 快照）
  统一按时间合并（同钟快照在前）、**最后**一次相邻同值去重——先去重后并入会吞掉被快照
  分隔的同值 method1（复活回满血再受击场景，#767 复审 P2）。**死亡证据与显示去重
  分离**（v0.4.14 修正 v0.4.13）：method1 归零是否立死看上一条 method1 更新的值（同值
  归零 = 同一次死亡的 overkill 重复），与夹在中间的终态快照无关——否则残骸重入场景的
  凶手/死因归属被吞（#767 复审 P2-2）。隐藏段死亡的重入快照哨兵
  按显示口径钳 0；凶手归属不提供（隐藏段无 method1 来源，fail-closed）。AI 投影
  golden 不受影响（投影不走 `hp_series`）；3D 血条在重入时刻出现台阶属预期修正，
  WotbTools 随 pin bump 生效。

**剩余待办（本仓）**：

- ReplayDataset 阶段 2（observations/simulation 拆层，面向 Java 消费）
- method17 消费（弹药余弹——可选，视 UI 需求；注：method16 `module_crew_states`、method12 `counters`、`PlaybackData.damage_events`、`BattleSummary.finish_reason` 均已落地）
- AoI 协议边界收紧 coverage（0.094~2s 短隐藏段，前端消费）
- **对方点名待补项**：`coverage`（packet 计数与 `decodedPacketRatio`）、`unsupported_damage`（只有双方无数值），并实测确认 `Shot.game_hit_result` 与对方 Java `primaryResultRaw` 同义。其中"未钳零原始 HP"与"Visibility 当前 HP"已由 `hp_raw` 覆盖。

## §六 装填数据裁决

**协议面（本仓）**：装填的唯一数据源是 updateArena（m0x30）**subtype 15/16/17**，
条目 `{f1=eid, f2=相位码, f3=f32 秒, f4=计数}`（**f2 可缺省**，见下方状态快照），仅本方
全队广播、相位转移驱动；
完整相位码表（`f2 ∈ {1,3,4,5,6,7,8}`，其中 `f2=8` 仅 Sheridan Missile 语义未定禁猜）、实测分布
与 `subtype 16`（分派表 `OBSERVED_STATUS` / 实测 `ReloadTimeUpdate` 载荷、与装填完成零相关）见
[回放与射击逆向总集.md](回放与射击逆向总集.md) 第一篇 §3.8、§3.10。除 `f2=5` 外 `f4` = 服务器剩余弹数快照（63 车与 `clip.count`/BlitzKit `burst_size` 三方一致）。

**无 f2 的状态快照（2026-12-08 补齐）**：subtype 15/17 里还有一类**没有 f2** 的条目——
f3 = 该状态下**下一发的装填节奏时长**（单发 = 完整装填；弹夹/弹鼓 = 当前生效的装填间隔：
GSOR 1008 满弹 2.5s 夹内间隔、打空后 14.486s 整夹；含消耗品/乘员/配件修正），
f4 = 该时刻**已装填发数**（开局 = 满弹夹容量：单发 1、弹夹 = `burst_size`，GSOR 1008 等
弹夹车中途中在 1↔N 变化）。开局 subtype 17 列表 = 本方全队满弹清单；之后在**装填完成**与
**装填时长变化**（如 95.33s 激活 ADRENALINE，0.1s 后下发 6.057→5.263s）时更新。它不是
相位转移，**不得伪造成 f2 相位码**；16 个样本里这类条目占装填族 30–40%（J39 87/234），
此前被解析层连同“无 f2”一起丢弃，导致**整场未开火的本方车只剩 f2=5 就绪标志**、消费方
误判“无装填遥测”。投影字段：`PlaybackData.reload_states[] = {clock, eid, duration_s, count}`
（additive，与 `reloads` 互斥；`duration_s` 是节奏值，不保证等于整夹时长）。

**显示面（客户端行为，我们复刻的口径）**：满夹 `A|A|A`；开火 → 夹内推弹期为 `A|B|C`
（B = 正在推弹的那一格，**期间不补弹**）→ 完成 `A|A|C`；弹鼓另有 f2=6 补槽 `A|A|B` → 满
（期间再开火则取消）；空夹 → f2=3 整夹重装期间为**一整条不分割**（B）→ 完成 `A|A|A`；
**开火会取消进行中的装填**。客户端只在转移点广播，中间进度为**本地外推**
（`reloadingShellTime0..5` × `gunReloadTimeFactor`/`reloadEqFactor`/`reloadBoost*`），
拖动由 `ReloadScreenForRewind` 重建——与我们"服务器 f4 快照重锚 + 本地外推"同构。

**落地口径**：本仓切面 `reloads`（相位原样透传）+ `reload_states`（无 f2 状态快照，
additive）+ `reload_effective`（0x23）；渲染在
WotbTools `frontend/src/scene/reloadBar.js`（本仓冻结 `frontend/` 留存同构副本）。

### 弹容 N 裁决

**弹容 N（装填条分格数）的唯一权威取值 = `vehicles[].burst_size`**——解析面按回放 comp
blob（ARENA_INFO subtype 1）证据链解析出的**实际搭载主炮配置**，直接给出该配置在坦克数据
里的弹夹容量（`configs[config_idx].burst_size` 原值，0 = 单发）。消费端无需再联表坦克数据、
无需等异步取数，也不存在取数失败时的降级歧义。

- **禁用旧推断**：不再用「消息流剩余弹数最大值 + 1」（f4 快照推断，`inferMagazineSize`）求 N——
  f4 快照继续用于**在膛发数**重锚（语义不变），只是不再参与 N。
- **禁用跨配置取最大**：`configs[].burst_size` 跨配置取最大在多炮坦克上取到的是未搭载炮的弹容
  （实测资产包 735 台中 52 台跨配置不一致；混合形态含"单发炮 + 弹夹炮"与"两门弹夹炮容量不同"
  ——T69 4/3、T54E1 4/3、ATAC 6/12、AC Wedge 0/6、Medium I 0/15 等）。
- **回退**：`burst_size` 缺失（坦克数据缺失或配置证据链未命中）→ 单发（1），不猜；
  configs 唯一时无歧义，直接给该唯一配置的原值（config_idx 仍不解析，与既有语义一致）。
- **客户端（WASM）路径**：浏览器解析无坦克数据注入，`vehicles[]` 另行透传 comp blob 的
  模块局部 id（`turret_local`/`gun_local`，纯回放证据）；消费方用资产面 `tank/{id}.json`
  联表 `configs[]` 按**同一三级证据链**（comp locals → 发射弹种 `shell_ids` → 初始血量
  `max_hp`）自行钉定实际搭载配置（WotbTools `reloadBar.resolveMountedConfig`，与
  `resolve_config_index` 同语义并有测试锁定）。
- **时长不受影响**：装填时长/进度基准仍全部来自相位 f3 + `reload_effective`（回放广播真值，
  一场只装一门炮，天然按实际炮正确），本裁决只改 N 的来源。

## §七 血量终态族裁决（消费方必读，2026-10-16）

**裁决**：血量字段（u16）的**唯一权威分类 = 切面字段 `hp_state`**（`AiReviewFacet`
的 `damage`/`health` 事件，随 `hp_raw` 恒在场、additive）。规则 = `hp_terminal_normalized`
（终态 ⇔ 归一化为 0，即 `hp == 0 ∨ (hp as i16) < 0`），三值：

| `hp_state` | 取值 | 语义 |
|---|---|---|
| `current` | 正 i16 | 可用当前血量 |
| `zero` | 0x0000 | 确知 HP 归零（终态） |
| `terminal` | 负 i16（实测族 0xFFFF/0xFFFE/0xFFFD，分布 −1:68/−2:1/−3:59） | 终态哨兵：血量不可用、**死亡面之一** |

**死亡面**（本仓口径，§二"死亡语义"行）：`hp_state ∈ {zero, terminal}` ∨ prop1=00 ∨
wrapper6 击杀播报 ∨ 结算 field105。**消费方判死一律读 `hp_state`，禁自行解释 `hp_raw`**；
`hp_raw` 只服务显示口径（确知 0 与"哨兵未知"的区分），`visibility.hp_raw`（AoI 物化快照）
不是死亡证据载体，维持显示域过滤（`0 < hp < 0xFF00`）。

**动因（实测分歧）**：WotbTools canonical（`replay-local/canonical/hpRawState.ts`）只把
{0x0000, 0xFFFD} 判为终态，0xFFFF/0xFFFE 归入"未证明哨兵（血量与生死都未知）"。于是
`lifeTransitions` 只在 prop3 终态样本上产 `DESTROYED`，`healthTransitions` 又把哨兵样本
（`hp=null`）跳过——死亡在 **2D 判活 + 血量冻在最后正值、3D 装填条继续播放**（`reloads`
的 f2=5"取消"未被消费，整夹装填外推跑完）、残骸/爆焰不出现，直到回放结束。

- 实例：`20260821_1910__…8963319361188400.wotbreplay`（Intotherainy，tank 4481，殉爆/飞头
  实体 10796497）t=122.23 终态 `0xFFFE`——2D 恒 `1406/2520`、`destroyed=false`，3D 装填条
  从 122.23 的 12.98 s 整夹装填继续外推。25 局 283 次击杀全量扫描中**唯一**一例落在 −1/−2 档。
- 对照组：同晚 `20260821_1903` 局的 4 次殉爆（含同一玩家）终态全为 `0xFFFD`，两侧一致判死
  （2D `pb-destroyed`、无装填条/血量 HUD）——**同一机制、仅哨兵取值不同**，正是本裁决要消除的
  取值敏感性。

**消费方义务（WotbTools 侧；双仓已于 2026-10-16 落地，见 §七.1）**：①
`classifyHpRaw`/`isTerminalHpState` 消费 `hp_state`（在场时权威）；**字段缺省（旧产物）保持
legacy 分类**（仅 `{0x0000, 0xFFFD}` 为终态；−1/−2 等负值在缺省路径上仍是"未证明哨兵"）——
全族语义**只能**经字段获得，**禁在缺省路径上放宽**（WotbTools 存量语料把 0xFFFF 记为
"unavailable"、并有"未证明哨兵"回归用例；缺省放宽会在旧产物上产生无旁证的死亡判定）。
②终态样本必须产出 `DESTROYED` 迁移（lifeTransitions）——血量帧保持哨兵语义（**不改写成 0**），
归零呈现由 DESTROYED 覆盖（`healthDisplayAt` → 0/max）；③装填条的死亡后停播由既有 `destroyed`
门控承担（相位模型不动——f2=5 现测含带/不带时长两种形态，取消语义未闭环，禁猜）。

**上游边界**：本仓只把**分类事实**透出，显示口径（0 与"未知"如何画）仍归消费方；
`hp`（钳 0）与 `hp_raw`（原始）的既有双字段语义不变。规则族固定为 int16 ≤ 0 全域
（同族全部取值同一处理，禁按分布裁剪/扩展——实测分布只作证据，不作判据）。

### §七.1 消费方接入约束与验收样本（双仓已于 2026-10-16 落地）

- **契约与消费约束**：`AiReviewFacet` v1 不变、`damage`/`health` 恒在场输出 `hp_state`（非 skip-when-none）；WotbTools 侧 `validateAgentAiReview` 对在场值 fail-closed 校验，`classifyHpRaw(raw, hp_state?)` 在场时以 `hp_state` 为权威、**缺省路径（旧产物）严禁放宽并保持 legacy `{0x0000, 0xFFFD}`**；终态产出 `DESTROYED` 而不把血量帧改写成 0；AI 投影只显式取 `e.hp_raw`，不 spread，重生成 golden 预期仅 provenance 变化。
- **验收与回归样本**：`20260821_1910__…8963319361188400.wotbreplay`（Intotherainy `0xFFFE → terminal` 殉爆：2D `pb-destroyed`、0/2520、无装填条）与 `20260821_1903__…8958401623634049.wotbreplay`（4 次殉爆全 `0xFFFD → terminal` 回归对照）。两侧实现与单测（上游 `HpState`/`classify_hp_state` + JSON 回归；WotbTools `hpRawState.ts`/`facts.ts`/`facts.hpTerminal.test.ts`）均已落地，随 WASM pin bump + Android `wotbVersion` 同步生效。


## §八 并驾齐驱（Tier Equalizer）消费契约（2026-12-08）

**数据源**：静态五系数 = 客户端 `tier_equializer.csv.dvpl`（拼写如此）→ `data/equalizer.json`
→ `tank_cache` / `tank/{id}.json` 的 `equalizer`（health / penetration / module_health /
damage / armor）。逐场真实值 = playback `tier_equalizer[]`（`vehicle_id` 是战斗局部编号）；
模式名 = playback `game_mode`（`pure_equalizer` 等）。完整证据见
[game-data-sources.md](game-data-sources.md) §2.11、[replay-contract-v2-supremacy-type39.md](replay-contract-v2-supremacy-type39.md) §13。

**消费方规则（WotbTools）**：

1. 百科/装甲查看器只在用户显式开启（URL `equalize=1`）且该车参与模式时缩放；
   有 `equalizer` 行 = 按系数缩放；**十级车没有 CSV 行但参与模式，系数按 1（无加成）**；
   其他等级没有该字段 = 不参与，开关禁用并提示，**不得以 1 代替数据**。装甲查看器的开关
   常驻在左上方车辆卡片下方，可用性只看受击方（当前展示车）；切换射击坦克不会隐藏开关，
   射击方暂时无数据时穿深/伤害不缩放。
2. 回放装甲高亮/射击复现按 `game_mode` 的完整 `equalizer` token 自动开启；系数只取
   静态 CSV `equalizer`（按车型）→ 无条目/十级车不缩放。逐场 `tier_equalizer[].vehicle_id`
   属于战斗局部编号域（与 VEHICLE_LIST / VEHICLE_KILLED 同域，**既不是** `tank_id` 也
   **不是** `eid`）；本仓库尚未导出 VEHICLE_LIST 交叉映射，WotbTools 因此**不消费**逐场表
   ——禁止按数值碰巧相同匹配（会取错车），取得可验证映射后才启用「逐场 → 静态」优先级。
   不做按系/按级平均。
3. 叠乘规则：射手穿深 ×`piercingPowerFactor`（并入 `penetration` 后再由
   `penetration.js` 乘校准弹 1.06/1.07）；目标装甲 ×`armorFactor`（在装甲厚度源头缩放，
   再由热力图/判定乘强化装甲 1.04）。两侧系数都来自各自车辆，**不要**把射手系数乘到目标装甲。
4. 射击交接：调用方把**当前回放已捕获**的 `gameMode` 显式传给 `shotViewerQuery`（不读
   跨标签页共享的 `wotb_agent_shots` 反查，避免其它标签页覆盖）；命中 `equalizer` token 时
   自动带 `equalize=1`；相邻射击导航用 `fetchReplayShots()` 返回的同一 `gameMode` 保持模式。
   模式缺失 = 旧行为。
5. **生效条件**：playback 新字段随 下一次 Agent WASM 发布 + WotbTools pin bump；静态系数按
   dataset 各自导出到 `data/equalizer/<dataset>.json`，packer 写入包内
   `data/equalizer.json` 并重写 `tank/*.json` / `tank_cache`；旧包不得继承当前客户端值。
6. **版本比较**：`version_diff.py` 输出 `summary.equalizer[]`（逐车五系数 before/after）与
   详情 `equalizer.<factor>`；WotbTools 版本页独立「并驾齐驱系数」区。两侧缺表时
   `comparable=false`，不得把缺失当新增。
7. **验收**：视觉观感（开关位置、装甲色阶）由用户验收；模式回放样本尚未取得，
   `tier_equalizer` 逐场路径只有结构测试，且如上游尚未导出 VEHICLE_LIST 映射前 WotbTools
   不消费该表；取得真实 Equalizer 回放并补齐映射后必须逐车精确比对。
