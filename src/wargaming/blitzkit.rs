use anyhow::{Context, Result};
use std::collections::BTreeMap;
use std::path::Path;

use crate::wargaming::dvpl::BoundingBox;

// BlitzKit tanks.pb / models.pb 自实现 Protobuf 解析器：逐字段解析二进制
// 坦克数据库（tier/类型/国家/名称/血量/炮塔/主炮）。

const PB_URL: &str = "https://api.blitzkit.app/definitions/tanks.pb";
/// BlitzKit `models.pb` 模型定义文件的下载地址（含炮塔/主炮→模型节点编号的权威映射）。
const MODELS_URL: &str = "https://api.blitzkit.app/definitions/models.pb";

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    fn varint(&mut self) -> Result<u64> {
        let mut result: u64 = 0;
        let mut shift = 0u32;
        loop {
            let b = *self.buf.get(self.pos).context("pb truncated (varint)")?;
            self.pos += 1;
            result |= ((b & 0x7f) as u64) << shift;
            if b & 0x80 == 0 {
                return Ok(result);
            }
            shift += 7;
            if shift > 63 {
                anyhow::bail!("varint too long");
            }
        }
    }

    fn u32(&mut self) -> Result<u32> {
        Ok(self.varint()? as u32)
    }

    fn bytes(&mut self, len: usize) -> Result<&'a [u8]> {
        let end = self
            .pos
            .checked_add(len)
            .filter(|&e| e <= self.buf.len())
            .context("pb truncated (len)")?;
        let out = &self.buf[self.pos..end];
        self.pos = end;
        Ok(out)
    }

    fn len_bytes(&mut self) -> Result<&'a [u8]> {
        let len = self.varint()? as usize;
        self.bytes(len)
    }

    fn string(&mut self) -> Result<String> {
        Ok(String::from_utf8_lossy(self.len_bytes()?).into_owned())
    }

    fn f32(&mut self) -> Result<f32> {
        let b = self.bytes(4)?;
        Ok(f32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn f64(&mut self) -> Result<f64> {
        Ok(self.f32()? as f64)
    }

    fn tag(&mut self) -> Option<Result<(u32, u8)>> {
        if self.pos >= self.buf.len() {
            return None;
        }
        Some((|| {
            let t = self.u32()?;
            Ok((t >> 3, (t & 7) as u8))
        })())
    }

    fn skip_field(&mut self, wire: u8) -> Result<()> {
        match wire {
            0 => {
                self.varint()?;
            }
            1 => {
                self.bytes(8)?;
            }
            2 => {
                self.len_bytes()?;
            }
            5 => {
                self.bytes(4)?;
            }
            w => anyhow::bail!("unsupported wire type {}", w),
        }
        Ok(())
    }
}

/// 解析 protobuf `map<uint32, Message>` 条目：`{1: varint u32, 2: bytes}`。
fn parse_map_entry_u32_bytes(buf: &[u8]) -> Result<(Option<u32>, Option<&[u8]>)> {
    let mut r = Reader::new(buf);
    let (mut key, mut val) = (None, None);
    while let Some(res) = r.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 0) => key = Some(r.u32()?),
            (2, 2) => val = Some(r.len_bytes()?),
            _ => r.skip_field(w)?,
        }
    }
    Ok((key, val))
}

/// 解析三元 fixed32 float 消息（field1/2/3；缺失分量记 0，全缺返回 None）。
/// 用于 Vector3 / InitialRotationInfo / PitchExtremaInfo / 弹夹三元组。
fn parse_f32_triple(buf: &[u8]) -> Result<Option<[f32; 3]>> {
    let mut r = Reader::new(buf);
    let mut v = [0.0f32; 3];
    let mut any = false;
    while let Some(res) = r.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1..=3, 5) => {
                v[(f - 1) as usize] = r.f32()?;
                any = true;
            }
            _ => r.skip_field(w)?,
        }
    }
    Ok(any.then_some(v))
}

/// 从 BlitzKit CDN 下载 `tanks.pb` + `models.pb` 到 data/ 目录（`fetch-blitzkit` 命令；
/// 现役流程由本机客户端编码生成，此命令作对照/兜底）。
pub async fn fetch_and_save(output: &Path) -> Result<usize> {
    eprintln!("Downloading {} ...", PB_URL);
    let resp = reqwest::get(PB_URL).await?.error_for_status()?;
    let data = resp.bytes().await?;
    std::fs::write(output, &data)?;
    let tanks = parse_tanks_pb(&data)?;
    eprintln!(
        "Saved tanks.pb ({} bytes, {} tanks) to {}",
        data.len(),
        tanks.len(),
        output.display()
    );

    let models_path = output
        .parent()
        .map(|p| p.join("models.pb"))
        .unwrap_or_else(|| Path::new("models.pb").to_path_buf());
    eprintln!("Downloading {} ...", MODELS_URL);
    let resp = reqwest::get(MODELS_URL).await?.error_for_status()?;
    let mdata = resp.bytes().await?;
    std::fs::write(&models_path, &mdata)?;
    let models = parse_models_pb(&mdata)?;
    eprintln!(
        "Saved models.pb ({} bytes, {} tanks) to {}",
        mdata.len(),
        models.len(),
        models_path.display()
    );

    Ok(tanks.len())
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct GunReload {
    /// 装填时间（秒）：单发=单发装填；弹夹=整夹；弹鼓=各发装填的最大值。
    pub reload: f64,
    pub is_burst: bool,
    /// 是否弹鼓炮（每发独立装填）；false 表示弹夹（整夹装填）或单发。
    pub is_drum: bool,
    /// 弹夹容量（发）；非弹夹炮为 0。
    pub burst_size: f64,
    /// 弹夹/弹鼓内每发间隔（发射间隔/秒）。
    pub burst_interval: f64,
    /// 弹鼓各发装填时间列表（秒）；弹夹/单发为空。
    pub burst_reloads: Vec<f64>,
    /// 连发组（proto `GunDefinition.burst`）：每组发数；0/1 = 无连发组。
    /// 与 `burst_size`（整夹发数）不同：PomPom 类炮一次扳机打 `burst_group_count` 发，
    /// 组内按 `burst_group_interval` 连发，组与组之间按 `burst_interval` 间隔。
    #[serde(default)]
    pub burst_group_count: u32,
    /// 连发组内弹间秒（`Burst.interval`）；无连发组为 0。
    #[serde(default)]
    pub burst_group_interval: f64,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct ShellData {
    /// field1 = (弹种局部 id << 8) | (国家序×16+1)——BlitzKit items id 形式（usa 低字节 0x21）。
    /// 局部 id = field1>>8；回放 shell_id 的国家基数 = 序号×16+10（usa=0x2a），组全局 id 用
    /// `loadout::blitzkit_shell_global_id` 统一入口
    pub id: u32,
    pub name: String,
    pub shell_type: String,
    /// field9 = ShellType 枚举（0=AP / 1=APCR / 2=HEAT / 3=HE；proto3 语义下缺失即 0=AP）。
    /// **弹种判定的权威来源**：`shell_type`（field7 的 `icon` 串）只是 BlitzKit 的显示标签，
    /// 按其做词表映射存在"未知键静默落 HE"的隐患，故另存本字段备用。
    #[serde(default)]
    pub shell_type_id: Option<u32>,
    pub damage: f64,
    pub penetration: f64,
    pub module_damage: f64,
    /// 弹速（m/s）。
    pub velocity: f64,
    /// 最大射程（m）。
    pub range: f64,
    /// 远距离穿深（穿深随距离线性衰减到该值）。
    pub penetration_far: f64,
    /// 弹径（mm）。
    pub caliber: f64,
    /// 转正角（度）。
    pub normalization: f64,
    /// 跳弹临界角（度）。
    pub ricochet: f64,
    /// HE 爆炸半径（m）；仅 HE 弹非零。
    pub explosion_radius: f64,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct GunData {
    pub module_id: u32,
    pub name: String,
    /// field5 = `rotation_speed`（炮管回转速度，deg/s；T-34 = 39.375）。曾误命名为
    /// `caliber_factor`——proto `GunDefinition.rotation_speed = 5` 为权威定义。
    pub rotation_speed: f64,
    /// field9 = `tier`（该炮等级）。曾误读为 `shell_count`——真正的弹容在 field18。
    pub tier: u32,
    /// field18 = `shell_capacity`（弹容）。
    pub shell_capacity: u32,
    /// 百米精度(散布)。
    pub dispersion: f64,
    /// 瞄准时间（秒）。
    pub aim_time: f64,
    pub shells: Vec<ShellData>,
    pub reload: GunReload,
}

impl GunData {
    /// 权威口径（mm，四舍五入整数）：取弹表首个 >0 的弹径；无弹径返回 None，不从炮名猜。
    pub fn caliber_mm(&self) -> Option<u32> {
        self.shells
            .iter()
            .map(|s| s.caliber)
            .find(|c| *c > 0.0)
            .map(|c| c.round() as u32)
    }
}

/// 一个引擎（来自坦克条目 field21）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct EngineData {
    pub name: String,
    /// 引擎功率（马力）。
    pub power: f64,
    /// 起火率（0-1，如 0.082 = 8.2%）。
    pub fire_chance: f64,
}

/// 一条履带（chassis，来自坦克条目 field22）。多数坦克 1-2 条（标准/升级）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct TrackData {
    pub module_id: u32,
    pub name: String,
    /// 履带重量（kg）。
    pub weight: f64,
    /// 履带决定的车体旋转速度（deg/s）。
    pub traverse_speed: f64,
    /// 地形阻力系数（硬地/中等地），越小越好。
    pub resistance_hard: Option<f64>,
    pub resistance_medium: Option<f64>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct TurretData {
    pub module_id: u32,
    pub name: String,
    /// 炮塔血量（TurretDefinition.health，field2）——坦克总 HP = 车体 health + 炮塔 health
    pub health: u32,
    /// 炮塔重量（TurretDefinition.weight，field8）
    pub weight: f64,
    pub view_range: f64,
    pub traverse_speed: f64,
    pub guns: Vec<GunData>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct TankFullData {
    pub tank_id: u32,
    /// field2：BlitzKit slug（如 "m4a3e2"）。**不能用于定位游戏文件**（见 `model_name`）。
    pub dev_name: String,
    /// field32：游戏模型名（item_defs/Parameters 文件名主干，如 "Sherman_Jumbo"）——
    /// 与客户端 `vehicles/{nation}/{model_name}.xml.dvpl` 逐字对应，文件定位唯一依据。
    #[serde(default)]
    pub model_name: String,
    pub name: String,
    pub nation: String,
    pub tier: u32,
    pub tank_type: String,
    pub hp: u32,
    /// field13 枚举：1=金币车，2=收藏车，缺失/0=普通科技线车
    pub is_premium: bool,
    pub is_collector: bool,
    pub speed_forward: f64,
    pub speed_reverse: f64,
    /// field27 = `camouflage_still`（静止迷彩系数，0~1 的分数；proto 另有 28=moving、
    /// 29=on_fire）。**曾长期被误读为"车体转速"**并按弧度换算（×180/π）透出——BlitzKit
    /// `tank_definitions.proto:37` + 生成器 `1_tankDefinitions.ts:393`（取 XML
    /// `invisibility.still`）双重确认其真身；车体转向的正当来源是 `tracks[].traverse_speed`
    /// （field5，同 proto `TrackDefinition.traverse_speed`）。
    pub camouflage_still: f64,
    pub weight: f64,
    pub turrets: Vec<TurretData>,
    pub engines: Vec<EngineData>,
    pub tracks: Vec<TrackData>,
}

impl TankFullData {
    /// 顶级炮塔（库存→顶级序的末位）。
    pub fn top_turret(&self) -> Option<&TurretData> {
        self.turrets.last()
    }

    /// 顶级炮塔的顶级主炮。
    pub fn top_gun(&self) -> Option<&GunData> {
        self.top_turret().and_then(|t| t.guns.last())
    }

    /// 顶级履带。
    pub fn top_track(&self) -> Option<&TrackData> {
        self.tracks.last()
    }

    /// 基准总血量 = 车体 health + 顶级炮塔 health（不含强化树/配件加成）。
    pub fn total_base_hp(&self) -> u32 {
        self.hp + self.top_turret().map(|t| t.health).unwrap_or(0)
    }
}

/// 炮管俯仰极值（PitchLimitsExtrema，度）：朝向某方向的俯仰范围。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct PitchExtremaInfo {
    pub min: f32,
    pub max: f32,
    pub range: f32,
}

/// 炮管俯仰限制（GunModelDefinition.pitch，度，对齐 BlitzKit applyPitchYawLimits）：
/// min = −仰角上限、max = 俯角上限（lower=−max、upper=−min）；front/back = 炮塔朝向
/// 车头/车尾方向的极值（range 为该朝向的覆盖角度），transition = 朝向过渡角度。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct PitchLimitsInfo {
    pub min: f32,
    pub max: f32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub front: Option<PitchExtremaInfo>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub back: Option<PitchExtremaInfo>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub transition: Option<f32>,
}

/// 炮塔水平射界（TurretModelDefinition.yaw，度；使用时钳制到 [−max, −min]，对齐 BlitzKit）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct YawLimitsInfo {
    pub min: f32,
    pub max: f32,
}

/// 初始炮塔姿态（ModelDefinition.initial_turret_rotation，度；部分车辆才有）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct InitialRotationInfo {
    pub yaw: f32,
    pub pitch: f32,
    pub roll: f32,
}

/// 单个炮塔的模型节点信息（来自 models.pb）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct TurretModelInfo {
    pub module_id: u32,
    /// 该炮塔的模型节点编号（`turret_0X` 的 X）。
    pub model_node: u32,
    /// 炮塔装甲板 spaced 列表（TurretModelDefinition.armor.spaced，BlitzKit 分类权威）。
    #[serde(default)]
    pub turret_spaced: Vec<u32>,
    /// 炮塔装甲板逐板厚度（TurretModelDefinition.armor.thickness，板局部 id → mm；
    /// 0 值板被序列化器省略，与 BlitzKit 语义一致）。
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub turret_plates: BTreeMap<u32, f32>,
    /// 炮塔碰撞盒（TurretModelDefinition field1，部件枢轴系）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bbox: Option<BoundingBox>,
    /// 火炮原点（TurretModelDefinition.gun_origin，DAVA 坐标）——炮管装甲板的定位基准。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gun_origin: Option<[f32; 3]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub yaw_limits: Option<YawLimitsInfo>,
    /// 该炮塔下各主炮的模型节点编号（`gun_0X` 的 X）。
    pub guns: Vec<GunModelInfo>,
}

/// 单个主炮的模型节点信息（来自 models.pb）。
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct GunModelInfo {
    pub gun_module_id: u32,
    /// 该主炮的模型节点编号（`gun_0X` 的 X）。
    pub model_node: u32,
    /// 炮管外部模块厚度（GunModelDefinition.thickness，mm）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub thickness: Option<f32>,
    /// 炮根/炮盾掩体位置（GunModelDefinition.mask）。None → 外部模块只取精确 gun_0X 节点；
    /// Some(v) → 含 gun_0X* 全部网格并按掩体平面裁剪（对齐 BlitzKit）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mask: Option<f32>,
    /// 炮管装甲板 spaced 列表（GunModelDefinition.armor.spaced）。
    /// 炮管安装甲普遍为 spaced（间隙甲）：穿透它不算击穿坦克，
    /// 炮弹必须继续穿透后面的车体/炮塔主装甲。
    #[serde(default)]
    pub gun_spaced: Vec<u32>,
    /// 炮管装甲板逐板厚度（GunModelDefinition.armor.thickness，板局部 id → mm；
    /// 炮管外部壁厚在独立字段 thickness）。
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub gun_plates: BTreeMap<u32, f32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pitch_limits: Option<PitchLimitsInfo>,
}

/// 一辆坦克的模型节点信息（来自 models.pb）。
/// 逐底盘履带模型数据（ModelDefinition field5 map 条目）。
#[derive(Debug, Clone, Default, serde::Serialize, serde::Deserialize)]
pub struct TrackModelData {
    /// 履带板厚（TrackModelDefinition.thickness，左右同值；None = pb 省略）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub thickness: Option<f32>,
    /// 履带原点（TrackModelDefinition.origin，DAVA 坐标；None = 客户端全 0 省略，
    /// 消费方按 (0,0,0) 处理）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub origin: Option<[f32; 3]>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct TankModelInfo {
    pub tank_id: u32,
    /// 车体装甲板 spaced 列表（ModelDefinition.armor.spaced）。
    #[serde(default)]
    pub hull_spaced: Vec<u32>,
    /// 车体装甲板逐板厚度（ModelDefinition.armor.thickness，板局部 id → mm；
    /// 0 值板被序列化器省略）。
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub hull_plates: BTreeMap<u32, f32>,
    /// 车体碰撞盒（ModelDefinition field6，模型原点系）。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub hull_bbox: Option<BoundingBox>,
    /// 逐底盘履带模型数据（ModelDefinition field5 map；key = 底盘 module_id，
    /// 与 tanks.pb tracks[].module_id 同域——2026-10-15 实测 738/738 全中）。
    /// C1 塌缩修复：多底盘车（243/738，其中 6 辆厚度/原点不同）逐条保留，
    /// 不再压成"map 迭代序先到先得"的单值。
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub tracks: BTreeMap<u32, TrackModelData>,
    /// 炮塔原点（ModelDefinition.turret_origin，DAVA 坐标）——炮塔装甲板的定位基准。
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub turret_origin: Option<[f32; 3]>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initial_turret_rotation: Option<InitialRotationInfo>,
    pub turrets: Vec<TurretModelInfo>,
}

/// 解码坦克类别码：1=mediumTank、2=heavyTank、3=AT-SPG、无则 lightTank。
fn decode_class_code(code: u32) -> String {
    match code {
        1 => "mediumTank".to_string(),
        2 => "heavyTank".to_string(),
        3 => "AT-SPG".to_string(),
        _ => "lightTank".to_string(),
    }
}

/// 解析 `tanks.pb` 完整数据，供运行时直接使用（一次遍历，无需中间 JSON）。
/// 字段语义（与下方 parse_* 同步）：
///   坦克级：field1=id, field2=dev_name(slug), field10=车体hp, field11=nation,
///           field12=本地化名, field13=车种(1金币/2收藏), field16=tier, field17=类别码,
///           field20=炮塔, field21=引擎, field22=履带, field25=前速, field26=倒速,
///           field27=静止迷彩分数, field31=重量, field32=游戏模型名
///   炮塔级(field20)：field1=module_id, field2=health, field3=视野, field4=转速,
///                    field8=重量, field9=主炮
///   主炮级(field9)：field1=单发装填, field2=弹夹, field3=弹鼓, field4=module_id,
///                   field5=rotation_speed, field8=本地化名, field9=tier, field10=弹种,
///                   field12=瞄准, field13=百米精度, field18=弹容, field20=连发组(burst)
///   弹种级(field10)：field1=items_id, field2=本地化名, field3=弹速, field4=伤害,
///                    field5=模块伤害, field6=弹径, field7=icon串, field8=穿深(1近/2远),
///                    field9=ShellType枚举, field10=转正角, field11=跳弹角, field12=爆炸半径,
///                    field13=射程
pub fn parse_tanks_pb(buf: &[u8]) -> Result<Vec<TankFullData>> {
    let mut r = Reader::new(buf);
    let mut out = Vec::new();

    while let Some(res) = r.tag() {
        let (f, w) = res?;
        if f != 1 || w != 2 {
            anyhow::bail!("unexpected top-level field {} wire {}", f, w);
        }
        let (tank_id, sub) = parse_map_entry_u32_bytes(r.len_bytes()?)?;
        if let Some(sub) = sub {
            if let Some(tank) = parse_tank_main(sub, tank_id.unwrap_or(0))? {
                out.push(tank);
            }
        }
    }
    Ok(out)
}

fn parse_tank_main(sub: &[u8], tank_id: u32) -> Result<Option<TankFullData>> {
    let mut sr = Reader::new(sub);
    let mut tank = TankFullData {
        tank_id,
        dev_name: String::new(),
        model_name: String::new(),
        name: String::new(),
        nation: String::new(),
        tier: 0,
        tank_type: String::new(),
        hp: 0,
        is_premium: false,
        is_collector: false,
        speed_forward: 0.0,
        speed_reverse: 0.0,
        camouflage_still: 0.0,
        weight: 0.0,
        turrets: Vec::new(),
        engines: Vec::new(),
        tracks: Vec::new(),
    };
    let mut has_name = false;
    let mut localized_name = String::new();
    while let Some(res) = sr.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 0) => {
                let _ = sr.varint()?;
            } // tank_id 重复
            (2, 2) => tank.dev_name = sr.string()?,
            (10, 0) => tank.hp = sr.u32()?,
            (11, 2) => tank.nation = sr.string()?,
            (12, 2) => localized_name = extract_name(sr.len_bytes()?),
            (13, 0) => {
                let v = sr.varint()?;
                tank.is_premium = v == 1;
                tank.is_collector = v == 2;
            }
            (16, 0) => tank.tier = sr.u32()?,
            (17, 0) => tank.tank_type = decode_class_code(sr.u32()?),
            (20, 2) => {
                if let Some(tur) = parse_turret(sr.len_bytes()?)? {
                    tank.turrets.push(tur);
                }
            }
            (21, 2) => {
                // 引擎: field2=名字, field5=起火率(0~1 的概率, fixed32), field6=功率(马力), field7=重量(kg)
                let (mut name, mut power, mut fire) = (String::new(), 0.0f64, 0.0f64);
                let mut er = Reader::new(sr.len_bytes()?);
                while let Some(res) = er.tag() {
                    let (f, w) = res?;
                    match (f, w) {
                        (2, 2) => name = extract_name(er.len_bytes()?),
                        (5, 5) => fire = er.f64()?,
                        (6, 0) => power = er.varint()? as f64,
                        _ => er.skip_field(w)?,
                    }
                }
                if !name.is_empty() || power > 0.0 {
                    tank.engines.push(EngineData {
                        name,
                        power,
                        fire_chance: fire,
                    });
                }
            }
            (22, 2) => {
                // 履带: field1=模块id, field2=tier, field3=本地化名, field4=重量(kg), field5=车体旋速(deg/s),
                // field7/8=散步系数(非阻力), field9/10/11=地形阻力 硬/中/软
                let (mut module_id, mut name, mut weight, mut traverse_speed) =
                    (0u32, String::new(), 0.0f64, 0.0f64);
                let (mut resistance_hard, mut resistance_medium) = (None, None);
                let mut tr = Reader::new(sr.len_bytes()?);
                while let Some(res) = tr.tag() {
                    let (f, w) = res?;
                    match (f, w) {
                        (1, 0) => module_id = tr.u32()?,
                        (3, 2) => name = extract_name(tr.len_bytes()?),
                        (4, 0) => weight = tr.varint()? as f64,
                        (5, 5) => traverse_speed = tr.f64()?,
                        (9, 5) => resistance_hard = Some(tr.f64()?),
                        (10, 5) => resistance_medium = Some(tr.f64()?),
                        _ => tr.skip_field(w)?,
                    }
                }
                if !name.is_empty() {
                    tank.tracks.push(TrackData {
                        module_id,
                        name,
                        weight,
                        traverse_speed,
                        resistance_hard,
                        resistance_medium,
                    });
                }
            }
            (25, 5) => tank.speed_forward = sr.f64()?,
            (26, 5) => tank.speed_reverse = sr.f64()?,
            // = camouflage_still（静止迷彩系数），**不是**车体转速。
            (27, 5) => tank.camouflage_still = sr.f64()?,
            (31, 0) => tank.weight = sr.varint()? as f64,
            (32, 2) => {
                tank.model_name = sr.string()?;
                tank.name = tank.model_name.clone();
                has_name = true;
            }
            _ => sr.skip_field(w)?,
        }
    }
    if !has_name {
        return Ok(None);
    }
    // 优先本地化 display 名（en）；若为空则用 field32 短名。
    if !localized_name.is_empty() {
        tank.name = localized_name;
    }
    // 类别码 field17 缺失 → 轻坦（枚举默认值）。
    if tank.tank_type.is_empty() {
        tank.tank_type = "lightTank".to_string();
    }
    Ok(Some(tank))
}

fn parse_turret(tb: &[u8]) -> Result<Option<TurretData>> {
    let mut tr = Reader::new(tb);
    let mut turret = TurretData {
        module_id: 0,
        name: String::new(),
        health: 0,
        weight: 0.0,
        view_range: 0.0,
        traverse_speed: 0.0,
        guns: Vec::new(),
    };
    let mut has_gun = false;
    while let Some(res) = tr.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 0) => turret.module_id = tr.u32()?,
            (2, 0) => turret.health = tr.u32()?,
            (3, 0) => turret.view_range = tr.varint()? as f64,
            (4, 5) => turret.traverse_speed = tr.f64()?,
            (8, 0) => turret.weight = tr.varint()? as f64,
            (9, 2) => {
                if let Some(g) = parse_gun(tr.len_bytes()?)? {
                    turret.guns.push(g);
                    has_gun = true;
                }
            }
            _ => tr.skip_field(w)?,
        }
    }
    Ok(has_gun.then_some(turret))
}

fn parse_gun(gb: &[u8]) -> Result<Option<GunData>> {
    let mut gr = Reader::new(gb);
    let mut gun = GunData {
        module_id: 0,
        name: String::new(),
        rotation_speed: 0.0,
        tier: 0,
        shell_capacity: 0,
        dispersion: 0.0,
        aim_time: 0.0,
        shells: Vec::new(),
        reload: GunReload {
            reload: 0.0,
            is_burst: false,
            is_drum: false,
            burst_size: 0.0,
            burst_interval: 0.0,
            burst_reloads: Vec::new(),
            burst_group_count: 0,
            burst_group_interval: 0.0,
        },
    };
    let mut saw_rotation = false;
    let mut name_bytes: &[u8] = &[];
    while let Some(res5) = gr.tag() {
        let (f5, w5) = res5?;
        match (f5, w5) {
            (1, 2) => {
                let mut ir = Reader::new(gr.len_bytes()?);
                while let Some(res6) = ir.tag() {
                    let (f6, w6) = res6?;
                    if f6 == 1 && w6 == 5 {
                        gun.reload.reload = ir.f64()?;
                    } else {
                        ir.skip_field(w6)?;
                    }
                }
                // 单发：is_burst 保持 false（除非后续 field2/field3 覆盖为弹夹/弹鼓）
            }
            (2, 2) => {
                let [mag_reload, interval, size] =
                    parse_f32_triple(gr.len_bytes()?)?.unwrap_or([0.0; 3]);
                gun.reload.is_burst = true;
                gun.reload.is_drum = false;
                gun.reload.reload = mag_reload as f64;
                gun.reload.burst_interval = interval as f64;
                gun.reload.burst_size = size as f64;
                gun.reload.burst_reloads.clear();
            }
            // gun.burst（proto 字段 20）：连发组。只看时序语义（组内弹间秒 + 每组发数），
            // 不用它判 is_burst（铁律：is_burst 只认车辆内联 <clip>/<pumpGunMode>）。
            (20, 2) => {
                let mut ir = Reader::new(gr.len_bytes()?);
                while let Some(res6) = ir.tag() {
                    let (f6, w6) = res6?;
                    match (f6, w6) {
                        (1, 0) => gun.reload.burst_group_count = ir.u32()?,
                        (2, 5) => gun.reload.burst_group_interval = ir.f64()?,
                        _ => ir.skip_field(w6)?,
                    }
                }
            }
            (3, 2) => {
                let mut ir = Reader::new(gr.len_bytes()?);
                let (mut shots, mut interval, mut size) = (Vec::new(), 0.0, 0.0);
                while let Some(res6) = ir.tag() {
                    let (f6, w6) = res6?;
                    match (f6, w6) {
                        (1, 5) => shots.push(ir.f64()?),
                        (2, 5) => interval = ir.f64()?,
                        (3, 5) => size = ir.f64()?,
                        _ => ir.skip_field(w6)?,
                    }
                }
                gun.reload.is_burst = true;
                gun.reload.is_drum = true;
                gun.reload.burst_interval = interval;
                gun.reload.burst_size = size;
                gun.reload.reload = shots.iter().copied().fold(0.0f64, f64::max);
                gun.reload.burst_reloads = shots;
            }
            (4, 0) => gun.module_id = gr.u32()?,
            (5, 5) => {
                gun.rotation_speed = gr.f64()?;
                // 有效性闸门：无合法 rotation_speed 的记录视为占位条目
                if gun.rotation_speed > 1.0 {
                    saw_rotation = true;
                }
            }
            (8, 2) => name_bytes = gr.len_bytes()?,
            (9, 0) => gun.tier = gr.u32()?,
            (18, 0) => gun.shell_capacity = gr.u32()?,
            (10, 2) => {
                if let Some(s) = parse_shell(gr.len_bytes()?)? {
                    gun.shells.push(s);
                }
            }
            (12, 5) => gun.aim_time = gr.f64()?,
            (13, 5) => gun.dispersion = gr.f64()?,
            _ => gr.skip_field(w5)?,
        }
    }
    if !saw_rotation {
        return Ok(None);
    }
    gun.name = extract_name(name_bytes);
    Ok(Some(gun))
}

fn parse_shell(sb: &[u8]) -> Result<Option<ShellData>> {
    let mut sr = Reader::new(sb);
    let mut shell = ShellData {
        id: 0,
        name: String::new(),
        shell_type: String::new(),
        shell_type_id: None,
        damage: 0.0,
        penetration: 0.0,
        module_damage: 0.0,
        velocity: 0.0,
        range: 0.0,
        penetration_far: 0.0,
        caliber: 0.0,
        normalization: 0.0,
        ricochet: 0.0,
        explosion_radius: 0.0,
    };
    let mut name_bytes: &[u8] = &[];
    while let Some(res) = sr.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 0) => shell.id = sr.u32()?,
            (2, 2) => name_bytes = sr.len_bytes()?,
            (3, 0) => shell.velocity = sr.varint()? as f64,
            (4, 0) => shell.damage = sr.varint()? as f64,
            (5, 0) => shell.module_damage = sr.varint()? as f64,
            (6, 5) => shell.caliber = sr.f64()?,
            (7, 2) => shell.shell_type = sr.string()?,
            (8, 2) => {
                // 穿透在 field8 内嵌：field1(float)=近距穿深、field2(float)=远距穿深
                let mut pr = Reader::new(sr.len_bytes()?);
                while let Some(res2) = pr.tag() {
                    let (f2, w2) = res2?;
                    match (f2, w2) {
                        (1, 5) => shell.penetration = pr.f64()?,
                        (2, 5) => shell.penetration_far = pr.f64()?,
                        _ => pr.skip_field(w2)?,
                    }
                }
            }
            // field9 = ShellType 枚举（0=AP/1=APCR/2=HEAT/3=HE）——弹种判定的权威来源。
            (9, 0) => shell.shell_type_id = Some(sr.u32()?),
            (10, 5) => shell.normalization = sr.f64()?,
            (11, 5) => shell.ricochet = sr.f64()?,
            (12, 5) => shell.explosion_radius = sr.f64()?,
            (13, 0) => shell.range = sr.varint()? as f64,
            _ => sr.skip_field(w)?,
        }
    }
    shell.name = extract_name(name_bytes);
    Ok(Some(shell))
}

/// 从本地化 name 块提取英文名（在 `en` 本地化子消息中，格式 `\x02en\x12<len><name>`）。
fn extract_name(name_bytes: &[u8]) -> String {
    const MARKER: [u8; 4] = [0x02, b'e', b'n', 0x12];
    if let Some(pos) = name_bytes.windows(4).position(|w| w == MARKER) {
        let mut r = Reader::new(&name_bytes[pos + 4..]);
        if let Ok(s) = r.string() {
            return s;
        }
    }
    String::new()
}

/// 读取并解析 tanks.pb → tank_id 映射；OnceLock 进程内缓存（解析成本较高），
/// load_tanks 与 tank_full 共用同一份。
fn tanks_map() -> &'static std::collections::HashMap<u32, TankFullData> {
    use std::sync::OnceLock;
    static CACHE: OnceLock<std::collections::HashMap<u32, TankFullData>> = OnceLock::new();
    CACHE.get_or_init(|| {
        let parsed = std::fs::read(crate::data::data_path("tanks.pb"))
            .ok()
            .and_then(|bytes| parse_tanks_pb(&bytes).ok());
        parsed
            .map(|v| {
                v.into_iter()
                    .filter(|t| !t.name.is_empty())
                    .map(|t| (t.tank_id, t))
                    .collect()
            })
            .unwrap_or_default()
    })
}

/// 读取并解析 tanks.pb，返回 tank_id → TankFullData 映射（进程内缓存，返回共享引用，零克隆）。
pub fn load_tanks() -> &'static std::collections::HashMap<u32, TankFullData> {
    tanks_map()
}

/// tank_id → TankFullData 共享引用（进程内缓存，零克隆）。
pub fn tank_full(tank_id: u32) -> Option<&'static TankFullData> {
    tanks_map().get(&tank_id)
}

/// 解析 BlitzKit `models.pb`：每辆坦克每套炮塔+主炮 → 模型节点编号的权威映射
/// （用于把配置切换到对应 gun_0X / turret_0X 节点）。
/// 结构：顶层 field1(repeated)=坦克条目{field1=tank_id, field2=模型内容}；
/// 模型内容 field4(repeated)=炮塔{field1=模块id, field2=内容{field3=炮塔节点号,
/// field5(repeated)=主炮{field1=模块id, field2=field3=主炮节点号}}}。
pub fn parse_models_pb(buf: &[u8]) -> Result<Vec<TankModelInfo>> {
    let mut result = Vec::new();
    let mut top = Reader::new(buf);
    while let Some(res) = top.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 2) => {
                if let Some(info) = parse_model_tank_entry(top.len_bytes()?)? {
                    result.push(info);
                }
            }
            _ => top.skip_field(w)?,
        }
    }
    Ok(result)
}

/// Armor = { map<uint32,float> thickness=1; repeated uint32 spaced=2 }；field2 支持 packed 或逐项 varint。
/// 厚度条目 value 缺省（序列化器省略 0 值板）不入表——与 BlitzKit 语义一致。
fn parse_armor(ab: &[u8]) -> Result<(BTreeMap<u32, f32>, Vec<u32>)> {
    let mut ar = Reader::new(ab);
    let mut plates: BTreeMap<u32, f32> = BTreeMap::new();
    let mut spaced = Vec::new();
    while let Some(res) = ar.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 2) => {
                let mut er = Reader::new(ar.len_bytes()?);
                let (mut kid, mut val) = (None, None);
                while let Some(res2) = er.tag() {
                    let (f2, w2) = res2?;
                    match (f2, w2) {
                        (1, 0) => kid = Some(er.u32()?),
                        (2, 5) => val = Some(er.f32()?),
                        _ => er.skip_field(w2)?,
                    }
                }
                if let (Some(k), Some(v)) = (kid, val) {
                    plates.insert(k, v);
                }
            }
            (2, 2) => {
                let mut pr = Reader::new(ar.len_bytes()?);
                while pr.pos < pr.buf.len() {
                    spaced.push(pr.u32()?);
                }
            }
            (2, 0) => spaced.push(ar.u32()?),
            _ => ar.skip_field(w)?,
        }
    }
    Ok((plates, spaced))
}

/// BoundingBox 消息（{1: Vec3 min, 2: Vec3 max}，分量 fixed32）。
fn parse_bounding_box(vb: &[u8]) -> Result<Option<BoundingBox>> {
    let mut br = Reader::new(vb);
    let (mut min, mut max) = (None, None);
    while let Some(res) = br.tag() {
        let (f, w) = res?;
        match (f, w) {
            (1, 2) => min = parse_f32_triple(br.len_bytes()?)?,
            (2, 2) => max = parse_f32_triple(br.len_bytes()?)?,
            _ => br.skip_field(w)?,
        }
    }
    Ok(min.zip(max).map(|(min, max)| BoundingBox { min, max }))
}

fn parse_model_tank_entry(tb: &[u8]) -> Result<Option<TankModelInfo>> {
    let (tank_id, Some(content)) = parse_map_entry_u32_bytes(tb)? else {
        return Ok(None);
    };
    let tank_id = tank_id.unwrap_or(0);

    let mut hull_spaced = Vec::new();
    let mut hull_plates: BTreeMap<u32, f32> = BTreeMap::new();
    let mut hull_bbox: Option<BoundingBox> = None;
    let mut tracks: BTreeMap<u32, TrackModelData> = BTreeMap::new();
    let mut turret_origin: Option<[f32; 3]> = None;
    let mut initial_turret_rotation: Option<InitialRotationInfo> = None;
    let mut turrets = Vec::new();
    let mut cr = Reader::new(content);
    while let Some(res) = cr.tag() {
        let (f, w) = res?;
        match (f, w) {
            // ModelDefinition.armor（field1）= 车体 Armor（thickness map + spaced）
            (1, 2) => {
                let (plates, spaced) = parse_armor(cr.len_bytes()?)?;
                hull_plates = plates;
                hull_spaced = spaced;
            }
            // ModelDefinition.turret_origin（field2）——全 0 的 origin 可能被序列化器
            // 省略为空消息，此时按 (0,0,0) 处理
            (2, 2) => {
                turret_origin = Some(parse_f32_triple(cr.len_bytes()?)?.unwrap_or([0.0; 3]));
            }
            // ModelDefinition.initial_turret_rotation（field3）= {yaw=1, pitch=2, roll=3}（度）
            (3, 2) => {
                let [yaw, pitch, roll] = parse_f32_triple(cr.len_bytes()?)?.unwrap_or([0.0; 3]);
                initial_turret_rotation = Some(InitialRotationInfo { yaw, pitch, roll });
            }
            (4, 2) => {
                if let Some(tur) = parse_model_turret(cr.len_bytes()?)? {
                    turrets.push(tur);
                }
            }
            // ModelDefinition.tracks（field5）= map<uint32, TrackModelDefinition{thickness=1, origin=2}>
            (5, 2) => {
                let (k, trb) = parse_map_entry_u32_bytes(cr.len_bytes()?)?;
                let (mut thickness, mut origin) = (None, None);
                if let Some(trb) = trb {
                    let mut trr = Reader::new(trb);
                    while let Some(res3) = trr.tag() {
                        let (f3, w3) = res3?;
                        match (f3, w3) {
                            (1, 5) => thickness = Some(trr.f32()?),
                            (1, 0) => thickness = Some(trr.varint()? as f32),
                            (2, 2) => origin = parse_f32_triple(trr.len_bytes()?)?,
                            _ => trr.skip_field(w3)?,
                        }
                    }
                }
                if let Some(module_id) = k {
                    // C1 塌缩修复：逐底盘保留（含 thickness/origin 皆缺的占位条目），
                    // 不再"map 迭代序先到先得"压成单值。
                    let e = tracks.entry(module_id).or_default();
                    e.thickness = thickness;
                    e.origin = origin;
                }
            }
            // ModelDefinition field6 = 车体碰撞盒（BoundingBox，模型原点系）
            (6, 2) => hull_bbox = parse_bounding_box(cr.len_bytes()?)?,
            _ => cr.skip_field(w)?,
        }
    }
    Ok(Some(TankModelInfo {
        tank_id,
        hull_spaced,
        hull_plates,
        hull_bbox,
        tracks,
        turret_origin,
        initial_turret_rotation,
        turrets,
    }))
}

fn parse_model_turret(tb: &[u8]) -> Result<Option<TurretModelInfo>> {
    let (tmod, Some(content)) = parse_map_entry_u32_bytes(tb)? else {
        return Ok(None);
    };
    let tmod = tmod.unwrap_or(0);

    let mut model_node = 0u32;
    let mut turret_spaced = Vec::new();
    let mut turret_plates: BTreeMap<u32, f32> = BTreeMap::new();
    let mut bbox: Option<BoundingBox> = None;
    let mut gun_origin: Option<[f32; 3]> = None;
    let mut yaw_limits: Option<YawLimitsInfo> = None;
    let mut guns = Vec::new();
    let mut cr = Reader::new(content);
    while let Some(res) = cr.tag() {
        let (f, w) = res?;
        match (f, w) {
            (3, 0) => model_node = cr.u32()?,
            // TurretModelDefinition.field1 = 炮塔碰撞盒（部件枢轴系）
            (1, 2) => bbox = parse_bounding_box(cr.len_bytes()?)?,
            // TurretModelDefinition.armor（field2）= 炮塔 Armor（thickness map + spaced）
            (2, 2) => {
                let (plates, spaced) = parse_armor(cr.len_bytes()?)?;
                turret_plates = plates;
                turret_spaced = spaced;
            }
            // TurretModelDefinition.gun_origin（field4）
            (4, 2) => gun_origin = parse_f32_triple(cr.len_bytes()?)?,
            (5, 2) => {
                if let Some(g) = parse_model_gun(cr.len_bytes()?)? {
                    guns.push(g);
                }
            }
            // TurretModelDefinition.yaw（field6）= YawLimits{min=1, max=2}（度）
            (6, 2) => {
                let [min, max, _] = parse_f32_triple(cr.len_bytes()?)?.unwrap_or([0.0; 3]);
                yaw_limits = Some(YawLimitsInfo { min, max });
            }
            _ => cr.skip_field(w)?,
        }
    }
    Ok(Some(TurretModelInfo {
        module_id: tmod,
        model_node,
        turret_spaced,
        turret_plates,
        bbox,
        gun_origin,
        yaw_limits,
        guns,
    }))
}

/// 解析 models.pb 中单个主炮条目（GunModelDefinition：1=armor 2=thickness 3=model_id 4=pitch 5=mask）。
fn parse_model_gun(gb: &[u8]) -> Result<Option<GunModelInfo>> {
    let (gmod, inner) = parse_map_entry_u32_bytes(gb)?;
    let gmod = gmod.unwrap_or(0);
    let Some(inner) = inner else {
        return Ok(Some(GunModelInfo {
            gun_module_id: gmod,
            model_node: 0,
            thickness: None,
            mask: None,
            gun_spaced: Vec::new(),
            gun_plates: BTreeMap::new(),
            pitch_limits: None,
        }));
    };

    let mut ir = Reader::new(inner);
    let mut model_node = 0u32;
    let mut thickness = None;
    let mut mask = None;
    let mut gun_spaced = Vec::new();
    let mut gun_plates: BTreeMap<u32, f32> = BTreeMap::new();
    let mut pitch_limits: Option<PitchLimitsInfo> = None;
    while let Some(res) = ir.tag() {
        let (f, w) = res?;
        match (f, w) {
            (3, 0) => model_node = ir.u32()?,
            (2, 5) => thickness = Some(ir.f32()?),
            (5, 5) => mask = Some(ir.f32()?),
            // GunModelDefinition.armor（field1）= 炮管 Armor（thickness map + spaced）
            (1, 2) => {
                let (plates, spaced) = parse_armor(ir.len_bytes()?)?;
                gun_plates = plates;
                gun_spaced = spaced;
            }
            // GunModelDefinition.pitch（field4）= PitchLimits{min=1, max=2, front=3, back=4, transition=5}
            (4, 2) => {
                let mut pr = Reader::new(ir.len_bytes()?);
                let mut pl = PitchLimitsInfo {
                    min: 0.0,
                    max: 0.0,
                    front: None,
                    back: None,
                    transition: None,
                };
                let extrema = |b: &[u8]| -> Result<PitchExtremaInfo> {
                    let [min, max, range] = parse_f32_triple(b)?.unwrap_or([0.0; 3]);
                    Ok(PitchExtremaInfo { min, max, range })
                };
                while let Some(res2) = pr.tag() {
                    let (f2, w2) = res2?;
                    match (f2, w2) {
                        (1, 5) => pl.min = pr.f32()?,
                        (2, 5) => pl.max = pr.f32()?,
                        (3, 2) => pl.front = Some(extrema(pr.len_bytes()?)?),
                        (4, 2) => pl.back = Some(extrema(pr.len_bytes()?)?),
                        (5, 5) => pl.transition = Some(pr.f32()?),
                        _ => pr.skip_field(w2)?,
                    }
                }
                pitch_limits = Some(pl);
            }
            _ => ir.skip_field(w)?,
        }
    }
    Ok(Some(GunModelInfo {
        gun_module_id: gmod,
        model_node,
        thickness,
        mask,
        gun_spaced,
        gun_plates,
        pitch_limits,
    }))
}

/// 读取并解析 models.pb（进程内缓存，只解析一次）；文件缺失或解析失败返回 None。
/// 按 tank_id 建索引。
fn models_map() -> &'static Option<std::collections::HashMap<u32, TankModelInfo>> {
    use std::sync::OnceLock;
    static CACHE: OnceLock<Option<std::collections::HashMap<u32, TankModelInfo>>> = OnceLock::new();
    CACHE.get_or_init(|| {
        let bytes = std::fs::read(crate::data::data_path("models.pb")).ok()?;
        let vec = parse_models_pb(&bytes).ok().filter(|v| !v.is_empty())?;
        // 重复 id 保留首条
        let mut map = std::collections::HashMap::with_capacity(vec.len());
        for m in vec {
            map.entry(m.tank_id).or_insert(m);
        }
        Some(map)
    })
}

/// tank_id → models.pb 模型信息（返回共享引用，零克隆）。
pub fn model_info(tank_id: u32) -> Option<&'static TankModelInfo> {
    models_map().as_ref().and_then(|m| m.get(&tank_id))
}

/// models.pb 内全部坦克 id（升序去重）——有模型车辆的权威清单。
pub fn load_model_ids() -> Vec<u32> {
    let mut ids: Vec<u32> = models_map()
        .as_ref()
        .map(|m| m.keys().copied().collect())
        .unwrap_or_default();
    ids.sort_unstable();
    ids.dedup();
    ids
}

#[cfg(test)]
mod parse_tests {
    use super::*;
    #[test]
    fn parse_pb_smoke() {
        let bytes = std::fs::read(crate::data::data_path("tanks.pb")).unwrap();
        let tanks = parse_tanks_pb(&bytes).unwrap();
        assert!(tanks.len() > 700, "expect >700 tanks, got {}", tanks.len());
        let is7 = tanks.iter().find(|t| t.tank_id == 7169).expect("IS-7");
        assert_eq!(is7.name, "IS-7");
        assert_eq!(is7.tier, 10);
        assert_eq!(is7.tank_type, "heavyTank");
        assert_eq!(is7.hp, 2040);
        assert!(is7.speed_forward > 30.0);
        let gun = &is7.turrets[0].guns[0];
        let ap = gun.shells.iter().find(|s| s.shell_type == "ap").unwrap();
        assert_eq!(ap.penetration as i64, 251);
        assert_eq!(ap.damage as i64, 460);
        assert_eq!(ap.module_damage as i64, 180);

        // 连发组（PomPom 类）：AC Atlas 的 130mm PomPom 炮一次扳机 3 发、组内 0.25s。
        // 这是 DPM 的时序输入（与 is_burst 分类无关）。
        let atlas = tanks.iter().find(|t| t.tank_id == 19825).expect("AC Atlas");
        let pompom = atlas
            .turrets
            .iter()
            .flat_map(|t| &t.guns)
            .find(|g| g.module_id >> 8 == 199)
            .expect("PomPom gun");
        assert!(pompom.reload.is_burst);
        assert_eq!(pompom.reload.burst_group_count, 3);
        assert!((pompom.reload.burst_group_interval - 0.25).abs() < 1e-6);
        assert!(
            (gun.reload.reload - 12.4).abs() < 0.5,
            "reload {}",
            gun.reload.reload
        );
        assert!(!gun.reload.is_burst);
        // 引擎数据（IS-7: V-2-54SCP 900 马力）
        assert!(!is7.engines.is_empty(), "IS-7 should have engine");
        let eng = &is7.engines[0];
        assert!(eng.power > 0.0, "engine power");
        // 起火率 = 引擎 field5（fixed32 概率）；field7 是重量(kg)，不是起火率
        assert!(
            (eng.fire_chance - 0.15).abs() < 1e-4,
            "fire chance {}",
            eng.fire_chance
        );
        // 履带地形阻力 = field9/10；field7/8 是散步系数，不是阻力
        let trk = &is7.tracks[0];
        assert!(
            (trk.resistance_hard.unwrap() - 1.0).abs() < 1e-4,
            "res hard {:?}",
            trk.resistance_hard
        );
        assert!(
            (trk.resistance_medium.unwrap() - 1.35).abs() < 1e-4,
            "res med {:?}",
            trk.resistance_medium
        );
        assert!(ap.velocity > 0.0, "shell velocity");
        assert!(ap.range > 0.0, "shell range");
        assert!(
            ap.penetration_far > 0.0 && ap.penetration_far <= ap.penetration,
            "pen far"
        );
        let t57 = tanks.iter().find(|t| t.tank_id == 14881).expect("T57");
        let g0 = &t57.turrets[0].guns[0];
        assert!(
            g0.reload.is_burst && !g0.reload.is_drum,
            "T57 should be magazine"
        );
        assert_eq!(g0.reload.burst_size as i64, 3);
        let pr = tanks.iter().find(|t| t.tank_id == 385).expect("Progetto");
        let g0 = &pr.turrets[0].guns[0];
        assert!(
            g0.reload.is_burst && g0.reload.is_drum,
            "Progetto should be drum"
        );
        assert_eq!(g0.reload.burst_reloads.len(), 3);
    }

    #[test]
    fn parse_models_pb_armor_boxes() {
        // IS-7（7169）：装甲厚度表/碰撞盒/履带厚度扩展字段锚点（与 game_data 提取值同源对照）
        let bytes = std::fs::read(crate::data::data_path("models.pb")).unwrap();
        let ms = parse_models_pb(&bytes).unwrap();
        let m = ms.iter().find(|m| m.tank_id == 7169).expect("IS-7");
        // 车体逐板厚度（0 值板 8 被序列化器省略 → 13 项）+ spaced
        assert_eq!(m.hull_plates.len(), 13);
        assert_eq!(m.hull_plates.get(&1), Some(&150.0));
        assert_eq!(m.hull_plates.get(&5), Some(&270.0));
        assert!(!m.hull_plates.contains_key(&8), "0 值板省略");
        assert_eq!(m.hull_spaced, vec![9]);
        // 车体碰撞盒（模型原点系）
        let hb = m.hull_bbox.as_ref().expect("hull bbox");
        assert!((hb.min[0] - -1.7195).abs() < 1e-3 && (hb.max[2] - 1.7058).abs() < 1e-3);
        // 履带厚度（逐底盘 map；IS-7 单底盘 module 14849，左右同值）
        assert_eq!(m.tracks.len(), 1);
        assert_eq!(m.tracks.get(&14849).and_then(|t| t.thickness), Some(20.0));
        // origin 为空消息（proto3 全 0 省略）→ raw None，消费端归一化 (0,0,0)
        assert_eq!(m.tracks.get(&14849).and_then(|t| t.origin), None);
        // 多底盘车（C1 塌缩修复锚点）：4369 两条底盘厚度不同，逐条保留
        let m4369 = ms.iter().find(|m| m.tank_id == 4369).expect("tank 4369");
        assert_eq!(m4369.tracks.len(), 2);
        assert_eq!(m4369.tracks.get(&8721).and_then(|t| t.thickness), Some(10.0));
        assert_eq!(m4369.tracks.get(&8977).and_then(|t| t.thickness), Some(15.0));
        assert_eq!(
            m4369.tracks.get(&8977).and_then(|t| t.origin),
            Some([-0.002367, 1.00642, 0.0])
        );
        // 顶级炮塔碰撞盒与逐板厚度
        let t = m
            .turrets
            .iter()
            .find(|t| t.module_id == 12033)
            .expect("IS-7 top turret");
        let tb = t.bbox.as_ref().expect("turret bbox");
        assert!((tb.min[1] - -2.2459).abs() < 1e-3 && (tb.max[2] - 0.8644).abs() < 1e-3);
        assert_eq!(t.turret_plates.get(&2), Some(&210.0));
        assert_eq!(t.turret_spaced, vec![9]);
        // 顶级炮逐板厚度与炮管壁厚
        let g = t
            .guns
            .iter()
            .find(|g| g.gun_module_id == 14849)
            .expect("IS-7 gun");
        assert_eq!(g.gun_plates.get(&1), Some(&350.0));
        assert_eq!(g.thickness, Some(60.0));
        assert_eq!(g.gun_spaced, vec![1, 2, 3, 4]);
    }

    #[test]
    fn parse_models_pb_smoke() {
        let bytes = std::fs::read(crate::data::data_path("models.pb")).unwrap();
        let ms = parse_models_pb(&bytes).unwrap();
        assert!(ms.len() > 700, "expect >700 tanks, got {}", ms.len());
        // Tiger II: 炮塔 8209→turret_01、8465→turret_02；gun 2321→2/10513→7/10769→8（A）、2321→4/10513→9/10769→10（B）
        let tiger = ms.iter().find(|m| m.tank_id == 5137).expect("Tiger II");
        assert_eq!(tiger.turrets.len(), 2);
        let a = &tiger.turrets[0];
        assert_eq!(a.module_id, 8209);
        assert_eq!(a.model_node, 1);
        assert_eq!(
            a.guns
                .iter()
                .map(|g| (g.gun_module_id, g.model_node))
                .collect::<Vec<_>>(),
            vec![(2321, 2), (10513, 7), (10769, 8)]
        );
        let b = &tiger.turrets[1];
        assert_eq!(b.module_id, 8465);
        assert_eq!(b.model_node, 2);
        assert_eq!(
            b.guns
                .iter()
                .map(|g| (g.gun_module_id, g.model_node))
                .collect::<Vec<_>>(),
            vec![(2321, 4), (10513, 9), (10769, 10)]
        );
        // AC Celeno: V2/V3 共享模型节点 3
        let cel = ms.iter().find(|m| m.tank_id == 20081).expect("AC Celeno");
        let t2 = &cel.turrets[1];
        assert_eq!(t2.module_id, 58481);
        assert_eq!(
            t2.guns
                .iter()
                .map(|g| (g.gun_module_id, g.model_node))
                .collect::<Vec<_>>(),
            vec![(47217, 2), (48497, 3), (52849, 3)]
        );
    }

    /// 炮管安装甲普遍为 spaced——穿透它不算击穿坦克。
    #[test]
    fn parse_models_pb_spaced() {
        let bytes = std::fs::read(crate::data::data_path("models.pb")).unwrap();
        let ms = parse_models_pb(&bytes).unwrap();
        // Jg.Pz. E 100: gun spaced = [1,2,3,4]（17cm Pak），hull spaced = [13,15]
        let jpz = ms
            .iter()
            .find(|m| m.tank_id == 12049)
            .expect("Jg.Pz. E 100");
        let gun = &jpz.turrets[0].guns[0];
        assert_eq!(gun.gun_spaced, vec![1, 2, 3, 4]);
        assert_eq!(jpz.hull_spaced, vec![13, 15]);
        // E 100: gun spaced = [1,2,3,4,5]；hull spaced 含 10/13；turret spaced 含 9
        let e100 = ms.iter().find(|m| m.tank_id == 9489).expect("E 100");
        assert_eq!(e100.turrets[0].guns[0].gun_spaced, vec![1, 2, 3, 4, 5]);
        assert!(e100.hull_spaced.contains(&10) && e100.hull_spaced.contains(&13));
        assert!(e100.turrets[0].turret_spaced.contains(&9));
        // T-34: 所有炮的 gun spaced = [1,2,3]
        let t34 = ms.iter().find(|m| m.tank_id == 1).expect("T-34");
        for t in &t34.turrets {
            for g in &t.guns {
                assert_eq!(g.gun_spaced, vec![1, 2, 3], "T-34 gun spaced");
            }
        }
    }
}

/// 弹种双路径等价性守护（独立模块，避免与既有 `parse_tests` 的内联断言混在一起）。
#[cfg(all(test, feature = "web-debug"))]
mod shell_type_tests {
    use super::parse_tanks_pb;
    use crate::wargaming::penetration::ShellType;

    fn tag(s: &ShellType) -> &'static str {
        match s {
            ShellType::AP => "AP",
            ShellType::APCR => "APCR",
            ShellType::HEAT => "HEAT",
            ShellType::HE => "HE",
        }
    }

    /// tanks.pb 的 **field9（ShellType 枚举，权威）** 与 **field7（icon 串，显示标签）**
    /// 必须在全量真实数据上给出同一弹种。
    ///
    /// 守护两件事：①`from_id` 的枚举映射无错位（错位会让弹道判定整体走错分支，且因
    /// 弹种只影响分支、不影响数值形态，几乎不可能被看出来）；②icon 词表覆盖完整
    /// （否则 `ShellType::from_str` 的未知兜底 HE 会被踩到——HE 会强制永不跳弹并走
    /// 溅射分支，属"看起来正常、语义全错"的一类静默错误）。
    ///
    /// 样本量断言保证：数据文件缺失/截断时不会"零断言通过"。
    #[test]
    fn shell_type_id_agrees_with_icon() {
        let bytes = std::fs::read(crate::data::data_path("tanks.pb")).unwrap();
        let tanks = parse_tanks_pb(&bytes).unwrap();
        let (mut checked, mut missing_id) = (0usize, 0usize);
        for t in &tanks {
            for turret in &t.turrets {
                for gun in &turret.guns {
                    for s in &gun.shells {
                        let by_icon = ShellType::from_str(&s.shell_type);
                        checked += 1;
                        match s.shell_type_id {
                            // proto3 语义：字段整段缺失即默认值 0 = AP
                            None => {
                                missing_id += 1;
                                assert_eq!(
                                    tag(&by_icon),
                                    "AP",
                                    "tank {} 弹种 {:?}：field9 缺失时应等价于 AP",
                                    t.tank_id,
                                    s.shell_type
                                );
                            }
                            Some(id) => {
                                let by_id = ShellType::from_id(id).unwrap_or_else(|| {
                                    panic!("tank {}：未知 ShellType id {id}", t.tank_id)
                                });
                                assert_eq!(
                                    tag(&by_id),
                                    tag(&by_icon),
                                    "tank {} 弹种 {:?}：field9={id} 与 icon 结论不一致",
                                    t.tank_id,
                                    s.shell_type
                                );
                            }
                        }
                    }
                }
            }
        }
        println!("弹种双路径等价：校验 {checked} 发（field9 缺失 {missing_id} 发）");
        assert!(checked > 2000, "校验样本量过少（{checked}），数据可能缺失");
    }
}


/// tanks.pb 字段语义守护：钉死"field27 = 迷彩分数、车体转向在履带"这一对事实。
#[cfg(test)]
mod field_semantics_tests {
    use super::parse_tanks_pb;

    /// field27（`camouflage_still`）是 0~1 的**分数**，不是转速。
    ///
    /// 旧实现把它当车体转速、还在 `tank_resolver` 里 ×180/π 透出（T-34 的 0.288 →
    /// "16.5 deg/s"），消费方拿到的是一份语义完全错误的数据。本测试锁定：
    /// ①`camouflage_still` 全库落在 (0, 1)；②车体转向在 `tracks[].traverse_speed`
    /// 且量级为数十 deg/s。两者量级差两个数量级，任一侧被误读都会立刻失败。
    #[test]
    fn field27_is_camouflage_fraction_traverse_lives_on_tracks() {
        let bytes = std::fs::read(crate::data::data_path("tanks.pb")).unwrap();
        let tanks = parse_tanks_pb(&bytes).unwrap();
        let mut with_camo = 0usize;
        let mut with_tracks = 0usize;
        for t in &tanks {
            if t.camouflage_still > 0.0 {
                with_camo += 1;
                assert!(
                    t.camouflage_still < 1.0,
                    "tank {} 的 field27 = {} —— 迷彩是 0~1 分数，超过 1 说明字段读错",
                    t.tank_id,
                    t.camouflage_still
                );
            }
            if let Some(trk) = t.tracks.last() {
                with_tracks += 1;
                assert!(
                    trk.traverse_speed > 5.0 && trk.traverse_speed < 200.0,
                    "tank {} 履带转向 {} deg/s 超出合理量级",
                    t.tank_id,
                    trk.traverse_speed
                );
            }
        }
        assert!(with_camo > 500, "有迷彩值的车过少: {with_camo}");
        assert!(with_tracks > 500, "有履带数据的车过少: {with_tracks}");

        // 具名断言：T-34 静止迷彩 ≈ 0.288（28.8%），顶级履带 46 deg/s
        let t34 = tanks.iter().find(|t| t.tank_id == 1).expect("T-34");
        assert!(
            (t34.camouflage_still - 0.288).abs() < 0.02,
            "T-34 field27 = {}（应 ≈0.288 静止迷彩）",
            t34.camouflage_still
        );
        assert_eq!(
            t34.tracks.last().map(|t| t.traverse_speed as i64),
            Some(46),
            "T-34 顶级履带转向应为 46 deg/s"
        );
    }
}
