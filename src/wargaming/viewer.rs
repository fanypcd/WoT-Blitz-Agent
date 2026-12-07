//! 3D 装甲查看器入口（CLI `view`，`web-debug` 特性）：组装路由（HTTP 面在
//! [`crate::web::assets`]）并启动本机预览服务。

use std::net::SocketAddr;

use crate::wargaming::tank_resolver::TankResolver;
use crate::web::assets::{build_viewer_router, wsl_ip};

pub async fn serve(
    tank_resolver: TankResolver,
    tank_id: u32,
    shooter_id: Option<u32>,
) -> anyhow::Result<()> {
    let app = build_viewer_router(tank_resolver, tank_id, shooter_id);

    let addr = SocketAddr::from(([0, 0, 0, 0], 0));
    let listener = tokio::net::TcpListener::bind(addr).await?;
    let local_addr = listener.local_addr()?;

    let url = format!("http://127.0.0.1:{}", local_addr.port());

    eprintln!("Server running at {}", url);
    eprintln!(
        "If browser doesn't open, try: http://localhost:{} or http://{}:{}",
        local_addr.port(),
        wsl_ip(),
        local_addr.port()
    );
    eprintln!("Opening browser...");

    if webbrowser::open(&url).is_err() {
        eprintln!("Please open {} in your browser manually.", url);
    }

    axum::serve(listener, app).await?;

    Ok(())
}
