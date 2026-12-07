// 数据模型层：battle / replay_dataset 已上移核心库（垫片 re-export，调用点零改动）；
// config 仅保留本机跨平台回放路径风格转换（ReplayConfig）。
pub use wotb_replay_core::models::{battle, replay_dataset};
pub mod config;
