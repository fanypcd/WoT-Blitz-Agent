//! 集成测试公共夹具助手（`data/replay_samples/` 定位与包流加载）。
#![allow(dead_code)]

use std::path::{Path, PathBuf};

use wotb_replay_core::replay::packets::{read_raw_packets, RawPacket};

/// 仓库根 `data/replay_samples/` 目录路径。
pub fn samples_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../data/replay_samples")
}

/// `data/replay_samples/<name>` 夹具路径。
pub fn fixture(name: &str) -> PathBuf {
    samples_dir().join(name)
}

/// 枚举 `data/replay_samples/` 下全部 `.wotbreplay` 文件（按路径排序）。
pub fn all_fixtures() -> Vec<PathBuf> {
    let Ok(rd) = std::fs::read_dir(samples_dir()) else {
        return Vec::new();
    };
    let mut files: Vec<PathBuf> = rd
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|x| x == "wotbreplay"))
        .collect();
    files.sort();
    files
}

/// 读取回放文件并分帧为 [`RawPacket`] 列表（调用方可用 `packets::packet_tuples(&raw)` 取引用视图）。
pub fn load_raw_packets(path: &Path) -> Vec<RawPacket> {
    let bytes = std::fs::read(path)
        .unwrap_or_else(|e| panic!("读取夹具 {} 失败: {e}", path.display()));
    read_raw_packets(&bytes).unwrap_or_else(|e| panic!("分帧夹具 {} 失败: {e:#}", path.display()))
}
