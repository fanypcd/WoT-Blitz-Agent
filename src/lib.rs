//! wotb-agent 库形态入口：回放解析、切面导出与客户端数据提取管线（`main.rs` CLI 复用）。
//!
//! - `data::set_base_dir()` 可把 `data/`（静态库/缓存）等相对路径整体重定向到宿主目录。
//! - `web` 模块由可选 `web-debug` 特性门控，仅用于本机冻结前端调试。

pub mod data;
pub mod facets;
pub mod models;
pub mod replay;
pub mod wargaming;
#[cfg(feature = "web-debug")]
pub mod web;
