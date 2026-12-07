# 客户端坦克悬挂（Suspension）逆向：处理链与逐车数据面

> 分析对象：Steam PC 版 `wotblitz.exe`（32 位 PE，2026-09-02 build，
> image base 0x400000，72,718,336 B）＋客户端资源 `Data/`（DVPL 解码）。
> 目的：3D 回放里「履带/负重轮离地」要做成**客户端同构**——车体 = 回放记录位姿、
> 负重轮/履带由悬挂逐帧解算（车体侧已在 WotbTools 回退定稿，见其
> `docs/features/battle-playback.md`）。本文只记**可复现的事实与锚点**，不猜公式。
>
> 记法：`RVA` = 该字符串在客户端镜像中的地址（本文所有值都来自**字符串位置**，即
> `类::方法` 断言/日志字符串与节点绑定格式串——它们可再验证、也是下一轮 objdump
> 定向反汇编的 xref 锚点；**不是**函数入口地址）。方法：PE 段表映像 + 全文件字节扫描。

## TL;DR

1. **客户端把悬挂拆成三个逐帧系统**：`SuspensionSystem`（总成/履带垂挂）、
   `SuspensionWheelsSystem`（负重轮）、`SuspensionTrackSystem`（履带 chunk 渲染），
   每车另有 `SuspensionComponent` / `SuspensionWheelsComponent` /
   `SuspensionTrackComponent` 三件。**车体不在其中**——车体吃回放记录位姿。
2. **逐车悬挂数据是现成的**（早年“XML/sc2/Parameters 三处全查空”旧结论不成立：XML/sc2
   确无参数，但 `Data/3d/Tanks/Parameters/<nation>/<stem>.yaml` 的 `suspension:` 块完整，
   含逐轮数组 `wheels`——**11.22 起 7 辆改 `physicalWheels`**，见 §3.2——履带折线
   `left/rightTrackChain(s)`、弯曲/铺放系数；仅逐轮半径/连杆/枢轴等几何由模型节点现算）。
3. **逐轮几何（半径/连杆/枢轴）不 authored**：由 `SuspensionGenerator`（`GenerateSuspensionSegments`
   / `GenerateWheelsClosestUpperPoints` / `GenerateUpperPointsSupportWheels`）与
   `SuspensionUtils::GetSuspensionWheelsInfo` 从模型节点现算；履带形变是"chunk"（`TrackChunkGenerator`）。
4. **逐轮/逐带怎么动已还原**（第二轮，§六）：负重轮 = **纯竖直平移**，夹到
   `[pz−b, pz+a]`（`wheels` 的两条 f32 = 行程上下限，`flag` = 负重轮/非负重轮）、按
   `wheelsReactionSpeed` 限速；轮自转 = 绕骨骼局部 X 轴 `θ += Δs_side·k`（k 候选 1/r）；
   履带 = **运行时切 chunk + GPU 实例化**，每帧由「静止折线 + 逐轮偏移 + 悬空段垂弧/包轮 +
   铺地」得到 2D 链路，花纹按 `chassis.textureScale / chunkLength` 每米滚动。
   仍缺的（§五）：半径的构造口径、k 的构造、`chunkOffset` 写入者、`trackLayingInfo` 五项落位。
5. 本数据**已在分发面内**：`tools/export_tank_suspension.py` → 包内 `suspension/<tank_id>.json`
   （**11.22 现役 732/742 辆**；11.21 基线 728/738 辆，10 辆无块/禁用 fail-closed 不产出），
   前端求解器消费中（见 §七）。

---

## 一、处理链（二进制证据）

源码路径字符串给出工程结构（`C:/ba/tc/work/t/client/dava.framework/Modules/GameplayCommon/Sources/GameplayCommon/`）：

| 字符串 | RVA |
|---|---|
| `…/BattleCommon/VehicleSuspension/SuspensionGenerator.cpp` | 0x3238fa8 |
| `…/BattleCommon/VehicleSuspension/TrackChunkGenerator.cpp` | 0x32393c8 |
| `…/Components/SuspensionComponent.cpp` | 0x32432c8 |
| `…/Systems/SuspensionSystem.cpp` | 0x3249178 |
| `…/Systems/SuspensionTrackSystem.cpp` | 0x3249280 |
| `…/Systems/SuspensionWheelsSystem.cpp` | 0x3249488 |

`类::方法` 限定名（断言/日志字符串，作为 xref 锚点）：

| 字符串 | RVA |
|---|---|
| `SuspensionGenerator::GenerateSuspensionSegments` | 0x32390c0 |
| `SuspensionGenerator::GenerateWheelsClosestUpperPoints` | 0x32390f0 |
| `SuspensionGenerator::GenerateUpperPointsSupportWheels` | 0x3239128 |
| `SuspensionUtils::BuildWheelsRelativeTransform` | 0x3239230 |
| `SuspensionUtils::GetSuspensionWheelsInfo` | 0x3239284 |
| `SuspensionUtils::GetOriginalTrackBatch` | 0x3239308 |
| `SuspensionUtils::GetTracksEntities` | 0x3239348 |
| `SuspensionUtils::GetWheelsEntity` | 0x323936c |
| `SuspensionUtils::AddSuspension` | 0x3239390 |
| `Suspension::GetTrackChain` | 0x324241c |
| `SSuspensionParameter::RetrieveBinaryProperty` | 0x3242ae4 |
| `SuspensionComponent::SuspensionComponent` | 0x3243340 |
| `SuspensionSystem::ProcessHangingSegmentsBending` | 0x32490f8 |
| `SuspensionSystem::ProcessHangingSegmentsLaying` | 0x3249128 |
| `SuspensionSystem::Process` | 0x324920c |
| `SSuspensionTrackSystem::SetupChunkRenderBatch` | 0x32492f8 |
| `SSuspensionTrackSystem::SetupOriginalRenderBatch` | 0x3249328 |
| `SuspensionTrackSystem::Process` | 0x32493e8 |
| `SuspensionWheelsSystem::Process` | 0x3249528 |

关键断言（钉住数据契约）：

| 字符串 | RVA | 含义 |
|---|---|---|
| `wheelsComponent->wheelInfos.size() == suspension.wheels.size()` | 0x32392b0 | **`wheels` 数组与逐轮信息 1:1**（长度 = 该车每侧轮数） |
| `wheelsEntity->HasComponent<SuspensionWheelsComponent>()` | 0x324336c | 轮组是独立实体 |
| `trackEntity->HasComponent<SuspensionTrackComponent>()` | 0x32433a4 | 履带是独立实体 |

RTTI 类型名（`.?AV…@@`，均为字符串位置）：

| 字符串 | RVA |
|---|---|
| `.?AVSuspensionComponent@@` | 0x3c594bc |
| `.?AVSuspensionTrackComponent@@` | 0x3c5950c |
| `.?AVSuspensionWheelsComponent@@` | 0x3c59534 |
| `.?AVSuspensionTrackSystem@@` | 0x3c5a260 |
| `.?AVSuspensionParameter@@` | 0x3eb434c |
| `.?AVSuspensionSystem@@` | 0x3eb7f98 |
| `.?AV?$_Func_base@MABUHangingSegment@Suspension@@@std@@` | 0x3eb7fb8 |
| `.?AVSuspensionWheelsSystem@@` | 0x3eb7ff8 |

最后一行说明存在嵌套类型 **`Suspension::HangingSegment`**（"垂挂段"）：与
`ProcessHangingSegmentsBending` / `ProcessHangingSegmentsLaying` 对应，即**支座轮之间的履带段**
（悬空段）按 `trackBendingInfo` / `trackLayingInfo` 弯曲/铺放。高度只走地形面：
`[Landscape::GetHeightAtPoint] Trying to get height a…`（0x329e4c8）与
`memoryfile_landscape_height`（0x329e4a8）——全二进制里**只有这一个**高度 API 字符串。

## 二、节点绑定契约（模型侧）

绑定用的名字格式串（同一区块，RVA 连续，便于对照）：

| 字符串 | RVA | 说明 |
|---|---|---|
| `chassis_wheel_L_%.2d` / `chassis_wheel_R_%.2d` | 0x323abf8 / 0x323ac10 | 逐轮节点（编号从 01 起） |
| `chassis_track_L_%.2d` / `chassis_track_R_%.2d` | 0x323abc8 / 0x323abe0 | 逐段履带节点（多段模型用） |
| `chassis_track_L` / `chassis_track_R` | 0x3234e50 / 0x3234e60 | 整条履带（单段模型用） |
| `chassis_track_crash_L` / `chassis_track_crash_R` | 0x3234e70 / 0x3234e88 | 断带形态 |
| `chassis_wheels_L` / `chassis_wheels_R` | 0x3234f4c / 0x3234f60 | **运行时实体**（不是模型节点，见下） |
| `wheel_L_%.2d` / `wheel_R_%.2d` | 0x323ac28 / 0x323ac38 | 未定（同区块；或为旧命名/状态实体） |
| `state_entity_%.2d` / `%s_state_%.2d` | 0x323ac48 / 0x323ac5c | 未定（状态实体） |
| 正则 `^track_(?P<side>(R\|L))_(?P<index>([0-9]{2}))$` | 0x323ac6c | 履带段名解析（`track_L_00` 形态） |
| 正则 `^(.+?)_number_([0-9]+?)$`、`^(.+?)_number_([0-9]+?)_([0-9]+?)$` | 0x323ac9c / 0x323acb8 | 未定（编号名） |

**包内普查（本仓 735 辆 model.glb，节点名直接来自 sc2）**：

| 项 | 结果 |
|---|---|
| 有 `chassis_wheel_{L,R}_NN` | **735/735** |
| 有 `chassis_track_L` / `chassis_track_R` | 731/735 |
| 用**编号分段**履带 `chassis_track_{L,R}_NN` 代替整条 | 4/735（tank_id 11633 / 21057 / 21825 / 22305；如 Forest Witch = `_L_01` `_L_02`） |
| 有 `chassis_wheels_L/R`（复数，整组容器） | **0/735** ⇒ 它是客户端运行时建的实体，不是模型节点 |
| 每侧轮数（`chassis_wheel_L` 计数） | 1…22，中位 11（分布：6–15 占绝大多数，186 辆为 11） |

⇒ 前端按 `/^chassis_(track|wheel)_/i` 分离底盘与车体子树（WotbTools `playbackScene.collectGlbParts`）
在 735/735 上都有命中；多段履带的 4 辆走同一条正则（`chassis_track_L_01` 也匹配）。

## 三、逐车数据面：`suspension:` 块

> 口径说明：车辆 XML 与模型 `.sc2` 确无悬挂参数，完整逐车参数（车轮数组、履带折线、弯曲/铺放系数）位于
> `Data/3d/Tanks/Parameters/<nation>/<stem>.yaml`（DVPL）的 `suspension:` 块；几何（半径/连杆/枢轴）由模型节点现算。
> **读取须经 DLC 覆盖层**（`client_path()` / `resolve_client_path()`），因为 `packs/` 可能覆盖。

### 3.1 标量字段

| 字段 | 类型 | 样例（IS-7 / Maus） | 备注 |
|---|---|---|---|
| `enabled` | bool | true | 764 辆里仅 1 辆 false |
| `wheelsReactionSpeed` | f32 | 1.1 / 1.0 | 轮对地形的反应速度 |
| `chunkPrototypeExtending` | f32 | 0.1 / 0.1 | 履带 chunk 原型外扩（配 `TrackChunkGenerator`） |
| `trackBendingInfo.frontDriveWheel` | bool | false / false | 前驱？——false = 后驱动轮（与 `wheels` 末位 flag=0 的位置方向一致） |
| `trackBendingInfo.upperMin/upperFactor/frontFactor/backFactor/lengthPower/speed` | f32 | 0.28/0.59/0.4/0.25/0.5/0.9（IS-7） | 悬空段弯曲参数 |
| `trackLayingInfo.bendingFactor/lengthPower/pointCountPower/pressurePower/primaryPower` | f32 | 0.744/0.92/0.918/0.26/0.67（IS-7） | 履带铺放参数 |

### 3.2 二进制块（base64，**尾部带一个 0x0C 终止字节**）

编码是"base64 字符 + 0x0C 结束"（`Oth10_WarDuck` 的空块整串就是一个 0x0C）——解码前先去掉
尾部 0x0C。读取方为 `SSuspensionParameter::RetrieveBinaryProperty`（0x3242ae4）。

**`wheels`：每侧逐轮数组，每记录 12 B = `{u32 flag, f32 a, f32 b}`（小端）**

- 记录数 **== 该车每侧 `chassis_wheel_{L,R}_NN` 节点数**（已复核：IS-7 9/9、Maus 14/14、
  T-54 7/7、E 100 10/10；全量 yaml 侧 1…22、中位 11，与包内节点普查一致）。
  与断言 `wheelInfos.size() == suspension.wheels.size()` 互证：**逐轮 1:1，按节点编号序**。
- `flag`：`1` = 负重轮（参与逐轮贴地解算），`0` = 诱导轮/主动轮/托带轮（不参与）——
  IS-7 `0 1×7 0`、Maus `0 1×12 0`、T-54 `0 1×5 0`、E 100 `0 1×8 0`，SPHT `0 1 0 1 1 0 1 1 0 1 0`
  （三处 0 恰是 r≈0.15 m 的托带轮，见 §六.2）。
- `a`/`b`（两条 f32）：**= 行程上下限**（第二轮反汇编定案，见 §六.2：`a` 上行/压缩、`b` 下行/下垂）。观测：IS-7 全体 `0.13/0.13`；
  Maus 首轮 `0/0`、其余 `0.0406/0.0493`（含末位 flag=0 的主动轮带值）；
  T-54 同车两值 `(0.0723,0.0542)` 与 `(0.1238,0.0542)` ⇒ **逐轮 authored**，不是每车常数。
  普查（729 辆/7761 条）：`a` ∈ [0, 0.175]、`b` ∈ [0, 0.20]、中位各 0.07 m（厘米级行程）；
  SPHT（11 轮/侧）是最干净的样本：`flag` 与模型几何逐一对上（见 §六.2）。
- 空块合法：`other/Oth10_WarDuck` 的 `wheels` 为空（0 记录）而模型仍有轮节点 ⇒ 消费端
  必须 fail-closed 按"无 authored 悬挂"处理。

**11.22 起的新载体 `physicalWheels`（同一数据，逐轮 flow 列表）**：11.22 客户端对 7 辆
（`Ch17_WZ131_1_WZ132` / `S16_Kranvagn` / `PzVIB_Tiger_II` / `E-100` / `A124_T54E2` /
`GB144_Cutter` / `A201_Jezevec`）把 `suspension.wheels` 的 base64 块换成
`physicalWheels: [{down, movable, outside, trackIndex, trackOffset, up}, …]`（行内 flow
列表，仍在 `suspension:` 段内）。与旧记录的逐项对应（同车 11.21 ↔ 11.22 逐轮比对一致；
Tiger II 一处 `0.07 → 0` 属客户端数值修正）：`flag = movable ? 1 : 0`、`a = up`、
`b = down`。**`outside`/`trackIndex`/`trackOffset` 在 11.22 全量语料恒 `false/0/0`**——
内外侧/多履带分组语义未取证，导出器**非零即 fail-closed**（不猜分组）。解析见
`tools/export_tank_suspension.parse_physical_wheels`，回归
`tools/test_parse_physical_wheels.py`。

**`leftTrackChains` / `rightTrackChains`：`{ 段序号: 折线 }`，折线每点 12 B = `{f32 x, f32 y, u32 flag}`**

- 点数 ≈ 59–63（IS-7 63、Maus 61、T-54 62、E 100 61）；`x` 沿车长（模型系，m）、`y` 为高度（m）。
- `flag` 分布与小轮/托带位置相关（Maus 4/61、IS-7 2/63、SPHT 见 §六.2）——语义仍未定。
- 左右两份**不保证相同**：120 辆抽样中 89 辆逐字节相同、29 辆不同（非对称模型）；
  段序号 key 左右集合一致，多段（>1 个 key）在抽样里 1 例。
- 旧式 schema：85/764 辆用**单数键** `leftTrackChain` / `rightTrackChain`（字符串，非 map），
  645/764 用复数 map。两种键都在二进制里有（`leftTrackChain` ×3、`leftTrackChains` ×2
  处字符串），客户端两代都读。
- 这份折线就是履带的**静止形状**：`Suspension::GetTrackChain`（0x324241c）取用，
  悬空段（`Suspension::HangingSegment`）再按 `trackBendingInfo/trackLayingInfo` 弯曲/铺放。

## 四、数据覆盖与导出边界

本机 764 份 Parameters YAML 普查：有 `suspension:` 块 **730**（无块 34；`enabled: false` 1；单数键 `leftTrackChain` 85 / 复数键 `leftTrackChains` 645；缺履带链 0 / 空 `wheels` 1 即 WarDuck）。
现役资产包导出口径（`tools/export_tank_suspension.py`）：**11.22 现役 732/742 文件**（11.21 基线 728/738 辆），10 辆无悬挂块或禁用（含 WarDuck 空块）按 fail-closed 不产文件，消费端回落"整台刚体"；`physicalWheels` 的 `outside/trackIndex/trackOffset` 非零亦 fail-closed。

## 五、未定项（第二轮后）

**已定案**（第二轮，详见 §六）：`wheels` 的两条 f32 = 行程上下限；`flag` = 负重轮/非负重轮；
逐轮解算与回写公式；轮自转机制与相位/花纹滚动的量纲；履带 = chunk 实例化 + 链路折线
（垂弧/包轮/铺地骨架与 `lengthPower` 幂次）。

仍缺（按对保真度的影响排序）：

1. **逐轮 `wheelInfos`（16 B/条）的构造处** —— 半径到底从哪个几何量算（骨骼？包围盒？）。
   影响：我们自己从模型算半径的口径；也是自转系数 `k` 的候选来源。
   入口：`SuspensionUtils::AddSuspension` 邻域（VA 0x7028b0 → 0x703220 → 0x709a50 /
   0x704800 / 0x708260 / 0x7053b0 / 0x7080d0）。
2. **自转系数 `k` 的构造**（§6.3 的记录 `+0x08`）：候选 `k = 1/r_i`（逐轮半径不同
   ⇒ 逐轮 k 不同，物理上必须如此才能让花纹与地面同速）。入口：写该 16 B 记录的代码
   （从 0x780ed0 的读侧反查）。
3. **`chunkOffset` 的写入者**（履带花纹逐帧滚动的驱动量）。已知每米 V 变化 =
   `chassis.textureScale / chunkLength`、`chunkOffset` 是 material 属性（VA 0x82de82 设置、
   0x82ddc1 读 `component+0x20`），但**全二进制找不到该字段的浮点写点**（`.data` 尾部为
   零填充，静态读不到初始化）。入口：`SuspensionTrackComponent` 的 vtable 槽位、或
   `0x83edf0`/`0x83ecc0` 一类"无直接 caller 的虚 Process"。
4. **`trackLayingInfo` 五项落位**（bendingFactor / lengthPower / pointCountPower /
   pressurePower / primaryPower）：Laying 的流程已确定（接触树 → 权重表 0x836360 →
   铺放 0x8366e0 → 段内 max），但公式项未逐一对上。
5. **射线语义**：`BulletRaycastManager::RayTest`（VA 0x74fc00）是否含静态物件（房子/残骸/
   桥）。影响：前端用高度场近似时，桥/残骸附近的差异大小。
6. 小项：`c = −fashion[+0x10c]·0.008` 的含义；`+0x29`/`+0x2a` 标志的精确定义
   （"本帧着地/上帧着地" vs 纯可见性，两份报告不一致）；履带折线 flag 语义
   （§三 3.2）；`TankSuspension`/`EnhancedSuspension`/`Vehicle Suspension`/`wheel_L_%.2d`
   等字符串职责（候选：模块名、状态实体、旧命名）。

**方法备注**：`.?AVSuspension*` 的 TypeDescriptor→COL→vtable 走链在本 build 不成立
（§一）；有效路径是 **`类::方法` 断言串 xref**（搜 `.text` 里内嵌的绝对 VA = `0x400000+RVA`）＋沿调用边展开。

---

## 六、处理链还原（第二轮，2026-10-10 三路并行反汇编）

记法与 §一 相同：VA = 镜像地址（0x400000 + RVA）。

### 6.1 总览：四个写者，各司其职

| 谁 | 写什么 | 触发 |
|---|---|---|
| 车体（回放记录位姿） | 整车根变换 | 回放数据 |
| **负重轮系统** `SuspensionWheelsSystem` | 逐轮骨骼的**位置 z**（竖直平移） | 逐帧（有轮可见时） |
| **车辆视觉状态系统**（自转在 0x780ed0） | 逐轮骨骼的**旋转块**（绕局部 X 自转） | 逐帧 |
| **履带系统** `SuspensionTrackSystem` | 链路折线 + material 属性（实例化链） | 逐帧 |

同一骨骼两个写者（z vs 旋转块）互不覆盖 —— 前端照这个分工做，最接近客户端结构。

### 6.2 负重轮：行程夹紧 + 限速的竖直平移

- 数据：`SSuspensionParameter` 布局 `+0x4 enabled` / `+0x8 wheelsReactionSpeed` / `+0xc chunkPrototypeExtending` / `+0x10 vector<12B>`；`RetrieveBinaryProperty`（`0x3242ae4`）是纯 memcpy（base64 → 断言末字节 `0x0C` → 断言长度 `%12 == 0` → 拷贝），语义全在消费侧。
- **`{u32 flag, f32 a, f32 b}` 定案**（`GetSuspensionWheelsInfo` VA `0x709d60` 输出 44 B/条）：`a` = 上行（压缩）、`b` = 下行（下垂），夹紧区间 `[pz − b, pz + a]`（`out+0x10`/`+0x14`）；`flag` = 1 负重轮 / 0 非负重轮（SPHT 11 轮/侧 `0 1 0 1 1 0 1 1 0 1 0` 逐一匹配 3 个 r≈0.15 m 托带轮、首 r=0.24 诱导轮、末 r_x=0.315 主动轮）。逐轮记录：`+0x00..0x08` 挂点（骨骼 `+0x10`）、`+0x0c` 半径（`1.0f / wheelInfos[+8]`）、`+0x10/+0x14` 下/上极限、`+0x18` 目标 z、`+0x1c` 原始 pz、`+0x24` 骨骼索引、`+0x28` flag、`+0x29/+0x2a` 标志（见 §五.6）。
- 逐帧（本体 `0x8344a0`，解算 `0x837c90`，回写 `0x836060`）：① 逐轮点-视锥剔除（挂点 + 半径 + 0.01）；② 竖直射线 3 条（轮底 + 两侧 ±45° 抬 `(1−cos45°)·r`，z 跨 `[(pz−b)−r−base, pz+a]`）映回局部取 max：`target = Tz + min(pz+a−Tz, maxHit)`（`Tz` 经 `BuildWheelsRelativeTransform` `0x3239230` 静态轮组→车体变换）；③ 回写 `newZ = clamp(boneZ + copysign(min(|Δ|, wheelsReactionSpeed·dt), Δ), pz−b, pz+a)`（死区 0.001 m，首次可见直接吸附）；④ **纯竖直平移**：只写骨骼 `+0x18`，四元数原样回写（无摆臂、无弹簧/阻尼项）。

### 6.3 轮自转（另一系统）

- 载体 `0x780ed0`：逐轮 16 B 记录 `{+0x04 骨骼索引; +0x08 系数 k; +0x0c 累计角 θ}`，`θ = wrap(θ + s·k + c)`（wrap 到 ±2π），把 `(cos(−θ/2), 0, 0, sin(−θ/2))` 写进骨骼旋转块 ⇒ 绕局部 X 轴自转；`s = (侧==0) ? sA : sB`（`fashion[+0xe4]`/`[+0xe8]` 左右纵向位移增量），`c = −fashion[+0x10c]·0.008`（未定），`k` 物理约束指向 `1/r_i`。与 §6.1/§6.2 独立叠加（悬挂写 z、视觉写旋转）。

### 6.4 履带：运行时切块 + GPU 实例化 + 链路折线

- **表示**：`TrackChunkGenerator::GenerateChunk`（`0x708260`）切出一份 chunk 原型（长 = `chunkLength`，两端外扩 `chunkPrototypeExtending`=0.1），行驶时 `SetupChunkRenderBatch`（`0x82db10`）设 `INSTANCED_CHAIN` + 5 material 属性（`SetupOriginalRenderBatch` `0x835a00` 反操作），每帧 instanced draw ≤64 实例，顶点由着色器按链路折线摆（`instanced-chain.slh` + `materials-vertex-processing.slh`）。
- **每帧链路**：2D `(x=车长, y=高)` 链点（8 B/点）+ `vector<Suspension::HangingSegment>`（16 B `{kind; i0; i1; aux}`）；流程：轮行程偏移（`chain[i] += wheelInfo.(+4,+8)`）→ 悬空段铺开（`0x8366e0`）→ **Bending**（`0x833e60`）→ **Laying**（`0x834090`）→ 复位标志。主干公式：
  - 相位：`phase += ±|v|·dt·(speed×100)`，clamp `[0,1]`，符号由 `frontDriveWheel == (v>0)` 定；
  - 垂弧（`kind==4`）：`p[i] += (t − t²)·k·n`；包轮（其它 kind）：`y = max(y, cy + √(r² − dx²) + param)`；
  - 段系数：`f = (A + v)·dist^P`（`P = lengthPower`、`speed`、`frontDriveWheel` 已定，`A`/`v` 对应 upperMin/upperFactor/frontFactor/backFactor 高置信候选）；
  - 花纹 V：`V[i] = V[i−1] + (Δs/chunkLength)·scale`（`scale` = `chassis.textureScale`，滚动 = `chunkOffset` 见 §五.3）。**实测口径**：`scale/chunkLength` 属客户端 `instanced-chain` V 空间，与导出网格的图集式 per-link V（每 V ≈ 1.56 m）相差 3.4~19×（中位 4.5×）；消费侧正确口径为**逐带实测沿带 dV/ds** × **底段走向**（30/30 底段车尾→车头）。因导出履带 V 跨多 wrap（如 KRV 1.55→4.39），UV 偏移须作用于**整带同一相位**（禁逐顶点取模），且绕带缝差为整数周期（如 9.000）无撕裂。authored 网格为长直段低模（KRV 24 横截面、Maus 最长直段 7.6 m），不细分导出属消费端已知近似；`chunkLength` 可由折线平均段长推出（IS-7 63 点 15.14 m / 0.244 m，SPHT 62 点 14.24 m / 0.233 m）。
- **接触来源**：履带不采样地形；负重轮着地判定走碰撞平面集合测试（`dot(n, wheelPos) + d > r`，VA `0xe5d7d0`）；`Landscape::GetHeightAtPoint` 仅由物理 8 角足迹探测（VA `0x6e5280`）调用 ⇒ 前端只需逐轮接触结果。

### 6.5 呈现层的其它事实

- `treadParameters`（forceManualWidth/manualWidth/manualSpace/texturePath）为 **TreadSystem 地面履带印**（`DECAL_TREAD`、`Draw Treads`），非车体履带贴图参数；断带形态为 `chassis_track_crash_L/R`，多段履带（4 辆）对应 `leftTrackChains` 多 key；包内模型自带履带材质/贴图（~180 顶点/侧），前端直接形变与滚动 UV 即可。

---

## 七、实现含义（分级路径）

**本仓（数据面）——已落地**：`tools/export_tank_suspension.py` → 包内
`suspension/<tank_id>.json`（**11.22 现役 732/742 文件 / ~2.2 MB**；11.21 基线 728/738 文件；
回归 `tools/test_export_tank_suspension.py`、`tools/test_parse_physical_wheels.py`）：
- **必须导出**：`wheels`（`flag/a/b`，含 11.22 `physicalWheels` 映射）、`left/rightTrackChains`
  （单/复数两种键式，见 §3.2）、`trackBendingInfo`、`trackLayingInfo`、`chunkPrototypeExtending`、
  `chassis.textureScale`（读取经 DLC 覆盖层 `client_path()`）；
- **前端从 GLB 现算**：逐轮半径/挂点、`chunkLength`（折线平均段长）、履带周长与履带网格；
- **fail-closed**：无块或空 `wheels`（10 辆）→ 不产文件，消费端回落"整台刚体"。

**WotbTools（前端）——T1/T2/T3 已接线**：求解器 `scene/suspension.js`；**T4 已知缺口**为铺地权重表、
`upperMin/front*` 系数落位、物理射线 vs 高度场、`chunkOffset` 写入者与 `k/c` 构造（§五 1–6）。

| 级 | 内容 | 状态 |
|---|---|---|
| **T1 动作层** | 逐轮自转 `θ += Δs_side/r`（局部 X）+ 履带花纹 UV 滚动（逐带实测 dV/ds，整带同相位取模） | ✅ 已落地 |
| **T2 贴地层** | 逐轮竖直平移 `clamp([pz−b, pz+a])` + `wheelsReactionSpeed` 限速 + 首帧吸附 + 高度场采样 | ✅ 已落地 |
| **T3 履带形状** | 静止折线 + 逐轮偏移 + 悬空段垂弧/包轮 + 铺地近似变形既有履带网格 | ✅ 已落地 |
| **T4 客户端级** | 接触树/权重表全式、`chunkOffset` 驱动、`k`/`c` 项与静态物件（桥/残骸）射线碰撞 | 未实现（待 §五 RE） |

**姿态、摆放与地形核对结论（5 条工程结论 + 二进制锚点）**：

1. **滤波不是大间隙来源**：`filter.rs`（WGVehicleFilter2 移植）仅引入约 0.2 s 滞后，无系统俯仰偏差；大幅翘角来自车体姿态与坡肩/地形局部失配，仅靠轮行程（厘米级）无法吃掉，必须由 T3 履带折线形变承担。
2. **姿态链与旋转次序**：yaw/pitch 来自渲染滤波 60 Hz 输出 → `pose_kf`；客户端网络滤波层 `roll ≡ 0`（实机侧倾由本地物理层给），回放侧采用 packet 原始 roll（10 Hz 最近邻，快瞬态可有半采样步差异）；旋转复合次序为 **ZYX 内旋** `Ry(−yaw)·Rx(pitch)·Rz(−roll)`（实测验证，换序立即失配）。
3. **绕模型原点摆放（无偏置枢轴）**：平地水平采样下模型 `z=0` 平面与履带接地面重合，姿态幅度增大无单调抬升。客户端锚点：`VehicleTransformSystem`（`…/Systems/VehicleTransformSystem.cpp` RVA `0x324a5dc`；`::AddEntity` RVA `0x324a5f8` / VA `0x83c283`；`::RemoveEntity` VA `0x8405c5`；RTTI RVA `0x3eb8854`）经逐轴四元数构造器族（VA `0x8406a0` / `0x840c4e` / `0x842152` / `0x866138`，常数 `0.5` RVA `0x32356e4`、`2π` RVA `0x32356f0`、`FLT_EPSILON` RVA `0x3232a40`）将 `(x,y,z,w)` 写入 36 B 骨骼旋转块并置脏位 `0x2000000` / 标志 `0x2`，与轮自转写骨骼同机制。
4. **地形高度图同源且步长已对齐（D3）**：`Landscape::GetHeightAtPoint`（VA `0xe553b0`）与 `src/wargaming/map_assets.rs::parse_heightmap` 同源读取 `*heightmap*.dvpl`（8B 头 + 512² u16），均做边界裁剪 + 双线性插值；此前 `sampleHeight` 步长 `size−1` 与客户端 `size` 的 0.2% 偏差已按 [map-render-align-audit.md](map-render-align-audit.md) D3 对齐；36 图 `worldBounds` 全居中正方。
5. **两类真实差异（已知近似）**：① 桥面/码头/残骸等静态物件不在高度图内（客户端轮射线击中物件面，前端仅采地形）；② 512² 高度图 ~1.17 m 分辨率在陡坎处的局部穿插由 T3 逐轮/逐带解算吸收。

**相关已落地与超范围边界**：
- **地面履带印（已落地）**：`treadParameters` 与 `3d/Tanks/Common/images/*_tread.dx11.dds.dvpl` 已导出至资产包 `tread/`（见 [data-inventory.md](data-inventory.md)），由 WotbTools 几何贴花消费；
- **不实现 / 客户端无此机制**：断带物理不实现；悬挂无弹簧/阻尼项（客户端本身只有行程夹紧 + 限速，见 §6.2）。
