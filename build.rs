// 根 crate 构建脚本：
// 1. 始终从根 Cargo.toml 的 [workspace.metadata.release].version 提取并注入 WOTB_AGENT_RELEASE_VERSION；
// 2. 仅在启用 `web-debug` 特性时检查/生成 `frontend/dist/index.html`（rust-embed 编译期需要目录存在；
//    默认纯数据管线构建零 Node/frontend 依赖，直接跳过）。
//
// 占位页带哨兵标记：release 检查不只看文件存在，还确认它不是占位页——否则
// "先 cargo test --all-features（生成占位）再 cargo build --release --features web-debug"
// 会把占位页静默嵌进 exe。
use std::path::Path;

/// 占位 index.html 的哨兵标记（真实 npm 产物不含此字符串）。
const PLACEHOLDER_SENTINEL: &str = "<!--wotb-agent-placeholder-->";

/// 从 Cargo.toml 文本提取 `[workspace.metadata.release]` 段的 `version`（AGENTS.md 规定
/// 该值为纯 SemVer、不带 v 前缀）。按本仓固定格式做最小解析，解析不到返回 None。
fn parse_workspace_release_version(text: &str) -> Option<String> {
    let mut in_section = false;
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.starts_with('[') {
            in_section = trimmed == "[workspace.metadata.release]";
            continue;
        }
        if !in_section {
            continue;
        }
        let Some(rest) = trimmed.strip_prefix("version") else { continue };
        let Some(rest) = rest.trim_start().strip_prefix('=') else { continue };
        let value = rest.trim().trim_matches('"');
        if !value.is_empty() {
            return Some(value.to_string());
        }
    }
    None
}

fn main() {
    let manifest = std::env::var("CARGO_MANIFEST_DIR").unwrap_or_else(|_| ".".into());

    if std::env::var("CARGO_FEATURE_WEB_DEBUG").is_ok() {
        let index = Path::new(&manifest).join("frontend/dist/index.html");
        let is_release = std::env::var("PROFILE")
            .map(|p| p == "release")
            .unwrap_or(false);
        let panic_hint = "\n\nfrontend/dist/index.html 不存在或为占位页 —— Vue 前端尚未构建。\n  \
             先运行: cd frontend && npm ci && npm run build\n";

        if !index.exists() {
            if is_release {
                panic!("{}", panic_hint);
            }
            // debug 构建：rust-embed 宏编译期要求目录存在——生成占位 dist（frontend/dist 已 gitignore）
            let dir = index.parent().expect("dist 路径必有父目录");
            let _ = std::fs::create_dir_all(dir);
            let _ = std::fs::write(
                &index,
                format!(
                    "<!doctype html><meta charset=\"utf-8\"><title>WotB Agent</title>{}\
                     <p>前端尚未构建：cd frontend && npm ci && npm run build</p>\n",
                    PLACEHOLDER_SENTINEL
                ),
            );
            println!("cargo:warning=frontend/dist 不存在——已生成占位（debug 构建）；release web-debug 构建前先 cd frontend && npm run build");
        } else if is_release
            && std::fs::read_to_string(&index)
                .map(|s| s.contains(PLACEHOLDER_SENTINEL))
                .unwrap_or(false)
        {
            // 占位页混过了存在性检查——拒绝嵌入。
            panic!("{}", panic_hint);
        }
        // vite 产物文件名带内容哈希：显式跟踪 index.html 保证 npm build 后嵌入面刷新。
        println!("cargo:rerun-if-changed=frontend/dist/index.html");
    }

    println!("cargo:rerun-if-changed=build.rs");

    // CLI --version 单一版本源：从 [workspace.metadata.release].version 注入（AGENTS.md
    // 发布政策——package version 不是产品版本）。解析缺失即 panic（fail-closed）；
    // main.rs 的 env!() 在变量缺失时同样编译失败，两条路都不会静默降级。
    let toml_text = std::fs::read_to_string(Path::new(&manifest).join("Cargo.toml"))
        .expect("读取根 Cargo.toml 失败");
    let release_version = parse_workspace_release_version(&toml_text)
        .unwrap_or_else(|| panic!("Cargo.toml 缺少 [workspace.metadata.release].version"));
    println!("cargo:rustc-env=WOTB_AGENT_RELEASE_VERSION={release_version}");
    // 元数据段变更不会触发依赖重建：显式跟踪，保证 bump 后 --version 立即跟新。
    println!("cargo:rerun-if-changed=Cargo.toml");
}
