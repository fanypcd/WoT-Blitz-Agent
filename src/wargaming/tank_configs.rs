//! 坦克配置与装甲领域层：
//! - build_configs / resolve_config_index / resolve_shell_by_global_id：
//!   tanks.pb × models.pb × GLB 节点的炮塔/主炮配置面与实际搭载 comp blob 对号；
//! - synth_armor_model：models.pb 逐板装甲合成；
//! - GLOBAL_RESOLVER：进程级 TankResolver（web/standalone 启动时注入一次，
//!   armor_view 数据面按请求读取）；
//! - model_cache_path / tank_data_value：资产路径与坦克数据 JSON。

use std::collections::HashMap;
use std::sync::Arc;

use serde_json::{json, Value};

use crate::wargaming::dvpl::ArmorModel;

/// 逐车机制清单（`data/tank_mechanics.json`，由 `tools/export_tank_mechanics.py` 从
/// 客户端 `3d/Tanks/Parameters/*.yaml` 的 `mechanics:` 导出）。数据只在进程内加载一次；
/// 文件缺失/解析失败时返回空表（该文件由资产打包器 fail-closed 强制存在，见
/// `scripts/export_asset_pack.py`）。
#[derive(serde::Deserialize)]
struct TankMechanicsDoc {
    #[serde(default)]
    tanks: HashMap<String, TankMechanicsEntry>,
}

#[derive(serde::Deserialize)]
struct TankMechanicsEntry {
    #[serde(default)]
    mechanics: Vec<Value>,
}

static TANK_MECHANICS: std::sync::OnceLock<HashMap<u32, Vec<Value>>> = std::sync::OnceLock::new();

fn tank_mechanics_map() -> &'static HashMap<u32, Vec<Value>> {
    TANK_MECHANICS.get_or_init(|| {
        let path = crate::data::data_path("tank_mechanics.json");
        let Ok(text) = std::fs::read_to_string(&path) else {
            eprintln!(
                "warning: 缺少 {} —— 车辆机制不注入 tank_data（先运行 \
                 `python tools/export_tank_mechanics.py`）",
                path.display()
            );
            return HashMap::new();
        };
        let Ok(doc) = serde_json::from_str::<TankMechanicsDoc>(&text) else {
            eprintln!(
                "warning: {} 解析失败 —— 车辆机制不注入 tank_data",
                path.display()
            );
            return HashMap::new();
        };
        doc.tanks
            .into_iter()
            .filter_map(|(id, entry)| {
                let id = id.parse::<u32>().ok()?;
                (!entry.mechanics.is_empty()).then_some((id, entry.mechanics))
            })
            .collect()
    })
}

/// 该车的机制清单（客户端 `mechanics:` 原顺序；无机制 → None，字段省略）。
fn tank_mechanics(tank_id: u32) -> Option<&'static Vec<Value>> {
    tank_mechanics_map().get(&tank_id)
}

/// GLB 缓存目录（data/cache/models；路径解析归领域层，HTTP 伺服在 web::assets）
pub(crate) const GLB_CACHE_DIR: &str = "cache/models";
use crate::wargaming::tank_resolver::TankResolver;

/// 顶级底盘 module_id（tanks.pb `tracks` 末位 = 研发序顶级，与 hull_traverse /
/// "顶级炮塔 × 顶级主炮"同一口径）。C1 塌缩修复的语义选取标记：履带厚度/原点
/// 按**该口径底盘**从 models.pb field5 map 取，不再依赖 map 迭代序。
fn top_track_module(tank_id: u32) -> Option<u32> {
    crate::wargaming::blitzkit::tank_full(tank_id)
        .and_then(|t| t.top_track())
        .map(|tr| tr.module_id)
}

/// 从 models.pb 合成精确装甲模型（逐板厚度/spaced/履带厚度；本地客户端编码或 BlitzKit 兜底）。
/// primaryArmor 是 models.pb 缺项，从 `game_am` 同节段拷贝（缺失时留空串——仅影响展示，
/// 装甲摘要链走 game_data 原路径不受影响）；炮塔/主炮取顶级配置（最后炮塔×最后炮），
/// 履带取顶级底盘，与 game_data 的 XML 顶级配置语义对齐。
fn synth_armor_model_with(
    tank_id: u32,
    mi: Option<&crate::wargaming::blitzkit::TankModelInfo>,
    game_am: Option<&ArmorModel>,
) -> Option<ArmorModel> {
    let mi = mi?;
    let section = |plates: &std::collections::BTreeMap<u32, f32>,
                   spaced: &[u32],
                   primary: Option<&crate::wargaming::dvpl::PrimaryArmor>| {
        crate::wargaming::dvpl::SectionArmor {
            plates: plates.iter().map(|(k, v)| (k.to_string(), *v)).collect(),
            primary: primary
                .cloned()
                .unwrap_or(crate::wargaming::dvpl::PrimaryArmor {
                    front: String::new(),
                    sides: String::new(),
                    rear: String::new(),
                }),
            spaced: spaced.iter().map(|s| s.to_string()).collect(),
        }
    };
    let tank = crate::wargaming::blitzkit::tank_full(tank_id);
    let top_turret_id = tank.as_ref().and_then(|tank| tank.top_turret()).map(|t| t.module_id);
    let top_gun_id = tank.as_ref().and_then(|tank| tank.top_gun()).map(|g| g.module_id);
    let top_turret = mi.turrets.iter().find(|t| Some(t.module_id) == top_turret_id);
    Some(ArmorModel {
        hull: section(
            &mi.hull_plates,
            &mi.hull_spaced,
            game_am.map(|am| &am.hull.primary),
        ),
        turret: top_turret.map(|t| {
            section(
                &t.turret_plates,
                &t.turret_spaced,
                game_am.and_then(|am| am.turret.as_ref()).map(|s| &s.primary),
            )
        }),
        gun: top_turret.and_then(|t| t.guns.iter().find(|g| Some(g.gun_module_id) == top_gun_id)).map(|g| {
            section(
                &g.gun_plates,
                &g.gun_spaced,
                game_am.and_then(|am| am.gun.as_ref()).map(|s| &s.primary),
            )
        }),
        // TODO(2026-10-17): chassis 仍只取顶级履带厚度；6 辆 stock/top 履带厚度不同
        // （4369/5729/12081/18305/21569/21825）与 origin-only 6721 需按 module 透出
        // TrackModelData.thickness/origin，并让查看器按当前底盘选；当前 GLB 只有一组
        // chassis_track_L/R 网格。详见 docs/index.md 未完项。
        chassis: top_track_module(tank_id)
            .and_then(|mid| mi.tracks.get(&mid))
            .and_then(|td| td.thickness)
            .map(|t| crate::wargaming::dvpl::ChassisArmor {
                left_track: t,
                right_track: t,
            }),
    })
}

#[cfg(test)]
pub(crate) fn synth_armor_model(tank_id: u32) -> Option<ArmorModel> {
    let mi = crate::wargaming::blitzkit::model_info(tank_id);
    let game_am = crate::wargaming::game_extract::load_game_data(
        tank_id,
        &crate::data::data_dir().join("game_data"),
    )
    .and_then(|gd| gd.armor_model);
    synth_armor_model_with(tank_id, mi, game_am.as_ref())
}

static GLOBAL_RESOLVER: std::sync::OnceLock<Arc<TankResolver>> = std::sync::OnceLock::new();

pub fn global_resolver() -> Arc<TankResolver> {
    GLOBAL_RESOLVER
        .get_or_init(|| {
            TankResolver::load_from_json_file(&crate::data::data_path("tank_cache.json"))
                .map(Arc::new)
                .unwrap_or_default()
        })
        .clone()
}

/// 导出全部 per-tank JSON（资产打包用）：初始化全局 resolver 后逐车物化。
/// 返回导出份数。CLI `dump-tank-data` 与打包器消费。
pub fn export_tank_data(out: &std::path::Path) -> anyhow::Result<usize> {
    let resolver = TankResolver::load_from_json_file(
        crate::data::data_path("tank_cache.json").as_path(),
    )?;
    let ids = resolver.ids();
    set_global_resolver(resolver);
    let mut problems = Vec::new();
    for &id in &ids {
        if let Err(error) = validate_tank_model_parts(id, &build_configs(id)) {
            problems.push(format!("tank {id}: {error:#}"));
        }
    }
    anyhow::ensure!(problems.is_empty(), "model mapping errors:\n{}", problems.join("\n"));
    std::fs::create_dir_all(out)?;
    let total = ids.len();
    for (i, id) in ids.iter().copied().enumerate() {
        let value = tank_data_value(id);
        std::fs::write(
            out.join(format!("{id}.json")),
            serde_json::to_vec_pretty(&value)?,
        )?;
        if (i + 1) % 100 == 0 {
            eprintln!("  {}/{total}", i + 1);
        }
    }
    Ok(total)
}

/// Stage model-part metadata for an existing version using the pack's own PB and GLB.
/// The output is a fresh tank directory and can be promoted through normal asset publication.
pub fn refresh_pack_model_parts(
    pack: &std::path::Path,
    out: &std::path::Path,
) -> anyhow::Result<usize> {
    use crate::wargaming::blitzkit::parse_models_pb;
    use anyhow::Context;
    use serde_json::value::{to_raw_value, RawValue};

    // Preserve raw JSON numbers in every field outside the model-part projection.
    type RawObject = std::collections::BTreeMap<String, Box<RawValue>>;
    fn read_integer(object: &RawObject, key: &str) -> Option<u64> {
        serde_json::from_str(object.get(key)?.get()).ok()
    }

    anyhow::ensure!(
        !out.exists(),
        "output must be a fresh directory: {}",
        out.display()
    );
    let models: HashMap<_, _> = parse_models_pb(&std::fs::read(pack.join("data/models.pb"))?)?
        .into_iter()
        .map(|model| (model.tank_id, model))
        .collect();
    let mut staged = Vec::new();
    let mut problems = Vec::new();
    let turret_flags = research_turret_flags(&pack.join("research/modules"))?;
    for entry in std::fs::read_dir(pack.join("tank"))? {
        let path = entry?.path();
        if path.extension().and_then(|ext| ext.to_str()) != Some("json") {
            continue;
        }
        let Some(id) = path
            .file_stem()
            .and_then(|stem| stem.to_str())
            .and_then(|stem| stem.parse::<u32>().ok())
        else {
            continue;
        };
        let mut detail: RawObject = serde_json::from_slice(&std::fs::read(&path)?)
            .with_context(|| format!("invalid tank detail: {}", path.display()))?;
        anyhow::ensure!(
            read_integer(&detail, "tank_id") == Some(u64::from(id)),
            "tank ID mismatch in {}",
            path.display()
        );
        let raw_configs = detail
            .get("configs")
            .with_context(|| format!("missing configs in {}", path.display()))?;
        let mut configs: Vec<RawObject> = serde_json::from_str(raw_configs.get())
            .with_context(|| format!("invalid configs in {}", path.display()))?;
        let glb = pack.join("glb").join(id.to_string()).join("model.glb");
        let (turrets, guns) = match visual_model_parts(&glb) {
            Ok(parts) => parts,
            Err(error) => {
                problems.push(format!("tank {id}: {error:#}"));
                continue;
            }
        };
        let mut pairs = std::collections::HashSet::new();
        for config in &mut configs {
            let locals = (read_integer(config, "turret_local"), read_integer(config, "gun_local"));
            let result = (|| -> anyhow::Result<_> {
                anyhow::ensure!(pairs.insert(locals), "duplicate module IDs");
                let (turret, gun) = pack_config_model_nodes(models.get(&id), locals.0, locals.1);
                let has_turret = turret_flags.get(&id).copied();
                let (ti, gi) = checked_model_indices(&turrets, &guns, turret, gun, has_turret)?;
                Ok((turret, gun, has_turret, ti, gi))
            })();
            let (turret, gun, has_turret, ti, gi) = match result {
                Ok(mapping) => mapping,
                Err(error) => {
                    problems.push(format!("tank {id} configuration {locals:?}: {error:#}"));
                    continue;
                }
            };
            config.insert("turret_node".into(), to_raw_value(&turret)?);
            config.insert("gun_node".into(), to_raw_value(&gun)?);
            config.insert("model_has_turret".into(), to_raw_value(&has_turret)?);
            config.insert("model_turret_count".into(), to_raw_value(&turrets.len())?);
            config.insert("model_gun_count".into(), to_raw_value(&guns.len())?);
            config.insert("turret_index".into(), to_raw_value(&ti)?);
            config.insert("gun_index".into(), to_raw_value(&gi)?);
        }
        detail.insert("configs".into(), to_raw_value(&configs)?);
        staged.push((
            path.file_name().unwrap().to_owned(),
            serde_json::to_vec(&detail)?,
        ));
    }
    anyhow::ensure!(problems.is_empty(), "model mapping errors:\n{}", problems.join("\n"));
    anyhow::ensure!(!staged.is_empty(), "no tank files in {}", pack.display());
    std::fs::create_dir_all(
        out.parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(std::path::Path::new(".")),
    )?;
    std::fs::create_dir(out)?;
    for (file, bytes) in &staged {
        std::fs::write(out.join(file), bytes)?;
    }
    Ok(staged.len())
}

fn pack_config_model_nodes(
    model: Option<&crate::wargaming::blitzkit::TankModelInfo>,
    turret_local: Option<u64>,
    gun_local: Option<u64>,
) -> (Option<u32>, Option<u32>) {
    let Some(turret_local) = turret_local else {
        return (None, None);
    };
    let Some(model) = model else {
        return (None, None);
    };
    let mut turrets = model
        .turrets
        .iter()
        .filter(|t| u64::from(t.module_id >> 8) == turret_local);
    let Some(turret) = turrets.next() else {
        return (None, None);
    };
    if turrets.next().is_some() {
        return (None, None);
    }
    let gun = gun_local.and_then(|local| {
        let mut guns = turret
            .guns
            .iter()
            .filter(|g| u64::from(g.gun_module_id >> 8) == local);
        let gun = guns.next()?;
        if guns.next().is_some() {
            return None;
        }
        known_model_node(gun.model_node)
    });
    (known_model_node(turret.model_node), gun)
}

pub(crate) fn set_global_resolver(resolver: TankResolver) {
    let _ = GLOBAL_RESOLVER.set(Arc::new(resolver));
}

/// 单个 GLB 的缓存路径（data/cache/models/{tank_id}/{filename}），按需服务与 fetch-models 全量预热共用。
pub(crate) fn model_cache_path(tank_id: u32, filename: &str) -> std::path::PathBuf {
    crate::data::data_path(GLB_CACHE_DIR)
        .join(tank_id.to_string())
        .join(filename)
}

/// 装甲板/履带厚度的序列化精度：0.01mm。
/// 既去掉 f32 尾差（62.4000015 → 62.4），又保留 6.35 这类真实板值；
/// 不要改回 0.1mm——那会把 6.35 舍成 6.3，HE/判定少 0.05mm。
fn round_armor_mm(f: f64) -> f64 {
    (f * 100.0).round() / 100.0
}

pub(crate) fn tank_data_value(tank_id: u32) -> Value {
    let resolver = global_resolver();

    let info = resolver.resolve_info(tank_id);

    // C 类数据：炮管/底盘碰撞盒仍取本机客户端提取（models.pb 无对应数据）
    let game_data = crate::wargaming::game_extract::load_game_data(
        tank_id,
        &crate::data::data_dir().join("game_data"),
    );
    let m_info = crate::wargaming::blitzkit::model_info(tank_id);
    // 逐板装甲：取自 models.pb（primary 为 models.pb 缺项，合成时从已读 game_data 拷贝）
    let armor_model = synth_armor_model_with(
        tank_id,
        m_info,
        game_data.as_ref().and_then(|gd| gd.armor_model.as_ref()),
    );

    let name = resolver
        .resolve(tank_id)
        .unwrap_or_else(|| format!("tank_{}", tank_id));
    let tier = info
        .as_ref()
        .map(|i| i.tier as u32)
        .filter(|t| *t > 0)
        .unwrap_or(0);
    let tank_type = info
        .as_ref()
        .map(|i| i.tank_type.clone())
        .filter(|t| !t.is_empty() && t != "unknown")
        .unwrap_or_else(|| "unknown".to_string());
    let nation = info
        .as_ref()
        .map(|i| i.nation.clone())
        .filter(|n| !n.is_empty() && n != "unknown")
        .unwrap_or_else(|| "unknown".to_string());

    let armor = info.as_ref().and_then(|i| i.armor.as_ref()).map(|a| {
        json!({
            "turret": {"front": a.turret_front, "sides": a.turret_sides, "rear": a.turret_rear},
            "hull": {"front": a.hull_front, "sides": a.hull_sides, "rear": a.hull_rear},
        })
    });

    let armor_model_val = armor_model.as_ref().map(|m| {
        let mut v = serde_json::to_value(m).unwrap_or(json!(null));
        // f32 序列化尾差清洗：62.400001525878906 → 62.4。用 0.01mm 精度而不是
        // 0.1mm：6.35 这类板值必须保留（0.1mm 舍入会把它变成 6.3，HE/判定少 0.05mm）。
        // 只清洗 plates/track 厚度，hull_position 等坐标保持原精度。
        if let Some(obj) = v.as_object_mut() {
            for sec in ["hull", "turret", "gun"] {
                if let Some(plates) = obj
                    .get_mut(sec)
                    .and_then(|s| s.get_mut("plates"))
                    .and_then(|p| p.as_object_mut())
                {
                    for (_, n) in plates.iter_mut() {
                        if let Some(f) = n.as_f64() {
                            *n = json!(round_armor_mm(f));
                        }
                    }
                }
            }
            if let Some(ch) = obj.get_mut("chassis").and_then(|c| c.as_object_mut()) {
                for k in ["left_track", "right_track"] {
                    if let Some(n) = ch.get_mut(k) {
                        if let Some(f) = n.as_f64() {
                            *n = json!(round_armor_mm(f));
                        }
                    }
                }
            }
        }
        v
    });

    let configs = build_configs(tank_id);
    // 顶层 shells = 末档配置（顶级炮）弹表的**同一份 JSON 引用**——单一权威 = configs，
    // 不再独立重抄字段（2026-10-13：投影漏抄 penetration_far，跨车检视的距离衰减静默
    // 失效；双表漂移是结构性问题，直接引用后字段集天然同步）。供列表/详情与装甲查看器
    // 默认弹表消费；口径/转正角/跳弹角随弹透出的契约（2026-10-10）由同一对象保证。
    let shells = configs
        .last()
        .and_then(|c| c.get("shells"))
        .cloned()
        .unwrap_or_else(|| json!([]));
    // 车级口径 = 顶级炮**弹表自带**的弹径（权威源：判定规则按弹径算三倍/两倍口径）。
    // 不从炮名解析（`parse_gun_caliber` 对 189/735 辆与弹径不一致，失败时回退 120——
    // AT 7 顶级 20-pdr 弹径 83.4 被显示成 120）；无弹径即 null，不猜。
    let caliber = info
        .as_ref()
        .and_then(|i| i.shells.iter().map(|s| s.caliber).find(|c| *c > 0.0))
        .map(|c| c.round() as u32)
        .or_else(|| {
            configs
                .last()
                .and_then(|c| c.get("caliber"))
                .and_then(|v| v.as_u64())
                .map(|v| v as u32)
        });
    let hull_spaced = m_info
        .as_ref()
        .map(|m| m.hull_spaced.clone())
        .unwrap_or_default();
    // 模型原点（models.pb，DAVA→GLB correctZY: (x,z,y)）——装甲节点定位基准，
    // 对齐 BlitzKit SpacedArmorScene 的 hullOrigin/turretOrigin 分组装配。
    // 履带原点按顶级底盘取（C1 塌缩修复）；pb 省略 origin（全 0 消息）时归一化
    // (0,0,0)——与旧解析的发射语义一致，不因 schema 改动隐去 model_origins。
    let track_origin = m_info
        .as_ref()
        .and_then(|m| top_track_module(tank_id).and_then(|mid| m.tracks.get(&mid)))
        .map(|td| td.origin.unwrap_or([0.0, 0.0, 0.0]))
        .map(|tk| [tk[0], tk[2], tk[1]]);
    let model_origins = m_info
        .as_ref()
        .and_then(|m| m.turret_origin)
        .and_then(|tu| {
            track_origin.map(|tk| {
                json!({
                    "track": tk,
                    "turret": [tu[0], tu[2], tu[1]],
                })
            })
        });
    let initial_turret_rotation = m_info
        .as_ref()
        .and_then(|m| m.initial_turret_rotation.clone());
    // 炮管碰撞盒（game_data/{id}.json 的 collision.gun_bbox，564/723 车有数据）。
    // 坐标系与 GLB 内部一致（x=右 y=前 z=上），原点=炮管节点（枢轴）——
    // min[1]（后伸量）= 炮闩位置的文件标定。缺失时前端回退到枢轴本身。
    let gun_collision = game_data
        .as_ref()
        .and_then(|gd| gd.collision.as_ref())
        .and_then(|c| c.gun_bbox.clone())
        .map(|b| json!({ "min": b.min, "max": b.max }));
    // 各部件原生碰撞盒（坐标系 = 各部件节点枢轴系 x右/y前/z上；chassis/hull 位于模型原点）。
    // 供 DecodeShotSegment 解码盒使用。**四盒全部直读本机客户端 game_data（Parameters YAML）**：
    // hull/turret 在 extract 阶段已按 models.pb 的模块→节点映射选好顶级配置，不再从
    // models.pb 或 collision.glb 的网格 AABB 重算。部件盒不是网格 AABB，两者不可互换。
    let gd_collision = game_data.as_ref().and_then(|gd| gd.collision.as_ref());
    let hull_bbox = gd_collision.and_then(|c| c.hull_bbox.clone());
    let turret_bbox = gd_collision.and_then(|c| c.turret_bbox.clone());
    let bbox_json = |b: Option<crate::wargaming::dvpl::BoundingBox>| {
        b.map(|b| json!({ "min": b.min, "max": b.max }))
    };
    let collision_boxes = json!({
        "chassis": bbox_json(gd_collision.and_then(|c| c.chassis_bbox.clone())),
        "hull": bbox_json(hull_bbox),
        "turret": bbox_json(turret_bbox),
        "gun": bbox_json(gd_collision.and_then(|c| c.gun_bbox.clone())),
    });

    let mut value = json!({
        "tank_id": tank_id,
        "name": name,
        "tier": tier,
        "type": tank_type,
        "nation": nation,
        "model_url": format!("/glb/{}/collision.glb", tank_id),
        "visual_model_url": format!("/glb/{}/model.glb", tank_id),
        "armor": armor,
        "hull_spaced": hull_spaced,
        "model_origins": model_origins,
        "initial_turret_rotation": initial_turret_rotation,
        "gun_collision": gun_collision,
        "collision_boxes": collision_boxes,
        "armor_model": armor_model_val,
        "caliber": caliber,
        "shells": shells,
        "configs": configs.as_ref(),
        "hp": info.as_ref().and_then(|i| i.hp),
        "speed": info.as_ref().and_then(|i| i.speed_forward),
        // 顶层显式前后极速（形状对齐 /api/tank_detail）
        "speed_forward": info.as_ref().and_then(|i| i.speed_forward),
        "speed_reverse": info.as_ref().and_then(|i| i.speed_reverse),
        "gun_depression": info.as_ref().and_then(|i| i.gun_depression).map(|v| v as f64),
        "gun_elevation": info.as_ref().and_then(|i| i.gun_elevation).map(|v| v as f64),
        "turret_traverse_left": info.as_ref().and_then(|i| i.turret_traverse_left).map(|v| v as f64),
        "turret_traverse_right": info.as_ref().and_then(|i| i.turret_traverse_right).map(|v| v as f64),
    });
    // 顶级 HP 仅 XI 有值：条件插入，避免 738 辆基线 tank JSON 多出 `"hp_top": null`。
    if let Some(hp_top) = info.as_ref().and_then(|i| i.hp_top) {
        value["hp_top"] = json!(hp_top);
    }
    // Tier Equalizer（并驾齐驱）五系数：客户端 `tier_equializer.csv.dvpl` 的原生表，
    // 由 `data/equalizer.json` 侧车载入。只有 CSV 有该车的行才输出字段（缺省 = 不可用，
    // 消费方据此禁用开关，不能把 0/1 当默认值猜）。
    if let Some(equalizer) = info.as_ref().and_then(|i| i.equalizer) {
        value["equalizer"] = json!(equalizer);
    }
    // 逐车机制（客户端 `3d/Tanks/Parameters/*.yaml` 的 `mechanics:` 原清单）。
    // 机制是车级语义（不随炮塔/炮配置变化），只放顶层；无机制的车省略字段。
    if let Some(mechanics) = tank_mechanics(tank_id) {
        value["mechanics"] = json!(mechanics);
    }
    value
}

fn visual_model_parts(path: &std::path::Path) -> anyhow::Result<(Vec<u32>, Vec<u32>)> {
    let names = read_glb_scene_nodes(path)?;
    let numbers = |prefix| {
        let mut ids: Vec<u32> = names
            .iter()
            .filter_map(|name| name.strip_prefix(prefix)?.parse().ok())
            .collect();
        ids.sort_unstable();
        ids.dedup();
        ids
    };
    Ok((numbers("turret_"), numbers("gun_")))
}

fn research_turret_flags(dir: &std::path::Path) -> anyhow::Result<HashMap<u32, bool>> {
    use anyhow::Context;
    let mut flags = HashMap::new();
    for entry in std::fs::read_dir(dir).with_context(|| format!("cannot read {}", dir.display()))? {
        let path = entry?.path();
        if path.extension().and_then(|ext| ext.to_str()) != Some("json") || !path.is_file() { continue; }
        let payload: Value = serde_json::from_slice(&std::fs::read(&path)?)
            .with_context(|| format!("invalid research asset {}", path.display()))?;
        if let Some(tanks) = payload["tanks"].as_object() {
            for tank in tanks.values() {
                if let (Some(id), Some(flag)) = (tank["tankId"].as_u64(), tank["hasTurret"].as_bool()) {
                    anyhow::ensure!(flags.insert(id as u32, flag).is_none_or(|previous| previous == flag),
                        "conflicting hasTurret definitions for tank {id}");
                }
            }
        }
    }
    Ok(flags)
}

fn local_has_turret(tank_id: u32) -> Option<bool> {
    static FLAGS: std::sync::OnceLock<anyhow::Result<HashMap<u32, bool>>> = std::sync::OnceLock::new();
    FLAGS.get_or_init(|| research_turret_flags(&crate::data::data_path("research/modules")))
        .as_ref().ok()?.get(&tank_id).copied()
}

fn checked_model_indices(
    turrets: &[u32], guns: &[u32], turret: Option<u32>, gun: Option<u32>, has_turret: Option<bool>,
) -> anyhow::Result<(Option<usize>, usize)> {
    use anyhow::Context;
    let turret = turret.context("unresolved turret node in models.pb")?;
    let gun = gun.context("unresolved gun node in models.pb")?;
    let gun_index = guns.binary_search(&gun).ok()
        .with_context(|| format!("visual gun_{gun:02} missing; available {guns:?}"))?;
    let turret_index = match turrets.binary_search(&turret) {
        Ok(index) => Some(index),
        Err(_) if turrets.is_empty() && has_turret == Some(false) => None,
        Err(_) => anyhow::bail!("visual turret_{turret:02} missing; available {turrets:?}, hasTurret={has_turret:?}"),
    };
    Ok((turret_index, gun_index))
}

fn validate_tank_model_parts(id: u32, configs: &[Value]) -> anyhow::Result<()> {
    use anyhow::Context;
    let (turrets, guns) = visual_model_parts(&model_cache_path(id, "model.glb"))?;
    anyhow::ensure!(!configs.is_empty(), "no client configurations");
    let mut pairs = std::collections::HashSet::new();
    for config in configs {
        let locals = (config["turret_local"].as_u64(), config["gun_local"].as_u64());
        anyhow::ensure!(pairs.insert(locals), "duplicate configuration {locals:?}");
        checked_model_indices(&turrets, &guns, config["turret_node"].as_u64().map(|n| n as u32),
            config["gun_node"].as_u64().map(|n| n as u32), config["model_has_turret"].as_bool())
            .with_context(|| format!("configuration {locals:?}"))?;
    }
    Ok(())
}

fn known_model_node(node: u32) -> Option<u32> {
    (node > 0 && node != u32::MAX).then_some(node)
}

/// 仅读 GLB 20 字节头 + JSON chunk（校验 `glTF` 与 `JSON` magic，避免整文件读入数 MB 几何体）。
fn read_glb_scene_nodes(path: &std::path::Path) -> anyhow::Result<Vec<String>> {
    use anyhow::Context;
    use std::io::Read;
    let read = || -> anyhow::Result<Vec<String>> {
        const MAX_GLB_JSON_LEN: usize = 16 * 1024 * 1024;
        let mut file = std::fs::File::open(path)?;
        let mut header = [0u8; 20];
        file.read_exact(&mut header)?;
        anyhow::ensure!(&header[0..4] == b"glTF" && &header[16..20] == b"JSON", "invalid GLB header");
        let json_len = u32::from_le_bytes(header[12..16].try_into()?) as usize;
        anyhow::ensure!(json_len > 0 && json_len <= MAX_GLB_JSON_LEN, "invalid GLB JSON length {json_len}");
        let mut json_buf = vec![0u8; json_len];
        file.read_exact(&mut json_buf)?;
        let glb: Value = serde_json::from_slice(&json_buf)?;
        glb_scene_node_names(&glb).context("invalid default GLB scene")
    };
    read().with_context(|| format!("cannot read GLB model parts from {}", path.display()))
}

fn glb_scene_node_names(glb: &Value) -> Option<Vec<String>> {
    let nodes = glb.get("nodes")?.as_array()?;
    let scene_index = glb.get("scene").map_or(Some(0), Value::as_u64)? as usize;
    let roots = glb.get("scenes")?.get(scene_index)?.get("nodes")?.as_array()?;
    let mut stack: Vec<_> = roots.iter().rev().collect();
    let mut visited = std::collections::HashSet::new();
    let mut names = Vec::new();
    while let Some(index) = stack.pop() {
        let index = index.as_u64()? as usize;
        if !visited.insert(index) {
            continue;
        }
        let node = nodes.get(index)?;
        if let Some(name) = node.get("name").and_then(Value::as_str) {
            names.push(name.to_owned());
        }
        if let Some(children) = node.get("children") {
            stack.extend(children.as_array()?.iter().rev());
        }
    }
    Some(names)
}

/// build_configs 进程级缓存（tank_id → 配置表）。配置是 tanks.pb + models.pb + GLB
/// 的纯函数，进程内不变；一场回放的富化循环会逐玩家/逐发调用，必须缓存复用。
static CONFIGS_CACHE: std::sync::OnceLock<std::sync::Mutex<HashMap<u32, Arc<Vec<Value>>>>> =
    std::sync::OnceLock::new();

pub(crate) fn build_configs(tank_id: u32) -> Arc<Vec<Value>> {
    let cache = CONFIGS_CACHE.get_or_init(|| std::sync::Mutex::new(HashMap::new()));
    if let Ok(guard) = cache.lock() {
        if let Some(c) = guard.get(&tank_id) {
            return Arc::clone(c);
        }
    }
    let configs = Arc::new(build_configs_uncached(tank_id));
    // 仅在 model.glb 已就位时入缓存：未下载的车型保持逐次重建，下载完成后
    // 下一次调用自然构建完整配置（含 gun/turret 模型节点映射）
    let glb_ready = model_cache_path(tank_id, "model.glb").exists();
    if glb_ready {
        if let Ok(mut guard) = cache.lock() {
            guard.insert(tank_id, Arc::clone(&configs));
        }
    }
    configs
}

fn build_configs_uncached(tank_id: u32) -> Vec<Value> {
    let Some(tank) = crate::wargaming::blitzkit::tank_full(tank_id) else {
        return Vec::new();
    };

    let visual = visual_model_parts(&model_cache_path(tank_id, "model.glb"));
    let (model_turrets, model_guns) = visual.as_ref().map_or((&[][..], &[][..]), |(t, g)| (t.as_slice(), g.as_slice()));
    let has_turret = local_has_turret(tank_id);

    let tmod_info = crate::wargaming::blitzkit::model_info(tank_id);
    // 炮塔模型信息按 module_id 建索引，避免循环内对 tmod_info.turrets 反复线性查找
    let tmod_by_module: std::collections::HashMap<
        u32,
        &crate::wargaming::blitzkit::TurretModelInfo,
    > = tmod_info
        .as_ref()
        .map(|mi| mi.turrets.iter().map(|t| (t.module_id, t)).collect())
        .unwrap_or_default();

    // (model_node, gun_thickness, gun_mask, gun_spaced, gun_plates)
    type GunModelInfo = (u32, Option<f32>, Option<f32>, Vec<u32>, std::collections::BTreeMap<u32, f32>);
    let gun_model_info = |tmod: u32, gmod: u32| -> Option<GunModelInfo> {
        tmod_by_module
            .get(&tmod)
            .and_then(|t| t.guns.iter().find(|g| g.gun_module_id == gmod))
            .map(|g| (g.model_node, g.thickness, g.mask, g.gun_spaced.clone(), g.gun_plates.clone()))
    };

    let mut configs = Vec::new();
    let mut count = 0u32;
    for tur in &tank.turrets {
        let turret_def = tmod_by_module.get(&tur.module_id);
        let turret_name = tur.name.clone();
        let turret_weight = Some(tur.weight);
        let turret_traverse = Some(tur.traverse_speed);
        let view_range = Some(tur.view_range);
        let turret_node = turret_def.and_then(|t| known_model_node(t.model_node));
        let turret_index = turret_node.and_then(|n| model_turrets.binary_search(&n).ok());
        for gun in &tur.guns {
            let (gun_node, gun_thickness, gun_mask, gun_spaced, gun_plates) = gun_model_info(
                tur.module_id,
                gun.module_id,
            )
            .unwrap_or((u32::MAX, None, None, Vec::new(), std::collections::BTreeMap::new()));
            let gun_node = known_model_node(gun_node);
            let gun_index = gun_node.and_then(|n| model_guns.binary_search(&n).ok());
            let turret_spaced = turret_def
                .map(|t| t.turret_spaced.clone())
                .unwrap_or_default();
            // 逐炮塔装甲：与 turret_spaced 同一 models.pb 炮塔变体；装甲查看器按
            // config.turret_index 选当前炮塔，不能复用顶级炮塔的单份 armor_model。
            let turret_plates = turret_def
                .map(|t| t.turret_plates.clone())
                .unwrap_or_default();
            // 火炮原点（models.pb TurretModelDefinition.gun_origin，DAVA→GLB correctZY: (x,z,y)）
            let gun_origin = turret_def
                .and_then(|t| t.gun_origin)
                .map(|d| [d[0], d[2], d[1]]);
            let yaw_limits = turret_def.and_then(|t| t.yaw_limits.clone());
            let pitch_limits = turret_def
                .and_then(|t| t.guns.iter().find(|g| g.gun_module_id == gun.module_id))
                .and_then(|g| g.pitch_limits.clone());
            let name = if gun.name.is_empty() {
                format!("gun module {}", gun.module_id >> 8)
            } else {
                gun.name.clone()
            };
            // 口径权威 = 该炮**弹表自带**的弹径（客户端数据）；无弹径即 null。
            let caliber = gun.caliber_mm();
            let aim_time = Some(gun.aim_time);
            let dispersion = Some(gun.dispersion);
            let gr = &gun.reload;
            let reload_time = if gr.reload > 0.0 {
                Some(gr.reload)
            } else {
                None
            };
            let is_burst = gr.is_burst;
            let burst_size = gr.burst_size;
            let burst_interval = gr.burst_interval;
            let burst_reloads = gr.burst_reloads.clone();
            let is_drum = gr.is_drum;
            let shells: Vec<Value> = gun
                .shells
                .iter()
                .map(|s| {
                    json!({
                        "type": s.shell_type, "type_id": s.shell_type_id,
                        "penetration": s.penetration,
                        "penetration_far": s.penetration_far,
                        "damage": s.damage,
                        "module_damage": s.module_damage,
                        "explosion_radius": s.explosion_radius,
                        "velocity": s.velocity,
                        "range": s.range,
                        "caliber": s.caliber,
                        "normalization": s.normalization,
                        "ricochet": s.ricochet,
                    })
                })
                .collect();
            // 标准弹药单发伤害：优先 AP，其次任意非金币弹（金币变体 shell_type 含 premium 不计）；
            // DPM 与 Alpha 单发均基于此值
            let is_premium_shell = |t: &str| t.contains("premium");
            let standard_damage = gun
                .shells
                .iter()
                .find(|s| s.shell_type == "ap")
                .or_else(|| gun.shells.iter().find(|s| !is_premium_shell(&s.shell_type)))
                .map(|s| s.damage)
                .or_else(|| {
                    let m = gun
                        .shells
                        .iter()
                        .map(|s| s.damage)
                        .fold(f64::NEG_INFINITY, f64::max);
                    if m.is_finite() {
                        Some(m)
                    } else {
                        None
                    }
                })
                .unwrap_or(0.0);
            let dpm = if is_burst {
                None
            } else {
                reload_time
                    .filter(|r| *r > 0.0)
                    .map(|r| (standard_damage * 60.0 / r).round())
            };

            let mut config = json!({
                "id": count,
                "label": name,
                "caliber": caliber,
                "shells": shells,
                "turret_index": turret_index,
                "gun_index": gun_index,
                // 模块局部 id（module_id>>8）——与 updateArena ARENA_INFO comp blob 对号，
                // 实际搭载配置解析（resolve_config_index）用
                "turret_local": (tur.module_id >> 8) as u16,
                "gun_local": (gun.module_id >> 8) as u16,
                "shell_global_ids": gun.shells.iter()
                    .filter(|s| s.id > 0)
                    .filter_map(|s| crate::replay::loadout::blitzkit_shell_global_id(&tank.nation, (s.id >> 8) as u64))
                    .collect::<Vec<u32>>(),
                "gun_thickness": gun_thickness,
                "gun_mask": gun_mask,
                "gun_spaced": gun_spaced,
                "gun_plates": gun_plates,
                "turret_spaced": turret_spaced,
                "turret_plates": turret_plates,
                // 火炮原点（correctZY 后的 GLB 坐标，装甲定位用，对齐 BlitzKit SpacedArmorScene）
                "gun_origin": gun_origin,
                "yaw_limits": yaw_limits,
                "pitch_limits": pitch_limits,
                "turret_name": turret_name,
                "reload_time": reload_time,
                "aim_time": aim_time,
                "dispersion": dispersion,
                "dpm": dpm,
                "standard_damage": standard_damage,
                "is_burst": is_burst,
                "is_drum": is_drum,
                "burst_size": burst_size,
                "burst_interval": burst_interval,
                "burst_reloads": burst_reloads,
                // 连发组（PomPom 类）：整夹 = burst_size 发，一次扳机组内连发
                // burst_group_count 发（组内 burst_group_interval 秒），组间 intra-clip。
                "burst_group_count": gr.burst_group_count,
                "burst_group_interval": gr.burst_group_interval,
                "turret_weight": turret_weight,
                "turret_traverse_speed": turret_traverse,
                "view_range": view_range,
                // 血量细分：总 HP = 车体 hp + 炮塔 health（对齐 TankResolver 口径）
                "hull_hp": tank.hp,
                "turret_health": tur.health,
                "model_gun_count": model_guns.len(),
                "model_turret_count": model_turrets.len(),
                "engines": tank.engines.clone(),
                "tracks": tank.tracks.clone(),
                "weight": tank.weight,
            });
            // models.pb 的节点号由视觉网格和碰撞网格共用。0 表示未解析到节点。
            config["turret_node"] = json!(turret_node);
            config["gun_node"] = json!(gun_node);
            config["model_has_turret"] = json!(has_turret);
            if let Err(error) = checked_model_indices(model_turrets, model_guns, turret_node, gun_node, has_turret) {
                let reason = visual.as_ref().err().map_or_else(|| error.to_string(), |e| format!("{e:#}"));
                config["model_mapping_error"] = json!(format!("tank {tank_id} turret_local={} gun_local={}: {reason}", tur.module_id >> 8, gun.module_id >> 8));
            }
            configs.push(config);
            count += 1;
        }
    }
    configs
}

/// 发射弹种解析（配置内下标 + 完整弹数据）：shell_id → (配置下标, 配置内弹下标, 弹数据)。
/// 实际搭载配置必须确定。只有单配置车型可在缺少回放模块标识时直接选中该唯一配置。
pub fn resolve_shell_by_global_id(
    tank_id: u32,
    shell_id: u32,
    cfg_hint: Option<usize>,
) -> Option<(usize, usize, Value)> {
    if shell_id == 0 {
        return None;
    }
    let configs = build_configs(tank_id);
    let pos_in = |c: &Value| -> Option<(usize, Value)> {
        let gids = c.get("shell_global_ids")?.as_array()?;
        let shells = c.get("shells")?.as_array()?;
        let si = gids
            .iter()
            .position(|g| g.as_u64() == Some(shell_id as u64))?;
        Some((si, shells.get(si)?.clone()))
    };
    let ci = match cfg_hint {
        Some(ci) => ci,
        None if configs.len() == 1 => 0,
        None => return None,
    };
    let (si, shell) = pos_in(configs.get(ci)?)?;
    Some((ci, si, shell))
}

/// 实际搭载配置解析（comp blob 精确对号，射击复现与实时回放共享）：
/// 证据 = comp blob 局部 id（updateArena ARENA_INFO subtype=1，确定性：炮塔/主炮
/// module_id>>8 直接对号），冲突或缺失均保留未解析。
/// 旧排序索引可为空，真实配置仍由局部模块 ID 对号。
/// 旧的"发射弹种 ⊆ 弹表 / 初始血量 ±2 容差"两级启发式证据已于 2026-10 退役：
/// P1 探针实证 ARENA_INFO 单条 update 携带全场玩家 comp blob（9/9 场，逐 blob 提取
/// 后 turret_local/gun_local 覆盖 N/N），推断级证据不再有存在必要（fail-closed，禁猜）。
/// 返回 = (build_configs 数组下标, turret_index, gun_index)。
pub fn resolve_config_index(tank_id: u32, comp: Option<(u16, u16)>) -> Option<(usize, Option<u32>, Option<u32>)> {
    let (cl, gl) = comp?;
    let configs = build_configs(tank_id);
    let exact: Vec<usize> = (0..configs.len())
        .filter(|&i| {
            configs[i]["turret_local"].as_u64() == Some(cl as u64)
                && configs[i]["gun_local"].as_u64() == Some(gl as u64)
        })
        .collect();
    let [i] = exact.as_slice() else { return None };
    let i = *i;
    Some((
        i,
        configs[i]["turret_index"].as_u64().map(|n| n as u32),
        configs[i]["gun_index"].as_u64().map(|n| n as u32),
    ))
}

#[cfg(test)]
mod synth_tests {
    use super::*;

    #[test]
    fn armor_thickness_serialization_keeps_hundredth_mm() {
        // 0.01mm 清洗保留 6.35（0.1mm 会因 f32 尾差变成 6.3），同时去掉序列化尾差。
        assert_eq!(round_armor_mm(6.3499999), 6.35);
        assert_eq!(round_armor_mm(62.400001525878906), 62.4);
        assert_eq!(round_armor_mm(22.799999237060547), 22.8);
    }

    #[test]
    fn walks_all_default_scene_roots_and_skips_inactive_scene() {
        let glb = json!({
            "scene": 1,
            "scenes": [{"nodes": [4]}, {"nodes": [0, 2, 3]}],
            "nodes": [
                {"name": "chassis_wheel_R_01", "children": [1]},
                {"name": "0000"},
                {"name": "turret_02"},
                {"children": [5]},
                {"name": "gun_01"},
                {"name": "gun_11"},
            ],
        });
        assert_eq!(
            glb_scene_node_names(&glb).unwrap(),
            ["chassis_wheel_R_01", "0000", "turret_02", "gun_11"]
        );
    }

    #[test]
    fn vk_3001_h_exports_the_client_part_numbers() {
        let configs = build_configs(2577);
        let config = configs
            .iter()
            .find(|c| c["turret_local"] == 17 && c["gun_local"] == 1007)
            .expect("VK 30.01 H client configuration");
        assert_eq!(config["turret_node"], 2);
        assert_eq!(config["gun_node"], 11);
    }

    #[test]
    fn model_indices_require_exact_nodes_or_a_declared_fixed_compartment() {
        assert_eq!(
            checked_model_indices(&[1, 2], &[1, 3, 11], Some(2), Some(11), Some(true)).unwrap(),
            (Some(1), 2)
        );
        assert_eq!(
            checked_model_indices(&[], &[11], Some(1), Some(11), Some(false)).unwrap(),
            (None, 0)
        );
        assert!(checked_model_indices(&[], &[11], Some(1), Some(11), None).is_err());
        let error = checked_model_indices(&[1], &[2], Some(1), Some(1), Some(true))
            .unwrap_err();
        assert!(error.to_string().contains("visual gun_01 missing"));
    }

    /// IS-7 合成锚点：逐板厚度/履带来自 models.pb（BlitzKit 唯一来源），
    /// primaryArmor 来自 game_data 拷贝；键格式（数值字符串）与前端 plateId 查找兼容。
    #[test]
    fn synth_armor_model_migrates_to_blitzkit() {
        let am = synth_armor_model(7169).expect("IS-7 synth");
        // 车体逐板厚度：models.pb（0 值板省略）
        assert_eq!(am.hull.plates.get("1"), Some(&150.0));
        assert_eq!(am.hull.plates.get("5"), Some(&270.0));
        assert!(!am.hull.plates.contains_key("8"), "0 值板省略");
        assert_eq!(
            am.hull
                .spaced
                .iter()
                .map(String::as_str)
                .collect::<Vec<_>>(),
            vec!["9"]
        );
        // primary：game_data 同节段拷贝
        assert_eq!(am.hull.primary.front, "armor_1");
        // 炮塔/主炮（顶级配置）
        let t = am.turret.as_ref().expect("turret");
        assert_eq!(t.plates.get("2"), Some(&210.0));
        assert_eq!(t.primary.front, "armor_1");
        let g = am.gun.as_ref().expect("gun");
        assert_eq!(g.plates.get("1"), Some(&350.0));
        // 履带厚度：models.pb track
        let ch = am.chassis.as_ref().expect("chassis");
        assert_eq!(ch.left_track, 20.0);
        assert_eq!(ch.right_track, 20.0);
    }

    /// 顶层弹表（装甲查看器"切换射手"路径的默认弹表）必须与末档配置（顶级炮）
    /// 同值携带口径/转正角/跳弹角：查看器两条路径——初始同车检视走 `configs[]`、
    /// 切换射击方走顶层 `shells`——任一缺项都会让同一像素的击穿判定翻转
    /// （2026-10-10 回归锚点：Strv K 转正 5° 缺失即 0° 兜底）。
    #[test]
    fn top_level_shells_carry_decision_inputs_matching_top_gun_config() {
        for tank_id in [12161u32, 7169, 769] {
            let v = tank_data_value(tank_id);
            let top = v["shells"].as_array().expect("顶层 shells");
            let last = v["configs"]
                .as_array()
                .and_then(|c| c.last())
                .and_then(|c| c["shells"].as_array())
                .expect("末档配置 shells");
            assert_eq!(top.len(), last.len(), "tank {tank_id} 顶层/末档弹数不一致");
            for (t, c) in top.iter().zip(last.iter()) {
                // 单一权威（2026-10-13）：顶层 = 末档配置弹表的同一份 JSON，全字段逐项等值；
                // penetration_far 曾因手工重抄漏项（跨车检视距离衰减静默失效）
                for key in [
                    "type", "type_id", "penetration", "penetration_far", "damage",
                    "module_damage", "explosion_radius", "velocity", "range",
                    "caliber", "normalization", "ricochet",
                ] {
                    assert_eq!(t[key], c[key], "tank {tank_id} {key} 顶层与末档配置不一致");
                }
            }
            // 车级 caliber 与顶层弹表同源（跨车 shooter 路径的判定 fallback；此前取初始炮口径）
            if let Some(sc) = top.first().and_then(|s| s["caliber"].as_f64()) {
                assert_eq!(
                    v["caliber"].as_u64(),
                    Some(sc.round() as u64),
                    "tank {tank_id} 车级 caliber 与顶层弹表不同源"
                );
            }
        }
        // 锚点：Strv K 顶级炮 AP = 105mm / 转正 5° / 跳弹 70°
        let strvk = tank_data_value(12161);
        let ap = strvk["shells"]
            .as_array()
            .unwrap()
            .iter()
            .find(|s| s["type"] == "ap")
            .expect("Strv K AP");
        assert_eq!(ap["caliber"], 105.0);
        assert_eq!(ap["normalization"], 5.0);
        assert_eq!(ap["ricochet"], 70.0);
    }

    /// 10625 两套炮塔的逐板装甲必须按 config.turret_node 分开：
    /// stock turret_01 = 130 mm 主装甲（plate 11 非 spaced）；top turret_02 = 30 mm
    /// 间隙甲（spaced=[11]）。顶层 armor_model 是顶级炮塔摘要（30），不能拿来判 stock。
    #[test]
    fn per_config_turret_plates_follow_turret_variant() {
        let v = tank_data_value(10625);
        let configs = v["configs"].as_array().expect("configs");
        let stock = configs
            .iter()
            .find(|c| c["turret_node"] == 1)
            .expect("stock config");
        let top = configs
            .iter()
            .find(|c| c["turret_node"] == 2)
            .expect("top config");
        assert_eq!(stock["turret_plates"]["11"], 130.0);
        assert_eq!(stock["turret_spaced"], serde_json::json!([]));
        assert_eq!(top["turret_plates"]["11"], 30.0);
        assert_eq!(top["turret_spaced"], serde_json::json!([11]));
        // 逐主炮 plates 也必须逐 config 在场（装甲查看器 gun 段同样不回退顶级摘要）
        assert!(configs.iter().all(|c| c.get("gun_plates").is_some()));
        // 顶层 armor_model 仍是顶级炮塔摘要（兼容旧消费方）
        assert_eq!(v["armor_model"]["turret"]["plates"]["11"], 30.0);
    }

    /// 逐配置口径必须等于该炮**弹表自带**的弹径（客户端权威）。炮名解析曾在失败/歧义时
    /// 回退 120：AT 7 顶级 20-pdr 弹径 83.4 因此被显示成 120（2026-10-27 11.21 对照发现）。
    #[test]
    fn config_caliber_comes_from_shells_not_gun_name() {
        let v = tank_data_value(10065);
        let configs = v["configs"].as_array().expect("AT 7 configs");
        assert!(!configs.is_empty());
        for c in configs {
            let from_shell = c["shells"].as_array().and_then(|shells| {
                shells
                    .iter()
                    .find_map(|s| s["caliber"].as_f64().filter(|x| *x > 0.0))
            });
            let expected = from_shell.map(|c| c.round() as u64).unwrap_or_default();
            assert_eq!(
                c["caliber"].as_u64().unwrap_or_default(),
                expected,
                "config {} 口径与弹表弹径不一致",
                c["label"]
            );
        }
        // 顶级 20-pdr：83.4 → 83（此前炮名解析失败 → 120）
        let top = configs.last().expect("top config");
        assert_eq!(top["caliber"], 83);
        assert_eq!(v["caliber"], 83);
    }

    /// 逐车机制清单（客户端 `3d/Tanks/Parameters/*.yaml` 的 `mechanics:`）：
    /// - TrayShell 的结构化 sectors 必须与官方文案参数同源（KV-4 KTTS 锚点）；
    /// - 多机制车的顺序 = 客户端清单顺序（LTCamo → ImprovedDetection → AlteredSpotDuration）；
    /// - 无机制车不出现字段（避免 738 辆基线全部多出空数组）；
    /// - 机制是车级语义，只挂顶层，不复制进 config。
    #[test]
    fn tank_mechanics_follow_client_parameters() {
        let kv4 = tank_data_value(28417);
        let mechanics = kv4["mechanics"].as_array().expect("KV-4 KTTS mechanics");
        assert_eq!(mechanics.len(), 1);
        assert_eq!(mechanics[0]["name"], "TrayShell");
        assert_eq!(mechanics[0]["kinds"], serde_json::json!(["ARMOR_PIERCING_CR"]));
        assert_eq!(
            mechanics[0]["sectors"],
            serde_json::json!([
                {"distance": 50.0, "factor": 1.4},
                {"distance": 120.0, "factor": 1.2},
                {"distance": 200.0, "factor": 1.0},
                {"distance": 720.0, "factor": 0.8},
            ])
        );
        assert_eq!(mechanics[0]["localizationValues"]["ParamName1"], "50");
        assert_eq!(mechanics[0]["localizationValues"]["ParamName10"], "80");
        // 文案表不进 tank_data（随包走独立的 data/tankMechanics.json）
        assert!(mechanics[0].get("title").is_none());
        assert!(kv4["configs"]
            .as_array()
            .unwrap()
            .iter()
            .all(|c| c.get("mechanics").is_none()));

        let multi = tank_data_value(28689);
        let names: Vec<&str> = multi["mechanics"]
            .as_array()
            .expect("Rhm Pzw mechanics")
            .iter()
            .filter_map(|m| m["name"].as_str())
            .collect();
        assert_eq!(names, vec!["LTCamo", "ImprovedDetection", "AlteredSpotDuration"]);

        // 无机制车：字段省略（不是空数组）
        assert!(tank_data_value(1).get("mechanics").is_none());
    }
}
