// BlitzKit / 游戏客户端文件集成层：坦克解析器、BlitzKit pb 解析、DVPL 解码、
// 数据提取、地图资产与配置构建；3D 查看器/回放预览/击穿判定归可选 `web-debug` 特性。
pub mod blitzkit;
pub mod data_version;
pub mod dvpl;
pub mod game_extract;
pub mod map_assets;
#[cfg(feature = "web-debug")]
pub mod penetration;
#[cfg(feature = "web-debug")]
pub mod playback_viewer;
pub mod tank_configs;
pub mod tank_resolver;
#[cfg(feature = "web-debug")]
pub mod viewer;
pub use wotb_replay_core::wargaming::battle_results_extra;
