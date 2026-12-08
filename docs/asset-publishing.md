# 客户端数据导出与发布

## 1. 固定输入

- 为每个 dataset 保留独立客户端快照。记录 `version.txt.dvpl` 的客户端 build、DLC 清单和 DX11 正文的 SHA-256、动态本地化，以及源快照的逐件清单。SmartDLC 从基础客户端快照应用对应槽位的覆盖层。覆盖写入使用原子替换，避免改写基础快照的硬链接。
- 设置 `WOTB_CLIENT_SNAPSHOT=1`。所有导出器传入同一份只读 `Data` 或显式的本地化目录。`apply_data_version.py` 和 `finalize_data_version.py` 自动进入此模式。
- 增量以线上 `versions.json` 所指的不可变 release 为包基线。先比对 release ID 与 manifest SHA-256。`release/test-data`、本地历史候选和不同客户端版本只能用于各自环境。

## 2. 导出完整候选包

1. 用 `plan_data_version.py --strict` 对照旧、新客户端快照，提供完整 `--tank-bridge`。`--preview-bridge` 只补充预览车辆。新车用同一快照生成 `tanks.pb`、`models.pb` 和 `gun_mask_slices.json`，通过 `apply_data_version.py --pb-dir ... --gun-mask-slices ...` 接入。版本变化涉及对战地图时重走地图派生链。[*数据源和格式*](game-data-sources.md)
2. 增量使用 `apply_data_version.py`。逐车模型、碰撞、断带及涂装相位由模型导出器一起生成。全量从源缓存使用 `scripts/export_asset_pack.py`，先更新模型、封面与内容框、配置器、弹种、履带印、悬挂、炮声和地图缓存。重打包会覆盖 ground，之后依次运行俯视合成、地图变体物化、2D 底图导出和 manifest 重算。俯视缓存必须带 `ground=true`。[*地图派生顺序*](game-data-sources.md#55-俯视合成均衡档地面的朝向契约与重烘)
3. 按变化重导 `camouflage/`、`attachments/`、`garage/`。涂装注册集变更须跑 `export_tank_camouflage.py --all`，再用 `--runtime-from` 生成发布版。使用同客户端的 `--localizations`。挂件与车库各有独立导出器和逐件 inventory。要复用整个资源域，先验证客户端文件和它消费的本地化没有相关变化。
   目录名（`names`）按客户端语言表 + 动态本地化载荷重算：`export_tank_camouflage.py --refresh-from <线上同字节 runtime 包> --localizations <cdn-localizations> --localizations <dynamicContentLocalizations-<slot>>` 只重写 `index.json`/`inventory.json`，其余文件硬链接不变。动态本地化载荷是累积的，名字键对所有带涂装域的版本一致有效；基线缺键会让版本比对出现 identity 幻影差异，发现后应在**所有**带涂装域的数据集上以同一份载荷统一刷新，而不是逐对修补。
4. 在未 stamp 的候选包运行 `python tools/finalize_data_version.py --pack <candidate> --game-data <snapshot>/Data`。增量传入之前使用的 `--plan`。检查器按源文件平面要求必要的 `--camouflage-dir`、`--attachments-dir` 和 `--garage-dir`。它从实际 `tanks.pb` 全量导出断带，并从同版图集重导七个 UI 组，校验逐车模型/相位覆盖与全部 24 张模块和乘员伤情图标，再重算 manifest。源 SC2 读取失败或导出异常会终止发布。只有源文件确实没有断带网格的车辆可通过导出状态记录缺省。

**旧版补件**可以用冻结客户端独立重导一个资源域。旧版缺少可信客户端来源时保留现有线上 release，并在总账记录缺口。禁止用其他版本的几何文件填齐计数。

完整重打地图包后，用同 generation 的俯视缓存和客户端底图继续生成派生文件。渲染缓存如仍在旧包的 `overhead/` 中，先用 `archive_overhead_bake.py --clear-pack` 成对归档。

```bash
python scripts/export_asset_pack.py --data "$data" --out "$pack" --map-index map_index.json
python tools/composite_overhead.py --pack "$pack" --all --write --render-dir "$renders" --base-dir "$data/cache/maps"
python tools/materialize_destructible_variants.py --pack "$pack" --map-index map_index.json
python tools/export_2d_basemaps.py --pack "$pack"
python scripts/export_asset_pack.py --data "$data" --out "$pack" --refresh-manifest
```

## 3. 发布、回读和回滚

1. 用 `asset_overlay_bundle.py prepare --complete --base-manifest <origin-manifest> --overlay <candidate> --bundle <delta.zip>` 生成完整 manifest 对应的字节差异。已独立验证的同版补件可以省去 `--complete`，此时 `--overlay` 只放已核准的新增或替换文件。
2. 上传到 `/srv/wotb-assets/incoming-<batch>/`。主机使用 `asset_overlay_bundle.py materialize --base releases/<old> --bundle <delta.zip> --out releases/<new>`，或按对象库流程 import/materialize。增量打包器验证基线 manifest，原有内容通过硬链接复用。[*对象库操作*](asset-store.md)
   `cp -al` 克隆之后，`manifest.json`/`version.json`/`delta.json` 与上一 release 共享 inode：重算或改写这些元文件必须 **unlink + 临时文件 + `os.replace`**，用 `open('w')` 截断会把上一 release 的同名元文件一起改坏。overlay 差异清单必须保留命名空间前缀（`camouflage/…`），否则文件会落到 release 根的错误层级。
   上传前确保候选包内不含俯视烘焙中间件 `overhead/*.rgba`（按图 64 MB；先用 `archive_overhead_bake.py --clear-pack` 归档到 `release/overhead-bake/`），否则目录遍历会误传临时文件。
3. 给新 release `asset_release.py stamp`，生成 `delta.json`，以 `asset_release.py verify --pack <release> --full` 对所有文件重算哈希。切换前确认目标 dataset 仍指向本批使用的基线，再运行 `dataset.sh link`。默认版本只由 `dataset.sh default` 管理。
4. 公网回读 `versions.json`，并运行 `asset_overlay_bundle.py verify-origin --url https://assets.wotbtools.com/v/<dataset> --release <new> --bundle <delta.zip>`。该命令校验公开版本身份和 manifest，并重新下载所有新增或变更的文件比对 SHA-256。运行 WotbTools `deploy/assets/verify.sh`。保留上一 release，回滚使用 `dataset.sh rollback`。COS 仅用于旧版回滚。
   Caddy 对未内容寻址文件使用短 TTL（`max-age=300, must-revalidate`），排障“浏览器仍显示旧图”时先排查 300 s 缓存窗口（App 原生代理带 `If-None-Match` 条件重取，换内容即时生效）。
5. 新正式版本追加 `data/version_lineage.json` 的相邻关系。核对浏览器在线版本比对，以及仍依赖 `/diffs` 的客户端使用的静态派生数据。数据总账记录本次正式 release、文件数、回读结果与缺口。[*数据总账*](data-inventory.md) · [*版本比对通道*](game-data-sources.md#58-版本变更-diff-通道diffs2026-11-27)
