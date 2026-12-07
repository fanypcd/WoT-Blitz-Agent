// 本机资产面静态服务：把 `release/asset_pack`（export_asset_pack.py 的产物）按消费方
// assetProvider 期望的布局伺服，并带上 CORS 头——WotbTools dev server（5173）跨源取
// GLB / 地图 / 坦克数据时浏览器才放行。
//
// 同时支持按游戏版本的数据集（dataset 版本管理）：
//   /v/<dataset_id>/...   → <datasetsDir>/<dataset_id>/...
//   /versions.json        → <datasetsDir>/../versions.json（asset_release.py catalog 的产物）
// 未提供 datasetsDir 时这些路径 404，根路径行为不变。
//
// 为什么需要：WotbTools 前端是 client-only + remote 资产面设计，dev 下没有构建期
// `VITE_ASSET_BASE_URL` 时 `assetProvider` 会显式报「资产源未配置」，地图地形 /
// 车模 GLB / 坦克 JSON 一律不加载（回放解析本身不依赖资产，所以现象是"只有模型没了"）。
// 标准本机联调姿势（两侧仓库都记在文档里）：
//   1) node scripts/serve_asset_pack.mjs 8123            # 本仓，伺服 release/asset_pack
//   2) frontend/.env.local: VITE_ASSET_BASE_URL=http://127.0.0.1:8123   # WotbTools 仓
//   3) npm run dev → http://localhost:5173/?view=agent-replay&agentViews=1
//
// 用法：node scripts/serve_asset_pack.mjs [port] [packDir] [datasetsDir] [diffsDir]
//   默认：node scripts/serve_asset_pack.mjs 8123 release/asset_pack release/datasets release/diffs
import { createReadStream, existsSync, statSync } from 'node:fs'
import { createServer, request } from 'node:http'
import { extname, join, normalize, resolve, sep } from 'node:path'

const port = Number(process.argv[2] || 8123)
const root = resolve(process.argv[3] || 'release/asset_pack')
const datasetsRoot = resolve(process.argv[4] || 'release/datasets')
const diffsRoot = resolve(process.argv[5] || 'release/diffs')
const comparePort = Number(process.env.WOTB_VERSION_COMPARE_PORT || 8135)
const catalogPath = resolve(datasetsRoot, '..', 'versions.json')

const TYPES = {
  '.json': 'application/json', '.glb': 'model/gltf-binary', '.webp': 'image/webp',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.ogg': 'audio/ogg',
  '.bin': 'application/octet-stream', '.wotbreplay': 'application/octet-stream',
}

function isInside(base, file) {
  return file === base || file.startsWith(base + sep)
}

function respondAssetError(res, urlPath, error) {
  if (res.destroyed) return
  if (res.headersSent) { res.destroy(); return }
  const status = ['ENOENT', 'ENOTDIR', 'EISDIR'].includes(error?.code) || !error ? 404
    : ['EACCES', 'EPERM'].includes(error.code) ? 403 : 500
  if (error && status !== 404) console.error(`asset read failed: ${urlPath}`, error)
  res.writeHead(status, { 'Access-Control-Allow-Origin': '*' })
  res.end(status === 404 ? 'not found: ' + urlPath : 'asset unavailable: ' + urlPath)
}

/** 请求路径 → 磁盘文件；未知 dataset / 目录穿越一律 null。 */
function resolveUrl(urlPath) {
  if (urlPath === '/versions.json') {
    return existsSync(catalogPath) && statSync(catalogPath).isFile() ? catalogPath : null
  }
  if (urlPath === '/diffs' || urlPath.startsWith('/diffs/')) {
    const rest = urlPath === '/diffs' ? '/' : urlPath.slice('/diffs'.length)
    const file = join(diffsRoot, normalize(rest).replace(/^([/\\])+/, ''))
    return isInside(diffsRoot, file) ? file : null
  }
  const versioned = urlPath.match(/^\/v\/([^/]+)(\/.*)?$/)
  if (versioned) {
    const [, datasetId, rest = '/'] = versioned
    // 与 asset_release.py 的 DATASET_ID_RE 对齐：`_` 是客户端 SmartDLC 槽位命名
    // （如 `11.21.0_1`）；漏掉它会让本地 `/v/11.21.0_1/...` 恒 404。
    if (!/^[a-z0-9][a-z0-9._-]*$/.test(datasetId)) return null
    const base = join(datasetsRoot, datasetId)
    const file = join(base, normalize(rest).replace(/^([/\\])+/, ''))
    return isInside(base, file) ? file : null
  }
  const file = join(root, normalize(urlPath).replace(/^([/\\])+/, ''))
  return isInside(root, file) ? file : null
}

createServer((req, res) => {
  if (req.url?.startsWith('/compare/v1/')) {
    const upstream = request({ host: '127.0.0.1', port: comparePort, path: req.url, method: req.method }, response => {
      res.writeHead(response.statusCode, { ...response.headers, 'Access-Control-Allow-Origin': '*' })
      response.on('error', () => res.destroy())
      response.pipe(res)
    })
    upstream.on('error', () => {
      if (res.destroyed) return
      if (res.headersSent) { res.destroy(); return }
      res.writeHead(503, { 'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ error: 'Local version comparison service is unavailable' }))
    })
    res.on('close', () => upstream.destroy())
    upstream.end()
    return
  }
  const urlPath = decodeURIComponent((req.url || '/').split('?')[0])
  const file = resolveUrl(urlPath)
  let stat
  try {
    stat = file && statSync(file, { throwIfNoEntry: false })
  } catch (error) {
    respondAssetError(res, urlPath, error)
    return
  }
  if (!stat?.isFile()) { respondAssetError(res, urlPath); return }
  const ext = extname(file).toLowerCase()
  const stream = createReadStream(file)
  res.on('close', () => stream.destroy())
  stream.on('error', error => respondAssetError(res, urlPath, error))
  stream.once('open', () => {
    if (res.destroyed) return
    res.writeHead(200, {
      'Content-Type': TYPES[ext] || 'application/octet-stream',
      'Content-Length': stat.size,
      'Access-Control-Allow-Origin': '*',
      'Accept-Ranges': 'bytes',
      'Cache-Control': 'no-cache',
    })
    if (req.method === 'HEAD') { res.end(); return }
    stream.pipe(res)
  })
}).listen(port, '127.0.0.1', () => {
  console.log(`asset pack: http://127.0.0.1:${port}/  (root=${root})`)
  console.log(`datasets:   http://127.0.0.1:${port}/v/<id>/  (datasetsDir=${datasetsRoot})`)
  console.log(`diffs:      http://127.0.0.1:${port}/diffs/  (diffsDir=${diffsRoot})`)
})
