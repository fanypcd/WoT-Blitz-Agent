use std::collections::HashMap;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::SystemTime;

use axum::{
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use rust_embed::RustEmbed;
use serde_json::{json, Value};

/// Vue 前端构建产物（frontend/dist/，构建入口 `cd frontend && npm run build`）。
/// 默认 debug 构建运行时读盘（npm run build 后刷新即生效）；release 构建编译期嵌入。
/// 排除 release/：dist 只认 npm 产物，导出资产包若误落 dist 内会被编译期嵌入撑爆构建。
#[derive(RustEmbed)]
#[folder = "frontend/dist/"]
#[exclude = "release/*"]
#[exclude = "release/**"]
struct SpaAssets;

pub mod assets;

/// tank_cache.json 缓存：该文件只在离线数据更新时变化，按 mtime 判定失效
/// （服务运行期间被外部重建，下次请求自动重新加载，语义与逐请求重读等价）。
struct TankCache {
    path: PathBuf,
    state: Mutex<TankCacheState>,
}

#[derive(Default)]
struct TankCacheState {
    mtime: Option<SystemTime>,
    resolver: Option<Arc<crate::wargaming::tank_resolver::TankResolver>>,
}

impl TankCache {
    fn new(path: PathBuf) -> Self {
        Self {
            path,
            state: Mutex::new(TankCacheState::default()),
        }
    }

    /// mtime 变化时重新解析一次 `TankResolver`；加载失败时返回 None。
    fn resolver(&self) -> Option<Arc<crate::wargaming::tank_resolver::TankResolver>> {
        let mtime = std::fs::metadata(&self.path)
            .and_then(|m| m.modified())
            .ok();
        let mut st = self.state.lock().unwrap();
        if st.mtime != mtime {
            let resolver =
                crate::wargaming::tank_resolver::TankResolver::load_from_json_file(&self.path)
                    .ok()
                    .map(Arc::new);
            *st = TankCacheState { mtime, resolver };
        }
        st.resolver.clone()
    }
}

/// 本机 Web/3D 调试服务共享状态：坦克缓存 + 本机回放目录（默认 `data/replay_samples`）。
#[derive(Clone)]
struct AppState {
    tank_cache: Arc<TankCache>,
    replay_dir: PathBuf,
}

/// 构建本机冻结前端调试路由（仅 `web-debug` 特性）：3D 装甲/回放/坦克百科视图与本地资产端点。
/// 调用前须已完成 `data::set_base_dir`（若需要重定向运行目录）。
pub fn build_router(replay_dir: Option<PathBuf>) -> Router {
    let tank_cache = Arc::new(TankCache::new(crate::data::data_path("tank_cache.json")));
    let viewer_resolver = tank_cache
        .resolver()
        .map(|r| (*r).clone())
        .unwrap_or_default();
    crate::wargaming::tank_configs::set_global_resolver(viewer_resolver);

    let replay_dir = replay_dir.unwrap_or_else(|| crate::data::data_path("replay_samples"));
    let state = AppState {
        tank_cache,
        replay_dir,
    };

    Router::new()
        .route("/", get(spa_index_handler))
        .route("/index.html", get(spa_index_handler))
        .route("/assets/{*path}", get(spa_asset_handler))
        // 本机调试 SPA 路由（vue-router 分发）
        .route("/tankopedia", get(spa_index_handler))
        .route("/replay", get(spa_index_handler))
        .route("/tank/{tank_id}", get(spa_index_handler))
        .route("/playback", get(spa_index_handler))
        .route("/armor_view/view/{tank_id}", get(spa_index_handler))
        // 本机回放调试端点
        .route("/api/replays", get(replays_list_handler))
        .route("/api/replay/shots", post(replay_shots_handler))
        .route("/api/replay/upload", post(replay_upload_handler))
        .route("/api/replay_shot", get(replay_shots_embedded_handler))
        // 3D 场景资产与装甲检视器根级数据端点
        .route(
            "/glb/{tank_id}/{filename}",
            get(crate::web::assets::glb_handler),
        )
        .route(
            "/api/tank/{tank_id}",
            get(crate::web::assets::tank_data_handler),
        )
        .route(
            "/api/tank_filter",
            get(crate::web::assets::tank_filter_handler),
        )
        .route(
            "/api/shells/{tank_id}",
            get(crate::web::assets::shells_handler),
        )
        .route(
            "/api/penetrate",
            post(crate::web::assets::penetrate_handler),
        )
        .route(
            "/api/tank_image/{tank_id}",
            get(crate::web::assets::tank_image_handler),
        )
        // 全场实时回放数据与地图资产端点
        .route("/api/playback/data", post(playback_data_handler))
        .route(
            "/api/playback/map",
            get(crate::wargaming::playback_viewer::playback_map_handler),
        )
        .route(
            "/api/playback/terrain",
            get(crate::wargaming::playback_viewer::playback_terrain_handler),
        )
        .route(
            "/api/playback/scenery",
            get(crate::wargaming::playback_viewer::playback_scenery_handler),
        )
        .route(
            "/api/playback/groundmeta",
            get(crate::wargaming::playback_viewer::playback_groundmeta_handler),
        )
        .route(
            "/api/playback/groundtex",
            get(crate::wargaming::playback_viewer::playback_groundtex_handler),
        )
        // 坦克百科调试端点
        .route("/api/tanks", get(tanks_handler))
        .route("/api/tank_detail/{tank_id}", get(tank_detail_handler))
        // 回放上传 body 上限：axum 默认 2MB，而 .wotbreplay 普遍 1-10MB
        .layer(axum::extract::DefaultBodyLimit::max(64 * 1024 * 1024))
        .with_state(state)
}

pub async fn serve(replay_dir: Option<PathBuf>) -> anyhow::Result<()> {
    let app = build_router(replay_dir);
    let addr = SocketAddr::from(([0, 0, 0, 0], 18999));
    let listener = tokio::net::TcpListener::bind(addr).await?;
    let local_addr = listener.local_addr()?;
    let url = format!("http://127.0.0.1:{}", local_addr.port());
    eprintln!("Web debug UI running at {}", url);
    if webbrowser::open(&url).is_err() {
        eprintln!("Please open {} in your browser manually.", url);
    }
    axum::serve(listener, app).await?;
    Ok(())
}

/// Vue SPA 入口。被 SPA 接管的页面路由（/tank/{id}、/playback 等）共用；
/// standalone 服务（playback_viewer::serve_standalone）经 spa_index_response 复用。
async fn spa_index_handler() -> Response {
    spa_index_response()
}

pub fn spa_index_response() -> Response {
    match SpaAssets::get("index.html") {
        Some(file) => (
            [
                (axum::http::header::CONTENT_TYPE, "text/html; charset=utf-8"),
                (axum::http::header::CACHE_CONTROL, "no-cache"),
            ],
            file.data,
        )
            .into_response(),
        None => (
            axum::http::StatusCode::INTERNAL_SERVER_ERROR,
            "frontend/dist/index.html 缺失：请先构建前端（cd frontend && npm ci && npm run build）",
        )
            .into_response(),
    }
}

/// SPA 静态资源（Vite 输出带 content hash，可长缓存）。
/// rust-embed 的键为相对 dist/ 的完整路径，路由通配符捕获的是 /assets/ 之后一段，需补前缀。
async fn spa_asset_handler(axum::extract::Path(path): axum::extract::Path<String>) -> Response {
    spa_asset_response(&path)
}

pub fn spa_asset_response(path: &str) -> Response {
    let Some(file) = SpaAssets::get(&format!("assets/{path}")) else {
        return (
            axum::http::StatusCode::NOT_FOUND,
            format!("asset not found: {path}"),
        )
            .into_response();
    };
    let ct = match path.rsplit('.').next().unwrap_or("") {
        "js" | "mjs" => "text/javascript",
        "css" => "text/css",
        "html" => "text/html; charset=utf-8",
        "json" | "map" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "ico" => "image/x-icon",
        "woff2" => "font/woff2",
        "woff" => "font/woff",
        "ttf" => "font/ttf",
        _ => "application/octet-stream",
    };
    (
        [
            (axum::http::header::CONTENT_TYPE, ct),
            (
                axum::http::header::CACHE_CONTROL,
                "public, max-age=31536000, immutable",
            ),
        ],
        file.data,
    )
        .into_response()
}

/// 列出本机调试回放目录（默认 `data/replay_samples`）中的 `.wotbreplay` 文件。
async fn replays_list_handler(
    axum::extract::State(state): axum::extract::State<AppState>,
) -> Response {
    let dir = state.replay_dir.clone();
    let display_dir = dir.to_string_lossy().to_string();
    let files = tokio::task::spawn_blocking(move || {
        let mut items: Vec<(String, String)> = std::fs::read_dir(&dir)
            .ok()
            .into_iter()
            .flat_map(|rd| rd.flatten())
            .filter_map(|e| {
                let p = e.path();
                let is_replay = p
                    .extension()
                    .and_then(|x| x.to_str())
                    .is_some_and(|x| x.eq_ignore_ascii_case("wotbreplay"));
                if !is_replay || !p.is_file() {
                    return None;
                }
                let name = p.file_name()?.to_string_lossy().to_string();
                let path = p.to_string_lossy().to_string();
                Some((name, path))
            })
            .collect();
        items.sort_by(|a, b| a.0.cmp(&b.0));
        items
            .into_iter()
            .map(|(name, path)| json!({ "name": name, "path": path }))
            .collect::<Vec<_>>()
    })
    .await
    .unwrap_or_default();
    Json(json!({ "dir": display_dir, "replays": files })).into_response()
}

/// 最近一次 /api/replay/shots 的响应缓存，供内嵌 3D 查看器拉取。
static LAST_REPLAY_SHOTS: std::sync::OnceLock<std::sync::Mutex<Value>> = std::sync::OnceLock::new();

/// 提取并校验 POST JSON 中的 `file` 回放路径（按当前平台做 Windows/WSL 路径转换并校验存在）。
fn resolve_replay_path_arg(
    body: &Value,
) -> Result<(String, PathBuf), (axum::http::StatusCode, String)> {
    let raw = body["file"].as_str().unwrap_or("").trim();
    if raw.is_empty() {
        return Err((axum::http::StatusCode::BAD_REQUEST, "missing file".to_string()));
    }
    let file = crate::models::config::ReplayConfig::translate_with_mode(raw, "auto");
    let path = PathBuf::from(&file);
    if !path.exists() {
        return Err((
            axum::http::StatusCode::NOT_FOUND,
            format!("replay not found: {}", file),
        ));
    }
    Ok((file, path))
}

/// 解析单个回放文件，返回每发射击的复现数据（双方位置/朝向/伤害/目标）。
/// POST { file: "..." } → [{ index, time_s, damage, target_name, is_kill, shooter_pos, shooter_ang, target_pos, target_ang }]
async fn replay_shots_handler(
    axum::extract::State(state): axum::extract::State<AppState>,
    axum::Json(body): axum::Json<Value>,
) -> Response {
    let (file, path) = match resolve_replay_path_arg(&body) {
        Ok(v) => v,
        Err(err) => return err.into_response(),
    };

    // 解包 / 全量包解析 / 双路射击提取 / 配置富化是 CPU+IO 重活——整体挪
    // spawn_blocking，避免占死 async worker
    let tank_cache = state.tank_cache.clone();
    match tokio::task::spawn_blocking(move || replay_shots_blocking(path, file, tank_cache)).await {
        Ok(resp) => resp,
        Err(e) => (
            axum::http::StatusCode::INTERNAL_SERVER_ERROR,
            format!("task join failed: {}", e),
        )
            .into_response(),
    }
}

/// [`replay_shots_handler`] 的阻塞实现（spawn_blocking 内执行）。
fn replay_shots_blocking(
    path: std::path::PathBuf,
    file: String,
    tank_cache: Arc<TankCache>,
) -> Response {
    use wotbreplay_parser::replay::Replay;
    let f = match std::fs::File::open(&path) {
        Ok(f) => f,
        Err(e) => {
            return (
                axum::http::StatusCode::INTERNAL_SERVER_ERROR,
                format!("open failed: {}", e),
            )
                .into_response()
        }
    };
    let mut replay = match Replay::open(f) {
        Ok(r) => r,
        Err(e) => {
            return (
                axum::http::StatusCode::INTERNAL_SERVER_ERROR,
                format!("open failed: {}", e),
            )
                .into_response()
        }
    };
    let meta = replay.read_meta().ok();
    let author_tank_id = meta.as_ref().map(|m| m.tank_id as u32).unwrap_or(0);
    let data = match replay.read_data() {
        Ok(d) => d,
        Err(e) => {
            return (
                axum::http::StatusCode::INTERNAL_SERVER_ERROR,
                format!("read_data failed: {}", e),
            )
                .into_response()
        }
    };
    let raw_packets = crate::replay::raw_packet_tuples(&data, 0);

    eprintln!("[replay_shots] file={}", file);
    eprintln!("[replay_shots] packets={}", raw_packets.len());
    // 射击端点只需要实体计数与名字表两条诊断数据：不构建整条 CombatTimeline
    //（那要对全包流做三次遍历并物化全部 type=7 事件），两个轻量收集器即可
    let entity_count = crate::replay::combat::entity_count(&raw_packets);
    let entity_names = crate::replay::combat::entity_names(&raw_packets);
    eprintln!("[replay_shots] entities={}", entity_count);
    // 作者昵称来自回放自身（battle_results author→花名册；meta.player_name 兜底），不依赖文件名
    let br = replay.read_battle_results().ok();
    let author_nick = br
        .as_ref()
        .map(|br| {
            crate::replay::combat::author_nick_from_battle_results(br)
        })
        .or_else(|| meta.as_ref().map(|m| m.player_name.clone()))
        .unwrap_or_default();
    // 双方炮管俯仰的车型极限锚定表（battle_results 昵称→tank_id × TankResolver 极限，
    // 实际搭载 comp blob 优先对号）；comps 与后面的实际搭载配置注入共用
    let valid_tanks: Vec<u32> = br
        .as_ref()
        .map(|br| br.player_results.iter().map(|pr| pr.info.tank_id).collect())
        .unwrap_or_default();
    let comps = crate::replay::playback::collect_comp_descriptors(&raw_packets, &valid_tanks);
    let pitch_limits = br
        .as_ref()
        .and_then(|br| {
            tank_cache
                .resolver()
                .map(|r| r.pitch_limits_from_battle_results(br, &comps))
        })
        .unwrap_or_default();
    // fail-fast：提取失败直接返回 500 + 错误信息（前端可见），不做静默降级。
    // 一次共享扫描完成作者严格 + 他人宽松两路
    let (mut all_shots, others) = match crate::replay::combat::extract_all_shots_auto_with_limits(
        &raw_packets,
        &author_nick,
        0,
        &pitch_limits,
    ) {
        Ok(r) => r,
        Err(e) => {
            eprintln!("[replay_shots] 提取失败: {}", e);
            return (
                axum::http::StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({"error": format!("射击复现数据提取失败: {}", e)})),
            )
                .into_response();
        }
    };
    eprintln!(
        "[replay_shots] shot_replay={} total_launches(others)={}",
        all_shots.iter().filter(|s| s.is_author).count(),
        others.total_launches
    );
    // 数据边界提示（前端射击列表头部展示）：他人路径收录覆盖 + 跳过/兜底统计
    let mut extraction_notes: Vec<String> = Vec::new();
    if others.total_launches > 0 {
        extraction_notes.push(format!(
            "其他玩家弹丸已收录 {}/{} 发",
            others.shots.len(),
            others.total_launches
        ));
    }
    if others.skipped_no_endpoint > 0 {
        extraction_notes.push(format!(
            "其他玩家 {} 发因弹道终点未转发被跳过",
            others.skipped_no_endpoint
        ));
    }
    if others.skipped_no_target_state > 0 {
        extraction_notes.push(format!(
            "其他玩家 {} 发因受击方状态缺失被跳过",
            others.skipped_no_target_state
        ));
    }
    if others.skipped_dead_target > 0 {
        extraction_notes.push(format!(
            "其他玩家 {} 发因受击方开火前已死亡（残骸命中）按未命中处理",
            others.skipped_dead_target
        ));
    }
    if others.muzzle_fallback > 0 {
        extraction_notes.push(format!(
            "其他玩家 {} 发射手位置用炮口坐标兜底",
            others.muzzle_fallback
        ));
    }
    if others.ambiguous_time_fallback > 0 {
        extraction_notes.push(format!(
            "其他玩家 {} 发同刻多目标命中无法几何判别，按时间最近归属",
            others.ambiguous_time_fallback
        ));
    }
    all_shots.extend(others.shots);
    all_shots.sort_by(|a, b| a.time_s.total_cmp(&b.time_s));
    for (i, s) in all_shots.iter_mut().enumerate() {
        s.index = i + 1;
    }
    // 弹种回填：全局 shell_id → tanks.pb 原始弹种串（作者+他人统一，兜底链各级来源均识别）
    crate::replay::loadout::ShellKindTable::shared().annotate(&mut all_shots);
    eprintln!(
        "[replay_shots] total_shots={} (含其他玩家)",
        all_shots.len()
    );

    // 目标坦克 ID：battle_results 按目标昵称关联（供 3D 查看器打开正确目标车辆）
    // 预构建查找表（循环外一次）：昵称 → (account_id, 队伍)，同名玩家取首个匹配
    let mut nick_info: HashMap<&str, (u32, i32)> = HashMap::new();
    // account_id → tank_id：同样取首个匹配
    let mut tank_by_account: HashMap<u32, u32> = HashMap::new();
    if let Some(br) = br.as_ref() {
        for p in &br.players {
            nick_info
                .entry(p.info.nickname.as_str())
                .or_insert((p.account_id, p.info.team));
        }
        for pr in &br.player_results {
            tank_by_account
                .entry(pr.info.account_id)
                .or_insert(pr.info.tank_id);
        }
    }
    let tank_of = |nick: &str| -> Option<u32> {
        let (aid, _) = nick_info.get(nick)?;
        tank_by_account.get(aid).copied()
    };
    // 玩家 → (队伍 1/2, 坦克 id)：射击者归属与筛选下拉的数据源
    let author_name = all_shots
        .iter()
        .find(|s| s.is_author)
        .map(|s| s.shooter_name.clone())
        .unwrap_or_default();
    let author_team: Option<i32> = nick_info.get(author_name.as_str()).map(|(_, t)| *t);
    let team_tank_of = |nick: &str| -> Option<(i32, u32)> {
        let (aid, team) = *nick_info.get(nick)?;
        Some((team, tank_by_account.get(&aid).copied().unwrap_or(0)))
    };

    // —— 实际搭载配置（comp blob 精确对号，与实时回放共享；comps 已在俯仰锚定表
    //     构建时收集；弹种/血量启发式证据已退役，fail-closed）——
    let mut nick_cfg: HashMap<String, u64> = HashMap::new();
    if let Some(br) = br.as_ref() {
        for p in &br.players {
            let nick = &p.info.nickname;
            let Some(tank) = tank_by_account.get(&p.account_id).copied() else {
                continue;
            };
            if tank == 0 {
                continue;
            }
            // comp 匹配 = account_id 主键（P3 定案，匿名/重名免疫），退回昵称键
            let comp = comps
                .values()
                .find(|c| c.account_id != 0 && c.account_id == p.account_id as u64)
                .or_else(|| comps.get(nick))
                .and_then(|c| {
                    ((c.tank_id & 0xFFFF) == (tank & 0xFFFF)).then_some((c.turret_local, c.gun_local))
                });
            if let Some((idx, _, _)) =
                crate::wargaming::tank_configs::resolve_config_index(tank, comp)
            {
                nick_cfg.insert(nick.clone(), idx as u64);
            }
        }
    }
    let enriched: Vec<Value> = all_shots
        .iter()
        .map(|s| {
            let mut v = serde_json::to_value(s).unwrap_or(json!(null));
            if let Some(tid) = tank_of(&s.target_name) {
                v["target_tank_id"] = json!(tid);
            }
            if let Some((team, tid)) = team_tank_of(&s.shooter_name) {
                v["shooter_tank_id"] = json!(tid);
                if let Some(at) = author_team {
                    v["shooter_team"] = json!(if team == at { "ally" } else { "enemy" });
                }
            }
            // 实际搭载配置（build_configs 数组下标）——3D 查看器按此选炮塔/主炮变体
            if let Some(idx) = nick_cfg.get(&s.target_name) {
                v["target_config_idx"] = json!(idx);
            }
            if let Some(idx) = nick_cfg.get(&s.shooter_name) {
                v["shooter_config_idx"] = json!(idx);
            }
            // 发射弹种解析注入（按射手实际搭载配置的弹表）：shell_id → 配置内下标 → 完整弹
            // 数据。消费面只读 shell/shooter_shell_idx；shooter_shell_idx 语义 =
            // shooter_shell_cfg_idx 配置内的弹下标（与前端 &scfg= 选定的弹表同域）。
            let shooter_tank = team_tank_of(&s.shooter_name).map(|(_, t)| t);
            let shooter_cfg = nick_cfg.get(&s.shooter_name).copied().map(|x| x as usize);
            if s.shell_id != 0 {
                if let Some(st) = shooter_tank {
                    if let Some((ci, si, sh)) =
                        crate::wargaming::tank_configs::resolve_shell_by_global_id(
                            st,
                            s.shell_id,
                            shooter_cfg,
                        )
                    {
                        v["shooter_shell_cfg_idx"] = json!(ci);
                        v["shooter_shell_idx"] = json!(si);
                        v["shell"] = sh;
                    }
                }
            }
            v
        })
        .collect();
    // 玩家列表（name/team/tank_id/is_author）：前端射击者筛选下拉的数据源。
    // fire_events = method0x00 开火事件数（全场广播、AoI 独立裁剪）；与已提取射击数之差 = 未收录发数（method29 缺失，弹道无法复现）
    let fire_events: HashMap<String, u32> = {
        let mut m: HashMap<u32, u32> = HashMap::new();
        for pkt in raw_packets.iter() {
            let (t, _, p) = pkt;
            if *t != 8 || p.len() < 12 {
                continue;
            }
            if u32::from_le_bytes([p[4], p[5], p[6], p[7]]) != 0x00 {
                continue;
            }
            *m.entry(u32::from_le_bytes([p[0], p[1], p[2], p[3]]))
                .or_insert(0) += 1;
        }
        m.into_iter()
            .filter_map(|(eid, c)| entity_names.get(&eid).map(|n| (n.clone(), c)))
            .collect()
    };
    let players: Vec<Value> = br
        .as_ref()
        .map(|br| {
            br.players
                .iter()
                .map(|p| {
                    let tid = tank_by_account.get(&p.account_id).copied().unwrap_or(0);
                    json!({
                        "name": p.info.nickname,
                        "team": p.info.team,
                        "tank_id": tid,
                        "is_author": p.info.nickname == author_name,
                        "fire_events": fire_events.get(&p.info.nickname).copied().unwrap_or(0),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    // 作者坦克弹种表（按弹药槽位顺序）；查不到坦克时给空数组，前端降级显示"槽N"。
    let author_shells: Vec<Value> = if author_tank_id != 0 {
        tank_cache
            .resolver()
            .and_then(|r| {
                r.resolve_info(author_tank_id).map(|info| {
                    info.shells
                        .iter()
                        .map(|sh| {
                            json!({
                                "shell_type": sh.shell_type,
                                "penetration": sh.penetration,
                                "damage": sh.damage,
                            })
                        })
                        .collect()
                })
            })
            .unwrap_or_default()
    } else {
        Vec::new()
    };
    let v = json!({
        "shots": enriched,
        "author_tank_id": author_tank_id,
        "author_shells": author_shells,
        "players": players,
        "extraction_notes": extraction_notes,
    });
    *LAST_REPLAY_SHOTS
        .get_or_init(|| std::sync::Mutex::new(json!([])))
        .lock()
        .unwrap() = v.clone();

    Json(v).into_response()
}

/// 全场实时回放数据端点：与 `/api/replay/shots` 同款路径参数 + path_translate 转换，
/// 构建结果按路径缓存（playback_viewer 内部），gzip 响应。
async fn playback_data_handler(
    axum::extract::State(state): axum::extract::State<AppState>,
    axum::Json(body): axum::Json<Value>,
) -> Response {
    let (_, path) = match resolve_replay_path_arg(&body) {
        Ok(v) => v,
        Err(err) => return err.into_response(),
    };
    crate::wargaming::playback_viewer::playback_data_response(&path, state.tank_cache.resolver())
        .await
}

/// 内嵌 3D 查看器的复现数据端点：返回最近一次解析的射击复现数据。
async fn replay_shots_embedded_handler() -> Response {
    let v = LAST_REPLAY_SHOTS
        .get_or_init(|| std::sync::Mutex::new(json!([])))
        .lock()
        .unwrap()
        .clone();
    Json(v).into_response()
}

async fn tanks_handler(axum::extract::State(state): axum::extract::State<AppState>) -> Response {
    let resolver = state.tank_cache.resolver();

    let mut out: Vec<Value> = crate::wargaming::blitzkit::load_tanks()
        .values()
        .map(|t| {
let info = resolver.as_deref().and_then(|r| r.resolve_info(t.tank_id));
            let hp = info.and_then(|i| i.hp);
            let pen = info.and_then(|i| i.shells.iter().map(|s| s.penetration).max());
            let premium = info.map(|i| i.is_premium).unwrap_or(false);
            let armor = info.and_then(|i| i.armor.as_ref());
            let hull_front = armor.map(|a| a.hull_front);
            let turret_front = armor.map(|a| a.turret_front);
            let view_range = info.and_then(|i| i.view_range);
            let speed_forward = info.and_then(|i| i.speed_forward);
            let speed_reverse = info.and_then(|i| i.speed_reverse);
            let hull_traverse = info.and_then(|i| i.hull_traverse);
            let dmg_max = info.and_then(|i| i.shells.iter().map(|s| s.damage).max());
            let equalizer = info.and_then(|i| i.equalizer);
            let name = if t.name.is_empty() {
                t.dev_name.as_str()
            } else {
                t.name.as_str()
            };
            json!({
                "id": t.tank_id,
                "name": name,
                "tier": t.tier,
                "nation": t.nation,
                "type": t.tank_type,
                "hp": hp,
                "is_premium": premium,
                "is_collector": t.is_collector,
                "armor_front": hull_front,
                "armor_turret": turret_front,
                "pen_max": pen,
                "view_range": view_range,
                "damage_max": dmg_max,
                "speed_forward": speed_forward,
                "speed_reverse": speed_reverse,
                "hull_traverse": hull_traverse,
                "equalizer": equalizer,
            })
        })
        .collect();
    out.sort_by(|a, b| {
        a["name"]
            .as_str()
            .unwrap_or("")
            .cmp(b["name"].as_str().unwrap_or(""))
    });
    Json(json!(out)).into_response()
}

async fn tank_detail_handler(
    axum::extract::State(state): axum::extract::State<AppState>,
    axum::extract::Path(tank_id): axum::extract::Path<u64>,
) -> Response {
    let tid = tank_id as u32;
    let resolver = state.tank_cache.resolver();
    let info = resolver.as_deref().and_then(|r| r.resolve_info(tid));

    let name = info.map(|i| i.name.as_str()).unwrap_or("unknown");
    let tier = info.map(|i| i.tier).unwrap_or(0);
    let ttype = info.map(|i| i.tank_type.as_str()).unwrap_or("unknown");
    let nation = info.map(|i| i.nation.as_str()).unwrap_or("unknown");
    let is_premium = info.map(|i| i.is_premium).unwrap_or(false);
    let armor = info.and_then(|i| i.armor.as_ref());
    let shells = info.map(|i| i.shells.as_slice()).unwrap_or(&[]);
    let dmg_max = shells.iter().map(|s| s.damage).max();

    let configs = crate::wargaming::tank_configs::build_configs(tid);
    // 收藏车标记取自 tanks.pb field13==2（兼容不含 is_collector 的旧 tank_cache.json）
    let is_collector = crate::wargaming::blitzkit::tank_full(tid)
        .map(|t| t.is_collector)
        .unwrap_or(false);

    Json(json!({
        "id": tank_id,
        "name": name,
        "tier": tier,
        "type": ttype,
        "nation": nation,
        "is_premium": is_premium,
        "is_collector": is_collector,
        "hp": info.and_then(|i| i.hp),
        "speed_forward": info.and_then(|i| i.speed_forward),
        "speed_reverse": info.and_then(|i| i.speed_reverse),
        "hull_traverse": info.and_then(|i| i.hull_traverse),
        "view_range": info.and_then(|i| i.view_range),
        "turret_traverse_speed": info.and_then(|i| i.turret_traverse_speed),
        "gun_depression": info.and_then(|i| i.gun_depression),
        "gun_elevation": info.and_then(|i| i.gun_elevation),
        "armor": armor,
        "shells": shells,
        "damage_max": dmg_max,
        "configs": configs.as_ref(),
        "image": format!("/api/tank_image/{}", tank_id),
    }))
    .into_response()
}

/// 浏览器端文件导入：接收 .wotbreplay 原始字节（?name=文件名），保存到调试回放目录，
/// 返回落盘路径。
async fn replay_upload_handler(
    axum::extract::State(state): axum::extract::State<AppState>,
    axum::extract::Query(q): axum::extract::Query<HashMap<String, String>>,
    body: axum::body::Bytes,
) -> Response {
    if body.is_empty() {
        return (axum::http::StatusCode::BAD_REQUEST, "empty upload").into_response();
    }
    let raw = q
        .get("name")
        .cloned()
        .unwrap_or_else(|| "imported.wotbreplay".into());
    let mut name = raw
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or("imported.wotbreplay")
        .to_string();
    if !name.ends_with(".wotbreplay") {
        name.push_str(".wotbreplay");
    }
    let dir = state.replay_dir.clone();
    let path = dir.join(&name);
    let bytes = body.len();
    let display = path.to_string_lossy().to_string();
    // 建目录与写盘挪 blocking（async 上下文直接 fs::write 全量 body 会占 worker）
    match tokio::task::spawn_blocking(move || -> std::io::Result<()> {
        std::fs::create_dir_all(&dir)?;
        std::fs::write(&path, &body)
    })
    .await
    {
        Ok(Ok(())) => Json(json!({ "path": display, "bytes": bytes })).into_response(),
        Ok(Err(e)) => (
            axum::http::StatusCode::INTERNAL_SERVER_ERROR,
            format!("save failed: {e}"),
        )
            .into_response(),
        Err(e) => (
            axum::http::StatusCode::INTERNAL_SERVER_ERROR,
            format!("save task failed: {e}"),
        )
            .into_response(),
    }
}
