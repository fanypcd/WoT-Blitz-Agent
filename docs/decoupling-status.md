# 解耦：BlitzKit → 本机客户端自产（现状与已定案差异）

> **权威总账与完成度**见 [data-inventory.md](data-inventory.md)；**数据来源与换源回归三门**见 [game-data-sources.md](game-data-sources.md)（§5.2b）；
> **GLB 实现铁律与逐维度对照**见 [local-model-export.md](local-model-export.md)。本文只保留四块独占知识：**解耦现状导语**、
> **已定案口径（C1–C4）**、**封面图命名域与防串车护栏**、**BlitzKit 侧不可复刻基线**。

## 1. 解耦现状导语

运行期 11+1 项核心数据已全部由本机客户端 DVPL 解包与自产管线承接（`tanks.pb` / `models.pb`、自产 GLB、客户端 `@2x`
封面图均已转正），BlitzKit 退居**交叉校验对象**与两处休眠缺失兜底。`data/tank_id_bridge.json` 现含 **742** 条并已证明
可纯客户端重建。与 BlitzKit 全量对照剩余 **122 处**差异且全部定性：119 枪序研发序口径 + 1 处 `10625` `explosion_radius`
（BK 错值，随换源修复）+ 2 条名称（补表兜底）；详见 [data-inventory.md](data-inventory.md) 与 [game-data-sources.md](game-data-sources.md) §5.2b。

## 2. 已定案口径

### C1 数据模型塌缩（项目侧缺陷，已修复）

`TankModelInfo` 删除旧的“map 迭代序先到先得”标量 `track_thickness`/`track_origin`，改为
`tracks: BTreeMap<module_id, TrackModelData{thickness, origin}>` **逐底盘保留**（field5 map key = 底盘 `module_id`，与
`tanks.pb` `tracks[].module_id` 同域）。消费端（`src/wargaming/tank_configs.rs`）按**顶级底盘**（`tracks` 末位）语义选取，
pb 省略全 0 origin 时归一化为 `(0,0,0)`；`TankFullData.tracks` 与 `GunModelInfo.thickness` 本即逐模块完整。

- **影响面**：6 辆厚度/原点逐底盘不同（`4369` / `5729` / `12081` / `18305` / `21569` / `21825`）+ 原点不同 `6721`，
  共 7 辆 `tank/{id}.json` 改取顶级底盘值，其余车辆逐字节不变（738 辆验证基线；现行名册 742 辆）。
- **同构三角与测试**：`extract_vehicles.py`、`emit_vehicle_pb.py`、`compare_vehicle_data.py` 已按新 schema 同步，tracks map
  零新增差异；`parse_models_pb_armor_boxes` 锚定 IS-7（单底盘空 origin→`None`）与 4369（双底盘 `10.0`/`15.0` 逐条保留）。

### C2 车辆/模块本地化名的客户端缺口

与 BK 名称差异仅 **2 条**（对照总差异 `122 = 名称 2 + 枪序 119 + explosion_radius 1`），名称面由两源共同覆盖（[game-data-sources.md](game-data-sources.md) §2.2）：

- **随包基础快照** `Data/Strings/<lang>.yaml.dvpl` + **运行时本地化覆盖层**（`%LOCALAPPDATA%/wotblitz/DAVAProject/cache/localizations/`，
  per-user 运行时缓存，需客户端登录同步；BP 车在 `camouflages.yaml` 注册、名字键 `<stem>_Custom[_short]` 只在覆盖层中，专名跨语言同形，
  提取器作缺键回退且只收拉丁值）。
- **残差 2 条**（两源皆无、BK 自建名）：1 枪（`_90mm_KwK_E_L56`，Tank 881 Edelweiss）+ 1 履带（`chassis_WZ-135G_FT`，Tank 2161 WZ Blaze）→ 补充表兜底。
- **4 条名称提取规则**：① 段前缀按字面查（`gb_vehicles` 与 `uk_vehicles` 并存，禁裸键跨系碰撞，如 `_47mm_3pdrAP` 在 usa 段为 `"None"`、
  uk 段为 `'QF AP Mk. IIIT'`）；② A/B 变体（如 `_75mm_M61AB`）仅在基础键真实存在时回退；③ YAML 转义解码（`ä` 等）；④ 转义感知的值捕获
  （避免 `\"` 截断，如 `Maybach HL 295.003 \"Somua\"`）。另 `list.xml` 的 `userString` 键与模型名不同有 7 例，`GB01 Medium Mark I` 的 tags 缺类别词。

### C3 `hull_traverse`（pb field27）与客户端非同量

`blitzkit.rs` 解码 field27 → `tank_resolver.rs` 换算 deg/s 落 `tank_cache.json` 并由 API 透出，但**前端零引用**，且数值与客户端
chassis `<rotationSpeed>` 非同一物理量（T-34：16.5 vs 46 deg/s）。结论：客户端车体原地转向权威值取 chassis `<rotationSpeed>`，field27 仅作历史对照保留。

### C4 BlitzKit 弹种集合差异

BK 侧弹种集合与客户端不一致（含 `7009`/`12929` 弹种 id 偏移）的根因是 BK 按 gun module 塌缩与孤儿弹种族；以共享炮 `<shots>` 为权威后客户端
0 配对失败（[game-data-sources.md](game-data-sources.md) §2.2）。

## 3. 封面图：客户端剥壳字节（命名域与素材差异）

现役来源为 `tools/export_tank_icons.py --all`（11.22 实测 **742/742 全命中 `big` 档且全为 `@2x` 高清档**）→ 同步进
`data/cache/tank_images/` 随包物化。`src/web/assets.rs` 的 `tank_image_handler` 运行期懒下载退为缺失兜底（休眠，仅限 `web-debug` 本地调试）。

- **`@2x` 为真实高分辨率档**：高频细节为 1x 双三次上采样的 **1.33–1.54×**，11.22 全 742 辆 100% 覆盖（1x 仅作缺失回退，`--use-1x`
  可显式回退）；画布分 `512×256` / `256×256`（1x 为 `256×128` / `128×128`），消费方统一按 `crops.json` 的逐车 `canvas_w/canvas_h` 计算展示框。
- **与 BK 同源复核**：同一幅原画（alpha 轮廓 100% 一致，轮廓 IoU 中位 **0.986**，灰度均差中位 **1.76/255**），客户端为原始 DVPL
  剥壳无重编码字节，保真度只升不降。

### 3.1 来源与形态

| 项 | 值 |
|---|---|
| 大图标 | `Data/Gfx/UI/BigTankIcons/<name>.packed.webp.dvpl`（11.22：2,342 个 = 1,171 基础 + 1,171 `@2x`，另有 `_skinN`） |
| 小图标（兜底） | `Data/Gfx/UI/BattleScreenHUD/SmallTankIcons/<name>.packed.webp.dvpl`（1,474 个） |
| 容器与分辨率 | DVPL 壳内即裸 `RIFF…WEBP`（剥壳不重编码）；默认 `@2x` `512×256`/`256×256`，1x `256×128`/`128×128`，小图 `128×32` |

### 3.2 命名域与权威声明源

图标文件名是独立于模型名与显示名的第三套命名（不规则对应实测样本）：

| 模型名 | 图标名 | 差异 |
|---|---|---|
| `Ch01_Type59` | `china-Type59` | 丢 `Ch01_` |
| `Ch_WZ-112v2` | `china-WZ-112v2` | 丢无数字前缀 `Ch_` |
| `GB10_Black_Prince` | `britsh-BlackPrince` | 丢 `GB10_`、去下划线、国家标签拼错 `britsh` |
| `StuGIII` | `germany-StugIII` | 大小写不同 |
| `Oth08_WH_Vindicator` | `other-Oth08_Vindicator` | 丢中缀 `WH_` |
| `S04_Lago-I` | `european-S04_Lago_I` | `-`↔`_` |
| `Oth10_WarDuck` | `WarDuck` | 无国家前缀 |
| `Sherman_Jumbo` | `usa-M4A3E2_Sherman_Jumbo` | 混入显示名 `M4A3E2` |
| `M48A1` | `usa-M48A1_Patton` | 显示名 "M48 Patton"，第三种拼法 |

- **权威声明源**：主路径读 `3d/Tanks/Parameters/<nation>/<stem>.yaml.dvpl` 的 **`bigIconPath` / `smallIconPath`**
  （`~res:/Gfx/UI/BigTankIcons/<名>`），按**整文件名（含国家标签）精确解析**（避免 `ussr-IS_2` 归一化后撞上 `china-IS2`），
  全量由声明源命中（唯一特例 `KV-1s-BP` 声明 `ussr-KV_1s_BP.china`，去资源后缀后再精确命中 `ussr-KV_1s_BP`）。
- **备选梯子与唯一性护栏**：仅声明缺失时按序回退 `camouflages.yaml` → `list.xml` → 模型名去前缀变体 → stem+显示名词 →
  人工别名表，皮肤变体压底；弱来源加唯一性护栏（如 `T34_hvy` 全名 `"T34"`、`Chi_Ha` 短名撞他车即弃）。

### 3.3 曾纠偏的 3 处误挂与禁模糊匹配护栏

- **3 处跨车误挂（接入 `bigIconPath` 后纠出）**：`T-34` 曾误挂 `china-T34`、`T-28` 曾误挂 `usa-T28`、`ST-I`（10753）曾误挂
  `ussr-R63_ST_IBD`（实为 `T-2020` 20993）；现已分别更正为 `ussr-T-34` / `ussr-T-28` / `ussr-ST-1`。
- **3 处提取缺陷与禁模糊匹配**：已修索引侧对称剥前缀/皮肤后缀（`IS-4` / `Indien_Panzer`）、禁小图标压掉大图（`112 Glacial`）、
  补 3 条别名（`CDC` / `112_event` / `Tiger_I_GuP`）。**严禁启用模糊匹配**：实测会落到别的车（`PzV_PzIV`→`PzIV`、
  `GB24_Centurion_Mk3`→`Oth41_Centurion_Mk3_S2`），宁可留空也不串车；派生键另加“剥编号须留 ≥2 词”约束（防 `T34_hvy`→`hvy` 误撞 `T1_hvy`）。

## 4. BlitzKit 侧不可复刻基线（不再算待办）

| 类别 | 规模 | 内容 |
|---|---|---|
| 几何 | 2 辆 | `Ch52_WZ_122_6_F3` 元素装配重写；`М4А3Е8_ВР` 的 windows-1252 mojibake |
| 贴图相位 | 158 槽位 | BlitzKit 的 PVR 读法比容器布局晚 16 字节（8 px U 向） |
| MR 金属度位 | 1,011 槽位 | BlitzKit 的 MR.B 对不上客户端任一贴图通道（本仓取 `baseRMMap` ch1） |
| 图片条目 | 4 辆 | BlitzKit 重复/悬挂的 image 条目（内容相同） |
| 材质名 | 2 辆 | 纯命名差异（贴图槽与路径逐字相同） |
| 序列化 | 735 / 567 / 77 | 采样器省略默认值；accessor 与 mesh 去重策略 |
| `alphaMode` | 13 辆 / 14 材质 | BlitzKit 侧判据误差（10 例漏判 MASK、4 例常值 255 多判 MASK） |

逐维度实测对照见 [local-model-export.md](local-model-export.md) §3/§4/§5。常用复跑命令：

```bash
python tools/export_tank_glb.py --all --texture-mode semantic --jobs 8
python tools/export_tank_icons.py --all --allow-small && python tools/export_tank_icons.py --emit-crops
python tools/extract_vehicles.py --all && python tools/emit_vehicle_pb.py --emit-supplement && python tools/emit_vehicle_pb.py && python tools/compare_vehicle_data.py
```
