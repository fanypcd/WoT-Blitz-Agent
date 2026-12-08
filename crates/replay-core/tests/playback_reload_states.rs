//! 无 f2 的开局装填状态快照必须投影为 `playback.reload_states`。
//!
//! 样本 `2.wotbreplay`（14.9 s 单人训练房）整场**零射击**：arena subtype 15/17 只有一条
//! `t=0.11` 的满弹快照（eid 1961229，duration 16.749813 s，count 1），没有 f2 相位。
//! 2026-12-08 前该条被 `reload_phases_from_updates` 的 “必须有 f2” 条件丢弃，消费方
//! 只能看到“无装填遥测”而隐藏整条装填 UI；本用例锁定它进入 `reload_states`。

use std::collections::HashMap;
use std::path::PathBuf;

use wotb_replay_core::replay::combat::GunPitchLimits;
use wotb_replay_core::replay::packets::read_raw_packets;
use wotb_replay_core::replay::playback::{build_playback_data, PlaybackInput, PlaybackPlayer};

#[test]
fn opening_reload_snapshot_survives_a_battle_without_any_shot() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../data/replay_samples/2.wotbreplay");
    let bytes = std::fs::read(&path).expect("样本必须在库内");
    let raw = read_raw_packets(&bytes).expect("分帧");
    let tuples: Vec<(u32, f32, &[u8])> = raw
        .iter()
        .map(|pk| (pk.packet_type, pk.clock_secs, pk.payload.as_slice()))
        .collect();

    let limits = GunPitchLimits::default();
    let input = PlaybackInput {
        packets: &tuples,
        // 单人训练房：E 100（Anonyme）。快照条目本身只依赖 eid，不受账号联表影响。
        players: vec![PlaybackPlayer {
            account_id: 0,
            nickname: "Anonyme".into(),
            team: 1,
            tank_id: 6225,
        }],
        author_account_id: 0,
        winner_team: 0,
        map_id: 4,
        map_name: "Copperfield".into(),
        pitch_limits: &limits,
        tank_names: HashMap::new(),
    };
    let pb = build_playback_data(&input).expect("快照条目不应影响回放构建");

    assert!(
        pb.shots.is_empty(),
        "前提自证：本场必须零射击（否则快照不是唯一遥测）"
    );
    assert!(
        pb.reloads.is_empty(),
        "零射击不应产生任何 f2 装填相位"
    );
    assert_eq!(
        pb.reload_states.len(),
        1,
        "开局 subtype 17 满弹清单必须投影为一条状态快照"
    );
    let s = &pb.reload_states[0];
    assert_eq!(s.eid, 1961229);
    assert!((s.duration_s - 16.749813).abs() < 1e-4);
    assert_eq!(s.count, 1);
}