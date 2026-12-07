# 资产存储：内容寻址对象库 + 硬链接 release 树

> 回答两个问题：**当前每个游戏版本的数据是怎么存的**，以及**相近版本大量重复时如何省空间**。

## 一、背景（2026-11-05 之前）

旧布局下，`/srv/wotb-assets/releases/<release-id>/` 保存每个 release 的完整目录树，发布靠
`cp -al releases/<base> releases/<new>` 硬链接复制并用 `cp --remove-destination` 断链覆盖，
再重算 `manifest.json`、原子切换 `datasets/<id>` 软链。该方案只在**同一 lineage 内**去重：
跨 dataset 或独立批次的相同文件无法共享 inode，同一 release 内的多路径同内容也会落两份物理块；
相近版本绝大多数文件逐字节一致（见 §六 实测基准），因此收敛为全局内容寻址对象库。

## 二、目标布局（内容寻址 + 硬链接树）

```
/srv/wotb-assets/
  objects/
    <sha[:2]>/<sha256>          # 唯一内容；文件名 = 内容 sha256；每个唯一 blob 一个 inode
  releases/
    <release-id>/...            # 硬链接到 objects；目录真实存在
  datasets/<dataset-id> -> ../releases/<release-id>
  current -> datasets/<default-id>
  versions.json
  release-log.jsonl
```

- **对象库保存唯一内容**：同一份字节无论出现在多少个 release、多少个 dataset、多少个路径，
  对象库里只有一个 inode。
- **release 树是硬链接视图**：`releases/<id>/<path>` 与 `objects/<sha[:2]>/<sha>` 同 inode；
  客户端/Caddy 仍按普通静态文件读取，无需动态服务、无需改 URL。
- 空间 = 唯一内容 + 每个路径的目录项/inode 元数据；重复内容不占额外数据块。
- `manifest.json` 的逐文件 sha256 仍是完整性权威；对象名只是内容身份。`version.json` /
  `delta.json` / `manifest.json` 是小体积元数据，按 release 保留普通文件。

## 三、工具：`tools/asset_store.py`

```bash
# 1) 把一份完整 pack 的内容登记进对象库（默认硬链接，同盘零拷贝）
python tools/asset_store.py import --pack release/asset_pack --objects /srv/wotb-assets/objects

# 1b) 只上传了变更文件时：manifest 仍用完整清单，源文件根只放变更文件
python tools/asset_store.py import --manifest incoming/manifest.json \
    --files incoming --objects /srv/wotb-assets/objects

# 2) 从 manifest + objects 构建 release 树（硬链接；metadata 目录提供 version.json/delta.json）
python tools/asset_store.py materialize --manifest incoming/manifest.json \
    --objects /srv/wotb-assets/objects --out /srv/wotb-assets/releases/<new> \
    --metadata incoming

# 3) 迁移/去重已有 release：原地把文件改成对象硬链接（内容不变，manifest 不变）
python tools/asset_store.py adopt --releases /srv/wotb-assets/releases \
    --objects /srv/wotb-assets/objects --dry-run
python tools/asset_store.py adopt --releases /srv/wotb-assets/releases \
    --objects /srv/wotb-assets/objects

# 4) 统计/校验
python tools/asset_store.py stats --objects /srv/wotb-assets/objects \
    --releases /srv/wotb-assets/releases
python tools/asset_store.py verify --objects /srv/wotb-assets/objects \
    --releases /srv/wotb-assets/releases --links --full

# 5) prune 之后回收无引用对象（先清理 staging pack；--dry-run 先看）
python tools/asset_store.py gc --objects /srv/wotb-assets/objects \
    --releases /srv/wotb-assets/releases --dry-run
python tools/asset_store.py gc --objects /srv/wotb-assets/objects \
    --releases /srv/wotb-assets/releases
```

命令语义：

- `import`：对象已存在→复用（不要求源文件存在）；对象不存在→从 `--pack` / `--files` 导入；
  两者都没有→fail-closed 列出缺项。`--copy` 用于跨盘 staging；同盘默认 `os.link`。
- `materialize`：输出目录必须不存在/为空（`--force` 才清空）；每个 manifest 条目必须命中对象；
  输出文件是对象硬链接；`manifest.json` 与 `--metadata` 里的 `version.json`/`delta.json` 复制。
- `adopt`：把已有 release 树里的文件原地替换为对象硬链接；内容与 manifest 不变；用于迁移或
  把独立生成的 release 收敛到全局对象库。
- `gc`：只删除“没有任何保留 release 的 manifest 引用 **且** `st_nlink == 1`”的对象。
  仍在 staging/其他硬链接里的对象不会被删；因此 gc 前先清理 `incoming-*` staging。
- `stats`：唯一内容 vs 各 release 逻辑总量 vs 去重率。
- `verify --links`：要求 release 文件与对象同 inode；`--full` 对每个唯一对象重算 sha256。

## 四、发布与存量收敛 recipe

完整打包、stamp、公网回读与回滚流程见 [asset-publishing.md](asset-publishing.md)；此处聚焦对象库顺序：

- **A. 沿用 `cp -al` 流程**：按 [asset-publishing.md](asset-publishing.md) 构建新 release → `asset_store.py adopt --releases releases/<new> --objects objects` 收敛进对象库 → `dataset.sh link` 与 `verify` → prune 后 `asset_store.py gc`。
- **B. 对象原生发布**：上传完整 `manifest.json` + 变更文件至 `incoming-<batch>/` → `asset_store.py import --manifest incoming/manifest.json --files incoming --objects objects` → `asset_store.py materialize --manifest incoming/manifest.json --objects objects --out releases/<new> --metadata incoming` → `dataset.sh link` 与 `verify --links` → 清理 `incoming-<batch>/` 并于 prune 后 `gc`。
- **C. 存量收敛（`adopt`）**：首次建库先对现役 release 跑 `import --pack releases/<current> --objects objects`（零复制）；随后 `adopt --dry-run` 预检并执行 `adopt --releases releases --objects objects` 原地替换硬链接（内容与 manifest 不变）；最后 `stats` 与 `verify --links --full` 核验。

## 五、运维注意

- **同一文件系统**：`objects` 与 `releases` 必须同盘，否则硬链接失败；跨盘 staging 用 `import --copy` 写入对象库，materialize 仍要求同盘。
- **备份**：必须保留硬链接（`rsync -aH` / GNU tar）；普通 `cp -r` 或无 `-H` 的 rsync 会展开为逻辑总量。
- **Caddy**：对象库不对外，只伺服 `releases` 树；硬链接对 `file_server` 透明，ETag/内容语义不变。
- **并发与 GC**：`import`/`materialize`/`adopt`/`gc` 与 `dataset.sh` 共用 `flock /srv/wotb-assets/.publish.lock`；`gc` 跳过 `st_nlink > 1` 且提供 `--min-age-seconds`，运行前先清理 `incoming-*` staging。
- **硬链接上限与分片**：ext4 单 inode 上限约 65k（远高于 release 数）；对象按 sha 前 2 位分 256 个子目录。
- **不可变语义**：release 内文件禁止原地写，覆盖必须先断链（`cp --remove-destination` / 临时文件 + `os.replace`），否则会改写共享对象。

## 六、2026-11-05 迁移实测基准

- **本机三包重复量**：11.21 单包 5965 路径 / 逻辑 **4432.9 MB** → 5841 唯一对象 / **4216.7 MB**（包内重复 **4.9%**，216 MB）；11.21 vs `t11_preview` 5907 条共同路径中 **5899 条相同（99.86%）**；3 包合计逻辑 **13075.9 MB** → 唯一 **4237.4 MB**（去重 **67.6%**）。
- **生产迁移（2026-11-05）**：`/srv/wotb-assets` 9 个 release 逻辑 **39449.5 MB** → **6107 对象 / 4237.9 MB**（去重 **89.3%**），盘上 **4.0 GB**，`verify --full --links` PASS（53035 路径）。**超测 r4（2026-11-06）**：18 个 release、逻辑 **79536.9 MB** → **6899 对象 / 4273.1 MB**（去重 **94.6%**），盘上 **4.1 GB**（r4 相对 r3-xi-upgrades 14 件变化、+8 对象）；r5/r6/r7 走 `cp -al` 未 `adopt`，后续可随时用 `adopt` 收敛。
- **目录项开销**：dentry/inode 按 release 数线性增长，相对 4.4 GB 内容量可忽略；若未来 release 极多再评估 symlink 树或动态 CAS。