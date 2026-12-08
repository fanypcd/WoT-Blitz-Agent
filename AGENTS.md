# AGENTS.md

## No statistical-judgment fixes (2026-10-14 user directive)

Solutions must never decide per-case semantics through measured-distribution heuristics (thresholds on
brightness/percentage/void-signature scans, "detect then patch" detectors, or any statistics-flavored
classification of individual data items). Semantics come from the format's authoritative definition
(engine/tool source, file-format invariants) and apply **uniformly to every item of the same class**:
if a class of data needs a transform, the same transform applies to all of it; if only a subset seems
affected, find the semantic marker that defines that subset (a file-level flag, format version, distinct
structure) — do not infer the subset from content statistics. When no semantic discriminator exists,
fail closed and report instead of guessing.

## Release policy

`Cargo.toml` → `[workspace.metadata.release].version` is the single source of truth for WoT-Blitz-Agent / WASM release versions.

- Keep `[workspace.metadata.release].version` as plain SemVer `x.y.z` without a leading `v`.
- Normal feature/fix PRs must not bump `workspace.metadata.release.version` unless that merge is intentionally meant to publish a release.
- A release-intended PR must bump `workspace.metadata.release.version` and update the matching row in the release table of `docs/index.md`.
- When `workspace.metadata.release.version` changes on `main`, `.github/workflows/release.yml` automatically runs tests, builds the WASM package, creates tag `v<version>`, and publishes the GitHub Release.
- Do not manually create or move `v*` tags or GitHub Releases in the normal release flow.
- Released tags are immutable. Never reuse an existing version for a different commit.
- `Cargo.toml` package versions are not the product/WASM release version; do not change them just to publish a GitHub release.
- Release artifacts must be named `wotb-replay-wasm-v<version>.zip`, and `fingerprint.json` must record the exact release tag and upstream commit.
- If a release job fails after tag creation, rerun the same workflow/commit instead of creating another tag.

## Getting CI results and verifying status (no sleep polling)

- **等待姿态（2026-10-15 用户指令）**：一律放**后台进程**（工具层 `run_in_background`）盯结果，当前回合继续别的工作或直接收尾；
  后台任务结束时以完成通知回来，**不要阻塞等待**（`--watch` 不放后台会挂住整回合；"继续 / 等它跑完"类措辞也按此执行）。
- **覆盖全部长任务（2026-10-13 用户指令）**：本地后台命令、浏览器门禁、构建与 CI 一律依赖任务自身的完成通知获取实时结果；
  严禁 `sleep N` + 轮询，一次性快照也不是等待机制。
- **Watch 与获取 Run ID**（同 ref 再次 push 会取消进行中的 run，需要该 head 证据时先挂 watch）：
  - Live PR status: `gh pr checks <pr-number> --watch`
  - One run's verdict: `gh run watch <run-id> --exit-status --compact`（刚 push 尚无 checks 时先取 run id 再用此命令）
  - Run id: `gh run list --branch <branch> --limit 1 --json databaseId,headSha`（run 绑定 head SHA 且不可变，复查无需重跑）
- **判定 CI 状态与退出码（2026-11-30 教训）**：
  1. 后台 watch 必须让 **`gh` 的退出码成为进程退出码**：绝不能以 `; echo "WATCH_EXIT=$?"` 结尾，也不得在无 `set -o pipefail` 时
     pipe 给 `tail`；需要打印退出码时必须写成 `gh run watch <id> --exit-status --compact; ec=$?; echo "WATCH_EXIT=$ec"; exit $ec`。
  2. **宣告 "CI 全绿" 的唯一证据**：`gh pr checks <pr>` 输出 **0 个 fail**，且对应 head 的 `gh run view <id> --json conclusion` 为
     `success`。后台通知的 "exit code 0"、单行 tail、`--compact` 摘要均不构成证据。
  3. 收到完成通知后第一步是**读输出文件**，并用 `gh pr checks` / `gh run view` 双向确认后再报告状态。
- **In-flight snapshots**（一次性诊断，禁循环代替 watch）：
  - Running steps: `gh run view <run-id> --json status,conclusion,jobs --jq '.jobs[] | select(.status != "completed") | {name, status}'`
  - Failed-step log: `gh run view <run-id> --log-failed`（或按日志标记过滤 `gh run view <run-id> --log 2>/dev/null | grep -a '\[marker\]'`）
  - Step timings: `gh api repos/<owner>/<repo>/actions/runs/<run-id>/jobs --jq '.jobs[] | select(.name|test("<job>")) | .steps[] | "\(.number). \(.name) \((.completed_at|fromdate) - (.started_at|fromdate))s \(.conclusion)"'`

## Parser and contract changes

- Preserve the repository's fail-closed behavior for ambiguous replay evidence; do not guess protocol semantics from a single sample.
- Public replay/facet contract changes must be documented together with the implementation.
- WotbTools consumes this repository as the upstream replay parser. Parser fixes belong here first, then WotbTools updates its pinned Agent release.

## Documentation follows the change

Documentation ships in the **same commit** as the change it describes — never as a follow-up, and never skipped:

- `docs/index.md` — 只维护**文档地图、发行表与当前状态快照**，**禁止追加按日流水账**（变更细节、取证过程与逐次发布记录落各专题文档与 `git log`）。
- `docs/data-inventory.md` + `docs/game-data-sources.md` — 共享同一套数据面事实（存量总账、生成与分发链、发布陷阱），改一处须同步另一处。
- 产物重新生成时同步刷新具体数字（计数、体积、时间戳、哈希）——过时数字比缺省更有害。
- **Reverting a change means deleting its documentation**：任何文档都不得继续描述已撤销的行为、产物或运维坑。

## Frontend ownership (read before touching `frontend/`)

**This repository does not own the product frontend.** All Web UI, 3D replay scene, playback controls, overlays,
effects, styling, and frontend tests belong in [WotbTools](https://github.com/A158Coke/WotbTools).

- Any frontend change made here is dead code. This repo covers parser / facet / data / asset-pipeline work;
  parser support lands here first, then UI consumption lands in WotbTools.
- `frontend/` is frozen read-only for local debugging (`cargo run --release --features web-debug -- web`). All frontend testing runs
  the WotbTools dev server; see [§All frontend testing runs the WotbTools frontend](#all-frontend-testing-runs-the-wotbtools-frontend-local-dev-build).
- **Android version sync (`wotbVersion` in WotbTools `android/gradle.properties`)**：APK 嵌入共享 web bundle，任何改变该
  bundle 内容的变更——scene-runtime 代码、**WASM pin bump**（`deploy/agent/source.json`）、解析契约适配、随包资产/路径——
  必须在**同一 WotbTools PR** 递增 `wotbVersion`；纯服务端、资产 origin 与文档改动跳过。本仓发版自身无需递增，由消费它的
  WotbTools pin bump PR 承担。
- Background: [README §与 WotbTools 的关系](README.md#与-wotbtools-的关系), [frontend/AGENTS.md](frontend/AGENTS.md), [docs/architecture-debt.md](docs/architecture-debt.md).

## Asset-data publishing rules

- **唯一生产 origin**：`https://assets.wotbtools.com`（Alibaba `ali-sh-asset-01`，`/srv/wotb-assets/`）；
  COS（`wotbtools-assets-1478073677`）仅 legacy（旧 APK/回滚），严禁向 COS 根目录发布新内容。
- **不可变 release 与硬链接安全**：新 release 由对象库物化或 `cp -al` 克隆；覆盖任何文件（含 `manifest.json` /
  `version.json` / `delta.json`）必须断链原子替换（`cp --remove-destination` 或 unlink + 临时文件 + `os.replace`），
  **严禁普通 `cp` 或截断写入**破坏上一 release 的共享 inode。
- **重打包派生顺序（fail-closed）**：`scripts/export_asset_pack.py` 会清包并覆写地面；重打包后必须严格按
  **归档俯视缓存（`meta` 须含 `ground=true`，拒写旧代）→ 俯视合成（固定朝向 `YX`）→ 物化可破坏物变体 → 导出 2D 底图
  （缺省写 `<pack>/map2d`，拒写已 stamp 包）→ `--refresh-manifest`** 顺序执行。
- **校验权威与公网回读**：manifest 的**逐文件 SHA-256** 是唯一验证权威（同体积改内容同样必须发布）；发布前全量重算验证，
  发布后从公网逐文件回读并运行 WotbTools `deploy/assets/verify.sh`。
- **dataset 与对象库**：按游戏版本的通道切换与回滚一律走 `asset_release.py stamp` + `dataset.sh link/default/rollback`，
  严禁手改 `current`/`datasets` 符号链接；跨版本去重优先走 `asset_store.py`（`objects` 与 `releases` 同盘，备份须 `rsync -aH`）。
- 权威操作手册与存储契约见 [docs/asset-publishing.md](docs/asset-publishing.md)、[docs/asset-store.md](docs/asset-store.md)、[docs/game-data-sources.md](docs/game-data-sources.md).

## Visual verification belongs to the user

**Do not perform visual acceptance yourself.** For 3D replay playback, tank/model viewing, scene rendering, overlays,
effects and any other "does it look right" question:

- Do not launch or drive a browser (including the in-app browser) to screen-read, screenshot or eyeball 3D output,
  and do not present screenshots as acceptance evidence.
- Instead land changes with invariant-locking tests (pure-function unit tests, source-level wiring guards, automated
  browser gates), then state explicitly what the user should inspect and hand the visual check over.
- Applies to both sides of the split (`frontend/` here is frozen; WotbTools owns the UI). Detached/headless browsers
  cannot faithfully reproduce GPU/terrain/asset-plane state.

## All frontend testing runs the WotbTools frontend (local dev build)

**Never verify against this repository's frozen `frontend/`.** Standard local test posture:

1. **Asset server**：在本仓**根目录**运行 `node scripts/serve_asset_pack.mjs 8123`（路径相对 cwd 解析；端口已占先用
   `curl http://127.0.0.1:8123/index.json` 确认）。位置参数为 `[port] [packDir] [datasetsDir] [diffsDir]`
   （第 3 参数为 datasets 根目录，默认 `release/datasets`；**第 4 参数**为 diffs 根目录，默认 `release/diffs`），
   同时提供 `/v/<id>/...`、`/versions.json` 与 `/diffs/...`。
2. **WotbTools dev**：在 WotbTools 仓 `frontend/.env.local` 配置 `VITE_ASSET_BASE_URL=http://127.0.0.1:8123`
   （gitignored），在 `frontend/` 运行 `npm run dev`（需要后端数据时用 `npm run dev:production-remote`）。
3. **Give the user a login-free test page (2026-10-14 user directive)**：个人回放 3D/射击页默认要求 Keycloak 登录；
   按 WotbTools `docs/frontend/local-testing.md` §4.1 施用**本地、绝不提交**的 dev-gated 登录桩，打开
   `http://localhost:<port>/?view=agent-replay&localuser=1&admin=1` 交由用户验收（仅授予本地 `authenticated=true` 与
   `wotbtools-user`，无凭据，严禁进入 commit）。
4. **WASM pin 与 AI-projection golden**：WotbTools 经 `deploy/agent/source.json` 锁定发布产物；更新 pin 须运行
   `bash scripts/fetch-agent-wasm.sh`（测试未发布改动可用 `scripts/build-agent-wasm.sh`），并在最终分支状态重生成且
   **同 PR 提交** `common/fixtures/ai-projection/*.json.gz`
   （`WOTB_UPDATE_AI_PROJECTION_GOLDEN=1 npx vitest run src/replay-local/ai/toClientAiReviewProjection.test.ts`），
   核对 `battle`/`projection` 除 provenance（`agentRelease`/`agentCommit`）外逐字段一致。
5. 完整本机联调流程、自检探针与排障见 WotbTools `docs/frontend/local-testing.md`；资产重建与派生链遵循 [docs/asset-publishing.md](docs/asset-publishing.md)。

## PR review rounds（2026-11-27 user directive）

不要只处理一轮，也不要只处理用户点名的那一条 comment。

- 每次 push 后、以及 CI 到达终态后，重新读取**全部**意见面：
  `gh api repos/<owner>/<repo>/issues/<pr>/comments --paginate`（conversation）、
  `gh api repos/<owner>/<repo>/pulls/<pr>/comments --paginate`（inline review）、
  以及 GraphQL `reviewThreads(isResolved:false)`（未解决 thread）。
- 任何晚于最后已处理游标的 comment/thread 都是新 finding，包括 bot（Codex）的 inline finding。修复、补回归、push、回复，
  然后重新补扫；inline thread 在同 thread 回复并 resolve，conversation comment 用新 comment 汇总本轮 HEAD 与验证。
- 只有一次完整补扫在所有意见面都没有未处理项，本轮才算收尾；CI 全绿或已回复一条 comment 不算完成。
  收尾时报告最终 HEAD 与 CI 状态；除非用户明确要求，否则不合并 PR。

## 并发/失效守卫与浏览器门禁（2026-11-30 教训）

1. **每个"丢弃旧结果"的守卫必须同时有正向回填测试**：只写"旧值不覆盖新值"的负向回归不够——守卫条件写错
   （例如比较两侧缺失默认值不统一）会连正常的新结果一并丢弃。新增或修改任何代次、失效、守卫逻辑时，必须同时补
   **正向生效**与**负向不覆盖**两条测试。
2. **不要用客户端请求发起顺序推断服务端快照新旧**：客户端发起时刻的 epoch/版本无法区分"旧快照晚到"与"新快照早发起"。
   保留写操作结果应走**写成功后发起权威读**或使用服务端版本号，不要用客户端时间/发起顺序覆盖服务端响应。
3. **改全局轮询/监听必须跑或核对受影响浏览器门禁**：改动任何全局监听（auth / connectivity / visibility）、轮询或
   生命周期前，先检索前端浏览器门禁脚本（`frontend/scripts/browser-*.mjs`）中的相关断言，只跟随真正需要的状态边沿，
   并在 PR 中注明受影响的门禁或实跑对应分片。
