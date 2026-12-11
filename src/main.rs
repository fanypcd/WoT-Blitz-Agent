// 业务模块在 lib.rs（wotb_agent::），本文件只保留 CLI 定义与命令分发。

use anyhow::Result;
use clap::{Parser as ClapParser, Subcommand};
use std::path::{Path, PathBuf};

use wotb_agent::replay::combat::CombatTimeline;
use wotb_agent::wargaming::tank_resolver::TankResolver;

#[derive(ClapParser)]
#[command(
    name = "wotb-agent",
    // 产品版本单一源 = [workspace.metadata.release].version（build.rs 注入，见 AGENTS.md 发布政策）
    version = env!("WOTB_AGENT_RELEASE_VERSION"),
    about = "WoTB Replay Analysis Agent"
)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

/// 在临时 Tokio multi-thread 运行时中执行异步任务。
fn block_on<T>(fut: impl std::future::Future<Output = Result<T>>) -> Result<T> {
    tokio::runtime::Runtime::new()?.block_on(fut)
}

/// 可选加载坦克缓存（文件缺失或解析失败返回 None）。
fn load_resolver(tank_cache: Option<&Path>) -> Option<TankResolver> {
    tank_cache
        .filter(|p| p.exists())
        .and_then(|p| TankResolver::load_from_json_file(p).ok())
}

/// 打开 `.wotbreplay` 并读取包流数据；`translate` 为 true 时按运行平台转换 Windows/WSL 路径。
fn open_replay_packets(
    file: &Path,
    translate: bool,
) -> Result<(
    PathBuf,
    wotbreplay_parser::replay::Replay<std::fs::File>,
    wotbreplay_parser::models::data::Data,
)> {
    let path = if translate {
        PathBuf::from(
            wotb_agent::models::config::ReplayConfig::translate_with_mode(
                &file.to_string_lossy(),
                "auto",
            ),
        )
    } else {
        file.to_path_buf()
    };
    let mut replay = wotbreplay_parser::replay::Replay::open(std::fs::File::open(&path)?)
        .map_err(|e| anyhow::anyhow!("Failed to open replay: {e}"))?;
    let data = replay
        .read_data()
        .map_err(|e| anyhow::anyhow!("Failed to read data: {e}"))?;
    Ok((path, replay, data))
}

fn print_bbox(label: &str, bbox: Option<&wotb_agent::wargaming::dvpl::BoundingBox>) {
    if let Some(b) = bbox {
        println!(
            "  {label:<12} min({:.2}, {:.2}, {:.2}) max({:.2}, {:.2}, {:.2})",
            b.min[0], b.min[1], b.min[2], b.max[0], b.max[1], b.max[2]
        );
    }
}

fn print_vec3(label: &str, v: Option<[f32; 3]>) {
    if let Some(p) = v {
        println!("  {label:<14} [{:.2}, {:.2}, {:.2}]", p[0], p[1], p[2]);
    }
}

/// CombatTimeline 的 CLI 打印（表现层；核心库不绑定 IO，字段均 pub）。
fn print_combat_timeline(tl: &CombatTimeline) {
    println!();
    println!("--- Combat Event Timeline ---");
    println!("  Entities: {}", tl.entity_count);
    println!("  Deaths: {}", tl.death_count);
    println!("  Total damage tracked: {}", tl.total_damage_tracked);
    println!();

    if !tl.entity_names.is_empty() {
        println!("  Player mapping ({}):", tl.entity_names.len());
        for (eid, name) in tl.entity_names.iter() {
            println!("    0x{:08x} = {}", eid, name);
        }
        println!();
    }

    let deaths = tl.death_events();
    if !deaths.is_empty() {
        println!("  Deaths:");
        for (t, _, name) in &deaths {
            println!("    t={:.1}s  {}", t, name);
        }
        println!();
    }

    let health = tl.health_timeline();
    if !health.is_empty() {
        println!("  Health changes (damage > 100):");
        println!(
            "    {:>8} {:<25} {:>10} {:>8}",
            "Time", "Player", "Damage", "HP left"
        );
        println!("    {}", "-".repeat(55));
        for (t, _, name, hp, dmg) in health.iter().filter(|(_, _, _, _, d)| *d > 100) {
            println!("    {:>7.1}s {:<25} -{:>8} {:>8}", t, name, dmg, hp);
        }
    }
}

#[derive(Subcommand)]
enum Commands {
    /// Parse a single replay file
    Single {
        /// Path to the .wotbreplay file
        file: PathBuf,
        /// Output JSON instead of text
        #[arg(short, long)]
        json: bool,
        /// Tank cache file path (JSON)
        #[arg(long)]
        tank_cache: Option<PathBuf>,
    },
    /// Dump the map registry (id → key/space/display) as JSON for asset packing
    DumpMapIndex,
    /// Export per-tank data JSONs (armor/configs/origins) for static asset packing
    DumpTankData {
        /// Output directory for {tank_id}.json files
        #[arg(long, default_value = "data/tank_data")]
        out: PathBuf,
        /// Stage model-part metadata from an existing asset pack using its own model definitions
        #[arg(long, requires = "out")]
        from_pack: Option<PathBuf>,
    },
    /// Export the global shell-id → shell-type table as JSON（射击复现弹种反解表；
    /// tanks.pb 全量展开，与回放 shell_id 同域——静态资产面前端常量生成入口）
    DumpShellKinds {
        /// Write JSON to file instead of stdout（资产打包器的取数入口）
        #[arg(long)]
        out: Option<PathBuf>,
    },
    /// Export consumer facets for one replay (playback / ai-review JSON；HoF 是消费方投影，不导出)
    Facets {
        /// Path to the .wotbreplay file
        file: PathBuf,
        /// Comma-separated parts: playback,ai
        #[arg(long, default_value = "playback,ai")]
        parts: String,
        /// Output directory (default: alongside the replay file)
        #[arg(short, long)]
        out: Option<PathBuf>,
        /// Tank cache file path (JSON)
        #[arg(long)]
        tank_cache: Option<PathBuf>,
    },
    /// Build tank resolver from local BlitzKit pb data (no WG API needed)
    FetchTanks {
        /// Output file path
        #[arg(short, long, default_value = "data/tank_cache.json")]
        output: PathBuf,
    },
    /// Parse game data files (DVPL format) for armor/collision data
    ParseGame {
        /// Tank dev name (e.g. R132_T100LT)
        dev_name: String,
        /// Game data directory (auto-detected if omitted)
        #[arg(long)]
        game_dir: Option<PathBuf>,
    },
    /// Batch-extract armor/collision data from game DVPL files into game_data/ (portable)
    ExtractGame {
        /// Game data directory (auto-detected if omitted)
        #[arg(long)]
        game_dir: Option<PathBuf>,
        /// Output directory for extracted per-tank JSON files
        #[arg(long, default_value = "data/game_data")]
        output: PathBuf,
        /// Re-extract even if output file already exists
        #[arg(long)]
        force: bool,
    },
    /// Download BlitzKit tanks.pb (对照/兜底来源) to data/
    FetchBlitzkit {
        /// Output file path（tanks.pb）
        #[arg(long, default_value = "data/tanks.pb")]
        output: PathBuf,
    },
    /// Pre-extract heightmap terrain cache for all maps into data/cache/terrain/
    FetchTerrain {
        /// Re-extract even if already cached
        #[arg(long)]
        force: bool,
    },
    /// Pre-extract minimap ground textures (low-quality playback ground) for all maps
    /// into data/cache/maps/
    FetchMinimaps {
        /// Re-extract even if already cached
        #[arg(long)]
        force: bool,
    },
    /// One-click update of all derived game data after a game patch
    /// (BlitzKit pb -> game_data/ -> tank_cache.json), game-version aware
    UpdateData {
        /// Game data directory (auto-detected if omitted)
        #[arg(long)]
        game_dir: Option<PathBuf>,
        /// tanks.pb output path (models.pb is written alongside)
        #[arg(long, default_value = "data/tanks.pb")]
        output: PathBuf,
        /// tank_cache.json output path
        #[arg(long, default_value = "data/tank_cache.json")]
        tank_cache: PathBuf,
        /// game_data output directory
        #[arg(long, default_value = "data/game_data")]
        game_data: PathBuf,
        /// Skip BlitzKit download (rebuild from existing pb)
        #[arg(long)]
        offline: bool,
        /// Force full game_data re-extraction even if game version unchanged
        #[arg(long)]
        force: bool,
        /// Only report version status and planned actions, change nothing
        #[arg(long)]
        check: bool,
    },
    /// View 3D tank model in browser (requires `web-debug` feature)
    #[cfg(feature = "web-debug")]
    View {
        /// Tank ID
        tank_id: u32,
        /// Tank cache file
        #[arg(long)]
        tank_cache: Option<PathBuf>,
    },
    /// Launch the frozen local Web/3D debug UI (requires `web-debug` feature)
    #[cfg(feature = "web-debug")]
    Web {
        /// Local replay directory (defaults to data/replay_samples)
        #[arg(short, long)]
        replay_dir: Option<PathBuf>,
    },
    /// Analyze combat events from a replay
    Combat {
        /// Path to the .wotbreplay file (Windows `C:\...` and WSL `/mnt/c/...` styles both accepted)
        file: PathBuf,
        /// Output JSON instead of text
        #[arg(short, long)]
        json: bool,
        /// Write per-shot replay data (positions/orientations) as JSON to this path
        #[arg(long)]
        shots_json: Option<PathBuf>,
        /// Write raw entity streams (type=10/prop2/launches/endpoints/direct-hits) as JSON for WI alignment scans
        #[arg(long)]
        streams_json: Option<PathBuf>,
    },
    /// 解析回放文件玩家开局配置（队伍/坦克/初始血量/耐久加成/弹种表）
    Loadout {
        /// Path to the .wotbreplay file (Windows `C:\...` and WSL `/mnt/c/...` styles both accepted)
        file: PathBuf,
        /// Output JSON instead of text
        #[arg(short, long)]
        json: bool,
    },
    /// 全场实时回放：解析整场战斗并在浏览器中连续播放（需要 `web-debug` 特性）
    #[cfg(feature = "web-debug")]
    Playback {
        /// Path to the .wotbreplay file
        file: PathBuf,
    },
}

fn main() -> Result<()> {
    let cli = Cli::parse();

    match cli.command {
        #[cfg(feature = "web-debug")]
        Commands::View {
            tank_id,
            tank_cache,
        } => {
            return block_on(async {
                let resolver_path =
                    tank_cache.unwrap_or_else(|| wotb_agent::data::data_path("tank_cache.json"));
                let resolver = TankResolver::load_from_json_file(&resolver_path).map_err(|e| {
                    eprintln!("Failed to load tank cache: {}. Run `fetch-tanks` first.", e);
                    e
                })?;

                let name = resolver
                    .resolve(tank_id)
                    .unwrap_or_else(|| format!("tank_{}", tank_id));
                eprintln!("Starting 3D viewer for {} (id={})...", name, tank_id);
                eprintln!(
                    "Models served via local cache proxy (/glb/{}/...), first fetch cached to data/cache/models/.",
                    tank_id
                );

                wotb_agent::wargaming::viewer::serve(resolver, tank_id, None).await
            });
        }
        #[cfg(feature = "web-debug")]
        Commands::Web { replay_dir } => {
            return block_on(wotb_agent::web::serve(replay_dir));
        }
        #[cfg(feature = "web-debug")]
        Commands::Playback { file } => {
            return block_on(wotb_agent::wargaming::playback_viewer::serve_standalone(
                &file,
            ));
        }
        Commands::ParseGame { dev_name, game_dir } => {
            use wotb_agent::wargaming::dvpl::{CollisionData, DvplFile};

            let game_dir =
                wotb_agent::wargaming::game_extract::resolve_game_dir(game_dir.as_deref())?;
            let nations = [
                "ussr", "usa", "germany", "uk", "japan", "china", "france", "european", "other",
            ];
            let mut found = false;

            for nation in &nations {
                let filepath = wotb_agent::wargaming::game_extract::resolve_client_path(
                    &game_dir,
                    &format!("3d/Tanks/Parameters/{}/{}.yaml.dvpl", nation, dev_name),
                );
                if filepath.exists() {
                    eprintln!("Found: {}", filepath.display());
                    let dvpl = DvplFile::read(&filepath)?;
                    let text = String::from_utf8_lossy(&dvpl.data);
                    eprintln!(
                        "Decompressed: {} bytes (compression type {})",
                        dvpl.data.len(),
                        dvpl.compression_type
                    );

                    let collision = CollisionData::parse_from_yaml(&text);
                    println!("\n=== {} Collision Data ===\n", dev_name);
                    if let Some(ref c) = collision {
                        print_bbox("Hull bbox:", c.hull_bbox.as_ref());
                        print_bbox("Turret bbox:", c.turret_bbox.as_ref());
                        print_bbox("Gun bbox:", c.gun_bbox.as_ref());
                        print_bbox("Chassis bbox:", c.chassis_bbox.as_ref());
                        if let Some(th) = c.average_thickness_hull {
                            println!("  Avg thickness hull:   {:.1}mm", th);
                        }
                        print_vec3("Hull points:", c.hull_points);
                        print_vec3("Turret points:", c.turret_points);
                        print_vec3("Gun points:", c.gun_points);
                    }

                    found = true;
                    break;
                }
            }

            if !found {
                eprintln!("YAML file not found in any nation directory.");
            }

            for nation in &nations {
                let xml_path = wotb_agent::wargaming::game_extract::resolve_client_path(
                    &game_dir,
                    &format!("XML/item_defs/vehicles/{}/{}.xml.dvpl", nation, dev_name),
                );
                if xml_path.exists() {
                    eprintln!("\nFound XML: {}", xml_path.display());
                    let dvpl = DvplFile::read(&xml_path)?;
                    let text = String::from_utf8_lossy(&dvpl.data);
                    let armor = wotb_agent::wargaming::dvpl::ArmorModel::parse_from_xml(&text);
                    if let Some(ref am) = armor {
                        println!("\n=== Armor Model ===");
                        println!("  Hull plates: {:?}", am.hull.plates);
                        if let Some(ref t) = am.turret {
                            println!("  Turret plates: {:?}", t.plates);
                        }
                        if let Some(ref g) = am.gun {
                            println!("  Gun plates: {:?}", g.plates);
                        }
                        if let Some(ref c) = am.chassis {
                            println!("  Chassis: left={} right={}", c.left_track, c.right_track);
                        }
                    }
                    break;
                }
            }
            return Ok(());
        }
        Commands::ExtractGame {
            game_dir,
            output,
            force,
        } => {
            let stats = wotb_agent::wargaming::game_extract::extract_all(
                game_dir.as_deref(),
                &output,
                force,
            )?;
            println!("\n=== Game Data Extraction ===");
            println!("  Output dir:   {}", output.display());
            println!("  Extracted:    {}", stats.extracted);
            println!(
                "  Cached:       {} (already present, use --force to re-extract)",
                stats.cached
            );
            println!(
                "  Missing src:  {} (file absent in game dir)",
                stats.missing_files
            );
            println!("  Parse failed: {}", stats.parse_failed);
            println!("  No dev_name:  {}", stats.skipped_no_name);
            println!("  Write failed: {}", stats.write_failed);
            return Ok(());
        }
        Commands::FetchBlitzkit { output } => {
            let n = block_on(wotb_agent::wargaming::blitzkit::fetch_and_save(&output))?;
            println!(
                "Saved tanks.pb ({}) — parsed {} tanks",
                output.display(),
                n
            );
            return Ok(());
        }
        Commands::FetchTerrain { force } => {
            let (total, extracted, cached, failed) =
                wotb_agent::wargaming::map_assets::cache_all_terrain(force);
            println!("=== Terrain cache (data/cache/terrain) ===");
            println!("  Maps in registry: {}", total);
            println!("  Extracted:        {}", extracted);
            println!("  Already cached:   {} (use --force to re-extract)", cached);
            if !failed.is_empty() {
                eprintln!("  Failed ({}): {:?}", failed.len(), failed);
            }
            return Ok(());
        }
        Commands::FetchMinimaps { force } => {
            let (entries, spaces, extracted, cached, failed) =
                wotb_agent::wargaming::map_assets::cache_all_minimaps(force);
            println!("=== Minimap cache (data/cache/maps/<space>.minimap.webp) ===");
            println!("  Registry entries: {entries}");
            println!("  Spaces:           {spaces} (first entry per space)");
            println!("  Extracted:        {extracted}");
            println!("  Already cached:   {cached} (use --force to re-extract)");
            if !failed.is_empty() {
                eprintln!("  Failed ({}): {:?}", failed.len(), failed);
            }
            return Ok(());
        }
        Commands::UpdateData {
            game_dir,
            output,
            tank_cache,
            game_data,
            offline,
            force,
            check,
        } => {
            cmd_update_data(
                game_dir.as_deref(),
                &output,
                &tank_cache,
                &game_data,
                offline,
                force,
                check,
            )?;
            return Ok(());
        }
        Commands::Single {
            file,
            json,
            tank_cache,
        } => {
            let resolver = load_resolver(tank_cache.as_deref());
            let parser = if let Some(ref r) = resolver {
                wotb_agent::replay::parser::ReplayParser::with_resolver(r)
            } else {
                wotb_agent::replay::parser::ReplayParser::new()
            };
            let summary = parser.parse_file(&file)?;

            if json {
                let json = serde_json::to_string_pretty(&summary)?;
                println!("{}", json);
            } else {
                print_single_replay(&summary);
            }
        }
        Commands::Facets {
            file,
            parts,
            out,
            tank_cache,
        } => {
            wotb_agent::facets::export_cli(&file, &parts, out.as_deref(), tank_cache.as_deref())?;
        }
        Commands::DumpMapIndex => {
            println!("{}", wotb_agent::wargaming::map_assets::dump_map_index());
        }
        Commands::DumpTankData { out, from_pack } => {
            use wotb_agent::wargaming::tank_configs::{export_tank_data, refresh_pack_model_parts};
            let total = match from_pack {
                Some(pack) => refresh_pack_model_parts(&pack, &out)?,
                None => export_tank_data(&out)?,
            };
            println!("导出 {total} 份 per-tank JSON → {}", out.display());
        }
        Commands::DumpShellKinds { out } => {
            let table = wotb_agent::replay::loadout::ShellKindTable::from_tanks_pb();
            let json = table.to_json();
            match out {
                Some(path) => {
                    if let Some(dir) = path.parent() {
                        std::fs::create_dir_all(dir)?;
                    }
                    std::fs::write(&path, json)?;
                    eprintln!("shell kinds table -> {}", path.display());
                }
                None => print!("{}", json),
            }
        }
        Commands::FetchTanks { output } => {
            eprintln!("Building tank resolver from local BlitzKit data (no WG API)...");
            let resolver = TankResolver::from_blitzkit()?;
            eprintln!("Built {} tanks from BlitzKit pb data", resolver.len());
            resolver.save_to_json_file(&output)?;
            eprintln!("Saved to: {}", output.display());
        }
        Commands::Combat {
            file,
            json,
            shots_json,
            streams_json,
        } => {
            let (file, mut replay, data) = open_replay_packets(&file, true)?;
            let raw_packets = wotb_agent::replay::raw_packet_tuples(&data, 0);

            let timeline = CombatTimeline::parse_packets(&raw_packets);

            // 双方炮管俯仰的车型极限锚定表：battle_results × tank_cache.json（best-effort，
            // 缓存缺失时俯仰走回退路径并打质量标记）
            let br = replay.read_battle_results().ok();
            let author_nick = br
                .as_ref()
                .map(wotb_agent::replay::combat::author_nick_from_battle_results)
                .or_else(|| replay.read_meta().ok().map(|m| m.player_name.clone()))
                .unwrap_or_default();
            // 实际搭载 comp blob：俯仰锚定按实际搭载的炮对号（多炮车非顶级主炮范围不同）
            let comps = br
                .as_ref()
                .map(|br| {
                    let valid: Vec<u32> =
                        br.player_results.iter().map(|pr| pr.info.tank_id).collect();
                    wotb_agent::replay::playback::collect_comp_descriptors(&raw_packets, &valid)
                })
                .unwrap_or_default();
            let cache_path = wotb_agent::data::data_path("tank_cache.json");
            let pitch_limits = br
                .as_ref()
                .and_then(|br| {
                    load_resolver(Some(cache_path.as_path()))
                        .map(|r| r.pitch_limits_from_battle_results(br, &comps))
                })
                .unwrap_or_default();
            let mut shot_replay =
                wotb_agent::replay::combat::extract_shot_replays_auto_with_limits(
                    &raw_packets,
                    &author_nick,
                    &pitch_limits,
                )?;
            // 弹种回填：全局 shell_id → tanks.pb 原始弹种串（兜底链各级来源统一识别）
            wotb_agent::replay::loadout::ShellKindTable::shared().annotate(&mut shot_replay);
            // UpdateArena 竞技场状态流（子类型名表 + PERIOD 战局阶段时间线，报告 §4.5）
            let arena_updates = wotb_agent::replay::combat::collect_arena_updates(&raw_packets);
            let arena_periods = wotb_agent::replay::combat::parse_arena_periods(&arena_updates);

            if json {
                let combined = serde_json::json!({
                    "timeline": timeline,
                    "shot_replay": shot_replay,
                    "arena_updates": arena_updates,
                    "arena_periods": arena_periods,
                });
                println!("{}", serde_json::to_string_pretty(&combined)?);
            } else {
                println!("\n========================================================");
                println!("  Combat Event Analysis: {}", file.display());
                println!("========================================================");
                print_combat_timeline(&timeline);

                println!("\n========================================================");
                if let Some(path) = shots_json {
                    std::fs::write(&path, serde_json::to_string_pretty(&shot_replay)?)?;
                    println!(
                        "Shot replay data written: {} ({} shots)",
                        path.display(),
                        shot_replay.len()
                    );
                }
            }
            if let Some(path) = streams_json {
                std::fs::write(
                    &path,
                    serde_json::to_string(&wotb_agent::replay::combat::dump_replay_streams(
                        &raw_packets,
                    ))?,
                )?;
                eprintln!("Entity streams written: {}", path.display());
            }
        }
        Commands::Loadout { file, json } => {
            let (file, mut replay, data) = open_replay_packets(&file, true)?;
            let br = replay
                .read_battle_results()
                .map_err(|e| anyhow::anyhow!("Failed to read battle results: {}", e))?;

            let raw_packets = wotb_agent::replay::raw_packet_tuples(&data, 5);

            let loadouts = wotb_agent::replay::loadout::collect_player_loadouts(&raw_packets, &br);
            if json {
                println!("{}", serde_json::to_string_pretty(&loadouts)?);
            } else {
                println!("\n========================================================");
                println!("  Player Loadouts: {}", file.display());
                println!("========================================================");
                for l in &loadouts {
                    println!(
                        "T{} {} {} (eid={:08x})",
                        l.team, l.nickname, l.tank_name, l.entity_id
                    );
                    match (l.hp_base, l.hp_bonus_pct) {
                        (0, _) => println!("  HP {} (基准未知)", l.hp_initial),
                        (base, Some(pct)) => println!(
                            "  HP {}/{} (+{:.1}% {})",
                            l.hp_initial,
                            base,
                            pct,
                            if l.durability_equipment.is_empty() {
                                ""
                            } else {
                                &l.durability_equipment
                            }
                        ),
                        (base, None) => println!("  HP {}/{}", l.hp_initial, base),
                    }
                    for (i, s) in l.shells.iter().enumerate() {
                        println!(
                            "  shell {} 0x{:06x} {} dmg={} pen={}",
                            i, s.global_id, s.kind, s.damage, s.penetration
                        );
                    }
                    if let Some(lo) = &l.loadout {
                        println!(
                            "  equipment {}/9: {:?}",
                            lo.equipment_count, lo.equipment_ids
                        );
                        for (label, items) in [
                            ("consumable", &lo.consumables),
                            ("provision", &lo.provisions),
                            ("ability", &lo.abilities),
                        ] {
                            for it in items {
                                println!(
                                    "  {label}[{}] wire=0x{:02x} state={} id={}",
                                    it.index,
                                    it.wire_code,
                                    it.state,
                                    it.logical_id.as_deref().unwrap_or("UNKNOWN")
                                );
                            }
                        }
                    } else {
                        println!("  loadout: 无 Type5 framing");
                    }
                }
                println!("共 {} 名玩家", loadouts.len());
            }
        }
    }

    Ok(())
}

/// `update-data` 命令：游戏版本更新后的一键数据更新。
/// 链路：下载 BlitzKit pb（--offline 可跳过）→ 提取 game_data/（版本变化或 --force
/// 全量重提，否则增量补缺失的新坦克）→ 重建 tank_cache.json → 刷新 data_version.json 清单。
/// 注意顺序：必须先写新 tanks.pb 再调 load_tanks（OnceLock 进程内缓存），否则读到旧数据。
fn cmd_update_data(
    game_dir: Option<&Path>,
    output: &Path,
    tank_cache_path: &Path,
    game_data_dir: &Path,
    offline: bool,
    force: bool,
    check: bool,
) -> Result<()> {
    use wotb_agent::wargaming::data_version::{now_rfc3339, DataVersionManifest};
    use wotb_agent::wargaming::game_extract as ge;

    let gdir = ge::resolve_game_dir(game_dir).ok();
    let current_version = gdir.as_deref().and_then(ge::game_version);

    // 版本变化判定：清单已记录 → 直接比对；清单缺失 → version.txt.dvpl 的 mtime
    // 晚于 game_data 最新文件则视为游戏已更新（mtime 兜底启发式）。
    let manifest = DataVersionManifest::load();
    let version_changed = match current_version.as_deref() {
        Some(cur) if manifest.has_version() => cur != manifest.game_version,
        Some(_) => match (&gdir, game_data_dir.exists()) {
            (Some(d), true) => ge::game_dir_newer_than_data(d, game_data_dir),
            _ => false,
        },
        None => false,
    };

    println!("=== Data Update (game-version aware) ===");
    println!(
        "  Game dir:       {}",
        gdir.as_ref()
            .map(|p| p.display().to_string())
            .unwrap_or_else(|| "<not found>".into())
    );
    println!(
        "  Game version:   {} (manifest: {})",
        current_version.as_deref().unwrap_or("<unknown>"),
        if manifest.has_version() {
            manifest.game_version.as_str()
        } else {
            "<none>"
        }
    );
    println!(
        "  Version change: {}",
        if version_changed { "YES" } else { "no" }
    );

    if check {
        println!(
            "  Plan: {} -> {} ({}) -> rebuild {}; refresh data_version.json",
            if offline {
                "rebuild from existing pb"
            } else {
                "download BlitzKit pb"
            },
            game_data_dir.display(),
            if force || version_changed {
                "full re-extract"
            } else {
                "incremental, missing only"
            },
            tank_cache_path.display(),
        );
        println!("  --check mode: nothing was changed.");
        return Ok(());
    }

    if gdir.is_none() {
        anyhow::bail!("Game directory not found (needed for version detection and extraction). Pass --game-dir explicitly.");
    }

    // 1. BlitzKit pb（tanks.pb + models.pb 一起下载；换源转正（2026-10-15）后本机编码的
    //    pb 是现役来源，此步仅作对照/兜底——日常刷新用 --offline 保留本机 pb）
    if !offline {
        eprintln!("Downloading BlitzKit definitions ...");
        let n = block_on(wotb_agent::wargaming::blitzkit::fetch_and_save(output))?;
        println!("  BlitzKit: downloaded tanks.pb + models.pb ({} tanks)", n);
    } else {
        println!("  BlitzKit: skipped (--offline)");
    }

    // 2. 提取 game_data（版本变化或 --force 全量重提，否则增量补缺失）
    //    必须先于 tank_cache 重建：装甲摘要的客户端优先链读的就是 game_data；旧顺序
    //    在空目录上重建 cache 会静默落到“取最大板厚”近似（2026-11-06 超测 r2/r3 事故）。
    let full = force || version_changed;
    if full {
        eprintln!("Re-extracting ALL game_data (version changed or --force) ...");
    }
    let stats = ge::extract_all(game_dir, game_data_dir, full)?;
    println!(
        "  Game data: extracted={} cached={} missing={} failed={} ({})",
        stats.extracted,
        stats.cached,
        stats.missing_files,
        stats.parse_failed + stats.write_failed,
        if full { "full" } else { "incremental" }
    );
    let tank_total = wotb_agent::wargaming::blitzkit::load_tanks().len();
    // 以磁盘上的实际覆盖计数（--force 时 stats 只统计本次重提，预置的基线文件不算
    // cached；用 stats 会把 743/743 误报成 5/743，也会写错 data_version）。
    let game_data_files = std::fs::read_dir(game_data_dir)
        .map(|rd| {
            rd.filter_map(|e| e.ok())
                .filter(|e| e.path().extension().is_some_and(|ext| ext == "json"))
                .count()
        })
        .unwrap_or(0);
    if tank_total > 0 && game_data_files == 0 {
        anyhow::bail!(
            "game_data 为空（{} 辆坦克，0 份提取）：拒绝在空装甲模型上重建 tank_cache \
             （否则所有装甲摘要会回退成“取最大板厚”近似）",
            tank_total
        );
    }
    if game_data_files < tank_total {
        eprintln!(
            "  warning: game_data 覆盖 {}/{} 辆（缺 {} 辆）；缺失车的装甲摘要将回退 BlitzKit 近似",
            game_data_files,
            tank_total,
            tank_total - game_data_files
        );
    }

    // 3. 重建 tank_cache.json（透传 --game-data；此时 game_data 已就位）
    let resolver = TankResolver::from_blitzkit_with_game_data(game_data_dir)?;
    resolver.save_to_json_file(tank_cache_path)?;
    let tank_count = Some(resolver.len());
    println!(
        "  Tank cache: rebuilt {} ({} tanks)",
        tank_cache_path.display(),
        resolver.len()
    );

    // 4. 孤立 game_data（版本更新后被移除的坦克）：只提示不删除
    let orphans = ge::orphan_game_data_ids(game_data_dir);
    if !orphans.is_empty() {
        println!(
            "  Orphan game_data (not in current tanks.pb): {} files, e.g. {:?}",
            orphans.len(),
            &orphans[..orphans.len().min(5)]
        );
    }

    // 5. 刷新版本清单
    DataVersionManifest {
        game_version: current_version.unwrap_or_default(),
        tank_cache_updated_at: Some(now_rfc3339()),
        game_data_updated_at: Some(now_rfc3339()),
        tank_count,
        game_data_files: Some(game_data_files),
    }
    .save()?;

    println!("  Manifest: data/data_version.json updated");
    println!(
        "Note: armor summary prefers client game_data/{{id}}.json (primary plates); \
         missing game_data falls back to BlitzKit models.pb max-plate approximation."
    );
    Ok(())
}

fn print_single_replay(summary: &wotb_agent::models::battle::BattleSummary) {
    println!();
    println!("========================================================");
    println!("  Single Replay: {}", summary.file_name);
    println!("========================================================");
    println!();
    println!(
        "  Player:     {} (id={})",
        summary.author_nickname, summary.author_account_id
    );
    println!(
        "  Tank:       {} (id={})",
        summary.author_tank_name, summary.author_tank_id
    );
    println!(
        "  Map:        {} (id={:#06x})",
        summary.map_name, summary.map_id
    );
    println!("  Mode:       {:?}", summary.room_type);
    println!("  Duration:   {:.1}s", summary.battle_duration_secs);
    println!("  Time:       {}", summary.datetime);
    println!("  Winner:     Team {}", summary.winner_team);
    println!(
        "  Author:     Team {} ({})",
        summary.author_team,
        if summary.author_won { "WON" } else { "LOST" }
    );
    println!();

    let a = &summary.author;
    println!("--- Author Stats ---");
    println!(
        "  HP left:       {} {}",
        a.hitpoints_left,
        if a.is_auto_destroyed {
            "(AUTO-DESTROYED)"
        } else {
            ""
        }
    );
    println!("  Credits:       {}", a.total_credits);
    println!("  XP:            {}", a.total_xp);
    println!(
        "  Shots/Hits:    {}/{} ({:.0}%)",
        a.n_shots,
        a.n_hits,
        if a.n_shots > 0 {
            a.n_hits as f64 / a.n_shots as f64 * 100.0
        } else {
            0.0
        }
    );
    println!("  Penetrations:  {}", a.n_penetrations);
    println!("  Splashes:      {}", a.n_splashes);
    println!("  Damage:        {}", a.damage_dealt);
    println!();

    println!("--- All Players ({} total) ---", summary.players.len());
    println!(
        "  {:<3} {:<25} {:<5} {:<7} {:<6} {:>5} {:>5} {:>5} {:>7} {:>7} {:>5} {:>7}",
        "#",
        "Nickname",
        "Team",
        "Tank",
        "XP",
        "Shots",
        "Hits",
        "Pens",
        "Dmg",
        "Block",
        "Kills",
        "mmRat"
    );
    println!("  {}", "-".repeat(95));
    for (i, p) in summary.players.iter().enumerate() {
        let is_author = p.account_id == summary.author_account_id;
        let marker = if is_author { "*" } else { " " };
        println!(
            "{} {:<2} {:<25} {:<5} {:<7} {:<6} {:>5} {:>5} {:>5} {:>7} {:>7} {:>5} {:>7.1}",
            marker,
            i + 1,
            p.nickname,
            p.team,
            p.tank_name,
            p.base_xp,
            p.n_shots,
            p.n_hits_dealt,
            p.n_penetrations_dealt,
            p.damage_dealt,
            p.damage_blocked,
            p.n_enemies_destroyed,
            p.mm_rating.unwrap_or(0.0)
        );
    }
    println!("\n  (* = replay author)");

    // 结算补充字段（battle_results #301 crate 未暴露部分：死因/寿命/点亮/毁灭协助/炮印）
    println!("--- Settlement（存活/死因/寿命/点亮/毁灭协助/炮印） ---");
    for p in &summary.players {
        let fate = match p.death_reason {
            Some(-1) => format!("幸存(寿命 {}s)", p.life_time_secs.unwrap_or(0)),
            Some(1) => format!("火焰(寿命 {}s)", p.life_time_secs.unwrap_or(0)),
            Some(2) => format!("撞车(寿命 {}s)", p.life_time_secs.unwrap_or(0)),
            Some(3) => format!("世界(寿命 {}s)", p.life_time_secs.unwrap_or(0)),
            Some(d) => format!("死因{d}"),
            None => "击毁".to_string(),
        };
        let killer = p
            .killer_id
            .map(|k| format!(" · 击杀者 {k}"))
            .unwrap_or_default();
        println!(
            "  {:<25} {} · 点亮 {} · 毁灭协助 {} · 炮印 {}{}",
            p.nickname,
            fate,
            p.n_enemies_spotted
                .map(|v| v.to_string())
                .unwrap_or_else(|| "?".into()),
            p.destruction_assistance
                .map(|v| v.to_string())
                .unwrap_or_else(|| "?".into()),
            p.gun_marks
                .map(|v| v.to_string())
                .unwrap_or_else(|| "?".into()),
            killer
        );
    }
    println!("\n========================================================");
}
