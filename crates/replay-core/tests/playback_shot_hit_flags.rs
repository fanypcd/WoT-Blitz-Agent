//! 回归：playback 切面必须透传作者命中结果位图 `hit_flags`。
//!
//! 背景（2026-12-06 用户报告 Vz.55 发"没有命中显示"）：作者受击弹的 `game_hit_result`
//! 可以是 4（11.22.0 客户端定名 moduleDamageHit：模块损伤/瘫痪，属穿透/伤害族）——
//! 消费方对作者路径仍以 `hit_flags` 位图为权威（WotbTools / 本仓 frozen frontend 的
//! `impactKind`：`is_author && hit_flags` 非零时按位判定）。`PlaybackShot` 曾缺该字段
//! → 作者 result=4 的命中在 3D 回放里没有任何命中显示（本样本 t_fire≈135.77 发即
//! 0x25500 = flags16 0x5500 + headerHi 0x20000，必须有位图才能出特效）。
//! 样本使用仓库已跟踪的 20260902_2045 J39 回放（CI 可复现；未入库的探针样本不入 CI）。
//!
//! 断言两层：①回放切面每发作者射击的 hit_flags 与严格路径提取逐发一致（映射不变量）；
//! ②定点复核 + JSON 序列化面（消费方直接读 `shots[].hit_flags`）。

use std::collections::HashMap;
use std::fs::File;
use std::path::PathBuf;

use wotb_replay_core::replay::combat::{
    author_nick_from_battle_results, extract_shot_replays_auto_with_limits, GunPitchLimits,
};
use wotb_replay_core::replay::packets::read_raw_packets;
use wotb_replay_core::replay::playback::{build_playback_data, PlaybackInput, PlaybackPlayer};
use wotbreplay_parser::replay::Replay;

#[test]
fn playback_shots_carry_author_hit_flags() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../data/replay_samples")
        .join("20260902_2045__Anonyme_J39_Type_5_Exp_3354568815024678.wotbreplay");
    let bytes = std::fs::read(&path).expect("样本必须在库内");
    let raw = read_raw_packets(&bytes).expect("分帧");
    let tuples: Vec<(u32, f32, &[u8])> = raw
        .iter()
        .map(|pk| (pk.packet_type, pk.clock_secs, pk.payload.as_slice()))
        .collect();

    let mut replay = Replay::open(File::open(&path).expect("打开回放")).expect("回放容器");
    let br = replay.read_battle_results().expect("battle_results");
    let author_nick = author_nick_from_battle_results(&br);
    assert!(!author_nick.is_empty(), "作者昵称必须可解析");

    let limits = GunPitchLimits::new();
    let author_shots = extract_shot_replays_auto_with_limits(&tuples, &author_nick, &limits)
        .expect("作者路径提取");

    // 前提自证：样本确有作者 result=4 命中（回归场景存在），且带 method38 位图
    assert!(
        author_shots
            .iter()
            .any(|s| s.game_hit_result == 4 && s.target_eid.is_some() && s.hit_flags != 0),
        "样本应含带位图的作者 result=4 命中（否则用例空转）"
    );

    let players: Vec<PlaybackPlayer> = br
        .player_results
        .iter()
        .map(|pr| {
            let joined = br
                .players
                .iter()
                .find(|p| p.account_id == pr.info.account_id);
            PlaybackPlayer {
                account_id: pr.info.account_id,
                nickname: joined.map(|p| p.info.nickname.clone()).unwrap_or_default(),
                team: joined
                    .map(|p| if p.info.team == 1 { 1u8 } else { 2u8 })
                    .unwrap_or(0),
                tank_id: pr.info.tank_id,
            }
        })
        .collect();
    let input = PlaybackInput {
        packets: &tuples,
        players,
        author_account_id: br.author.account_id,
        winner_team: 0,
        map_id: 0,
        map_name: String::new(),
        pitch_limits: &limits,
        tank_names: HashMap::new(),
    };
    let pb = build_playback_data(&input).expect("回放数据构建");

    // ① 映射不变量：每发作者射击在回放切面里的 hit_flags 与提取结果逐发相等
    // （fire_time 在切面里已 r2 取整，按取整后的键配对）。
    let mut checked = 0usize;
    for s in &author_shots {
        let t = (s.fire_time * 100.0).round() / 100.0;
        let p = pb
            .shots
            .iter()
            .find(|p| {
                p.is_author
                    && p.shooter_eid == s.shooter_eid
                    && (p.t_fire - t).abs() < 1e-4
            })
            .unwrap_or_else(|| panic!("回放切面缺少作者发次 t={t}"));
        assert_eq!(p.hit_flags, s.hit_flags, "发次 t={t} hit_flags 未透传");
        assert_eq!(p.ricochet, s.hit_flags & 0x0008 != 0, "发次 t={t} ricochet 派生不一致");
        checked += 1;
    }
    assert!(checked > 0, "样本应含作者射击");

    // ② 定点复核：t_fire≈135.77 的 result=4（moduleDamageHit）命中必须带服务器位图 0x25500
    let spot = pb
        .shots
        .iter()
        .find(|p| p.is_author && (p.t_fire - 135.77).abs() < 0.01)
        .expect("定点发次存在");
    assert_eq!(spot.game_hit_result, 4, "定点发次应为 result=4（moduleDamageHit）");
    assert_eq!(spot.hit_flags, 0x25500, "定点发次 hit_flags");

    // ③ 序列化面：JSON 必须带 hit_flags（消费方直接读该键；缺失即无命中特效）
    let json = serde_json::to_value(&pb).expect("序列化");
    let idx = pb
        .shots
        .iter()
        .position(|p| p.is_author && (p.t_fire - 135.77).abs() < 0.01)
        .unwrap();
    let json_shots = json["shots"].as_array().expect("shots 数组");
    assert_eq!(
        json_shots[idx]["hit_flags"].as_u64(),
        Some(0x25500),
        "shots[].hit_flags 必须出现在序列化面"
    );
}