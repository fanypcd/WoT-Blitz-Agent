# 架构债：实施状态与残余清单

> 代码审查识别的结构性债项中，核心解析拆分、双射击路径收敛与 HTTP/配置下沉均已完成并经字节级回归
> 验证；前端已随产品分工冻结，本文聚焦实存的 Rust 残余架构债。

## 已完成架构债总表

| 项 | 落地形态 | 验证口径 |
|---|---|---|
| 1. `combat.rs` 拆分 | 拆为 `crates/replay-core/src/replay/combat/` 十一子模块（`events` / `pb` / `arena` / `collect` / `indexes` / `anchors` / `pitch` / `shots` / `chat` / `markers` / `nickname`），公共 API 经 `mod.rs` 再导出；`print_timeline`/`print_shots` 移出核心库到 `src/main.rs` | 样本 combat JSON 字节级一致 |
| 2. 作者/他人双路径合并 | 同构段收敛为共享实现（`turret_rel_at` / `pitch_from_prop2` / `shot_render_pack` / `tick_window_samples`），统一渲染窗口并修正过时注释，消除双路径漂移面 | 样本 combat / shots 字节级一致 |
| 3a. HTTP 层收敛 + 配置下沉 | 配置与装甲合成下沉至 `src/wargaming/tank_configs.rs`（消除解析层→查看器反向依赖）；查看器路由与资产伺服收敛至 `src/web/assets.rs`（`tank_image` 双实现合一）；`playback` 改走 resolver 注入 | 单元/集成测试 + 烟雾回归 |
| 3b. 前端路由懒加载与基础门禁 | 路由懒加载 + `vendor-three` 分包（首屏 970KB → 8.3KB）、`frontend/src/scene/glbRig.js` 提取 `poseFromYPR`、接入 ESLint 门禁 | `npm run lint` + `npm run build` |
| 次级性能与可靠性债 | `models_map` 改 `HashMap` 返回 `&'static`；穿透 resolution 改事件驱动 | workspace 测试 + clippy 零告警 |

## 前端遗留项（已冻结）

- `frontend/src/views/tankViewer.js` 巨石闭包的目录拆分（原 3c 项）随本仓前端只读冻结永久搁置，
  不在本仓实施。
- 本仓仅保留 `frontend/` 作 `cargo run --release --features web-debug -- web` 本地调试入口，产品前端归属见
  [README §与 WotbTools 的关系](../README.md#与-wotbtools-的关系)。

## Rust 残余架构债（未实施）

1. **批量扫描并发化**（`crates/replay-core/src/replay/scanner.rs`）
   - 当前批量扫描为串行实现，大规模语料扫描时受单核吞吐限制。
   - 建议：引入可选 `rayon` feature 提速原生批量扫描，`wasm32` 目标继续保持串行零额外依赖。

2. **核心库错误类型收敛**（`crates/replay-core/`）
   - 当前错误处理混用 `anyhow` 中文 `bail!` 与库内 `eprintln!` 诊断输出，消费方难以结构化分流。
   - 建议：以 `thiserror` 定义强类型 `ReplayError`（如 `NotBattleReplay` / `LayoutDrift` /
     `AmbiguousPairing`），库内诊断信息统一通过 notes 通道返回。

3. **事件昵称重复分配**（`crates/replay-core/src/replay/combat/events.rs`）
   - `CombatEvent.entity_name` 在每条事件构造时均 clone 一份玩家昵称 `String`。
   - 建议：改为共享 `Rc<str>` 或仅存 `eid` 并在输出边界联表查名。
