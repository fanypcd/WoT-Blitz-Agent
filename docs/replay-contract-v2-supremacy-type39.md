# Replay Contract v2：Supremacy / Supremacy Points / Type39 / Additive 切面

状态标记沿用 WotBTools 惯例：PROVEN（真实回放交叉验证）/ INFERRED / UNKNOWN。

## 1. Supremacy 基地状态（PROVEN，wrapper12/root11）

数据链：`Type 8 EntityMethod → subtype 48 (updateArena2) → wrapperFieldNumber=12 → root field 11 → repeated base 块`。

嵌套字段（varint）：

| field | 语义 | 约束 |
|---|---|---|
| 1 | base index，0..3 = A..D | absent 在 canonical 边界按 wire default 0（=A）；唯一补缺省处 |
| 2 | owner team | ∈ {0,1,2}；0 = 显式清空归属 |
| 3 | capturing team | ∈ {0,1,2}；0 = 显式清空占领方（连带清 progress） |
| 4 | capture progress | 0..99 |
| 5/6 | UNKNOWN | 原样透传，禁命名 |

wire 块是 **SPARSE UPDATE**，重建语义（本仓 `reconstruct_supremacy_base_states`，
移植自 WotbTools `SupremacyBaseStateReconstructor`，**空闲行判据为本仓自有、与该参考
口径不同**）：

- absent 字段 = 维持前值（不推断）——**但空闲整播行例外，见下一条**
- **空闲整播（zero-omission）判据**：一行的 f3/f4/f5/f6 全缺省 = 该基地的**整条状态广播**
  （proto3 省略零值），**保留本行 owner（缺省/0 = 无主），清空 capturing/progress**——
  中立基地（只有 base index 的行）与已归属基地（base index + owner 的行）统一处理。
  规则只读字段在场/缺省，不使用车辆位置、也不使用任何统计阈值推断重置。
- 显式 0（owner/capturing）= 清空该字段
- 显式 capturing 清空 → progress 连带清空
- 占领中（capturing 在案）发生 owner 变更 → capturing 与 progress 一并清空
- 输出：`SupremacyBaseStateTransition { clock, base_id, owner_team, capturing_team, capture_progress }`——每条 raw 更新一条，携带该基地更新后的完整状态
- seek 消费：取 ≤t 的每基地最后一条逐字段折叠
- 门禁：wrapperFieldNumber 必须 == 12；不合法块整体跳过，绝不产出部分状态

合成协议示例（不含私人回放信息）：

| 状态 | wrapper12/root11 子块 hex | 语义 |
|---|---|---|
| 占领中（已归属基地被对方占领） | `0801 1002 1801 2028` | base=1，owner=2，capturing=1，progress=40 |
| 中断后 | `0801 1002` | base=1，owner=2；占领结束，原归属保留（capturing/progress 归零被省略） |
| 中立基地中断 | `0801` | base=1；整条状态为空 |

### 1.1 fail-closed 边界

- 争霸侧：带未知字段（f5/f6）的块**不**按清空处理——其语义未证实，维持"缺省 = 维持前值"。
- 单基地（wrapper8/root8）侧：`field3`/`field4` **双缺省块 = 进度归零**（`progress = 0`，
  显示层映射为 idle），但**只在确有进度被清掉时**产出归零行（上一条已产出行 progress > 0）——
  普通对局同样会发的裸初始化对不得合成 0 事件，否则 `assault_bases` 恒非空，
  旧产物（无 `assault_objective_present`）的存在性回退判据会被误判成"有目标"。
- **`base_index` 越界（>3）不是数据边界**：wire 收集器已把越界块整体拒收（不产
  `RawSupremacyBaseUpdate`），`reconstruct_supremacy_base_states` 对非零越界输入
  panic（2026-10-31 起由静默 `continue` 收紧）——静默丢块会让基地状态时间线缺一段
  且无任何痕迹；panic 只可能来自绕过收集器的直构调用方（契约违约）。

对消费方的影响：`PlaybackData.version` **不变**（字段形状未变，只是取值语义）。
`supremacy_bases` 会出现"清空"迁移行，`assault_bases` 会出现 `progress = 0` 行；
显示层把 progress 0 / capturing 缺省映射为"无占领"（本仓 `frontend/src/scene/baseStatus.js`
即此口径，无需改动）。迁移行总数不变（每条 raw 行照旧产出一条），变的只是行内取值。
WotbTools 侧需更新 WASM pin 才拿到修复，并在同一次 PR 内按对方 AGENTS.md 的 Android
同步口径递增 `wotbVersion`（WASM pin 变更属该口径的覆盖范围）。

**与参考实现的关系**：WotbTools 研究契约 `supremacy-base-state.md` 把中断清除列为
必须覆盖的回归场景（regression 列表 "owned by team2 → team1 capturing → capture cancelled /
cleared"），但把 wire 判据留给后端重建层、未闭合。消费方同步以 WotbTools 侧实现为准。

## 2. Supremacy 实时点数（PROVEN，wrapper13/root12）

`subtype 48 → wrapper 13 → root field 12 → repeated team 块`；块内 field1=team（1/2）、field2=points（0..100000）。
门禁缺一不可：wrapper 必须 == 13（wrapper=1 名册等即使 root 结构相同也绝不产出点数事件）。
已对真实回放交叉验证（事件数 185/161/69/204/201，点数区间与击毁 ±40 点事件吻合）。
**只消费回放真实广播，绝不按游戏规则推算比分；点数不得反推基地归属**（归属只来自 wrapper12/root11）。

## 3. Type39 瞄准帧（原始帧仍在用；contract 投影已删除）

Type39 = 作者 Avatar 瞄准/炮线帧（28B = 7×f32）：f0=世界系 yaw、f1=世界系 pitch（取负）、
f2..4=世界系射线一点、f5=相对偏航族（PARTIAL，死亡/观战后失效）、f6=车体系俯仰。

- **原始帧（`Type39Frame` / `collect_type39_frames`）保留**：射击复现（`ShotReplayData`）
  用它在开火时刻锚定世界系炮线（|dt|≤0.05s，326/326 三明治保证开火帧存在）；独立 WASM
  能力 `parseRecorderCamera` 亦直接消费它输出抽稀后的 `aim.{t,yaw,pitch,ray_*}` 轨道（见
  [recorder-camera.md](recorder-camera.md)）。
- **`PlaybackData.aim_frames` 已删除**（连同 `AimFrame` contract 投影）：该字段零消费方
  （实测占回放 JSON 的 57.6%），代价只有序列化与传输。版本**保持 2**：该字段自始为可选
  （`skip_serializing_if`）且无消费方读取，删除不改变任何必需形状；若将来需要作者瞄准线，
  应以**真正被消费**的形态加入（例如随射击复现下发）。

## 4. contract version guard

`PlaybackData.version` 1 → **2**（新增 `supremacy_bases` / `supremacy_points`，
空数组安全序列化）。消费端必须对版本显式拒绝：错版 WASM 不允许被静默解析成半残数据。

## 5. gameplay mode 纪律

`meta.arenaBonusType` 不是 gameplay objective mode 的权威（只覆盖 random/training/tournament
类别）。第一版 Supremacy 目标状态存在性以 canonical base state timeline 为强事实；
Assault/Encounter 的多 candidate 变体映射无证据，fail-closed（消费端不猜）。

### 5.1 单基地目标存在性判定

`assault_objective_present` 的字段契约为「wrapper8/root8 目标族（`field2==1`、
`field1 ∈ {1,2}`）出现即真，**不要求有进度**」——真实反例：10v10
（`arena_bonus_type=45`）的 Mayan Ruins 场次**有目标**，但全场只发 `f1=1,f2=1` +
`f1=2,f2=1` 两条（无 `f3` 进度、无 `f4` 标志流），比契约更严的实现会把整场目标圈压掉。
把这一对读成"双方各自的目标记录初始化、当前无人占领"。修正后：目标族出现过即判存在；
**进度时间线不受影响**（仍只由真实进度行与归零行构成），"有目标但全程未占领"的场次显示
一个 **idle 目标圈（无水位）**。

代价与回归口子：若将来证明确有**无目标**的场次也发这一对，phantom 圈会出现在那些场次上；
届时应改回"需超出初始化对的证据"，以该反例样本为准。多 candidate 几何仍 fail-closed；
争霸/单基地互斥不变。

## 6. 实现

- `crates/replay-core/src/replay/combat/arena.rs`：`collect_supremacy_base_updates` /
  `reconstruct_supremacy_base_states` / `collect_supremacy_points`（`AimFrame` 已删除；
  `collect_type39_frames` 保留给射击复现）
- `crates/replay-core/src/replay/model.rs`：`Timeline.{supremacy_bases, supremacy_points}`
- `crates/replay-core/src/replay/playback.rs`：PlaybackData v2 字段
- 测试：`arena::supremacy_tests`（sparse 重建/显式清空/owner 变更清 capture/wrapper 门禁/
  非法块跳过/多字节 varint 点数）；`facets_smoke`（version=2 + 新键安全序列化 +
  `aim_frames` 不得再出现）

provenance 源：WotBTools `docs/research/replay/supremacy-base-state.md`、
`java/wotb-core/.../EntityMethodDecoder.java`（parseRawSupremacyBaseUpdates /
parseSupremacyPoints / decodeUpdateArena2）、`SupremacyBaseStateReconstructor.java`。

## 7. 独立炮塔刚体（additive）

`PlaybackData.version` 保持 **2**。可选 `detached_turrets`（无证据时省略）按实体 id
升序，每条为 `{eid, vehicle_eid, coverage, pose_kf}`。`vehicle_eid` 是 Type5 class=8
初始化属性 0 的真实车辆实体 id，并且必须存在于同一 `vehicles[].eid`；不是击杀者、
账号或坦克类型。未知归属、实体 id/class/owner 冲突、一个 owner 对应多个炮塔实体、
初始化布局不符时不输出该轨道。**不按低 HP、死亡原因或车型推断飞头**。

已验证线路形态（11.20.0_china）：Type5 恰为 48B，`entityTypeId:u16@4=8`；
`pos:3×f32@14`、`yaw/pitch/roll:3×f32@26`；`init_len:u32@38=6`；
初始化载荷为 `count:u8@42=1, key:u8@43=0, vehicle_eid:u32@44`。
Type33→Type5 成对开 AoI 段；Type4 关段；同一 eid 再进场须重新验证相同 class/owner
并用新的 Type5 world pose 起段。Type10≥48B：`pos@12`、`yaw/pitch/roll@36/40/44`。
（对照样本：50 场含 class8、27 场无此实体；83 条 class8 物化全部符合上述布局、
83/83 owner 均联到 class2 战斗车辆。）

`pose_kf` 复用列式形状，包含 **t、pos、yaw、pitch、roll** 全部列；K≥1，
`pos.length=3K`，其它列长度=K，所有值有限。时刻为**原始回放秒**，严格升序；
初始 Type5 pose 是每段首帧，随后为该 AoI 内真实 Type10。同 clock 的 Type10
取文件序最后一条真实 pose，不编造子帧时刻。三个角均按相邻样本短弧
解卷绕（弧度，可超 ±π），重入段独立起链，消费端在同段内插值。已有车辆
`pose_kf` 不新增 roll 输出、数值不变。炮塔不经过车辆 AvatarFilter、悬挂、地面
高度修正或自动弹道；真实推碰后的位置更新按原样保存。

`coverage` 为升序不相交的**闭区间**对（单帧段可 start=end）。每段首帧 t=start；
end 是明确 Type4 离场时间，或未离场时的包流末时刻。末 Type10 停更不等于离场，
末已知 pose 可保持到该段 end；禁止跨 Type4/AoI 缺口插值，也不按任意采样间隔
猜离场。消费端只在 coverage 内呈现独立炮塔；身体上的炮塔从首段 start 起分离，
seek 回 start 之前恢复完整模型。回归仅使用合成协议样本（私人回放不入库）。

## 8. 生命轨道（复活模式，additive）

爆燃等复活模式下战车死亡后可复活；协议面本就有复活语义（updateArena 子类型
`19 VEHICLE_WAIT_RESPAWN` / `20 VEHICLE_RESURRECT` / `21 TEAM_RESPAWNS_LEFT`；
AoI 收集器已实证"同 eid 重入"）。切面以 additive 字段表达多死与复活：

- **车辆轨道（`VehicleTrack`）**：
  - `death_times`（升序；`[0] == death_t`）——**仅当该车死亡 ≥2 次**才输出；
  - `resurrection_times`（升序）——**仅非空才输出**。生命状态重建：`death_t` 起死亡，
    至首个 ≥ 该时刻的复活点回 ALIVE，与后续死亡交替；复活证据缺失时字段缺省，
    消费方按死亡终态语义处理（fail-closed）。
- **模型层（`Timeline`）**：`death_records: BTreeMap<eid, Vec<DeathRecord>>`（全部死亡，
  t 升序）与 `resurrections: BTreeMap<eid, Vec<f32>>`。死亡记录 = **prop1 死亡广播 ×
  method1 hp==0 归零事件配对**（同一次死亡的两路证据）：单广播×单归零无条件配对（t 取
  广播、凶手/死因取归零）；多证据（复活模式）就近配对（5s 门控），落单者按自身证据立死。
  `deaths` 保留为首条记录（既有消费方零改动）；`kill_events` 逐死产出，播报按**就近
  未消费**配对（一条播报只归属一次死亡）。
- **复活判定（统一语义，非统计启发）**：死亡未闭合期内「绝对血量证据 终态(归一化 0) →
  正值」的首次回归 = 复活锚点。载体 = **method1 ∪ prop3**（prop3 = 录像者自身血量的
  唯一来路，作者车复活只可能从这里可见；prop3 只参与复活方向、不参与死亡判定）。
- 普通回放（含全部既有 golden）产物零扰动（单死 = `death_t` 已表达，字段省略）；
  `PlaybackData` v2 / `AiReviewFacet` v1 不变。
- **fail-closed 边界（如实声明）**：语料库无一含复活类子类型、无一血量归零回升——
  「复活模式下血量重置经 method1/prop3 绝对快照广播」这一前提**尚无真实样本验证**
  （待后续获取真实复活样本验证；子类型 19/20/21 载荷布局仍未解码，不猜）。
  若该前提不成立，新字段保持缺省、行为与既往一致（不产生错误复活）。
- 消费侧（WotbTools）：scene fallback 与 canonical `lifeTransitions` 消费
  `death_times` + `resurrection_times` 允许 DESTROYED→ALIVE 回转（字段缺省 = 现状行为，
  无需强制同版升级）。

## 9. 血量终态分类（additive）

`AiReviewFacet` 的 `damage`（method1）与 `health`（prop3）事件新增 `hp_state`
（`current` / `zero` / `terminal`，**恒在场**，非 skip-when-none）——同一个 u16 血量后
消费方的**唯一权威分类**，规则 = `combat::hp_terminal_normalized`（终态 ⇔ 归一化为 0，
即 `hp == 0 ∨ (hp as i16) < 0`）；枚举与函数同在 `replay::combat::events`
（`classify_hp_state`，构造上同判，不会漂移）。

- **语义**：`current` = 可用当前血量；`zero` = 0x0000 确知归零；`terminal` = 负 i16
  终态哨兵（实测族 0xFFFF/0xFFFE/0xFFFD，终态分布 −1:68/−2:1/−3:59；其余负值同属该编码
  ——同族全部取值同一处理，**禁按分布裁剪/扩展**，实测分布只作证据）。
- **死亡面**：`hp_state ∈ {zero, terminal}` ∨ prop1=00 ∨ wrapper6 击杀播报 ∨ 结算 field105。
  消费方判死读 `hp_state`；`hp_raw` 只服务显示口径（确知 0 与"哨兵未知"的区分），
  `visibility.hp_raw`（AoI 物化快照）不是死亡证据载体（维持显示域过滤 `0 < hp < 0xFF00`）。
- **字段缺省（旧产物）= legacy 语义**：仅 `{0x0000, 0xFFFD}` 为终态，−1/−2 等负值仍是
  "未证明哨兵"（消费方不得在缺省路径上把全族放宽为终态——全族语义**只能**经字段获得）。
- **动因**：消费方只认 {0x0000, 0xFFFD} 会把 −1/−2 档死亡判成存活（血量冻在最后正值、
  装填条继续外播）——分歧实例、证据与消费方义务见
  [wotbtools-cross-reference.md §七](wotbtools-cross-reference.md)（含消费方约束与验收样本 §七.1）。
- `PlaybackData` v2 / `AiReviewFacet` v1 形状不变（additive 字段；旧产物字段缺省即旧口径）。

## 10. 开局战斗装载（additive，2026-10-30）

`VehicleTrack` 新增 `loadout: Option<VehicleLoadout>`（缺省 = 无 Type5 loadout framing）。
`VehicleLoadout` 是 Type5 `0A` item 描述符块 + `0B` 配件串的**同一次解析产物**：

- `equipment`：9 槽配件 ID（变长串按原序填入、空槽补 0；`0` 非法件）；
- `equipment_count` / `equipment_ids`：实装件数与线序实装 ID（不含补 0）；
- `items`：原始 14B 描述符（恒保留，供未解码 payload/回滚诊断）；
- `consumables`：前 3 条描述符（位置契约）；
- `provisions`：其余条目中 payload 尾 `f32 -1.0`（`00 00 80 BF`）者；
- `abilities`：其余无静态尾标记的条目（模式额外能力，如 GravityMode `0x67`；**不是给养**）。

每条 `LoadoutItem` 携带 `index/kind/wire_code/state/payload_raw/logical_id/family`；`logical_id`
只在已证线码上出现（WotbTools 11.19 生产映射 + 本仓 11.20/11.21 补给块扩展 + 客户端坦克
百科目录），未闭合线码 `None`（raw 保留）；`family` 仅对 `kind=Provision` 食物族有值（补给系别族，
供消费方按 `(family, logical_id)` 选图标与名称，其余 `None`）。`consumables[].logical_item_id`
（Type32 生命周期）共用同一张消耗品表。

**兼容面**：`loadout_items`（raw）与 `equipment`（9B）字段保持原形状/原值；新字段 additive，
旧消费方忽略即可。**消费方注意**：WotbTools 现有 `toLoadout` 以 `loadout_items.length === 6`
为门禁，7 条布局（3 消耗品 + 1 模式能力 + 3 给养）会被整条丢弃——应改读 `vehicles[].loadout`
或按 `f32 -1.0` 静态尾分流。**已闭合**：模式能力 `0x67` = `gravityJump`/Thruster；消耗品
`0xA9` = `DYNAMIC_ARMOUR_SYSTEM`/armorMover；食物线码 `0x46`/`0x47`/`0x48`/`0x49`/`0x4A`/
`0x4B` 与波兰 `0x6D`/`0x6E` 于 2026-10-31 受控实验逐码独立取证闭合——线码与 `provisions.pb`
目录 id **无统一换算**，旧「103..110 逐项 −33」外推及对 WotbTools `0x48`/`0x49` 的"纠正"
已撤销（权威口径见 `wotbtools-cross-reference.md` §二）。当前语料所有观测线码均已闭合；
**未决**仅描述符 12B 内部计时/动态字段。

## 11. 消耗品状态与剩余时间（additive，2026-10-30）

`PlaybackData.consumables[]`（`ConsumableTransition`）新增：

- `state_name`：`INITIALIZED`（可用/未使用）/ `ACTIVATED`（激活）/
  `ACTIVE_ENDED_OR_COOLDOWN`（冷却）/ `TEARDOWN`（拆除）/ `UNKNOWN`；与 WotbTools
  canonical 名称逐字一致。
- `duration_s`：state 2 = 有效持续秒，state 3 = 有效冷却秒；其余 None。
- `ends_at`：`clock + duration_s`（激活结束 / 冷却结束）；播放时刻 t 的剩余 =
  `clamp(ends_at − t, 0, duration_s)`（Rust `ConsumableTransition::remaining_s_at(t)`）。
- `ever_activated`：该 `(eid, wire)` 在此事件前是否激活过——区分「未使用」与「用过后
  已就绪」（两者 raw state 均为 1）。
- `slot`：loadout 消耗品槽位 0..2（模式能力/未知线码 None）。

**门禁/边界**：state 2/3 的 `ends_at` 是派生值，服务器后续 `state3`/`state1` 覆盖它
（实测 state3 可比 state2+param 早约一个包钟；复活/重置时 state1 可提前）。已知给养线码
（state1/255、param=-1）原样透传，消费方按 `slot`/`logical_item_id` 过滤；未知线码仍 raw 保留。旧字段 `state`/`param`/
`logical_item_id` 不变，新字段 additive；WotbTools canonical DTO 需在 pin bump 时携带
`endsAt`/`duration`/`everActivated`/`slot` 才能显示倒计时。

## 12. 模块损伤、乘员状态与模块维修进度（Additive）

`PlaybackData.version` 保持 **2**，以四个可选数组（空则省略，additive）承载模块损伤、全车模块/乘员状态及自动维修生命周期；底层协议字节布局与验证依据见 [回放与射击逆向总集.md](回放与射击逆向总集.md) 第一篇 §3.3 / §3.10 / §5.3：

- **`module_damage_events`**（`collect_module_damage_events`，来源 `method38` 尾部组件表，仅作者射击；他人路径无此包）：
  每条记录 `{ clock, victim_eid, component_code, component, state_code, state }`。
  - `component_code` → `component`：`31` 引擎 / `32` 弹药架 / `33` 油箱 / **`34` 左履带 / `35` 右履带** / `36` 火炮 / `37` 炮塔旋转机 / `38` 观察装置 / `39` 车长 / `40` 驾驶员 / `41` 炮手 / `43` 装填手；`42` 与未知值保持 `unknown`（禁猜）；
  - `state_code` → `state`：`0`=`no_change`（命中但无新持久负面）/ `1`=`damaged`（受损或乘员受伤）/ `2`=`critical`（禁用族）/ 其余=`unknown`；token 区截断整包跳过（fail-closed）。
- **`module_crew_states`**（`collect_module_crew_states`，来源 Avatar `method16` 恒 22B）：
  覆盖全车模块/乘员状态事件，每条 `{ clock, vehicle_eid, state_code, component_code, component, state, related_eid }`（codeA 4=受损 / 5=禁用 / 8=油箱点火（仅 codeB=33）/ 18=自动自修→受损 / 19=完全修复 / 10=乘员震荡 / 22=乘员治愈）。
- **`module_repair_events`**（`collect_module_repairs`，来源车辆 11B Type32 `0xa4`/`0x9c`/`0xa0` + `prop7`/`prop9` 空数组清除，并排除区间内修理箱/多功能恢复包激活）：
  保留已确认的模块失效及自动恢复到受损的时刻，每条 `{ vehicle_eid, component_code, broken_at, clock, state }`（默认 `auto_repaired_to_damaged`）。
  - 履带（34/35）：需同实体同钟同侧 `0xa4`+`0x9c` 标失效，后续同侧 `0xa0` 与 `prop7`、`prop9` 空数组清除同钟确认恢复；
  - 观察装置（38）：`0xa4` 标失效，后续 `0xa0` 与 `prop9` 空数组清除同钟确认恢复（与 method16 state 5/18 同钟互证）；
  - `0xa0` 亦可表示新受损，必须匹配前置失效与同钟状态清除才输出；其余部件从明确的 method16 与消耗品读取恢复事件。
- **`module_repair_progress`**（`collect_module_repair_progress`，来源 Avatar `method19` 恒 25B，状态码 `7`）：
  记录禁用模块的维修倒计时采样，每条 `{ vehicle_eid, component_code, clock, progress_pct, remaining_s }`，仅接受已确认机械模块编号 `31..=38` 且 `progress_pct <= 100`、`remaining_s >= 0` 有限值。
- **键名与兼容边界**：`module_repair_events` 与 `module_repair_progress` 为唯一规范输出键名；历史履带专用名 `track_repair_events` / `track_repair_progress` 仅作为 serde **反序列化 `alias`** 兼容旧产物读取，**新产物不再输出**。录制端无对应通知时两数组均缺省省略。
## 13. 装填状态快照（Additive，2026-12-08）

`PlaybackData.version` 保持 **2**，新增可选数组 `reload_states[]`（空则省略，additive）。来源为
arena `updateArena` subtype 15/17 中**没有 f2 相位码**的条目（`reloads[]` 仍只承载带 f2 的相位，
语义不变）：

- 每条 `{ clock, eid, duration_s, count }`；
- `count` = 该时刻服务器**已装填发数**（f4）：开局 = 满弹夹容量（单发 1、弹夹 = `burst_size`），
  之后随开火/补弹变化（GSOR 1008 等弹夹车中途中在 1↔N 变化）；
- `duration_s` = 该状态下**下一发的装填节奏时长**（f3）：单发车 = 完整装填；弹夹/弹鼓 = 当前生效的
  装填间隔——满弹为夹内间隔（GSOR 2.5s）、空夹为整夹/补槽时长（GSOR 14.486s）；含消耗品/乘员修正。
  **不得**把它当作恒定的整夹时长（如 `reload_effective`）使用；
- 开局 subtype 17 列表 = 本方全队满弹清单；之后在装填完成与装填时长变化（如 95.33s 激活
  ADRENALINE，0.1s 后下发 6.057→5.263s）时更新。

**存在性语义**：这是“装填状态已知”的权威证据。整场未开火的本方车只有这一路遥测（无 f2 相位），
消费方**不得**把它当作“无装填遥测”而隐藏整条装填 UI；也不得把时长/发数反推给敌方（协议只广播
本方全队）。推荐消费：把每条快照作为 `phase=0` 的 count 快照并入逐发状态机，只更新已装填发数，
不生成装填相位、不伪造 f2 码。

**证据与回归**：16 个样本中无 f2 条目占装填族 30–40%（J39 87/234）；开局 `count` 与客户端
`burst_size` 逐车一致（Kranvagn 3、GSOR 2/3/4、单发 1）。`crates/replay-core/tests/
playback_reload_states.rs` 用 `2.wotbreplay`（整场零射击）锁定该投影；真实 KV2 回放的
vk3001p（零射击）由 `reload_states` 在 `t=0` / `t=95.43` 给出 1 发满弹状态。

## 14. 战斗模式与并驾齐驱系数（additive，2026-12-08）

`PlaybackData` 新增两个可选字段（`PlaybackData.version` 保持 **2**；空时省略）：

- `game_mode?: string`：`UpdateArena` 子类型 **18 = GAME_MODE_DATA**（UpdateArena 字段 17）
  内的模式内部名（f5 字符串）。实测值：`training` / `rating` / `regular` / `Lunar`；
  Equalizer 模式为 `pure_equalizer`。取最后一条非空值（同一场可能多次广播）。
- `tier_equalizer?: TierEqualizerEntry[]`：`UpdateArena` 子类型 **26 =
  TIER_EQUALIZER_DATA**（UpdateArena 字段 24）。客户端 descriptor：
  `TierEqualizerData { vehicles_data = 1 map<uint32, TierEqualizerVehicleData> }`，
  `TierEqualizerVehicleData { armor_factor = 1 float, piercing_power_factor = 2 float }`
  （wire type 5 / fixed32）。条目 `{vehicle_id, armor_factor, piercing_power_factor}`，
  按 vehicle_id 排序、只保留正有限值、同 id 后到覆盖先到。
- `vehicle_id` 是**战斗局部车辆编号空间**（与 VEHICLE_LIST / 击杀三元组同域），不是实体
  eid、不是 tank_id；跨表映射需经 VEHICLE_LIST。消费方当前优先用逐场值，缺该车条目时回落
  客户端静态 CSV（`tank_cache`/`tank/{id}.json` 的 `equalizer`），两者都缺则**不缩放**并
  如实提示，不得用 1 或统计推断冒充。
- 真实 Equalizer 回放本地尚未取得，子类型 26 只有按客户端 descriptor 构造的结构测试
  （正例/空/截断/未知字段）与现有回放的 `game_mode` 实测；`tier_equalizer` 在非该模式的
  样本中缺省。CSV 侧车与逐场广播的完整数据链见
  [game-data-sources.md](game-data-sources.md) §2.11。

