use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;

// =====================================================================
//  坦克数据解析器：从本地数据文件（BlitzKit pb 解析结果 + 游戏提取数据）
//  构建 ID → 完整信息映射，无需联网、无需 WG API。
// =====================================================================

/// 一辆坦克的完整信息。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TankInfo {
    pub name: String,
    pub tier: u8,
    #[serde(rename = "type")]
    pub tank_type: String,
    pub nation: String,
    pub is_premium: bool,
    /// 收藏车（tanks.pb field13 == 2）。与 `is_premium`（== 1）互斥——同一枚举字段的两档。
    #[serde(default)]
    pub is_collector: bool,
    #[serde(default)]
    pub armor: Option<ArmorData>,
    #[serde(default)]
    pub shells: Vec<ShellData>,
    #[serde(default)]
    pub hp: Option<u32>,
    /// 顶级配置总 HP（仅 XI：`hp` + 升级树 `ATTRIBUTE_NAME_MAX_HEALTH` 节点）。
    /// 缺省时省略字段，旧 cache/普通车保持原 JSON 形状。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub hp_top: Option<u32>,
    #[serde(default)]
    pub speed_forward: Option<u32>,
    #[serde(default)]
    pub speed_reverse: Option<u32>,
    /// 车体旋转速度（deg/s）
    #[serde(default)]
    pub hull_traverse: Option<f32>,
    /// 视野（m）
    #[serde(default)]
    pub view_range: Option<f32>,
    /// 炮塔旋转速度（deg/s）
    #[serde(default)]
    pub turret_traverse_speed: Option<f32>,
    #[serde(default)]
    pub gun_depression: Option<f32>,
    #[serde(default)]
    pub gun_elevation: Option<f32>,
    #[serde(default)]
    pub turret_traverse_left: Option<f32>,
    #[serde(default)]
    pub turret_traverse_right: Option<f32>,
    /// Tier Equalizer（并驾齐驱）模式的客户端原生五系数
    /// （`data/equalizer.json`，源 = 客户端 `tier_equializer.csv.dvpl`）。
    /// 缺省 = CSV 无该车行：十级车仍参与模式、系数按 1（无加成）；其他等级由消费方
    /// fail-closed（不推断系数）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub equalizer: Option<EqualizerCoefficients>,
}

/// 客户端 `tier_equializer.csv` 的逐车五系数（键顺序与表头一致）。
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq)]
pub struct EqualizerCoefficients {
    pub health: f64,
    pub penetration: f64,
    pub module_health: f64,
    pub damage: f64,
    pub armor: f64,
}

/// 装甲摘要（前/侧/后，单位 mm），用于信息面板显示。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ArmorData {
    pub turret_front: u32,
    pub turret_sides: u32,
    pub turret_rear: u32,
    pub hull_front: u32,
    pub hull_sides: u32,
    pub hull_rear: u32,
}

/// 一种弹（弹药）的数据：类型、穿深、血量伤害、模块伤害，以及等效厚度判定所需的
/// 弹径 / 转正角 / 跳弹角。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ShellData {
    pub shell_type: String,
    /// tanks.pb field9 的弹种枚举（权威，0=AP/1=APCR/2=HEAT/3=HE）；透出给消费方，
    /// 使其可走权威路径而不必依赖 `shell_type` 的 icon 词表。
    #[serde(default)]
    pub shell_type_id: Option<u32>,
    pub penetration: u32,
    /// HP（血量）伤害——穿透主装甲盒时对敌人血量造成的伤害
    pub damage: u32,
    /// 模块伤害——仅命中履带/炮管等外部模块时的伤害
    pub module_damage: u32,
    /// HE 爆炸半径（m）；缓存缺失该字段时为 0。
    #[serde(default)]
    pub explosion_radius: f64,
    /// 弹径（mm）——三倍口径 overmatch 与两倍口径转正放大两项判定的输入；
    /// 逐弹自带（同车不同炮口径不同，不能拿车级口径代替）。
    #[serde(default)]
    pub caliber: f64,
    /// 转正角（度）——穿深判定的等效厚度修正（`effective = t / cos(angle - norm)`）。
    /// 缺失（旧缓存）时为 0 = 转正不生效，属降级值而非真值。
    #[serde(default)]
    pub normalization: f64,
    /// 跳弹临界角（度）；HEAT 数据为 85°、HE 为 0（爆炸弹判定侧另有 90° 覆盖）。
    #[serde(default)]
    pub ricochet: f64,
    /// 点满强化树后的穿深（仅 XI：基础穿深 + 强化树 `ShellPiercingPowerUpgrade`
    /// 近距加成，来自 `data/upgrade_top_shells.json` 旁路表）。卡片口径 = 无配件 +
    /// 强化树点满，与 `hp_top` 同语义；非 XI / 无加成车省略字段。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub penetration_top: Option<u32>,
    /// 点满强化树后的血量伤害（仅 XI：基础伤害 + `ShellDamageUpgrade` 加成）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub damage_top: Option<u32>,
}

#[derive(Debug, Clone)]
pub struct TankResolver {
    cache: HashMap<u32, TankInfo>,
}

/// 核心库的坦克名最小接口：核心库不绑定 IO，本实现读 tank_cache.json。
impl wotb_replay_core::replay::TankNames for TankResolver {
    fn resolve(&self, tank_id: u32) -> Option<String> {
        TankResolver::resolve(self, tank_id)
    }
}

impl TankResolver {
    pub fn new() -> Self {
        Self {
            cache: HashMap::new(),
        }
    }

    pub fn resolve(&self, tank_id: u32) -> Option<String> {
        self.cache.get(&tank_id).map(|info| info.name.clone())
    }

    pub fn resolve_info(&self, tank_id: u32) -> Option<&TankInfo> {
        self.cache.get(&tank_id)
    }

    /// 昵称 → 炮管俯仰限制锚定表：prop2 frac 解码用（combat::decode_prop2_gun_pitch，
    /// 扇区化——俯仰范围随炮塔朝向 front/back 分段）。
    /// 数据源（优先级）：models.pb 按**实际搭载**（`comps` = ARENA_INFO comp blob 的
    /// 炮塔/主炮局部 id，`module_id>>8` 对号；多炮车非顶级主炮俯仰范围不同）>
    /// models.pb 顶级配置（最后炮塔×最后炮，comp 缺失或对号失败时回退）。
    /// **本表是基础极限**：实体实际携带的俯仰配件（122 改进型垂直稳定器，+4°仰/+3°俯）
    /// 由 replay-core 按同 eid 的 Type5 `0B` 配件串在解码时叠加
    /// （`combat::effective_pitch_limits`），调用方不得在此预加，否则双重计算。
    /// models.pb 无数据的玩家不入选（其俯仰走提取链回退路径并打质量标记）。注意匿名玩家
    /// 共用显示名 "Anonyme"，同场多个匿名玩家会互相覆盖（按昵称连接的固有歧义）。
    pub fn pitch_limits_from_battle_results(
        &self,
        br: &wotbreplay_parser::models::battle_results::BattleResults,
        comps: &HashMap<String, crate::replay::playback::CompDescriptor>,
    ) -> HashMap<String, crate::replay::combat::GunPitchRange> {
        let mut m: HashMap<String, crate::replay::combat::GunPitchRange> = HashMap::new();
        for p in &br.players {
            let tank_id = br
                .player_results
                .iter()
                .find(|pr| pr.info.account_id == p.account_id)
                .map(|pr| pr.info.tank_id);
            let Some(tid) = tank_id else { continue };
            // 实际搭载（comp blob，确定性）：**account_id 主键**（条目 field7，P3 探针
            // 定案——匿名/重名昵称免疫），退回昵称键；tank 低 16 位对号后取该炮塔/主炮局部 id
            let comp = comps
                .values()
                .find(|c| c.account_id != 0 && c.account_id == p.account_id as u64)
                .or_else(|| comps.get(p.info.nickname.as_str()))
                .filter(|c| (c.tank_id & 0xFFFF) == (tid & 0xFFFF))
                .map(|c| (c.turret_local, c.gun_local));
            if let Some(r) = Self::models_pitch_limits(tid, comp) {
                m.insert(p.info.nickname.clone(), r);
            }
        }
        m
    }

    /// 单车俯仰锚定（含扇区）：实际搭载（comp blob 局部 id 对号）优先，顶级配置回退；
    /// models.pb 无该车或两条路都取不到 pitch → None。
    fn models_pitch_limits(
        tank_id: u32,
        comp: Option<(u16, u16)>,
    ) -> Option<crate::replay::combat::GunPitchRange> {
        let mi = crate::wargaming::blitzkit::model_info(tank_id)?;
        let pitch_of = |turret_local: u32, gun_local: u32| {
            mi.turrets
                .iter()
                .find(|t| (t.module_id >> 8) == turret_local)
                .and_then(|t| {
                    t.guns
                        .iter()
                        .find(|gm| (gm.gun_module_id >> 8) == gun_local)
                })
                .and_then(|gm| gm.pitch_limits.clone())
        };
        let pl = comp
            .and_then(|(tl, gl)| pitch_of(tl as u32, gl as u32))
            .or_else(|| {
                let top_gun_module = crate::wargaming::blitzkit::tank_full(tank_id)
                    .and_then(|tank| tank.top_gun())
                    .map(|g| g.module_id)?;
                mi.turrets
                    .iter()
                    .flat_map(|t| t.guns.iter())
                    .find(|gm| gm.gun_module_id == top_gun_module)
                    .and_then(|gm| gm.pitch_limits.clone())
            })?;
        Some(crate::replay::combat::GunPitchRange {
            dep: pl.max,
            ele: -pl.min,
            front: pl.front.map(|f| crate::replay::combat::SectorLimits {
                min: f.min,
                max: f.max,
                range: f.range,
            }),
            back: pl.back.map(|b| crate::replay::combat::SectorLimits {
                min: b.min,
                max: b.max,
                range: b.range,
            }),
            transition: pl.transition,
        })
    }

    pub fn add(&mut self, tank_id: u32, info: TankInfo) {
        self.cache.insert(tank_id, info);
    }

    /// 已缓存的全部坦克 ID（升序）。
    pub fn ids(&self) -> Vec<u32> {
        let mut ids: Vec<u32> = self.cache.keys().copied().collect();
        ids.sort_unstable();
        ids
    }

    pub fn len(&self) -> usize {
        self.cache.len()
    }

    pub fn is_empty(&self) -> bool {
        self.cache.is_empty()
    }

    /// 从 JSON 文件加载坦克缓存（`tank_cache.json`）。
    pub fn load_from_json_file(path: &Path) -> Result<Self> {
        let content = std::fs::read_to_string(path)
            .with_context(|| format!("Failed to read tank cache: {}", path.display()))?;
        let cache: HashMap<u32, TankInfo> = serde_json::from_str(&content)?;
        Ok(Self { cache })
    }

    /// 把坦克缓存写为 JSON 文件（`fetch-tanks` 命令用）。
    ///
    /// 按 tank_id 排序输出：cache 是 HashMap，迭代序随进程随机——不排序时同一份
    /// 数据每次重建都会整文件重排（diff 无法评审，资产包每次全量重传）。
    pub fn save_to_json_file(&self, path: &Path) -> Result<()> {
        let sorted: std::collections::BTreeMap<u32, &TankInfo> =
            self.cache.iter().map(|(id, info)| (*id, info)).collect();
        let content = serde_json::to_string_pretty(&sorted)?;
        std::fs::write(path, content)?;
        Ok(())
    }

/// 从本地 pb 数据文件构建完整解析器（无需 WG API）。
    /// 数据源：tanks.pb（本地客户端编码或 BlitzKit 兜底，运行时解析）、models.pb（俯仰角/装甲回退）、
    /// game_data/{id}.json（装甲模型）、equalizer.json（客户端 Tier Equalizer 五系数）；
    /// 装甲摘要缺失/损坏时回退 models.pb。
    pub fn from_blitzkit() -> Result<Self> {
        Self::from_blitzkit_with_game_data(&crate::data::data_path("game_data"))
    }

    /// 同 [`Self::from_blitzkit`]，允许指定自定义 `game_data` 目录（供 `update-data --game-data` 透传）。
    pub fn from_blitzkit_with_game_data(game_data_dir: &Path) -> Result<Self> {
        let mut resolver = Self::new();

        let tanks = crate::wargaming::blitzkit::load_tanks();
        let top_hp = load_top_hp_map();
        let top_shell_bonuses = load_top_shell_bonuses()?;
        // 客户端原生 Equalizer 五系数（`tier_equializer.csv.dvpl` 的导出侧车）。
        // 旧数据集没有该文件 → 空表；文件存在但损坏 → fail-closed（不静默丢系数）。
        let equalizers = load_equalizer_coefficients()?;

        for (id, tank) in tanks.iter() {
            let name = tank.name.clone();
            let nation = tank.nation.clone();
            let tank_type = tank.tank_type.clone();
            let tier = tank.tier as u8;
            // 血量 = 车体 health（TankDefinition.health）+ 顶级炮塔 health（TurretDefinition.health）
            let hp = Some(tank.total_base_hp());
            let is_premium = tank.is_premium;
            let is_collector = tank.is_collector;
            let speed_forward = if tank.speed_forward > 0.0 {
                Some(tank.speed_forward as u32)
            } else {
                None
            };
            let speed_reverse = if tank.speed_reverse > 0.0 {
                Some(tank.speed_reverse as u32)
            } else {
                None
            };
            // 车体转向速度（deg/s）：取**顶级履带**的 traverse_speed（与下方 top_turret 同口径）。
            let hull_traverse = tank.top_track().map(|t| t.traverse_speed as f32);

            // 弹种：取**顶级炮塔的顶级主炮**的 shells——与详情页 `configs[]` 和 models.pb 同档。
            let mut shells = Vec::new();
            if let Some(gun) = tank.top_gun() {
                for s in &gun.shells {
                    shells.push(ShellData {
                        shell_type: s.shell_type.clone(),
                        shell_type_id: s.shell_type_id,
                        penetration: s.penetration.round() as u32,
                        damage: s.damage.round() as u32,
                        module_damage: s.module_damage.round() as u32,
                        explosion_radius: s.explosion_radius,
                        caliber: s.caliber,
                        normalization: s.normalization,
                        ricochet: s.ricochet,
                        penetration_top: None,
                        damage_top: None,
                    });
                }
            }
            // 点满强化树的逐弹 `*_top`（仅 XI）：加成直接叠加在本解析器的 pb 基础值上，
            // 与 WotbTools projectTankUpgrades(mode='top') 同口径；槽位数超过弹数 =
            // 槽位对齐失败，fail-closed（语义漂移不得静默落半份数据）。
            if let Some(bonuses) = top_shell_bonuses.get(id) {
                apply_top_shell_bonuses(*id, &mut shells, bonuses)?;
            }

            // 视野 / 炮塔旋转速度：同样取**顶级炮塔**。
            let top_turret = tank.top_turret();
            let view_range = top_turret.map(|t| t.view_range as f32);
            let turret_traverse_speed = top_turret.map(|t| t.traverse_speed as f32);

            // 俯仰角：models.pb 顶级配置全局极值
            let (gun_depression, gun_elevation) = Self::models_pitch_limits(*id, None)
                .map(|r| (Some(r.dep), Some(r.ele)))
                .unwrap_or((None, None));

            let armor = extract_armor_summary(*id, game_data_dir);

            resolver.add(
                *id,
                TankInfo {
                    name,
                    tier,
                    tank_type,
                    nation,
                    is_premium,
                    is_collector,
                    armor,
                    shells,
                    hp,
                    hp_top: top_hp.get(id).copied(),
                    speed_forward,
                    speed_reverse,
                    hull_traverse,
                    view_range,
                    turret_traverse_speed,
                    gun_depression,
                    gun_elevation,
                    turret_traverse_left: None,
                    turret_traverse_right: None,
                    equalizer: equalizers.get(id).copied(),
                },
            );
        }

        Ok(resolver)
    }
}

impl Default for TankResolver {
    fn default() -> Self {
        Self::new()
    }
}

/// XI 顶级 HP 旁路表（`data/upgrade_top_hp.json`，由 export_research_loadout.py 从
/// 客户端 `<upgradeProgression>` 生成）。文件可选：普通车/旧数据集没有它时返回空表，
/// `TankInfo.hp_top` 保持 None，不影响 `hp` 的既有口径。
fn load_top_hp_map() -> HashMap<u32, u32> {
    let path = crate::data::data_path("upgrade_top_hp.json");
    let Ok(content) = std::fs::read_to_string(&path) else {
        return HashMap::new();
    };
    let Ok(doc) = serde_json::from_str::<serde_json::Value>(&content) else {
        eprintln!(
            "warning: {} is not valid JSON; hp_top disabled",
            path.display()
        );
        return HashMap::new();
    };
    doc.get("tanks")
        .and_then(|v| v.as_object())
        .map(|m| {
            m.iter()
                .filter_map(|(k, v)| {
                    let id = k.parse::<u32>().ok()?;
                    let hp = v.as_u64()?;
                    Some((id, hp as u32))
                })
                .collect()
        })
        .unwrap_or_default()
}

/// 逐弹槽点满强化树加成（`data/upgrade_top_shells.json`，由 export_research_loadout.py
/// 从客户端 `<upgradeProgression>` 生成，选择语义与 top HP 一致）。
#[derive(Debug, Clone, Copy, Deserialize)]
pub struct ShellTopBonus {
    /// 近距穿深加成（`ShellPiercingPowerUpgrade`，distance != '500'）。
    #[serde(default)]
    pub pen: f64,
    /// 血量伤害加成（`ShellDamageUpgrade`）。
    #[serde(default)]
    pub damage: f64,
}

/// 把逐槽加成叠加到 `shells`（槽位序 = 顶级炮 `shells` 序），写入 `*_top`。
///
/// 只对旁路表**实际列出的槽位**赋值（未列出的弹保持 `None` = 无该机制，消费方回落
/// 基础值）；槽位数超过弹数直接报错——那说明 pb 弹序与导出时的炮定义对齐失败。
fn apply_top_shell_bonuses(
    tank_id: u32,
    shells: &mut [ShellData],
    bonuses: &[ShellTopBonus],
) -> Result<()> {
    if bonuses.len() > shells.len() {
        anyhow::bail!(
            "upgrade_top_shells.json: tank {tank_id} 带 {} 个弹槽加成，但顶级炮只有 {} 发弹（槽位对齐失败，fail-closed）",
            bonuses.len(),
            shells.len()
        );
    }
    for (slot, bonus) in bonuses.iter().enumerate() {
        let shell = &mut shells[slot];
        shell.penetration_top = Some((shell.penetration as f64 + bonus.pen).round() as u32);
        shell.damage_top = Some((shell.damage as f64 + bonus.damage).round() as u32);
    }
    Ok(())
}

/// tank_id → 逐槽加成（槽位序 = 顶级炮 `shells` 序）。文件可选：普通车/旧数据集
/// 没有它时返回空表，`ShellData` 的 `*_top` 保持 None，不影响既有 JSON 形状。
fn parse_top_shell_bonuses(content: &str) -> Result<HashMap<u32, Vec<ShellTopBonus>>> {
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum Entry {
        Slots { slots: Vec<ShellTopBonus> },
        Legacy(Vec<ShellTopBonus>),
    }
    #[derive(Deserialize)]
    struct Sidecar {
        tanks: HashMap<u32, Entry>,
    }
    let doc: Sidecar = serde_json::from_str(content).context("invalid upgrade_top_shells.json")?;
    Ok(doc
        .tanks
        .into_iter()
        .map(|(id, entry)| {
            let (Entry::Slots { slots } | Entry::Legacy(slots)) = entry;
            (id, slots)
        })
        .collect())
}

fn load_top_shell_bonuses() -> Result<HashMap<u32, Vec<ShellTopBonus>>> {
    let path = crate::data::data_path("upgrade_top_shells.json");
    match std::fs::read_to_string(&path) {
        Ok(content) => parse_top_shell_bonuses(&content),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(HashMap::new()),
        Err(e) => Err(e).with_context(|| format!("reading {}", path.display())),
    }
}

/// 客户端 Equalizer 五系数侧车（`data/equalizer.json`，由
/// `tools/export_equalizer.py` 从客户端 `tier_equializer.csv.dvpl` 导出）。
/// 文件可选：旧数据集没有它时返回空表；文件存在但 JSON/字段非法 → fail-closed。
fn parse_equalizer_sidecar(content: &str) -> Result<HashMap<u32, EqualizerCoefficients>> {
    #[derive(Deserialize)]
    struct Sidecar {
        tanks: HashMap<u32, EqualizerCoefficients>,
    }
    let doc: Sidecar = serde_json::from_str(content).context("invalid equalizer.json")?;
    Ok(doc.tanks)
}

fn load_equalizer_coefficients() -> Result<HashMap<u32, EqualizerCoefficients>> {
    let path = crate::data::data_path("equalizer.json");
    match std::fs::read_to_string(&path) {
        Ok(content) => parse_equalizer_sidecar(&content)
            .with_context(|| format!("reading {}", path.display())),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(HashMap::new()),
        Err(e) => Err(e).with_context(|| format!("reading {}", path.display())),
    }
}

/// 提取装甲摘要（前/侧/后，mm）：优先用游戏提取的精确装甲模型（game_data/{id}.json，
/// 按 primary 板 ID 定位各板块厚度）；缺失或 JSON 损坏时回退 models.pb（取每组最大厚度近似）。
fn extract_armor_summary(tank_id: u32, game_data_dir: &Path) -> Option<ArmorData> {
    if let Some(data) = crate::wargaming::game_extract::load_game_data(tank_id, game_data_dir)
        .and_then(|gd| gd.armor_model)
        .and_then(|am| armor_from_model(&am))
    {
        return Some(data);
    }

    let mi = crate::wargaming::blitzkit::model_info(tank_id)?;
    let p = |plates: &std::collections::BTreeMap<u32, f32>| -> u32 {
        plates.values().fold(0.0f64, |a, b| a.max(*b as f64)) as u32
    };
    let hull_max = p(&mi.hull_plates);
    let turret_max = mi
        .turrets
        .iter()
        .map(|t| p(&t.turret_plates))
        .max()
        .unwrap_or(0);
    Some(ArmorData {
        turret_front: turret_max,
        turret_sides: turret_max,
        turret_rear: turret_max,
        hull_front: hull_max,
        hull_sides: hull_max,
        hull_rear: hull_max,
    })
}

/// 从游戏提取的 `ArmorModel` 里按 primary 板引用定位各板块厚度。
fn armor_from_model(armor_model: &crate::wargaming::dvpl::ArmorModel) -> Option<ArmorData> {
    // 每个板块独立提取：某块板缺失（如 TD 炮塔只有 armor_1、或无 sides/rear 板）时
    // 用同 section 的最大有效厚度兜底。
    let plate_of = |section: &crate::wargaming::dvpl::SectionArmor, plate_ref: &str| -> u32 {
        let key = plate_ref.rsplit('_').next().unwrap_or("1");
        if let Some(&v) = section.plates.get(key) {
            return (v as f64).round() as u32;
        }
        let maxth = section
            .plates
            .values()
            .fold(0.0f64, |a, b| a.max(*b as f64));
        if maxth > 0.0 {
            maxth.round() as u32
        } else {
            0
        }
    };

    let turret = armor_model.turret.as_ref()?;
    let hull = &armor_model.hull;
    Some(ArmorData {
        turret_front: plate_of(turret, &turret.primary.front),
        turret_sides: plate_of(turret, &turret.primary.sides),
        turret_rear: plate_of(turret, &turret.primary.rear),
        hull_front: plate_of(hull, &hull.primary.front),
        hull_sides: plate_of(hull, &hull.primary.sides),
        hull_rear: plate_of(hull, &hull.primary.rear),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn top_shell_sidecar_reads_both_export_shapes_without_dropping_invalid_entries() {
        let source = r#"{"tanks":{"15153":{"slots":[{"pen":0,"damage":30}]},"23361":[{"pen":10,"damage":20}]}}"#;
        let result = parse_top_shell_bonuses(source).unwrap();
        assert_eq!(result[&15153][0].damage, 30.0);
        assert_eq!(result[&23361][0].pen, 10.0);
        assert!(parse_top_shell_bonuses(r#"{"tanks":{"15153":{"slots":"broken"}}}"#).is_err());
    }

    /// Equalizer 侧车（客户端 `tier_equializer.csv.dvpl` 导出）：五系数逐值解析，
    /// 缺字段/非对象形状 fail-closed——不能被当成“该车无系数”静默吞掉。
    #[test]
    fn equalizer_sidecar_parses_five_factors_and_rejects_bad_shapes() {
        let source = r#"{
            "meta": {"source": "tier_equializer.csv.dvpl", "sha256": "x", "rows": 1},
            "tanks": {"849": {"health": 4.1, "penetration": 2.83, "module_health": 1.6,
                              "damage": 2.56, "armor": 3.1}}
        }"#;
        let result = parse_equalizer_sidecar(source).unwrap();
        assert_eq!(
            result[&849],
            EqualizerCoefficients {
                health: 4.1,
                penetration: 2.83,
                module_health: 1.6,
                damage: 2.56,
                armor: 3.1,
            }
        );
        assert!(parse_equalizer_sidecar(r#"{"tanks":{"849":{"health":4.1}}}"#).is_err());
        assert!(parse_equalizer_sidecar("[]").is_err());
    }

    /// 俯仰锚定按实际搭载（comp blob 对号的炮）取，而非一律顶级配置。
    /// 样本 769：顶级炮塔双炮俯仰不同，后者为顶级主炮。
    /// comp 缺失时回退顶级；comp 对号非顶级炮时锚定随之切换。
    #[test]
    fn pitch_limits_follow_comp_mounted_gun() {
        let tank_id = 769;
        let tank = crate::wargaming::blitzkit::tank_full(tank_id).expect("tank 769 in tanks.pb");
        let top_turret = tank.turrets.last().expect("turret");
        assert!(top_turret.guns.len() >= 2, "样本车顶级炮塔应有 ≥2 门炮");
        let top_gun = top_turret.guns.last().unwrap();
        let sub_gun = &top_turret.guns[top_turret.guns.len() - 2];

        let to_local = |module_id: u32| (module_id >> 8) as u16;
        let top = TankResolver::models_pitch_limits(tank_id, None).expect("顶级配置俯仰");
        let sub = TankResolver::models_pitch_limits(
            tank_id,
            Some((to_local(top_turret.module_id), to_local(sub_gun.module_id))),
        )
        .expect("实际搭载（非顶级炮）俯仰");
        // 两门炮俯仰范围确实不同（否则样本无判别力）
        assert_ne!(top.ele, sub.ele, "样本车两炮仰角应不同");

        // comp 对号顶级炮 → 与无 comp 的顶级回退一致
        let via_comp_top = TankResolver::models_pitch_limits(
            tank_id,
            Some((to_local(top_turret.module_id), to_local(top_gun.module_id))),
        )
        .expect("comp 对号顶级炮");
        assert_eq!(via_comp_top.dep, top.dep);
        assert_eq!(via_comp_top.ele, top.ele);

        // comp 对号失败（局部 id 不属于该车）→ 回退顶级
        let fallback = TankResolver::models_pitch_limits(tank_id, Some((999, 999)));
        assert_eq!(
            fallback.as_ref().map(|r| (r.dep, r.ele)),
            Some((top.dep, top.ele))
        );
    }

    /// 逐弹 `*_top` 叠加（点满强化树口径）：只写旁路表列出的槽位、四舍五入到整数、
    /// 槽位溢出 fail-closed（2026-11-13 t11r3 Ho-Ri 4：298→320 / 560→600）。
    #[test]
    fn top_shell_bonuses_apply_by_slot_and_fail_closed() {
        let shell = |pen: u32, dmg: u32| ShellData {
            shell_type: "ap".into(),
            shell_type_id: None,
            penetration: pen,
            damage: dmg,
            module_damage: 0,
            explosion_radius: 0.0,
            caliber: 155.0,
            normalization: 5.0,
            ricochet: 70.0,
            penetration_top: None,
            damage_top: None,
        };
        let mut shells = vec![shell(298, 560), shell(363, 540), shell(84, 645)];
        let bonuses = [
            ShellTopBonus { pen: 22.0, damage: 40.0 },
            ShellTopBonus { pen: 27.0, damage: 85.0 },
        ];
        apply_top_shell_bonuses(10593, &mut shells, &bonuses).expect("2 槽对 3 发弹");
        assert_eq!(shells[0].penetration_top, Some(320));
        assert_eq!(shells[0].damage_top, Some(600));
        assert_eq!(shells[1].penetration_top, Some(390));
        assert_eq!(shells[1].damage_top, Some(625));
        // 旁路表未列出的槽位保持 None（HE 无该机制）——不得被补成基础值
        assert_eq!(shells[2].penetration_top, None);
        assert_eq!(shells[2].damage_top, None);
        // 基础值不被就地修改
        assert_eq!(shells[0].penetration, 298);

        let mut one = vec![shell(100, 100)];
        let too_many = [ShellTopBonus { pen: 1.0, damage: 1.0 }; 2];
        assert!(apply_top_shell_bonuses(1, &mut one, &too_many).is_err(), "槽位溢出必须失败");
    }

    /// 弹种摘要必须带等效厚度判定输入（口径/转正角/跳弹角）：装甲查看器按弹算
    /// 转正与三倍/两倍口径规则，缺项即按 0° 兜底——曾致"切换射击方后同一像素由
    /// 可击穿变挡弹"（2026-10-10 回归锚点）。
    #[test]
    fn shell_summary_keeps_penetration_decision_inputs() {
        let resolver = TankResolver::from_blitzkit().expect("tanks.pb present");
        // 锚点：Strv K（bug 报告车）顶级炮 AP = 105mm / 转正 5° / 跳弹 70°
        let strvk = resolver.resolve_info(12161).expect("Strv K in tanks.pb");
        let ap = strvk
            .shells
            .iter()
            .find(|s| s.shell_type == "ap")
            .expect("Strv K 顶级炮有 AP");
        assert_eq!(ap.caliber, 105.0);
        assert_eq!(ap.normalization, 5.0);
        assert_eq!(ap.ricochet, 70.0);
        // 全量不变量：弹径一切弹种 > 0；动能弹（type 含 ap）转正/跳弹角 > 0
        for id in crate::wargaming::blitzkit::load_tanks().keys() {
            let Some(info) = resolver.resolve_info(*id) else {
                continue;
            };
            for s in &info.shells {
                assert!(s.caliber > 0.0, "tank {id} {} 弹径缺失", s.shell_type);
                if s.shell_type.contains("ap") {
                    assert!(
                        s.normalization > 0.0,
                        "tank {id} {} 转正角缺失",
                        s.shell_type
                    );
                    assert!(s.ricochet > 0.0, "tank {id} {} 跳弹角缺失", s.shell_type);
                }
            }
        }
    }

    #[test]
    fn add_overwrites_existing_id() {
        let mut r = TankResolver::new();
        let mk = |name: &str| TankInfo {
            name: name.into(),
            tier: 10,
            tank_type: "heavyTank".into(),
            nation: "ussr".into(),
            is_premium: false,
            is_collector: false,
            armor: None,
            shells: Vec::new(),
            hp: None,
            hp_top: None,
            speed_forward: None,
            speed_reverse: None,
            hull_traverse: None,
            view_range: None,
            turret_traverse_speed: None,
            gun_depression: None,
            gun_elevation: None,
            turret_traverse_left: None,
            turret_traverse_right: None,
            equalizer: None,
        };
        r.add(7169, mk("IS-7 Old"));
        r.add(7169, mk("IS-7"));
        assert_eq!(r.len(), 1);
        assert_eq!(r.resolve(7169).as_deref(), Some("IS-7"));
        assert_eq!(r.ids(), vec![7169]);
    }

    #[test]
    fn corrupt_game_data_falls_back_to_models_pb() {
        let dir = std::env::temp_dir().join(format!(
            "wotb-corrupt-gd-test-{}",
            std::process::id()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("7169.json"), b"{not valid json").unwrap();
        let armor = extract_armor_summary(7169, &dir);
        let _ = std::fs::remove_dir_all(&dir);
        let armor = armor.expect("损坏 game_data 应回退 models.pb");
        assert!(armor.hull_front > 0 && armor.turret_front > 0);
    }
}
