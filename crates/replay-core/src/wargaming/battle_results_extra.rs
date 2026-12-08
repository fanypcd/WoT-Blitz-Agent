// battle_results.dat 结算 protobuf 的补充字段解码。
//
// 背景：外部 crate `wotbreplay-parser` 的 PlayerResultsInfo 只暴露部分字段（credits/xp/shots/
// damage 等）；WotbTools `battle-results.md`（PROVEN）给出了完整字段表，其中本项目需要的
// 1/16/24/25/105/119/120 未被 crate 暴露。本模块用最小 protobuf 扫描器从
// `Replay::read_battle_results_dat()` 的原始 buffer 中补齐（unknown ≠ 0：字段缺失保留 None，
// 不猜 0）。
//
// 字段号权威来源：WotbTools battle-results.md + 本项目全量遍历（《回放与射击逆向总集》第一篇 §九）：
//   #301（每战斗者一条，repeated length-delimited）内：
//   1=终局血量 i32（-2=自动击毁/不活动哨兵、-3 语义禁猜）  16=点亮敌人数
//   24=存活寿命整秒                                        25=击杀者 ID
//   105=死亡原因 i32（-1=存活哨兵、缺省=普通击毁、1=火焰、2=撞击、3=世界/环境）
//   119=毁灭协助次数（≥25% 伤害后盟友击毁）                120=炮印 0..3
//   23=经验  106=银币（WotbTools PROVEN 616/616；crate 的 base_xp/credits_earned 在 11.19 语料中为 0）
//   101=账号 ID（键）  103=车辆 comp descriptor（键）
//   #301 外层 f1 = result/entity ID（f25 击杀者 ID 即此命名空间）
//
// 交叉验证（WotbTools）：`initialActualHp = max(hitpoints_left, 0) + damage_received(11)`
// 可与 type=5 开局血量互验（暂未消费，留待 P3 settlement 层）。

/// 单个战斗者的结算补充字段（crate 未暴露部分）。
#[derive(Debug, Clone, Default, serde::Serialize)]
pub struct PlayerSettlement {
    pub account_id: u32,
    pub tank_id: u32,
    /// #301 外层 f1：本战斗者的 result/entity ID（f25 `killer_id` 引用的就是它）
    pub result_id: Option<u32>,
    /// #301 f23 经验（WotbTools PROVEN 616/616；crate `base_xp` 在 11.19 语料中为 0）
    pub xp: Option<u32>,
    /// #301 f106 银币（WotbTools PROVEN 616/616；crate `credits_earned` 在 11.19 语料中为 0）
    pub credits: Option<u32>,
    /// #301 f11 承受伤害（WotbTools PROVEN：缺省即为 0，为真实数值语义 → 输出端按 0）
    pub damage_received: Option<u32>,
    /// #301 f32 争霸/积分模式获得点数（WotbTools PROVEN，270/616）
    pub victory_points_earned: Option<u32>,
    /// #301 f33 争霸/积分模式夺取点数（WotbTools PROVEN，178/616）
    pub victory_points_seized: Option<u32>,
    /// 终局剩余血量；负值=哨兵族（-2 自动击毁、-3 未闭合禁猜），正=幸存余血
    pub hitpoints_left: Option<i32>,
    /// 死亡原因：-1=存活哨兵、缺省=普通击毁、1=火焰、2=撞击、3=世界/环境（4 未观测禁猜）
    pub death_reason: Option<i32>,
    /// 存活寿命（整秒；实时死亡包缺失的 4/287 场景仅此秒级回退，禁止合成亚秒时间戳）
    pub life_time_secs: Option<u32>,
    /// 击杀者（result/entity ID）
    pub killer_id: Option<u32>,
    /// 点亮敌人数（与实时 method12 baseType2 终值收口，WotbTools 15/15）
    pub n_enemies_spotted: Option<u32>,
    /// 毁灭协助次数（对目标造成 ≥25% 伤害后盟友将其击毁；== 实时 baseType15 终值 34/34）
    pub destruction_assistance: Option<u32>,
    /// 炮印数 0..3（持久 player×tank 状态，==wrapper1 field26 476/476）
    pub gun_marks: Option<u32>,
}

use std::collections::HashMap;

use crate::replay::combat::pb_varint;

/// 跳过一个未知字段；返回 false = 流不合法（checked_add + usize::try_from 防止 32 位溢出）。
fn skip_field(b: &[u8], o: &mut usize, wire_type: u64) -> bool {
    let next = match wire_type {
        0 => return pb_varint(b, o).is_some(),
        1 => (*o).checked_add(8),
        2 => pb_varint(b, o)
            .and_then(|len| usize::try_from(len).ok())
            .and_then(|len| (*o).checked_add(len)),
        5 => (*o).checked_add(4),
        _ => None,
    };
    match next.filter(|&end| end <= b.len()) {
        Some(end) => {
            *o = end;
            true
        }
        None => false,
    }
}

/// 读取 length-delimited 字段的切片（`checked_add` 防溢出）。
fn read_submsg<'a>(b: &'a [u8], o: &mut usize) -> Option<&'a [u8]> {
    let len = usize::try_from(pb_varint(b, o)?).ok()?;
    let end = (*o).checked_add(len).filter(|&e| e <= b.len())?;
    let slice = &b[*o..end];
    *o = end;
    Some(slice)
}

/// `#201` / `#301` 共同的外层条目布局：`{ id: u32 @1, info: submsg @2 }`（不假设字段顺序）。
fn parse_u32_and_submsg(entry: &[u8]) -> (Option<u32>, Option<&[u8]>) {
    let mut io = 0usize;
    let mut id: Option<u32> = None;
    let mut sub: Option<&[u8]> = None;
    while io < entry.len() {
        let Some(ikey) = pb_varint(entry, &mut io) else {
            break;
        };
        let (ifield, iwt) = (ikey >> 3, ikey & 7);
        if ifield == 1 && iwt == 0 {
            let Some(v) = pb_varint(entry, &mut io) else {
                break;
            };
            id = Some(v as u32);
        } else if ifield == 2 && iwt == 2 {
            let Some(s) = read_submsg(entry, &mut io) else {
                break;
            };
            sub = Some(s);
        } else if !skip_field(entry, &mut io, iwt) {
            break;
        }
    }
    (id, sub)
}

/// 解析单条 PlayerResultsInfo 子消息（字段表见模块注释）。
fn parse_player_entry(b: &[u8]) -> Option<PlayerSettlement> {
    let mut s = PlayerSettlement::default();
    let mut o = 0usize;
    while o < b.len() {
        let key = pb_varint(b, &mut o)?;
        let (field, wt) = (key >> 3, key & 7);
        if wt == 0 {
            let v = pb_varint(b, &mut o)?;
            let v32 = v as i32;
            match field {
                1 => s.hitpoints_left = Some(v32),
                16 => s.n_enemies_spotted = Some(v as u32),
                24 => s.life_time_secs = Some(v as u32),
                25 => s.killer_id = Some(v as u32),
                101 => s.account_id = v as u32,
                103 => s.tank_id = v as u32,
                11 => s.damage_received = Some(v as u32),
                23 => s.xp = Some(v as u32),
                106 => s.credits = Some(v as u32),
                32 => s.victory_points_earned = Some(v as u32),
                33 => s.victory_points_seized = Some(v as u32),
                105 => s.death_reason = Some(v32),
                119 => s.destruction_assistance = Some(v as u32),
                120 => s.gun_marks = Some(v as u32),
                _ => {}
            }
        } else if !skip_field(b, &mut o, wt) {
            return None;
        }
    }
    Some(s)
}

/// 从 `#201` 的 `info` 子消息提取 f9 = participant rank/status。
fn parse_rank_info(info: &[u8]) -> Option<u32> {
    let mut o = 0usize;
    let mut rank: Option<u32> = None;
    while o < info.len() {
        let Some(key) = pb_varint(info, &mut o) else {
            break;
        };
        let (field, wt) = (key >> 3, key & 7);
        if wt == 0 {
            let Some(v) = pb_varint(info, &mut o) else {
                break;
            };
            if field == 9 {
                rank = Some(v as u32);
            }
        } else if !skip_field(info, &mut o, wt) {
            break;
        }
    }
    rank
}

/// 结算根字段（`BattleResultsDat.buffer` 顶层）：finishReason + 结算时长。
///
/// WotBTools PROVEN（docs/research/replay/battle-results.md）：
/// - root **f4** = finishReason（1 EXTERMINATION 全歼 / 6 WIN_POINTS_CAP 积分上限；
///   语料仅见 1/6，其他值按原始透传）；
/// - root **f5** = 结算层公共战斗时长（**整秒**）；与 meta.json#battleDuration 不同源，
///   后者不是可靠的对局时钟。
///
/// 缺省一律 None（unknown ≠ 0）。
#[derive(Debug, Clone, Copy, Default)]
pub struct SettlementRootFields {
    pub finish_reason: Option<u32>,
    pub duration_secs: Option<u32>,
}

/// 单趟扫描 `BattleResultsDat.buffer` 的汇总产出：根字段 + `#201` 段位 + `#301` 战斗者条目。
#[derive(Debug, Clone, Default)]
pub struct SettlementExtrasAll {
    pub root: SettlementRootFields,
    pub ranks: HashMap<u32, u32>,
    pub players: Vec<PlayerSettlement>,
}

/// 单趟解析结算 protobuf 根消息（`BattleResultsDat.buffer`），一次提取根字段（f4/f5）、
/// `#201` 段位表与 `#301` 全部战斗者条目；流不合法时保留已解析前缀（fail-soft）。
pub fn parse_all(proto: &[u8]) -> SettlementExtrasAll {
    let mut out = SettlementExtrasAll::default();
    let mut o = 0usize;
    while o < proto.len() {
        let Some(key) = pb_varint(proto, &mut o) else {
            break;
        };
        let (field, wt) = (key >> 3, key & 7);
        match (field, wt) {
            (4, 0) => {
                let Some(v) = pb_varint(proto, &mut o) else {
                    break;
                };
                out.root.finish_reason = Some(v as u32);
            }
            (5, 0) => {
                let Some(v) = pb_varint(proto, &mut o) else {
                    break;
                };
                out.root.duration_secs = Some(v as u32);
            }
            (201, 2) => {
                let Some(entry) = read_submsg(proto, &mut o) else {
                    break;
                };
                let (account_id, info) = parse_u32_and_submsg(entry);
                if let (Some(a), Some(r)) = (account_id, info.and_then(parse_rank_info)) {
                    out.ranks.insert(a, r);
                }
            }
            (301, 2) => {
                let Some(entry) = read_submsg(proto, &mut o) else {
                    break;
                };
                let (result_id, info) = parse_u32_and_submsg(entry);
                if let Some(mut s) = info.and_then(parse_player_entry) {
                    s.result_id = result_id;
                    out.players.push(s);
                }
            }
            _ => {
                if !skip_field(proto, &mut o, wt) {
                    break;
                }
            }
        }
    }
    out
}

pub fn parse_root_fields(proto: &[u8]) -> SettlementRootFields {
    parse_all(proto).root
}

/// 段位/状态（root **#201** 名册）：`#201 = { account_id@1, info@2 }`，`info` **f9** =
/// participant rank/status（WotBTools PROVEN，704/704）。返回 account_id → rank。
///
/// 注意：语料证明该 rank 的**模式相关语义随版本解释**（PROVEN/PARTIAL），故消费方
/// 应仅作展示列，不做跨模式比较。
pub fn parse_rank_entries(proto: &[u8]) -> HashMap<u32, u32> {
    parse_all(proto).ranks
}

/// 解析结算 protobuf 根消息（`BattleResultsDat.buffer`）：提取全部 #301 战斗者条目。
/// 线格式（crate PlayerResults 模型佐证）：#301 = `{ result_id: u32 @1,
/// info: PlayerResultsInfo @2 (length-delimited) }`——字段在嵌套的 info 里，需进两层。
/// 流不合法时返回已成功解析的前缀（fail-soft，调用方按账号联表）。
pub fn parse_settlement_extras(proto: &[u8]) -> Vec<PlayerSettlement> {
    parse_all(proto).players
}

#[cfg(test)]
mod tests {
    use super::*;

    fn varint(mut v: u64, out: &mut Vec<u8>) {
        loop {
            let b = (v & 0x7f) as u8;
            v >>= 7;
            if v == 0 {
                out.push(b);
                break;
            }
            out.push(b | 0x80);
        }
    }
    fn uint_field(field: u64, v: u64, out: &mut Vec<u8>) {
        varint(field << 3, out);
        varint(v, out);
    }
    fn bytes_field(field: u64, body: &[u8], out: &mut Vec<u8>) {
        varint((field << 3) | 2, out);
        varint(body.len() as u64, out);
        out.extend_from_slice(body);
    }

    #[test]
    fn settlement_entry_carries_result_id_xp_and_credits() {
        let mut info = Vec::new();
        uint_field(101, 3_109_395_921, &mut info);
        uint_field(23, 1134, &mut info);
        uint_field(106, 161_784, &mut info);
        uint_field(25, 11_172_396, &mut info);
        // result_id 放在 info 之后：外层字段顺序不得被假设
        let mut entry = Vec::new();
        bytes_field(2, &info, &mut entry);
        uint_field(1, 11_172_391, &mut entry);
        let mut root = Vec::new();
        bytes_field(301, &entry, &mut root);

        let out = parse_settlement_extras(&root);
        assert_eq!(out.len(), 1);
        let s = &out[0];
        assert_eq!(s.account_id, 3_109_395_921);
        assert_eq!(s.result_id, Some(11_172_391));
        assert_eq!(s.xp, Some(1134));
        assert_eq!(s.credits, Some(161_784));
        assert_eq!(s.killer_id, Some(11_172_396));
    }

    #[test]
    fn missing_xp_credits_and_result_id_stay_unknown() {
        let mut info = Vec::new();
        uint_field(101, 42, &mut info);
        let mut entry = Vec::new();
        bytes_field(2, &info, &mut entry);
        let mut root = Vec::new();
        bytes_field(301, &entry, &mut root);

        let s = &parse_settlement_extras(&root)[0];
        assert_eq!((s.result_id, s.xp, s.credits), (None, None, None));
    }

    #[test]
    fn parse_all_extracts_root_ranks_and_players_and_guards_overflow() {
        let mut rank_info = Vec::new();
        uint_field(9, 7, &mut rank_info);
        let mut rank_entry = Vec::new();
        uint_field(1, 555, &mut rank_entry);
        bytes_field(2, &rank_info, &mut rank_entry);

        let mut player_info = Vec::new();
        uint_field(101, 555, &mut player_info);
        uint_field(23, 800, &mut player_info);
        let mut player_entry = Vec::new();
        uint_field(1, 9001, &mut player_entry);
        bytes_field(2, &player_info, &mut player_entry);

        let mut root = Vec::new();
        uint_field(4, 1, &mut root);
        uint_field(5, 210, &mut root);
        bytes_field(201, &rank_entry, &mut root);
        bytes_field(301, &player_entry, &mut root);
        // 尾部附带超大长度字段（u64::MAX）：必须 fail-soft 不 panic，保留已解析前缀
        varint((999 << 3) | 2, &mut root);
        varint(u64::MAX, &mut root);

        let all = parse_all(&root);
        assert_eq!(all.root.finish_reason, Some(1));
        assert_eq!(all.root.duration_secs, Some(210));
        assert_eq!(all.ranks.get(&555), Some(&7));
        assert_eq!(all.players.len(), 1);
        assert_eq!(all.players[0].account_id, 555);
        assert_eq!(all.players[0].result_id, Some(9001));
        assert_eq!(all.players[0].xp, Some(800));
    }
}
